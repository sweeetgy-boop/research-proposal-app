"""편집 화면 — 두 화면·기존 ④ 화면·그림·되돌리기·버리기가 **어떤 순서로 끼어들어도** 남의 글이
말없이 사라지지 않는다 (ADR 0132). 씨앗을 고정한 무작위 순서. 자료는 모두 지어낸 것이다.

지키는 것:
- 어떤 일 뒤에든, 전에 있던 글은 버전·자동 저장·남은 글 어딘가에 있다. 없어졌다면 그 일을 한 화면이
  본 글이다(제 글을 고쳐 쓰거나, 보고 버렸다). ④ 화면은 제가 둔 임시 저장만 없앨 수 있다.
- 화면이 보지 못한 글 위에 덮어쓰지 않는다. 받았다고 답한 글은 있다. 거절한 저장은 아무것도 바꾸지
  않는다.
"""

from __future__ import annotations

import random

import pytest

from rra.application.usecases.edit_document import EditConflict, EditRequestIn
from rra.domain.models.edit_doc import CellPatch
from rra.domain.models.review import EditRequest, SectionEdit
from rra.domain.rules.edit_map import text_of
from tests.entrypoints.editor_helpers import drafted, editor_app, para
from tests.entrypoints.test_projects_api import client_for, staff

KEYS = ("objective", "method", "tech_importance")
OPS = {
    "auto": 30,
    "save": 8,
    "deliver": 12,
    "open": 4,
    "discard": 3,
    "restore": 1,
    "old_save": 3,
    "old_working": 4,
    "old_loaded": 4,
    "old_late": 4,
    "old_discard": 1,
    "figure": 3,
}


class Screen:
    def __init__(self, name: str):
        self.name, self.seq, self.seen = name, 0, set()
        self.version = self.rev = 0


class World:
    def __init__(self, desk, runs, owner, ref, rng):
        self.desk, self.runs, self.owner, self.ref, self.rng = desk, runs, owner, ref, rng
        self.n, self.old_own = 0, set()
        self.versions: dict[int, set] = {}

    def text(self, who: str) -> str:
        self.n += 1
        return f"{who} 화면에서 쓴 {self.n}번째 글"

    async def look(self):
        """(문서, 칸마다 지금 보이는 글, 어딘가에 남아 있는 모든 글). 엿보기만 한다 — 여는 일이
        기록을 맞춰 놓으면 그 사이에 여는 화면이 없는 순서를 시험하지 못한다."""
        at, store = (self.owner, self.ref), self.runs.store
        memo, working = self.desk.memos.load(*at), store.load_working(*at)
        doc = await self.desk.open(*at)
        self.desk.memos.save(*at, memo)
        store.save_working(*at, working) if working else store.clear_working(*at)
        shown = {k: text_of(doc.cell(k).blocks) for k in KEYS}
        kept = {(k, t) for k, t in shown.items() if t}
        kept |= {(c.key, c.text) for x in doc.leftover for c in x.cells if c.key in KEYS}
        for v in range(1, doc.version + 1):
            if v not in self.versions:
                old = await self.desk.open(*at, v)
                self.versions[v] = {(k, t) for k in KEYS if (t := text_of(old.cell(k).blocks))}
            kept |= self.versions[v]
        return doc, shown, kept

    async def open(self, s: Screen) -> None:
        _, _, kept = await self.look()
        doc = await self.desk.open(self.owner, self.ref)
        s.version, s.rev = doc.version, doc.rev
        s.seen |= kept

    def ask(self, s: Screen, least: int) -> EditRequestIn:
        s.seq += 1
        cells = []
        for key in self.rng.sample(KEYS, self.rng.randint(least, 2)):
            said = self.text(s.name)
            s.seen.add((key, said))
            cells.append(CellPatch.model_validate({"key": key, "blocks": [para(said)]}))
        return EditRequestIn(
            base_version=s.version, base_rev=s.rev, cells=cells, screen=s.name, seq=s.seq
        )

    async def send(self, s: Screen, req: EditRequestIn, save: bool, answered: bool) -> None:
        _, before, _ = await self.look()
        work = self.desk.save if save else self.desk.autosave
        try:
            out = await work(self.owner, self.ref, req)
        except EditConflict:
            _, after, _ = await self.look()
            assert after == before
            if answered:
                await self.open(s)
            return
        _, after, kept = await self.look()
        if out.late:
            assert after == before
        else:
            assert {(p.key, text_of(p.blocks)) for p in req.cells} <= kept
        for key in KEYS:
            if after[key] != before[key]:
                assert key in {p.key for p in req.cells}
                assert not before[key] or (key, before[key]) in s.seen, "보지 못한 글을 덮었다"
        if answered:
            s.version, s.rev = out.version, out.rev

    async def old_screen(self, op: str) -> None:
        state = await self.runs.status(self.owner, self.ref)
        key, said = self.rng.choice(KEYS), self.text("옛")
        if op == "old_discard":
            await self.runs.discard_working(self.owner, self.ref)
        elif op in ("old_working", "old_loaded"):
            self.old_own.add((key, said))
            data = {"sections": [{"section": key, "texts": [said]}]}
            if op == "old_loaded":  # 불러온 임시 저장(편집 화면의 글일 수 있다)을 함께 돌려보낸다
                loaded = await self.runs.load_working(self.owner, self.ref) or {}
                data["sections"] += [x for x in loaded.get("sections", []) if x["section"] != key]
            await self.runs.save_working(
                self.owner, self.ref, {**data, "base_version": state.draft_version}
            )
        elif (
            op == "old_late"
        ):  # 다른 창이 새 버전을 만든 줄 모르고 옛 버전을 고치던 ④ 창 (ADR 0143)
            old = await self.runs.get_version(
                self.owner, self.ref, self.rng.randint(1, state.draft_version)
            )
            self.old_own.add((key, said))
            texts = {s.key: [x.text for x in s.sentences] for s in old.sections} | {key: [said]}
            data = {"sections": [{"section": k, "texts": v} for k, v in texts.items()]}
            await self.runs.save_working(
                self.owner, self.ref, {**data, "base_version": old.version}
            )
        else:
            edits = [SectionEdit(section=key, texts=[said])]
            await self.runs.apply_edits(
                self.owner, self.ref, EditRequest(base_version=state.draft_version, sections=edits)
            )

    async def figure(self) -> None:
        """그림이 뒤늦게 붙은 것처럼 — 글이 같은 새 버전."""
        state = await self.runs.status(self.owner, self.ref)
        now = await self.runs.get_version(self.owner, self.ref, state.draft_version)
        new = now.model_copy(update={"version": now.version + 1})
        self.runs._store_version(self.owner, self.ref, state, new, state.status)


