"""메모리 안의 시험용 문서 — 문단 칸 하나하나가 섹션인 작은 글. 유스케이스·포트 시험이 쓴다."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from rra.application.ports.editable_doc import (
    ContentGuard,
    EditBase,
    EditChange,
    EditClosed,
    EditMissing,
    EditRaced,
    Outside,
)
from rra.domain.models.draft import Section
from rra.domain.models.edit_doc import (
    CellState,
    EditAllow,
    EditBlock,
    EditCell,
    EditDoc,
)
from rra.domain.rules import edit_map, emphasis


class InMemoryEditableDoc:
    """번호는 `mem-…`. `fixed` 에 든 칸은 고칠 수 없고, `lock` 을 적으면 문서 전체가 잠긴다."""

    shares_working = False

    def __init__(self, *, fixed: Sequence[str] = (), bold: bool = True):
        self.fixed, self.lock = frozenset(fixed), ""
        self.allow = EditAllow(bold=bold)
        self._docs: dict[tuple[str, str], list[list[Section]]] = {}

    def add(self, owner: str, ref: str, sections: Sequence[Section]) -> None:
        """새 버전으로 넣는다 (다른 화면·AI 가 저장한 것을 흉내 낼 때도)."""
        self._docs.setdefault((owner, ref), []).append(list(sections))

    def handles(self, ref: str) -> bool:
        return ref.startswith("mem-")

    async def read(self, owner: str, ref: str, version: int | None = None) -> EditBase:
        kept = self._docs.get((owner, ref))
        number = len(kept or []) if version is None else version
        if not kept or not 1 <= number <= len(kept):
            raise EditMissing(ref)
        sections = kept[number - 1]
        shown = emphasis.shown_all(sections)
        cells = [
            EditCell(
                key=s.key,
                title=s.key,
                state=CellState.FIXED if s.key in self.fixed else CellState.EDITABLE,
                reason="고칠 수 없는 칸입니다." if s.key in self.fixed else "",
                allow=self.allow,
                blocks=edit_map.section_blocks(s, number, shown[s.key]),
            )
            for s in sections
        ]
        doc = EditDoc(
            ref=ref,
            kind="memory",
            version=number,
            editable=not self.lock,
            reason=self.lock,
            cells=cells,
        )
        return EditBase(doc=doc, raw=sections)

    def convert(self, base: EditBase, cells: Mapping[str, Sequence[EditBlock]]) -> EditChange:
        now = base.cells()
        known = {k: v for k, v in cells.items() if k in now and now[k].editable}
        done = edit_map.apply_to_sections(base.raw, base.doc.version, now, known)
        return EditChange(cells=done.cells, notices=done.notices, payload=done.sections)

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
        note: str = "",  # noqa: ARG002
        guard: ContentGuard | None = None,  # noqa: ARG002
    ) -> int:
        return self._store(owner, ref, base, change.payload)

    async def restore(
        self,
        owner: str,
        ref: str,
        base: EditBase,
        version: int,
        *,
        guard: ContentGuard | None = None,  # noqa: ARG002
    ) -> int:
        return self._store(owner, ref, base, (await self.read(owner, ref, version)).raw)

    def _store(self, owner: str, ref: str, base: EditBase, sections: list[Section]) -> int:
        if self.lock:
            raise EditClosed(self.lock)
        kept = self._docs[(owner, ref)]
        if len(kept) != base.doc.version:
            raise EditRaced(ref)
        if sections != kept[-1]:
            kept.append(list(sections))
        return len(kept)
