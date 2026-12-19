"""Входные данные задач, упакованные в jobs.input_ref (TEXT).
Для extract в ТЗ указан голый S3-ключ, но название эскиза тоже нужно воркеру, поэтому пакуем JSON
(как и для generation/try-on, где input_ref составной). Голый ключ при чтении тоже принимается."""
from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

from ..ai.engine import DESIGN_STYLES
from ..domain.errors import JobFailure


@dataclass(frozen=True)
class ExtractInput:
    raw_key: str
    title: str | None = None


def encode_extract_input(value: ExtractInput) -> str:
    return json.dumps({"raw_key": value.raw_key, "title": value.title}, ensure_ascii=False)


def decode_extract_input(input_ref: str) -> ExtractInput:
    if not input_ref.lstrip().startswith("{"):
        return ExtractInput(raw_key=input_ref)
    try:
        data = json.loads(input_ref)
        raw_key, title = data["raw_key"], data.get("title")
        if not isinstance(raw_key, str) or not raw_key or not (title is None or isinstance(title, str)):
            raise ValueError
        return ExtractInput(raw_key, title)
    except (ValueError, KeyError, TypeError):
        raise JobFailure("Некорректные входные данные задачи", "invalid_input") from None


@dataclass(frozen=True)
class GenerationInput:
    prompt: str
    style: str
    custom_style: str | None = None


def encode_generation_input(value: GenerationInput) -> str:
    return json.dumps({"prompt": value.prompt, "style": value.style, "custom_style": value.custom_style},
                      ensure_ascii=False)


def decode_generation_input(input_ref: str) -> GenerationInput:
    try:
        data = json.loads(input_ref)
        prompt, style, custom_style = data["prompt"], data["style"], data.get("custom_style")
        if (not isinstance(prompt, str) or not 1 <= len(prompt) <= 500 or
                not isinstance(style, str) or style not in DESIGN_STYLES or
                not (custom_style is None or isinstance(custom_style, str) and 1 <= len(custom_style) <= 100) or
                (style == "custom") != (custom_style is not None)):
            raise ValueError
        return GenerationInput(prompt, style, custom_style)
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise JobFailure("Некорректные входные данные задачи", "invalid_input") from None


def sketch_id_for_job(job_id: UUID) -> str:
    """Детерминированный id эскиза: повтор задачи пишет в те же ключи и не плодит дубли."""
    return "sk_" + job_id.hex[:24]
