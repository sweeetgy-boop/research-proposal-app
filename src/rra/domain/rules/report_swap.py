"""숫자를 고른 뒤 문단에서 **걸린 문장만** 바꾼다 (ADR 0137) — 순수 함수.

문단을 통째로 다시 쓰면 그 숫자와 관계없는 문장과 근거가 말없이 사라진다. 고르지 않은 값을 쓴
문장을 찾아 그 자리만 새 문장으로 갈아 끼우고, 나머지는 글자까지 그대로 둔다. 새 문장이 옛 문장의
다른 내용을 잃으면 바꾸지 않는다 — 사람이 고칠 자리로 남긴다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace

from rra.domain.models.final_report import CheckNote, Paragraph
from rra.domain.models.final_report_settings import WritingSettings
from rra.domain.models.final_report_work import NumberConflict
from rra.domain.rules import citation_check, number_conflicts, number_words, report_checks
from rra.domain.rules import report_writing as writing

BLANK = "□"  # 고르지 않은 값의 자리 — 그 값은 AI 에 보내지 않는다
BESIDE = "바꾼 숫자와 같은 자료에서 온 문장입니다. 고른 숫자와 맞는지 보십시오."
FROM_LOST = 0.6  # 이웃 문장의 낱말이 고르지 않은 쪽 조각에 이만큼 있으면 거기서 온 것이다


@dataclass(frozen=True)
class Spot:
    """고칠 문장의 자리."""

    start: int
    end: int
    text: str
    ids: tuple[str, ...]  # 걸린 숫자


@dataclass(frozen=True)
class Apart:
    """바꾸지 않을 (문장, 항목 id)."""

    other: frozenset[tuple[str, str]] = frozenset()  # 그 항목의 수가 아니다 — 그대로 둔다
    unsure: frozenset[tuple[str, str]] = frozenset()  # 알 수 없다 — 사람에게 맡긴다


def sentences(text: str) -> list[tuple[int, int]]:
    out, start = [], 0
    for m in number_conflicts.SENTENCE_GAP.finditer(text):
        out.append((start, m.start()))
        start = m.end()
    return [*out, (start, len(text))] if text[start:].strip() else out


def spots(
    p: Paragraph,
    ids: Collection[str],
    conflicts: Sequence[NumberConflict],
    apart: Apart | None = None,
) -> tuple[list[Spot], bool]:
    """(바꿀 문장들, 손대지 못하는 것이 남는가). 값만 같고 그 항목을 말하는지 알 수 없는 문장과,
    인용의 한쪽만 든 문장은 바꾸지 않는다."""
    apart = apart or Apart()
    mine = [c for c in conflicts if c.id in ids]
    blocks = [(r.source, r.block) for r in p.refs]
    out, left, before = [], False, ""
    for start, end in sentences(p.text):
        text = p.text[start:end]
        wrong = number_conflicts.involved(text, blocks, mine)[1]
        wrong = [i for i in wrong if (text, i) not in apart.other]
        if wrong:
            told = [
                c for c in mine
                if c.id in wrong and (text, c.id) not in apart.unsure
                and number_conflicts.tells(text, before, c)
            ]  # fmt: skip
            if len(told) == len(wrong) and text.count("“") == text.count("”"):
                out.append(Spot(start, end, text, tuple(wrong)))
            else:
                left = True
        before = text
    return out, left or not out


def masked(spot: Spot, conflicts: Sequence[NumberConflict]) -> str:
    """고르지 않은 값을 가린 옛 문장."""
    lost = number_conflicts.lost_values(conflicts, spot.ids)
    text = re.sub("[“”]", "", spot.text)
    for m in reversed(number_words.measures(text)):
        if any(number_conflicts.has(text[m.start : m.end], v) for v in lost):
            text = text[: m.start] + BLANK + text[m.end :]
    return text


def fits(
    spot: Spot,
    sentence: str,
    blocks: Sequence[tuple[str, str]],
    conflicts: Sequence[NumberConflict],
) -> bool:
    """새 문장을 그 자리에 넣어도 되는가 — 고른 값을 말하고, 옛 문장의 다른 수와 말이 남아 있다."""
    mine = [c for c in conflicts if c.id in spot.ids]
    if any(number_conflicts.involved(sentence, blocks, conflicts)):
        return False
    if not all(c.chosen and number_conflicts.has(sentence, c.chosen) for c in mine):
        return False
    sides = [s.value for c in mine for s in c.sides]
    for m in number_words.measures(spot.text):
        shown = spot.text[m.start : m.end]
        if not any(number_conflicts.has(shown, v) for v in sides):
            if not number_conflicts.has(sentence, shown):
                return False
    return not dropped_words(masked(spot, conflicts), sentence)


_WORD = re.compile(r"[A-Za-z0-9가-힣]+")


# 수 바로 뒤에 붙어 있던 조사 — 수의 끝소리에 따라 달라진다
_JOSA = (
    "에서는 에서도 에서 에는 에도 으로는 으로 로는 로 이며 며 이고 고 이다 다 였다 이었다 입니다"
    " 만이 만을 이나 나 이라고 라고 이라 라 였으며 이었으며 이었고 였고 은 는 이 가 을 를 의 에"
    " 와 과 도"
).split()
_AFTER_NUMBER = re.compile(
    rf"{BLANK}(?:{'|'.join(sorted(_JOSA, key=len, reverse=True))})(?![가-힣])"
)


def _content(text: str) -> list[str]:
    """수를 뺀 뜻 있는 낱말. 한 글자 낱말도 뜻을 정한다("비 온 뒤"·"큰"·"더") — 수에 붙어 있던
    조사만 뺀다."""
    for m in reversed(number_words.measures(text)):
        text = f"{text[: m.start]}{BLANK}{text[m.end :]}"
    text = _AFTER_NUMBER.sub(BLANK, text).replace(BLANK, " ")
    return [w for w in _WORD.findall(text) if not w.isdigit()]


def dropped_words(old: str, new: str) -> list[str]:
    """옛 문장의 뜻 있는 낱말 가운데 새 문장에 없는 것 — "크게"·"이상"·조건·풀이말. 활용이나 조사만
    달라진 것은 남은 것으로 본다. 같은 말이 여러 번이면 그만큼 있어야 한다."""
    left = Counter(report_checks.head(w) for w in _content(new))
    out = []
    for w in _content(old):
        key = report_checks.head(w)
        if left[key] > 0:
            left[key] -= 1
        else:
            out.append(w)
    return out


def only(checked: writing.Checked, sentence: str) -> writing.Checked:
    """검사한 답에서 그 문장만."""
    marks = tuple((s, d) for s, d in checked.checks if s == sentence)
    return replace(checked, raw=sentence, kept=(sentence,), dropped=(), waiting=(), checks=marks)


def swap(
    p: Paragraph,
    changes: Mapping[Spot, writing.Checked],
    cfg: WritingSettings,
    lost: Sequence[str] = (),
    won: Sequence[str] = (),
) -> Paragraph:
    """그 자리들만 바꾼 문단. 남은 글의 출처·표시·굵은 글씨는 그대로다. lost·won: 고르지 않은 값과
    고른 값이 적힌 조각의 글 — 고르지 않은 쪽에서 온 이웃 문장은 그 값의 방법이나 조건일 수 있다."""
    marks = (cfg.quote_open, cfg.quote_close)
    text, notes = p.text, []
    for spot in sorted(changes, key=lambda s: -s.start):
        made = changes[spot]
        new = citation_check.mark_quotes(made.kept[0], made.sources, cfg.quote_chars, marks)[0]
        text = text[: spot.start] + new + text[spot.end :]
        notes = [*writing.notes_of(new, made.checks, marks), *notes]
    told = {c.text for c in p.checks}
    starts = {s.start for s in changes}
    spans = sentences(p.text)
    for start, end in spans if lost else ():
        said = p.text[start:end]
        if said in told or start in starts:
            continue
        near = report_checks.share(said, lost)
        if near >= FROM_LOST and near > (report_checks.share(said, won) if won else 0.0):
            notes.append(CheckNote(text=said, reason=BESIDE))
    whole = len(changes) == len(spans)
    refs = {(r.source, r.block): r for r in ([] if whole else p.refs)}
    for made in changes.values():
        refs |= {(r.source, r.block): r for r in made.refs if (r.source, r.block) not in refs}
    gone = {s.text for s in changes}
    # 견주지 못했다는 표시는 문단의 것이다 — 달린 문장이 바뀌면 남은 문장으로 옮긴다
    if any(c.text in gone and report_checks.UNCOMPARED in c.reason for c in p.checks):
        rest = next((p.text[a:b] for a, b in spans if a not in starts), None)
        if rest is not None and all(report_checks.UNCOMPARED not in n.reason for n in notes):
            why = report_checks.reason([report_checks.Doubt("uncompared")])
            notes.append(CheckNote(text=rest, reason=why))
    return p.model_copy(
        update={
            "text": text,
            "refs": list(refs.values()),
            "quote": cfg.quote_open in text,
            "bold": [b for b in p.bold if b in text],
            "checks": [c for c in p.checks if c.text not in gone and c.text in text] + notes,
        }
    )
