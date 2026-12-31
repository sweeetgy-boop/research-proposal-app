"""찾은 자료를 이 호의 소식으로 (ADR 0147) — 기간 거르기, 같은 소식 합치기, 직접 넣기. 순수
함수.
"""

from __future__ import annotations

import re
import unicodedata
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
    SourceDate,
    SourceFind,
)
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_period as periods
from rra.domain.rules.periodical_ahead import ahead_in, done_in
from rra.domain.rules.periodical_names import boasts, hidden, orgs, people, sure, unnamed
from rra.domain.rules.periodical_numbers import facts_in, lost_conditions
from rra.domain.rules.periodical_values import in_home_names

MIN_TITLE = 8  # 이보다 짧은 제목("인사 발령")은 같아도 같은 소식이라 하지 않는다
MAX_ALSO = 20
MAX_TERMS = 30
MAX_TOLD = 10
MIN_NEAR = 12  # 한 제목이 다른 제목에 통째로 들었을 때 같은 보도자료로 보는 가장 짧은 길이
MIN_BODY = 200  # 글로 견줄 때의 가장 짧은 글
SAME_BODY = 0.8  # 짧은 쪽 글의 이만큼이 다른 쪽에도 있으면 같은 글
_SHINGLE = 8
_LOOSE = re.compile(r"[\W_]+")
# 제목에서 뜻이 없는 부호 — 수의 점과 부호("1.5배"·"-3%"), 물음표는 뜻이 있다
_MARKS = re.compile(r"(?<!\d)\.|\.(?!\d)|[-–—~∼](?!\d)|[^\w.%?+\-–—~∼℃°]|_")
_DOI = re.compile(r"\b10\.\d{4,9}/[^\s?#]+")
_LINK = re.compile(r"https?://(?:www\.)?([^/?#\s]+)([^?#\s]*)(\?[^#\s]*)?(?:#\S*)?", re.IGNORECASE)


# ── 거르고 합치기 ────────────────────────────────────────
@dataclass
class Chosen:
    """남긴 한 건과 같은 소식이 실린 다른 곳."""

    item: FoundItem
    also: list[OtherPlace]


def link_key(url: str) -> str:
    """견줄 때의 주소 — http/https, www, 끝의 빗금은 다르게 보지 않는다. DOI(특허의 출원번호도 이
    꼴로 온다)는 어느 곳을 거친 주소든 같다."""
    m = _LINK.fullmatch(url.strip())
    if m is None:
        return ""
    if doi := _DOI.search(m[2]):
        return f"doi:{doi[0].rstrip('/').lower()}"
    return f"{m[1].lower()}{m[2].rstrip('/')}{m[3] or ''}"


def page_key(url: str) -> str:
    """직접 넣은 기사의 주소 — 한 쪽에 기사가 여럿이면 #조각으로 나뉘므로 조각까지 견준다."""
    return f"{link_key(url)}#{url.strip().partition('#')[2]}"


def _title(title: str) -> str:
    """견줄 때의 제목 — 띄어쓰기·따옴표·괄호·쉼표만 다르면 같다. 저장할 때 뺀 이름은 보지 않는다."""
    return _MARKS.sub("", unicodedata.normalize("NFKC", unnamed(title))).casefold()


def _links(item: FoundItem | NewsItem) -> set[str]:
    also = item.also if isinstance(item, NewsItem) else []
    return {k for url in (item.url, *(a.url for a in also)) if (k := link_key(url))}


def _days_near(a: FoundItem | NewsItem, b: FoundItem | NewsItem, days: int) -> bool:
    x, y = a.published.value, b.published.value
    return x is not None and y is not None and abs((x - y).days) <= days


def entered_by_hand(item: FoundItem | NewsItem) -> bool:
    return isinstance(item, NewsItem) and item.origin == "entered"


