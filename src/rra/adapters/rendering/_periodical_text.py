"""정기 보고서의 쪽(HTML)과 한글 파일이 함께 쓰는 말과 글 조각 (ADR 0147)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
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
    pieces: tuple[tuple[str, bool], ...] = ()  # (글, 굵게) — 이으면 text 다


def marked(sheet: PeriodicalSheet, sentences: Sequence[Sentence]) -> list[Marked]:
    return [
        Marked(text, mark(sheet, s.sources), split_bold(text, s.bold))
        for s in sentences
        if (text := s.text.strip())
    ]


def split_bold(text: str, phrases: Iterable[str]) -> tuple[tuple[str, bool], ...]:
    """굵게 할 구절마다 처음 나온 자리에서 나눈다. 겹치는 구절은 앞의 것만."""
    spots: list[tuple[int, int]] = []
    for phrase in phrases:
        at = text.find(phrase) if phrase else -1
        if at >= 0 and all(at + len(phrase) <= a or b <= at for a, b in spots):
            spots.append((at, at + len(phrase)))
    out, last = [], 0
    for a, b in sorted(spots):
        out += [(text[last:a], False), (text[a:b], True)]
        last = b
    return tuple(p for p in [*out, (text[last:], False)] if p[0])


def rest(sheet: PeriodicalSheet, sources: Sequence[str], said: Sequence[Sentence]) -> str:
    """제목·큰 숫자의 출처 가운데 아래 글에 번호가 없는 것 — 글이 비어도 출처가 사라지지 않게."""
    told = {i for s in said if s.text.strip() for i in s.sources}
    return mark(sheet, [i for i in sources if i not in told])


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
    """표지 오른쪽 위 — 견본처럼 빈칸 둘로 띈다. 앞의 것은 줄지 않는 빈칸(HTML·SVG 가 하나로
    줄인다)."""
    parts = (sheet.kind_label, sheet.issue_label, sheet.period_label)
    return "\u00a0 ".join(p for p in parts if p)
