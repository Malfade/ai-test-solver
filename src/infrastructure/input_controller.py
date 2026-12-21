import time
import random
import math
import subprocess
import pyautogui
from pynput.keyboard import Controller as PynputKeyboard
from src.domain.interfaces import IInputController
from src.domain.models import ActionCommand, ActionType
from src.config.settings import settings


class SafeInputController(IInputController):
    """
    Контроллер ввода с глубокой имитацией человеческого поведения:
    - Раздумья перед началом фразы и между предложениями
    - Паузы вспоминания букв внутри сложных слов
    - Случайные микро-запинки и естественный неравномерный ритм печати
    """
    def __init__(self):
        pyautogui.FAILSAFE = settings.failsafe_enabled
        pyautogui.PAUSE = 0.02
        self._pynput_kb = PynputKeyboard()

    def _ensure_english_layout(self) -> None:
        """
        Принудительно переключает раскладку на английскую (EN) перед вводом латинских букв,
        чтобы поля Duolingo не игнорировали кириллические символы.
        """
        try:
            subprocess.run(
                ["ibus", "engine", "xkb:us::eng"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.0
            )
        except Exception:
            pass

    def _smooth_move(self, target_x: int, target_y: int) -> None:
        """
        Плавное перемещение курсора мыши по кривой Безье с живым дрожанием руки
        """
        start_x, start_y = pyautogui.position()
        dist = math.hypot(target_x - start_x, target_y - start_y)
        if dist < 4:
            return

        duration = min(0.48, max(0.22, (dist / 1100.0) * 0.42))
        steps = max(22, int(duration * 60))

        # Легкая погрешность траектории
        ctrl_x = (start_x + target_x) / 2 + random.uniform(-dist * 0.15, dist * 0.15)
        ctrl_y = (start_y + target_y) / 2 + random.uniform(-dist * 0.15, dist * 0.15)

        dt = duration / steps
        for i in range(1, steps + 1):
            t = i / steps
            t_smooth = t * t * (3.0 - 2.0 * t)
            bx = (1 - t_smooth)**2 * start_x + 2 * (1 - t_smooth) * t_smooth * ctrl_x + t_smooth**2 * target_x
            by = (1 - t_smooth)**2 * start_y + 2 * (1 - t_smooth) * t_smooth * ctrl_y + t_smooth**2 * target_y
            pyautogui.moveTo(int(bx), int(by))
            time.sleep(dt)

        pyautogui.moveTo(target_x, target_y)

    def _human_type_text(self, text: str) -> None:
        """
        Имитация живого набора текста человеком с естественными раздумьями
        """
        is_short_word = len(text) <= 8
        total_len = len(text)

        for i, char in enumerate(text):
            # 1. Печатаем символ
            self._pynput_kb.type(char)

            # 2. Вычисляем паузу
            if is_short_word:
                # В задании Read and Complete (ячейки):
                # Браузер Duolingo автоматически переключает фокус на следующий квадратик.
                # Задержка 50-85 мс идеальна: символы не теряются и нет залипания фокуса!
                delay = random.uniform(0.05, 0.09)
            else:
                # Длинный текст (сочинение по картинке или аудирование):
                # В конце предложения (после точки/вопроса): пауза обдумывания следующей мысли (0.9 - 1.8 сек!)
                if char in ".!?":
                    delay = random.uniform(0.9, 1.8)
                # После запятой: короткая пауза в речи (0.4 - 0.7 сек)
                elif char in ",;":
                    delay = random.uniform(0.4, 0.7)
                # Между словами: пауза формулирования следующего слова (0.18 - 0.40 сек)
                elif char == " ":
                    delay = random.uniform(0.18, 0.40)
                    # Каждые 4-7 слов человек делает небольшую паузу "посмотреть на экран" (0.6 - 1.2 сек)
                    if random.random() < 0.18:
                        delay += random.uniform(0.5, 1.1)
                else:
                    # Обычные буквы: живой неравномерный ритм
                    delay = random.uniform(0.06, 0.14)
                    # Редкая заминка над сложной буквой
                    if random.random() < 0.08:
                        delay += random.uniform(0.15, 0.35)

            time.sleep(delay)

    def execute_action(self, command: ActionCommand) -> None:
        action = command.action

        if action == ActionType.CLICK:
            if command.x is not None and command.y is not None:
                self._smooth_move(command.x, command.y)
                # Человеческое прицеливание перед кликом: 0.15 - 0.35 сек
                time.sleep(random.uniform(0.15, 0.35))
                pyautogui.click()

            # Пауза после клика (глаза смотрят, что изменилось): 0.4 - 0.8 сек
            time.sleep(random.uniform(0.4, 0.8))

        elif action == ActionType.DOUBLE_CLICK:
            if command.x is not None and command.y is not None:
                self._smooth_move(command.x, command.y)
                time.sleep(random.uniform(0.12, 0.25))
                pyautogui.doubleClick()

            time.sleep(random.uniform(0.4, 0.7))

        elif action == ActionType.DRAG_AND_DROP:
            if command.x is not None and command.y is not None and command.end_x is not None and command.end_y is not None:
                # 1. Плавно наводим курсор на начало выделяемого фрагмента
                self._smooth_move(command.x, command.y)
                time.sleep(random.uniform(0.15, 0.25))

                # 2. Зажимаем левую кнопку мыши
                pyautogui.mouseDown(button='left')
                time.sleep(0.08)

                # 3. Плавно тянем выделение к концу фрагмента (drag)
                self._smooth_move(command.end_x, command.end_y)
                time.sleep(0.08)

                # 4. Отпускаем кнопку мыши
                pyautogui.mouseUp(button='left')
                time.sleep(random.uniform(0.3, 0.6))

        elif action == ActionType.COMPLETE_READING_PASSAGE:
            self._ensure_english_layout()
            # 1. Если переданы координаты первой ячейки — плавно наводим курсор и кликаем ОДИН раз,
            # чтобы гарантировать фокус на первой ячейке текста. Больше никаких кликов не делается!
            if command.x is not None and command.y is not None:
                self._smooth_move(command.x, command.y)
                time.sleep(random.uniform(0.12, 0.22))
                pyautogui.click()
                time.sleep(random.uniform(0.25, 0.45))

            # 2. Естественная пауза в начале: человек бегло читает первое предложение (0.6 - 1.1 сек)
            time.sleep(random.uniform(0.6, 1.1))

            if command.words_sequence:
                for idx, ending in enumerate(command.words_sequence):
                    # 3. Пауза обдумывания перед словом:
                    # Короткие слова (1-2 буквы): 0.30 - 0.55 сек
                    # Длинные слова (3+ буквы): 0.55 - 0.95 сек
                    is_long = len(ending) >= 3
                    think_delay = random.uniform(0.55, 0.95) if is_long else random.uniform(0.30, 0.55)

                    time.sleep(think_delay)

                    # 4. Живая печать букв с человеческой неравномерностью
                    for ch in ending:
                        if random.random() < 0.08:
                            time.sleep(random.uniform(0.10, 0.20))
                        self._pynput_kb.type(ch)
                        time.sleep(random.uniform(0.07, 0.13))

                    # 5. Короткая пауза после окончания слова (взгляд на экран / следующее слово)
                    time.sleep(random.uniform(0.20, 0.35))

            # 6. Пауза беглой проверки всего заполненного текста перед завершением шага (0.8 - 1.4 сек)
            time.sleep(random.uniform(0.8, 1.4))

        elif action == ActionType.TYPE_TEXT:
            if command.text:
                self._ensure_english_layout()
                if command.x is not None and command.y is not None:
                    self._smooth_move(command.x, command.y)
                    time.sleep(random.uniform(0.08, 0.16))
                    pyautogui.click()

                    # Пауза перед вводом: для коротких слов (клеточки C-test) — 0.18-0.35с, для сочинений — 0.6-1.2с
                    is_short = len(command.text) <= 5
                    pre_delay = random.uniform(0.18, 0.35) if is_short else random.uniform(0.6, 1.2)
                    time.sleep(pre_delay)

                # Естественный набор текста с паузами раздумий
                self._human_type_text(command.text)

                # После окончания набора слова или фразы:
                # Пауза перед переходом к следующему слову: для коротких слов — 0.20-0.35с, для длинных — 0.5-0.9с
                is_short = len(command.text) <= 5
                post_delay = random.uniform(0.20, 0.35) if is_short else random.uniform(0.5, 0.9)
                time.sleep(post_delay)

        elif action == ActionType.PRESS_KEY:
            key_to_press = command.key or command.text
            if key_to_press:
                time.sleep(random.uniform(0.15, 0.3))
                pyautogui.press(str(key_to_press).lower())
            time.sleep(random.uniform(0.3, 0.5))

        elif action == ActionType.HOTKEY:
            if command.key:
                keys = [k.strip().lower() for k in command.key.split("+")]
                pyautogui.hotkey(*keys)
            time.sleep(random.uniform(0.3, 0.5))

        elif action == ActionType.SCROLL:
            if command.scroll_amount:
                pyautogui.scroll(command.scroll_amount)
            time.sleep(random.uniform(0.4, 0.7))

        elif action == ActionType.WAIT:
            wait_time = command.wait_seconds or 1.0
            time.sleep(wait_time)

        elif action == ActionType.FINISH:
            pass

    def emergency_stop(self) -> None:
        for key in ["ctrl", "alt", "shift", "win"]:
            try:
                pyautogui.keyUp(key)
            except Exception:
                pass
