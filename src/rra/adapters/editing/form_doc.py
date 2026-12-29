"""서식 값을 `content.values` 에 두는 작업 문서 ↔ 편집 화면 (ADR 0132). 지금은 연구계획서.

저장은 공용 `PUT /v1/docs/{id}` 와 같은 길이다: 그 종류의 저장 규칙(guard — REST 의
`ApiContext.guard_content`)을 지난 내용을 `ProjectManager.save_doc` 으로. 규칙 없이 저장하는 길은
없다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.adapters.editing.proposal import NOT_SAVED, SaveErrors
from rra.application.ports.editable_doc import (
    ContentGuard,
    EditBase,
    EditChange,
    EditMissing,
    EditRaced,
    EditRefused,
    EditUnsupported,
    Outside,
)
from rra.application.ports.run_store import DocNotFound
from rra.domain.models.edit_doc import (
    CellState,
    EditBlock,
    EditCell,
    EditDoc,
    EditorSettings,
)
from rra.domain.models.form import FormSpec
from rra.domain.models.project import WorkDoc, kind_label
from rra.domain.rules import edit_cells, edit_map
from rra.domain.rules import forms as form_rules
from rra.domain.rules.edit_cells import CellRules
from rra.domain.rules.project_ids import is_doc_id

VALUES = "values"


@dataclass(frozen=True)
class FormDocProfile:
    """문서 종류 하나 — 서식과, 그 종류의 저장 규칙이 정한 칸(규칙 모듈의 상수 그대로)."""

    spec: FormSpec
    rules: CellRules = CellRules()


class FormDocEditor:
    shares_working = False  # 작업 문서에는 기존 임시 저장이 없다

    def __init__(
        self,
        projects: Any,
        profiles: Mapping[str, FormDocProfile],
        settings: EditorSettings,
        *,
        errors: SaveErrors,
    ):
        self.projects, self.profiles = projects, dict(profiles)
        self.settings, self.errors = settings, errors

    def handles(self, ref: str) -> bool:
        return is_doc_id(ref)

    async def read(self, owner: str, ref: str, version: int | None = None) -> EditBase:
        try:
            doc: WorkDoc = self.projects.get_doc(owner, ref, version)
        except DocNotFound:
            raise EditMissing(ref) from None
        profile = self.profiles.get(doc.kind)
        if profile is None:
            raise EditUnsupported(doc.kind)
        return EditBase(
            doc=EditDoc(
                ref=ref,
                kind=doc.kind,
                kind_label=kind_label(doc.kind),
                title=doc.title,
                version=doc.version,
                saved_at=doc.updated_at,
                cells=self._cells(doc, profile),
            ),
            raw=doc,
        )

    def _cells(self, doc: WorkDoc, profile: FormDocProfile) -> list[EditCell]:
        values = doc.content.get(VALUES)
        values = values if isinstance(values, Mapping) else {}
        out: list[EditCell] = []
        for item in profile.spec.sections:
            state, reason = edit_cells.form_cell(item, profile.rules)
            try:
                value = form_rules.normalize_value(item, values.get(item.key))
            except form_rules.FormValueError:  # 서식과 맞지 않는 옛 값 — 덮어쓰지 않게 잠근다
                value = form_rules.empty_value(item)
                state, reason = CellState.FIXED, edit_cells.UNREADABLE
            shape = edit_cells.shape_of(item)
            out.append(
                EditCell(
                    key=item.key,
                    title=item.title,
                    group=item.group,
                    state=state,
                    reason=reason,
                    shape=shape,
                    bullet=item.bullet.strip() if shape == "lines" else "",
                    required=item.required,
                    allow=self.settings.allow(doc.kind, shape),
                    blocks=edit_map.value_blocks(item, value, doc.version),
                )
            )
        return out

    def convert(self, base: EditBase, cells: Mapping[str, Sequence[EditBlock]]) -> EditChange:
        now = base.cells()
        spec = self.profiles[base.doc.kind].spec
        known = {k: v for k, v in cells.items() if k in now and now[k].editable}
        done = edit_map.apply_to_values(
            {s.key: s for s in spec.sections}, base.doc.version, now, known
        )
        return EditChange(cells=done.cells, notices=done.notices, payload=done.values)

    def show(self, base: EditBase, change: EditChange) -> EditDoc:
        cells = [
            c.model_copy(update={"blocks": change.cells[c.key]}) if c.key in change.cells else c
            for c in base.doc.cells
        ]
        return base.doc.model_copy(update={"cells": cells})

    async def outside(self, owner: str, ref: str, base: EditBase) -> Outside | None:  # noqa: ARG002
        return None

    async def mirror(self, owner: str, ref: str, base: EditBase, change: EditChange) -> None:
        return None

    async def save(
        self,
        owner: str,
        ref: str,
        base: EditBase,
        change: EditChange,
        *,
        note: str = "",  # noqa: ARG002 — 작업 문서의 버전에는 메모 칸이 없다
        guard: ContentGuard | None = None,
    ) -> int:
        now = base.raw.content
        values = {**(now.get(VALUES) or {}), **change.payload}
        return self._store(owner, ref, base, {**now, VALUES: values}, guard)

    async def restore(
        self,
        owner: str,
        ref: str,
        base: EditBase,
        version: int,
        *,
        guard: ContentGuard | None = None,
    ) -> int:
        old = await self.read(owner, ref, version)
        return self._store(owner, ref, base, dict(old.raw.content), guard)

    def _store(
        self,
        owner: str,
        ref: str,
        base: EditBase,
        content: dict[str, Any],
        guard: ContentGuard | None,
    ) -> int:
        if guard is None:
            raise EditRefused(NOT_SAVED)  # 저장 규칙 없이 저장하지 않는다
        checked = guard(base.raw, content)
        try:
            saved = self.projects.save_doc(
                owner, ref, base_version=base.doc.version, content=checked
            )
        except self.errors.raced:
            raise EditRaced(NOT_SAVED) from None
        except self.errors.refused as exc:
            raise EditRefused(str(exc)) from None
        return saved.doc.version
