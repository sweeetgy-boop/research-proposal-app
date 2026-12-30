"""제안서 ↔ 편집 화면 (ADR 0132). 저장은 `RunManager` 의 기존 길만 부른다:
자동 저장 = `save_working`(④ 와 같은 임시 저장), [저장] = `apply_edits`, 되돌리기 = `revert`.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.application.ports.editable_doc import (
    ContentGuard,
    EditBase,
    EditChange,
    EditClosed,
    EditMissing,
    EditRaced,
    EditRefused,
    Outside,
)
from rra.application.ports.run_store import RunNotFound
from rra.domain.models.draft import Section
from rra.domain.models.edit_doc import (
    CellState,
    EditBlock,
    EditCell,
    EditDoc,
    EditFigure,
    EditNotice,
    EditorSettings,
    EditParagraph,
)
from rra.domain.models.form import FormSpec
from rra.domain.models.project import DocKind, kind_label
from rra.domain.models.review import DraftVersion, EditRequest, SectionReplace
from rra.domain.models.run import is_valid_run_id
from rra.domain.models.selection import Confirmation, StrategyCatalog
from rra.domain.rules import edit_cells, edit_map, emphasis, photos, proposal_values
from rra.domain.rules.versions import split_sentences
from rra.domain.rules.working_copy import same_texts

KIND = DocKind.PROPOSAL.value
AI_ORIGINS = frozenset({"local", "argon", "regenerate", "final_review"})
FIGURES_DRAWING = EditNotice(
    code="figures_drawing",
    message="그림을 그리고 있습니다. 글은 고칠 수 있고, 그림은 다 그리면 붙습니다.",
)
NOT_SAVED = "저장하지 못했습니다. 새로 불러온 뒤 다시 저장해 주십시오."


@dataclass(frozen=True)
class SaveErrors:
    """관리자가 내는 예외 종류 — 조립이 넘긴다."""

    raced: tuple[type[Exception], ...]  # 그 사이 다른 버전이 생김
    closed: tuple[type[Exception], ...]  # 고칠 수 없는 상태
    refused: tuple[type[Exception], ...]  # 그 밖의 거절


@dataclass(frozen=True)
class _Raw:
    version: DraftVersion | None
    sections: list[Section]
    values: dict[str, Any]  # 초안 글이 아닌 칸의 값
    remarks: str


class ProposalEditor:
    shares_working = True

    def __init__(
        self,
        runs: Any,
        spec: FormSpec,
        settings: EditorSettings,
        *,
        body: Collection[str],
        chosen: Mapping[str, str],
        strategy: StrategyCatalog,
        confirmation: Callable[[str, str], Confirmation | None],
        errors: SaveErrors,
        bullet: str = "",
    ):
        """bullet = 문단 앞 머리표(slots.yaml paragraph_bullet),
        body = 초안 문장이 들어가는 칸(slots.yaml text),
        chosen = {글 칸: 전략 이름의 종류(direction·task)} (slots.yaml choice.strategy_alignment),
        confirmation =
        (소유자, 제안서) → 확정한 선택값."""
        self.runs, self.spec, self.settings = runs, spec, settings
        self.body, self.chosen, self.errors = frozenset(body), dict(chosen), errors
        self.strategy, self.confirmation = strategy, confirmation
        self.bullet = bullet.strip()

    def handles(self, ref: str) -> bool:
        return is_valid_run_id(ref)

    # ── 읽기 ─────────────────────────────────────────────
    async def read(self, owner: str, ref: str, version: int | None = None) -> EditBase:
        try:
            state = await self.runs.status(owner, ref)
        except RunNotFound:
            raise EditMissing(ref) from None
        number = state.draft_version if version is None else version
        found: DraftVersion | None = None
        if number >= 1:
            try:
                found = await self.runs.get_version(owner, ref, number)
            except self.errors.refused:
                raise EditMissing(ref) from None
        elif version is not None:
            raise EditMissing(ref)
        request = await self.runs.load_request(owner, ref)
        confirmation = self.confirmation(owner, ref)
        sections = list(found.sections) if found else []
        values, _ = proposal_values.read_draft(
            self.spec, sections, request=request, confirmation=confirmation
        )
        picked = confirmation.choices.get("strategy_alignment", []) if confirmation else []
        values |= self._strategy_names(picked)
        raw = _Raw(version=found, sections=sections, values=values, remarks=request.remarks or "")
        lock = edit_cells.proposal_lock(state.status, number, legacy=self.runs.is_legacy(state))
        doc = EditDoc(
            ref=ref,
            kind=KIND,
            kind_label=kind_label(KIND),
            title=self.runs.run_title(state),
            version=number,
            saved_at=(found.created_at or "") if found else "",
            editable=not lock,
            reason=lock,
            notices=[FIGURES_DRAWING] if state.figures_status in ("pending", "drawing") else [],
            cells=self._cells(raw, number, sections, {}),
        )
        by = "unknown" if found is None else "ai" if found.origin in AI_ORIGINS else "person"
        return EditBase(doc=doc, raw=raw, by=by)

    def _strategy_names(self, picked: Sequence[str]) -> dict[str, str]:
        """확정한 전략과제 id → 전략방향·전략과제 이름 (한글 파일에 들어가는 것과 같은 이음)."""
        directions: list[str] = []
        tasks: list[str] = []
        for task_id in picked:
            direction = self.strategy.direction_of(task_id)
            if direction is None:
                continue
            if direction.name not in directions:
                directions.append(direction.name)
            tasks += [t.name for t in direction.tasks if t.id == task_id]
        names = {"direction": directions, "task": tasks}
        return {key: ", ".join(names[part]) for key, part in self.chosen.items()}

    def _cells(
        self,
        raw: _Raw,
        version: int,
        sections: Sequence[Section],
        edited: Mapping[str, list[EditBlock]],
    ) -> list[EditCell]:
        """서식 항목 순서의 칸. sections = 그림·사진 자리를 정할 지금 글(고친 칸을 얹은 것)."""
        by_key = {s.key: s for s in raw.sections}
        shown = emphasis.shown_all(raw.sections)
        out: list[EditCell] = []
        for item in self.spec.sections:
            state, reason = edit_cells.proposal_cell(
                item,
                body=self.body,
                personal=proposal_values.PERSONAL_KEYS,
                chosen=self.chosen,
            )
            shape = edit_cells.shape_of(item)
            if item.key in self.body:
                if item.key not in by_key:
                    state, reason = CellState.FIXED, edit_cells.NOT_WRITTEN
                blocks = list(
                    edited[item.key]
                    if item.key in edited
                    else edit_map.section_blocks(
                        by_key.get(item.key),
                        version,
                        shown.get(item.key, []),
                        line=shape == "line",
                    )
                )
                blocks = self._with_pictures(raw, item.key, blocks, sections)
            else:
                blocks = edit_map.value_blocks(item, raw.values.get(item.key), version)
            out.append(
                EditCell(
                    key=item.key,
                    title=item.title,
                    group=item.group,
                    state=state,
                    reason=reason,
                    shape=shape,
                    bullet=self.bullet if shape == "lines" else "",
                    required=item.required,
                    allow=self.settings.allow(KIND, shape),
                    blocks=blocks,
                )
            )
        return out

    def _with_pictures(
        self, raw: _Raw, key: str, blocks: list[EditBlock], sections: Sequence[Section]
    ) -> list[EditBlock]:
        """그림은 항목 끝, 사진은 묶음이 가리키는 문단 뒤, 제안자 특이사항은 맨 뒤 — 한글 파일과
        같은 자리."""
        version = raw.version
        if version is not None:
            groups = photos.carry_positions(raw.sections, sections, photos.resolve(version.photos))
            texts = len(blocks)
            mine = [g for g in groups if g.section == key]
            placed = [(texts if g.after is None else min(g.after, texts), g) for g in mine]
            for at, group in sorted(placed, key=lambda x: x[0], reverse=True):
                blocks.insert(
                    at,
                    EditFigure(
                        id=f"p:{group.id}",
                        source="photo",
                        caption=group.caption,
                        figure_id=group.id,
                    ),
                )
            blocks += [
                EditFigure(id=f"g:{f.id}", caption=f.caption, figure_id=f.id)
                for f in sorted(version.figures, key=lambda f: f.id)
                if f.section == key and f.included and f.image_sha
            ]
        if key == "overlap_review":
            blocks += [
                EditParagraph(id=f"r:{i}", runs=edit_map.runs_of(line.strip()), locked=True)
                for i, line in enumerate(raw.remarks.splitlines())
                if line.strip()
            ]
        return blocks

    # ── 바꾸기 ────────────────────────────────────────────
    def convert(self, base: EditBase, cells: Mapping[str, Sequence[EditBlock]]) -> EditChange:
        now = base.cells()
        known = {k: v for k, v in cells.items() if k in now and now[k].editable}
        done = edit_map.apply_to_sections(base.raw.sections, base.doc.version, now, known)
        return EditChange(cells=done.cells, notices=done.notices, payload=done.sections)

    def show(self, base: EditBase, change: EditChange) -> EditDoc:
        cells = self._cells(base.raw, base.doc.version, change.payload, change.cells)
        return base.doc.model_copy(update={"cells": cells})

    # ── 임시 저장 (④ 화면과 함께 쓴다) ──────────────────────
    async def outside(self, owner: str, ref: str, base: EditBase) -> Outside | None:
        data = await self.runs.load_working(owner, ref)
        if not data:
            return None
        now, base = base, await self._written_on(owner, ref, data, base)
        cells = base.cells()
        theirs: dict[str, list[EditBlock]] = {}
        for entry in data.get("sections") or []:
            if not isinstance(entry, dict):
                continue
            cell = cells.get(str(entry.get("section") or entry.get("key") or ""))
            if cell is None or not cell.editable:
                continue
            texts = entry.get("texts") or split_sentences(str(entry.get("text") or ""))
            theirs[cell.key] = edit_map.blocks_from_texts(cell, texts)
        return Outside(
            cells=self.convert(base, theirs).cells,
            saved_at=data.get("saved_at") or "",
            late_from=0 if base is now else base.doc.version,
        )

    async def _written_on(
        self, owner: str, ref: str, data: Mapping[str, Any], now: EditBase
    ) -> EditBase:
        """그 임시 저장을 쓰기 시작한 버전. 적혀 있지 않거나 없거나 글이 지금과 같으면 지금 버전."""
        number = data.get("base_version")
        if not number or number == now.doc.version:
            return now
        try:
            old = await self.read(owner, ref, number)
        except EditMissing:
            return now
        return now if same_texts(old.raw.sections, now.raw.sections) else old

    async def mirror(self, owner: str, ref: str, base: EditBase, change: EditChange) -> None:
        if not change.cells:
            await self.runs.discard_working(owner, ref)
            return
        by_key = {s.key: s for s in change.payload}
        data = {
            "sections": [
                {"section": key, "texts": [s.text for s in by_key[key].sentences]}
                for key in change.cells
            ],
            "note": "",
            "base_version": base.doc.version,
        }
        try:
            await self.runs.save_working(owner, ref, data, marks_changed=True)
        except self.errors.closed:
            raise EditClosed(edit_cells.LOCK_NO_DRAFT) from None

    # ── 버전 ─────────────────────────────────────────────
    async def save(
        self,
        owner: str,
        ref: str,
        base: EditBase,
        change: EditChange,
        *,
        note: str = "",
        guard: ContentGuard | None = None,  # noqa: ARG002 — 제안서의 규칙은 apply_edits 안에 있다
    ) -> int:
        by_key = {s.key: s for s in change.payload}
        edits = EditRequest(
            sections=[
                SectionReplace(section=key, sentences=by_key[key].sentences) for key in change.cells
            ],
            note=note,
            base_version=base.doc.version,
        )
        return await self._stored(self.runs.apply_edits(owner, ref, edits))

    async def restore(
        self,
        owner: str,
        ref: str,
        base: EditBase,
        version: int,
        *,
        guard: ContentGuard | None = None,  # noqa: ARG002
    ) -> int:
        await self.read(owner, ref, version)  # 없는 버전이면 EditMissing
        if version == base.doc.version:
            return version
        return await self._stored(self.runs.revert(owner, ref, version))

    async def _stored(self, saving: Any) -> int:
        try:
            return (await saving).version
        except self.errors.raced:
            raise EditRaced(NOT_SAVED) from None
        except self.errors.refused:
            raise EditRefused(NOT_SAVED) from None
