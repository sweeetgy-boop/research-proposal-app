"""누가 썼는지 기록 — 작업 문서 `meta.ai_model` (ADR 0146). 순수 함수.

    meta = with_ai_record(meta, {"tier": "light", "model": "…", "backup": False})

내용(`content`)이 아니라 meta 에 둔다: 직전 버전의 내용 모델은 모르는 칸을 거절하거나 버리지만
meta 는 그대로 간직하고, 공유 허용 목록(ADR 0125)은 적힌 meta 만 내보내므로 받은 사람에게 가지
않는다. 화면은 이 값을 쓰지 않는다("AI" 로만). 마지막으로 만든 것만 남긴다."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

META_KEY = "ai_model"
FIELDS = ("tier", "model", "backup")


def with_ai_record(
    meta: Mapping[str, Any] | None, made_by: Mapping[str, Any] | None
) -> dict[str, Any]:
    """made_by 가 없으면(AI 를 부르지 않았거나 모두 오류) 앞 기록을 지운다 — 지금 글과 맞지 않는
    기록을 남기지 않는다."""
    out = {k: v for k, v in (meta or {}).items() if k != META_KEY}
    if made_by:
        out[META_KEY] = {k: made_by.get(k) for k in FIELDS}
    return out
