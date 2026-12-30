"""고친 문단을 원래 글과 견주는 AI 에 물을 것과 답 얹기 (ADR 0145·0148) — 순수 함수.

묻는 글의 모양은 연구보고서의 견주기(`report_compare`)와 같은 것을 쓴다. 답은 "같다·다르다" 가
아니라 **무엇이 바뀌었는지**(갈래)와 원문 구절·고친 구절이다. 단계는 규칙이 정한다(`edit_levels`).

- 구절이 실제 글에 없으면 그 답은 쓰지 않는다. 그 문장의 의심도 지우지 않는다.
- 답은 의심만 지운다. 규칙이 아는 표시와 버린 문장은 되돌리지 못하고, AI 는 문장을 버리지 못한다.
- 수·부정·조건·때·기관·출처의 의심은 AI 가 **그 갈래가 같다**고 콕 집어 답했을 때만 지운다.
- 답이 없으면 의심을 모두 경고로 보이고 견주지 못했다고 말한다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from rra.domain.models.edit_rewrite import RewriteNotice
from rra.domain.rules import edit_levels, edit_marks, edit_words
from rra.domain.rules import edit_rewrite as rules
from rra.domain.rules import invented_claims as claims
from rra.domain.rules.edit_levels import KINDS
from rra.domain.rules.edit_marks import Mark, Source
from rra.domain.rules.report_compare import Item

# 규칙의 의심 → 꼭 따져 볼 갈래. whole = 고친 문단 전체다(빠진 것도 본다), again = 문장은 따로
# 물었으므로 빠진 것과 `look` 의 갈래만 답한다
LOOK_FOR: dict[str, str] = {
    "whole": "lost", "again": "rest", "achieved": "force", "tense_unclear": "force",
    "done_to_plan": "force", "will_lost": "force", "hedge_lost": "force",
    "force_changed": "force", "now_to_plan": "force", "limit_changed": "part",
    "cause_added": "cause", "aside_added": "new", "new_words": "new", "swapped_words": "target",
    "cited": "source", "named": "source", "counted": "new", "number_order": "pair",
    "negation_changed": "negation", "direction_changed": "converse", "bound": "bound",
    "bound_changed": "bound", "unrelated": "new", "flipped": "negation",
}  # fmt: skip
_OUTSIDE = frozenset({"unrelated", "counted", "cited", "named"})  # 원래 글 밖에서 왔을 수 있는 것
_ADDED = frozenset({"new", "decor", "source"})  # 더한 말일 수 있다 — 원문 구절이 없어도 된다
_GONE = frozenset({"lost", "omitted"})  # 빠진 말 — 고친 구절이 없다


@dataclass(frozen=True)
class Found:
    """달라진 것 하나. mine = 고친 구절, theirs = 원문 구절 — 둘 다 실제 글에 있는 것만."""

    kind: str
    mine: str = ""
    theirs: str = ""


@dataclass(frozen=True)
class Compared:
    """문장 하나의 답. same = 따져 보고 같다고 한 갈래, sound 가 아니면 쓸 수 없는 답이 섞였다."""

    found: tuple[Found, ...] = ()
    same: frozenset[str] = frozenset()
    sound: bool = True

    def clears(self, mark: Mark) -> bool:
        """이 답이 그 의심을 지우는가."""
        return self.rest(mark) is None

    def rest(self, mark: Mark) -> Mark | None:
        """답을 듣고도 남는 의심. 달라진 것을 하나라도 짚은 답은 **짚은 자리의 의심만** 지운다 —
        옅은 답 하나가 같은 문장의 다른 의심까지 지우지 않는다."""
        if mark.sure or not self.sound:
            return mark
        if LOOK_FOR.get(mark.code, "") in self.same:
            return None
        if guarded(mark):
            return mark
        if not self.found:
            return None
        spots = [x for f in self.found for x in (f.mine, f.theirs) if x]
        left = tuple(w for w in mark.items if not any(edit_levels.touches(w, x) for x in spots))
        return replace(mark, items=left) if left else None


def guarded(mark: Mark) -> bool:
    """그 갈래가 같다고 콕 집어 답해야 지워지는 의심인가."""
    return mark.code in _OUTSIDE or LOOK_FOR.get(mark.code, "") in edit_levels.CONFIRMED


# ── 답 읽기 ───────────────────────────────────────────────
_MARKS = re.compile(r"[^0-9A-Za-z가-힣%℃.]+")


def _tight(text: str) -> str:
    return _MARKS.sub("", text).strip(".")


def read(data: Any, items: Sequence[Item]) -> dict[int, Compared] | None:
    """문장의 차례 → 답. 답하지 않은 문장은 넣지 않는다. 답의 꼴이 아니면 None."""
    rows = data.get("answers") if isinstance(data, Mapping) else None
    if not isinstance(rows, list):
        return None
    out: dict[int, Compared] = {}
    index = {f"s{n}": n - 1 for n in range(1, len(items) + 1)}
    for row in rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("found"), list):
            continue
        sid = row.get("s")
        if not isinstance(sid, str) or sid not in index or index[sid] in out:
            continue
        item = items[index[sid]]
        got = [_found(x, item) for x in row["found"]]
        same = row.get("same")
        out[index[sid]] = Compared(
            tuple(dict.fromkeys(f for f in got if f is not None and not _elsewhere(f, item))),
            frozenset(k for k in same if k in KINDS) if _strings(same) else frozenset(),
            None not in got,
        )
    return out if out or not items else None


def _elsewhere(f: Found, item: Item) -> bool:
    """빠졌다는 말이 고친 문단이 아니라 함께 준 다른 글에만 있는가 — 그 글은 원래 빠져 있다."""
    own = [t for k, t in item.evidence if k.endswith(":text")]
    return f.kind in _GONE and not any(_in(f.theirs, t) for t in own)


def _was_there(quote: str, item: Item) -> bool:
    """더했다는 말이 고른 문단에 이미 그대로 있는가."""
    had = {w.strip(".,") for k, t in item.evidence if k.endswith(":text") for w in t.split()}
    return all(w.strip(".,") in had for w in quote.split())


def _strings(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def _in(quote: str, text: str) -> bool:
    """따온 구절이 그 글에 있는가. 한 글자("꼭"·"눈")는 낱말의 첫머리일 때만."""
    q = _tight(quote)
    if len(q) == 1:
        return any(_tight(w).startswith(q) for w in text.split())
    return bool(q) and q in _tight(text)


def _found(row: Any, item: Item) -> Found | None:
    if not isinstance(row, Mapping) or not isinstance(kind := row.get("kind"), str):
        return None
    if kind not in KINDS:
        return None
    mine, theirs = row.get("mine") or "", row.get("quote") or ""
    if not isinstance(mine, str) or not isinstance(theirs, str):
        return None
    here = _in(mine, item.sentence)
    there = any(_in(theirs, t) for _, t in item.evidence)
    if kind in _GONE:
        return Found(kind, "", theirs.strip()) if there else None
    if not here or (not there and kind not in _ADDED):
        return None
    if kind == "decor" and _was_there(mine, item):
        return None  # 원래 있던 말은 더한 꾸밈말이 아니다
    return Found(kind, mine.strip(), theirs.strip() if there else "")


# ── 물을 것 ───────────────────────────────────────────────
@dataclass(frozen=True)
class Question:
    """물음 하나 — 어느 문단의 몇째 문장인가. sentence 가 None 이면 문단 전체다."""

    change: int
    sentence: int | None
    whole: bool
    item: Item


def questions(
    found: rules.Assessed, sources: Sequence[Source], cell_texts: Sequence[str] = ()
) -> list[Question]:
    out: list[Question] = []
    for n, (change, marked, src) in enumerate(
        zip(found.changes, found.marked, sources, strict=True)
    ):
        if change.state != "changed":
            continue
        evidence = _evidence(f"p{n + 1}", src, cell_texts, marked.sentences)
        whole_look = ("whole", *_doubted(marked.whole))
        only = len(marked.sentences) == 1
        last = ""
        for k, sentence in enumerate(marked.sentences):
            if only or edit_marks.bare(sentence) not in {
                edit_marks.bare(s) for s in edit_marks.sentences(src.text)
            }:
                look = (*_doubted(marked.each[k]), *(whole_look if only else ()))
                out.append(Question(n, k, only, Item(sentence, evidence, last, look)))
            last = sentence
        if not only:
            text = " ".join(marked.sentences)
            out.append(Question(n, None, True, Item(text, evidence, "", ("again", *whole_look))))
    return out


def _doubted(marks: Sequence[Mark]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(m.code for m in marks if not m.sure))


def _evidence(
    key: str, src: Source, cell_texts: Sequence[str], sentences: Sequence[str]
) -> tuple[tuple[str, str], ...]:
    """그 문단의 글. 다른 글(같은 칸·근거)에서 온 말이 있을 때만 그 글을 함께 준다."""
    out = [(f"{key}:text", src.text)]
    after = " ".join(sentences)
    fresh = set(edit_words.new_words(after, [src.text]))
    fresh |= set(edit_marks.new_items(after, [src.text]))
    rest = [("cell", "\n".join(cell_texts)), *((f"g{n}", g) for n, g in enumerate(src.grounds))]
    for name, text in rest:
        if text and any(edit_marks.has(w, text) for w in fresh):
            out.append((f"{key}:{name}", text))
    return tuple(out)


def settle(
    found: rules.Assessed,
    asked: Sequence[Question],
    answers: Mapping[int, Compared] | None,
    sources: Sequence[Source],
    cell_texts: Sequence[str] = (),
) -> None:
    """알림을 붙인다. answers = {물음의 차례: 답}, 답하지 않은 물음은 없다. None = 견주지 않기로
    했다 — 규칙이 찾은 것을 모두 보인다."""
    for n, (change, marked, src) in enumerate(
        zip(found.changes, found.marked, sources, strict=True)
    ):
        if change.state != "changed":
            continue
        mine = [(i, q) for i, q in enumerate(asked) if q.change == n]
        said: dict[int | None, Compared] = {}
        silent = False
        for i, q in mine:
            got = None if answers is None else answers.get(i)
            if got is None:
                silent = silent or answers is not None
                continue
            silent = silent or not got.sound
            if q.sentence is not None:
                said[q.sentence] = got
            if q.whole:
                said[None] = got

        def left(marks: Sequence[Mark], at: int | None, said=said) -> list[Mark]:
            got = said.get(at)
            return [x for m in marks if (x := m if got is None else got.rest(m)) is not None]

        shown = [m for k, marks in enumerate(marked.each) for m in left(marks, k)]
        shown += left(marked.whole, None)
        given = [x for m in marked.whole if m.code == "from_instruction" for x in m.items]
        notices = rules.told(shown)
        pool = [src.text, *cell_texts, *src.grounds]
        after = " ".join(marked.sentences)
        for q, f in [(q, f) for i, q in mine for f in (answers or {}).get(i, Compared()).found]:
            if f.kind in _GONE and not q.whole:
                continue  # 문장 하나는 원래 글의 일부만 옮긴 것이다
            if f.kind in _ADDED and any(x in f.mine for x in given):
                continue  # 사용자가 준 말이다 — 따로 알렸다
            doubted = [
                w
                for k, marks in enumerate(marked.each)
                if q.sentence in (k, None)
                for m in marks
                if m.code == "swapped_words"
                for w in m.items
            ]
            kind = edit_levels.weigh(
                f.kind, f.mine, f.theirs, q.item.sentence, src.text, pool, doubted
            )
            if f.kind in _GONE and _kept(f.theirs, src.text, after, kind == "lost"):
                continue  # 빠졌다는 말이 그대로 있다
            spot = (f.theirs or edit_marks.nearest(q.item.sentence, src.text), f.mine)
            if f.kind in _GONE:
                spot = (f.theirs, edit_marks.nearest(f.theirs, after))
            notices.append(rules.notice(f"ai_{kind}", spots=[spot], message=KINDS[kind]))
        change.notices = [*change.notices, *_joined(notices)]
        if silent:
            change.notices.append(rules.notice("not_compared"))


def _kept(quote: str, before: str, after: str, heavy: bool) -> bool:
    """빠졌다고 한 구절이 고친 글에 있는가. 뜻이 달라지는 말(heavy)은 그 말이 있던 문장을 옮긴
    자리에 **그대로** 있을 때만이다 — 낱말이 글 어딘가에 있다고 조건이 남은 것은 아니다."""
    if heavy:
        home = next((s for s in edit_marks.sentences(before) if _in(quote, s)), "")
        return bool(home) and _in(quote, edit_marks.nearest(home, after))
    heads = edit_words.heads(quote)
    return (
        bool(heads)
        and heads <= edit_words.heads(after)
        or claims.squash(quote) in claims.squash(after)
    )


def _joined(notices: Sequence[RewriteNotice]) -> list[RewriteNotice]:
    """같은 갈래의 알림을 하나로 — 자리만 모은다. 경고가 먼저다."""
    out: dict[str, RewriteNotice] = {}
    for n in notices:
        if n.code not in out:
            out[n.code] = n
            continue
        first = out[n.code]
        spots = [*first.spots, *(s for s in n.spots if s not in first.spots)]
        out[n.code] = first.model_copy(update={"spots": spots[: rules.MAX_SPOTS]})
    return sorted(out.values(), key=lambda n: n.level != "warn")
