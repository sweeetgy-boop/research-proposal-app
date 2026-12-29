"""편집 화면 유스케이스 (ADR 0132) — 열기 · 자동 저장 · [저장] · 버리기 · 되돌리기.

문서 종류를 모른다: 읽기·바꾸기·저장은 `EditableDocPort` 구현이 기존 저장 길로 하고, 여기서는
순서만 정한다. 번호·충돌 판정은 `rules/edit_conflict`, 칸 판정은 `rules/edit_map`. 권한(자기 문서)은
부르는 쪽(REST)이 먼저 본다.

한 문서에 대한 요청은 차례로 처리한다(`_turn`) — 견주기와 쓰기 사이에 다른 자동 저장이 끼어들지
않게.

기록과 문서는 다른 파일이라 한쪽만 써질 수 있다. 그래서 **기록을 먼저 쓴다**: 문서 쪽이 실패하면
기록을 되돌리고(`_with_memo`), 버전은 저장됐는데 마지막 기록이 안 써졌으면 다음 요청이 "그 버전이
곧 이 기록의 글"임을 알아보고 잇는다(`_absorbed`) — 자기 저장과 부딪히지 않는다.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from weakref import WeakValueDictionary

from rra.application.ports.editable_doc import (
    ContentGuard,
    EditableDocPort,
    EditBase,
    EditChange,
    EditClosed,
    EditMemoPort,
    EditMissing,
    EditRaced,
    EditUnavailable,
)
from rra.domain.models.edit_doc import (
    CellPatch,
    EditBlock,
    EditCell,
    EditDoc,
    EditMemo,
    EditNotice,
    EditWorking,
)
from rra.domain.rules import edit_conflict, edit_map
from rra.domain.rules.edit_cells import OLD_VERSION


class EditConflict(ValueError):
    """다른 화면이 먼저 저장했다 — 아무것도 덮어쓰지 않았다."""

    def __init__(
        self,
        kind: str,
        *,
        version: int,
        rev: int,
        base_version: int,
        saved_at: str = "",
        by: str = "unknown",
        cells: Sequence[tuple[str, str]] = (),
    ):
        super().__init__("다른 화면에서 고쳤습니다. 내 글은 지우지 않았습니다.")
        self.kind, self.version, self.rev, self.base_version = kind, version, rev, base_version
        self.saved_at, self.by, self.cells = saved_at, by, list(cells)


@dataclass(frozen=True)
class EditRequestIn:
    """화면이 보내는 저장 하나 (자동 저장·[저장] 공용)."""

    base_version: int
    base_rev: int
    cells: Sequence[CellPatch] = ()
    screen: str = ""
    seq: int = 0


@dataclass(frozen=True)
class EditSaved:
    version: int
    rev: int
    saved: bool
    saved_at: str = ""
    rebased: bool = False
    late: bool = False  # 순번이 지난 요청이라 받지 않았다 — 새 순번으로 다시 보내면 된다
    id_map: dict[str, str] = field(default_factory=dict)
    notices: list[EditNotice] = field(default_factory=list)


@dataclass(frozen=True)
class _Ground:
    """받기로 한 저장의 발판 — 지금 버전, 맞춘 기록, 이번 요청의 번호 표. `old_ids` 는 번호를 아직
    못 바꾼 화면이 보낸, 마지막 [저장] 전 버전의 문단 번호."""

    base: EditBase
    memo: EditMemo
    ids: dict[str, str]
    rebased: bool
    old_ids: dict[str, str]


class EditDocument:
    def __init__(
        self,
        docs: Sequence[EditableDocPort],
        memos: EditMemoPort,
        *,
        clock: Callable[[], str],
    ):
        self.docs = list(docs)
        self.memos = memos
        self.clock = clock
        self._locks: WeakValueDictionary[tuple[str, str], asyncio.Lock] = WeakValueDictionary()

    # ── 열기 ─────────────────────────────────────────────
    async def open(self, owner: str, ref: str, version: int | None = None) -> EditDoc:
        port = self._port(ref)
        if version is not None:
            old = (await port.read(owner, ref, version)).doc
            return old.model_copy(update={"editable": False, "reason": OLD_VERSION, "notices": []})
        async with self._turn(owner, ref):
            base = await port.read(owner, ref)
            memo = await self._settled(port, owner, ref, base)
            change = port.convert(base, memo.cells)
        working = EditWorking(saved_at=memo.saved_at, cells=list(change.cells))
        shown = port.show(base, change)
        return shown.model_copy(
            update={
                "notices": [*shown.notices, *edit_conflict.notices(memo)],
                "rev": memo.rev,
                "working": working if change.cells else None,
                "leftover": memo.leftover,
            }
        )

    # ── 자동 저장 ─────────────────────────────────────────
    async def autosave(self, owner: str, ref: str, req: EditRequestIn) -> EditSaved:
        port = self._port(ref)
        async with self._turn(owner, ref):
            ground = await self._accept(port, owner, ref, req)
            if isinstance(ground, EditSaved):
                return ground
            change = self._merge(port, ground, req)
            notices = self._news(port, ground, change)
            now = self.clock()
            memo = edit_conflict.written(
                ground.memo,
                change.cells,
                version=ground.base.doc.version,
                now=now,
                screen=req.screen,
                seq=req.seq,
            )
            await self._with_memo(
                owner, ref, memo, ground.memo, port.mirror(owner, ref, ground.base, change)
            )
        return EditSaved(
            version=ground.base.doc.version,
            rev=memo.rev,
            saved=True,
            saved_at=memo.saved_at or now,
            rebased=ground.rebased,
            id_map=ground.ids,
            notices=notices,
        )

    # ── [저장] ───────────────────────────────────────────
    async def save(
        self,
        owner: str,
        ref: str,
        req: EditRequestIn,
        *,
        note: str = "",
        guard: ContentGuard | None = None,
    ) -> EditSaved:
        port = self._port(ref)
        async with self._turn(owner, ref):
            ground = await self._accept(port, owner, ref, req)
            if isinstance(ground, EditSaved):
                return ground
            base, change = ground.base, self._merge(port, ground, req)
            version = base.doc.version
            ids: dict[str, str] = {}
            # 먼저 자동 저장으로 받아 두고, 그것을 버전으로 만든다
            memo = edit_conflict.written(
                ground.memo,
                change.cells,
                version=version,
                now=self.clock(),
                screen=req.screen,
                seq=req.seq,
            )
            if change.cells:
                saving = port.save(owner, ref, base, change, note=note, guard=guard)
                try:
                    version = await self._with_memo(owner, ref, memo, ground.memo, saving)
                except EditRaced:
                    raise await self._raced(port, owner, ref, base, ground.memo) from None
            else:  # 되돌려 놓은 임시 저장을 지운다
                await self._with_memo(
                    owner, ref, memo, ground.memo, port.mirror(owner, ref, base, change)
                )
            if version != base.doc.version:
                after = await port.read(owner, ref)
                ids = edit_map.id_map(port.show(base, change).cells, after.doc.cells)
            # 화면은 이번 요청에 쓴 번호를 알고 있다 — 옮긴 번호까지 이어서 알려 준다
            known = {old: ids.get(new, new) for old, new in ground.ids.items()} | ids
            now = self.clock()
            if version == base.doc.version:  # 지금 버전과 같은 글 — 새 버전이 없다
                memo = edit_conflict.written(
                    memo, {}, version=version, now=now, screen=req.screen, seq=req.seq
                )
                self.memos.save(owner, ref, memo)
            else:
                memo = edit_conflict.stored(
                    memo,
                    version=version,
                    from_version=req.base_version,
                    ids=known,
                    now=now,
                    screen=req.screen,
                    seq=req.seq,
                )
                self._after_version(owner, ref, memo)
        return EditSaved(
            version=version,
            rev=memo.rev,
            saved=version != base.doc.version,
            saved_at=now,
            rebased=ground.rebased,
            id_map=known,
            notices=change.notices,
        )

    # ── 버리기 ───────────────────────────────────────────
    async def discard(
        self,
        owner: str,
        ref: str,
        *,
        base_version: int,
        base_rev: int,
        what: str = "all",
        entry: str = "",
    ) -> EditSaved:
        """자동 저장해 둔 글(working)·남은 글(leftover, `entry` 하나만도)·둘 다(all)를 지운다.
        검토 중에도 된다(저장된 버전은 그대로)."""
        port = self._port(ref)
        async with self._turn(owner, ref):
            base = await port.read(owner, ref)
            memo = await self._settled(port, owner, ref, base)
            if base_version != base.doc.version or base_rev != memo.rev:
                raise self._working_conflict(base, memo, base_version)
            left = edit_conflict.cleared(memo, base.doc.version, what=what, entry=entry)
            if what == "leftover":
                self.memos.save(owner, ref, left)
            else:
                clearing = port.mirror(owner, ref, base, EditChange(cells={}))
                await self._with_memo(owner, ref, left, memo, clearing)
            memo = left
        return EditSaved(version=base.doc.version, rev=memo.rev, saved=False)

    # ── 되돌리기 ─────────────────────────────────────────
    async def restore(
        self,
        owner: str,
        ref: str,
        version: int,
        *,
        base_version: int,
        base_rev: int,
        guard: ContentGuard | None = None,
    ) -> EditSaved:
        """이전 버전의 내용으로 새 버전. 자동 저장해 둔 글이 있으면 남은 글로 옮긴다. 글이 통째로
        바뀌므로 화면은 다시 연다."""
        port = self._port(ref)
        async with self._turn(owner, ref):
            base = await port.read(owner, ref)
            _open_or_closed(base)
            memo = await self._settled(port, owner, ref, base)
            if base_version != base.doc.version or base_rev != memo.rev:
                raise self._working_conflict(base, memo, base_version)
            try:
                new = await port.restore(owner, ref, base, version, guard=guard)
            except EditRaced:
                raise await self._raced(port, owner, ref, base, memo) from None
            if new != base.doc.version:
                memo = edit_conflict.set_aside(memo, base.cells(), new)
                memo = memo.model_copy(update={"rev": memo.rev + 1, "last_save": None})
                self._after_version(owner, ref, memo)
        return EditSaved(
            version=new, rev=memo.rev, saved=new != base.doc.version, saved_at=self.clock()
        )

    # ── 안쪽 ─────────────────────────────────────────────
    def _port(self, ref: str) -> EditableDocPort:
        found = next((d for d in self.docs if d.handles(ref)), None)
        if found is None:
            raise EditMissing(ref)
        return found

    def _turn(self, owner: str, ref: str) -> asyncio.Lock:
        lock = self._locks.get((owner, ref))
        if lock is None:
            lock = self._locks[(owner, ref)] = asyncio.Lock()
        return lock

    async def _with_memo[T](
        self, owner: str, ref: str, memo: EditMemo, before: EditMemo, work: Awaitable[T]
    ) -> T:
        """기록을 쓰고 문서 쪽 일을 한다 — 그 일이 실패하면 기록을 전으로 되돌린다."""
        try:
            self.memos.save(owner, ref, memo)
        except BaseException:
            work.close()  # type: ignore[attr-defined]  # 시작하지 않은 코루틴
            raise
        try:
            return await work
        except BaseException:
            with contextlib.suppress(EditUnavailable):
                self.memos.save(owner, ref, before)
            raise

    def _after_version(self, owner: str, ref: str, memo: EditMemo) -> None:
        """새 버전이 생긴 뒤의 기록. 못 써도 저장은 된 것이다 — 다음 요청이 맞춘다(`_settled`)."""
        with contextlib.suppress(EditUnavailable):
            self.memos.save(owner, ref, memo)

    async def _settled(
        self, port: EditableDocPort, owner: str, ref: str, base: EditBase
    ) -> EditMemo:
        """기록을 지금 버전·기존 화면의 임시 저장에 맞춘다. 달라졌으면 저장한다(번호가 다음 요청과
        어긋나지 않게)."""
        memo = found = self.memos.load(owner, ref)
        now = base.doc.version
        rebased = False
        if memo.base_version != now:
            old = await self._version(port, owner, ref, memo.base_version) if memo.cells else None
            if old is not None and edit_map.same_text(old.doc.cells, base.doc.cells):
                ids = edit_conflict.moved_ids(base.doc.cells, memo.base_version, now)
                memo = edit_conflict.moved(memo, ids, now)
                rebased = True  # 새 버전이 기존 임시 저장을 지웠다 — 다시 둔다
            elif old is not None and (done := self._absorbed(port, old, memo, base)):
                memo = done
            else:
                memo = edit_conflict.set_aside(memo, base.cells(), now)
        if rebased and base.doc.editable:
            await port.mirror(owner, ref, base, port.convert(base, memo.cells))
        elif not rebased and port.shares_working:
            memo = await self._with_outside(port, owner, ref, base, memo)
        try:
            port.convert(base, memo.cells)
        except edit_map.CellRejected:  # 설정이 바뀌어 더는 얹을 수 없는 글 — 버리지 않고 남긴다
            memo = edit_conflict.set_aside(memo, base.cells(), now)
        if rebased or memo.rev != found.rev:  # 버전 숫자만 맞춘 것은 저장하지 않는다
            self.memos.save(owner, ref, memo)
        return memo

    async def _with_outside(
        self, port: EditableDocPort, owner: str, ref: str, base: EditBase, memo: EditMemo
    ) -> EditMemo:
        """기존 ④ 화면도 같은 임시 저장을 쓴다 — 그쪽에서 고치거나 버렸으면 그것을 따른다."""
        outside = await port.outside(owner, ref, base)
        if outside is None:
            if not memo.cells:
                return memo
            return edit_conflict.dropped_outside(memo, base.cells(), base.doc.version)
        theirs = {k: edit_map.text_of(v) for k, v in outside.cells.items()}
        text = {c.key: edit_map.text_of(c.blocks) for c in base.doc.cells}
        ours = {
            k: t for k, v in memo.cells.items() if (t := edit_map.text_of(v)) != text.get(k, "")
        }  # 굵게만 바꾼 칸은 그쪽 임시 저장에 글이 같게 들어 있다
        if theirs == ours:
            return memo
        return edit_conflict.taken_over(
            memo, outside.cells, base.cells(), base.doc.version, outside.saved_at
        )

    def _absorbed(
        self, port: EditableDocPort, old: EditBase, memo: EditMemo, base: EditBase
    ) -> EditMemo | None:
        """지금 버전이 바로 이 기록의 글로 만든 것이면 [저장]이 끝난 기록, 아니면 None."""
        try:
            shown = port.show(old, port.convert(old, memo.cells)).cells
        except edit_map.CellRejected:
            return None
        if not edit_map.same_text(shown, base.doc.cells):
            return None
        return edit_conflict.stored(
            memo,
            version=base.doc.version,
            from_version=memo.base_version,
            ids=edit_map.id_map(shown, base.doc.cells),
            now=base.doc.saved_at,
            screen=memo.screen,
            seq=memo.seq,
        )

    async def _version(
        self, port: EditableDocPort, owner: str, ref: str, version: int
    ) -> EditBase | None:
        if version < 1:
            return None
        try:
            return await port.read(owner, ref, version)
        except EditMissing:
            return None

    async def _same_text(
        self, port: EditableDocPort, owner: str, ref: str, version: int, base: EditBase
    ) -> bool:
        if version == base.doc.version:
            return True
        old = await self._version(port, owner, ref, version)
        return old is not None and edit_map.same_text(old.doc.cells, base.doc.cells)

    async def _accept(
        self, port: EditableDocPort, owner: str, ref: str, req: EditRequestIn
    ) -> _Ground | EditSaved:
        """이 저장을 받을 것인가 — 받으면 발판, 늦게 온 저장이면 지금 번호(`late`), 아니면 예외."""
        base = await port.read(owner, ref)
        memo = await self._settled(port, owner, ref, base)
        turn = edit_conflict.judge(memo, base_rev=req.base_rev, screen=req.screen, seq=req.seq)
        now = base.doc.version
        last = memo.last_save if memo.last_save and memo.last_save.version == now else None
        # 이 화면의 마지막 [저장]이 만든 버전인가 (그 응답을 잃었다)
        mine = last is not None and bool(req.screen) and last.screen == req.screen
        followed = last is not None and mine and last.from_version == req.base_version
        if turn is edit_conflict.Turn.LATE:
            # 남의 새 버전 번호를 돌려주면 화면이 그 위에 덮는다 — 글이 같아도 봐주지 않는다
            if req.base_version != now and not followed:
                raise await self._version_conflict(port, owner, ref, base, memo, req.base_version)
            return EditSaved(
                version=now,
                rev=memo.rev,
                saved=False,
                late=True,
                saved_at=memo.saved_at,
                id_map=dict(last.id_map) if last is not None and mine else {},
            )
        _open_or_closed(base)
        ids: dict[str, str] = {}
        if req.base_version != now:
            if last is not None and followed:
                ids = dict(last.id_map)
            elif await self._same_text(port, owner, ref, req.base_version, base):
                ids = edit_conflict.moved_ids(base.doc.cells, req.base_version, now)
            else:
                raise await self._version_conflict(port, owner, ref, base, memo, req.base_version)
        if turn is edit_conflict.Turn.CONFLICT:
            raise self._working_conflict(base, memo, req.base_version)
        old_ids = {k: v for k, v in last.id_map.items() if k.startswith("s")} if last else {}
        return _Ground(
            base=base, memo=memo, ids=ids, rebased=req.base_version != now, old_ids=old_ids
        )

    def _merge(self, port: EditableDocPort, ground: _Ground, req: EditRequestIn) -> EditChange:
        """자동 저장해 둔 칸 위에 이번에 보낸 칸을 얹는다 (칸 단위)."""
        sent: dict[str, list[EditBlock]] = {p.key: list(p.blocks) for p in req.cells}
        if len(sent) != len(req.cells):
            raise edit_map.CellRejected(
                "같은 칸을 두 번 보냈습니다. 새로 불러온 뒤 저장해 주십시오."
            )
        sent = edit_map.renumber(sent, ground.old_ids | ground.ids)
        sent = edit_map.check_patches(ground.base.cells(), sent)
        return port.convert(ground.base, {**ground.memo.cells, **sent})

    def _news(self, port: EditableDocPort, ground: _Ground, change: EditChange) -> list[EditNotice]:
        """자동 저장에 알릴 것 — 근거가 빠졌다는 알림은 그 일이 생긴 저장에만(칸을 고치는 동안
        저장할 때마다 되풀이하지 않는다). [저장]은 늘 모두 알린다."""
        if all(n.code != edit_map.EVIDENCE_DROPPED for n in change.notices):
            return change.notices
        told = {
            (n.cell, n.text)
            for n in port.convert(ground.base, ground.memo.cells).notices
            if n.code == edit_map.EVIDENCE_DROPPED
        }
        return [
            n
            for n in change.notices
            if n.code != edit_map.EVIDENCE_DROPPED or (n.cell, n.text) not in told
        ]

    # ── 충돌에 싣는 것 ────────────────────────────────────
    def _working_conflict(
        self, base: EditBase, memo: EditMemo, base_version: int, kind: str | None = None
    ) -> EditConflict:
        titles = {c.key: c.title for c in base.doc.cells}
        return EditConflict(
            kind or ("working" if base_version == base.doc.version else "version"),
            version=base.doc.version,
            rev=memo.rev,
            base_version=base_version,
            saved_at=memo.saved_at,
            by="person" if base_version == base.doc.version else base.by,
            cells=[(k, titles.get(k, "")) for k in memo.cells],
        )

    async def _version_conflict(
        self,
        port: EditableDocPort,
        owner: str,
        ref: str,
        base: EditBase,
        memo: EditMemo,
        base_version: int,
    ) -> EditConflict:
        cells: list[EditCell] = []
        try:
            old = await port.read(owner, ref, base_version)
        except EditMissing:
            pass
        else:
            keys = set(edit_map.changed_cells(old.doc.cells, base.doc.cells))
            cells = [c for c in base.doc.cells if c.key in keys]
        return EditConflict(
            "version",
            version=base.doc.version,
            rev=memo.rev,
            base_version=base_version,
            saved_at=base.doc.saved_at,
            by=base.by,
            cells=[(c.key, c.title) for c in cells],
        )

    async def _raced(
        self, port: EditableDocPort, owner: str, ref: str, base: EditBase, memo: EditMemo
    ) -> EditConflict:
        latest = await port.read(owner, ref)
        return await self._version_conflict(port, owner, ref, latest, memo, base.doc.version)


def _open_or_closed(base: EditBase) -> None:
    if not base.doc.editable:
        raise EditClosed(base.doc.reason)
