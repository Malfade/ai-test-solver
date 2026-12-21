import asyncio
import time
import logging
from typing import Optional
from rich.console import Console

from src.domain.interfaces import IScreenReader, IInputController, ITestSolver, IEventListener
from src.domain.models import AgentState, ActionType, ActionCommand
from src.services.safety_guard import SafetyGuardService
from src.services.audio_listener import AudioListenerService
from src.config.settings import settings

logger = logging.getLogger(__name__)
console = Console()


class AgentOrchestrator:
    """
    Оркестратор и конечный автомат (State Machine) управления агентом
    """
    def __init__(
        self,
        screen_reader: IScreenReader,
        input_controller: IInputController,
        vision_solver: ITestSolver,
        hotkey_listener: IEventListener,
    ):
        self.screen_reader = screen_reader
        self.input_controller = input_controller
        self.vision_solver = vision_solver
        self.hotkey_listener = hotkey_listener
        self.audio_listener = AudioListenerService()

        self.state: AgentState = AgentState.IDLE
        self.safety_guard = SafetyGuardService((1920, 1080))
        self._is_running = False
        self._active_task: Optional[asyncio.Task] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def initialize(self, loop: asyncio.AbstractEventLoop):
        self._loop = loop
        self.hotkey_listener.start_listening(
            on_trigger=self.toggle_agent,
            on_killswitch=self.emergency_killswitch
        )
        console.print("[bold green]✓[/bold green] Агент готов к работе!")
        console.print(f"[cyan]Горячая клавиша запуска:[/cyan] {settings.hotkey_trigger}")
        console.print(f"[red]Kill-Switch (экстренный сброс):[/red] {settings.hotkey_killswitch}")

    def toggle_agent(self):
        if self.state == AgentState.IDLE:
            console.print("\n[bold yellow]⚡ Сигнал активации получен! Запуск цикла решения...[/bold yellow]")
            if self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(self.start_solving_loop(), self._loop)
        else:
            console.print("\n[bold yellow]⏸ Сигнал паузы: остановка агента...[/bold yellow]")
            self.stop()

    def emergency_killswitch(self):
        console.print("\n[bold red]🚨 СРАБОТАЛ KILL-SWITCH! Мгновенная блокировка всех действий.[/bold red]")
        self.state = AgentState.STOPPED
        self._is_running = False
        self.input_controller.emergency_stop()
        if self._active_task and not self._active_task.done():
            self._active_task.cancel()

    def stop(self):
        self.state = AgentState.IDLE
        self._is_running = False
        self.input_controller.emergency_stop()
        if self._active_task and not self._active_task.done():
            self._active_task.cancel()

    async def _handle_audio_task(self, cmd: ActionCommand, screen_size: tuple[int, int]) -> None:
        """
        Обработка задания 'Type what you hear':
        1. Клик по кнопке динамика для воспроизведения
        2. Запись аудио через PipeWire sink monitor
        3. Распознавание речи через Gemini Audio API
        4. Плавная печать услышанного в поле ввода
        """
        screen_w, screen_h = screen_size

        # 1. Клик по синей кнопке динамика
        console.print("[bold cyan]🔊 Нажимаем динамик для прослушивания аудио...[/bold cyan]")
        if cmd.x is not None and cmd.y is not None:
            self.input_controller.execute_action(ActionCommand(action=ActionType.CLICK, x=cmd.x, y=cmd.y))

        # 2. Запись звука динамиков (3.5 секунды)
        console.print("[dim]Запись звука из системы...[/dim]")
        audio_recorded = await self.audio_listener.record_audio(duration_sec=3.5)

        if not audio_recorded:
            console.print("[red]Не удалось записать аудиопоток[/red]")
            return

        # 3. Распознавание речи через Gemini
        console.print("[dim]Распознавание английской фразы через Gemini Audio...[/dim]")
        transcribed_text = await self.audio_listener.transcribe_audio()

        if not transcribed_text:
            console.print("[yellow]Не удалось распознать речь[/yellow]")
            return

        console.print(f"[bold green]Услышанный текст:[/bold green] '{transcribed_text}'")

        # 4. Вычисление координат поля ввода
        input_x, input_y = None, None
        if cmd.input_field_box and len(cmd.input_field_box) == 4:
            ymin, xmin, ymax, xmax = cmd.input_field_box
            input_x = int(round(((xmin + xmax) / 2000.0) * screen_w))
            input_y = int(round(((ymin + ymax) / 2000.0) * screen_h))

        # 5. Плавный ввод текста в поле с предварительной очисткой (Ctrl+A -> Backspace)
        if input_x is not None and input_y is not None:
            self.input_controller.execute_action(ActionCommand(action=ActionType.CLICK, x=input_x, y=input_y))
            # Очищаем поле на случай, если там уже был текст
            import pyautogui
            pyautogui.hotkey("ctrl", "a")
            time.sleep(0.05)
            pyautogui.press("backspace")
            time.sleep(0.1)

        type_cmd = ActionCommand(
            action=ActionType.TYPE_TEXT,
            text=transcribed_text,
            reasoning="Ввод распознанного предложения"
        )
        console.print(f"👉 [bold]TYPE_TEXT[/bold] — '{transcribed_text}'")
        self.input_controller.execute_action(type_cmd)

    async def _handle_audio_scenario(self, cmd: ActionCommand, screenshot, screen_size: tuple[int, int]) -> None:
        """
        Обработка задания 'Listen to the scenario and then answer questions':
        1. Если звук ещё проигрывается — записываем диалог (до 10-15 секунд)
        2. Передаём аудио + скриншот вопросов в Gemini
        3. Получаем ответы на каждый вопрос и плавно печатаем их
        4. Нажимаем SUBMIT
        """
        screen_w, screen_h = screen_size

        # Если кнопка воспроизведения доступна — нажимаем её
        if cmd.x is not None and cmd.y is not None:
            console.print("[bold cyan]▶️ Нажимаем кнопку воспроизведения сценария...[/bold cyan]")
            self.input_controller.execute_action(ActionCommand(action=ActionType.CLICK, x=cmd.x, y=cmd.y))

        console.print("[dim]Слушаем аудио-сценарий (запись 10 секунд)...[/dim]")
        audio_recorded = await self.audio_listener.record_audio(duration_sec=10.0)

        if not audio_recorded:
            console.print("[red]Не удалось записать аудиосценарий[/red]")
            return

        import io
        import base64
        buf = io.BytesIO()
        screenshot.save(buf, format="JPEG", quality=80)
        screenshot_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

        console.print("[dim]Анализ вопросов и формулирование ответов по сценарию...[/dim]")
        result = await self.audio_listener.transcribe_and_answer_questions(screenshot_b64)

        if not result or "answers" not in result:
            console.print("[yellow]Не удалось получить ответы по сценарию[/yellow]")
            return

        answers = result["answers"]
        for ans in answers:
            box = ans.get("box_2d")
            ans_text = ans.get("text", "")
            if not ans_text:
                continue

            field_x, field_y = None, None
            if box and len(box) == 4:
                ymin, xmin, ymax, xmax = box
                field_x = int(round(((xmin + xmax) / 2000.0) * screen_w))
                field_y = int(round(((ymin + ymax) / 2000.0) * screen_h))

            console.print(f"👉 [bold]TYPE_TEXT[/bold] — '{ans_text}' ({ans.get('reasoning', '')})")
            self.input_controller.execute_action(ActionCommand(
                action=ActionType.TYPE_TEXT,
                x=field_x,
                y=field_y,
                text=ans_text
            ))
            time.sleep(0.4)

        # Нажимаем SUBMIT
        submit_x = int(round(0.85 * screen_w))
        submit_y = int(round(0.85 * screen_h))
        time.sleep(0.6)
        console.print("👉 [bold]CLICK[/bold] @ SUBMIT — подтверждение всех ответов")
        self.input_controller.execute_action(ActionCommand(action=ActionType.CLICK, x=submit_x, y=submit_y))

    async def start_solving_loop(self):
        if self._is_running:
            return

        self._is_running = True
        step_count = 0

        try:
            while self._is_running:
                step_count += 1
                if settings.max_steps_per_run > 0 and step_count > settings.max_steps_per_run:
                    console.print("[yellow]Достигнут максимальный лимит шагов.[/yellow]")
                    break

                step_label = f"Шаг {step_count}" if settings.max_steps_per_run == 0 else f"Шаг {step_count} из {settings.max_steps_per_run}"
                console.print(f"\n[bold blue]─── {step_label} ───[/bold blue]")

                # 1. Захват экрана
                self.state = AgentState.CAPTURING
                screenshot, screen_size = self.screen_reader.capture_screen()
                self.safety_guard.update_screen_size(screen_size)

                # 2. Анализ и принятие решения
                self.state = AgentState.ANALYZING
                console.print("[dim]Анализ экрана и выбор ответа...[/dim]")
                plan = await self.vision_solver.analyze_and_solve(screenshot, screen_size)

                console.print(f"[green]Понимание задачи:[/green] {plan.task_understanding}")

                if plan.is_test_finished:
                    console.print("[bold green]🎉 Тест успешно завершен или определен финиш![/bold green]")
                    break

                if not plan.actions:
                    err_msg = str(plan.task_understanding).lower()
                    if "429" in err_msg or "quota" in err_msg or "не получен ответ" in err_msg:
                        console.print(f"[bold red]🚨 Ошибка квоты API: {plan.task_understanding}[/bold red]")
                        console.print("[yellow]Цикл решения остановлен, чтобы не сжигать лимиты. Проверьте API ключ или модель.[/yellow]")
                        self.stop()
                        break

                    console.print("[yellow]Внимание: Модель не сгенерировала действий. Пауза 2 сек...[/yellow]")
                    await asyncio.sleep(2.0)
                    continue

                # 3. Выполнение действий
                self.state = AgentState.EXECUTING
                for cmd in plan.actions:
                    if not self._is_running:
                        break

                    # Обработка аудирования (диктант)
                    if cmd.action == ActionType.LISTEN_AND_TRANSCRIBE:
                        await self._handle_audio_task(cmd, screen_size)
                        continue

                    # Обработка сценария с ответами на вопросы (Listen to the scenario)
                    if cmd.action == ActionType.LISTEN_AND_ANSWER:
                        await self._handle_audio_scenario(cmd, screenshot, screen_size)
                        continue

                    if not self.safety_guard.validate_command(cmd):
                        console.print(f"[red]Действие отклонено:[/red] {cmd}")
                        continue

                    coords = f" @ ({cmd.x}, {cmd.y})" if cmd.x is not None else ""
                    text_info = f" '{cmd.text}'" if cmd.text else ""
                    seq_info = f" [буквы: {cmd.words_sequence}]" if cmd.words_sequence else ""
                    console.print(f"👉 [bold]{cmd.action.value}[/bold]{coords}{text_info}{seq_info} — {cmd.reasoning or ''}")
                    self.input_controller.execute_action(cmd)

                    if cmd.action == ActionType.FINISH:
                        self._is_running = False
                        break

                await asyncio.sleep(0.05)

            if settings.max_steps_per_run > 0 and step_count >= settings.max_steps_per_run:
                console.print("[yellow]Достигнут максимальный лимит шагов за один сеанс.[/yellow]")

        except asyncio.CancelledError:
            logger.info("Цикл выполнения был отменен.")
        except Exception as e:
            logger.error(f"Непредвиденная ошибка в цикле агента: {e}", exc_info=True)
            self.state = AgentState.ERROR
        finally:
            self.stop()
            console.print("[bold cyan]Управление возвращено пользователю (Агент в ожидании).[/bold cyan]")