@dataclass(frozen=True)
class Sameness:
    """같은 소식인가. 논문과 특허는 번호(주소·DOI)로만 안다 — 제목이 같아도 다른 글일 수 있다.
    직접 넣은 기사는 어느 것과도 같다고 하지 않는다: 다른 매체의 글에 그 출처가 붙지 않게."""

    days: int
    titled: frozenset[str]  # 제목으로도 견주는 갈래
    turned: tuple[str, ...]

    def same(self, a: FoundItem | NewsItem, b: FoundItem | NewsItem) -> bool:
        if entered_by_hand(a) or entered_by_hand(b):
            return False
        return bool(_links(a) & _links(b)) or self.same_title(a, b)

    def same_title(self, a: FoundItem | NewsItem, b: FoundItem | NewsItem) -> bool:
        title = _title(a.title)
        return (
            {a.lane, b.lane} <= self.titled
            and len(title) >= MIN_TITLE
            and title == _title(b.title)
            and _days_near(a, b, self.days)
        )

    def may_be_same(self, a: FoundItem | NewsItem, b: FoundItem | NewsItem) -> bool:
        """여러 부처가 함께 낸 보도자료일 수 있는가 — 한 제목이 다른 제목에 통째로 들었거나 글이
        거의 같다. 합치지 않고 알리기만 한다: 뜻이 다른 소식을 잃는 것이 겹치는 것보다 나쁘다."""
        if entered_by_hand(a) or entered_by_hand(b) or self.same(a, b):
            return False
        if not {a.lane, b.lane} <= self.titled or not _days_near(a, b, self.days):
            return False
        if (a.source, a.outlet) == (b.source, b.outlet):  # 한 기관이 잇달아 낸 다른 글
            return False
        short, long = sorted((_title(a.title), _title(b.title)), key=len)
        if re.findall(r"\d+", short) != re.findall(r"\d+", long):
            return False
        if any((w in short) != (w in long) for w in self.turned):
            return False
        if len(short) >= MIN_NEAR and short in long:
            return True
        return isinstance(a, FoundItem) and isinstance(b, FoundItem) and _same_body(a.text, b.text)


def same_page(a: FoundItem | NewsItem, b: FoundItem | NewsItem) -> bool:
    """주소가 같은 찾은 자료 — 전의 요약을 그대로 쓸 수 있다."""
    return not entered_by_hand(a) and bool(link_key(a.url)) and link_key(a.url) == link_key(b.url)


def sameness(cfg: PeriodicalSettings) -> Sameness:
    return Sameness(
        cfg.find.same_title_days,
        frozenset(x.id for x in cfg.lanes if x.reprinted),
        cfg.find.turned_words,
    )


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
    finds: Mapping[str, Sequence[SourceFind]], period: periods.Span, settings: PeriodicalSettings
) -> tuple[list[Chosen], list[LaneResult]]:
    """갈래마다 찾은 것에서 기간 안의 것만, 같은 소식은 하나로. 갈래 사이에 겹치면 설정에서 앞선
    갈래에 남긴다. 상한을 넘으면 분야 검색어에 많이 걸린 것부터, 한 자료원이 자리를 다 차지하지
    않게 자료원을 돌아가며 담는다."""
    alike, most = sameness(settings), settings.find.max_items_per_lane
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
        for found in (i.model_copy(update={"lane": lane.id}) for r in rows for i in r.items):
            if not periods.dated_well(found.published):
                result.no_date += 1
            elif not periods.within(found.published, period):
                result.outside += 1
            elif twin := next((k for k in (*kept, *mine) if alike.same(k.item, found)), None):
                result.merged += 1
                _merge(twin, found)
            else:
                mine.append(Chosen(found, []))
        mine.sort(key=lambda c: -field_score(c.item, settings))  # 같으면 자료원이 준 차례
        by_source: dict[str, list[Chosen]] = {}
        for c in mine:
            by_source.setdefault(c.item.source, []).append(c)
        kept += list(_in_turn(list(by_source.values())))[:most]
        result.found = min(len(mine), most)
        result.over = len(mine) - result.found
        results.append(result)
    return kept, results


