"""고른 숫자와 어긋난 채 남은 문장에 표시를 붙이고 센다 (ADR 0137) — 순수 함수.

저장할 때마다 문서 전체를 본다. 누가 언제 쓴 글이든 고르지 않은 값이 남았으면 표시가 있어야 한다.
표시를 붙이지 않는 까닭은 둘뿐이고, 둘 다 문장의 지문으로 따로 적어 둔다(`ReportWork`):
- `dismissed` 사람이 편집에서 그 표시를 지웠다. 그 자리를 앱이 다시 쓰거나 앞 판으로 되돌리거나 다른
  숫자를 고르면 잊고 다시 본다.
- `moved` 는 거꾸로, 글자만 보아서는 모르는 표시를 붙인다. "모두 52건이다." 처럼 짧은 문장을 다른
  문단으로 옮기면 출처도 항목의 말도 없어진다. 있던 자리에서 그 항목의 수였다는 것을 적어 둔다.
- `others` 값만 같고 다른 대상의 수라고 AI 가 가렸다. 글이나 앞 문장이 바뀌면 잊는다.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass

from rra.domain.models.final_report import CheckNote, FinalReport, Paragraph
from rra.domain.models.final_report_work import NumberConflict, ReportWork
from rra.domain.rules import (
    computed_numbers,
    number_conflicts,
    report_checks,
    report_edit,
    report_layout,
)
from rra.domain.rules.report_notices import NUMBER_DERIVED, NUMBER_LEFT, NUMBER_MOVED, NUMBER_OPEN
from rra.domain.rules.source_outline import tight

GONE = ""  # `ReportWork.moved` — 지운 문장의 자리
MAX_GONE = 200
_AFTER = number_conflicts.SENTENCE_GAP.pattern.replace(r"\s+", "")  # 띄지 않고 붙인 문장 사이
HAND = "hand"  # `Paragraph.needs` — 고른 숫자로도 채우지 못했다. 다시 부르지 않고 사람에게 맡긴다
BY_HAND = "고른 숫자로 다시 쓰지 못했습니다. 이 문장을 직접 고쳐 주십시오."
OURS = (NUMBER_LEFT, NUMBER_MOVED, NUMBER_OPEN, NUMBER_DERIVED)
LEFT = (NUMBER_LEFT, NUMBER_MOVED, NUMBER_DERIVED)  # 고른 뒤에 남은 것
_KNOWN_DOUBTS = tuple(report_checks.DOUBTS[k] for k in ("unsure_number", "hidden_number"))


def needed(p: Paragraph) -> list[str]:
    """그 문단이 기다리는 숫자의 id."""
    return [n.removeprefix("number:") for n in p.needs if n != HAND]


def pairs(text: str) -> list[tuple[str, str]]:
    """(앞 문장, 문장)."""
    every = number_conflicts.SENTENCE_GAP.split(text)
    return list(zip(["", *every], every, strict=False))


def _sign(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:16]


def looked(sentence: str, c: NumberConflict) -> str:
    """사람이 보고 지운 표시의 지문 — 고른 값이 달라지면 다른 표시다."""
    return _sign("looked", sentence, c.id, c.chosen or "")


def other(before: str, sentence: str, number: str) -> str:
    """그 항목의 수가 아니라고 가린 문장의 지문. 고른 값과는 관계없다."""
    return _sign("other", before, sentence, number)


def carried(sentence: str, number: str) -> str:
    """그 항목의 수를 말하던 문장의 지문 — 띄어쓰기는 보지 않는다."""
    return _sign("moved", tight(sentence), number)


@dataclass(frozen=True)
class Hit:
    before: str
    sentence: str
    number: str  # 항목의 id
    value: str
    reason: str


def _blocks(p: Paragraph) -> set[tuple[str, str]]:
    return {(r.source, r.block) for r in p.refs}


def hits(
    p: Paragraph,
    conflicts: Sequence[NumberConflict],
    others: Collection[str] = (),
    moved: Collection[str] = (),
) -> Iterator[Hit]:
    """고른 항목마다 — 고르지 않은 값이 남은 문장과, 그 값으로 셈한 수가 남은 문장."""
    chosen = [c for c in conflicts if c.chosen is not None]
    chosen = number_conflicts.mentioned(p.text, chosen) if chosen else []
    if not chosen:
        return
    blocks, rows = _blocks(p), pairs(p.text)
    kept = {n.text for n in p.checks if n.reason == NUMBER_LEFT}  # 표시가 붙은 채 옮겨 왔다
    about: set[str] = set()  # 이 문단이 말하는 항목
    for before, s in rows:
        for c in number_conflicts.mentioned(s, chosen):
            if other(before, s, c.id) in others:
                continue
            here = list(number_conflicts.left_values(s, before, blocks, c))
            for value in here:
                about.add(c.id)
                yield Hit(before, s, c.id, value, NUMBER_LEFT)
            if not here and carried(s, c.id) in moved:
                why = NUMBER_LEFT if s in kept else NUMBER_MOVED
                for value in number_conflicts.left_values(s, before, blocks, c, known=True):
                    yield Hit(before, s, c.id, value, why)
            if number_conflicts.has(s, c.chosen or "") and number_conflicts.tells(s, before, c):
                about.add(c.id)
    for c in chosen:
        if c.id not in about:
            continue
        for value in number_conflicts.lost_values([c], [c.id]):
            for shown in computed_numbers.derived(p.text, value, c.chosen or ""):
                for before, s in rows:
                    if shown in s and other(before, s, c.id) not in others:
                        yield Hit(before, s, c.id, shown, NUMBER_DERIVED)


def _opened(
    p: Paragraph, conflicts: Sequence[NumberConflict], moved: Collection[str]
) -> Iterator[tuple[str, NumberConflict]]:
    """아직 고르지 않은 항목의 숫자를 쓴 문장."""
    blocks = _blocks(p)
    here = number_conflicts.mentioned(p.text, conflicts) if conflicts else []
    for before, s in pairs(p.text) if here else ():
        for c in number_conflicts.mentioned(s, here):
            if carried(s, c.id) in moved or number_conflicts.uses(s, before, blocks, c):
                yield s, c


def _news(
    seen: Sequence[NumberConflict], conflicts: Sequence[NumberConflict]
) -> tuple[list[NumberConflict], list[NumberConflict]]:
    """(고르지 않은 항목 모두, 그 가운데 글을 쓸 때는 없던 것). 쓸 때 있던 것은 쓰면서 보았다."""
    known = {(c.id, frozenset(s.value for s in c.sides)) for c in seen if c.chosen is None}
    waiting = [c for c in conflicts if c.chosen is None]
    new = [c for c in waiting if (c.id, frozenset(s.value for s in c.sides)) not in known]
    return waiting, new


def _written(report: FinalReport, fresh: Collection[str]) -> set[str]:
    """앱이 이번에 통째로 새로 쓴 자리의 문단."""
    places = set(fresh)
    for c in report.chapters:
        if c.id in fresh:
            places |= {s.id for s in c.sections}
    return {p.id for where, p in report_layout.paragraphs(report) if where in places}


def _erased(before: FinalReport, report: FinalReport) -> dict[str, set[str]]:
    """문단 id → 사람이 이번 편집에서 표시를 지운 문장."""
    old = {p.id: p for _, p in report_layout.paragraphs(before)}
    out = {}
    for _, p in report_layout.paragraphs(report):
        if (was := old.get(p.id)) is not None:
            kept = {(n.text, n.reason) for n in p.checks}
            gone = {n.text for n in was.checks
                    if n.reason in (*OURS, BY_HAND) and (n.text, n.reason) not in kept}  # fmt: skip
            if gone:
                out[p.id] = gone
    return out


def _whole(sentence: str, text: str) -> bool:
    """붙여 쓴 글 속에 그 문장이 처음부터 들어 있는가 — 다른 문장의 끝부분이면 옮긴 것이 아니다."""
    return re.search(f"(?:^|{_AFTER}){re.escape(sentence)}", text) is not None


def _moves(
    before: FinalReport, report: FinalReport, was: ReportWork, conflicts: Sequence[NumberConflict]
) -> tuple[dict[str, set[str]], dict[str, set[str]], list[str]]:
    """사람이 옮긴 문장 — (문단 id → 그 문단에 새로 온, 어느 항목의 수를 말하던 문장의 지문, 문단
    id → 옮기기 전에 사람이 이미 확인한 표시, 아직 다시 나타나지 않은 지운 문장의 지문).
    문장이 통째로 같을 때만 잇는다. 마침표 뒤를 띄지 않고 붙인 것도 본다."""
    old = {p.id: p for _, p in report_layout.paragraphs(before)}
    now = {p.id: p for _, p in report_layout.paragraphs(report)}
    changed = [i for i in {*old, *now} if (old[i].text if i in old else None)
               != (now[i].text if i in now else None)]  # fmt: skip
    gone = list(was.moved.get(GONE, ()))
    if not changed or not conflicts:
        return {}, {}, gone
    said: dict[tuple[str, str], bool] = {}  # (띄어쓰기 없는 문장, 항목) → 사람이 확인했는가
    left: list[str] = []
    fresh = "\x1f".join(tight(now[i].text) for i in changed if i in now)
    for i, p in old.items():
        still = tight(now[i].text) if i in now else ""
        rows = [(b, s) for b, s in pairs(p.text) if (t := tight(s)) not in still or t in fresh]
        here = number_conflicts.mentioned(p.text, conflicts) if rows else []
        if not here:
            continue
        blocks, apart = _blocks(p), was.others.get(i, ())
        known, seen = was.moved.get(i, ()), was.dismissed.get(i, ())
        for b, s in rows:
            for c in number_conflicts.mentioned(s, here):
                if other(b, s, c.id) in apart:
                    continue
                if carried(s, c.id) in known or number_conflicts.says(s, b, blocks, c):
                    key = tight(s), c.id
                    said[key] = said.get(key, True) and looked(s, c) in seen
                    if key[0] not in still:
                        left.append(carried(s, c.id))
    came: dict[str, set[str]] = {}
    checked: dict[str, set[str]] = {}
    for i in changed:
        here = number_conflicts.mentioned(now[i].text, conflicts) if i in now else []
        had = {tight(s) for _, s in pairs(old[i].text)} if i in old and here else set()
        for _, s in pairs(now[i].text) if here else ():
            if (flat := tight(s)) in had:
                continue
            for c in number_conflicts.mentioned(s, here):
                found = [k for k in said if k[1] == c.id and _whole(k[0], flat)]
                if found or carried(s, c.id) in gone:
                    came.setdefault(i, set()).add(carried(s, c.id))
                    if found and all(said[k] for k in found):
                        checked.setdefault(i, set()).add(looked(s, c))
    placed = {x for found in came.values() for x in found}
    waiting = [x for x in dict.fromkeys([*gone, *left]) if x not in placed]
    return came, checked, waiting[-MAX_GONE:]


def mark(
    before: FinalReport,
    report: FinalReport,
    was: ReportWork,
    work: ReportWork,
    *,
    edited: bool = False,
    fresh: Collection[str] = (),
    seen: Sequence[NumberConflict] | None = None,
) -> tuple[FinalReport, ReportWork]:
    """before 를 report 로 바꾸어 저장하기 바로 앞에. edited: 사람이 편집에서 저장한다. fresh: 앱이
    통째로 새로 쓴 자리. seen: 그 글을 쓸 때 있던 숫자 목록(앞 판으로 되돌릴 때 그 판의 것)."""
    conflicts = work.number_conflicts
    waiting, new = _news(was.number_conflicts if seen is None else seen, conflicts)
    same = was.number_conflicts == conflicts and seen is None
    old = {p.id: p for _, p in report_layout.paragraphs(before)}
    written = _written(report, fresh) if fresh else set()
    erased = _erased(before, report) if edited else {}
    came, checked, gone_now = _moves(before, report, was, conflicts) if edited else ({}, {}, None)
    moved = {GONE: gone_now if gone_now is not None else work.moved.get(GONE, [])}
    moved = {k: v for k, v in moved.items() if v}
    dismissed: dict[str, list[str]] = {}
    others: dict[str, list[str]] = {}
    changed = {}
    for _, p in report_layout.paragraphs(report):
        gone = [] if p.id in written else work.dismissed.get(p.id, [])
        apart = work.others.get(p.id, [])
        known = {*work.moved.get(p.id, ()), *came.get(p.id, ())} if p.id not in written else set()
        gone = [*gone, *checked.get(p.id, ())]
        if (
            same
            and p.id not in written
            and old.get(p.id) == p
            and was.dismissed.get(p.id, []) == gone
            and was.others.get(p.id, []) == apart
            and set(was.moved.get(p.id, ())) == known
        ):  # 지난 저장에서 본 그대로다
            _keep(dismissed, p.id, gone)
            _keep(others, p.id, apart)
            _keep(moved, p.id, known)
            continue
        if known:
            known &= {carried(s, c.id) for _, s in pairs(p.text) for c in conflicts}
        made, kept = _marked(
            p, conflicts, waiting, () if p.id in written else new, apart, gone,
            erased.get(p.id, ()), known,
        )  # fmt: skip
        _keep(dismissed, p.id, kept)
        _keep(moved, p.id, known)
        alive = {other(b, s, c.id) for b, s in pairs(p.text) for c in conflicts} if apart else set()
        _keep(others, p.id, [k for k in apart if k in alive])
        if made.checks != p.checks:
            changed[p.id] = made
    if changed:
        report = report_edit.replace_paragraphs(report, changed)
    if (dismissed, others, moved) != (work.dismissed, work.others, work.moved):
        work = work.model_copy(update={"dismissed": dismissed, "others": others, "moved": moved})
    return report, work


def _keep(into: dict[str, list[str]], pid: str, found: Collection[str]) -> None:
    if found:
        into[pid] = sorted(found)


def _marked(
    p: Paragraph,
    conflicts: Sequence[NumberConflict],
    waiting: Sequence[NumberConflict],
    new: Sequence[NumberConflict],
    others: Collection[str],
    dismissed: Collection[str],
    erased: Collection[str],
    moved: Collection[str] = (),
) -> tuple[Paragraph, set[str]]:
    """(표시를 맞춘 문단, 아직 뜻이 있는 지운 기록)."""
    by_id = {c.id: c for c in conflicts}
    noted = {(n.text, n.reason) for n in p.checks if n.reason in OURS}
    told = {n.text for n in p.checks if n.reason == BY_HAND}
    doubted = {n.text for n in p.checks if any(k in n.reason for k in _KNOWN_DOUBTS)}
    fresh_ids = {c.id for c in new}
    found: dict[tuple[str, str], None] = {}
    kept: set[str] = set()

    def see(sentence: str, reason: str, c: NumberConflict) -> None:
        sign = looked(sentence, c)
        if sign in dismissed or sentence in erased:
            kept.add(sign)
        elif sentence not in told:
            found.setdefault((sentence, reason))

    for h in hits(p, conflicts, others, moved):
        see(h.sentence, h.reason, by_id[h.number])
    look = waiting if any(r == NUMBER_OPEN for _, r in noted) or dismissed or erased else new
    for s, c in _opened(p, look, moved):
        if s in doubted:
            continue
        if (
            c.id in fresh_ids
            or (s, NUMBER_OPEN) in noted
            or looked(s, c) in dismissed
            or s in erased
        ):
            see(s, NUMBER_OPEN, c)
    checks = [n for n in p.checks if n.reason not in OURS or (n.text, n.reason) in found]
    checks += [CheckNote(text=s, reason=r) for s, r in found if (s, r) not in noted]
    return (p if checks == p.checks else p.model_copy(update={"checks": checks})), kept


# ── 남은 자리 ──────────────────────────────────────────────
@dataclass(frozen=True)
class LeftPlace:
    """숫자를 골랐는데 바뀌지 않고 남은 자리."""

    where: str  # 절·부록의 id 나 "summary.<key>"
    paragraph: str
    sentence: str  # 채우지 못해 빈 문단이면 빈 글
    value: str  # 그 문장에 남은 값


def left_places(report: FinalReport, work: ReportWork) -> dict[str, list[LeftPlace]]:
    """항목 id → 남은 자리, 문서의 차례대로. 사용자가 확인하고 표시를 지운 문장은 들지 않는다."""
    conflicts = work.number_conflicts
    chosen = {c.id for c in conflicts if c.chosen is not None}
    out: dict[str, list[LeftPlace]] = {}
    for where, p in report_layout.paragraphs(report):
        by_hand = [i for i in needed(p) if i in chosen] if HAND in p.needs else []
        if not p.text.strip():
            for i in by_hand:
                out.setdefault(i, []).append(LeftPlace(where, p.id, "", ""))
            continue
        noted = {n.text for n in p.checks if n.reason in (*LEFT, BY_HAND)}
        if not noted:
            continue
        mine: dict[tuple[str, str], list[str]] = {}
        for h in hits(p, conflicts, work.others.get(p.id, ()), work.moved.get(p.id, ())):
            if h.sentence in noted:
                mine.setdefault((h.sentence, h.number), []).append(h.value)
        for n in p.checks:
            if n.reason == BY_HAND and not any(s == n.text for s, _ in mine):
                mine |= {(n.text, i): [""] for i in by_hand}
        for (s, i), values in mine.items():
            out.setdefault(i, []).extend(
                LeftPlace(where, p.id, s, v) for v in dict.fromkeys(values)
            )
    return out


@dataclass(frozen=True)
class Unclear:
    """값은 같지만 그 항목의 수인지 글자로는 알 수 없는 문장 — AI 에 묻는다."""

    paragraph: str
    before: str
    sentence: str
    conflict: NumberConflict


def skipped(p: Paragraph, work: ReportWork) -> set[tuple[str, str]]:
    """고른 숫자로 바꾸지 않을 (문장, 항목 id) — 사람이 확인했거나 다른 대상의 수다."""
    gone, apart = work.dismissed.get(p.id, ()), work.others.get(p.id, ())
    if not gone and not apart:
        return set()
    return {
        (s, c.id)
        for before, s in pairs(p.text)
        for c in work.number_conflicts
        if looked(s, c) in gone or other(before, s, c.id) in apart
    }


def unclear(report: FinalReport, work: ReportWork, *, chosen_only: bool = False) -> list[Unclear]:
    """고르기 앞의 항목도 든다 — 미리 가려 두면 고르자마자 옳은 자리에만 표시가 붙는다. 고른 항목이
    앞에 온다."""
    out: list[Unclear] = []
    look = [c for c in work.number_conflicts if c.chosen is not None or not chosen_only]
    if not look:
        return out
    for _, p in report_layout.paragraphs(report):
        if not p.text.strip():
            continue
        blocks, apart = _blocks(p), work.others.get(p.id, ())
        gone = work.dismissed.get(p.id, ())
        here = number_conflicts.mentioned(p.text, look)
        for before, s in pairs(p.text) if here else ():
            for c in number_conflicts.mentioned(s, here):
                if c.hidden or not number_conflicts.maybe(s, before, blocks, c):
                    continue
                if other(before, s, c.id) not in apart and looked(s, c) not in gone:
                    out.append(Unclear(p.id, before, s, c))
    return sorted(out, key=lambda u: u.conflict.chosen is None)


def with_others(work: ReportWork, found: Sequence[Unclear]) -> ReportWork:
    """다른 대상의 수라고 가린 문장을 더한다."""
    others: Mapping[str, list[str]] = work.others
    new = {k: set(v) for k, v in others.items()}
    for u in found:
        new.setdefault(u.paragraph, set()).add(other(u.before, u.sentence, u.conflict.id))
    return work.model_copy(update={"others": {k: sorted(v) for k, v in new.items()}})
