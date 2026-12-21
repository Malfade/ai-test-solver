import logging
from typing import Tuple
from src.domain.models import ActionCommand, ActionType

logger = logging.getLogger(__name__)


class SafetyGuardService:
    """
    Enterprise-уровень защиты: валидация действий, предотвращение неконтролируемого поведения
    """
    def __init__(self, screen_size: Tuple[int, int]):
        self.max_x, self.max_y = screen_size

    def update_screen_size(self, screen_size: Tuple[int, int]):
        self.max_x, self.max_y = screen_size

    def validate_command(self, command: ActionCommand) -> bool:
        """
        Проверяет команду на допустимость параметров и безопасность
        """
        # 1. Проверка координат в пределах экрана
        if command.action in (ActionType.CLICK, ActionType.DOUBLE_CLICK, ActionType.DRAG_AND_DROP):
            if command.x is None or command.y is None:
                logger.warning(f"Команда {command.action} пропущена: отсутствуют координаты X, Y")
                return False

            if not (0 <= command.x <= self.max_x and 0 <= command.y <= self.max_y):
                logger.error(
                    f"Нарушение безопасности: координаты ({command.x}, {command.y}) "
                    f"выходят за границы экрана ({self.max_x}, {self.max_y})"
                )
                return False

            if command.action == ActionType.DRAG_AND_DROP:
                if command.end_x is not None and not (0 <= command.end_x <= self.max_x):
                    return False
                if command.end_y is not None and not (0 <= command.end_y <= self.max_y):
                    return False

            if command.action == ActionType.COMPLETE_READING_PASSAGE:
                if not command.words_sequence:
                    logger.warning("COMPLETE_READING_PASSAGE отклонён: пустой words_sequence")
                    return False

        # 2. Проверка текста и координат ввода
        if command.action == ActionType.TYPE_TEXT:
            if not command.text:
                return False
            if command.x is not None and not (0 <= command.x <= self.max_x):
                logger.error(f"TYPE_TEXT X выходит за границы: {command.x}")
                return False
            if command.y is not None and not (0 <= command.y <= self.max_y):
                logger.error(f"TYPE_TEXT Y выходит за границы: {command.y}")
                return False
            # Защита от непреднамеренной отправки системных управляющих последовательностей
            if len(command.text) > 5000:
                logger.warning("Слишком длинный текст для ввода, обрезка.")
                command.text = command.text[:5000]

        # 3. Запрет потенциально деструктивных системных комбинаций клавиш
        if command.action in (ActionType.HOTKEY, ActionType.PRESS_KEY) and command.key:
            forbidden_keys = ["ctrl+alt+del", "ctrl+w", "alt+f4", "super"]
            key_clean = command.key.lower().replace(" ", "")
            if key_clean in forbidden_keys:
                logger.error(f"Блокировка опасной комбинации клавиш: {command.key}")
                return False

        return True
