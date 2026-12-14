"""② 유사과제 표의 판정·관련도·기본 선택 규칙 (2026-10-28 밤 레인 A, ADR 0039) — 순수 함수.

- 판정 칸은 AI 같음 판정을 따른다: 같다 → 차단, 일부 겹침 → 근접, 다르다 → 관련 낮음. AI 판정이
  오기 전(또는 실패)에는 규칙 판정(점수 + 핵심 키워드)을 "규칙 기준" 으로 보인다: 규칙 차단 → 차단,
  아니면 근접.
- 관련도는 reranker 점수 하나만 쉬운 말로: 높음(≥ 0.8) · 보통(≥ 0.5 = 규칙 차단 하한) · 낮음.
  e5 유사도는 철도 문서끼리 0.85~0.86 에 몰려 뜻이 없어 화면에 보이지 않는다.
  reranker 가 없으면 관련도도 없다.
- 기본 선택(ADR 0054, similar_choice.default_choice): AI 가 같다·일부 겹침으로 본 행은
  [유사함], 다르다로 본 행은 [관련 없음] 을 미리 고른다. 차단 게이트는 그대로 — 차단 행을
  모두 [관련 없음] 으로 골라야만 풀린다(같다 행의 기본 선택은 [유사함] 이라 차단을 풀지 않는다).
- 과제안 근거 행(basis_alerts): 유효 선택(제안자 선택, 없으면 AI 기본 선택)이 [유사함] 인 행이
  있으면 그 행만, 없으면 유효 선택이 [관련 없음] 이 아닌 행.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from rra.domain.models import OverlapAlert
from rra.domain.rules.similar_choice import (
    UNRELATED,
    default_choice,
    effective_choice,
    effective_similar,
)

BLOCKING, NEAR, LOW = "blocking", "near", "low"
LEVEL_LABELS: dict[str, str] = {BLOCKING: "차단", NEAR: "근접", LOW: "관련 낮음"}
_VERDICT_LEVEL: dict[str, str] = {"same": BLOCKING, "partial": NEAR, "different": LOW}
BASIS_LABELS: dict[str, str] = {"ai": "AI 판정", "rule": "규칙 기준"}

RELEVANCE_HIGH = 0.8
RELEVANCE_MID = 0.5
RELEVANCE_LABELS: dict[str, str] = {"high": "높음", "mid": "보통", "low": "낮음"}


def judgment_level(alert: OverlapAlert) -> tuple[str, str]:
    """(판정 단계, 근거) — 근거 ai 는 AI 같음 판정, rule 은 규칙 판정(AI 판정 전·실패·상위 밖)."""
    verdict = getattr(alert, "judgment", None)
    if verdict in _VERDICT_LEVEL:
        return _VERDICT_LEVEL[verdict], "ai"
    return (BLOCKING if alert.blocking else NEAR), "rule"


def relevance_level(score: float | None) -> str | None:
    """reranker 점수 → 높음·보통·낮음 (없으면 None)."""
    if score is None:
        return None
    if score >= RELEVANCE_HIGH:
        return "high"
    if score >= RELEVANCE_MID:
        return "mid"
    return "low"


def default_choices(alerts: Iterable[OverlapAlert]) -> dict[str, str]:
    """AI 판정의 기본 선택 — doc_id → similar(같다·일부 겹침) | unrelated(다르다)."""
    out: dict[str, str] = {}
    for a in alerts:
        choice = default_choice(a)
        if choice is not None:
            out[a.doc_id] = choice
    return out


def basis_alerts(alerts: Sequence[OverlapAlert], choices: Mapping[str, str]) -> list[OverlapAlert]:
    """과제안(차별화 과제 추천)의 비교 대상 행. 유효 [유사함] 이 있으면 그것만, 없으면 유효 선택이
    [관련 없음] 이 아닌 행 (제안자 [관련 없음]·고르지 않은 AI "다르다" 를 뺀다)."""
    similar = effective_similar(alerts, choices)
    if similar:
        return similar
    return [a for a in alerts if effective_choice(a, choices) != UNRELATED]


def folded(alert: OverlapAlert) -> bool:
    """기본 목록에서 접는 행인가 (ADR 0081) — 표시만 바꾼다. 접는 행: ① 관련도 점수와 겹친 핵심어가
    모두 표시 하한에 못 미치는 행(`weak`) ② AI 가 "다르다" 로 봤고 겹친 핵심어가 없고 관련도가
    '낮음' 인 행. 차단 행·AI 가 같다/일부 겹침으로 본 행·제안자가 [유사함] 으로 고른 행은 접지
    않는다."""
    if alert.blocking or getattr(alert, "rule_blocking", None):
        return False
    verdict = getattr(alert, "judgment", None)
    if verdict in ("same", "partial") or getattr(alert, "choice", None) == "similar":
        return False
    if getattr(alert, "weak", False):
        return True
    # 점수는 표시 하한을 넘지만 근거가 없는 행: AI 가 "다르다" 로 봤고, 겹친 핵심어가 하나도 없고,
    # 관련도가 '낮음'(보통 미만)이다 — 세 신호가 모두 낮은 관련을 가리킨다 (2026-12-14 운영 확인:
    # 무관한 행이 점수 0.22~0.49 로 남았다). 재순위 점수가 없으면(모델 없음) 접지 않는다
    score = getattr(alert, "rerank_score", None)
    return (
        verdict == "different"
        and not getattr(alert, "keywords", None)
        and score is not None
        and score < RELEVANCE_MID
    )


WHY_NO_KEYWORDS = "겹친 핵심어 없음 — 글 전체의 뜻이 비슷하다고 계산되어 나온 자료입니다"
WHY_THIN = "제목과 몇 줄뿐인 기록이라 판단 근거가 적습니다"


def why_line(alert: Any) -> str:
    """이 행이 왜 목록에 나왔는지 한 줄 (ADR 0081). 겹친 핵심어가 있으면 그것을, 없으면 유사도
    계산만으로 나왔다는 사실을 그대로 적는다. 핵심어는 모델·제안자가 만든 글(비신뢰)."""
    words = list(getattr(alert, "keywords", []) or [])
    parts = [f"겹친 핵심어: {', '.join(words)}" if words else WHY_NO_KEYWORDS]
    if getattr(alert, "thin", False):
        parts.append(WHY_THIN)
    return " · ".join(parts)


def research_view(row: Any, *, picked: bool = False) -> dict[str, Any]:
    """② 관련 연구 행의 표시 범위·이유 (ADR 0083) — 유사과제 표와 같은 규칙이다. 관련 연구에는 차단·
    AI 판정이 없으므로 접는 조건은 `weak`(재순위 점수와 겹친 핵심어가 모두 표시 하한 미만) 하나이고,
    제안자가 [차별화에 참고] 로 고른 행(picked)은 접지 않는다. 순서·건수는 바꾸지 않는다."""
    rel = relevance_level(getattr(row, "rerank_score", None))
    return {
        "fold": bool(getattr(row, "weak", False)) and not picked,
        "why": why_line(row),
        "match": getattr(row, "match", "") or "",
        "widened": bool(getattr(row, "widened", False)),
        "relevance": rel,
        "relevance_label": RELEVANCE_LABELS.get(rel or "", None),
    }


def level_view(alert: OverlapAlert) -> dict[str, Any]:
    """화면용 판정·관련도 칸 (views.alerts_payload 가 붙인다)."""
    level, basis = judgment_level(alert)
    rel = relevance_level(getattr(alert, "rerank_score", None))
    return {
        "fold": folded(alert),
        "why": why_line(alert),
        "match": getattr(alert, "match", "") or "",
        "widened": bool(getattr(alert, "widened", False)),
        "pinned": bool(getattr(alert, "pinned", False)),
        "level": level,
        "level_label": LEVEL_LABELS[level],
        "level_basis": basis,
        "level_basis_label": BASIS_LABELS[basis],
        "relevance": rel,
        "relevance_label": RELEVANCE_LABELS.get(rel or "", None),
    }
