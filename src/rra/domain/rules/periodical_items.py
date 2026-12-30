"""찾은 자료를 이 호의 소식으로 (ADR 0147) — 기간 거르기, 같은 소식 합치기, 직접 넣기. 순수
함수.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dc_field
from datetime import date

from rra.domain.models.periodical import (
    FoundItem,
    Issue,
    LaneResult,
    NewsItem,
    OtherPlace,
    Period,
    SourceDate,
    SourceFind,
)
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_period as periods
from rra.domain.rules.invented_claims import person_names
from rra.domain.rules.periodical_numbers import MAX_FACTS, facts_in

MIN_TITLE = 8  # 이보다 짧은 제목("인사 발령")은 같아도 같은 소식이라 하지 않는다
MAX_ALSO = 20
MIN_NEAR = 12  # 한 제목이 다른 제목에 통째로 들었을 때 같은 보도자료로 보는 가장 짧은 길이
MIN_BODY = 200  # 글로 견줄 때의 가장 짧은 글
SAME_BODY = 0.8  # 짧은 쪽 글의 이만큼이 다른 쪽에도 있으면 같은 글
_SHINGLE = 8
_LOOSE = re.compile(r"[\W_]+")
_LINK = re.compile(r"https?://(?:www\.)?([^/?#\s]+)([^?#\s]*)(\?[^#\s]*)?(?:#\S*)?", re.IGNORECASE)


# ── 거르고 합치기 ────────────────────────────────────────
@dataclass
class Chosen:
    """남긴 한 건과 같은 소식이 실린 다른 곳."""

    item: FoundItem
    also: list[OtherPlace]


def link_key(url: str) -> str:
    """견줄 때의 주소 — http/https, www, 끝의 빗금은 다르게 보지 않는다."""
    m = _LINK.fullmatch(url.strip())
    return f"{m[1].lower()}{m[2].rstrip('/')}{m[3] or ''}" if m else ""


def _title(title: str) -> str:
    return _LOOSE.sub("", title).casefold()


def _links(item: FoundItem | NewsItem) -> set[str]:
    also = item.also if isinstance(item, NewsItem) else []
    return {k for url in (item.url, *(a.url for a in also)) if (k := link_key(url))}


def _days_near(a: FoundItem | NewsItem, b: FoundItem | NewsItem, days: int) -> bool:
    x, y = a.published.value, b.published.value
    return x is not None and y is not None and abs((x - y).days) <= days


def same(a: FoundItem | NewsItem, b: FoundItem | NewsItem, days: int) -> bool:
    if _links(a) & _links(b):
        return True
    title = _title(a.title)
    return len(title) >= MIN_TITLE and title == _title(b.title) and _days_near(a, b, days)


def reprinted(a: FoundItem, b: FoundItem, days: int) -> bool:
    """여러 부처가 함께 낸 보도자료 — 제목이 조금씩 다르다. 한 제목이 다른 제목에 통째로 들었고 수가
    같거나, 글이 거의 같으면 한 소식이다. 한 기관이 한 곳에 잇달아 낸 글은 서로 다른 글로 본다."""
    if (a.source, a.outlet) == (b.source, b.outlet) or not _days_near(a, b, days):
        return False
    short, long = sorted((_title(a.title), _title(b.title)), key=len)
    if re.findall(r"\d+", short) != re.findall(r"\d+", long):
        return False
    return (len(short) >= MIN_NEAR and short in long) or _same_body(a.text, b.text)


def _same_body(a: str, b: str) -> bool:
    a, b = _LOOSE.sub("", a), _LOOSE.sub("", b)
    if min(len(a), len(b)) < MIN_BODY:
        return False
    x, y = ({t[i : i + _SHINGLE] for i in range(len(t) - _SHINGLE + 1)} for t in (a, b))
    return len(x & y) >= SAME_BODY * min(len(x), len(y))


def field_score(item: FoundItem, settings: PeriodicalSettings) -> int:
    """분야 검색어에 얼마나 걸렸나 — 낱말마다 한 번, 제목에 있으면 두 번으로 친다."""
    title, text = item.title.casefold(), item.text.casefold()
    words = {w.casefold() for f in settings.fields for w in f.keywords}
    return sum(2 if _has(title, w) else int(_has(text, w)) for w in words)


def _has(text: str, word: str) -> bool:
    # 영문은 낱말의 첫머리에서만 — "trail" 안의 "rail" 은 치지 않는다
    return bool(re.search(rf"\b{re.escape(word)}", text)) if word.isascii() else word in text


def choose(
    finds: Mapping[str, Sequence[SourceFind]], period: Period, settings: PeriodicalSettings
) -> tuple[list[Chosen], list[LaneResult]]:
    """갈래마다 찾은 것에서 기간 안의 것만, 같은 소식은 하나로. 갈래 사이에 겹치면 설정에서 앞선
    갈래에 남긴다. 상한을 넘으면 분야 검색어에 많이 걸린 것부터, 한 자료원이 자리를 다 차지하지
    않게 자료원을 돌아가며 담는다."""
    days, most = settings.find.same_title_days, settings.find.max_items_per_lane
    kept: list[Chosen] = []
    results: list[LaneResult] = []
    for lane in settings.lanes:
        rows = finds.get(lane.id, ())
        result = LaneResult(
            lane=lane.id,
            asked=list(dict.fromkeys(s for r in rows for s in r.asked)),
            failed=[f for r in rows for f in r.failed],
            capped=list(dict.fromkeys(s for r in rows for s in r.capped)),
        )
        mine: list[Chosen] = []
        for found in (i for r in rows for i in r.items):
            if not periods.dated_well(found.published):
                result.no_date += 1
            elif not periods.within(found.published, period):
                result.outside += 1
            elif twin := next(
                (
                    k
                    for k in (*kept, *mine)
                    if same(k.item, found, days)
                    or (lane.reprinted and reprinted(k.item, found, days))
                ),
                None,
            ):
                result.merged += 1
                _merge(twin, found)
            else:
                mine.append(Chosen(found.model_copy(update={"lane": lane.id}), []))
        mine.sort(key=lambda c: -field_score(c.item, settings))  # 같으면 자료원이 준 차례
        by_source: dict[str, list[Chosen]] = {}
        for c in mine:
            by_source.setdefault(c.item.source, []).append(c)
        kept += list(_in_turn(list(by_source.values())))[:most]
        result.found = min(len(mine), most)
        result.over = len(mine) - result.found
        results.append(result)
    return kept, results


def _in_turn(rows: Sequence[Sequence[Chosen]]) -> Iterable[Chosen]:
    for i in range(max((len(r) for r in rows), default=0)):
        for row in rows:
            if i < len(row):
                yield row[i]


def _merge(twin: Chosen, other: FoundItem) -> None:
    """글이 긴 쪽을 남긴다 — 갈래는 먼저 담은 쪽의 것."""
    if len(other.text) > len(twin.item.text):
        twin.item, other = other.model_copy(update={"lane": twin.item.lane}), twin.item
    place = OtherPlace(outlet=other.outlet, url=other.url)
    if (
        place not in twin.also
        and not (_links(other) & _links(twin.item))
        and len(twin.also) < MAX_ALSO
    ):
        twin.also.append(place)


def news_item(c: Chosen, summary: str, field: str, cfg: PeriodicalSettings) -> NewsItem:
    """저장할 소식 — 번호는 `joined` 가 준다."""
    item = c.item
    return NewsItem(
        id="n1",
        source=item.source,
        lane=item.lane,
        field=field,
        title=item.title,
        outlet=item.outlet,
        published=item.published,
        url=item.url,
        summary=summary,
        facts=facts_in(item.title, item.text, conditions=cfg.conditions),
        also=c.also,
    )


def joined(
    issue: Issue,
    new: Sequence[NewsItem],
    lanes: Sequence[LaneResult],
    found_at: str,
    days: int,
    keep: Collection[str],
) -> Issue:
    """새로 모은 소식을 호에 담는다. 전의 것과 같은 소식은 번호를 잇고, 직접 넣은 것과 `keep`(고른
    소식)은 이번에 나오지 않았어도 남긴다 — 이미 쓴 문장이 가리키는 번호가 사라지지 않게."""
    old = list(issue.items)
    items: list[NewsItem] = []
    n = issue.next_item
    for item in new:
        before = next((o for o in old if same(o, item, days)), None)
        if before is None:
            items.append(item.model_copy(update={"id": f"n{n}"}))
            n += 1
            continue
        old.remove(before)
        if before.origin == "entered":  # 담당자가 넣은 글에서 뽑은 것을 지우지 않는다
            items.append(before)
            continue
        summary = item.summary or before.summary
        items.append(item.model_copy(update={"id": before.id, "summary": summary}))
    items += [o for o in old if o.origin == "entered" or o.id in keep]
    return issue.model_copy(
        update={"items": items, "lanes": list(lanes), "next_item": n, "found_at": found_at}
    )


# ── 담당자가 직접 넣는 자료 ───────────────────────────────
class EntryRejected(ValueError):
    """넣을 수 없는 자료. 글은 화면에 그대로 보인다."""


@dataclass(frozen=True)
class Entry:
    """넣은 그대로 — 본문은 요약과 수를 뽑는 데만 쓰고 저장하지 않는다."""

    url: str
    title: str
    outlet: str
    published: str
    lane: str
    field: str = ""
    why: str = ""
    text: str = dc_field(default="", repr=False)


_DAY = re.compile(r"(\d{4})\s?[-./년]\s?(\d{1,2})(?:\s?[-./월]\s?(\d{1,2})\s?[.일]?|\s?[.월])?")


def entry_date(raw: str) -> SourceDate:
    """ "2026-12-14" · "2026. 12. 14." · "2026-12"."""
    m = _DAY.fullmatch(raw.strip())
    try:
        if m is None:
            raise ValueError
        value = date(int(m[1]), int(m[2]), int(m[3] or 1))
    except ValueError:
        raise EntryRejected(
            "발행일을 연-월-일로 적어 주십시오. 날을 모르면 연-월까지 적습니다."
        ) from None
    return SourceDate(raw=raw.strip(), value=value, precision="day" if m[3] else "month")


def entry_checked(entry: Entry, cfg: PeriodicalSettings) -> SourceDate:
    """넣기 전에 보는 것. 문제가 없으면 발행일을 준다."""
    if not link_key(entry.url):
        raise EntryRejected("링크는 http:// 나 https:// 로 시작해야 합니다.")
    if not entry.title.strip() or not entry.outlet.strip():
        raise EntryRejected("제목과 매체를 적어 주십시오.")
    if entry.lane not in {x.id for x in cfg.lanes}:
        raise EntryRejected("갈래를 골라 주십시오.")
    if entry.field and entry.field not in {x.id for x in cfg.fields}:
        raise EntryRejected("분야를 다시 골라 주십시오.")
    if len(entry.text) > cfg.entry.max_text_chars:
        raise EntryRejected(f"참고 본문은 {cfg.entry.max_text_chars:,}자까지 넣을 수 있습니다.")
    if names := person_names(f"{entry.outlet}\n{entry.why}"):
        raise EntryRejected(f"사람 이름은 적지 않습니다: {', '.join(names)}")
    return entry_date(entry.published)


def entered(
    issue: Issue, entry: Entry, summary: str, field: str, cfg: PeriodicalSettings
) -> tuple[Issue, NewsItem]:
    """직접 넣은 자료를 호에 담고 고른 것으로 한다. 이미 있는 소식이면 그 번호에 본문에서 뽑은 것을
    더한다. 본문이 없으면 `facts` 도 없다."""
    published = entry_checked(entry, cfg)
    facts = (
        facts_in(entry.title, entry.text, conditions=cfg.conditions) if entry.text.strip() else []
    )
    item = NewsItem(
        id=f"n{issue.next_item}",
        origin="entered",
        outside=not periods.within(published, issue.period),
        why=entry.why.strip(),
        lane=entry.lane,
        field=entry.field or field,
        title=entry.title.strip(),
        outlet=entry.outlet.strip(),
        published=published,
        url=entry.url.strip(),
        summary=summary,
        facts=facts,
    )
    twin = next((i for i in issue.items if same(i, item, cfg.find.same_title_days)), None)
    if twin is not None and twin.origin == "found":
        more = [f for f in facts if f not in twin.facts]
        item = twin.model_copy(
            update={"facts": [*twin.facts, *more][:MAX_FACTS], "summary": summary or twin.summary}
        )
    elif twin is not None:
        item = item.model_copy(update={"id": twin.id})
    elif sum(i.origin == "entered" for i in issue.items) >= cfg.entry.max_items:
        raise EntryRejected(f"직접 넣는 자료는 한 호에 {cfg.entry.max_items}건까지입니다.")
    items = [item if i is twin else i for i in issue.items]
    if twin is None:
        items.append(item)
    return issue.model_copy(
        update={
            "items": items,
            "next_item": issue.next_item + (twin is None),
            "picks": list(dict.fromkeys([*issue.picks, item.id])),
        }
    ), item


def without_entry(issue: Issue, item_id: str) -> Issue | None:
    """직접 넣은 자료를 뺀다. 그런 자료가 없으면 None."""
    if not any(i.id == item_id and i.origin == "entered" for i in issue.items):
        return None
    return issue.model_copy(
        update={
            "items": [i for i in issue.items if i.id != item_id],
            "picks": [p for p in issue.picks if p != item_id],
            "lead": "" if issue.lead == item_id else issue.lead,
        }
    )
