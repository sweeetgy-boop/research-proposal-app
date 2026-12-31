"""시사점 후보의 규칙 (ADR 0152) — 월간의 시사점 쪽. 순수 함수.

사실은 이 호에 실린 문장을 글자 그대로 옮긴다. AI 는 어느 문장을 묶을지와 그 뜻만 적는다. 뜻에 적힌
수는 묶은 사실에 있는 것이어야 한다. 싣는 것은 담당자가 고른 것뿐이고, 확인해야 확정된다.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.domain.models.periodical_content import (
    Content,
    Implication,
    Implications,
    ImpliedFact,
    MonthlyContent,
    Sentence,
)
from rra.domain.models.periodical_studies import Implied, ImpliedChoice
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_research as research
from rra.domain.rules.periodical_numbers import unknown_numbers

FEWEST, MOST, FACTS = 2, 3, 2
LINE_CHARS = 20  # 이보다 짧은 줄은 제목 조각이라 사실로 쓰지 않는다
HOW_MANY = "시사점은 2개나 3개를 골라 주십시오."
NOT_THERE = "없는 후보입니다. 화면을 새로 고쳐 주십시오."
CHANGED = "이 호의 글이 바뀌어 사실이 본문과 다른 후보가 있습니다. 후보를 다시 찾아 주십시오."
GONE = "사실로 쓴 문장이 지금 본문에 없습니다."
SAME_SOURCE = "두 사실의 출처가 같습니다."
SHARED = "다른 후보와 같은 사실을 씁니다."
_ENDS = re.compile(r"(?<=[.!?])\s+")
_SKIP = ("implications", "insights", "proposals", "highlights")


@dataclass(frozen=True)
class Line:
    """사실로 쓸 수 있는 문장 하나."""

    slot: str
    text: str
    sources: tuple[str, ...]


def lines(content: Content | None) -> dict[str, Line]:
    """번호 → 이 호의 문장. 핵심 5가지는 본문을 되풀이하므로 뺀다. 같은 글은 한 번만."""
    if not isinstance(content, MonthlyContent):
        return {}
    seen: dict[str, Line] = {}
    for slot, text, sources in layout.sentences_of(content):
        whole = text.rstrip().endswith((".", "다")) and len(text) >= LINE_CHARS
        if whole and sources and not slot.startswith(_SKIP):
            seen.setdefault(text, Line(slot, text, tuple(sources)))
    return {f"f{n}": x for n, x in enumerate(seen.values(), 1)}


def row_from(row: Mapping[str, Any], known: Mapping[str, Line], number: int) -> ImpliedChoice:
    """AI 의 답 한 줄. 사실은 번호로만 받고 글은 이 호의 것을 옮긴다."""
    found = row.get("facts")
    facts: list[ImpliedFact] = []
    for f in found if isinstance(found, list) else []:
        line = known.get(str(f.get("id"))) if isinstance(f, Mapping) else None
        if line and line.text not in {x.text.text for x in facts} and len(facts) < FACTS:
            text = Sentence(text=line.text, sources=list(line.sources))
            facts.append(ImpliedFact(label=_one(f.get("label"), 10), text=text))
    made = Implication(
        id=f"i{number}",
        title=_one(row.get("title"), 100),
        facts=facts,
        reading=_one(row.get("reading"), 400),
    )
    return ImpliedChoice(row=made, reason=_one(row.get("reason"), 200))


def _one(value: Any, most: int) -> str:
    text = " ".join(value.split()) if isinstance(value, str) else ""
    return text if len(text) <= most else ""


def sources_of(row: Implication) -> list[str]:
    return list(dict.fromkeys(i for f in row.facts for i in f.text.sources))


def wrong(row: Implication) -> Iterator[str]:
    """이 후보를 보이지 않는 까닭. 이름과 주장은 부르는 쪽이 출처와 견준다."""
    if len(row.facts) < FACTS:
        yield "[이 호의 문장]의 번호로 서로 다른 사실 두 개를 고른다."
    elif len(sources_of(row)) < 2:
        yield "두 사실의 출처가 같다. 서로 다른 소식의 문장을 묶는다."
    if not row.title or not row.reading:
        yield "제목과 해석을 짧게 쓴다."
    elif len([x for x in _ENDS.split(row.reading) if x]) != 2:
        yield "해석은 두 문장으로 쓴다."
    text = f"{row.title} {row.reading}"
    if research.preaches(text):
        yield "할 일, 과제, 의견을 쓰지 않는다. 사실이 뜻하는 바만 쓴다."
    known = [f.text.text for f in row.facts]
    if new := unknown_numbers(research.without_grouping(text), known, ()):
        yield f"고른 사실에 없는 수를 썼다: {', '.join(new)}"


def lead_ok(text: str) -> bool:
    """첫 문장에는 수를 쓰지 않는다 — 어느 시사점을 고를지 아직 모른다."""
    plain = research.without_grouping(text)
    return not research.preaches(text) and not unknown_numbers(plain, (), ())


def distinct(rows: Sequence[ImpliedChoice], most: int) -> list[ImpliedChoice]:
    """같은 두 사실을 묶은 것은 앞의 하나만. 번호를 다시 매긴다."""
    seen: set[frozenset[str]] = set()
    out: list[ImpliedChoice] = []
    for c in rows:
        key = frozenset(f.text.text for f in c.row.facts)
        if key not in seen and len(out) < most:
            seen.add(key)
            row = c.row.model_copy(update={"id": f"i{len(out) + 1}"})
            out.append(c.model_copy(update={"row": row}))
    return out


def notes(found: Implied, content: Content | None) -> dict[str, tuple[bool, tuple[str, ...]]]:
    """후보 → (고를 수 있는가, 걸리는 점)."""
    now = {x.text for x in lines(content).values()}
    out = {}
    for c in found.rows:
        texts = {f.text.text for f in c.row.facts}
        others = {f.text.text for o in found.rows if o is not c for f in o.row.facts}
        there = texts <= now
        said = [t for bad, t in ((not there, GONE), (bool(texts & others), SHARED)) if bad]
        out[c.row.id] = (there, tuple(said))
    return out


def wrong_picks(found: Implied, picks: Sequence[str], content: Content | None) -> str:
    known = notes(found, content)
    if len(set(picks)) != len(picks) or any(p not in known for p in picks):
        return NOT_THERE
    if not FEWEST <= len(picks) <= MOST:
        return HOW_MANY
    return "" if all(known[p][0] for p in picks) else CHANGED


def first_picks(found: Implied, content: Content | None) -> list[str]:
    """규칙의 맨 앞 것 — 사실이 겹치지 않는 것부터. 모자라면 빈 목록이다."""
    known, used, out = notes(found, content), set[str](), []
    for c in found.rows:
        texts = {f.text.text for f in c.row.facts}
        if known[c.row.id][0] and not texts & used and len(out) < MOST:
            used |= texts
            out.append(c.row.id)
    return out if len(out) >= FEWEST else []


def with_picks(content: MonthlyContent, found: Implied, picks: Sequence[str]) -> MonthlyContent:
    """고른 것을 쪽에 넣는다. 이미 넣어 고친 것은 그 글을 그대로 두고, 새 것은 확인 전이다."""
    old = content.implications or Implications()
    same = {_key(r): r for r in old.rows}
    by_id = {c.row.id: c.row for c in found.rows}
    rows: list[Implication] = []
    for p in picks:
        row = same.get(_key(by_id[p]), by_id[p].model_copy(update={"checked": False}))
        rows.append(row.model_copy(update={"id": f"r{len(rows) + 1}"}))
    heads = {"lead": old.lead or found.lead, "point": old.point or found.point}
    return content.model_copy(update={"implications": Implications(**heads, rows=rows)})


def picked(found: Implied, content: Content | None) -> list[str]:
    """쪽에 들어가 있는 후보 — 사실이 같은 것."""
    own = content.implications if isinstance(content, MonthlyContent) else None
    have: Collection[Any] = {_key(r) for r in own.rows} if own else ()
    return [c.row.id for c in found.rows if _key(c.row) in have]


def _key(row: Implication) -> frozenset[str]:
    return frozenset(f.text.text for f in row.facts)