def look_alikes(items: Sequence[FoundItem | NewsItem], alike: Sameness) -> list[str]:
    """합치지 않았지만 같은 소식일 수 있는 짝 — 화면에 보일 말."""
    return [
        "같은 소식일 수 있습니다. 하나만 쓸지 확인해 주십시오:"
        f" {hidden(a.title)[:60]}({a.outlet}) · {hidden(b.title)[:60]}({b.outlet})"
        for n, a in enumerate(items)
        for b in items[n + 1 :]
        if alike.may_be_same(a, b)
    ][:MAX_TOLD]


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
    """저장할 소식 — 번호는 `joined` 가 준다. 제목의 확실한 사람 이름은 여기서 뺀다."""
    item = c.item
    said = [in_home_names(t, cfg.home_names) for t in (item.title, item.text)]
    done = NewsItem(
        id="n1",
        source=item.source,
        lane=item.lane,
        field=field,
        title=item.title,
        outlet=item.outlet,
        published=item.published,
        url=item.url,
        summary=summary,
        facts=facts_in(*said, conditions=cfg.conditions),
        also=c.also,
        terms=terms_in(*said),
        ahead=ahead_in("\n".join(said)),
        done=done_in("\n".join(said)),
    )
    return nameless(done)


def nameless(item: NewsItem) -> NewsItem:
    """제목에서 확실한 사람 이름을 뺀 소식 — 이름이 없으면 그대로."""
    title = unnamed(item.title)
    if title == item.title:
        return item
    before = item.title_before or hidden(item.title)
    return item.model_copy(update={"title": title, "retitled": True, "title_before": before})


def terms_in(*texts: str) -> list[str]:
    """글에 있는 내세우는 말과 기관 이름 — 사람 이름은 담지 않는다."""
    whole = "\n".join(texts)
    found = [*boasts(whole), *orgs(whole)]
    return [t for t in dict.fromkeys(found) if len(t) <= 60][:MAX_TERMS]


def joined(
    issue: Issue,
    new: Sequence[NewsItem],
    lanes: Sequence[LaneResult],
    found_at: str,
    alike: Sameness,
    keep: Collection[str],
) -> Issue:
    """새로 모은 소식을 호에 담는다. 전의 것과 주소가 같으면 번호를 잇고, 직접 넣은 것과 `keep`(고른
    소식)은 이번에 나오지 않았어도 남긴다 — 이미 쓴 문장이 가리키는 번호가 사라지지 않게. 같은
    소식이라도 다른 매체의 글이면 고른 소식의 출처를 바꾸지 않는다."""
    old = list(issue.items)
    items: list[NewsItem] = []
    n = issue.next_item
    for item in new:
        if entered_by_hand(item):  # 주간호에 직접 넣은 기사가 월간으로 온 것
            page = page_key(item.url)
            twin = next((o for o in old if entered_by_hand(o) and page_key(o.url) == page), None)
            if twin is not None:
                old.remove(twin)
                items.append(twin.model_copy(update={"weight": item.weight}))
                continue
        before = next((o for o in old if alike.same(o, item)), None)
        if before is None:
            items.append(item.model_copy(update={"id": f"n{n}"}))
            n += 1
            continue
        old.remove(before)
        if link_key(before.url) != link_key(item.url):  # 같은 소식을 다른 곳에서
            if before.id in keep:
                items.append(before.model_copy(update={"weight": item.weight}))
            else:
                items.append(item.model_copy(update={"id": f"n{n}"}))
                n += 1
            continue
        update: dict[str, object] = {"id": before.id, "summary": item.summary or before.summary}
        was = item.title_before or hidden(item.title)
        if before.retitled and was == before.title_before:  # 원래 제목이 그대로다
            update |= {k: getattr(before, k) for k in ("title", "retitled", "title_before")}
        items.append(item.model_copy(update=update))
    items += [o for o in old if o.origin == "entered" or o.id in keep]
    return issue.model_copy(
        update={"items": items, "lanes": list(lanes), "next_item": n, "found_at": found_at}
    )


