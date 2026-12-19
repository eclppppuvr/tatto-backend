"""Общие операции с изображениями (Pillow)."""
from __future__ import annotations

from io import BytesIO

THUMBNAIL_SIDE = 256


def make_thumbnail(image_bytes: bytes, side: int = THUMBNAIL_SIDE) -> bytes:
    """JPEG-миниатюра; прозрачность (если есть) заливается белым."""
    from PIL import Image

    with Image.open(BytesIO(image_bytes)) as image:
        image.thumbnail((side, side), Image.Resampling.LANCZOS)
        if image.mode in ("RGBA", "LA", "P"):
            rgba = image.convert("RGBA")
            flat = Image.new("RGB", rgba.size, (255, 255, 255))
            flat.paste(rgba, mask=rgba.getchannel("A"))
            image = flat
        else:
            image = image.convert("RGB")
        out = BytesIO()
        image.save(out, format="JPEG", quality=85, optimize=True)
        return out.getvalue()
