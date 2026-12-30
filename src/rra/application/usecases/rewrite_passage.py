"""고른 문단을 AI 로 고치기 (ADR 0134) — 후보와 차이만 돌려준다. **아무것도 저장하지 않는다.**

순서: 문서를 읽고 고칠 수 있는 칸인지 본다 → 화면의 글(아직 저장하지 않은 글)과 그 칸의 글·이어진
근거 자료를 모은다 → AI → 검사와 차이(`rules/edit_rewrite`) → 원래 글과 견주는 AI
(`SentenceComparePort`, 의심만 지운다). 길이·문단 수가 맞지 않으면 한 번만 다시 시키고 문단마다
나은 답을 고른다. 권한(자기 문서)은 부르는 쪽(REST)이 먼저 본다.

번호: 고친 글은 화면에만 놓이므로 자동 저장 번호(`base_rev`)가 달라도 거절하지 않는다 — 적용한 글이
저장될 때 충돌을 본다. 버전이 다르면 그 칸의 글이 같을 때만 받는다(문단 번호로 근거를 찾아야 한다).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.application.ports.edit_ai import (
    EditAiPort,
    EditMemoReaderPort,
    EditReaderPort,
    Ground,
    GroundsPort,
)
from rra.application.ports.editable_doc import (
    EditBase,
    EditClosed,
    EditConflict,
    EditMissing,
)
from rra.application.ports.sentence_compare import SentenceComparePort
from rra.domain.models.edit_doc import (
    CellState,
    EditBlock,
    EditCell,
    EditParagraph,
    RewriteAction,
    RewriteSettings,
)
from rra.domain.models.edit_rewrite import PassageChange, RewriteResult
from rra.domain.rules import edit_asks, edit_compare, edit_conflict, edit_map
from rra.domain.rules import edit_rewrite as rules
from rra.domain.rules.edit_map import CellNotEditable, CellRejected
from rra.domain.rules.llm_output import parse_object
from rra.domain.rules.planned_lines import drop_planned, is_planned

logger = logging.getLogger("rra.editor.rewrite")

AI_FAILED = "AI 의 답을 받지 못했습니다. 원래 글은 그대로입니다. 잠시 뒤 다시 해 주십시오."
UNKNOWN = "이 문서는 어느 글이 사내 자료에서 왔는지 알 수 없어 AI 로 보내지 않습니다."
PRIVATE = "사내 자료가 근거인 문단이라 AI 로 보내지 않습니다."
RETRY = "[다시 — 직전 답이 아래에 어긋났음] 같은 규칙으로 처음부터 다시 쓰십시오."


@dataclass(frozen=True)
class RewriteRequestIn:
    base_version: int
    base_rev: int
    cell: str
    blocks: Sequence[EditParagraph]
    action: str
    instruction: str = ""


class RewritePassage:
    def __init__(
        self,
        docs: Sequence[EditReaderPort],
        memos: EditMemoReaderPort,
        grounds: Sequence[GroundsPort],
        *,
        ask: EditAiPort,
        system: str,
        settings: RewriteSettings,
        mark: Callable[[], str],
        send_internal: bool = True,
        compare: SentenceComparePort | None = None,
    ):
        """mark = 새 문단 번호에 넣을 임의의 짧은 글(영문·숫자). send_internal 이 꺼져 있으면 사내
        자료를 인용한 문단은 AI 에게 보내지 않는다. 글의 출처를 알려 줄 `GroundsPort` 가 없는
        문서(연구계획서)는 어느 글이 사내에서 왔는지 가릴 수 없으므로 통째로 보내지 않는다.
        compare 가 없으면 규칙이 찾은 것을 모두 보인다."""
        self.docs, self.memos, self.sources = list(docs), memos, list(grounds)
        self.ask, self.system, self.settings = ask, system, settings
        self.mark, self.send_internal, self.compare = mark, send_internal, compare

    def options(self) -> dict[str, Any]:
        """화면의 단추와 상한."""
        cfg = self.settings
        return {
            "actions": [
                {
                    "key": key,
                    "label": a.label,
                    "description": a.description,
                    "instruction": a.instruction,
                }
                for key, a in cfg.actions.items()
            ],
            "max_paragraphs": cfg.max_paragraphs,
            "max_chars": cfg.max_chars,
            "max_instruction_chars": cfg.max_instruction_chars,
        }

    async def rewrite(self, owner: str, ref: str, req: RewriteRequestIn) -> RewriteResult:
        action, instruction = self._action(req)
        port = next((d for d in self.docs if d.handles(ref)), None)
        if port is None:
            raise EditMissing(ref)
        base = await port.read(owner, ref)
        if not base.doc.editable:
            raise EditClosed(base.doc.reason)
        cells = self._cells(port, base, owner, ref)
        cell = self._cell(cells, req)
        self._check_blocks(cell, req.blocks)
        ids = await self._ids(port, owner, ref, base, req)
        origin = next((g for g in self.sources if g.handles(ref)), None)
        found_grounds = await origin.grounds(owner, ref, base) if origin is not None else None
        if found_grounds is None and not self.send_internal:
            return RewriteResult(cell=cell.key, action=req.action, message=UNKNOWN)
        cited = found_grounds or {}

        def grounds_of(block: EditParagraph) -> list[Ground]:
            # 번호와 나뉘기 전 문단에 모두 근거가 있으면 둘 다 — 하나만 보면 사내 근거를 놓친다
            keys = dict.fromkeys(ids.get(x, x) for x in (block.id, block.split_from or ""))
            return list(dict.fromkeys(g for k in keys for g in cited.get(k, [])))

        def private(block: EditParagraph) -> bool:
            return not self.send_internal and any(g.internal for g in grounds_of(block))

        if any(private(b) for b in req.blocks):
            return RewriteResult(cell=cell.key, action=req.action, message=PRIVATE)
        sources = [
            rules.Source(
                id=b.id,
                text=rules.flat(edit_map.plain(b.runs)),
                split_from=b.split_from,
                bold=tuple(t.strip() for t, bold in edit_map.merged_runs(b.runs) if bold),
                # AI 에게 보내는 만큼만 — 보지 못한 글을 근거로 삼을 수는 없다
                grounds=tuple(g.text[: self.settings.ground_chars] for g in grounds_of(b)),
            )
            for b in req.blocks
        ]
        picked = {ids.get(b.id, b.id) for b in req.blocks}
        others = [b for b in _texts(cell) if b.id not in picked]
        cell_texts = _plain(b for b in others if not private(b))
        room = max(cell.allow.max_blocks - len(others), len(sources))
        prompt = rules.build_prompt(
            sources,
            title=cell.title,
            action=action,
            allow=cell.allow,
            room=room,
            max_pieces=self.settings.max_pieces,
            cell_texts=cell_texts,
            context=self._context(cells, cell, private),
            ground_chars=self.settings.ground_chars,
            instruction=instruction,
        )
        mark = self.mark()
        given = edit_asks.facts(instruction)  # "200자로" 는 글의 모양이지 쓸 수 있는 수가 아니다

        def assess(answer: Mapping[int, Sequence[str]]) -> rules.Assessed:
            return rules.assess(
                answer,
                sources,
                req.blocks,
                allow=cell.allow,
                action=action,
                room=room,
                max_pieces=self.settings.max_pieces,
                mark=mark,
                cell_texts=cell_texts,
                instruction=given,
            )

        answer = await self._answer(prompt, len(sources))
        if answer is None:
            return RewriteResult(
                cell=cell.key, action=req.action, status="failed", message=AI_FAILED
            )
        found = await asyncio.to_thread(assess, answer)  # 글이 길면 셈이 길다 — 서버를 막지 않는다
        if found.retry:
            again = await self._answer("\n".join([prompt, RETRY, *found.retry]), len(sources))
            if again is not None:
                second = await asyncio.to_thread(assess, again)
                found = rules.better(found, second, room)  # 문단마다 나은 쪽
        near = [rules.calm(t) for t in cell_texts]
        asked = await asyncio.to_thread(edit_compare.questions, found, sources, near)
        answers = None
        if self.compare is not None and asked:
            answers = await self.compare.compare([q.item for q in asked])
        edit_compare.settle(found, asked, answers, sources, near)
        status, message = rules.summary(found.changes)
        notes = self._notes(instruction, sources, found.changes, cell_texts)
        dropped = [d.reason for c in found.changes for d in c.dropped]
        logger.info(  # 글은 남기지 않는다
            "editor.rewrite action=%s status=%s paragraphs=%d dropped=%d reasons=%s"
            " asked=%d answered=%s",
            req.action,
            status,
            len(sources),
            len(dropped),
            ",".join(sorted(set(dropped))) or "-",
            len(asked),
            "-" if answers is None else len(answers),
        )
        return RewriteResult(
            cell=cell.key,
            action=req.action,
            status=status,
            message=message,
            notes=notes,
            changes=found.changes,
        )

    @staticmethod
    def _notes(
        ask: str,
        sources: Sequence[rules.Source],
        changes: Sequence[PassageChange],
        cell_texts: Sequence[str],
    ) -> list[str]:
        """직접 적은 요청 가운데 따르지 않은 것과 부탁한 길이와의 차이."""
        if not ask:
            return []
        before = " ".join(s.text for s in sources)
        after = " ".join(edit_map.plain(b.runs) for c in changes for b in c.blocks)
        known = [*cell_texts, *(g for s in sources for g in s.grounds)]
        out = edit_asks.unfollowed(ask, before, after, known)
        length = edit_asks.length_note(ask, before, after)
        return [*out, length] if length else out

    # ── 요청 확인 ─────────────────────────────────────────
    def _action(self, req: RewriteRequestIn) -> tuple[RewriteAction, str]:
        action = self.settings.actions.get(req.action)
        if action is None:
            raise CellRejected("고치는 방식을 다시 골라 주십시오.")
        text = rules.flat(req.instruction)
        if not action.instruction:
            return action, ""
        if not text:
            raise CellRejected("어떻게 고칠지 적어 주십시오.")
        if len(text) > self.settings.max_instruction_chars:
            raise CellRejected(
                f"고칠 방법은 {self.settings.max_instruction_chars}자까지 적을 수 있습니다."
            )
        return action, text

    @staticmethod
    def _cell(cells: Sequence[EditCell], req: RewriteRequestIn) -> EditCell:
        cell = next((c for c in cells if c.key == req.cell), None)
        if cell is None:
            raise CellRejected("이 문서에 없는 칸입니다. 새로 불러온 뒤 다시 해 주십시오.")
        if not cell.editable:
            raise CellNotEditable(f"{cell.title}: {cell.reason}")
        if cell.shape not in ("line", "lines"):
            raise CellRejected(f"{cell.title}: 글 칸의 문단만 AI 로 고칠 수 있습니다.")
        if not cell.allow.ai:
            raise CellRejected(f"{cell.title}: AI 로 고치지 않는 칸입니다. 직접 고쳐 주십시오.")
        return cell

    def _check_blocks(self, cell: EditCell, blocks: Sequence[EditParagraph]) -> None:
        cfg = self.settings
        texts = [edit_map.plain(b.runs).strip() for b in blocks]
        if not blocks or not all(texts):
            raise CellRejected("고칠 글이 있는 문단을 골라 주십시오.")
        if len(blocks) > cfg.max_paragraphs:
            raise CellRejected(f"한 번에 {cfg.max_paragraphs}개 문단까지 고를 수 있습니다.")
        if sum(map(len, texts)) > cfg.max_chars:
            raise CellRejected(f"고른 글이 너무 깁니다. 한 번에 {cfg.max_chars}자까지입니다.")
        if len({b.id for b in blocks}) != len(blocks):
            raise CellRejected("같은 문단을 두 번 보냈습니다. 새로 불러온 뒤 다시 해 주십시오.")
        locked = {b.id for b in cell.blocks if isinstance(b, EditParagraph) and b.locked}
        if any(b.id in locked for b in blocks):
            raise CellNotEditable(f"{cell.title}: 앱이 붙이는 글이라 고칠 수 없습니다.")
        if any(is_planned(t) for t in texts):
            raise CellNotEditable(f"{cell.title}: {rules.NOTICE_MESSAGES['planned_line']}")

    # ── 읽기 ──────────────────────────────────────────────
    def _cells(self, port: EditReaderPort, base: EditBase, owner: str, ref: str) -> list[EditCell]:
        """지금 버전에 자동 저장해 둔 글을 얹은 칸. 얹을 수 없으면 저장된 버전 그대로."""
        memo = self.memos.peek(owner, ref)
        if memo.base_version != base.doc.version or not memo.cells:
            return base.doc.cells
        try:
            return port.show(base, port.convert(base, memo.cells)).cells
        except CellRejected:
            return base.doc.cells

    async def _ids(
        self,
        port: EditReaderPort,
        owner: str,
        ref: str,
        base: EditBase,
        req: RewriteRequestIn,
    ) -> dict[str, str]:
        """화면이 쥔 문단 번호 → 지금 버전의 번호. 그 칸의 글이 달라졌으면 충돌."""
        now = base.doc.version
        if req.base_version == now:
            return {}
        try:
            old = (await port.read(owner, ref, req.base_version)).doc.cells
        except EditMissing:
            old = []
        changed = edit_map.changed_cells(old, base.doc.cells)
        if req.cell in changed:
            raise EditConflict(
                "version",
                version=now,
                rev=self.memos.peek(owner, ref).rev,
                base_version=req.base_version,
                saved_at=base.doc.saved_at,
                by=base.by,
                cells=[(c.key, c.title) for c in base.doc.cells if c.key in changed],
            )
        return edit_conflict.moved_ids(base.doc.cells, req.base_version, now)

    def _context(
        self,
        cells: Sequence[EditCell],
        mine: EditCell,
        private: Callable[[EditParagraph], bool],
    ) -> list[tuple[str, str]]:
        """다른 글 칸의 앞부분 — 표·서명·성명 칸과 AI 에 맡기지 않는 칸은 보내지 않는다."""
        rest = [
            (c.title, "\n".join(texts))
            for c in cells
            if c.key != mine.key
            and c.shape in ("line", "lines")
            and c.state is not CellState.SIGNATURE
            and c.allow.ai
            and (texts := _plain(b for b in _texts(c) if not private(b)))
        ]
        if not rest or not self.settings.context_chars:
            return []
        share = max(self.settings.context_chars // len(rest), 1)
        return [(title, text[:share]) for title, text in rest]

    # ── AI ────────────────────────────────────────────────
    async def _answer(self, prompt: str, count: int) -> dict[int, list[str]] | None:
        def check(raw: str) -> tuple[Any, str | None]:
            found = rules.parse(parse_object(raw), count)
            return (found, None) if found is not None else (None, "invalid")

        try:
            res = await self.ask.ask(
                prompt, system=self.system, check=check, max_tokens=self.settings.max_tokens
            )
        except Exception as exc:  # noqa: BLE001 — AI 실패는 안내로 돌려준다(글은 남기지 않는다)
            logger.warning("editor.rewrite_failed error=%s", type(exc).__name__)
            return None
        return res.value


def _texts(cell: EditCell) -> list[EditParagraph]:
    """칸의 글 문단 — 앱이 덧붙인 글은 뺀다."""
    return [b for b in _paragraphs(cell.blocks) if not b.locked]


def _paragraphs(blocks: Sequence[EditBlock]) -> list[EditParagraph]:
    return [b for b in blocks if isinstance(b, EditParagraph)]


def _plain(blocks: Any) -> list[str]:
    """문단들의 글. 앱이 넣은 예상 성과(안) 줄은 사실의 근거가 아니라서 뺀다(ADR 0123)."""
    texts = [str(drop_planned(edit_map.plain(b.runs))).strip() for b in blocks]
    return [t for t in texts if t]
