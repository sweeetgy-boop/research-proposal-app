"""정기 보고서의 쪽(HTML)과 한글 파일이 함께 쓰는 말과 글 조각 (ADR 0147)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from rra.domain.models.periodical_content import AiProposal, BigFigure, Highlight, NewsRow, Sentence
from rra.domain.models.periodical_sheet import PeriodicalSheet

GLANCE = {"weekly": "이번 주 한눈에", "monthly": "이달의 핵심"}
LEAD = "핵심 기사"
NEWS = "분야별 소식"
SOURCES = "출처"
AI_TAG = "AI 제안"


@dataclass(frozen=True)
class Marked:
    """문장 하나와 찍는 출처 번호 — "[1, 3]"."""

    text: str
    mark: str = ""


def marked(sheet: PeriodicalSheet, sentences: Sequence[Sentence]) -> list[Marked]:
    return [Marked(s.text.strip(), mark(sheet, s.sources)) for s in sentences if s.text.strip()]


def mark(sheet: PeriodicalSheet, sources: Sequence[str]) -> str:
    numbers = sorted({sheet.numbers[i] for i in sources if i in sheet.numbers})
    return f"[{', '.join(map(str, numbers))}]" if numbers else ""


def figure(f: BigFigure) -> tuple[str, str]:
    """(큰 글, 단위). 값이 없으면 짧은 낱말."""
    return (f.measure.value, f.measure.unit) if f.measure.value else (f.word, "")


def leads_to(sheet: PeriodicalSheet, h: Highlight) -> str:
    return f"→ {sheet.pages[h.id]}쪽" if h.id in sheet.pages else ""


def field(sheet: PeriodicalSheet, key: str) -> str:
    return sheet.field_labels.get(key, "")


def lane(sheet: PeriodicalSheet, row: NewsRow) -> str:
    return sheet.lane_labels.get(row.lane, "")


def meaning_heading(sheet: PeriodicalSheet, p: AiProposal) -> str:
    return p.heading or sheet.meaning_heading


def running(sheet: PeriodicalSheet) -> str:
    """쪽 위에 되풀이하는 제호."""
    return f"{sheet.masthead} {sheet.kind_label}".strip()


def cover_right(sheet: PeriodicalSheet) -> str:
    """표지 오른쪽 위 — "주간 · 제3호 · 2027년 1월 1주"."""
    parts = (sheet.kind_label, sheet.issue_label, sheet.period_label)
    return " · ".join(p for p in parts if p)
