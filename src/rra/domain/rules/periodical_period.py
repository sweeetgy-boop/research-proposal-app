"""정기 보고서의 기간과 이름 (ADR 0147) — 순수 함수. 오늘 날짜는 받는다.

주는 월요일~일요일, 달은 1일~말일이다. 주간호의 이름만 **목요일이 속한 달**을 따른다. 그 달의 몇
번째 목요일인가가 차례다: 2027-01-04~10 은 "2027년 1월 1주", 2026-12-28~2027-01-03 은 "2026년 12월
5주". 월간은 달을 월~일로 자르고 첫 주와 마지막 주는 그 달의 날만 센다(`weeks_of`).
"""

from __future__ import annotations

import re
from calendar import monthrange
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Protocol

from rra.domain.models.periodical import IssueKind, Period, SourceDate

KIND_LABELS: dict[str, str] = {"weekly": "주간", "monthly": "월간"}
THIS: dict[str, str] = {"weekly": "이번 주", "monthly": "이달"}  # 문구의 {period}
NOT_OVER = "아직 끝나지 않은 기간입니다. 끝난 주나 달을 골라 주십시오."
KST = timezone(timedelta(hours=9))
_ID = re.compile(r"weekly-(\d{4})(\d{2})(\d{2})|monthly-(\d{4})(\d{2})")


class PeriodRejected(ValueError):
    """고를 수 없는 기간. 글은 화면에 그대로 보인다."""


def period_of(kind: IssueKind, day: date) -> Period:
    """그 날이 든 주나 달."""
    try:
        if kind == "weekly":
            start = day - timedelta(days=day.weekday())
            return Period(kind=kind, start=start, end=start + timedelta(days=6))
        return _month(day.year, day.month)
    except (OverflowError, ValueError):
        raise PeriodRejected("고를 수 없는 날짜입니다.") from None


def _month(year: int, month: int) -> Period:
    last = monthrange(year, month)[1]
    return Period(kind="monthly", start=date(year, month, 1), end=date(year, month, last))


def previous(period: Period) -> Period:
    return period_of(period.kind, period.start - timedelta(days=1))


def default_period(kind: IssueKind, today: date) -> Period:
    """지난주·지난달 — 끝난 것 가운데 가장 새것."""
    return previous(period_of(kind, today))


def recent(kind: IssueKind, today: date, n: int) -> list[Period]:
    """끝난 기간 n 개 — 새것부터."""
    out = [default_period(kind, today)]
    while len(out) < n:
        out.append(previous(out[-1]))
    return out[:n]


def ended(period: Period, today: date) -> bool:
    return period.end < today


def closing(kind: IssueKind, today: date) -> Period | None:
    """오늘이 말일인 달 — 기준 시각을 적고 미리 만들 수 있다."""
    period = period_of(kind, today)
    return period if kind == "monthly" and period.end == today else None


def as_of_label(at: str) -> str:
    """ "12월 31일 오전 기준" — 한국 시간."""
    when = datetime.fromisoformat(at).astimezone(KST)
    return f"{when.month}월 {when.day}일 {'오전' if when.hour < 12 else '오후'} 기준"


def month_of(period: Period) -> tuple[int, int]:
    """그 기간이 속한 (해, 달) — 주는 목요일로 정한다."""
    day = period.start + timedelta(days=3)
    return day.year, day.month


def week_of_month(period: Period) -> int:
    return ((period.start + timedelta(days=3)).day - 1) // 7 + 1


class Span(Protocol):
    """양 끝을 포함하는 날들."""

    @property
    def start(self) -> date: ...
    @property
    def end(self) -> date: ...


@dataclass(frozen=True)
class MonthWeek:
    """달을 월~일로 자른 한 도막 — 그 달의 날만."""

    number: int  # 그 달에서 몇째 도막. 주간호의 이름("12월 4주")과 다를 수 있다
    start: date
    end: date
    whole: Period  # 이 도막이 든 한 주 — 주간호의 기간

    @property
    def name(self) -> str:
        return f"{self.number}주"


