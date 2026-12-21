import asyncio
import signal
import sys
import logging
from rich.console import Console
from rich.panel import Panel

from src.infrastructure.screen_reader import MSSScreenReader
from src.infrastructure.input_controller import SafeInputController
from src.infrastructure.vision_solver import VLMVisionSolver
from src.infrastructure.hotkey_listener import GlobalHotkeyListener
from src.services.orchestrator import AgentOrchestrator
from src.config.settings import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
console = Console()


def check_environment():
    """
    Диагностика окружения Linux (Wayland / X11)
    """
    session_type = settings.model_config.get("env_file") # placeholder
    import os
    xdg_session = os.getenv("XDG_SESSION_TYPE", "unknown").lower()
    if xdg_session == "wayland":
        console.print(Panel(
            "[bold yellow]Предупреждение: Обнаружена сессия Wayland.[/bold yellow]\n"
            "В чистом Wayland глобальный перехват клавиатуры и синтетический ввод могут быть ограничены ОС.\n"
            "Если горячие клавиши или клики не срабатывают, запустите терминал через XWayland или используйте сессию X11.",
            title="[bold red]Окружение системы[/bold red]",
            border_style="yellow"
        ))


async def main():
    check_environment()

    console.print(Panel(
        "[bold cyan]AI Test Solver Desktop Agent (Enterprise Edition)[/bold cyan]\n"
        "Автономный агент для прохождения тестов с контролем экрана, клавиатуры и мыши.",
        border_style="cyan"
    ))

    # Сборка зависимостей (IoC / Dependency Injection)
    screen_reader = MSSScreenReader()
    input_controller = SafeInputController()
    vision_solver = VLMVisionSolver()
    hotkey_listener = GlobalHotkeyListener()

    orchestrator = AgentOrchestrator(
        screen_reader=screen_reader,
        input_controller=input_controller,
        vision_solver=vision_solver,
        hotkey_listener=hotkey_listener
    )

    loop = asyncio.get_running_loop()
    orchestrator.initialize(loop)

    # Обработка Graceful Shutdown (SIGINT, SIGTERM)
    stop_event = asyncio.Event()

    def shutdown_signal():
        console.print("\n[yellow]Получен сигнал завершения. Очистка ресурсов...[/yellow]")
        orchestrator.stop()
        hotkey_listener.stop_listening()
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown_signal)
        except NotImplementedError:
            pass

    console.print(
        "[bold magenta]Управление:[/bold magenta]\n"
        f"  • Нажмите [bold]{settings.hotkey_trigger}[/bold] в любом окне (Глобальная горячая клавиша)\n"
        "  • Или нажмите [bold]Enter[/bold] прямо здесь в терминале (Старт / Пауза)\n"
        f"  • Экстренный сброс: [bold]{settings.hotkey_killswitch}[/bold] или Ctrl+C"
    )

    # Фоновое чтение консоли для гарантированного управления в Wayland
    async def console_input_loop():
        loop = asyncio.get_running_loop()
        while not stop_event.is_set():
            try:
                line = await loop.run_in_executor(None, sys.stdin.readline)
                if not line:
                    break
                orchestrator.toggle_agent()
            except Exception:
                break

    console_task = None
    if sys.stdin.isatty():
        console_task = asyncio.create_task(console_input_loop())

    await stop_event.wait()
    if console_task:
        console_task.cancel()
    console.print("[bold green]Агент успешно остановлен.[/bold green]")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