# ── 담당자가 직접 넣는 자료 ───────────────────────────────
class EntryRejected(ValueError):
    """넣을 수 없는 자료. 글은 화면에 그대로 보인다."""

    def __init__(self, text: str, code: str = "entry_rejected"):
        super().__init__(text)
        self.code = code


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
    replace: bool = False  # 같은 주소의 기사를 이미 넣었으면 그것을 바꾼다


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


def placed(
    issue: Issue,
    item: str,
    field: str,
    tags: Sequence[str],
    related: Sequence[str],
    cfg: PeriodicalSettings,
) -> Issue | None:
    """소식의 분야·꼬리표·관련 분야를 바꾼 호. 없는 소식이면 None."""
    known = {f.id for f in fields.specs(cfg, issue)}
    if field not in known or not set(related) <= known or not set(tags) <= {*cfg.field_pages.tags}:
        raise EntryRejected("분야를 다시 골라 주십시오.")
    if all(i.id != item for i in issue.items):
        return None
    also = [x for x in dict.fromkeys(related) if x != field]
    update = {"field": field, "tags": list(dict.fromkeys(tags)), "related": also}
    rows = [i.model_copy(update=update) if i.id == item else i for i in issue.items]
    return issue.model_copy(update={"items": rows})


def entry_checked(entry: Entry, cfg: PeriodicalSettings, issue: Issue | None = None) -> SourceDate:
    """넣기 전에 보는 것. 문제가 없으면 발행일을 준다."""
    if not link_key(entry.url):
        raise EntryRejected("링크는 http:// 나 https:// 로 시작해야 합니다.")
    if not entry.title.strip() or not entry.outlet.strip():
        raise EntryRejected("제목과 매체를 적어 주십시오.")
    if entry.lane not in {x.id for x in cfg.lanes}:
        raise EntryRejected("갈래를 골라 주십시오.")
    if entry.field and entry.field not in {
        x.id for x in (fields.specs(cfg, issue) if issue else cfg.fields)
    }:
        raise EntryRejected("분야를 다시 골라 주십시오.")
    if len(entry.text) > cfg.entry.max_text_chars:
        raise EntryRejected(f"참고 본문은 {cfg.entry.max_text_chars:,}자까지 넣을 수 있습니다.")
    if names := people(f"{entry.outlet}\n{entry.why}"):
        raise EntryRejected(f"사람 이름은 적지 않습니다: {', '.join(names)}")
    return entry_date(entry.published)


def entered_before(issue: Issue, entry: Entry) -> NewsItem | None:
    """같은 주소로 이미 넣은 기사. 있는데 바꾸겠다고 하지 않았으면 거절한다."""
    old = next(
        (i for i in issue.items if entered_by_hand(i) and page_key(i.url) == page_key(entry.url)),
        None,
    )
    if old is not None and not entry.replace:
        raise EntryRejected(
            f"같은 주소의 기사를 이미 넣었습니다: {old.title[:60]}. 새로 넣은 것으로 바꿀지 골라"
            " 주십시오.",
            "same_entry",
        )
    return old


def entered(
    issue: Issue, entry: Entry, summary: str, field: str, cfg: PeriodicalSettings
) -> tuple[Issue, NewsItem, list[str]]:
    """직접 넣은 자료를 호에 담고 고른 것으로 한다. 늘 따로 한 줄이다 — 찾은 자료와 같은 소식으로
    보여도 합치지 않고 알리기만 한다. 본문이 없으면 `facts` 도 없다. 셋째 값은 알릴 말."""
    published = entry_checked(entry, cfg, issue)
    old = entered_before(issue, entry)
    if old is None and sum(map(entered_by_hand, issue.items)) >= cfg.entry.max_items:
        raise EntryRejected(f"직접 넣는 자료는 한 호에 {cfg.entry.max_items}건까지입니다.")
    text = entry.text if entry.text.strip() else ""
    item = NewsItem(
        id=old.id if old else f"n{issue.next_item}",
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
        facts=facts_in(entry.title, text, conditions=cfg.conditions) if text else [],
        ahead=ahead_in(text),
        done=done_in(text),
    )
    told = []
    twin = next(
        (
            i
            for i in issue.items
            if i is not old
            and (
                _links(i) & _links(item)
                or (_title(i.title) == _title(item.title) and len(_title(item.title)) >= MIN_TITLE)
            )
        ),
        None,
    )
    if twin is not None:
        told.append(f"이미 있는 자료와 같은 소식일 수 있습니다: {twin.outlet}, {twin.title[:60]}")
    if people(item.title):
        told.append(NAMED_TITLE)
    items = [item if i is old else i for i in issue.items] + [item] * (old is None)
    return (
        issue.model_copy(
            update={
                "items": items,
                "next_item": issue.next_item + (old is None),
                "picks": list(dict.fromkeys([*issue.picks, item.id])),
            }
        ),
        item,
        told,
    )