def weeks_of(month: Period) -> list[MonthWeek]:
    """그 달의 4~6주. 2026년 12월은 1~6일, 7~13일, 14~20일, 21~27일, 28~31일."""
    out: list[MonthWeek] = []
    day = month.start
    while day <= month.end:
        whole = period_of("weekly", day)
        end = min(whole.end, month.end)
        out.append(MonthWeek(len(out) + 1, day, end, whole))
        day = end + timedelta(days=1)
    return out


def number_in_month(day: date) -> int:
    """그 날이 그 달의 몇째 도막에 드는가."""
    return (day.day - 1 + day.replace(day=1).weekday()) // 7 + 1


def label(period: Period) -> str:
    """ "2027년 1월 1주", "2026년 12월호"."""
    year, month = month_of(period)
    name = f"{year}년 {month}월"
    return f"{name} {week_of_month(period)}주" if period.kind == "weekly" else f"{name}호"


def range_label(period: Span) -> str:
    """ "2027. 1. 4. ~ 1. 10." — 해가 바뀌면 끝에도 해를 적는다."""
    a, b = period.start, period.end
    end = f"{b.month}. {b.day}."
    return f"{day_label(a)} ~ {f'{b.year}. {end}' if a.year != b.year else end}"


def day_label(day: date) -> str:
    return f"{day.year}. {day.month}. {day.day}."


def date_label(found: SourceDate) -> str:
    """자료의 날짜 — 아는 데까지만 적는다."""
    if found.value is None or found.precision is None:
        return ""
    if found.precision == "day":
        return day_label(found.value)
    if found.precision == "month":
        return f"{found.value.year}. {found.value.month}."
    return f"{found.value.year}."


def issue_id(period: Period) -> str:
    if period.kind == "weekly":
        return f"weekly-{period.start:%Y%m%d}"
    year, month = month_of(period)
    return f"monthly-{year:04d}{month:02d}"


def period_of_id(value: str) -> Period | None:
    """호 번호 → 기간. 꼴이 다르거나 월요일이 아니면 None."""
    m = _ID.fullmatch(value)
    if m is None:
        return None
    try:
        if m[1]:
            period = period_of("weekly", date(int(m[1]), int(m[2]), int(m[3])))
        else:
            period = _month(int(m[4]), int(m[5]))
    except (ValueError, OverflowError):
        return None
    return period if issue_id(period) == value else None


def dated_well(found: SourceDate) -> bool:
    """저절로 넣을 만큼 날짜를 아는가 — 달까지만 아는 자료는 주를 정할 수 없어 넣지 않는다."""
    return found.value is not None and found.precision == "day"


def within(found: SourceDate, period: Span) -> bool:
    """이 기간의 것이 확실한가. 달까지만 아는 자료는 그 달이 통째로 들 때."""
    if found.value is None or found.precision not in ("day", "month"):
        return False
    first, last = _known(found)
    return period.start <= first and last <= period.end


def _known(found: SourceDate) -> tuple[date, date]:
    if found.precision == "day":
        return found.value, found.value
    last = monthrange(found.value.year, found.value.month)[1]
    return found.value.replace(day=1), found.value.replace(day=last)


def latest(found: SourceDate) -> date:
    """그 날짜일 수 있는 가장 늦은 날 — 값이 있는 것만 묻는다."""
    if found.precision == "year":
        return date(found.value.year, 12, 31)
    return _known(found)[1]


def day_in_month(year: int, month: int, day: int) -> date:
    """그 달의 그 날. 없는 날이면 그 달의 끝."""
    return date(year, month, min(day, monthrange(year, month)[1]))


def may_be_within(found: SourceDate, period: Span) -> bool:
    """날짜를 다 알지는 못해도 이 기간의 것일 수 있는가 — 직접 넣은 자료를 밝히는 말을 고른다."""
    if found.value is None or found.precision != "month":
        return within(found, period)
    first, last = _known(found)
    return first <= period.end and last >= period.start


def newest_first(ids: Iterable[str]) -> list[str]:
    """호 번호를 기간이 새것부터. 같은 날 끝나면 월간이 먼저."""
    known = [(p.end, p.kind == "monthly", i) for i in ids if (p := period_of_id(i)) is not None]
    return [i for _, _, i in sorted(known, reverse=True)]
