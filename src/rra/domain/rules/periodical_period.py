"""정기 보고서의 기간과 이름 (ADR 0147) — 순수 함수. 오늘 날짜는 받는다.

주는 월요일~일요일이고 **목요일이 속한 달**의 것이다. 그 달의 몇 번째 목요일인가가 주의 차례다:
2027-01-04~10 은 "2027년 1월 1주", 2026-12-28~2027-01-03 은 "2026년 12월 5주".
달은 그 달에 드는 주를 모두 합친 것이다: 2026년 12월은 2026-11-30~2027-01-03.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, timedelta

from rra.domain.models.periodical import IssueKind, Period, SourceDate

KIND_LABELS: dict[str, str] = {"weekly": "주간", "monthly": "월간"}
THIS: dict[str, str] = {"weekly": "이번 주", "monthly": "이달"}  # 문구의 {period}
NOT_OVER = "아직 끝나지 않은 기간입니다. 끝난 주나 달을 골라 주십시오."
_WEEK = timedelta(days=7)
_ID = re.compile(r"weekly-(\d{4})(\d{2})(\d{2})|monthly-(\d{4})(\d{2})")


class PeriodRejected(ValueError):
    """고를 수 없는 기간. 글은 화면에 그대로 보인다."""


def period_of(kind: IssueKind, day: date) -> Period:
    """그 날이 든 주나 달."""
    try:
        if kind == "weekly":
            start = day - timedelta(days=day.weekday())
            return Period(kind=kind, start=start, end=start + timedelta(days=6))
        thursday = day + timedelta(days=3 - day.weekday())
        return _month(thursday.year, thursday.month)
    except (OverflowError, ValueError):
        raise PeriodRejected("고를 수 없는 날짜입니다.") from None


def _month(year: int, month: int) -> Period:
    """그 달의 첫 목요일이 든 주의 월요일부터 마지막 목요일이 든 주의 일요일까지."""
    first = date(year, month, 1)
    thursday = first + timedelta(days=(3 - first.weekday()) % 7)
    last = thursday + 4 * _WEEK
    if last.month != month:
        last -= _WEEK
    return Period(kind="monthly", start=thursday - timedelta(days=3), end=last + timedelta(days=3))


def previous(period: Period) -> Period:
    return period_of(period.kind, period.start - timedelta(days=1))


def default_period(kind: IssueKind, today: date) -> Period:
    """지난주·지난달 — 끝난 것 가운데 가장 새것. 그 달의 마지막 주가 다음 달 초에 끝나면 그 주가
    지나야 지난달이 된다(2026년 12월호는 2027-01-04 부터)."""
    return previous(period_of(kind, today))


def recent(kind: IssueKind, today: date, n: int) -> list[Period]:
    """끝난 기간 n 개 — 새것부터."""
    out = [default_period(kind, today)]
    while len(out) < n:
        out.append(previous(out[-1]))
    return out[:n]


def ended(period: Period, today: date) -> bool:
    return period.end < today


def month_of(period: Period) -> tuple[int, int]:
    """그 기간이 속한 (해, 달) — 첫 주의 목요일로 정한다."""
    day = period.start + timedelta(days=3)
    return day.year, day.month


def week_of_month(period: Period) -> int:
    return ((period.start + timedelta(days=3)).day - 1) // 7 + 1


def weeks_of(month: Period) -> list[Period]:
    """그 달에 드는 주 — 목요일이 그 달에 있는 주 4~5개."""
    n = ((month.end - month.start).days + 1) // 7
    return [period_of("weekly", month.start + i * _WEEK) for i in range(n)]


def label(period: Period) -> str:
    """ "2027년 1월 1주", "2026년 12월호"."""
    year, month = month_of(period)
    name = f"{year}년 {month}월"
    return f"{name} {week_of_month(period)}주" if period.kind == "weekly" else f"{name}호"


def range_label(period: Period) -> str:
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
    """이 기간에 드는지 판단할 만큼 날짜를 아는가 — 달까지만 아는 자료는 두 달에 걸치는 주가 있어
    월간에도 저절로 넣지 않는다."""
    return found.value is not None and found.precision == "day"


def within(found: SourceDate, period: Period) -> bool:
    return dated_well(found) and period.start <= found.value <= period.end


def may_be_within(found: SourceDate, period: Period) -> bool:
    """날짜를 다 알지는 못해도 이 기간의 것일 수 있는가 — 직접 넣은 자료를 밝히는 말을 고른다."""
    if found.value is None or found.precision != "month":
        return within(found, period)
    first = found.value.replace(day=1)
    last = (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    return first <= period.end and last >= period.start


def newest_first(ids: Iterable[str]) -> list[str]:
    """호 번호를 기간이 새것부터. 같은 날 끝나면 월간이 먼저."""
    known = [(p.end, p.kind == "monthly", i) for i in ids if (p := period_of_id(i)) is not None]
    return [i for _, _, i in sorted(known, reverse=True)]
