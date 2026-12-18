"""Локальное извлечение тёмной туши (OpenCV, без нейросетей): TB-03.
Идея и параметры по образцу командной наработки com/tattoo.py; код написан под интерфейс AIEngine."""
from __future__ import annotations

from io import BytesIO
from typing import Any, Mapping

from .engine import EngineNotAvailable, ImageResult, InvalidImageError

MODEL_NAME = "opencv-extraction"
MAX_SIDE = 1600              # длинная сторона рабочего изображения
MAX_PIXELS = 40_000_000      # защита от «бомб» распаковки
MIN_SIDE = 32

DEFAULT_PARAMS = {
    "threshold": 30,          # порог «потемнения» относительно кожи вокруг, 1..254
    "min_area": 8,            # минимальная площадь связной области (отсекает шум), px
    "background_size": 101,   # размер ядра оценки яркости кожи под рисунком, px (>= 3)
}


def _read_photo(data: bytes):
    import numpy as np
    from PIL import Image, ImageOps

    try:
        with Image.open(BytesIO(data)) as image:
            if image.width * image.height > MAX_PIXELS:
                raise InvalidImageError("Изображение слишком большое: максимум 40 Мп")
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
            if min(image.size) < MIN_SIDE:
                raise InvalidImageError("Минимальный размер изображения — 32 × 32 пикселя")
            return np.asarray(image).copy()
    except InvalidImageError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise InvalidImageError("Не удалось прочитать изображение") from exc


def _ink_mask(rgb, threshold: int, min_area: int, background_size: int):
    import cv2
    import numpy as np

    gray = cv2.GaussianBlur(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (3, 3), 0)
    # Закрытие оценивает яркость кожи под тёмными деталями; нормировка гасит плавные перепады света.
    k = background_size | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    skin = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)
    deficit = 255.0 * (skin.astype(np.float32) - gray) / np.maximum(skin, 1)
    local = (deficit >= threshold).astype(np.uint8) * 255
    count, labels, stats, _ = cv2.connectedComponentsWithStats(local, 8)
    keep = np.zeros(count, dtype=np.uint8)
    keep[1:] = (stats[1:, cv2.CC_STAT_AREA] >= min_area) * 255
    return keep[labels]


def _encode_png(array) -> bytes:
    from PIL import Image

    out = BytesIO()
    Image.fromarray(array).save(out, format="PNG", optimize=True)
    return out.getvalue()


class OpenCvEngine:
    name = "opencv"

    def extract_sketch(self, image: bytes, params: Mapping[str, Any] | None = None) -> ImageResult:
        import numpy as np

        p = {**DEFAULT_PARAMS, **(params or {})}
        if not 1 <= p["threshold"] <= 254 or p["min_area"] < 0 or p["background_size"] < 3:
            raise ValueError("Некорректные параметры обработки")
        rgb = _read_photo(image)
        mask = _ink_mask(rgb, p["threshold"], p["min_area"], p["background_size"])
        sketch = np.full_like(rgb, 255)
        sketch[mask > 0] = 0
        height, width = sketch.shape[:2]
        return ImageResult(png=_encode_png(sketch), width=width, height=height, model=MODEL_NAME)

    def generate_design(self, prompt: str, style: str) -> ImageResult:
        raise EngineNotAvailable("OpenCV-движок не умеет генерировать дизайн (TB-04)")

    def try_on(self, sketch_png: bytes, body_part: str, params: Mapping[str, Any] | None = None) -> ImageResult:
        raise EngineNotAvailable("OpenCV-движок не умеет примерку (TB-05)")
