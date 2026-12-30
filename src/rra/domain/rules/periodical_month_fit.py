"""월간호를 쪽에 맞추기 (ADR 0147) — 글자를 줄이지 않고 한 걸음씩 내린다. 순수 함수.

넘친 쪽에서만 덜어 낸다. 중요한 줄(`strong`)과 한계를 말하는 글은 남기고, 덜 것이 없으면 그대로 두어
확정 전 점검이 칸을 알린다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence

from rra.domain.models.periodical import Overflow
from rra.domain.models.periodical_content import (
    DeepArticle,
    MonthFlow,
    MonthlyContent,
    NewsRow,
    NoteBlock,
    Sentence,
    Stage,
)
from rra.domain.rules import periodical_layout as layout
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


def _pages(overflows: Iterable[Overflow]) -> set[int]:
    slots = {o.slot for o in overflows}
    return {
        page
        for page, names in _NAMES.items()
        if f"page.{page}" in slots
        or any(s == n or s.startswith(f"{n}.") for s in slots for n in names)
    }


def lighter(content: MonthlyContent, overflows: Iterable[Overflow]) -> MonthlyContent | None:
    """넘친 쪽마다 한 걸음 덜어 낸 내용. 덜 것이 없으면 None."""
    overflows = list(overflows)
    slots, pages = {o.slot for o in overflows}, _pages(overflows)
    update: dict[str, object] = {}
    if 2 in pages and (less := shorter_highlights(content.highlights)):
        update["highlights"] = less
    if 3 in pages and (flow := _less_flow(content.flow, slots)):
        update["flow"] = flow
    deep = content.deep
    if 4 in pages:
        deep = _less_front(deep, slots)
    if 5 in pages:
        deep = _less_back(deep)
    if deep is not content.deep:
        update["deep"] = deep
    if 6 in pages:
        update |= _less_news(content, alone=False)
    elif 8 in pages:  # 출처의 줄은 가리키는 글이 없어져야 준다
        update |= _less_news(content, alone=True)
    if 7 in pages:
        if len(content.insights) > 1:
            update["insights"] = content.insights[:-1]
        elif len(content.proposals) > 1:
            update["proposals"] = content.proposals[:-1]
    return content.model_copy(update=update) if update else None


def _less_flow(flow: MonthFlow, slots: set[str]) -> MonthFlow | None:
    """줄이 가장 많은 주의 뒤 줄 하나 — 넘쳤다고 한 주가 먼저, 중요한 줄은 나중에."""
    rows = [w for w in flow.weeks if len(w.lines) > 1]
    if not rows:
        return flow.model_copy(update={"lead": flow.lead[:-1]}) if len(flow.lead) > 1 else None
    week = max(rows, key=lambda w: (f"flow.{w.start.isoformat()}" in slots, len(w.lines)))
    plain = [n for n, x in enumerate(week.lines) if not x.strong]
    gone = plain[-1] if plain else len(week.lines) - 1
    lines = [x for n, x in enumerate(week.lines) if n != gone]
    done = week.model_copy(update={"lines": lines})
    return flow.model_copy(update={"weeks": [done if w is week else w for w in flow.weeks]})


def _shorter(body: Sequence[Sentence]) -> int:
    return sum(len(s.text) for s in body)


def _less_front(deep: DeepArticle, slots: set[str]) -> DeepArticle:
    """사례가 많은 상자부터, 다음이 글의 뒤 문장. 제목이나 글만 넘쳤으면 글이 먼저다."""
    full = [s for s in deep.stages if len(s.cases) > 1]
    boxed = "page.4" in slots or any(s.startswith("deep.stages.") for s in slots)
    if full and boxed:

        def weight(s: Stage) -> tuple[bool, int, int]:
            said = _shorter([c.text for c in s.cases])
            return f"deep.stages.{s.id}" in slots, len(s.cases), said

        most = max(full, key=weight)
        less = most.model_copy(update={"cases": most.cases[:-1]})
        return deep.model_copy(update={"stages": [less if s is most else s for s in deep.stages]})
    if len(deep.body) > 1:
        return deep.model_copy(update={"body": deep.body[:-1]})
    return deep


def _less_back(deep: DeepArticle) -> DeepArticle:
    blocks = [n for n in (deep.dark, *deep.notes) if len(n.body) > 1]
    if blocks:
        most = max(blocks, key=lambda n: (not n.limit, _shorter(n.body)))
        less = most.model_copy(update={"body": most.body[:-1]})
        notes = [less if n is most else n for n in deep.notes]
        return deep.model_copy(
            update={"dark": less if deep.dark is most else deep.dark, "notes": notes}
        )
    plain: list[NoteBlock] = [n for n in deep.notes if not n.limit]
    if len(deep.notes) > 1 and plain:
        return deep.model_copy(update={"notes": [n for n in deep.notes if n is not plain[-1]]})
    return deep


def _less_news(content: MonthlyContent, *, alone: bool) -> dict[str, object]:
    """소식 하나를 내린다 — 건수가 많은 분야의 뒤에서부터, 핵심에 오른 소식은 나중에. `alone` 이면
    다른 글이 가리키지 않는 소식만(내려야 출처의 줄이 준다)."""
    rest = content.model_copy(update={"news": []})
    named = {i for _, text, ids in layout.sentences_of(rest) if text for i in ids}
    count = Counter(r.field for r in content.news)

    def own(row: NewsRow) -> set[str]:
        return {i for s in (row.title, *row.body) for i in s.sources}

    rows = [r for r in content.news if not alone or not own(r) <= named]
    if len(content.news) < 2 or not rows:
        return {}
    at = {r.id: n for n, r in enumerate(content.news)}
    gone = max(
        rows, key=lambda r: (count[r.field] > 1, not own(r) & named, count[r.field], at[r.id])
    )
    left = [r for r in content.news if r is not gone]
    return {"news": [r.model_copy(update={"id": f"r{n}"}) for n, r in enumerate(left, 1)]}


def restored(
    before: MonthlyContent,
    after: MonthlyContent,
    first: Iterable[Overflow],
    left: Iterable[Overflow],
) -> MonthlyContent:
    """덜어도 넘침이 남은 쪽은 덜기 전으로 — 담당자가 온전한 글을 보고 고친다."""
    pages, began = _pages(left), _pages(first)
    update: dict[str, object] = {}
    if 2 in pages:
        update["highlights"] = before.highlights
    if 3 in pages:
        update["flow"] = before.flow
    deep = {}
    if 4 in pages:
        deep |= {"body": before.deep.body, "stages": before.deep.stages}
    if 5 in pages:
        deep |= {"dark": before.deep.dark, "notes": before.deep.notes}
    if deep:
        update["deep"] = after.deep.model_copy(update=deep)
    if 6 in pages or (8 in pages and 6 not in began):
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
    told("분야별 소식", len(before.news) - len(after.news))
    told("시사점", len(before.insights) - len(after.insights), "문장")
    told("과제 제안", len(before.proposals) - len(after.proposals))
    return out
