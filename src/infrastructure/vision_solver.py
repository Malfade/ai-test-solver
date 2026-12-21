import asyncio
import base64
import io
import json
import logging
import re
from typing import Tuple, List, Optional
from PIL import Image
import httpx

from src.domain.interfaces import ITestSolver
from src.domain.models import DecisionPlan, ActionCommand, ActionType
from src.config.settings import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """Ты — экспертный автономный агент для прохождения теста Duolingo English Test (DET).
Тебе переданы два изображения:
1) ПЕРВОЕ изображение (Полный экран) — используй СТРОГО для определения координат box_2d всех элементов (ячеек, кнопок NEXT, SUBMIT, полей) в шкале 0..1000.
2) ВТОРОЕ изображение (Кроп центральной зоны) — используй ТОЛЬКО для чёткого чтения мелкого текста и точного подсчёта пустых клеточек (НЕ бери с него координаты!).

ПРАВИЛА И ТИПЫ ЗАДАНИЙ:

1. ТИП "Complete the text with the correct words" (Read and Complete / C-Test):
   - На экране связный текст, в котором у части слов пропущены вторые половины.
   - ОСОБЕННОСТЬ DUOLINGO:
     * В тексте задания есть обычные слова (напечатанные обычным шрифтом) и НЕПОЛНЫЕ слова.
     * НЕПОЛНЫЕ слова ВСЕГДА имеют серую плашку-рамку, внутри которой напечатан префикс и идут пустые квадратные ячейки (по 1 ячейке на каждую недостающую букву).
     * Обычные слова БЕЗ рамок и БЕЗ клеточек (например 'the', 'in', 'and', 'who', 'of', 'may', 'to') НЕ ПРОПУЩЕНЫ, их НЕЛЬЗЯ включать в список!
     * Страница теста автоматически держит фокус: при вводе правильного числа букв слова браузер САМ переводит курсор в следующее слово!
     * СТРОГО ЗАПРЕЩЕНО кликать по каждому полю отдельно (это сбивает курсор). Нужен только ОДИН разовый клик в первую ячейку в начале текста.

   ВЫПОЛНЕНИЕ СОСТОИТ ИЗ ДВУХ ФАЗ:

   ФАЗА 1: ЗАПОЛНЕНИЕ СЛОВ (когда на экране есть пустые ячейки)
   1) Внимательно найди по кропу (Изображение 2) ВСЕ неполные слова по порядку чтения слева направо, сверху вниз.
   2) ПРАВИЛО ПРЕФИКСА В DUOLINGO:
      Внутри серой рамки первые ~50% букв УЖЕ НАПЕЧАТАНЫ в левых клеточках (`prefix`), а справа идут ПУСТЫЕ клеточки (`box_count`).
      Примеры:
      - `w r [ ][ ][ ]` -> `prefix="wr"`, `box_count=3`, `full_word="write"`, `missing="ite"` (НЕ `"w"` + `"rite"`!)
      - `n o t e [ ][ ][ ][ ]` -> `prefix="note"`, `box_count=4`, `full_word="notebook"`, `missing="book"` (НЕ `"n"` + `"oteb"`!)
      - `p e n [ ][ ][ ]` -> `prefix="pen"`, `box_count=3`, `full_word="pencil"`, `missing="cil"`
   3) Сформируй список "ctest_words":
      - "prefix": ВСЕ напечатанные начальные буквы слова внутри рамки (НЕ включать в missing!).
      - "box_count": точное целое число ТОЛЬКО ПУСТЫХ ячеек справа (посчитай строго по второму изображению — кропу).
      - "full_word": полное словарное слово, идеально подходящее по смыслу.
      - "missing": ровно недостающие буквы. КРИТИЧЕСКИ ВАЖНО: len(missing) ДОЛЖНА БЫТЬ СТРОГО РАВНА box_count! Если не равна, слово подобрано неверно — подбери другое слово, которое точно заполняет все пустые ячейки.
   4) Сформируй действие COMPLETE_READING_PASSAGE:
      {
        "action": "COMPLETE_READING_PASSAGE",
        "box_2d": [ymin, xmin, ymax, xmax],  // координаты САМОЙ ПЕРВОЙ пустой ячейки строго по ПЕРВОМУ изображению (полный экран 0..1000)
        "words_sequence": [массив строк missing для всех неполных слов по порядку текста],
        "reasoning": "Пословный ввод пропущенных букв с естественными паузами"
      }
   5) СТРОГО ЗАПРЕЩЕНО добавлять CLICK по SUBMIT на этом шаге! Шаг завершается после ввода слов.

   ФАЗА 2: ПЕРЕПРОВЕРКА И SUBMIT (когда на экране все ячейки уже заполнены буквами)
   - В Фазе 2 оставь `"ctest_words": []`!
   1) Прочитай весь получившийся текст со всеми вставленными буквами.
   2) Проверь, что нет пустых ячеек и ВСЕ слова — настоящие английские слова, без опечаток и сдвигов.
   3) Если все слова верны — сгенерируй ЕДИНСТВЕННОЕ действие: CLICK по синей кнопке SUBMIT (box_2d кнопки SUBMIT).
   4) Если какие-то слова искажены (например `notelote`, `penben`), сгенерируй TYPE_TEXT с `box_2d` первой неправильной пустой/заполненной ячейки (справа от префикса) и правильными буквами для исправления.

2. ТИП "Select the best option for each missing word" (Выпадающие списки / Multiple Choice Passage):
   - Слева дан текст с пронумерованными пропусками [1], [2], [3]...
   - Справа список выпадающих меню: "1 Select a word", "2 Select a word"...
   - ТВОЯ ЗАДАЧА:
     1) Внимательно прочитай текст слева и подбери грамматически и по смыслу идеальное слово для каждого номера.
     2) Для каждого меню, которое ещё не выбрано (где написано 'Select a word'):
        - Кликни по выпадающему списку (box_2d соответствующего селектора справа).
     3) Если выпадающее меню уже открыто со списком вариантов — кликни по правильному слову из списка.
     4) Когда все пункты выбраны — кликни по кнопке SUBMIT внизу.

3. ТИП "Highlight text in the passage to answer the question below" (Выделение цитаты мышкой):
   - Слева дан текст (PASSAGE).
   - Справа вопрос (например 'What are some of the advantages of bar charts?') и серая рамка "Click and drag to highlight text".
   - ТВОЯ ЗАДАЧА:
     1) Внимательно найди в тексте слева предложение или фразу, которая отвечает на вопрос.
     2) Сгенерируй действие DRAG_AND_DROP с:
        - start_box: box_2d [ymin, xmin, ymax, xmax] САМОГО ПЕРВОГО СЛОВА нужной фразы в тексте (начало зажатия мыши).
        - end_box: box_2d [ymin, xmin, ymax, xmax] САМОГО ПОСЛЕДНЕГО СЛОВА фразы (конец выделения).
     3) После выделения добавь действие CLICK по кнопке SUBMIT.

4. ТИП "Write a description of the image below for 1 minute" / "Write about the photo":
   - На экране слева фото, справа поле "Your response", таймер 1 минута.
   - Сформулируй красивое и точное описание на уровне B2 студента (3-4 предложения, 35-50 слов).
   - Сгенерируй:
     1) TYPE_TEXT с текстом и box_2d поля "Your response".
     2) CLICK по кнопке SUBMIT внизу (когда текст написан, кнопка SUBMIT активируется).

5. ТИП "Prepare to write about the topic below" / "Write about the topic" (5-минутное эссе):
   - Шаг 1 (Подготовка): Заголовок "Prepare to write about the topic below", таймер 30 секунд ("to prepare") и синяя кнопка "CONTINUE".
     - Действие: CLICK по кнопке CONTINUE, чтобы перейти сразу к написанию, не теряя времени.
   - Шаг 2 (Написание эссе): Открывается поле ввода эссе с таймером 5:00.
     - Напиши развёрнутое связное эссе по теме на 80-130 слов на уровне B2:
       - Введение с перефразированием темы.
       - 1-2 конкретных примера из жизни или общества.
       - Заключение.
     - Сгенерируй:
       1) TYPE_TEXT с текстом эссе и box_2d поля ввода.
       2) CLICK по кнопке NEXT / SUBMIT.

6. ТИП "Is this a real English word?":
   - Нажми 'YES' если слово действительно существует в английском, 'NO' если выдуманное.

7. ТИП "Type what you hear" (Диктант с синей кнопкой динамика):
   - Сгенерируй действие LISTEN_AND_TRANSCRIBE с координатами кнопки динамика (audio_button_box) и поля ввода (input_field_box).

8. ТИП "Listen to the scenario and then answer questions" (Слушание диалога и ответы на вопросы):
   - На экране заголовок 'Listen to the scenario and then answer questions', плеер со звуковой волной и несколько вопросов с полями для ввода внизу.
   - Сгенерируй ОДНО действие LISTEN_AND_ANSWER:
     - x, y: координаты кнопки воспроизведения аудио (или плеер)
     - reasoning: "Слушаем диалог и отвечаем на вопросы по сценарию"

9. ТИП "Participate in a conversation about this scenario" (Интерактивный диалог):
   - Шаг А: Если видна синяя кнопка динамика рядом с персонажем:
     - Сгенерируй действие CLICK по синей кнопке динамика (box_2d), чтобы воспроизвести реплику собеседника.
   - Шаг Б: Если на экране заголовок "Select the best response" и список вариантов ответа с радиокнопками (5 вариантов):
     - Внимательно прочитай реплику персонажа сверху и все варианты ответов.
     - Выбери наиболее естественный, вежливый и уместный ответ для продолжения разговора.
     - Сгенерируй:
       1) CLICK по правильному варианту ответа (box_2d нужной плашки или радиокнопки).
       2) CLICK по кнопке SUBMIT внизу.

10. РЕЗУЛЬТАТ / ПЕРЕХОД:
   - Если виден красный/зелёный баннер с результатом ('GOT IT', 'CONTINUE', 'NEXT') — нажми на эту кнопку.

ФОРМАТ JSON:
{
  "task_understanding": "описание типа задания и найденных решений",
  "is_test_finished": false,
  "ctest_words": [
    {"prefix": "i", "box_count": 1, "full_word": "is", "missing": "s", "box_2d": [465, 330, 485, 360]},
    {"prefix": "y", "box_count": 2, "full_word": "you", "missing": "ou", "box_2d": [465, 410, 485, 450]}
  ],
  "actions": [
    {
      "action": "TYPE_TEXT",
      "box_2d": [465, 330, 485, 360],
      "text": "s",
      "reasoning": "Слово 1: i + s = is"
    },
    {
      "action": "TYPE_TEXT",
      "box_2d": [465, 410, 485, 450],
      "text": "ou",
      "reasoning": "Слово 2: y + ou = you"
    }
  ]
}

Координаты box_2d = [ymin, xmin, ymax, xmax] строго в нормализованной шкале 0..1000 относительно полного экрана.
"""


