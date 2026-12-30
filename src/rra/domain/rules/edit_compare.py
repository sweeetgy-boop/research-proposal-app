"""고친 문단을 원래 글과 견주는 AI 에 물을 것과 답 얹기 (ADR 0145) — 순수 함수.

묻는 글의 모양·답 읽기는 연구보고서의 견주기(`report_compare`)와 같은 것을 쓴다. 다른 점은 둘이다:
갈래가 문단 하나를 다시 쓴 글에 맞춘 것이고(`KINDS`), 문단마다 **빠진 것**을 한 번 더 묻는다.
답은 의심만 지운다 — 글자로 견주어 확실한 표시와 버린 문장은 되돌리지 못하고, AI 는 문장을 버리지
못한다. 답이 없으면 의심을 모두 보이고 견주지 못했다고 말한다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from rra.domain.models.edit_rewrite import RewriteNotice
from rra.domain.rules import edit_marks, edit_words
from rra.domain.rules import edit_rewrite as rules
from rra.domain.rules.edit_marks import Mark, Source
from rra.domain.rules.report_checks import Doubt
from rra.domain.rules.report_compare import Item

# 갈래 → 화면 문구. 지시문(`edit_compare.md`)의 갈래와 같다
KINDS: dict[str, str] = {
    "lost": "원래 글에 있던 조건·대상·내용이 빠졌을 수 있습니다.",
    "target": "꾸미는 말이나 하는 일의 대상이 원래 글과 다를 수 있습니다.",
    "part": "일부의 일인지 전체의 일인지, '만' 같은 한정이 원래 글과 다를 수 있습니다.",
    "pair": "수와 그 대상의 짝이 원래 글과 다를 수 있습니다.",
    "converse": "말의 방향이 원래 글과 거꾸로일 수 있습니다.",
    "new": "원래 글에 없는 내용일 수 있습니다.",
    "bound": "수에 붙은 조건(이상·이하 등)이 원래 글과 다를 수 있습니다.",
    "negation": "부정하는 말이 원래 글과 다를 수 있습니다.",
    "unit": "단위나 기준이 원래 글과 다를 수 있습니다.",
    "cause": "원래 글은 까닭이라고 하지 않았는데 까닭으로 이었을 수 있습니다.",
    "refer": "“이는”·“이러한” 같은 말이 원래 글과 다른 것을 가리킬 수 있습니다.",
    "force": "해야 하는 것·권하는 것·계획한 것·이미 한 것이 원래 글과 다를 수 있습니다.",
}
# 규칙의 의심 → 꼭 따져 볼 갈래
LOOK_FOR: dict[str, str] = {
    "whole": "lost", "achieved": "force", "tense_unclear": "force", "done_to_plan": "force",
    "will_lost": "force", "hedge_lost": "force", "force_changed": "force",
    "limit_changed": "part", "cause_added": "cause", "aside_added": "new", "new_words": "new",
    "swapped_words": "converse", "cited": "new", "named": "new", "counted": "new",
    "number_order": "pair", "negation_changed": "negation", "direction_changed": "converse",
    "bound": "bound", "bound_changed": "bound", "unrelated": "new",
}  # fmt: skip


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
            out.append(Question(n, None, True, Item(text, evidence, "", whole_look)))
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
    answers: Mapping[int, Sequence[Doubt]] | None,
    sources: Sequence[Source],
) -> None:
    """알림을 붙인다. answers = {물음의 차례: 다르다고 한 것(같으면 빈 목록)}, 답하지 않은 물음은
    없다. None = 견주지 않기로 했다 — 규칙이 찾은 것을 모두 보인다."""
    for n, (change, marked, src) in enumerate(
        zip(found.changes, found.marked, sources, strict=True)
    ):
        if change.state != "changed":
            continue
        mine = [(i, q) for i, q in enumerate(asked) if q.change == n]
        said: dict[int | None, Sequence[Doubt]] = {}
        silent = False
        for i, q in mine:
            got = None if answers is None else answers.get(i)
            if got is None:
                silent = silent or answers is not None
                continue
            if q.sentence is not None:
                said[q.sentence] = got
            if q.whole:
                said[None] = got
        shown: list[Mark] = []
        for k, marks in enumerate(marked.each):
            shown += [m for m in marks if m.sure or said.get(k) != []]
        shown += [m for m in marked.whole if m.sure or said.get(None) != []]
        given = [x for m in marked.whole if m.code == "from_instruction" for x in m.items]
        notices = rules.told(shown)
        for i, q in mine:
            for d in (answers or {}).get(i, ()):
                if d.code == "ai_new" and any(x in (d.mine or q.item.sentence) for x in given):
                    continue  # 사용자가 준 말이다 — 따로 알렸다
                whole = q.sentence is None
                after = d.mine or ("" if whole else q.item.sentence)
                before = d.theirs or ("" if whole else edit_marks.nearest(after, src.text))
                notices.append(rules.notice(d.code, spots=[(before, after)], message=d.label))
        change.notices = [*change.notices, *_joined(notices)]
        if silent:
            change.notices.append(rules.notice("not_compared"))


def _joined(notices: Sequence[RewriteNotice]) -> list[RewriteNotice]:
    """같은 갈래의 알림을 하나로 — 자리만 모은다."""
    out: dict[str, RewriteNotice] = {}
    for n in notices:
        if n.code not in out:
            out[n.code] = n
            continue
        first = out[n.code]
        spots = [*first.spots, *(s for s in n.spots if s not in first.spots)]
        out[n.code] = first.model_copy(update={"spots": spots[: rules.MAX_SPOTS]})
    return list(out.values())
