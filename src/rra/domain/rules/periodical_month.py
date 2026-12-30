"""월간의 재료 (ADR 0147) — 확정한 주간호 모으기, 빠진 주, 흐름표의 뼈대. 순수 함수."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from rra.domain.models.periodical import (
    Issue,
    LaneResult,
    MadeFrom,
    NewsItem,
    OtherPlace,
    Period,
    WeekChoice,
)
from rra.domain.models.periodical_content import DayLine, MonthlyContent, WeekRow
from rra.domain.rules import periodical_items as found_items
from rra.domain.rules import periodical_period as periods

UNDECIDED = "확정한 주간호가 없는 주가 있습니다. 주마다 새로 찾을지 빼고 진행할지 골라 주십시오."


def week_ids(period: Period) -> dict[str, Period]:
    """이 달에 드는 주간호의 번호 → 그 주."""
    return {periods.issue_id(w): w for w in periods.weeks_of(period)}


def missing(period: Period, fixed: Collection[str]) -> list[Period]:
    """확정한 주간호가 없는 주."""
    return [w for i, w in week_ids(period).items() if i not in fixed]


def choices(issue: Issue, fixed: Collection[str]) -> list[WeekChoice]:
    """빠진 주마다 담당자가 고른 것 — 아직 고르지 않았으면 빈칸."""
    chosen = {w.start: w for w in issue.weeks}
    return [chosen.get(w.start, WeekChoice(start=w.start)) for w in missing(issue.period, fixed)]


def refilled(issue: Issue) -> str:
    """확정한 주간호가 없어 새로 찾은 주를 밝히는 글. 없거나 아직 찾지 않았으면 빈칸."""
    found = {w.start for w in issue.weeks if w.choice == "find"} if issue.lanes else set()
    names = [f"{n}주" for n, w in enumerate(periods.weeks_of(issue.period), 1) if w.start in found]
    return f"{'·'.join(names)}는 확정한 주간호가 없어 자료를 새로 찾았습니다." if names else ""


def collect(
    weeklies: Sequence[Issue], days: int
) -> tuple[list[NewsItem], list[LaneResult], list[MadeFrom]]:
    """확정한 주간호가 고른 소식 — 두 호에 실린 같은 소식은 하나로."""
    items: list[NewsItem] = []
    lanes: dict[str, LaneResult] = {}
    for week in sorted(weeklies, key=lambda w: w.period.start):
        for item in week.items:
            if item.id not in week.picks:
                continue
            at = next((n for n, i in enumerate(items) if found_items.same(i, item, days)), None)
            if at is None:
                items.append(item)
            else:
                items[at] = _merged(items[at], item)
        for lane in week.lanes:
            lanes[lane.lane] = add_lane(lanes.get(lane.lane), lane)
    made = [MadeFrom(issue=w.id, number=w.number, edition=w.edition) for w in weeklies]
    return items, list(lanes.values()), made


def _merged(a: NewsItem, b: NewsItem) -> NewsItem:
    also = [*a.also, *b.also]
    if found_items.link_key(a.url) != found_items.link_key(b.url):
        also.append(OtherPlace(outlet=b.outlet, url=b.url))
    also = [x for n, x in enumerate(also) if x not in also[:n]]
    more = [f for f in b.facts if f not in a.facts]
    return a.model_copy(
        update={
            "also": also[: found_items.MAX_ALSO],
            "facts": [*a.facts, *more][: found_items.MAX_FACTS],
            "summary": a.summary or b.summary,
            "field": a.field or b.field,
        }
    )


def add_lane(a: LaneResult | None, b: LaneResult) -> LaneResult:
    if a is None:
        return b
    failed = [*a.failed, *(f for f in b.failed if f not in a.failed)]
    return LaneResult(
        lane=a.lane,
        asked=list(dict.fromkeys([*a.asked, *b.asked])),
        failed=failed,
        capped=list(dict.fromkeys([*a.capped, *b.capped])),
        **{
            k: getattr(a, k) + getattr(b, k)
            for k in ("found", "no_date", "outside", "merged", "over")
        },
    )


def add_lanes(a: Sequence[LaneResult], b: Sequence[LaneResult]) -> list[LaneResult]:
    out = {x.lane: x for x in a}
    for x in b:
        out[x.lane] = add_lane(out.get(x.lane), x)
    return list(out.values())


def with_weeks(
    content: MonthlyContent, issue: Issue, items: Mapping[str, NewsItem]
) -> MonthlyContent:
    """흐름표의 주·주간호 번호·날짜는 앱이 적는다 — 글을 쓴 쪽이 적어 온 것은 쓰지 않는다."""
    numbers = {m.issue: m.number for m in issue.made_from}
    rows = {w.start: w for w in content.flow.weeks}
    weeks = []
    for name, week in week_ids(issue.period).items():
        row = rows.get(week.start)
        number = numbers.get(name)
        weeks.append(
            WeekRow(
                start=week.start,
                end=week.end,
                issue=f"제{number}호" if number else "",
                lines=[_dated(x, items) for x in row.lines] if row else [],
            )
        )
    return content.model_copy(update={"flow": content.flow.model_copy(update={"weeks": weeks})})


def _dated(line: DayLine, items: Mapping[str, NewsItem]) -> DayLine:
    first = next((items[i] for i in line.text.sources if i in items), None)
    known = first is not None and first.published.precision == "day"
    return line.model_copy(update={"day": first.published.value if known else None})
