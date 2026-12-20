"""유사과제 엔진 조립 공용 도우미 (ADR 0094·0095) — 밑줄 모듈이라 기능으로 세지 않는다.

REST ② 와 같은 조립(`build_precheck(judge=True)` + `apply_overlap_switches`)을 보는 사람의 저장소
(`parts.repository(principal)` — 공용 계정은 internal 제외)마다 하나씩 만든다. 판정 기준·검색 방식은
그대로다. 제안서 검토(feasibility)와 연구계획서(plans)가 함께 쓴다.

    overlap = overlap_engine(parts)
    alerts = await overlap(request, principal)   # 엔진 결과(OverlapAlert, 행 순서 그대로)
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Any

OverlapEngine = Callable[[Any, Any], Awaitable[Sequence[Any]]]


def overlap_engine(parts: Any) -> OverlapEngine:
    """(제안 입력, 보는 사람) → 엔진 결과. 엔진은 처음 부를 때 만든다 — 공용 계정용(internal 제외
    저장소)과 그 밖, 둘만 만든다(요청마다 새로 만들지 않는다)."""
    from rra.composition import apply_overlap_switches, build_precheck

    prechecks: dict[str, Any] = {}

    def precheck_for(principal: Any) -> Any:
        key = "guest" if getattr(principal, "kind", None) == "guest" else "all"
        if key not in prechecks:
            found = build_precheck(
                parts.settings,
                repo=parts.repository(principal),
                judge=True,
                llm=parts.llm,
                local_slot=parts.local_slot,
                keyword_source=getattr(parts.live_search, "keywords", None),
            )
            prechecks[key] = apply_overlap_switches(
                found, parts.settings, local_slot=parts.local_slot
            )
        return prechecks[key]

    async def overlap(req: Any, principal: Any) -> Sequence[Any]:
        return (await precheck_for(principal).run(req, ai=True)).alerts

    return overlap
