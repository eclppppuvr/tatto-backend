from __future__ import annotations

from .engine import AIEngine


def get_engine(name: str) -> AIEngine:
    """TB-04 добавит 'yandex', TB-05 — 'sd'."""
    if name == "stub":
        from .stub import StubEngine
        return StubEngine()
    if name == "opencv":
        from .opencv_engine import OpenCvEngine
        return OpenCvEngine()
    raise ValueError(f"Неизвестный AI_ENGINE: {name!r}")
