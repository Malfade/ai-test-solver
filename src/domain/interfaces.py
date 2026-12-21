from abc import ABC, abstractmethod
from typing import Callable, Tuple
from PIL.Image import Image
from src.domain.models import ActionCommand, DecisionPlan


class IScreenReader(ABC):
    """
    Интерфейс подсистемы захвата экрана
    """
    @abstractmethod
    def capture_screen(self) -> Tuple[Image, Tuple[int, int]]:
        """
        Возвращает объект изображения PIL и физические размеры экрана (width, height).
        """
        pass


class IInputController(ABC):
    """
    Интерфейс подсистемы эмуляции ввода (мышь и клавиатура)
    """
    @abstractmethod
    def execute_action(self, command: ActionCommand) -> None:
        """
        Выполняет атомарное действие над ОС.
        """
        pass

    @abstractmethod
    def emergency_stop(self) -> None:
        """
        Немедленно сбрасывает все зажатые клавиши и прерывает движения.
        """
        pass


class IEventListener(ABC):
    """
    Интерфейс подсистемы прослушивания горячих клавиш
    """
    @abstractmethod
    def start_listening(self, on_trigger: Callable[[], None], on_killswitch: Callable[[], None]) -> None:
        """
        Запускает фоновое прослушивание горячих клавиш.
        """
        pass

    @abstractmethod
    def stop_listening(self) -> None:
        """
        Останавливает перехват.
        """
        pass


class ITestSolver(ABC):
    """
    Интерфейс подсистемы анализа изображения и генерации решений
    """
    @abstractmethod
    async def analyze_and_solve(self, image: Image, screen_size: Tuple[int, int]) -> DecisionPlan:
        """
        Принимает скриншот и возвращает структурированный план действий.
        """
        pass
