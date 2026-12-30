"""연구보고서의 진행과 남은 일을 세는 규칙 (ADR 0137) — 순수 함수. 화면은 여기서 센 값만 보인다."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from rra.domain.models.final_report import CheckNote, FinalReport, Paragraph
from rra.domain.models.final_report_work import (
    Missing,
    NumberConflict,
    ReportJob,
    ReportWork,
    Saved,
    SavedBy,
)
from rra.domain.rules import number_conflicts, report_edit, report_layout
from rra.domain.rules.report_notices import NUMBER_LEFT, RenderNotice, left_notices

NUMBER_GONE = (
    "자료마다 다르던 숫자가 이제 다르지 않습니다. 고른 숫자로 다시 쓰기를 누르면 비워 둔 문단을 "
    "채웁니다."
)
LINGERS = (
    "고르지 않음으로 바꾼 숫자가 본문 {n}곳에 아직 남아 있습니다. 고른 숫자로 다시 쓰기를 누르면 "
    "비웁니다."
)
_SENTENCE = re.compile(r"(?<=[^\d\s][.!?])\s+")
DROPPED = (
    "뺀 자료를 근거로 쓴 곳이 {n}곳 있습니다. 같은 파일을 다시 올리면 출처가 이어집니다. 다른 "
    "파일이면 다시 올린 뒤 목차에 넣고 그 장을 다시 써 주십시오."
)
SAVED_BY: dict[SavedBy, str] = {
    "edit": "직접 저장",
    "make": "보고서 만들기",
    "source": "자료 올리기",
    "drop_source": "자료 빼기",
    "propose": "목차 제안",
    "outline": "목차 확정",
    "number": "숫자 고르기",
    "front": "찾은 값 넣기",
    "write": "글 쓰기",
    "numbers": "고른 숫자로 다시 쓰기",
    "displaced": "빠진 글 목록 정리",
    "restore": "이전 판으로 되돌리기",
}
FIRST = "쓰기 전"
BEFORE = {"write": "다시 쓰기 전", "numbers": "고른 숫자로 다시 쓰기 전"}
HIDDEN = (
    "자료마다 다른 숫자가 {n}건 더 있어 목록에 다 보이지 못했습니다. 본문이 쓴 숫자부터 보였고, "
    "나머지 숫자를 쓴 문장에는 표시를 붙입니다."
)
DISPLACED = "직접 쓴 글이 본문에서 빠졌습니다. 글은 지우지 않고 따로 남겨 두었습니다."


DISPLACED_LEFT = (
    "본문에서 빠진 직접 쓴 글이 {n}건 남아 있습니다. 이 파일에는 들어 있지 않습니다. 필요하면 "
    "옮겨 적어 주십시오."
)


HAND = "hand"  # `Paragraph.needs` — 고른 숫자로도 채우지 못했다. 다시 부르지 않고 사람에게 맡긴다
BY_HAND = "고른 숫자로 다시 쓰지 못했습니다. 이 문장을 직접 고쳐 주십시오."


def _ids(p: Paragraph) -> list[str]:
    return [n.removeprefix("number:") for n in p.needs if n != HAND]


def left_to_hand(
    p: Paragraph, ids: Sequence[str], conflicts: Sequence[NumberConflict]
) -> Paragraph:
    """다시 쓰지 못한 문단 — 직접 고칠 자리로 바꾼다. 글이 있으면 고르지 않은 숫자를 쓴 문장에
    표시한다."""
    needs = [*(f"number:{i}" for i in ids), HAND]
    blocks = [(r.source, r.block) for r in p.refs]
    marked = {n.text for n in p.checks}
    mine = [c for c in conflicts if c.id in ids]
    checks = [
        CheckNote(text=s, reason=BY_HAND)
        for s in _SENTENCE.split(p.text)
        if s not in marked and any(number_conflicts.involved(s, blocks, mine))
    ]
    return p.model_copy(update={"needs": needs, "checks": [*p.checks, *checks]})


def mark_left_over(
    before: FinalReport,
    report: FinalReport,
    was: Sequence[NumberConflict],
    conflicts: Sequence[NumberConflict],
) -> FinalReport:
    """숫자를 고른 뒤 문서 어디에든 고르지 않은 값이 남았으면 그 문장에 표시한다. 글이 그대로인
    문단은 이번에 새로 고른 숫자만 본다 — 사용자가 확인하고 지운 표시를 되살리지 않는다."""
    chosen = [c for c in conflicts if c.chosen is not None]
    last = {c.id: c.chosen for c in was}
    fresh = [c for c in chosen if last.get(c.id) != c.chosen]
    old = {p.id: p.text for _, p in report_layout.paragraphs(before)}
    new = {}
    for _, p in report_layout.paragraphs(report):
        look = fresh if old.get(p.id) == p.text else chosen
        noted = {n.text for n in p.checks if n.reason == NUMBER_LEFT}
        if not p.text.strip() or not (look or noted):
            continue
        blocks = {(r.source, r.block) for r in p.refs}
        every = _SENTENCE.split(p.text)
        told = {n.text for n in p.checks if n.reason == BY_HAND}
        found = dict.fromkeys(
            s
            for ahead, s in zip(["", *every], every, strict=False)
            if s not in told
            and (use := chosen if s in noted else look)
            and number_conflicts.left_over(s, ahead, blocks, use)
        )
        checks = [n for n in p.checks if n.reason != NUMBER_LEFT or n.text in found]
        checks += [CheckNote(text=s, reason=NUMBER_LEFT) for s in found if s not in noted]
        if checks != p.checks:
            new[p.id] = p.model_copy(update={"checks": checks})
    return report_edit.replace_paragraphs(report, new) if new else report


def _lingering(p: Paragraph, conflicts: Sequence[NumberConflict]) -> list[str]:
    """고르지 않음으로 되돌렸는데 그 숫자가 글에 남은 항목. 사람이 적은 글은 그 사람의 뜻이다."""
    cleared = [c for c in conflicts if c.cleared and c.chosen is None]
    if not cleared or p.origin == "user" or not p.text.strip():
        return []
    return number_conflicts.involved(p.text, [(r.source, r.block) for r in p.refs], cleared)[0]


def emptied(
    p: Paragraph, ids: Collection[str], conflicts: Sequence[NumberConflict], taken: Collection[str]
) -> list[Paragraph]:
    """그 숫자를 말한 문장만 비운 문단 — 남은 글과, 숫자를 고르면 채울 빈 자리."""
    blocks = [(r.source, r.block) for r in p.refs]
    mine = [c for c in conflicts if c.id in ids]

    def told(before: str, s: str) -> bool:
        found = number_conflicts.involved(s, blocks, mine)[0]
        return any(c.id in found and number_conflicts.tells(s, before, c) for c in mine)

    every = _SENTENCE.split(p.text)
    left = " ".join(
        s for before, s in zip(["", *every], every, strict=False) if not told(before, s)
    )
    if left == p.text:  # 값은 있는데 그 항목을 말하는지 알 수 없다
        return [left_to_hand(p, sorted(ids), conflicts)]
    if left.count("“") != left.count("”"):  # 인용의 한쪽만 남았다
        left = re.sub("[“”]", "", left)
    blank = {"text": "", "bold": [], "quote": False, "checks": []}
    needs = [f"number:{i}" for i in sorted(ids)]
    if not left.strip():
        return [p.model_copy(update={**blank, "needs": needs})]
    n = 1
    while (name := f"{p.id}-{n}") in taken:
        n += 1
    kept = p.model_copy(
        update={
            "text": left,
            "quote": "“" in left,
            "bold": [b for b in p.bold if b in left],
            "checks": [c for c in p.checks if c.text in left],
        }
    )
    return [kept, p.model_copy(update={**blank, "id": name, "needs": needs})]


def ask_again(report: FinalReport, number: str) -> FinalReport:
    """숫자를 새로 고르면 직접 고치게 두었던 문단도 다시 쓸 대상이 된다."""
    new = {
        p.id: p.model_copy(
            update={
                "needs": [] if p.text.strip() else [n for n in p.needs if n != HAND],
                "checks": [n for n in p.checks if n.reason != BY_HAND],
            }
        )
        for _, p in report_layout.paragraphs(report)
        if HAND in p.needs and number in _ids(p)
    }
    return report_edit.replace_paragraphs(report, new) if new else report


def number_targets(
    report: FinalReport, conflicts: Sequence[NumberConflict]
) -> list[tuple[str, Paragraph, list[str]]]:
    """고른 숫자로 다시 쓸 문단 — (절, 문단, 숫자 id). 아직 고르지 않은 것이 남은 문단은 뺀다.
    자료를 빼거나 더해 다른 숫자가 없어진 빈 문단도 다시 쓴다(그때는 id 가 없다)."""
    chosen = {c.id for c in conflicts if c.chosen is not None}
    known = {c.id for c in conflicts}
    out = []
    for where, p in report_layout.paragraphs(report):
        if HAND in p.needs:
            continue
        if not p.text.strip():
            left = [i for i in _ids(p) if i in known]
            if p.needs and set(left) <= chosen:
                out.append((where, p, left))
            continue
        blocks = [(r.source, r.block) for r in p.refs]
        _, wrong = number_conflicts.involved(p.text, blocks, conflicts)
        if wrong := [*wrong, *_lingering(p, conflicts)]:
            out.append((where, p, wrong))
    return out


@dataclass(frozen=True)
class LeftPlace:
    """숫자를 골랐는데 바뀌지 않고 남은 자리."""

    where: str  # 절·부록의 id 나 "summary.<key>"
    paragraph: str
    sentence: str  # 채우지 못해 빈 문단이면 빈 글
    value: str  # 그 문장에 남은 값


def left_places(
    report: FinalReport, conflicts: Sequence[NumberConflict]
) -> dict[str, list[LeftPlace]]:
    """항목 id → 남은 자리, 문서의 차례대로. 저장할 때 붙인 표시를 읽을 뿐이라 사용자가 확인하고
    표시를 지운 문장은 들지 않는다."""
    chosen = [c for c in conflicts if c.chosen is not None]
    out: dict[str, list[LeftPlace]] = {}
    for where, p in report_layout.paragraphs(report):
        by_hand = [c.id for c in chosen if c.id in _ids(p)] if HAND in p.needs else []
        if not p.text.strip():
            for i in by_hand:
                out.setdefault(i, []).append(LeftPlace(where, p.id, "", ""))
            continue
        noted = {n.text: n.reason for n in p.checks if n.reason in (NUMBER_LEFT, BY_HAND)}
        if not noted:
            continue
        blocks = {(r.source, r.block) for r in p.refs}
        every = _SENTENCE.split(p.text)
        for ahead, s in zip(["", *every], every, strict=False):
            if (why := noted.pop(s, None)) is None:
                continue
            found = list(number_conflicts.left_values(s, ahead, blocks, chosen))
            if not found and why == BY_HAND:
                found = [(i, "") for i in by_hand]
            for i, value in found:
                out.setdefault(i, []).append(LeftPlace(where, p.id, s, value))
    return out


def applied_numbers(report: FinalReport, conflicts: Sequence[NumberConflict]) -> set[str]:
    """골랐고, 그 숫자를 기다리거나 다른 쪽 숫자를 쓴 자리가 남지 않은 항목."""
    waiting = {i for _, _, ids in number_targets(report, conflicts) for i in ids}
    waiting.update(left_places(report, conflicts))
    for _, p in report_layout.paragraphs(report):
        if not p.text.strip() and HAND not in p.needs:
            waiting.update(_ids(p))
    return {c.id for c in conflicts if c.chosen is not None} - waiting


def checks_pending(report: FinalReport) -> int:
    return sum(bool(p.checks) for _, p in report_layout.paragraphs(report))


def notices(report: FinalReport, work: ReportWork) -> list[Missing]:
    """저장해 두지 않고 지금 상태에서 정해지는 안내."""
    known = {c.id for c in work.number_conflicts}
    out = [
        Missing(kind="text", reason=NUMBER_GONE, where=where)
        for where, p, _ in number_targets(report, work.number_conflicts)
        if not p.text.strip() and not known & set(_ids(p))
    ]
    for c in work.number_conflicts:
        n = sum(c.id in _lingering(p, [c]) for _, p in report_layout.paragraphs(report))
        if n:
            out.append(Missing(kind="text", reason=LINGERS.format(n=n), name=c.item))
    out += [Missing(kind="text", reason=n.message) for n in left_notices(report)]
    if hidden := sum(c.hidden for c in work.number_conflicts):
        out.append(Missing(kind="text", reason=HIDDEN.format(n=hidden)))
    out += [Missing(kind="text", reason=n.message) for n in dropped_notices(report, work)]
    return out + [Missing(kind="text", reason=DISPLACED, name=d.title) for d in work.displaced]


def used_counts(report: FinalReport) -> dict[str, dict[str, int]]:
    """자료 id → 그것을 근거로 쓴 문단과 표·그림의 수 — 자료를 빼기 전에 보인다."""
    out: dict[str, dict[str, int]] = {}
    found = [("paragraphs", p) for _, p in report_layout.paragraphs(report)]
    found += [("objects", b) for b in report_layout.reading_blocks(report)
              if not isinstance(b, Paragraph)]  # fmt: skip
    for key, block in found:
        for source in {r.source for r in block.refs}:
            out.setdefault(source, {"paragraphs": 0, "objects": 0})[key] += 1
    return out


def file_notices(report: FinalReport, work: ReportWork) -> tuple[RenderNotice, ...]:
    """한글 파일을 받을 때 알릴 것 가운데 내용이 아니라 작업 상태에서 정해지는 것."""
    n = len(work.displaced)
    lost = (RenderNotice("displaced", DISPLACED_LEFT.format(n=n), n),) if n else ()
    return (*dropped_notices(report, work), *lost)


def dropped_notices(report: FinalReport, work: ReportWork) -> tuple[RenderNotice, ...]:
    n = dropped_refs(report, {s.id for s in work.sources})
    return (RenderNotice("dropped_source", DROPPED.format(n=n), n),) if n else ()


def dropped_refs(report: FinalReport, sources: Collection[str]) -> int:
    """지금은 없는 자료를 근거로 적은 문단·표·그림의 수 — 이전 판으로 되돌리면 생긴다."""
    found = {p.id: p.refs for _, p in report_layout.paragraphs(report)}
    found |= {b.id: b.refs for b in report_layout.reading_blocks(report)}
    return sum(any(r.source not in sources for r in refs) for refs in found.values())


def version_labels(versions: Sequence[tuple[int, Saved | None]]) -> list[str]:
    """버전마다 어떻게 생긴 것인지 — (번호, 저장된 까닭)을 차례대로. 다시 쓰기 바로 앞의 것을 알아볼
    수 있게 적는다."""
    whys = [
        s if s is not None and s.version == n else Saved(version=n, by="make" if n == 1 else "edit")
        for n, s in versions
    ]
    out = []
    for n, why in enumerate(whys):
        after = whys[n + 1] if n + 1 < len(whys) else None
        label = SAVED_BY[why.by]
        if after is not None and after.job and after.job != why.job:
            first = after.by == "write" and all(w.by != "write" for w in whys[: n + 1])
            label = f"{FIRST if first else BEFORE[after.by]} ({label})"
        out.append(label)
    return out


def job_progress(job: ReportJob) -> dict[str, int]:
    """쓸 장 전체에서 끝낸 장. 지금 장의 묶음은 백분율에만 든다. 도는 동안 줄지 않는다."""
    if job.kind == "numbers":
        total, done, part = job.steps, job.step, 0.0
    else:
        over = {*job.done, *job.skipped, *job.failed}
        total, done = len(job.chapters), sum(c in over for c in job.chapters)
        here = job.current in job.chapters and job.current not in over and job.steps > 0
        part = min(job.step / job.steps, 1.0) if here else 0.0
    if job.status == "done":
        return {"done": done, "total": total, "percent": 100}
    percent = int(100 * (done + part) / total) if total else 0
    return {"done": done, "total": total, "percent": min(percent, 99)}
