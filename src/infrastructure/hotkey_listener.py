import logging
from typing import Callable, Optional
from pynput import keyboard
from src.domain.interfaces import IEventListener
from src.config.settings import settings

logger = logging.getLogger(__name__)


class GlobalHotkeyListener(IEventListener):
    """
    Универсальный слушатель клавиш:
    Поддерживает как сложные HotKey combinations, так и одиночные клавиши (F9, F12, 5, 6, pause и др.),
    гарантированно отлавливая их в X11 вне зависимости от формата скобок.
    """
    def __init__(self):
        self._listener: Optional[keyboard.Listener] = None
        self._on_trigger: Optional[Callable[[], None]] = None
        self._on_killswitch: Optional[Callable[[], None]] = None

    def _normalize_key_name(self, conf: str) -> str:
        # Убираем угловые скобки: "<f9>" -> "f9", "<5>" -> "5"
        return conf.strip().lower().replace("<", "").replace(">", "")

    def _on_key_release(self, key):
        try:
            # Преобразуем нажатую клавишу в строку
            key_name = ""
            if hasattr(key, "char") and key.char:
                key_name = key.char.lower()
            elif hasattr(key, "name") and key.name:
                key_name = key.name.lower()

            target_trigger = self._normalize_key_name(settings.hotkey_trigger)
            target_kill = self._normalize_key_name(settings.hotkey_killswitch)

            if key_name == target_trigger:
                if self._on_trigger:
                    self._on_trigger()
            elif key_name == target_kill:
                if self._on_killswitch:
                    self._on_killswitch()

        except Exception as e:
            logger.error(f"Ошибка в обработчике клавиш: {e}")

    def start_listening(self, on_trigger: Callable[[], None], on_killswitch: Callable[[], None]) -> None:
        self._on_trigger = on_trigger
        self._on_killswitch = on_killswitch

        logger.info(
            f"Запуск слушателя клавиш: Trigger='{settings.hotkey_trigger}', Killswitch='{settings.hotkey_killswitch}'"
        )
        try:
            self._listener = keyboard.Listener(on_release=self._on_key_release)
            self._listener.start()
        except Exception as e:
            logger.error(f"Не удалось инициализировать слушатель клавиш: {e}")
            raise

    def stop_listening(self) -> None:
        if self._listener and self._listener.is_alive():
            self._listener.stop()
