"""보고서(세칙 별지 제6호서식 「연구완료 (중간) 보고서」)의 중간·완료 구분 (ADR 0106 덧붙임,
2026-12-21 소유자 결정).

한 서식을 중간 보고서와 완료 보고서가 함께 쓰고 서식 안에 둘을 가르는 칸이 없다 — 사용자가 과제
폴더에서
보고서를 붙일 때 "중간 보고서 / 완료 보고서"를 고르고, 고른 값은 문서 content 의 한
칸(`report_phase`)에
둔다(나중에 바꿀 수 있다). 판정 순서(`phase_of`):

1. 고른 값이 있으면 그대로.
2. 없으면(고르기가 생기기 전의 문서) 제목 규칙 — "중간"만 있으면 중간, "완료"·"최종"만 있으면 완료.
3. 제목으로 둘 다이거나 둘 다 없으면 알 수 없음(None) — 연구과제 홍보문 화면이 사용자에게 묻고,
고르면 그
   문서에도 저장한다(다음에 다시 묻지 않게).

공용 문서 경로(`POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`)는 `report_content` 로 그 칸을
정리한다 —
모르는 값은 거절, 보내지 않으면 지금 값을 둔다(문서 내용을 통째로 보내는 경로라 고른 값이 사라지지
않게).
순수 함수.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

ReportPhase = Literal["interim", "final"]
PHASES: tuple[ReportPhase, ...] = ("interim", "final")
PHASE_KEY = "report_phase"
REPORT_KIND = "report"
LABELS: dict[str, str] = {"interim": "중간 보고서", "final": "완료 보고서"}
BAD_PHASE = "보고서 종류는 '중간 보고서'·'완료 보고서' 가운데 하나입니다."
MAX_FIELD_CHARS = 5000  # 보고서 글 칸 하나의 글자 수 상한(문단 칸은 문단을 합친 길이)
LONG_FIELD = "보고서 칸 하나는 5,000자까지입니다."
HowFound = Literal["chosen", "title", "unknown"]


class ReportPhaseError(ValueError):
    """화면에 보일 문구를 담은 거절(422)."""


def chosen_phase(content: Mapping[str, Any] | None) -> ReportPhase | None:
    value = (content or {}).get(PHASE_KEY) if isinstance(content, Mapping) else None
    return value if value in PHASES else None  # type: ignore[return-value]


def title_phase(title: object) -> ReportPhase | None:
    """제목 규칙 — 고른 값이 없는 문서에만 쓴다."""
    flat = "".join(str(title or "").split())
    interim = "중간" in flat
    final = "완료" in flat or "최종" in flat
    if interim and not final:
        return "interim"
    if final and not interim:
        return "final"
    return None


def phase_of(
    content: Mapping[str, Any] | None, title: object
) -> tuple[ReportPhase | None, HowFound]:
    """(중간·완료·None, 어떻게 정했나)."""
    chosen = chosen_phase(content)
    if chosen is not None:
        return chosen, "chosen"
    by_title = title_phase(title)
    if by_title is not None:
        return by_title, "title"
    return None, "unknown"


def clean_phase(value: object) -> ReportPhase:
    if value not in PHASES:
        raise ReportPhaseError(BAD_PHASE)
    return value  # type: ignore[return-value]


def report_content(
    kind: str, submitted: Mapping[str, Any], current: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """공용 문서 경로의 정리 — 보고서가 아니면 그대로. 보고서면 `report_phase` 를 확인하고(모르는
    값은
    ReportPhaseError), 보내지 않았으면 지금 값을 둔다. 빈 값(None·"")을 보내면 지운다."""
    out = dict(submitted)
    if kind != REPORT_KIND:
        return out
    check_field_lengths(out.get("values"))
    if PHASE_KEY in out:
        value = out[PHASE_KEY]
        if value in (None, ""):
            out.pop(PHASE_KEY)
        else:
            out[PHASE_KEY] = clean_phase(value)
        return out
    kept = chosen_phase(current)
    if kept is not None:
        out[PHASE_KEY] = kept
    return out


def field_chars(value: object) -> int:
    """글 칸 하나의 글자 수 — 글은 그대로, 문단 목록은 문단 글자 수의 합."""
    if isinstance(value, str):
        return len(value)
    if isinstance(value, list):
        return sum(len(v) for v in value if isinstance(v, str))
    return 0


def check_field_lengths(values: object) -> None:
    """보고서 값의 글 칸마다 5,000자 상한 — 넘으면 ReportPhaseError(LONG_FIELD, 422)."""
    if not isinstance(values, Mapping):
        return
    for value in values.values():
        if field_chars(value) > MAX_FIELD_CHARS:
            raise ReportPhaseError(LONG_FIELD)
