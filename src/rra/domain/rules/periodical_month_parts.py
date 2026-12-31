"""월간호의 쪽 묶음 (ADR 0147) — 무엇을 어느 묶음에 보이고, 한 묶음이 비면 어떻게 하는가. 순수 함수.

묶음은 따로 묻는다: 하나가 실패해도 나머지가 남는다. 이미 쓴 글이 있으면 실패한 묶음은 앞의 글을
그대로 둔다. 심층 주제의 앞뒤 쪽은 섞지 않는다 — 주제가 다를 수 있다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence

from rra.domain.models.periodical import MonthPlan, NewsItem, Period, Suggestion
from rra.domain.models.periodical_content import MonthlyContent, NoteBlock
from rra.domain.rules import periodical_month_size as sizes
from rra.domain.rules import periodical_period as periods
from rra.domain.rules.periodical_values import amount, showable

LEAD = "그 주의 핵심 소식입니다."
GLANCE, FLOW, STAGES, FIGURES, NEWS, IDEAS = PARTS = (
    "이달의 핵심",
    "한 달의 흐름",
    "심층 주제 앞쪽",
    "심층 주제 뒤쪽",
    "분야별 소식",
    "시사점과 과제 제안",
)
# 한 번에 묻지만 하나만 비기도 한다 — 있는 것은 그대로 두고 빈 것만 채운다
HALVES = {"insights": "시사점", "proposals": "과제 제안"}


# 심층 두 쪽이 아닌 묶음의 칸
_OWN: dict[str, tuple[str, ...]] = {
    GLANCE: ("highlights", "accent"),
    FLOW: ("flow",),
    NEWS: ("news",),
    IDEAS: ("insights", "insights_checked", "proposals"),
}


def field_part(label: str) -> str:
    """분야 한 쪽의 묶음 이름 — 분야마다 한 쪽인 호에서 NEWS·IDEAS 대신이다."""
    return f"{label} 분야"


def fields_of(content: MonthlyContent) -> dict[str, str]:
    """분야 → 그 쪽의 묶음 이름."""
    return {p.field: field_part(p.label or p.field) for p in content.field_pages}


def names_of(content: MonthlyContent) -> list[str]:
    """이 호의 묶음 모두, 쪽의 차례대로."""
    if not content.field_pages:
        return list(PARTS)
    return [GLANCE, FLOW, STAGES, FIGURES, *fields_of(content).values()]


# ── 핵심과 심층 주제 ─────────────────────────────────────
def _nearest(rows: Sequence[Suggestion], topic: Suggestion) -> Suggestion | None:
    """심층 주제와 바탕 소식이 가장 많이 겹치는 핵심. 하나도 겹치지 않으면 None."""
    shared = [(len(set(r.items) & set(topic.items)), -n) for n, r in enumerate(rows)]
    most, at = max(shared, default=(0, 0))
    return rows[-at] if most else None


def topic_first(rows: Sequence[Suggestion], topic: Suggestion | None) -> list[Suggestion]:
    """심층 주제를 말하는 핵심이 첫 줄에 — 나머지는 그 차례대로."""
    first = _nearest(rows, topic) if topic else None
    return list(rows) if first is None else [first, *(r for r in rows if r is not first)]


def default_picks(plan: MonthPlan, most: int) -> list[str]:
    """담당자가 고르기 전의 핵심 — 첫 심층 주제를 말하는 것이 반드시 든다."""
    return [h.id for h in topic_first(plan.highlights, next(iter(plan.topics), None))[:most]]


def glance(plan: MonthPlan, most: int) -> tuple[list[Suggestion], bool]:
    """(2쪽에 실을 차례, 심층 주제가 그 안에 있는가). 고른 핵심에 심층 주제가 없으면 자리가 남을
    때만 주제를 첫 줄로 넣는다 — 담당자가 고른 것을 빼지 않는다."""
    topic = chosen_topic(plan)
    rows = [h for h in plan.highlights if h.id in plan.picks][:most]
    if topic is None or _nearest(rows, topic):
        return topic_first(rows, topic), topic is not None
    return ([topic, *rows], True) if len(rows) < most else (rows, False)


def chosen_topic(plan: MonthPlan) -> Suggestion | None:
    return next((t for t in plan.topics if t.id == plan.topic), None)


def known_only(plan: MonthPlan, items: Mapping[str, NewsItem]) -> MonthPlan:
    """지금 고른 소식만 가리키게 — 후보를 낸 뒤에 소식을 빼거나 다시 찾았을 수 있다."""

    def kept(rows: Iterable[Suggestion]) -> list[Suggestion]:
        done = (r.model_copy(update={"items": [i for i in r.items if i in items]}) for r in rows)
        return [r for r in done if r.items]

    return plan.model_copy(
        update={"highlights": kept(plan.highlights), "topics": kept(plan.topics)}
    )


# ── 묶음마다의 바탕 소식 ──────────────────────────────────
def deep_items(topic: Suggestion, items: Sequence[NewsItem], most: int) -> list[NewsItem]:
    """심층 주제의 바탕 — 주제가 가리킨 소식이 먼저, 다음이 같은 분야의 소식."""
    own = [i for i in items if i.id in topic.items]
    own.sort(key=lambda i: topic.items.index(i.id))
    fields = {i.field for i in own if i.field}
    near = [i for i in items if i.id not in topic.items and i.field in fields]
    return [*own, *near][: max(most, len(own))]


def by_week(
    period: Period, items: Sequence[NewsItem]
) -> dict[str, tuple[periods.MonthWeek, list[NewsItem]]]:
    """주의 표식("w1") → (그 주, 그 주에 나온 소식). 날을 모르는 소식은 어느 주에도 넣지 않는다."""
    return {
        f"w{week.number}": (week, [i for i in items if periods.within(i.published, week)])
        for week in periods.weeks_of(period)
    }


def news_items(
    items: Sequence[NewsItem], first: Sequence[str], deep: Sequence[str], per_field: int
) -> list[NewsItem]:
    """6쪽에 실을 소식 — 심층 주제에 나온 것은 빼고 분야마다 `per_field` 건까지. 새 소식이 먼저고,
    2쪽에 이미 실은 소식(`first`)은 그 분야에 다른 것이 모자랄 때만 다시 싣는다."""
    rest = [i for i in items if i.id not in deep]
    rest.sort(key=lambda i: i.id in first)  # 같으면 받은 차례
    seen: Counter[str] = Counter()
    out = []
    for i in rest:
        seen[i.field] += 1
        if seen[i.field] <= per_field:
            out.append(i)
    return out


def within_sources(
    items: Sequence[NewsItem],
    period: Period,
    first: Sequence[str],
    deep: Sequence[str],
    per_field: int,
    most: int,
    least: int = 1,
) -> list[NewsItem]:
    """출처의 줄이 한 쪽에 들게 `most` 건까지 — 주간호의 핵심 기사, 심층 주제와 핵심의 소식은 다
    두고, 주마다 `least` 건, 주간의 '한눈에', 분야마다 하나를 먼저 채운다."""
    if len(items) <= most:
        return list(items)
    weekly = sorted((i for i in items if i.weight), key=lambda i: -i.weight)
    leads = [i.id for i in weekly if i.weight == 2]
    kept = list(dict.fromkeys([*leads, *deep, *first]))
    most = max(most, len(kept))
    for n in range(1, least + 1):  # 주마다 하나씩, 그다음 둘째
        for _, rows in by_week(period, items).values():
            rows = sorted(rows, key=lambda i: -i.weight)
            if sum(i.id in kept for i in rows) < min(n, len(rows)):
                kept.append(next(i.id for i in rows if i.id not in kept))
    kept += [i.id for i in weekly]
    for n in range(1, per_field + 1):
        kept += [i.id for i in news_items(items, first, deep, n)]
    kept += [i.id for i in items]
    chosen = set(list(dict.fromkeys(kept))[:most])
    return [i for i in items if i.id in chosen]


def _side_by_side(item: NewsItem) -> int:
    """단위가 같은 수가 가장 많이 몇 개인가 — 막대로 견줄 것이 있는지의 어림."""
    units: dict[str, set[float]] = {}
    for f in item.facts:
        if showable(f.measure) and (got := amount(f.measure)):
            units.setdefault(got[1], set()).add(got[0])
    return max(map(len, units.values()), default=0)


def topics_in_order(
    plan: MonthPlan, items: Mapping[str, NewsItem], policy: Collection[str]
) -> MonthPlan:
    """연구·기술 소식과 정책 소식(`policy` 갈래)이 함께 받치는 심층 주제를 앞에 — 연구동향지다.
    다음이 견줄 수가 많은 것(셋까지, 뒤쪽의 도해가 비지 않게), 같으면 받은 차례."""

    def rank(t: Suggestion) -> tuple[bool, int]:
        own = [items[i] for i in t.items if i in items]
        mixed = len({i.lane in policy for i in own}) == 2
        return not mixed, -min(3, max(map(_side_by_side, own), default=0))

    return plan.model_copy(update={"topics": sorted(plan.topics, key=rank)})


def weighed(
    plan: MonthPlan, items: Sequence[NewsItem], news: Collection[str] = (), big: Sequence[str] = ()
) -> MonthPlan:
    """핵심 후보를 달 전체에서 큰 차례로(`periodical_month_size.points`), 같으면 받은 차례로 —
    주마다 하나씩 채우지 않는다. AI 가 빠뜨린 그 주의 핵심 소식은 짧은 이름으로 넣는다."""
    known = {i.id: i for i in items}
    have = {i for h in plan.highlights for i in h.items}
    last = max((int(h.id[1:]) for h in plan.highlights), default=0)
    missed = [i for i in items if i.weight == 2 and i.id not in have]
    added = [
        Suggestion(id=f"h{last + n}", title=sizes.headline(i, big), reason=LEAD, items=[i.id])
        for n, i in enumerate(missed, 1)
    ]
    rows = sorted([*plan.highlights, *added], key=lambda h: -sizes.points(h, known, news, big))
    return plan.model_copy(update={"highlights": rows[:20]})


def with_first_topic(plan: MonthPlan) -> MonthPlan:
    """첫 심층 주제를 말하는 핵심 후보가 없으면 그 주제로 하나를 맨 앞에 — 심층 주제가 이달의
    핵심에 없는 호가 되지 않게."""
    topic = next(iter(plan.topics), None)
    if topic is None or _nearest(plan.highlights, topic):
        return plan
    last = max((int(h.id[1:]) for h in plan.highlights), default=0)
    own = topic.model_copy(update={"id": f"h{last + 1}"})
    return plan.model_copy(update={"highlights": [own, *plan.highlights][:20]})


def says_limits(items: Iterable[str], texts: Mapping[str, str], words: Sequence[str]) -> bool:
    """한계나 반대되는 결과를 말하는 자료가 있어 보이는가 — 없는데 지어내지 않게 물음에만 쓴다."""
    said = " ".join(texts.get(i, "") for i in items).casefold()
    return any(w.casefold() in said for w in words)


def best_notes(notes: Sequence[NoteBlock], most: int) -> list[NoteBlock]:
    """`most` 개까지 — 한계를 말하는 것은 반드시 남긴다. 차례는 받은 그대로."""
    kept = sorted(notes, key=lambda n: not n.limit)[:most]
    return [n for n in notes if any(n is k for k in kept)]


# ── 비어 버린 묶음 ────────────────────────────────────────
def other_topic(content: MonthlyContent, plan: MonthPlan | None) -> bool:
    """심층 글이 지금 고른 주제의 것이 아닌가. 무엇으로 썼는지 적히지 않은 옛 글은 모른다."""
    topic = chosen_topic(plan) if plan else None
    return bool(topic and content.deep.about and content.deep.about != topic.title)


def to_write(
    content: object, plan: MonthPlan | None, picked: Collection[str] | None = None
) -> list[str]:
    """이어 쓸 묶음 — 글이 없는 것과, 주제가 바뀐 심층 두 쪽. `picked` 는 고른 소식이 있는 분야:
    소식이 없는 분야의 빈 쪽은 이어 쓸 것이 아니다. None 이면 분야 쪽을 AI 가 쓰지 않는 모양이다."""
    if not isinstance(content, MonthlyContent) or (content.field_pages and picked is None):
        return []
    have, changed = written(content), other_topic(content, plan)
    again = {p for p in (STAGES, FIGURES) if changed or not have[STAGES]}
    bare = {name for f, name in fields_of(content).items() if f not in (picked or ())}
    return [p for p in names_of(content) if (not have[p] and p not in bare) or p in again]


def only(content: MonthlyContent, names: Collection[str]) -> MonthlyContent:
    """그 묶음의 글만 남긴다."""
    return _taken(MonthlyContent(), content, names)


def _taken(old: MonthlyContent, new: MonthlyContent, names: Collection[str]) -> MonthlyContent:
    """`old` 에 `new` 의 묶음을 넣는다. 심층의 앞쪽을 바꾸면 뒤쪽도 함께 바뀐다."""
    update: dict[str, object] = {
        n: getattr(new, n) for part, own in _OWN.items() if part in names for n in own
    }
    if STAGES in names:
        update["deep"] = new.deep
    elif FIGURES in names:
        back = {n: getattr(new.deep, n) for n in ("diagrams", "dark", "notes")}
        update["deep"] = old.deep.model_copy(update=back)
    if old.field_pages or new.field_pages:
        mine, was = fields_of(new), {p.field: p for p in old.field_pages}
        taken = {p.field: p for p in new.field_pages if mine[p.field] in names}
        update["field_pages"] = [*(was | taken).values()]
    return old.model_copy(update=update)


def joined(old: MonthlyContent, new: MonthlyContent, asked: Collection[str]) -> MonthlyContent:
    """이미 쓴 글은 그대로 두고, 이어 쓴 묶음 가운데 받은 것만 넣는다."""
    have = written(new)
    done = _taken(old, new, [p for p in asked if have.get(p) and p != IDEAS])
    return _with_ideas(done, old, new) if IDEAS in asked else done


def halves(content: MonthlyContent) -> list[str]:
    """시사점과 과제 제안 가운데 글이 있는 것."""
    return [name for key, name in HALVES.items() if getattr(content, key)]


def _with_ideas(
    done: MonthlyContent, first: MonthlyContent, then: MonthlyContent
) -> MonthlyContent:
    """시사점과 과제 제안을 저마다 `first` 에서, 비었으면 `then` 에서."""
    said = first if first.insights else then
    update = {"insights": said.insights, "insights_checked": said.insights_checked}
    return done.model_copy(update={**update, "proposals": first.proposals or then.proposals})


def empty(content: MonthlyContent) -> bool:
    """어느 묶음에도 글이 없는가."""
    return not (any(written(content).values()) or halves(content))


def written(content: MonthlyContent) -> dict[str, bool]:
    """묶음마다 글이 있는가."""
    deep = content.deep
    front = {
        GLANCE: bool(content.highlights),
        FLOW: any(w.lines for w in content.flow.weeks),
        STAGES: bool(deep.title.text and deep.body),
        FIGURES: bool(deep.diagrams or deep.notes or deep.dark.title.text),
    }
    if content.field_pages:
        names = fields_of(content)
        return front | {
            # "다른 쪽에 실은 소식" 한 줄은 앱이 적는다 — 그 쪽의 글을 썼다는 뜻이 아니다
            names[p.field]: bool(p.title.text and p.body)
            for p in content.field_pages
        }
    return front | {
        NEWS: bool(content.news),
        IDEAS: bool(content.insights and content.proposals),
    }


def unwritten(content: object, picked: Collection[str] | None = None) -> str:
    """월간에서 글이 없는 묶음을 알리는 글 — 모두 있거나 아직 쓰지 않았으면 빈칸. `picked` 는
    `to_write` 와 같다."""
    if not isinstance(content, MonthlyContent):
        return ""
    if content.field_pages:
        return _left(to_write(content, None, picked))
    have = written(content)
    half = [n for n in HALVES.values() if n not in halves(content)]
    names = [*(p for p in PARTS if not have[p] and p != IDEAS), *half]
    if len(half) == 2:
        names[-2:] = [IDEAS]
    return _left(names)


def _left(names: Sequence[str]) -> str:
    said = ", ".join(names)
    return f"글이 없는 묶음: {said}. [모자란 묶음만 이어 쓰기]를 눌러 주십시오." if said else ""


def filled(new: MonthlyContent, old: object) -> tuple[MonthlyContent, list[str], list[str]]:
    """(쓸 내용, 앞의 글을 그대로 둔 묶음, 비어 있는 묶음)."""
    have = written(new)
    every = names_of(new)
    gone = [p for p in every if not have[p]]
    before = written(old) if isinstance(old, MonthlyContent) else {}
    if not (gone and isinstance(old, MonthlyContent)):
        return new, [], gone
    kept = [p for p in gone if before.get(p) and p not in (STAGES, FIGURES, IDEAS)]
    whole = before[STAGES] and before[FIGURES] and old.deep.about == new.deep.about
    if before[STAGES] and (STAGES in gone or (FIGURES in gone and whole)):
        kept += [p for p in (STAGES, FIGURES) if before[p]]
    done = _taken(new, old, kept)
    if IDEAS in gone:
        done = _with_ideas(done, new, old)
        back = [n for n in halves(old) if n not in halves(new)]
        kept += [IDEAS] if len(back) == 2 else back
    if kept:
        done = done.model_copy(update={"hand_edited": old.hand_edited})
    now = written(done)
    names = [p for p in (*every, *HALVES.values()) if p in kept]
    return done, names, [p for p in every if not now[p]]
