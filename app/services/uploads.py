"""Валидация загруженного файла (TB-03 INT-1, §5.3): только JPEG/PNG по magic bytes, до 10 МБ."""
from __future__ import annotations

from dataclasses import dataclass

from ..domain.errors import (NoFileUploaded, PayloadTooLarge, UnsupportedMediaType, ValidationFailed)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_TITLE_LENGTH = 100
MAX_FILENAME_LENGTH = 255

_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"


@dataclass(frozen=True)
class ValidatedUpload:
    data: bytes
    ext: str
    content_type: str
    title: str | None


def detect_image_type(data: bytes) -> tuple[str, str] | None:
    """(расширение, MIME) по сигнатуре файла; заявленному клиентом Content-Type не доверяем."""
    if data.startswith(_PNG):
        return "png", "image/png"
    if data.startswith(_JPEG):
        return "jpg", "image/jpeg"
    return None


def _filename_ok(name: str | None) -> bool:
    if not name or len(name) > MAX_FILENAME_LENGTH or name in (".", ".."):
        return False
    return not any(ch in "/\\" or ord(ch) < 32 or ord(ch) == 127 for ch in name)


def validate_upload(filename: str | None, data: bytes | None, title: str | None) -> ValidatedUpload:
    if not data:
        raise NoFileUploaded()
    if not _filename_ok(filename):
        raise ValidationFailed("Некорректное имя файла")
    if len(data) > MAX_UPLOAD_BYTES:
        raise PayloadTooLarge()
    detected = detect_image_type(data)
    if detected is None:
        raise UnsupportedMediaType()
    title = (title or "").strip() or None
    if title and len(title) > MAX_TITLE_LENGTH:
        raise ValidationFailed(f"Название не длиннее {MAX_TITLE_LENGTH} символов")
    return ValidatedUpload(data=data, ext=detected[0], content_type=detected[1], title=title)
