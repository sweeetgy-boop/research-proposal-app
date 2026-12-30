"""연구보고서의 글 쓰기 (ADR 0137) — 장 하나, 요약문, 숫자를 고른 뒤 다시 쓸 문단.

저장하지 않는다 — 결과를 돌려주면 `services/final_report_desk` 가 문서에 넣는다. AI 호출은 묶음마다
한 번이고, 검사에 걸린 문단만 한 번 더 묻는다. 다 쓴 문장은 장마다 모아 원문과 한 번 견준다
(`compare_report` — 표시만 더한다).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from rra.application.usecases.argon_first import ArgonFirst, reason_label
from rra.application.usecases.compare_report import CompareReport
from rra.application.usecases.report_calls import Budget, together
from rra.domain.models.final_report import (
    Block,
    Chapter,
    FinalReport,
    Paragraph,
    ReportSummary,
    Section,
)
from rra.domain.models.final_report_settings import FinalReportSettings, PageSettings
from rra.domain.models.final_report_work import Missing, NumberConflict, PlanChapter
from rra.domain.models.source_doc import SourceDoc
from rra.domain.rules import number_conflicts, report_checks, report_swap
from rra.domain.rules import report_writing as rules
from rra.domain.rules.llm_output import parse_object
from rra.domain.rules.source_outline import Placed
from rra.domain.rules.source_refs import key_of, split_key

NO_MATERIAL = "이 절에 쓸 자료를 고르지 않았습니다. 목차에서 자료를 고르거나 직접 적어 주십시오."
TOO_LONG = "자료가 길어 뒤쪽은 쓰지 못했습니다. 절을 나누어 다시 써 주십시오."
NOTHING_LEFT = "쓸 수 있는 글을 받지 못했습니다. 이 장을 다시 쓰거나 직접 적어 주십시오."
SUMMARY_PARTS = (
    ("purpose", "연구목적", "연구의 목적과 필요성을 쓴다"),
    ("content", "연구내용", "무엇을 어떻게 연구했는지 쓴다"),
    ("result", "연구결과", "무엇을 알아냈는지 쓴다"),
)


@dataclass
class Part:
    blocks: list[Block] = field(default_factory=list)
    missing: list[Missing] = field(default_factory=list)
    asked: int = 0
    failed: int = 0  # AI 의 답을 받지 못한 묶음
    why: str = ""  # 답을 받지 못한 까닭 (화면 문구)

    @property
    def empty(self) -> bool:
        """물었는데 쓸 글이 하나도 남지 않았다 (빈 답·모두 버림·답 없음)."""
        return self.asked > 0 and not any(isinstance(b, Paragraph) for b in self.blocks)


@dataclass
class _Draft:
    """절 하나의 받은 글 — 아직 문서의 블록이 아니다."""

    where: str
    title: str
    spot: Placed
    found: list[rules.Passage]
    over: list[rules.Passage]
    asked: int
    checked: list[rules.Checked] = field(default_factory=list)
    missing: list[Missing] = field(default_factory=list)
    failed: int = 0
    why: str = ""


@dataclass(frozen=True)
class Again:
    """문단 하나를 다시 쓴 것."""

    paragraph: Paragraph | None = None  # 없으면 쓸 글이 없다
    why: str = ""  # AI 의 답을 받지 못한 까닭 — 다시 해 볼 만하다
    notes: tuple[Missing, ...] = ()
    left: bool = False  # 바꾸지 못한 문장이 남았다 — 사람이 고칠 자리


@dataclass
class ChapterResult:
    chapter: Chapter
    missing: list[Missing]
    ok: bool  # 쓸 글이 하나라도 남았다
    why: str = ""  # 묶음 하나라도 답을 받지 못했으면 그 까닭 — 다 쓴 장이 아니다
    silent: bool = False  # 답을 하나도 받지 못했다
    empty: frozenset[str] = frozenset()  # 자료가 있는데 글이 남지 않은 절


class ComposeReport:
    def __init__(
        self,
        ask: ArgonFirst,
        system: str,
        cfg: FinalReportSettings,
        compare: CompareReport | None = None,
        summary_system: str = "",
    ):
        self._ask, self._system, self._cfg, self._compare = ask, system, cfg, compare
        self._summary_system = summary_system or system

    # ── 장 ─────────────────────────────────────────────
    def steps(self, plan: PlanChapter, spots: Mapping[str, Placed], docs: Docs) -> int:
        """이 장의 진행 단계 — 쓸 묶음의 수와, 다 쓴 글을 견주는 한 단계."""
        cfg = self._cfg.writing
        objects = placeable(spots, docs, self._cfg.layout.page)
        writes = sum(
            len(rules.bundles(rules.split_long(found, cfg.chunk_chars), cfg)[0])
            for s in plan.sections
            if (found := rules.passages(spots[s.id], docs, objects))
        )
        return writes + (1 if writes and self._compare is not None else 0)

    async def _compared(
        self,
        drafts: Sequence[_Draft],
        where: str,
        name: str,
        budget: Budget,
        gate: asyncio.Semaphore,
    ) -> list[Missing]:
        """받은 글을 원문과 견주어 표시를 더한다 — drafts 를 고친다."""
        if self._compare is None:
            return []
        every = [c for d in drafts for c in d.checked]
        done, missing = await self._compare(every, where, name, budget, gate)
        left = iter(done)
        for d in drafts:
            d.checked = [next(left) for _ in d.checked]
        return missing

    async def chapter(
        self,
        plan: PlanChapter,
        spots: Mapping[str, Placed],
        docs: Docs,
        conflicts: Sequence[NumberConflict],
        budget: Budget,
        on_step: Callable[[], None] = lambda: None,
    ) -> ChapterResult:
        objects = placeable(spots, docs, self._cfg.layout.page)
        gate = asyncio.Semaphore(self._cfg.writing.concurrency)
        drafts = await together(
            self._draft(
                s.id, plan.title, s.title, spots[s.id], objects, docs, conflicts, budget, gate,
                on_step, empty_ok=_has_children(plan, n),
            )
            for n, s in enumerate(plan.sections)
        )  # fmt: skip
        notes = await self._compared(drafts, plan.id, plan.title, budget, gate)
        if self._compare is not None and any(d.asked for d in drafts):
            on_step()
        parts = [self._finish(d, objects, docs) for d in drafts]
        asked = [p for p in parts if p.asked]
        ok = not asked or not all(p.empty for p in asked)
        why = next((p.why for p in parts if p.failed), "")
        return ChapterResult(
            Chapter(
                id=plan.id,
                title=plan.title,
                status="written" if ok and not why else "failed",
                sections=[
                    Section(id=s.id, title=s.title, level=s.level, blocks=p.blocks)
                    for s, p in zip(plan.sections, parts, strict=True)
                ],
            ),
            [*(m for p in parts for m in p.missing), *notes],
            ok,
            why,
            bool(asked) and all(p.failed == p.asked for p in asked),
            frozenset(s.id for s, p in zip(plan.sections, parts, strict=True) if p.empty),
        )

    async def practical(
        self,
        spot: Placed,
        spots: Mapping[str, Placed],
        docs: Docs,
        conflicts: Sequence[NumberConflict],
        budget: Budget,
    ) -> Part:
        """실용화 추진제안서 — 글만 쓴다(표·그림은 본문에 있다)."""
        gate = asyncio.Semaphore(self._cfg.writing.concurrency)
        name = "실용화 추진제안서"
        objects = placeable(spots, docs, self._cfg.layout.page)
        draft = await self._draft(
            "practical", name, name, Placed("practical", spot.units, ()), objects, docs,
            conflicts, budget, gate, lambda: None, empty_ok=True,
        )  # fmt: skip
        notes = await self._compared([draft], "practical", name, budget, gate)
        part = self._finish(draft, objects, docs)
        part.missing += notes
        return part

    async def _draft(
        self,
        sid: str,
        chapter: str,
        title: str,
        spot: Placed,
        objects: Sequence[str],
        docs: Docs,
        conflicts: Sequence[NumberConflict],
        budget: Budget,
        gate: asyncio.Semaphore,
        on_step: Callable[[], None],
        *,
        empty_ok: bool,
    ) -> _Draft:
        cfg = self._cfg.writing
        found = rules.without_lost_numbers(rules.passages(spot, docs, objects), conflicts)
        found = rules.split_long(found, cfg.chunk_chars)
        bundles, over = rules.bundles(found, cfg)
        out = _Draft(sid, title, spot, found, over, asked=len(bundles))
        if not found and not empty_ok:
            out.missing.append(Missing(kind="text", reason=NO_MATERIAL, name=title, where=sid))

        async def one(bundle: rules.Bundle) -> tuple[list[rules.Checked] | None, str | None]:
            async with gate:
                prompt = rules.write_prompt(chapter, title, bundle, conflicts, cfg)
                answer = await self._write(prompt, bundle, conflicts, budget)
            on_step()
            return answer

        answers = await together(one(b) for b in bundles)
        for bundle, (made, why) in zip(bundles, answers, strict=True):
            if made is None:
                out.failed += 1
                out.why = why or ""
                reason = f"AI 의 답을 받지 못했습니다 ({why}). 이 장을 다시 써 주십시오."
                first = bundle.passages[0]
                out.missing.append(
                    Missing(
                        kind="text",
                        reason=reason,
                        name=title,
                        where=sid,
                        source=first.source,
                        block=first.block,
                    )  # fmt: skip
                )
                continue
            out.checked += made
        return out

    def _finish(self, draft: _Draft, objects: Sequence[str], docs: Docs) -> Part:
        """받은 글 → 문서의 블록과, 들어가지 못한 것."""
        cfg, page, here = self._cfg.writing, self._cfg.layout.page, set(objects)
        sid, title, spot, checked = draft.where, draft.title, draft.spot, draft.checked
        found, over = draft.found, draft.over
        out = Part(missing=draft.missing, asked=draft.asked, failed=draft.failed, why=draft.why)
        placed = [
            block
            for key in spot.objects
            if key in here and (block := rules.object_block(key, docs[split_key(key)[0]], page))
        ]
        written = rules.assemble(sid, checked, placed, cfg)
        out.blocks = written.blocks
        out.missing += written.missing
        if over:
            out.missing.append(
                Missing(
                    kind="text",
                    reason=TOO_LONG,
                    name=title,
                    where=sid,
                    source=over[0].source,
                    block=over[0].block,
                )  # fmt: skip
            )
        if out.empty and not out.failed:
            out.missing.append(Missing(kind="text", reason=NOTHING_LEFT, name=title, where=sid))
        if unused := _unused(found, over, checked, out.failed):
            reason = (
                f"이 절의 자료 {len(found) - len(over)}곳 가운데 {len(unused)}곳을 본문에 쓰지 "
            )
            first = unused[0]
            out.missing.append(
                Missing(
                    kind="text",
                    reason=f"{reason}않았습니다.",
                    name=title,
                    where=sid,
                    source=first.source,
                    block=first.block,
                )  # fmt: skip
            )
        return out

    # ── 묻고 검사하기 ─────────────────────────────────────
    async def _answers(
        self, prompt: str, budget: Budget, summary: bool = False
    ) -> tuple[list[rules.Answer] | None, str | None]:
        cfg = self._cfg.writing

        def check(raw: str) -> tuple[Any, str | None]:
            answers = rules.read_answers(parse_object(raw), cfg)
            return (answers, None) if answers is not None else (None, "invalid")

        budget.take()
        system = self._summary_system if summary else self._system
        got = await self._ask.ask(prompt, system=system, check=check)
        budget.more(got.calls - 1)
        return got.value, reason_label(got.reason)

    async def _write(
        self,
        prompt: str,
        bundle: rules.Bundle,
        conflicts: Sequence[NumberConflict],
        budget: Budget,
        summary: bool = False,
    ) -> tuple[list[rules.Checked] | None, str | None]:
        cfg = self._cfg.writing
        check = rules.check_summary if summary else rules.check
        answers, why = await self._answers(prompt, budget, summary)
        if answers is None:
            return None, why
        checked = [check(a, bundle, conflicts, cfg) for a in answers]
        bad = [n for n, c in enumerate(checked) if rules.faults(c)]
        if not bad or budget.left <= 0:
            return checked, None
        again, _ = await self._answers(
            rules.again_prompt(prompt, [checked[n] for n in bad]), budget, summary
        )
        for n, answer in zip(bad, again or (), strict=False):
            new = check(answer, bundle, conflicts, cfg)
            # 다시 쓴 것이 나아졌을 때만 바꾼다
            if (new.kept or new.waiting) and len(rules.faults(new)) <= len(
                rules.faults(checked[n])
            ):
                checked[n] = new
        return checked, None

    # ── 요약문 ───────────────────────────────────────────
    async def summary(
        self,
        report: FinalReport,
        budget: Budget,
        docs: Mapping[str, SourceDoc] | None = None,
    ) -> tuple[ReportSummary, list[Missing], str]:
        """(요약문, 빠진 것, 답을 받지 못한 까닭). 제목·기간은 확인한 값,
        나머지 셋은 다 쓴 본문만 근거로."""
        cfg, chapters = self._cfg.writing, [c.id for c in report.chapters]
        ranges = {
            "purpose": chapters[:1],
            # 첫 장의 첫 절은 연구목적이다 — 연구내용에서 되풀이하지 않는다
            "content": chapters[:-1],
            "result": chapters[1:],
        }
        aim = {c.sections[0].id for c in report.chapters[:1] if len(c.sections) > 1}
        found: dict[str, list[Paragraph]] = {
            key: [
                Paragraph(
                    id=f"p-summary-{key}",
                    text=text,
                    origin="source",
                    refs=report.front_refs.get(key, []),
                )  # fmt: skip
            ]
            if (text := getattr(report.front, key).strip())
            else []
            for key in ("title", "period")
        }
        missing: list[Missing] = []
        failed: list[str] = []
        written: dict[str, list[rules.Checked]] = {}
        keep = not self._cfg.compare.clears_summary_doubts
        gate = asyncio.Semaphore(cfg.concurrency)

        async def one(key: str, label: str, guide: str) -> None:
            skip = aim if key == "content" else ()
            passages = rules.summary_passages(report, ranges[key], cfg.chunk_chars, skip, docs)
            where, name = f"summary.{key}", f"요약문 — {label}"
            found[key] = []
            if not passages:
                return
            bundle = rules.Bundle(tuple(passages))
            part = f"{label} ({guide})"
            prompt = rules.write_prompt("요약문", part, bundle, (), cfg, summary=True)
            checked, why = await self._write(prompt, bundle, (), budget, summary=True)
            if checked is None:
                reason = f"AI 의 답을 받지 못했습니다 ({why})."
                failed.append(why or "")
                missing.append(Missing(kind="text", reason=reason, name=name, where=where))
                return
            if self._compare is not None:
                checked, notes = await self._compare(checked, where, name, budget, gate, keep)
                missing.extend(notes)
            written[key] = checked

        await together(one(*part) for part in SUMMARY_PARTS)
        said: set[str] = set()
        for key, _, _ in SUMMARY_PARTS:
            count = 1
            every = written.get(key, [])
            mine = rules.without_repeats(every, said)
            if not any(c.kept for c in mine):  # 되풀이뿐이어도 칸을 비우지는 않는다
                mine = every
            for c in rules.joined(mine, cfg.max_paragraph_chars, chapters):
                made = rules.to_paragraphs(c, f"p-summary-{key}", count, cfg)
                count += len(made)
                found[key] += made
                missing.extend(rules.dropped_lines(c, f"summary.{key}"))
        return ReportSummary(**found), missing, failed[0] if failed else ""

    # ── 숫자를 고른 뒤 ─────────────────────────────────────
    async def again(
        self,
        paragraph: Paragraph,
        where: str,
        chapter: str,
        section: str,
        objects: Sequence[str],
        docs: Docs,
        conflicts: Sequence[NumberConflict],
        ids: Sequence[str],
        budget: Budget,
        apart: report_swap.Apart | None = None,
    ) -> Again:
        """고른 값으로 다시 — 글이 있으면 걸린 문장만 바꾸고, 빈 자리면 문단 하나를 쓴다. 고른 값이
        적힌 조각을 앞에 더하고, 고르지 않은 값이 적힌 조각은 뺀다(거기 딸린 집계 방법이나 견줌이
        고른 값에 붙지 않게)."""
        won, lost = number_conflicts.blocks_of(conflicts, ids)
        blocks = [b for r in paragraph.refs if (b := (r.source, r.block)) not in lost]

        async def ask(
            near: Sequence[tuple[str, str]], items: Sequence[str], old: str = ""
        ) -> tuple[list[rules.Checked] | None, str | None]:
            cfg = self._cfg.writing
            keys = [key_of(*b) for b in dict.fromkeys((*won, *near)) if b[0] in docs]
            found = rules.passages_of(keys, docs, objects)
            found = rules.split_long(rules.without_lost_numbers(found, conflicts), cfg.chunk_chars)
            # 문단 하나를 쓰는 데 드는 만큼 — 고른 값이 적힌 조각이 앞에 있다
            bundle = rules.bundles(found, cfg)[0][0] if found else rules.Bundle(())
            if not bundle.passages:
                return [], None
            prompt = rules.write_prompt(
                chapter, section, bundle, conflicts, cfg, only=items, instead=old
            )
            return await self._write(prompt, bundle, conflicts, budget)

        async def compared(c: rules.Checked) -> tuple[rules.Checked, list[Missing]]:
            if self._compare is None:
                return c, []
            gate = asyncio.Semaphore(1)
            [done], notes = await self._compare([c], where, section, budget, gate)
            return done, notes

        def named(some: Collection[str]) -> list[str]:
            return [c.item for i in some for c in conflicts if c.id == i]

        if not paragraph.text.strip():
            made, why = await ask(blocks, named(ids))
            if made is None:
                return Again(why=why or "")
            for c in made:
                if c.kept:
                    c, notes = await compared(c)
                    filled = rules.fill(paragraph, c, self._cfg.writing)
                    return Again(filled, notes=tuple(notes))
            return Again()

        spots, left = report_swap.spots(paragraph, ids, conflicts, apart)

        async def one(spot: report_swap.Spot) -> tuple[rules.Checked | None, str, list[Missing]]:
            old = report_swap.masked(spot, conflicts)
            near = _closest(old, blocks, docs, self._cfg.writing.swap_passages)
            made, why = await ask(near, named(spot.ids), old)
            if made is None:
                return None, why or "", []
            mine = [*blocks, *won]
            for c in made:
                for sentence in c.kept:
                    if report_swap.fits(spot, sentence, mine, conflicts):
                        done, notes = await compared(report_swap.only(c, sentence))
                        return done, "", notes
            return None, "", []

        answers = await together(one(s) for s in spots)
        if why := next((why for _, why, _ in answers if why), ""):
            return Again(why=why)
        changes = {s: c for s, (c, _, _) in zip(spots, answers, strict=True) if c is not None}
        made = None
        if changes:
            made = report_swap.swap(
                paragraph, changes, self._cfg.writing, _texts(lost, docs), _texts(won, docs)
            )
        return Again(
            made,
            notes=tuple(n for _, _, notes in answers for n in notes),
            left=left or len(changes) < len(spots),
        )


Docs = Mapping[str, SourceDoc]


def placeable(spots: Mapping[str, Placed], docs: Docs, page: PageSettings) -> list[str]:
    """새 보고서에 실제로 놓을 수 있는 표·그림 — 옮기지 못한 그림은 본문에서 가리키지 않는다."""
    return [
        o
        for p in spots.values()
        for o in p.objects
        if (source := split_key(o)[0]) in docs and rules.object_block(o, docs[source], page)
    ]


def _texts(blocks: Iterable[tuple[str, str]], docs: Docs) -> list[str]:
    found = (docs[s].block(b) for s, b in blocks if s in docs)
    return [b.text for b in found if b is not None and b.text]


def _closest(
    text: str, blocks: Sequence[tuple[str, str]], docs: Docs, limit: int
) -> list[tuple[str, str]]:
    """그 문장의 근거에 가까운 조각들 — 요약문 문단은 본문 전체의 출처를 달고 있다."""

    def near(at: tuple[str, str]) -> float:
        block = docs[at[0]].block(at[1]) if at[0] in docs else None
        return report_checks.share(text, [block.text]) if block is not None else 0.0

    return sorted(blocks, key=near, reverse=True)[:limit]


def _has_children(plan: PlanChapter, n: int) -> bool:
    """아래 단계의 절이 이어지는 제목뿐인 절."""
    rest = plan.sections[n + 1 : n + 2]
    return bool(rest) and rest[0].level > plan.sections[n].level


def _unused(
    found: Sequence[rules.Passage],
    over: Sequence[rules.Passage],
    checked: Sequence[rules.Checked],
    failed: int,
) -> list[rules.Passage]:
    if failed:
        return []
    used = {(r.source, r.block) for c in checked if c.kept or c.waiting for r in c.refs}
    skip = {p.code for p in over}
    return [p for p in found if p.code not in skip and (p.source, p.block) not in used]