@pytest.mark.parametrize("seed", range(8))
async def test_nobodys_text_disappears_silently(tmp_path, seed):
    rng = random.Random(seed)
    app = editor_app(tmp_path)
    ctx = app.state.api_context
    async with client_for(app) as c:
        rid = await drafted(c, await staff(c))
        w = World(ctx.services["editor"].desk, ctx.runs, ctx.runs.find_owner(rid), rid, rng)
        screens = [Screen("a"), Screen("b")]
        for s in screens:
            await w.open(s)
        waiting: list = []
        for _ in range(120):
            op = rng.choices(list(OPS), list(OPS.values()))[0]
            s, may = rng.choice(screens), None
            _, _, before = await w.look()
            if op in ("auto", "save"):
                req = w.ask(s, 0 if op == "save" else 1)
                how = rng.random()
                if how < 0.75:  # 답을 받았거나(0.6) 잃었다
                    await w.send(s, req, op == "save", how < 0.6)
                if how >= 0.6 and how >= 0.7:  # 늦게 도착할 것·다시 보낼 것
                    waiting.append((s, req, op == "save"))
            elif op == "deliver" and waiting:
                s, req, save = waiting.pop(rng.randrange(len(waiting)))
                await w.send(s, req, save, rng.random() < 0.7)
            elif op == "open":
                await w.open(s)
            elif op in ("discard", "restore"):
                known = {"base_version": s.version, "base_rev": s.rev}
                try:
                    if op == "discard":
                        what = rng.choice(["all", "working", "leftover"])
                        await w.desk.discard(w.owner, rid, what=what, **known)
                    else:
                        await w.desk.restore(w.owner, rid, rng.randint(1, s.version), **known)
                except EditConflict:
                    pass
                may = set(s.seen)
                _, _, after = await w.look()
                assert before - after <= may
                await w.open(s)
            elif op == "figure":
                await w.figure()
                may = set()  # 글이 같은 새 버전은 누구의 글도 지우지 않는다 (ADR 0143)
            elif op.startswith("old_"):
                await w.old_screen(op)
                may = w.old_own
            _, _, after = await w.look()
            assert before - after <= (s.seen if may is None else may), op
