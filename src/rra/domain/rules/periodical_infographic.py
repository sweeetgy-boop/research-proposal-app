"""연구를 견주어 보이는 인포그래픽 칸의 규칙 (ADR 0150). 순수 함수.

카드마다 수·막대·단계와 짧은 글을 담는다. 그림을 붙이지 않고 글과 값으로 저장하므로 수는 여느
글처럼 자료와 견준다. 막대의 길이는 값에서 셈하고, 기준과 견준 막대("+7%")는 비율로만 그린다 —
기준의 값을 지어 적지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import TYPE_CHECKING

from rra.domain.models.periodical import Issue
from rra.domain.models.periodical_content import (
    Content,
    InfoBar,
    InfoCard,
    Infographic,
    InfoSide,
    Sentence,
)
from rra.domain.rules import periodical_research as research
from rra.domain.rules.periodical_values import amount

if TYPE_CHECKING:
    from rra.domain.rules.periodical_text import _Pass

BASE = "기준"
NOT_BOTH = "연구 칸과 인포그래픽은 한 쪽에 하나만 넣을 수 있습니다."
NOT_STUDY = "인포그래픽의 글과 수에는 연구 자료를 출처로 답니다."
UNDATED = "인포그래픽에는 나온 날을 아는 연구만 실을 수 있습니다."
BARS = "막대는 단위가 같은 값끼리, 또는 기준 하나와 그보다 몇 % 많거나 적은 값으로 넣어 주십시오."
NO_CAUTION = "인포그래픽에는 어떤 조건의 결과인지 밝히는 안내 문장이 있어야 합니다."
NO_TITLE = "인포그래픽의 칸마다 제목이 있어야 합니다."


def boxes(content: Content) -> Iterator[tuple[str, Infographic]]:
    for p in content.field_pages:
        if p.infographic:
            yield f"fields.{p.field}.infographic", p.infographic


def sentences(at: str, box: Infographic | None) -> Iterator[tuple[str, Sentence]]:
    """(자리, 글) — 출처가 있는 글을 찍는 차례대로."""
    for c in box.cards if box else ():
        slot = f"{at}.{c.id}"
        yield slot, c.title
        yield from ((slot, f.label) for f in c.figures)
        yield from ((slot, s) for s in c.body)
    for side in box.sides if box else ():
        yield from ((f"{at}.{side.id}", s) for s in (side.title, *side.body))


def cited(box: Infographic) -> list[str]:
    return list(dict.fromkeys(i for _, s in sentences("", box) for i in s.sources))


def tags(cards: Sequence[InfoCard]) -> list[str]:
    """카드의 갈래 — 같은 갈래가 여럿이면 차례를 붙인다("비용 1"·"비용 2")."""
    every, out = [c.tag for c in cards], []
    for n, tag in enumerate(every):
        many = tag and every.count(tag) > 1
        out.append(f"{tag} {every[: n + 1].count(tag)}" if many else tag)
    return out


# ── 막대 ─────────────────────────────────────────────────
def bar_text(bar: InfoBar) -> str:
    """막대 옆에 찍는 값 — "20개"·"기준"·"+7%"."""
    if bar.against == "base":
        return BASE
    sign = {"more": "+", "less": "-"}.get(bar.against, "")
    m = bar.figure.measure
    return f"{sign}{m.value}{m.unit}"


def shares(bars: Sequence[InfoBar]) -> list[float] | None:
    """막대마다 가장 긴 것의 몇 % 인가. 견줄 수 없는 값이면 None."""
    sizes, units = [], set()
    for bar in bars:
        if bar.against == "base":
            sizes.append(100.0)
            continue
        if (found := amount(bar.figure.measure)) is None:
            return None
        size, unit = found
        units.add(unit)
        sizes.append({"": size, "more": 100 + size, "less": 100 - size}[bar.against])
    kinds = [b.against for b in bars]
    alone = not any(kinds)
    if len(bars) < 2 or len(units) != 1 or min(sizes) < 0 or max(sizes) <= 0:
        return None
    if not alone and (kinds.count("base") != 1 or "" in kinds or units != {"%"}):
        return None
    return [round(100 * x / max(sizes), 1) for x in sizes]


# ── 글 자리를 도는 길 ─────────────────────────────────────
def through(do: _Pass, at: str, box: Infographic | None) -> Infographic | None:
    if box is None:
        return None
    every = cited(box)
    cards = [_card(do, f"{at}.{c.id}", c) for c in box.cards]
    sides = [_side(do, f"{at}.{s.id}", s) for s in box.sides]
    told = {k: do.free(at, getattr(box, k), every) for k in ("title", "subtitle", "caution")}
    cards = [c for c in cards if c.title.text]
    if not cards:
        return None
    return box.model_copy(
        update={**told, "cards": cards, "sides": [s for s in sides if s.title.text]}
    )


def _card(do: _Pass, slot: str, c: InfoCard) -> InfoCard:
    sources = c.title.sources
    figures = []
    for f in c.figures:
        near = "\n".join((f"{f.figure.measure.text} {f.after}", f.label.text))
        kept = do.figure(slot, f.figure, near)
        if kept.measure.value or kept.word:
            told = {
                "after": do.free(slot, f.after, [f.figure.item]),
                "label": do.one(slot, f.label),
            }
            figures.append(f.model_copy(update={"figure": kept, **told}))
    near = "\n".join([c.title.text, *(s.text for s in c.body)])
    bars = [
        b.model_copy(
            update={
                "label": do.free(slot, b.label, sources),
                "figure": b.figure
                if b.against == "base"
                else do.figure(slot, b.figure, f"{b.label} {b.figure.measure.text}\n{near}"),
            }
        )
        for b in c.bars
    ]
    if any(b.against != "base" and not b.figure.measure.value for b in bars):
        bars = []  # 하나라도 빠지면 견줄 수 없다
    steps = [
        s.model_copy(update={k: do.free(slot, getattr(s, k), sources) for k in ("label", "note")})
        for s in c.steps
    ]
    return c.model_copy(
        update={
            "tag": do.free(slot, c.tag, sources),
            "title": do.one(slot, c.title),
            "steps": steps if all(s.label for s in steps) else [],
            "figures": figures,
            "bars": bars,
            "body": do.lines(slot, c.body),
        }
    )


def _side(do: _Pass, slot: str, side: InfoSide) -> InfoSide:
    return side.model_copy(
        update={"title": do.one(slot, side.title), "body": do.lines(slot, side.body)}
    )


# ── 검사 ─────────────────────────────────────────────────
def misfits(content: Content, issue: Issue) -> Iterator[tuple[str, str]]:
    """저장할 수 없는 것 — (자리, 까닭)."""
    items = {i.id: i for i in issue.studies if i.study}
    for p in content.field_pages:
        if p.infographic and p.research:
            yield f"fields.{p.field}.infographic", NOT_BOTH
    for at, box in boxes(content):
        for slot, s in sentences(at, box):
            found = [items[i] for i in s.sources if i in items]
            if s.text and (len(found) != len(s.sources) or not found):
                yield slot, NOT_STUDY
            if any(i.published.value is None for i in found):
                yield slot, UNDATED
            for item in found:
                for why in research.claims(item.study, s.text, issue.period.end):
                    yield slot, why
        for c in box.cards:
            slot = f"{at}.{c.id}"
            used = [f.figure.item for f in c.figures]
            used += [b.figure.item for b in c.bars if b.against != "base"]
            if any(i not in c.title.sources for i in used):
                yield slot, NOT_STUDY
            if c.bars and shares(c.bars) is None:
                yield slot, BARS


def problems(content: Content) -> Iterator[tuple[str, str]]:
    """확정을 막는 것."""
    for at, box in boxes(content):
        if not box.caution:
            yield at, NO_CAUTION
        if not box.title or not all(x.title.text for x in (*box.cards, *box.sides)):
            yield at, NO_TITLE
