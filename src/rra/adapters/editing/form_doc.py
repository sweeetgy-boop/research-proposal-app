"""작업 문서 ↔ 편집 화면 (ADR 0132·0136). 문서 종류마다 어댑터를 두지 않는다 — 조립이 넘긴 **칸 표**
(`rules/edit_tables`: 문서 → `Layout`)대로 읽고 되돌린다.

저장은 공용 `PUT /v1/docs/{id}` 와 같은 길이다: 그 종류의 저장 규칙(guard — REST 가 넘긴다)을 지난
내용을 `ProjectManager.save_doc` 으로. 제 저장 길이 있는 종류(`owned` — 연구보고서)는 규칙을 지난
내용을 그 길로 넘긴다. 규칙 없이 저장하는 길은 없고, 규칙이 글을 바꿔 버리면
저장하지 않는다(화면의 글 = 저장된 글).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

from rra.adapters.editing.proposal import NOT_SAVED, SaveErrors
from rra.application.ports.editable_doc import (
    ContentGuard,
    EditBase,
    EditChange,
    EditClosed,
    EditMissing,
    EditRaced,
    EditRefused,
    EditUnsupported,
    Outside,
    OwnSavePort,
)
from rra.application.ports.run_store import DocNotFound
from rra.domain.models.edit_doc import (
    EditBlock,
    EditCell,
    EditDoc,
    EditNotice,
    EditorSettings,
)
from rra.domain.models.project import WorkDoc, kind_label
from rra.domain.rules import edit_cells, edit_map, edit_slots
from rra.domain.rules.edit_slots import Layout
from rra.domain.rules.project_ids import is_doc_id

ALTERED = "저장하면 글이 달라져 저장하지 않았습니다 — {what} {hint}"
ALTERED_HINT = "글을 고친 뒤 다시 저장해 주십시오."
NOT_RESTORED = (
    "이 버전으로 되돌리면 글이 달라져 되돌리지 않았습니다 — {what} "
    "이전 버전을 열어 필요한 글을 옮겨 주십시오."
)
OTHER_DRAFT = (
    "그 뒤에 문서를 다시 만들어 이 버전으로 되돌릴 수 없습니다. "
    "이전 버전을 열어 필요한 글을 옮겨 주십시오."
)


class FormDocEditor:
    shares_working = False  # 작업 문서에는 기존 임시 저장이 없다

    def __init__(
        self,
        projects: Any,
        profiles: Mapping[str, Callable[[WorkDoc], Layout]],
        settings: EditorSettings,
        *,
        errors: SaveErrors,
        owned: Mapping[str, OwnSavePort | None] | None = None,
    ):
        self.projects, self.profiles = projects, dict(profiles)
        self.settings, self.errors = settings, errors
        self.owned = {} if owned is None else owned  # 나중에 이어지므로 베끼지 않는다

    def handles(self, ref: str) -> bool:
        return is_doc_id(ref)

    async def read(self, owner: str, ref: str, version: int | None = None) -> EditBase:
        try:
            doc: WorkDoc = self.projects.get_doc(owner, ref, version)
        except DocNotFound:
            raise EditMissing(ref) from None
        if doc.kind not in self.profiles:
            raise EditUnsupported(doc.kind)
        own = self._own(doc.kind)
        layout = self.profiles[doc.kind](doc)
        reason = "" if layout.readable else edit_cells.UNREADABLE_DOC
        if own is not None and version is None and not reason:
            reason = own.closed(owner, ref)
        return EditBase(
            doc=EditDoc(
                ref=ref,
                kind=doc.kind,
                kind_label=kind_label(doc.kind),
                title=doc.title,
                version=doc.version,
                saved_at=doc.updated_at,
                editable=not reason,
                reason=reason,
                notices=[EditNotice(code="layout_note", message=m) for m in layout.notices],
                cells=self._cells(doc, layout),
            ),
            raw=doc,
        )

    def _own(self, kind: str) -> OwnSavePort | None:
        """그 종류의 저장 길 — 공용 길로 저장하는 종류면 None. 기능이 꺼져 있으면 열지 않는다."""
        if kind not in self.owned:
            return None
        found = self.owned[kind]
        if found is None:
            raise EditUnsupported(kind)
        return found

    def _cells(self, doc: WorkDoc, layout: Layout | None = None) -> list[EditCell]:
        return edit_slots.cells(
            layout or self.profiles[doc.kind](doc),
            doc.version,
            lambda shape: self.settings.allow(doc.kind, shape),
        )

    def convert(self, base: EditBase, cells: Mapping[str, Sequence[EditBlock]]) -> EditChange:
        layout = self.profiles[base.doc.kind](base.raw)
        own = self.owned.get(base.doc.kind)
        earlier = own.earlier(base.raw) if own is not None else None
        done = edit_slots.apply(layout, base.doc.version, base.cells(), cells, earlier)
        return EditChange(cells=done.cells, notices=done.notices, payload=done.content)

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
        try:
            checked = self._checked(base.raw, change.payload, guard)
        except EditRefused as exc:
            layout = self.profiles[base.doc.kind](base.raw)
            more = edit_slots.advice(layout, change.cells, str(exc))
            raise EditRefused(f"{exc} {more}".rstrip()) from None
        altered = self._differs(self.show(base, change).cells, base.raw, checked)
        if altered:
            slots = self.profiles[base.doc.kind](base.raw).slots
            keys = {c.key for c, _ in altered}
            hints = [s.hint for s in slots if s.hint and s.key in keys]
            hint = hints[0] if hints else ALTERED_HINT
            raise EditRefused(ALTERED.format(what=edit_slots.altered(altered), hint=hint))
        return self._store(owner, ref, base, checked)

    async def restore(
        self,
        owner: str,
        ref: str,
        base: EditBase,
        version: int,
        *,
        guard: ContentGuard | None = None,
    ) -> int:
        """이전 버전의 글로 새 버전. 저장 규칙이 근거를 그 버전 안에서 찾는 문서(출처 번호·원래 글)
        는 그 버전의 글을 바탕으로 규칙을 지난다 — 지금 버전의 번호로 읽으면 다른 출처가 붙는다.
        제 저장 길이 있는 종류는 되돌리기도 그 길이 한다."""
        own = self._own(base.doc.kind)
        if own is not None:
            return await self._restore_own(own, owner, ref, base, version)
        old = await self.read(owner, ref, version)
        layout = self.profiles[base.doc.kind](old.raw)
        was, now = old.raw.content, base.raw.content
        if not old.doc.editable or any(was.get(k) != now.get(k) for k in layout.same):
            raise EditRefused(OTHER_DRAFT)
        was = edit_slots.filled(layout)
        content, judged = was, base.raw
        if layout.carry is not None:
            content = {**now, **{k: was[k] for k in layout.carry if k in was}}
        if layout.own_ground:
            judged = base.raw.model_copy(update={"content": content})
        checked = self._checked(judged, content, guard)
        lost = self._differs(old.doc.cells, base.raw, checked)
        if lost:
            raise EditRefused(NOT_RESTORED.format(what=edit_slots.altered(lost)))
        return self._store(owner, ref, base, checked)

    def _checked(
        self, doc: WorkDoc, content: dict[str, Any], guard: ContentGuard | None
    ) -> dict[str, Any]:
        if guard is None:
            raise EditRefused(NOT_SAVED)  # 저장 규칙 없이 저장하지 않는다
        return guard(doc, content)

    def _differs(
        self, wanted: Sequence[EditCell], doc: WorkDoc, content: dict[str, Any]
    ) -> list[tuple[EditCell, EditCell]]:
        """저장 규칙을 지난 뒤 글이 달라지는 고칠 수 있는 칸 — (쓴 칸, 저장될 칸)."""
        after = self._cells(doc.model_copy(update={"content": content}))
        gone = edit_map.changed_cells(after, wanted)
        made = {c.key: c for c in after}
        empty: dict[str, Any] = {"blocks": []}
        return [(c, made.get(c.key) or c.model_copy(update=empty)) for c in wanted if c.key in gone]

    def _store(self, owner: str, ref: str, base: EditBase, checked: dict[str, Any]) -> int:
        own, now = self._own(base.doc.kind), base.doc.version
        with self._told():
            if own is None:
                saved = self.projects.save_doc(owner, ref, base_version=now, content=checked)
                return saved.doc.version
            if reason := own.closed(owner, ref):  # 읽은 뒤에 쓰기를 시작했다
                raise EditClosed(reason)
            return own.save(owner, ref, base_version=now, content=checked).version

    async def _restore_own(
        self, own: OwnSavePort, owner: str, ref: str, base: EditBase, version: int
    ) -> int:
        await self.read(owner, ref, version)  # 없는 버전이면 EditMissing
        if reason := own.closed(owner, ref):
            raise EditClosed(reason)
        with self._told():
            saved = await own.restore(owner, ref, base_version=base.doc.version, version=version)
        return saved.version

    @contextmanager
    def _told(self) -> Iterator[None]:
        """저장하는 쪽의 예외 → 편집 화면의 것."""
        try:
            yield
        except self.errors.raced:
            raise EditRaced(NOT_SAVED) from None
        except self.errors.closed as exc:
            raise EditClosed(str(exc)) from None
        except self.errors.refused as exc:
            raise EditRefused(str(exc)) from None
