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


TRYON_BODY_PARTS = ("arm", "leg", "back", "chest", "shoulder", "calf", "wrist", "neck")


@dataclass(frozen=True)
class TryOnInput:
    sketch_id: str
    body_part: str
    params: dict[str, float]


def encode_tryon_input(value: TryOnInput) -> str:
    return json.dumps({"sketch_id": value.sketch_id, "body_part": value.body_part, "params": value.params})


def decode_tryon_input(input_ref: str) -> TryOnInput:
    try:
        data = json.loads(input_ref)
        sketch_id, body_part, params = data["sketch_id"], data["body_part"], data.get("params", {})
        limits = {"scale": (0.1, 5), "rotation": (-180, 180), "opacity": (0, 1),
                  "offset_x": (-100, 100), "offset_y": (-100, 100)}
        import re
        if (not isinstance(sketch_id, str) or not re.fullmatch(r"sk_[0-9a-f]{24}", sketch_id) or
                body_part not in TRYON_BODY_PARTS or not isinstance(params, dict)):
            raise ValueError
        normalized = {key: float(params.get(key, 1.0 if key in ("scale", "opacity") else 0.0))
                      for key in limits}
        if any(not low <= value <= high for value, (low, high) in
               ((normalized[key], limits[key]) for key in limits)):
            raise ValueError
        return TryOnInput(sketch_id, body_part, normalized)
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise JobFailure("Некорректные входные данные задачи", "invalid_input") from None


def tryon_id_for_job(job_id: UUID) -> str:
    return "ty_" + job_id.hex[:24]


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
