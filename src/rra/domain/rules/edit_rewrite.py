"""고른 문단을 AI 로 고친 글의 검사와 차이 (ADR 0134·0145) — 순수 함수.

원칙: 고친 글은 **원래 글의 말만** 다시 쓴 것이어야 한다. 허용 글은 고른 문단의 원문 + 같은 칸의 글
+ 그 문단에 이어진 근거 자료다. 문서의 다른 칸은 흐름을 보라고 줄 뿐 허용 글이 아니다. 사용자가 직접
적은 요청에 든 수·이름은 사용자가 준 자료로 보되 어디서 왔는지 알린다.

- **버린다**(`edit_marks.judge`): 허용 글 어디에도 없는 수·기관·출처·사람 이름과 글이 아닌 것뿐이다.
- **표시한다**(`edit_marks.marks`·`whole_marks`): 뜻이 달라졌거나 달라졌을 수 있는 것. 글자로 견주어
  다른 것은 확실한 표시, 말이 달라졌을 뿐인 것은 의심이다. 의심은 견주는 AI(`edit_compare`)가 뜻이
  같다고 하면 보이지 않는다 — 늘 뜨는 알림은 읽지 않게 된다.
- **문장 전체**가 원문과 같으면 늘 통과한다(일부만 같은 것은 모든 검사를 지난다).
- 문단은 나눌 수 있지만 합치지 않는다 — 합치면 사라진 문단의 근거가 끊긴다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from typing import Any

from rra.domain.models.document import Chunk
from rra.domain.models.edit_doc import EditAllow, EditParagraph, RewriteAction
from rra.domain.models.edit_rewrite import (
    DiffPart,
    DroppedSentence,
    NoticeSpot,
    PassageChange,
    RewriteNotice,
)
from rra.domain.rules import edit_asks, edit_levels, edit_map, edit_marks, emphasis, trust
from rra.domain.rules.edit_marks import MAX_ITEMS, Mark, Source, calm, flat, judge, sentences
from rra.domain.rules.llm_output import clean_sentence

MAX_SPOTS = 3  # 알림 하나에 나란히 보이는 자리의 수

DROP_MESSAGES = edit_marks.DROP_MESSAGES
NOTICE_MESSAGES: dict[str, str] = {
    **edit_marks.MARK_MESSAGES,
    "sentence_dropped": "받아들이지 않은 문장을 뺀 글입니다. 빠진 내용이 없는지 보십시오.",
    "split_grounds": "나뉜 문단에는 근거 표시가 이어지지 않을 수 있습니다.",
    "length_off": "글 길이가 고른 방식과 다릅니다.",
    "too_long": "고친 글이 이 칸에 넣을 수 있는 길이를 넘어 원래 글을 둡니다.",
    "too_many": "나뉜 문단이 이 칸에 넣을 수 있는 수를 넘어 원래 글을 둡니다.",
    "not_answered": "이 문단은 고친 글을 받지 못했습니다.",
    "planned_line": "앱이 넣은 예상 성과 줄이라 고치지 않습니다.",
    "not_compared": "AI 가 원래 글과 견주지 못해 규칙으로 찾은 것을 모두 적었습니다.",
}
NONE_SAME = "고칠 것이 없습니다. 원래 글을 그대로 둡니다."
NONE_DROPPED = (
    "고친 글에 원래 글에 없는 내용이 있어 받아들이지 않았습니다. 원래 글을 그대로 둡니다."
)
NONE_OTHER = "받아들일 수 있는 고친 글이 없습니다. 원래 글을 그대로 둡니다."


_MARKER = re.compile(r"^(?:[○●•◦▪■□·*\-–]|\d{1,2}[.)]|[가-하][.)]|[①-⑳])\s+")


def clean_piece(text: str, source: str) -> str:
    """AI 가 쓴 문단 하나 → 기호 없는 한 줄. 앱이 붙인 표식과 머리표(원래 글에 없던 것)를 뗀다."""
    out = flat(clean_sentence(edit_marks.LABEL.sub(" ", text)))
    if _MARKER.match(out) and not _MARKER.match(flat(source)):
        out = _MARKER.sub("", out, count=1)
    return out


# ── 2. 사람이 볼 것 ────────────────────────────────────────
@dataclass(frozen=True)
class Marked:
    """받아들인 문단 하나의 표시 — 문장마다의 것과 문단 전체의 것."""

    sentences: tuple[str, ...] = ()
    each: tuple[tuple[Mark, ...], ...] = ()
    whole: tuple[Mark, ...] = ()


def mark_up(
    kept: Sequence[str], source: Source, cell_texts: Sequence[str] = (), instruction: str = ""
) -> Marked:
    calmed = [calm(s) for s in kept]
    asked, words = edit_marks.word_marks(calmed, source, cell_texts, instruction)
    each = [
        (*edit_marks.marks(s, source, cell_texts, instruction, " ".join(calmed)), *w)
        for s, w in zip(calmed, words, strict=True)
    ]
    whole = edit_marks.whole_marks(" ".join(calmed), source, cell_texts, instruction)
    return Marked(tuple(kept), tuple(each), (*whole, *asked))


def notice(
    code: str,
    items: Iterable[str] = (),
    spots: Iterable[tuple[str, str]] = (),
    message: str = "",
) -> RewriteNotice:
    return RewriteNotice(
        code=code,
        level=edit_levels.level_of(code),
        message=message or NOTICE_MESSAGES[code],
        items=list(dict.fromkeys(items))[:MAX_ITEMS],
        spots=[NoticeSpot(before=b, after=a) for b, a in dict.fromkeys(spots) if b or a][
            :MAX_SPOTS
        ],
    )


def told(found: Iterable[Mark]) -> list[RewriteNotice]:
    """표시 → 화면의 알림. 같은 갈래는 하나로, 확실한 것부터. 새 말과 바뀐 말은 한 줄이다 — 두 줄로
    나누면 읽지 않고 지나친다."""
    rows: dict[str, list[Mark]] = {}
    for m in sorted(found, key=lambda m: not m.sure):
        code = "new_words" if m.code == "swapped_words" and "new_words" in rows else m.code
        if m.code == "new_words" and "swapped_words" in rows:
            rows["new_words"] = rows.pop("swapped_words")
        rows.setdefault(code, []).append(m)
    return [
        notice(code, (x for m in ms for x in m.items), ((m.before, m.after) for m in ms))
        for code, ms in rows.items()
    ]


def notices(
    after: str, source: Source, cell_texts: Sequence[str] = (), instruction: str = ""
) -> list[RewriteNotice]:
    """규칙이 찾은 것 모두 — 견주는 AI 를 거치기 전."""
    m = mark_up(sentences(after), source, cell_texts, instruction)
    return told([*(x for xs in m.each for x in xs), *m.whole])


# ── 3. 차이 ───────────────────────────────────────────────
_TOKEN = re.compile(r"\s+|\S+")
_MAX_PAIRS = 500_000  # 같은 낱말만 되풀이한 글이면 흔한 낱말은 짝짓지 않는다 — 시간이 제곱으로 는다


def diff(before: str, after: str) -> list[DiffPart]:
    """낱말 단위 차이. same + del 을 이으면 before, same + add 를 이으면 after 다."""
    if before == after:
        return [DiffPart(op="same", text=before)] if before else []
    a, b = _TOKEN.findall(before), _TOKEN.findall(after)
    steps: list[tuple[str, str]] = []  # (빠진 글, 들어온 글) — 같으면 ("", "") 대신 아래 same
    out: list[DiffPart] = []

    def flush() -> None:
        gone, come = "".join(x for x, _ in steps), "".join(y for _, y in steps)
        steps.clear()
        if gone:
            out.append(DiffPart(op="del", text=gone))
        if come:
            out.append(DiffPart(op="add", text=come))

    there = Counter(b)
    heavy = sum(n * there[w] for w, n in Counter(a).items()) > _MAX_PAIRS
    codes = SequenceMatcher(None, a, b, autojunk=heavy).get_opcodes()
    for n, (op, i1, i2, j1, j2) in enumerate(codes):
        old, new = "".join(a[i1:i2]), "".join(b[j1:j2])
        if op != "equal":
            steps.append((old, new))
        elif not old.strip() and 0 < n < len(codes) - 1:
            steps.append((old, old))  # 바뀐 말 사이의 빈칸 — 조각나지 않게 함께 묶는다
        else:
            flush()
            out.append(DiffPart(op="same", text=old))
    flush()
    return out


# ── 4. AI 의 답 → 후보 ─────────────────────────────────────
def label(index: int) -> str:
    return f"p{index + 1}"


def parse(data: Any, count: int) -> dict[int, list[str]] | None:
    """`{"paragraphs": [{"ref": "p1", "texts": ["…"]}]}` → {고른 문단 순서: 글들}. 꼴이 다르면 None.
    모르는 표식은 버리고, 같은 표식이 또 오면 처음 것만 쓴다."""
    rows = data.get("paragraphs") if isinstance(data, Mapping) else None
    if not isinstance(rows, list):
        return None
    refs = {label(i): i for i in range(count)}
    out: dict[int, list[str]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        at, texts = refs.get(str(row.get("ref"))), row.get("texts")
        if isinstance(texts, str):
            texts = [texts]
        if at is None or at in out or not isinstance(texts, list):
            continue
        if all(isinstance(t, str) for t in texts):
            out[at] = [t for t in texts if t.strip()]
    return out or None


@dataclass
class Assessed:
    changes: list[PassageChange] = field(default_factory=list)
    retry: list[str] = field(default_factory=list)  # 다시 시킬 때 덧붙일 말 (길이·문단 수)
    off: set[int] = field(default_factory=set)  # 그 까닭이 된 문단
    marked: list[Marked] = field(default_factory=list)  # changes 와 같은 순서


def better(first: Assessed, second: Assessed, room: int) -> Assessed:
    """다시 받은 답과 견주어 **문단마다** 나은 쪽 — 다른 문단 때문에 다시 시켰다고 멀쩡한 첫 답을
    버리지 않는다. 같으면 첫 답. 섞은 문단 수가 칸을 넘으면 통째로 나은 쪽."""

    def score(found: Assessed, i: int) -> tuple[int, int, int]:
        c = found.changes[i]
        rank = {"kept": 0, "same": 1, "changed": 2}[c.state]
        return rank, -len(c.dropped), -(i in found.off)

    every = range(len(first.changes))
    picks = [second if score(second, i) > score(first, i) else first for i in every]
    mixed = Assessed(
        changes=[p.changes[i] for i, p in enumerate(picks)],
        marked=[p.marked[i] for i, p in enumerate(picks)],
    )
    if sum(len(c.blocks) for c in mixed.changes) <= room:
        return mixed
    return max(first, second, key=lambda f: [sum(score(f, i)[n] for i in every) for n in range(3)])


def assess(
    answer: Mapping[int, Sequence[str]],
    sources: Sequence[Source],
    originals: Sequence[EditParagraph],
    *,
    allow: EditAllow,
    action: RewriteAction,
    room: int,
    max_pieces: int,
    mark: str,
    cell_texts: Sequence[str] = (),
    instruction: str = "",
) -> Assessed:
    """검사를 지난 후보. room = 그 자리에 둘 수 있는 문단 수, mark = 새 문단 번호에 넣을 값."""
    out = Assessed()
    pieces = {
        i: [
            p for t in texts for line in t.splitlines() if (p := clean_piece(line, sources[i].text))
        ]
        for i, texts in answer.items()
    }
    near = [calm(t) for t in cell_texts]
    crowded = sum(len(pieces.get(i) or [""]) for i in range(len(sources))) > room
    if crowded:
        out.retry.append(f"문단은 모두 합해 {room}개까지입니다. 나누지 마십시오.")
    for i, (src, original) in enumerate(zip(sources, originals, strict=True)):
        texts = pieces.get(i)
        change = PassageChange(
            id=src.id,
            before=src.text,
            blocks=[original],
            diff=diff(src.text, src.text),
        )
        out.changes.append(change)
        out.marked.append(Marked())
        if not texts:
            change.notices.append(notice("not_answered"))
            continue
        if len(texts) > max_pieces or (crowded and len(texts) > 1):
            if not crowded:
                out.retry.append(f"{label(i)}: 한 문단은 {max_pieces}개까지만 나눌 수 있습니다.")
            out.off.add(i)
            change.notices.append(notice("too_many"))
            continue
        longest = max(allow.max_chars, len(src.text))
        if any(len(t) > longest for t in texts):
            out.retry.append(f"{label(i)}: 한 문단은 {longest}자까지입니다. 더 짧게 쓰십시오.")
            out.off.add(i)
            change.notices.append(notice("too_long"))
            continue
        ratio = sum(map(len, texts)) / max(len(src.text), 1)
        off = not action.min_ratio <= ratio <= action.max_ratio
        if off:
            out.off.add(i)
            low, high = int(len(src.text) * action.min_ratio), int(len(src.text) * action.max_ratio)
            out.retry.append(f"{label(i)}: 글자 수를 {low}~{high}자로 맞추십시오.")
        seen = replace(src, text=calm(src.text), grounds=tuple(map(calm, src.grounds)))
        kept: list[str] = []
        for text in texts:
            good: list[str] = []
            for s in sentences(text):
                reason = judge(s, seen, near, instruction)
                if reason is None:
                    good.append(s)
                else:
                    change.dropped.append(
                        DroppedSentence(text=s, reason=reason, message=DROP_MESSAGES[reason])
                    )
            if good:
                kept.append(" ".join(good))
        if not kept:
            continue
        if [flat(src.text)] == kept:
            change.state = "same"
            continue
        change.state = "changed"
        change.blocks = _blocks(kept, src, allow, f"{mark}{i}")
        change.diff = diff(src.text, "\n".join(kept))
        if change.dropped:
            change.notices.append(notice("sentence_dropped"))
        out.marked[i] = mark_up(
            [s for text in kept for s in sentences(text)], seen, near, instruction
        )
        if len(kept) > 1 and src.grounds:
            change.notices.append(notice("split_grounds"))
        if off and not action.min_ratio * 0.9 <= ratio <= action.max_ratio * 1.1:
            change.notices.append(notice("length_off", message=edit_asks.length_message(
                len(src.text), sum(map(len, texts)), action)))  # fmt: skip
    return out


def _blocks(texts: Sequence[str], src: Source, allow: EditAllow, mark: str) -> list[EditParagraph]:
    """첫 문단이 원래 번호를 잇고 나머지는 새 번호 + `from`. 굵게 한 말은 남아 있으면 잇는다."""
    out: list[EditParagraph] = []
    for n, text in enumerate(texts):
        bold = emphasis.carry(src.bold, text) if allow.bold else []
        first = n == 0
        out.append(
            EditParagraph(
                id=src.id if first else f"n:ai{mark}-{n}",
                runs=edit_map.runs_of(text, bold),
                split_from=src.split_from if first else (src.split_from or src.id),
            )
        )
    return out


def summary(changes: Sequence[PassageChange]) -> tuple[str, str]:
    """(status, 화면에 보일 말)."""
    if any(c.state == "changed" for c in changes):
        return "ok", ""
    if any(c.dropped for c in changes):
        return "none", NONE_DROPPED
    return "none", NONE_SAME if all(c.state == "same" for c in changes) else NONE_OTHER


# ── 5. AI 에게 보내는 글 ───────────────────────────────────
def _doc(id_: str, text: str) -> str:
    return trust.wrap_untrusted([Chunk(chunk_id=id_, doc_id=id_, ordinal=0, text=text)])


def build_prompt(
    sources: Sequence[Source],
    *,
    title: str,
    action: RewriteAction,
    allow: EditAllow,
    room: int,
    max_pieces: int,
    cell_texts: Sequence[str] = (),
    context: Sequence[tuple[str, str]] = (),
    ground_chars: int = 1500,
    instruction: str = "",
) -> str:
    """문서의 글·근거 자료는 비신뢰 구획(`<doc>`) 안에만, 사용자의 요청은 구획 밖의 한 줄."""
    parts = [f"[요청] {action.label} — {flat(action.prompt)}"]
    if instruction:
        parts.append(f'[사용자의 요청] "{trust.escape_untrusted(flat(instruction))}"')
    parts += [
        f"[칸 이름] {trust.escape_untrusted(flat(title))}",
        trust.UNTRUSTED_NOTICE,
        "[고칠 문단]",
        *(_doc(label(i), s.text) for i, s in enumerate(sources)),
    ]
    if rest := "\n".join(t for t in cell_texts if t):
        parts += ["[같은 칸의 다른 글 — 고치지 않는다]", _doc("cell", rest)]
    grounds = [(i, g) for i, s in enumerate(sources) for g in s.grounds if g and ground_chars]
    if grounds:
        parts.append("[문단에 이어진 근거 자료 — 그 문단의 사실을 확인할 때만 쓴다]")
        parts += [f"{label(i)} 의 근거\n{_doc(f'g{n + 1}', g[:ground_chars])}"
                  for n, (i, g) in enumerate(grounds)]  # fmt: skip
    if context:
        parts.append("[문서의 다른 칸 — 흐름만 본다. 여기의 수·이름·사실을 옮기지 않는다]")
        parts += [_doc(f"ctx{n + 1}", f"{t}\n{body}") for n, (t, body) in enumerate(context)]
    pieces = min(max_pieces, room - len(sources) + 1)
    split = "나누지 않는다" if pieces <= 1 else f"문단 하나를 {pieces}개까지 나눌 수 있다"
    low, high = int(action.min_ratio * 100), int(action.max_ratio * 100)
    parts += [
        f"[길이] 문단마다 원래 글자 수의 {low}~{high}%, 한 문단 {allow.max_chars}자까지. {split}. "
        "문단을 합치지 않는다.",
        "[출력] 지시한 모양의 JSON 객체 하나.",
    ]
    return "\n\n".join(parts)
