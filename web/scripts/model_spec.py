"""서버 모델 → OpenAPI 꼴의 명세 글. 화면마다의 `*_schema.py` 가 부른다 (ADR 0140·0147)."""

from __future__ import annotations

import json
from collections.abc import Iterable

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema


def _bare(value):
    """설명·제목 없이 모양만 — 설명 글을 고쳤다고 타입이 바뀌지 않게."""
    if isinstance(value, dict):
        # "title"·"description" 이라는 이름의 칸(값이 dict)은 남긴다
        return {
            k: _bare(v)
            for k, v in value.items()
            if not (k in ("title", "description") and isinstance(v, str))
        }
    return [_bare(v) for v in value] if isinstance(value, list) else value


def spec_text(
    name: str, sent: Iterable[type[BaseModel]], seen: Iterable[type[BaseModel]]
) -> str:
    """`sent` 는 화면이 보내는 모델, `seen` 은 응답에 담기는 모델."""
    pairs = [(m, "validation") for m in sent] + [(m, "serialization") for m in seen]
    _, schema = models_json_schema(pairs, ref_template="#/components/schemas/{model}")
    spec = {
        "openapi": "3.1.0",
        "info": {"title": name, "version": "1"},
        "paths": {},
        "components": {"schemas": _bare(schema["$defs"])},
    }
    return json.dumps(spec, ensure_ascii=False, indent=1, sort_keys=True)
