"""정기 보고서의 쪽(HTML)과 한글 파일이 함께 쓰는 말과 글 조각 (ADR 0147)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from rra.domain.models.periodical_content import (
    AiProposal,
    BigFigure,
    DayLine,
    DeepArticle,
    Highlight,
    NewsRow,
    PastNews,
    SeenElsewhere,
    Sentence,
    WeekRow,
)
from rra.domain.models.periodical_diagram import BeforeAfter, Diagram
from rra.domain.models.periodical_sheet import PeriodicalSheet
from rra.domain.rules.periodical_period import number_in_month

LEAD = "핵심 기사"
FLOW = "한 달의 흐름"
DEEP = "심층 주제"
PROPOSALS = "시사점과 과제 제안"
BASIS, WORK, USE = "근거", "할 일", "쓰임"
_COUNT = ("", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉", "열")
NEWS = "분야별 소식"
SOURCES = "출처"
AI_TAG = "AI 제안"
PAST, PAST_TAG = "최근 소식", "지난 소식"
AHEAD = "앞으로 볼 일정"
ELSEWHERE = {"lead": LEAD, "deep": DEEP}


@dataclass(frozen=True)
class Marked:
    """문장 하나와 찍는 출처 번호 — "[1, 3]"."""

    text: str
    mark: str = ""
    pieces: tuple[tuple[str, bool], ...] = ()  # (글, 굵게) — 이으면 text 다


def marked(sheet: PeriodicalSheet, sentences: Sequence[Sentence]) -> list[Marked]:
    """이어지는 문장의 출처가 같으면 견본처럼 마지막 문장에 한 번만 찍는다."""
    rows = [(s, text, mark(sheet, s.sources)) for s in sentences if (text := s.text.strip())]
    after = [*(m for _, _, m in rows[1:]), None]
    return [
        Marked(text, "" if m == later else m, split_bold(text, s.bold))
        for (s, text, m), later in zip(rows, after, strict=False)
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


_MAGNITUDE = re.compile(r"([\d.,]+)\s?([조억만천]+)")


def mark(sheet: PeriodicalSheet, sources: Sequence[str]) -> str:
    numbers = sorted({sheet.numbers[i] for i in sources if i in sheet.numbers})
    return f"[{', '.join(map(str, numbers))}]" if numbers else ""


def figure(f: BigFigure, *, apart: bool = False) -> tuple[str, str]:
    """(큰 글, 단위). 값이 없으면 짧은 낱말. "2.5조 원" 의 '조' 는 단위와 함께 작게 — 크게 두면
    한눈에의 숫자 칸을 넘는다. `apart` 는 "억 원" 처럼 띄운다."""
    value, unit = f.measure.value, f.measure.unit
    if not value:
        return f.word, ""
    if m := _MAGNITUDE.fullmatch(value):
        return m[1], f"{m[2]}{' ' if apart else ''}{unit}".strip()
    return value, unit


def glance(sheet: PeriodicalSheet) -> str:
    if sheet.kind == "weekly":
        return "이번 주 한눈에"
    count = len(sheet.content.highlights)
    return f"이달의 핵심 {_COUNT[count]} 가지" if 0 < count < len(_COUNT) else "이달의 핵심"


def week_name(week: WeekRow) -> str:
    """그 달의 몇째 주인가 — 1일이 든 주가 1주."""
    return f"{number_in_month(week.start)}주"


def week_range(week: WeekRow) -> str:
    a, b = week.start, week.end
    return f"{a.month}. {a.day}.~{b.month}. {b.day}."


def _own_month(week: WeekRow, line: DayLine) -> bool:
    return line.day is None or line.day.month == week.start.month


def other_month(weeks: Sequence[WeekRow]) -> bool:
    """앞뒤 달의 날이 있는가 — 있으면 날짜 칸을 넓힌다."""
    return any(not _own_month(w, x) for w in weeks for x in w.lines)


def day_name(week: WeekRow, line: DayLine) -> str:
    """그 달의 날이면 "14일", 앞뒤 달의 날이면 "11월 30일"."""
    if line.day is None:
        return ""
    own = _own_month(week, line)
    return f"{line.day.day}일" if own else f"{line.day.month}월 {line.day.day}일"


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


def see(sheet: PeriodicalSheet, e: SeenElsewhere) -> str:
    """다른 쪽에 쓴 소식이 있는 곳 — "핵심 기사 → 3쪽"."""
    return f"{ELSEWHERE[e.where]} → {sheet.see.get(e.where, '')}쪽"


def related(sheet: PeriodicalSheet, sources: Sequence[str]) -> str:
    """제목 아래의 "관련: 차량" — 처음 나온 소식의 것."""
    found = next((sheet.related[i] for i in sources if sheet.related.get(i)), "")
    return f"관련: {found}" if found else ""


def past_source(p: PastNews) -> str:
    """지난 소식의 출처 — 매체, 원래 날짜, 실렸던 호. 이번 호의 번호를 달지 않는다."""
    day = f"{p.published.year}. {p.published.month}. {p.published.day}." if p.published else ""
    shown = f"{p.issue_label}에 실림" if p.issue_label else ""
    return " · ".join(x for x in (p.outlet, day, shown) if x)


def grouped(sheet: PeriodicalSheet, sentences: Sequence[Sentence]) -> str:
    """본문 크기의 출처 번호 — 견본의 연구 칸."""
    return " ".join(f"{m.text} {m.mark}".strip() for m in marked(sheet, sentences))


def running(sheet: PeriodicalSheet) -> str:
    """쪽 위에 되풀이하는 제호."""
    return f"{sheet.masthead} {sheet.kind_label}".strip()


def cover_right(sheet: PeriodicalSheet) -> str:
    """표지 오른쪽 위 — 견본처럼 빈칸 둘로 띈다. 앞의 것은 줄지 않는 빈칸(HTML·SVG 가 하나로
    줄인다)."""
    parts = (sheet.kind_label, sheet.issue_label, sheet.period_label)
    return "\u00a0 ".join(p for p in parts if p)
