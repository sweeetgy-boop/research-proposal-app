"""월간호를 쪽에 맞추기 (ADR 0147) — 글자를 줄이지 않고 한 걸음씩 내린다. 순수 함수.

넘친 쪽에서만 덜어 내고, 자리가 남으면 하나씩 다시 넣어 본다(`offers`). 중요한 줄(`strong`)과 한계를
말하는 글은 남기고, 덜 것이 없으면 그대로 두어 확정 전 점검이 칸을 알린다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass

from rra.domain.models.periodical import Overflow
from rra.domain.models.periodical_content import (
    DayLine,
    DeepArticle,
    FieldPage,
    MonthFlow,
    MonthlyContent,
    NewsRow,
    NoteBlock,
    Sentence,
    Stage,
    StageCase,
)
from rra.domain.models.periodical_diagram import BeforeAfter
from rra.domain.rules import periodical_field_fit as field_fit
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules.periodical_field_fit import with_next
from rra.domain.rules.periodical_fit import shorter_highlights

# 쪽마다 덜어 내는 칸 — 도해 안의 글만 넘친 것은 글을 덜어도 그대로다
_NAMES = {
    2: ("highlights",),
    3: ("flow",),
    4: ("deep.title", "deep.body", "deep.stages"),
    5: ("deep.dark", "deep.notes"),
    6: ("news",),
    7: ("insights", "proposals"),
    8: ("sources", "notes"),
}

LEAD_CHARS = 200  # 4쪽 첫 글 — 견본의 네 줄 안팎. 이보다 길면 사례보다 글을 먼저 던다


def _pages(content: MonthlyContent, overflows: Iterable[Overflow]) -> set[int]:
    """넘친 묶음 — 옛 모양의 쪽 번호로. 분야마다 한 쪽이면 앞의 다섯 쪽만 이 길로 덜고, 분야 쪽은
    `periodical_field_fit` 가 던다."""
    slots = {o.slot for o in overflows}
    if content.field_pages:
        slots = {s for s in slots if not s.startswith("page.") or int(s[5:]) <= 5}
    found = {
        page
        for page, names in _NAMES.items()
        if f"page.{page}" in slots
        or any(s == n or s.startswith(f"{n}.") for s in slots for n in names)
    }
    return found & {2, 3, 4, 5} if content.field_pages else found


def _cut(rows: Sequence[Sentence]) -> list[Sentence] | None:
    """마지막 AI 문장을 뺀 것. 하나뿐이거나 모두 사람이 쓴 글이면 None — 사람 글은 덜지 않는다."""
    at = next((n for n in reversed(range(len(rows))) if rows[n].by == "ai"), None)
    return None if at is None or len(rows) < 2 else [s for n, s in enumerate(rows) if n != at]


def _by_ai(*rows: Sentence) -> bool:
    return all(s.by == "ai" for s in rows)


def lighter(
    content: MonthlyContent, overflows: Iterable[Overflow], held: Collection[str] = ()
) -> MonthlyContent | None:
    """넘친 쪽마다 한 걸음 덜어 낸 내용. 덜 것이 없으면 None. `held`(주간호의 핵심 기사)의 흐름표
    줄은 내리지 않는다."""
    overflows = list(overflows)
    slots, pages = {o.slot for o in overflows}, _pages(content, overflows)
    update: dict[str, object] = {}
    if by_field := field_fit.lighter(content, overflows):
        update["field_pages"] = by_field
    if 2 in pages and (less := shorter_highlights(content.highlights)):
        update["highlights"] = less
    if 3 in pages and (flow := _less_flow(content.flow, slots, held)):
        update["flow"] = flow
    deep = content.deep
    if 4 in pages:
        deep = _less_front(deep, slots)
    if 5 in pages:
        deep = _less_back(deep, content.hand_edited)
    if deep is not content.deep:
        update["deep"] = deep
    if 6 in pages:
        update |= _less_news(content)
    if 7 in pages:
        update |= _less_ideas(content)
    if 8 in pages and not update.keys() & {"flow", "news"}:
        update |= _less_sources(content, held)
    return content.model_copy(update=update) if update else None


def _less_flow(flow: MonthFlow, slots: set[str], held: Collection[str]) -> MonthFlow | None:
    """줄이 가장 많은 주의 뒤 줄 하나 — 넘쳤다고 한 주가 먼저, 중요한 줄은 나중에."""

    def free(x: DayLine) -> bool:
        return _by_ai(x.text) and not set(x.text.sources) & set(held)

    rows = [w for w in flow.weeks if len(w.lines) > 1 and any(map(free, w.lines))]
    if not rows:
        lead = _cut(flow.lead)
        return flow.model_copy(update={"lead": lead}) if lead else None
    week = max(rows, key=lambda w: (f"flow.{w.start.isoformat()}" in slots, len(w.lines)))
    mine = [n for n, x in enumerate(week.lines) if free(x)]
    gone = max(mine, key=lambda n: (not week.lines[n].strong, n))
    lines = [x for n, x in enumerate(week.lines) if n != gone]
    done = week.model_copy(update={"lines": lines})
    return flow.model_copy(update={"weeks": [done if w is week else w for w in flow.weeks]})


def _shorter(body: Sequence[Sentence]) -> int:
    return sum(len(s.text) for s in body)


def _less_front(deep: DeepArticle, slots: set[str]) -> DeepArticle:
    """첫 글이 견본보다 길면 그 뒤 문장, 다음이 사례가 많은 상자, 다시 글. 제목이나 글만 넘쳤으면
    글이 먼저다."""
    full = [s for s in deep.stages if len(s.cases) > 1 and _cut([c.text for c in s.cases])]
    shorter = _cut(deep.body)
    boxed = "page.4" in slots or any(s.startswith("deep.stages.") for s in slots)
    if full and boxed and not (shorter and _shorter(deep.body) > LEAD_CHARS):

        def weight(s: Stage) -> tuple[int, int]:
            """넘친 상자가 아니라 사례가 많은 상자 — 아래 상자는 위 상자가 길어서 밀려난다."""
            return len(s.cases), _shorter([c.text for c in s.cases])

        most = max(full, key=weight)
        last = [c for c in most.cases if _by_ai(c.text)][-1]
        less = most.model_copy(update={"cases": [c for c in most.cases if c is not last]})
        return deep.model_copy(update={"stages": [less if s is most else s for s in deep.stages]})
    return deep.model_copy(update={"body": shorter}) if shorter else deep


def _less_back(deep: DeepArticle, by_hand: bool) -> DeepArticle:
    """짧은 글의 뒤 문장, 다음이 밝은 바탕의 둘째 도해, 마지막이 한계를 말하지 않는 짧은 글.
    도해에는 누가 고쳤는지가 없어 사람이 손댄 호(`by_hand`)에서는 내리지 않는다."""
    blocks = [n for n in (deep.dark, *deep.notes) if _cut(n.body)]
    if blocks:
        most = max(blocks, key=lambda n: (not n.limit, _shorter(n.body)))
        less = most.model_copy(update={"body": _cut(most.body)})
        notes = [less if n is most else n for n in deep.notes]
        return deep.model_copy(
            update={"dark": less if deep.dark is most else deep.dark, "notes": notes}
        )
    light = [d for d in deep.diagrams if not isinstance(d, BeforeAfter)]
    if len(light) > 1 and not by_hand:
        left = [d for d in deep.diagrams if d is not light[-1]]
        return deep.model_copy(update={"diagrams": left})
    plain: list[NoteBlock] = [n for n in deep.notes if not n.limit and _by_ai(n.title, *n.body)]
    if len(deep.notes) > 1 and plain:
        return deep.model_copy(update={"notes": [n for n in deep.notes if n is not plain[-1]]})
    return deep


def _less_news(content: MonthlyContent) -> dict[str, object]:
    """가장 긴 소식의 뒤 문장 하나 — 모두 한 문장이면 소식 하나를 내린다."""
    long = [r for r in content.news if _cut(r.body)]
    if not long:
        return _without_one(content, content.news)
    most = max(long, key=lambda r: _shorter(r.body))
    less = most.model_copy(update={"body": _cut(most.body)})
    return {"news": [less if r is most else r for r in content.news]}


def _without_one(content: MonthlyContent, rows: Sequence[NewsRow]) -> dict[str, object]:
    """`rows` 가운데 하나를 내린다 — 건수가 많은 분야의 뒤에서부터, 핵심에 오른 소식은 나중에.
    분야의 마지막 하나는 다른 분야도 모두 하나일 때만."""
    rows = [r for r in rows if _by_ai(r.title, *r.body)]
    if len(content.news) < 2 or not rows:
        return {}
    named = _named(content.model_copy(update={"news": []}))
    count = Counter(r.field for r in content.news)
    at = {r.id: n for n, r in enumerate(content.news)}
    gone = max(
        rows, key=lambda r: (count[r.field] > 1, not own(r) & named, count[r.field], at[r.id])
    )
    return {"news": _numbered(r for r in content.news if r is not gone)}


def _named(content: MonthlyContent) -> set[str]:
    return {i for _, text, ids in layout.sentences_of(content) if text for i in ids}


def own(row: NewsRow) -> set[str]:
    return {i for s in (row.title, *row.body) for i in s.sources}


def _numbered(rows: Iterable[NewsRow]) -> list[NewsRow]:
    return [r.model_copy(update={"id": f"r{n}"}) for n, r in enumerate(rows, 1)]


def _less_ideas(content: MonthlyContent) -> dict[str, object]:
    """시사점의 셋째 문장, 근거의 뒤 문장, 시사점, 마지막이 제안 하나 — 제안은 되도록 다 남긴다."""
    long = [p for p in content.proposals if _cut(p.basis)]
    insights = _cut(content.insights)
    if long and not (insights and len(content.insights) > 2):
        most = max(long, key=lambda p: _shorter(p.basis))
        less = most.model_copy(update={"basis": _cut(most.basis)})
        return {"proposals": [less if p is most else p for p in content.proposals]}
    if insights:
        return {"insights": insights}
    if len(content.proposals) > 1 and not content.hand_edited:  # 제목·할 일은 누가 썼는지 모른다
        return {"proposals": content.proposals[:-1]}
    return {}


def _less_sources(content: MonthlyContent, held: Collection[str]) -> dict[str, object]:
    """출처의 줄을 줄인다 — 가리키는 글이 하나뿐인 출처의 글을 내려야 준다. 흐름표의 굵지 않은
    줄이 먼저, 다음이 둘 이상인 분야의 소식. 주와 분야의 마지막 하나는 내리지 않는다."""
    times = Counter(
        i for _, text, ids in layout.sentences_of(content) if text for i in dict.fromkeys(ids)
    )
    for week in sorted(content.flow.weeks, key=lambda w: -len(w.lines)):
        for line in reversed(week.lines):
            alone = any(times[i] == 1 for i in line.text.sources)
            kept = line.strong or set(line.text.sources) & set(held)
            if len(week.lines) > 1 and alone and not kept and _by_ai(line.text):
                left = week.model_copy(update={"lines": [x for x in week.lines if x is not line]})
                weeks = [left if w is week else w for w in content.flow.weeks]
                return {"flow": content.flow.model_copy(update={"weeks": weeks})}
    named = _named(content.model_copy(update={"news": []}))
    count = Counter(r.field for r in content.news)
    alone = [r for r in content.news if count[r.field] > 1 and not own(r) <= named]
    return _without_one(content, alone)


def restored(
    before: MonthlyContent,
    after: MonthlyContent,
    left: Iterable[Overflow],
) -> MonthlyContent:
    """덜어도 넘침이 남은 쪽은 덜기 전으로 — 담당자가 온전한 글을 보고 고친다. 마지막 쪽은 다른
    쪽의 글을 되돌리면 더 넘치므로 던 채로 둔다."""
    left = list(left)
    pages = _pages(after, left)
    update: dict[str, object] = {"field_pages": field_fit.restored(before, after, left)}
    if 2 in pages:
        update["highlights"] = before.highlights
    if 3 in pages:
        update["flow"] = before.flow
    deep = {}
    if 4 in pages:
        deep |= {"body": before.deep.body, "stages": before.deep.stages}
    if 5 in pages:
        deep |= {n: getattr(before.deep, n) for n in ("dark", "notes", "diagrams")}
    if deep:
        update["deep"] = after.deep.model_copy(update=deep)
    if 6 in pages:
        update["news"] = before.news
    if 7 in pages:
        update |= {"insights": before.insights, "proposals": before.proposals}
    return after.model_copy(update=update)


def lowered(before: MonthlyContent, after: MonthlyContent) -> list[str]:
    """어느 칸에서 무엇을 내렸는가 — "한 달의 흐름 2027년 1월 1주 1건"."""
    names = layout.slots(before)
    out = []

    def told(label: str, less: int, unit: str = "건") -> None:
        if less > 0:
            out.append(f"{label} {less}{unit}")

    longer = sum(len(h.body) for h in before.highlights) - sum(
        len(h.body) for h in after.highlights
    )
    told("이달의 핵심", longer, "문장")
    for a, b in zip(before.flow.weeks, after.flow.weeks, strict=True):
        told(names[f"flow.{a.start.isoformat()}"], len(a.lines) - len(b.lines))
    told("한 달의 흐름의 첫 글", len(before.flow.lead) - len(after.flow.lead), "문장")
    for a, b in zip(before.deep.stages, after.deep.stages, strict=True):
        told(f"{names[f'deep.stages.{a.id}']}의 사례", len(a.cases) - len(b.cases))
    told("심층 주제 글", len(before.deep.body) - len(after.deep.body), "문장")
    back = [sum(len(n.body) for n in (c.deep.dark, *c.deep.notes)) for c in (before, after)]
    told("심층 주제 뒤쪽의 글", back[0] - back[1], "문장")
    told("심층 주제 도해", len(before.deep.diagrams) - len(after.deep.diagrams))
    field_fit.lowered(before, after, told)
    told("분야별 소식", len(before.news) - len(after.news))
    kept = [r for r in before.news if any(same(r, x) for x in after.news)]
    shorter = sum(len(r.body) for r in kept) - sum(len(r.body) for r in after.news)
    told("분야별 소식의 글", shorter, "문장")
    told("시사점", len(before.insights) - len(after.insights), "문장")
    told("과제 제안", len(before.proposals) - len(after.proposals))
    basis = [sum(len(p.basis) for p in ps[: len(after.proposals)])
             for ps in (before.proposals, after.proposals)]  # fmt: skip
    told("과제 제안의 근거", basis[0] - basis[1], "문장")
    return out


# ── 남은 자리에 다시 넣기 ─────────────────────────────────
@dataclass(frozen=True)
class Offer:
    """내린 글 하나를 다시 넣는 한 걸음. `key` 는 같은 것을 두 번 재지 않게 하는 이름."""

    page: int
    key: str
    put: Callable[[MonthlyContent], MonthlyContent]


def same(a: NewsRow, b: NewsRow) -> bool:
    return a.title == b.title and a.field == b.field


def _back[T](before: Sequence[T], after: Sequence[T], one: T) -> list[T]:
    """`one` 을 처음의 자리에."""
    return [x for x in before if x is one or any(x == y for y in after)]


def offers(before: MonthlyContent, after: MonthlyContent) -> Iterator[Offer]:
    """내린 것마다 하나 — 쪽 안에서는 먼저 넣어 볼 차례대로."""
    for n, h in enumerate(before.highlights):
        if len(after.highlights[n].body) < len(h.body):
            yield Offer(2, f"h{n}", lambda c, n=n, h=h: _with(c, "highlights", n, h))
    yield from _flow_offers(before.flow, after.flow)
    yield from _deep_offers(before.deep, after.deep)
    yield from _news_offers(before.news, after.news)
    at = fields.pages(after)
    for field, key, page in field_fit.offers(before.field_pages, after.field_pages):

        def put(c: MonthlyContent, page: FieldPage = page) -> MonthlyContent:
            rows = [page if p.field == page.field else p for p in c.field_pages]
            return _more(c, field_pages=rows)

        yield Offer(at[field], f"{field}.{key}", put)
    for p in before.proposals[len(after.proposals) :][:1]:
        one = p.model_copy(update={"basis": p.basis[:1]})
        yield Offer(7, p.id, lambda c, one=one: _more(c, proposals=[*c.proposals, one]))
    if (n := len(after.insights)) < len(before.insights):
        most = with_next(before.insights, after.insights)
        yield Offer(7, f"insights{n}", lambda c: _more(c, insights=most))
    for n, p in enumerate(after.proposals):
        if (k := len(p.basis)) < len(whole := before.proposals[n].basis):
            longer = p.model_copy(update={"basis": with_next(whole, p.basis)})
            yield Offer(7, f"{p.id}.{k}", lambda c, n=n, x=longer: _with(c, "proposals", n, x))


def _more(content: MonthlyContent, **update: object) -> MonthlyContent:
    return content.model_copy(update=update)


def _with(content: MonthlyContent, name: str, at: int, one: object) -> MonthlyContent:
    rows = list(getattr(content, name))
    rows[at] = one
    return _more(content, **{name: rows})


def _flow_offers(before: MonthFlow, after: MonthFlow) -> Iterator[Offer]:
    rows: list[tuple[int, int, int, DayLine]] = []
    for n, (a, b) in enumerate(zip(before.weeks, after.weeks, strict=True)):
        gone = [x for x in a.lines if x not in b.lines]
        rows += [(len(b.lines), n, k, x) for k, x in enumerate(gone)]
    for _, n, k, line in sorted(rows, key=lambda r: r[:3]):  # 줄이 적은 주부터

        def put(c: MonthlyContent, n: int = n, line: DayLine = line) -> MonthlyContent:
            lines = _back(before.weeks[n].lines, c.flow.weeks[n].lines, line)
            weeks = list(c.flow.weeks)
            weeks[n] = weeks[n].model_copy(update={"lines": lines})
            return _more(c, flow=c.flow.model_copy(update={"weeks": weeks}))

        yield Offer(3, f"w{n}.{k}.{line.text.text}", put)


def _deep_offers(before: DeepArticle, after: DeepArticle) -> Iterator[Offer]:
    def deep(c: MonthlyContent, **update: object) -> MonthlyContent:
        return _more(c, deep=c.deep.model_copy(update=update))

    short = [
        (len(b.cases), n)
        for n, (a, b) in enumerate(zip(before.stages, after.stages, strict=True))
        if len(b.cases) < len(a.cases)
    ]
    for k, n in sorted(short):  # 사례가 적은 상자부터
        cases = with_next(before.stages[n].cases, after.stages[n].cases)

        def put(c: MonthlyContent, n: int = n, cases: list[StageCase] = cases) -> MonthlyContent:
            stages = list(c.deep.stages)
            stages[n] = stages[n].model_copy(update={"cases": cases})
            return deep(c, stages=stages)

        yield Offer(4, f"s{n}.{k}", put)
    if (k := len(after.body)) < len(before.body):
        longer_body = with_next(before.body, after.body)
        yield Offer(4, f"body{k}", lambda c: deep(c, body=longer_body))
    for note in before.notes:
        if all(x.id != note.id for x in after.notes):
            one = note.model_copy(update={"body": note.body[:1]})

            def back(c: MonthlyContent, one: NoteBlock = one) -> MonthlyContent:
                have = {x.id: x for x in (*c.deep.notes, one)}
                return deep(c, notes=[have[x.id] for x in before.notes if x.id in have])

            yield Offer(5, note.id, back)
    if len(after.diagrams) < len(before.diagrams):
        yield Offer(5, "diagrams", lambda c: deep(c, diagrams=before.diagrams))
    olds = {x.id: x for x in (before.dark, *before.notes)}
    for note in (after.dark, *after.notes):
        if (k := len(note.body)) < len(olds[note.id].body):
            longer = note.model_copy(update={"body": with_next(olds[note.id].body, note.body)})

            def more(c: MonthlyContent, x: NoteBlock = longer) -> MonthlyContent:
                dark = x if c.deep.dark.id == x.id else c.deep.dark
                return deep(c, dark=dark, notes=[x if y.id == x.id else y for y in c.deep.notes])

            yield Offer(5, f"{note.id}.{k}", more)


def _news_offers(before: Sequence[NewsRow], after: Sequence[NewsRow]) -> Iterator[Offer]:
    """없는 분야의 소식, 나머지 소식(한 문장으로), 다음이 줄인 글의 뒤 문장."""
    fields = {r.field for r in after}
    gone = [(n, r) for n, r in enumerate(before) if not any(same(r, x) for x in after)]
    for n, row in sorted(gone, key=lambda g: g[1].field in fields):

        def put(c: MonthlyContent, row: NewsRow = row) -> MonthlyContent:
            one = row.model_copy(update={"body": row.body[:1]})
            now = [*c.news, one]
            found = (next((x for x in now if same(r, x)), None) for r in before)
            return _more(c, news=_numbered(x for x in found if x))

        yield Offer(6, f"r{n}", put)
    for n, old in enumerate(before):
        now = next((x for x in after if same(old, x)), None)
        if now is None or (k := len(now.body)) >= len(old.body):
            continue

        body = with_next(old.body, now.body)

        def longer(
            c: MonthlyContent, old: NewsRow = old, body: list[Sentence] = body
        ) -> MonthlyContent:
            return _more(c, news=[x.model_copy(update={"body": body}) if same(old, x) else x
                                  for x in c.news])  # fmt: skip

        yield Offer(6, f"r{n}.{k}", longer)


def refused(tried: Sequence[Offer], now: MonthlyContent, over: Iterable[Overflow]) -> list[Offer]:
    """넣어 보니 넘친 쪽의 것. 마지막 쪽이 넘쳤으면 출처를 늘린 것도."""
    over = list(over)
    pages = _pages(now, over)
    have = _named(now)
    if now.field_pages:
        at = fields.pages(now)
        pages = pages | {at[f] for f in field_fit.over(now, over)}
        return [o for o in tried if o.page in pages]
    return [o for o in tried if o.page in pages or (8 in pages and not _named(o.put(now)) <= have)]
