from typing import Tuple
from mss import MSS
from PIL import Image
from src.domain.interfaces import IScreenReader
from src.config.settings import settings


class MSSScreenReader(IScreenReader):
    """
    Высокопроизводительный полноразмерный захват экрана.
    Возвращает оригинальный скриншот 1:1 без искажения пропорций,
    чтобы модель определяла координаты со 100% точностью.
    """
    def __init__(self, monitor_index: int = None):
        self.monitor_index = monitor_index or settings.monitor_index

    def capture_screen(self) -> Tuple[Image.Image, Tuple[int, int]]:
        with MSS() as sct:
            monitors = sct.monitors
            idx = min(self.monitor_index, len(monitors) - 1)
            monitor = monitors[idx]

            raw_img = sct.grab(monitor)
            pil_img = Image.frombytes("RGB", raw_img.size, raw_img.bgra, "raw", "BGRX")
            original_size = (monitor["width"], monitor["height"])

            return pil_img, original_size
