"""월간의 재료 (ADR 0147) — 확정한 주간호 모으기, 빠진 주, 흐름표의 뼈대. 순수 함수."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from datetime import date, timedelta

from rra.domain.models.periodical import (
    Issue,
    LaneResult,
    MadeFrom,
    NewsItem,
    OtherPlace,
    Period,
    WeekChoice,
)
from rra.domain.models.periodical_content import (
    DayLine,
    MonthlyContent,
    WeeklyContent,
    WeekRow,
)
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_choice as choice
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_items as found_items
from rra.domain.rules import periodical_period as periods
from rra.domain.rules.periodical_period import MonthWeek, Span

UNPROVEN = "쓴 글이 자료로 확인되지 않아 빠졌습니다"
UNDECIDED = "확정한 주간호가 없는 주가 있습니다. 주마다 새로 찾을지 빼고 진행할지 골라 주십시오."
WAITING = (
    "아직 확정되지 않은 주가 있습니다: {names}. 새로 찾을지 빼고 진행할지 고르거나 그 주의 "
    "주간호를 확정한 뒤, [다시 찾기]를 눌러 주십시오."
)


CHANGED = (
    "재료로 쓴 주간호 {week}({edition}판)가 그 뒤 바뀌었습니다: {what}. [주간호 모으기]에서 다시 "
    "모으거나 그대로 두기를 골라 주십시오."
)


def week_ids(period: Period) -> dict[str, MonthWeek]:
    """이 달에 하루라도 드는 주간호의 번호 → 그 달의 도막. 두 달에 걸친 주는 양쪽 달의 재료다."""
    return {periods.issue_id(w.whole): w for w in periods.weeks_of(period)}


def missing(period: Period, fixed: Collection[str]) -> list[MonthWeek]:
    """확정한 주간호가 없는 주."""
    return [w for i, w in week_ids(period).items() if i not in fixed]


def choices(issue: Issue, fixed: Collection[str]) -> list[WeekChoice]:
    """빠진 주마다 담당자가 고른 것 — 아직 고르지 않았으면 빈칸."""
    chosen = {w.start: w for w in issue.weeks}
    return [chosen.get(w.start, WeekChoice(start=w.start)) for w in missing(issue.period, fixed)]


def refilled(issue: Issue) -> str:
    """확정한 주간호가 없어 새로 찾은 주를 밝히는 글. 없거나 아직 찾지 않았으면 빈칸."""
    names = _names(issue, {w.start for w in issue.weeks if w.choice == "find" and w.looked})
    return f"{names}는 확정한 주간호가 없어 자료를 새로 찾았습니다." if names else ""


def _names(issue: Issue, starts: Collection[date]) -> str:
    return "·".join(w.name for w in periods.weeks_of(issue.period) if w.start in starts)


def waiting(issue: Issue) -> list[MonthWeek]:
    """이 호에 아직 담지 않은 주 — 확정한 주간호로 모으지도, 새로 찾지도, 빼기로 하지도 않았다.
    아직 모으지 않은 호는 무엇이 빠졌는지 모른다."""
    if issue.kind != "monthly" or not issue.found_at:
        return []
    done = {m.issue for m in issue.made_from}
    settled = {w.start for w in issue.weeks if w.choice == "skip" or (w.choice and w.looked)}
    return [
        w for i, w in week_ids(issue.period).items() if i not in done and w.start not in settled
    ]


def waiting_text(issue: Issue) -> str:
    names = _names(issue, {w.start for w in waiting(issue)})
    return WAITING.format(names=names) if names else ""


def state_of(week: Issue | None) -> str:
    """주간호의 지금 — 그대로 두기로 한 뒤에 또 바뀌었는지 견준다."""
    return "gone" if week is None else f"{week.published}:{week.status}"


def changed(issue: Issue, now: Mapping[str, Issue | None]) -> dict[str, str]:
    """재료로 모은 뒤에 달라진 주간호 → 무엇이 달라졌는가. 그대로 두기로 한 것은 뺀다. `now` 는
    지금의 주간호(읽을 수 없거나 없으면 None)."""
    out = {}
    for m in issue.made_from:
        week = now.get(m.issue)
        if m.kept and m.kept == state_of(week):
            continue
        if week is None:
            out[m.issue] = "지금은 읽을 수 없습니다"
        elif week.published != m.edition:
            out[m.issue] = f"새 판({week.published}판)이 나왔습니다"
        elif week.status != "fixed":
            out[m.issue] = "다시 고치는 중입니다"
    return out


def changed_text(issue: Issue, found: Mapping[str, str]) -> list[str]:
    weeks = week_ids(issue.period)
    return [
        CHANGED.format(
            week=periods.label(weeks[m.issue].whole) if m.issue in weeks else m.issue,
            edition=m.edition,
            what=found[m.issue],
        )
        for m in issue.made_from
        if m.issue in found
    ]


def collect(
    weeklies: Sequence[Issue], period: Period, alike: found_items.Sameness
) -> tuple[list[NewsItem], list[LaneResult], list[MadeFrom]]:
    """확정한 주간호가 고른 소식 — 두 호에 실린 같은 소식은 하나로. 두 달에 걸친 주간호에서는
    발행일이 이 달인 것만 담는다. 달도 모르는 것은 담되 기간 밖으로 적는다."""
    items: list[NewsItem] = []
    lanes: dict[str, LaneResult] = {}
    for week in sorted(weeklies, key=lambda w: w.period.start):
        weights = _weights(week)
        for item in week.items:
            if item.id not in week.picks or not _of_month(item, period):
                continue
            item = found_items.nameless(item)  # 전에 확정한 호의 제목
            update = {
                "outside": not periods.within(item.published, period),
                "weight": weights.get(item.id, 0),
            }
            item = item.model_copy(update=update)
            at = next((n for n, i in enumerate(items) if _again(i, item, alike)), None)
            if at is None:
                items.append(item)
            else:
                items[at] = _merged(items[at], item)
        for lane in week.lanes:
            if not (period.start <= week.period.start and week.period.end <= period.end):
                own = [i for i in week.items if i.lane == lane.lane and i.origin != "entered"]
                own = [i for i in own if _of_month(i, period)]
                lane = lane.model_copy(update={"found": len(own)})
            lanes[lane.lane] = add_lane(lanes.get(lane.lane), lane)
    made = [MadeFrom(issue=w.id, number=w.number, edition=w.edition) for w in weeklies]
    return items, list(lanes.values()), made


def _of_month(item: NewsItem, period: Period) -> bool:
    known = item.published.value is not None and item.published.precision in ("day", "month")
    return not known or periods.may_be_within(item.published, period)


def _weights(week: Issue) -> dict[str, int]:
    """그 주간호가 소식마다 둔 무게 — 핵심 기사, 다음이 '이번 주 한눈에'."""
    if not isinstance(week.content, WeeklyContent):
        return {}
    out = {i: 1 for h in week.content.highlights for i in h.title.sources}
    lead = week.content.lead.title.sources or [week.lead]
    return out | {i: 2 for i in lead if i}


def unused_leads(issue: Issue) -> list[tuple[NewsItem, str]]:
    """이달의 핵심이나 흐름표에 실리지 않은 그 주의 핵심 소식과 그 까닭."""
    content, plan = issue.content, issue.plan
    if not isinstance(content, MonthlyContent):
        return []
    front = {i for h in content.highlights for s in (h.title, *h.body) for i in s.sources}
    flow = {i for w in content.flow.weeks for x in w.lines for i in x.text.sources}
    chosen = {i for h in plan.highlights if h.id in plan.picks for i in h.items} if plan else set()
    chosen |= {i for t in plan.topics if t.id == plan.topic for i in t.items} if plan else set()
    lowered = {i for x in issue.lowered if x.line for i in x.line.text.sources}
    out = []
    for item in (i for i in issue.items if i.weight == 2):
        if item.id not in issue.picks:
            out.append((item, "고른 소식에서 빠져 있습니다"))
            continue
        if content.highlights and item.id not in front:
            why = UNPROVEN if item.id in chosen else "고르지 않았습니다"
            out.append((item, f"이달의 핵심에 없습니다({why})"))
        if any(w.lines for w in content.flow.weeks) and item.id not in flow:
            why = "쪽이 넘쳐 내렸습니다" if item.id in lowered else UNPROVEN
            out.append((item, f"흐름표에 없습니다({why})"))
    return out


def picks(
    done: Issue,
    before: Issue,
    collected: int,
    found: int,
    weeks: Sequence[WeekChoice],
    cfg: PeriodicalSettings,
) -> list[str]:
    """글감 — 확정한 주간호가 고른 소식(`done.items` 의 앞 `collected` 건) 모두와, 새로 찾은 소식(그
    뒤로 `found` 건까지)에서는 빠진 주마다의 기본 선택. 담당자가 뺀 것은 다시 넣지 않는다."""
    fresh = done.items[collected:found]
    auto = [i.id for i in done.items[:collected]]
    spans = {w.start: w for w in periods.weeks_of(done.period)}
    ids = [f.id for f in fields.written_fields(cfg, done)]
    for w in weeks:
        if w.choice == "find" and (week := spans.get(w.start)):
            own = [i for i in fresh if periods.within(i.published, week)]
            auto += choice.default_picks(own, cfg, ids, 1)
    have, seen = {i.id for i in done.items}, {i.id for i in before.items}
    kept = [p for p in before.picks if p in have]
    return kept + [i for i in auto if not (before.picks and i in seen) and i not in kept]


def _again(a: NewsItem, b: NewsItem, alike: found_items.Sameness) -> bool:
    if found_items.entered_by_hand(a) and found_items.entered_by_hand(b):  # 두 주에 넣은 같은 기사
        return found_items.page_key(a.url) == found_items.page_key(b.url)
    return alike.same(a, b)


def _merged(a: NewsItem, b: NewsItem) -> NewsItem:
    """한 줄로 — 수와 요약은 대표 자료의 것만 둔다. 다른 매체의 수에 대표의 출처가 붙지 않게."""
    if b.summary and not a.summary:
        a, b = b, a
    also = [*a.also, *b.also]
    if found_items.link_key(a.url) != found_items.link_key(b.url):
        also.append(OtherPlace(outlet=b.outlet, url=b.url))
    also = [x for n, x in enumerate(also) if x not in also[:n]]
    update = {
        "also": also[: found_items.MAX_ALSO],
        "field": a.field or b.field,
        "weight": max(a.weight, b.weight),
    }
    return a.model_copy(update=update)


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
    content: MonthlyContent,
    issue: Issue,
    items: Mapping[str, NewsItem],
    known: Collection[tuple[date, str]] = (),
) -> MonthlyContent:
    """흐름표의 주·주간호 번호·날짜는 앱이 적는다 — 글을 쓴 쪽이 적어 온 것은 쓰지 않는다. 날짜는
    발행일이고, 그 일이 일어난 날은 자료에서 확인한 것(`known` — `event_days`)만 쓴다. 그 주의
    소식이 아닌 줄은 뺀다(사람이 고친 글은 그 전에 `misplaced` 로 거절한다)."""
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
                lines=[
                    x.model_copy(update=_dated(x, week, items, known))
                    for x in (row.lines if row else ())
                    if not _elsewhere(x, week, items, known)
                ],
            )
        )
    return content.model_copy(update={"flow": content.flow.model_copy(update={"weeks": weeks})})


def event_days(content: object) -> set[tuple[date, str]]:
    """자료에서 확인한 "그 일이 일어난 날" — (날, 소식)."""
    if not isinstance(content, MonthlyContent):
        return set()
    lines = [x for w in content.flow.weeks for x in w.lines if x.happened and x.day]
    return {(x.day, i) for x in lines for i in x.text.sources}


def told_days(
    content: MonthlyContent, items: Mapping[str, NewsItem], known: Collection[tuple[date, str]]
) -> tuple[set[tuple[date, str]], list[tuple[str, str]]]:
    """담당자가 적은 "일어난 날" 가운데 그 소식의 수(`facts`)로 확인되는 것과, 처음 적었는데
    확인되지 않는 줄 [(자리, 글)]. 이미 확인해 둔 날(`known`)은 출처만 바꾼 것일 수 있어 거절하지
    않는다."""
    sure, unsure = set(), []
    before = {day for day, _ in known}
    for row in content.flow.weeks:
        for line in row.lines:
            if not (line.happened and line.day) or _event_day(line, known):
                continue
            told = {i for i in line.text.sources if i in items and _tells(items[i], line.day)}
            sure |= {(line.day, i) for i in told}
            if not told and line.day not in before:
                unsure.append((f"flow.{row.start.isoformat()}", line.text.text))
    return sure, unsure


def _tells(item: NewsItem, day: date) -> bool:
    """이 소식의 글에 이 날이 있었는가. 달이 없는 "4일" 은 발행일의 달로, 발행일보다 뒤의 날이면
    바로 앞 달로도 읽는다("지난 30일"). "4일 동안" 은 날이 아니다."""
    if any(names_day(f.text, day) for f in item.facts):
        return True
    out = item.published
    if out.value is None or out.precision != "day":
        return False
    first = out.value.replace(day=1)
    before = (first - timedelta(days=1)).replace(day=1)
    if day.replace(day=1) != first and (day.replace(day=1) != before or day.day <= out.value.day):
        return False
    span = rf"(?<!\d){day.day}일\s?(?:간|동안|이내|이상|안에|만에|뒤|후)"
    if re.search(span, f"{item.title}\n{item.summary}"):
        return False
    said = (f"{day.day}일", f"지난 {day.day}일")
    return any(f.text in said and not f.conditions for f in item.facts)


def _event_day(line: DayLine, known: Collection[tuple[date, str]]) -> bool:
    return line.happened and any((line.day, i) in known for i in line.text.sources)


def _dated(
    line: DayLine,
    week: Span,
    items: Mapping[str, NewsItem],
    known: Collection[tuple[date, str]],
) -> dict[str, object]:
    if _event_day(line, known) and week.start <= line.day <= week.end:
        return {}
    return {"day": _day(line, week, items), "happened": False}


_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september",
           "october", "november", "december")  # fmt: skip


def names_day(text: str, day: date) -> bool:
    """자료가 이 날을 적었는가 — "1월 14일"·"2031. 1. 14."·"14 January". 해를 적었으면 그 해라야."""
    y, m, d = day.year, day.month, day.day
    name = rf"{_MONTHS[m - 1][:3]}(?:{_MONTHS[m - 1][3:]})?\.?"
    pattern = (
        rf"(?:(\d{{4}})년\s*)?(?<!\d){m}월\s*{d}일(?!간|\s?동안)"
        rf"|(?<!\d)(\d{{4}})\s?[.\-/]\s?0?{m}\s?[.\-/]\s?0?{d}(?!\d)"
        rf"|\b{name}\s+{d}(?!\d)(?:,?\s+(\d{{4}}))?|(?<!\d){d}\s+{name}(?:\s+(\d{{4}}))?"
    )
    found = re.finditer(pattern, text, re.IGNORECASE)
    return any(all(year in (None, str(y)) for year in f.groups()) for f in found)


def _days(line: DayLine, items: Mapping[str, NewsItem]) -> list[date]:
    dates = [items[i].published for i in line.text.sources if i in items]
    return [d.value for d in dates if d.value and d.precision == "day"]


def _day(line: DayLine, week: Span, items: Mapping[str, NewsItem]) -> date | None:
    return next((d for d in _days(line, items) if week.start <= d <= week.end), None)


def _elsewhere(
    line: DayLine,
    week: Span,
    items: Mapping[str, NewsItem],
    known: Collection[tuple[date, str]] = (),
) -> bool:
    """이 주의 줄이 아닌가 — 일어난 날을 확인했으면 그 날로도 본다."""
    if _event_day(line, known) and week.start <= line.day <= week.end:
        return False
    return bool(_days(line, items)) and _day(line, week, items) is None


def misplaced(
    content: MonthlyContent,
    issue: Issue,
    items: Mapping[str, NewsItem],
    known: Collection[tuple[date, str]] = (),
) -> list[tuple[str, str]]:
    """흐름표에서 날짜와 주가 맞지 않는 줄과 이 달에 없는 주의 줄 — [(자리, 글)]."""
    weeks = {w.start: w for w in periods.weeks_of(issue.period)}
    return [
        (f"flow.{row.start.isoformat()}", line.text.text)
        for row in content.flow.weeks
        for line in row.lines
        if line.text.text
        and (row.start not in weeks or _elsewhere(line, weeks[row.start], items, known))
    ]