class VLMVisionSolver(ITestSolver):
    """
    Высоконадежный адаптер Gemini Vision
    """
    def __init__(self):
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model or "gemini-3.5-flash-lite"

    def _encode_image(self, image: Image.Image, format: str = "PNG") -> str:
        buffered = io.BytesIO()
        image.save(buffered, format=format)
        return base64.b64encode(buffered.getvalue()).decode("utf-8")

    def _find_first_ctest_box_pixels(
        self, image: Image.Image, near_x: Optional[int] = None, near_y: Optional[int] = None
    ) -> Optional[Tuple[int, int]]:
        """
        Пиксельно точный поиск первой серой рамки-ячейки C-Test в локальной области вокруг VLM-координат.
        Проверяет наличие светлой внутренней области ячейки, исключая ложные срабатывания на тексте и заголовках.
        """
        try:
            rgb_img = image.convert("RGB")
            w, h = rgb_img.size
            px = rgb_img.load()

            if near_x is not None and near_y is not None:
                y1 = max(0, near_y - int(h * 0.04))
                y2 = min(h - 10, near_y + int(h * 0.04))
                x1 = max(0, near_x - int(w * 0.05))
                x2 = min(w - 10, near_x + int(w * 0.05))
            else:
                y1, y2 = int(h * 0.50), int(h * 0.72)
                x1, x2 = int(w * 0.25), int(w * 0.75)

            min_run = max(12, int(w * 0.012))

            for y in range(y1, y2):
                run = 0
                run_start = 0
                for x in range(x1, x2):
                    r, g, b = px[x, y]
                    if abs(r - g) <= 8 and abs(g - b) <= 8 and 185 <= r <= 236:
                        if run == 0:
                            run_start = x
                        run += 1
                        if run >= min_run:
                            ir, ig, ib = px[
                                run_start + min_run // 2,
                                min(h - 1, y + max(4, int(h * 0.006)))
                            ]
                            if ir >= 240 and ig >= 240 and ib >= 240:
                                fx = run_start + int(w * 0.015)
                                fy = y + int(h * 0.013)
                                return fx, fy
                    else:
                        run = 0
        except Exception as e:
            logger.debug(f"Ошибка пиксельного поиска ячейки C-test: {e}")
        return None

    def _convert_box_to_pixels(self, action_dict: dict, screen_width: int, screen_height: int) -> ActionCommand:
        action_type = ActionType(action_dict.get("action", "CLICK"))
        reasoning = action_dict.get("reasoning", "")
        text = action_dict.get("text")
        key = action_dict.get("key")

        x = action_dict.get("x")
        y = action_dict.get("y")

        box = action_dict.get("box_2d")
        if box and len(box) == 4:
            ymin, xmin, ymax, xmax = box
            x_norm = (xmin + xmax) / 2.0
            y_norm = (ymin + ymax) / 2.0

            x = int(round((x_norm / 1000.0) * screen_width))
            y = int(round((y_norm / 1000.0) * screen_height))
        elif x is not None and y is not None:
            if x <= 1000 and y <= 1000 and (screen_width > 1000 or screen_height > 1000):
                x = int(round((x / 1000.0) * screen_width))
                y = int(round((y / 1000.0) * screen_height))

        audio_box = action_dict.get("audio_button_box")
        input_box = action_dict.get("input_field_box")
        start_box = action_dict.get("start_box")
        end_box = action_dict.get("end_box")
        end_x = action_dict.get("end_x")
        end_y = action_dict.get("end_y")

        if action_type == ActionType.LISTEN_AND_TRANSCRIBE and audio_box and len(audio_box) == 4:
            ymin, xmin, ymax, xmax = audio_box
            x = int(round(((xmin + xmax) / 2000.0) * screen_width))
            y = int(round(((ymin + ymax) / 2000.0) * screen_height))

        if action_type == ActionType.DRAG_AND_DROP:
            if start_box and len(start_box) == 4:
                ymin, xmin, ymax, xmax = start_box
                x = int(round((xmin / 1000.0) * screen_width))
                y = int(round(((ymin + ymax) / 2000.0) * screen_height))
            if end_box and len(end_box) == 4:
                ymin, xmin, ymax, xmax = end_box
                end_x = int(round((xmax / 1000.0) * screen_width))
                end_y = int(round(((ymin + ymax) / 2000.0) * screen_height))

        words_sequence = action_dict.get("words_sequence")

        return ActionCommand(
            action=action_type,
            x=x,
            y=y,
            end_x=end_x,
            end_y=end_y,
            text=text,
            words_sequence=words_sequence,
            key=key,
            start_box=start_box,
            end_box=end_box,
            audio_button_box=audio_box,
            input_field_box=input_box,
            reasoning=reasoning
        )

    def _robust_parse_json(self, raw_text: str) -> dict:
        text = raw_text.strip()

        # 1. Попытка извлечь чистый JSON блок между первой '{' и последней '}'
        start_idx = text.find("{")
        end_idx = text.rfind("}")
        if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
            candidate = text[start_idx:end_idx + 1]
            try:
                return json.loads(candidate)
            except Exception:
                pass

        # 2. Очистка markdown блоков ```json ... ```
        clean_text = text
        if clean_text.startswith("```"):
            clean_text = clean_text.split("\n", 1)[-1]
        if clean_text.endswith("```"):
            clean_text = clean_text.rsplit("```", 1)[0]
        clean_text = clean_text.strip()

        try:
            return json.loads(clean_text)
        except Exception:
            pass

        # 3. Эвристическое закрытие скобок при частичной генерации
        try:
            fixed = clean_text
            if fixed.count('"') % 2 != 0:
                fixed += '"'
            if not fixed.rstrip().endswith("}"):
                if "]" in fixed and not fixed.rstrip().endswith("]"):
                    fixed += "]"
                fixed += "}"
            return json.loads(fixed)
        except Exception:
            pass

        logger.warning(f"Не удалось распарсить JSON. Сырой ответ VLM:\n{raw_text[:500]}")
        raise ValueError(f"Не удалось распарсить JSON: {raw_text[:150]}")

    async def analyze_and_solve(self, image: Image.Image, screen_size: Tuple[int, int]) -> DecisionPlan:
        screen_w, screen_h = screen_size
        base64_full = self._encode_image(image, format="PNG")

        # Кроп центральной области с заданием (15%..85% по горизонтали, 35%..80% по вертикали)
        # Обеспечивает 100% чёткость шрифтов и пустых клеточек без сжатия и размытия
        crop_x1 = int(screen_w * 0.15)
        crop_y1 = int(screen_h * 0.35)
        crop_x2 = int(screen_w * 0.85)
        crop_y2 = int(screen_h * 0.80)
        crop_img = image.crop((crop_x1, crop_y1, crop_x2, crop_y2))
        base64_crop = self._encode_image(crop_img, format="PNG")

        prompt = (
            f"Экран {screen_w}x{screen_h}. "
            f"Изображение 1 — полный экран (ВСЕ координаты box_2d бери СТРОГО с Изображения 1!). "
            f"Изображение 2 — кроп центра (используй ТОЛЬКО для чтения букв и подсчёта пустых клеточек!). "
            f"В 'Read and Complete' строго следуй инструкциям Фазы 1 или Фазы 2!"
        )

        payload = {
            "system_instruction": {
                "parts": [{"text": SYSTEM_PROMPT}]
            },
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": "image/png",
                                "data": base64_full
                            }
                        },
                        {
                            "inline_data": {
                                "mime_type": "image/png",
                                "data": base64_crop
                            }
                        }
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.0,
                "maxOutputTokens": 8192,
                "thinkingConfig": {"thinkingBudget": 1024},
                "response_mime_type": "application/json"
            }
        }

        models_to_try = []
        for m in [self.model, "gemini-3-flash-preview", "gemini-3.5-flash", "gemini-3.5-flash-lite"]:
            if m and m not in models_to_try:
                models_to_try.append(m)

        data = None
        last_error = None

        try:
            for cur_model in models_to_try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{cur_model}:generateContent?key={self.api_key}"
                for attempt in range(2):
                    try:
                        async with httpx.AsyncClient(timeout=60.0, verify=settings.ssl_verify) as client:
                            response = await client.post(url, json=payload)
                            if response.status_code == 429:
                                logger.warning(
                                    f"Модель {cur_model} вернула HTTP 429 (Too Many Requests). "
                                    f"Немедленно переключаемся на следующую модель..."
                                )
                                break
                            if response.status_code == 503:
                                logger.warning(f"Модель {cur_model} вернула HTTP 503. Повтор через 2 сек...")
                                await asyncio.sleep(2.0)
                                continue
                            response.raise_for_status()
                            data = response.json()
                            break
                    except (httpx.ReadTimeout, httpx.ConnectTimeout) as e:
                        logger.warning(f"Таймаут VLM на модели {cur_model} (попытка {attempt + 1}/2): {e}")
                        last_error = e
                        await asyncio.sleep(1.0)
                    except Exception as e:
                        logger.warning(f"Ошибка запроса к {cur_model}: {e}")
                        last_error = e
                        break
                if data:
                    break

            if not data:
                if last_error:
                    raise last_error
                raise ValueError("Не получен ответ ни от одной модели Gemini")

            candidates = data.get("candidates", [])
            if not candidates:
                raise ValueError(f"Пустой ответ API: {data}")

            parts = candidates[0].get("content", {}).get("parts", [])
            text_content = "".join(p.get("text", "") for p in parts).strip()

            parsed = self._robust_parse_json(text_content)
            task_understanding = parsed.get("task_understanding", "")
            is_finished = parsed.get("is_test_finished", False)

            ctest_words = parsed.get("ctest_words", [])
            raw_actions = parsed.get("actions", [])

            # Обработка слов ctest_words: применяем ТОЛЬКО в Фазе 1 (когда модель выбрала COMPLETE_READING_PASSAGE или не задала actions).
            # В Фазе 2 (когда модель уже проверяет заполненный текст и вернула CLICK по SUBMIT или TYPE_TEXT исправления)
            # категорически запрещено перезаписывать actions!
            is_phase2_action = any(
                a.get("action") in ("CLICK", "TYPE_TEXT") for a in raw_actions
            ) and not any(a.get("action") == "COMPLETE_READING_PASSAGE" for a in raw_actions)

            if ctest_words and not is_phase2_action:
                validated_words = []
                for w in ctest_words:
                    if not isinstance(w, dict):
                        continue
                    p = re.sub(r"[^a-zA-Z]", "", w.get("prefix", "")).lower()
                    f = re.sub(r"[^a-zA-Z]", "", w.get("full_word", "")).lower()
                    m = re.sub(r"[^a-zA-Z]", "", w.get("missing", "")).lower()

                    # Математически точный срез: missing = full_word[len(prefix):]
                    if p and f.startswith(p):
                        m = f[len(p):]
                    elif not m and p and f:
                        if len(f) > len(p):
                            m = f[len(p):]

                    box_cnt = w.get("box_count")
                    if isinstance(box_cnt, list) and box_cnt:
                        box_cnt = box_cnt[0]
                    if box_cnt and isinstance(box_cnt, int) and box_cnt > 0:
                        m = m[:box_cnt]

                    w["missing"] = m
                    if m:
                        validated_words.append(w)

                extracted_missing = [w["missing"] for w in validated_words]
                logger.info(
                    f"Сформирована точная последовательность C-test ({len(extracted_missing)} слов): {extracted_missing}"
                )

                # Ищем координаты первой пустой ячейки текста для разового клика фокуса
                first_box = None
                for act in raw_actions:
                    if act.get("action") == "COMPLETE_READING_PASSAGE" and act.get("box_2d"):
                        first_box = act.get("box_2d")
                        break
                if not first_box and validated_words:
                    first_box = validated_words[0].get("box_2d")

                # Формируем единственное действие сквозного ввода слов с разовым кликом
                raw_actions = [
                    {
                        "action": "COMPLETE_READING_PASSAGE",
                        "box_2d": first_box,
                        "words_sequence": extracted_missing,
                        "reasoning": f"Естественный ввод {len(extracted_missing)} слов текста C-test с разовым кликом фокуса"
                    }
                ]
                logger.info(
                    "Фаза 1 C-test: Сформирован COMPLETE_READING_PASSAGE с разовым кликом фокуса. "
                    "Клик SUBMIT отложен до перепроверки на следующем шаге."
                )

            converted_actions: List[ActionCommand] = []
            for act in raw_actions:
                cmd = self._convert_box_to_pixels(act, screen_w, screen_h)
                if cmd.action == ActionType.COMPLETE_READING_PASSAGE:
                    snapped = self._find_first_ctest_box_pixels(image, near_x=cmd.x, near_y=cmd.y)
                    if snapped:
                        logger.info(
                            f"Пиксельная привязка первой ячейки C-test: VLM=({cmd.x}, {cmd.y}) -> Exact={snapped}"
                        )
                        cmd.x, cmd.y = snapped
                converted_actions.append(cmd)

            return DecisionPlan(
                task_understanding=task_understanding,
                is_test_finished=is_finished,
                actions=converted_actions
            )

        except Exception as e:
            logger.error(f"Ошибка VLM: {e}", exc_info=True)
            return DecisionPlan(
                task_understanding=f"Ошибка VLM: {str(e)}",
                is_test_finished=False,
                actions=[]
            )
