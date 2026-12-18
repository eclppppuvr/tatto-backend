"""Входные данные задач, упакованные в jobs.input_ref (TEXT).
Для extract в ТЗ указан голый S3-ключ, но название эскиза тоже нужно воркеру, поэтому пакуем JSON
(как и для generation/try-on, где input_ref составной). Голый ключ при чтении тоже принимается."""
from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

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


def sketch_id_for_job(job_id: UUID) -> str:
    """Детерминированный id эскиза: повтор задачи пишет в те же ключи и не плодит дубли."""
    return "sk_" + job_id.hex[:24]
