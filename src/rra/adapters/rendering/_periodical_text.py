"""정기 보고서의 쪽(HTML)과 한글 파일이 함께 쓰는 말과 글 조각 (ADR 0147)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from rra.domain.models.periodical_content import (
    AiProposal,
    BigFigure,
    DayLine,
    DeepArticle,
    Highlight,
    NewsRow,
    Sentence,
    WeekRow,
)
from rra.domain.models.periodical_diagram import BeforeAfter, Diagram
from rra.domain.models.periodical_sheet import PeriodicalSheet

LEAD = "핵심 기사"
FLOW = "한 달의 흐름"
DEEP = "심층 주제"
PROPOSALS = "시사점과 과제 제안"
BASIS, WORK, USE = "근거", "할 일", "쓰임"
_COUNT = ("", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉", "열")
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


def glance(sheet: PeriodicalSheet) -> str:
    if sheet.kind == "weekly":
        return "이번 주 한눈에"
    count = len(sheet.content.highlights)
    return f"이달의 핵심 {_COUNT[count]} 가지" if 0 < count < len(_COUNT) else "이달의 핵심"


def week_name(week: WeekRow) -> str:
    """그 달의 몇째 주인가 — 목요일로 센다."""
    return f"{((week.start + timedelta(days=3)).day - 1) // 7 + 1}주"


def week_range(week: WeekRow) -> str:
    a, b = week.start, week.end
    return f"{a.month}. {a.day}.~{b.month}. {b.day}."


def day_name(week: WeekRow, line: DayLine) -> str:
    """그 달의 날이면 "14일", 앞뒤 달의 날이면 "11/30"."""
    if line.day is None:
        return ""
    own = line.day.month == (week.start + timedelta(days=3)).month
    return f"{line.day.day}일" if own else f"{line.day.month}/{line.day.day}"


def by_field(sheet: PeriodicalSheet, rows: Sequence[NewsRow]) -> list[tuple[str, list[NewsRow]]]:
    """분야별로 모은 소식 — 설정의 차례. 분야를 모르는 것은 맨 뒤."""
    keys = [*sheet.field_labels, *(r.field for r in rows if r.field not in sheet.field_labels)]
    groups = ((k, [r for r in rows if r.field == k]) for k in dict.fromkeys(keys))
    return [(field(sheet, k), found) for k, found in groups if found]


def split_dark(deep: DeepArticle) -> tuple[list[tuple[int, Diagram]], tuple[int, Diagram] | None]:
    """5쪽의 도해 — (밝은 바탕에 놓을 것, 어두운 상자에 놓을 첫 전후 비교). 번호는 1부터."""
    rows = list(enumerate(deep.diagrams, 1))
    dark = next((r for r in rows if isinstance(r[1], BeforeAfter)), None)
    return [r for r in rows if r is not dark], dark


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