NAMED_TITLE = (
    "제목에 사람 이름으로 보이는 말이 있습니다. 이름이면 출처 제목에서 빼 주십시오."
    " 이름이 아니면 ‘확정하기’에서 확인합니다."
)


_APART = re.compile(r"(?:(?<!\d)\.|\.(?!\d)|[\s,·…'\"“”‘’「」『』《》〈〉()\[\]:;])+")
_NOT = re.compile(r"안\Z|못|않|없|아니|아닌|\?")
_ROLE = re.compile(
    r"(?:장|장관|차관|위원|의원|이사|대표|대통령|총리)(?:은|는|이|가|의|과|와|도)?\Z"
)


_NTH_ROLE = re.compile(r"제[1-9](?:차관|부지사|부시장)")


def _words(title: str) -> list[str]:
    return [w for w in _APART.split(re.sub(r"(?<=\d),(?=\d)", "", title)) if w]


def _taken_out(before: list[str], after: list[str]) -> list[str] | None:
    """`before` 에서 빠진 낱말. `after` 가 그 차례대로의 일부가 아니면 None."""
    gone, rest = [], list(after)
    for word in before:
        if rest and word == rest[0]:
            rest.pop(0)
        else:
            gone.append(word)
    return None if rest else gone


def retitled(issue: Issue, item_id: str, title: str, cfg: PeriodicalSettings) -> Issue | None:
    """출처 제목에서 사람 이름과 직함을 뺀다. 새 말을 넣거나 차례를 바꿀 수 없고, 수와 뜻을 바꾸는
    말("연기"·"검토"·"최대")은 뺄 수 없다."""
    old = next((i for i in issue.items if i.id == item_id), None)
    if old is None:
        return None
    title = " ".join(title.split())
    if not _words(title):
        raise EntryRejected("제목을 적어 주십시오.")
    if names := sure(title):
        raise EntryRejected(f"사람 이름은 적지 않습니다: {', '.join(names)}")
    original = old.title_before or old.title
    gone = _taken_out(_words(original), _words(title))
    if gone is None:
        raise EntryRejected(
            "원래 제목에서 말을 빼는 것만 할 수 있습니다. 없던 말을 넣거나 차례를 바꿀 수 없습니다."
        )
    held = (*cfg.find.turned_words, *cfg.find.held_words)
    told = [
        w
        for w in gone
        if (any(c.isdigit() for c in w) and not _NTH_ROLE.match(w))
        or _NOT.search(w)
        or (any(t in w for t in held) and not _ROLE.search(w))
    ]
    if told:
        raise EntryRejected(f"뜻이 달라지는 말은 뺄 수 없습니다: {', '.join(told)}")
    if lost_conditions(title, facts_in(original, conditions=cfg.conditions), cfg.conditions):
        raise EntryRejected("수에 붙은 조건은 뺄 수 없습니다.")
    done = old.model_copy(
        update={
            "title": title,
            "retitled": bool(gone),
            "title_before": hidden(original) if gone else "",
        }
    )
    return issue.model_copy(update={"items": [done if i is old else i for i in issue.items]})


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
