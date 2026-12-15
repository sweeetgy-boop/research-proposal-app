"""② 유사과제 화면 문구 — 내부 코드를 화면에 보이지 않게 한국어 문구로 (2026-10-28 레인 A)."""

from __future__ import annotations

JUDGED_BY_LABELS: dict[str, str] = {"argon": "AI", "local": "로컬 모델", "rule": "규칙"}

_JUDGMENT_MESSAGES: dict[str, str] = {
    "ai:argon": "AI가 대상·문제·방법이 실제로 같은지 판정했습니다 — '같다' 만 차단합니다.",
    "ai:local": "AI 판정에 실패해 로컬 모델이 판정했습니다 — '같다' 만 차단합니다.",
    "rule_fallback": "AI 판정 실패 — 규칙 기준",
    "off": "AI 판정 꺼짐 — 규칙 기준(점수·핵심 키워드)",
    "no_candidates": "판정할 유사과제 후보가 없습니다.",
}
# AI 가 대기 상한 안에 답하지 않았을 때(ADR 0089) — 기다린 까닭을 알린다
_STALL_MESSAGES: dict[str, str] = {
    "ai:local": "AI 응답이 늦어(대기 상한 초과) 로컬 모델이 판정했습니다 — '같다' 만 차단합니다.",
    "rule_fallback": "AI 응답이 늦어(대기 상한 초과) 규칙 기준으로 보였습니다",
}

_DIFF_SKIPS: dict[str, str] = {
    "no_similar_selected": (
        "유사함으로 고른 과제가 없어 활용 제안은 건너뜁니다. "
        "아래 차별화 과제안이 아이디어와 관련 연구로 방향을 제안합니다."
    ),
    "no_candidates": "차단·근접 유사과제가 없어 건너뛰었습니다.",
    "no_documents": "비교할 과제 문서를 읽지 못했습니다.",
    "parse_failed": "AI 응답을 해석하지 못했습니다 — 다시 시도하십시오.",
}

_REC_SKIPS: dict[str, str] = {
    "no_alerts_or_evidence": "비교할 과제·근거 자료가 없어 건너뛰었습니다.",
    "no_documents": "비교할 과제 문서를 읽지 못했습니다.",
    "parse_failed": "AI 응답을 해석하지 못했습니다 — 다시 시도하십시오.",
    "llm_failed": "AI 호출에 실패했습니다 — 다시 시도하십시오.",
}


def judgment_message(status: str, judged_by: str | None, *, stalled: bool = False) -> str:
    key = f"{status}:{judged_by}" if status == "ai" else status
    if stalled and key in _STALL_MESSAGES:
        return _STALL_MESSAGES[key]
    return _JUDGMENT_MESSAGES.get(key, _JUDGMENT_MESSAGES["off"])


def judgment_stalled(errors: object) -> bool:
    """JudgmentInfo.errors 에 AI 대기 상한 초과(argon:stall)가 있는가."""
    return any(str(e) == "argon:stall" for e in (errors or []))  # type: ignore[union-attr]


def differentiation_skip_label(reason: str | None) -> str | None:
    if not reason:
        return None
    return _DIFF_SKIPS.get(reason, "제안을 만들지 못했습니다 — 다시 시도하십시오.")


def recommendation_skip_label(reason: str | None) -> str | None:
    if not reason:
        return None
    return _REC_SKIPS.get(reason, "과제안을 만들지 못했습니다 — 다시 시도하십시오.")


def extraction_label(extraction: str, by: str | None) -> str:
    if extraction == "ai":
        who = JUDGED_BY_LABELS.get(by or "", "AI")
        return f"기존 과제 칸은 {who} 가 요약·초록 원문에서 뽑은 문장입니다(원문 밖 내용 없음)."
    return "기존 과제 칸은 요약·초록의 머리말 아래 문장입니다(AI 추출 실패 또는 꺼짐 — 규칙 기준)."


PENDING_JUDGMENT = "AI 판정 기다리는 중 — 먼저 규칙 기준(점수·핵심 키워드)으로 보입니다."

GATE_BLOCKING = (
    "겹치는 기존 과제를 확인해 주세요 — 확인란에 표시하거나, 실제로 관련 없는 과제는 그 행에서 "
    "[관련 없음] 을 고르십시오."
)
RELEASED_NOTE = "차단 과제를 모두 [관련 없음] 으로 골라 차단 경보를 풀었습니다."
