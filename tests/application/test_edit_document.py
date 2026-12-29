"""편집 화면 유스케이스 (ADR 0132) — 자동 저장·버전·충돌·재시도. 가짜 문서로 돈다."""

from __future__ import annotations

import asyncio

import pytest

from rra.adapters.editing import InMemoryEditableDoc, InMemoryEditMemo
from rra.application.ports.editable_doc import EditClosed, EditMissing
from rra.application.usecases.edit_document import EditConflict, EditDocument, EditRequestIn
from rra.domain.models.draft import Section, Sentence
from rra.domain.models.edit_doc import CellPatch, EditParagraph, EditRun
from rra.domain.rules import edit_map
from rra.domain.rules.edit_map import CellNotEditable

ME, REF = "o", "mem-1"


def sections(*texts, method="방법을 적은 글이다."):
    return [
        Section(
            key="purpose",
            sentences=[
                Sentence(text=t, evidence=[f"d{i}"], origin="llm") for i, t in enumerate(texts)
            ],
        ),
        Section(key="method", sentences=[Sentence(text=method, evidence=["m"], origin="llm")]),
        Section(key="app", sentences=[Sentence(text="앱이 쓴 칸이다.", evidence=[], origin="llm")]),
    ]


class Desk:
    def __init__(self):
        self.port = InMemoryEditableDoc(fixed=["app"])
        self.port.add(ME, REF, sections("첫 글이다.", "둘째 글이다."))
        self.memos = InMemoryEditMemo()
        self.ticks = 0
        self.desk = EditDocument([self.port], self.memos, clock=self.clock)

    def clock(self):
        self.ticks += 1
        return f"t{self.ticks}"

    async def open(self, version=None):
        return await self.desk.open(ME, REF, version)

    async def text(self, key="purpose"):
        return edit_map.text_of((await self.open()).cell(key).blocks)


@pytest.fixture
def d():
    return Desk()


def patch(key, *paras):
    blocks = [EditParagraph(id=i, runs=[EditRun(text=t)]) for i, t in paras]
    return CellPatch(key=key, blocks=blocks)


def req(doc, *cells, **kw):
    return EditRequestIn(base_version=doc.version, base_rev=doc.rev, cells=cells, **kw)


def edit(doc, text, key="purpose", **kw):
    return req(doc, patch(key, (f"s{doc.version}:{key}:0", text)), **kw)


async def test_autosave_does_not_make_a_version(d):
    doc = await d.open()
    out = await d.desk.autosave(ME, REF, edit(doc, "고친 글이다."))
    assert (out.version, out.rev, out.saved) == (1, 1, True)
    again = await d.open()
    assert again.working is not None and again.working.cells == ["purpose"]
    assert edit_map.text_of(again.cell("purpose").blocks) == "고친 글이다."
    assert (await d.port.read(ME, REF)).doc.version == 1


async def test_cells_sent_separately_add_up(d):
    doc = await d.open()
    one = await d.desk.autosave(ME, REF, edit(doc, "가 글이다."))
    doc = doc.model_copy(update={"rev": one.rev})
    await d.desk.autosave(ME, REF, edit(doc, "나 글이다.", key="method"))
    assert await d.text("purpose") == "가 글이다." and await d.text("method") == "나 글이다."


async def test_save_then_ids_move_on(d):
    doc = await d.open()
    out = await d.desk.save(ME, REF, edit(doc, "고친 글이다."))
    assert (out.version, out.saved) == (2, True)
    assert out.id_map["s1:purpose:0"] == "s2:purpose:0"
    after = await d.open()
    assert after.working is None and after.rev == out.rev
    assert (await d.port.read(ME, REF)).raw[0].sentences[0].evidence == ["d0"]


async def test_saving_the_same_text_makes_nothing(d):
    doc = await d.open()
    out = await d.desk.save(ME, REF, req(doc))
    assert (out.version, out.saved) == (1, False)
    await d.desk.autosave(ME, REF, edit(doc, "잠깐 고침"))
    doc = await d.open()
    back = req(
        doc, patch("purpose", ("s1:purpose:0", "첫 글이다."), ("s1:purpose:1", "둘째 글이다."))
    )
    out = await d.desk.save(ME, REF, back)
    assert (out.version, out.saved) == (1, False) and (await d.open()).working is None


# ── 충돌 ─────────────────────────────────────────────────
async def test_two_screens_on_the_same_version_do_not_overwrite(d):
    doc = await d.open()
    await d.desk.autosave(ME, REF, edit(doc, "먼저 온 글이다.", screen="a", seq=1))
    with pytest.raises(EditConflict) as e:
        await d.desk.autosave(ME, REF, edit(doc, "늦은 글이다.", screen="b", seq=1))
    assert (e.value.kind, e.value.rev, e.value.cells) == ("working", 1, [("purpose", "purpose")])
    with pytest.raises(EditConflict):
        await d.desk.save(ME, REF, edit(doc, "늦은 글이다.", screen="b", seq=2))
    assert await d.text() == "먼저 온 글이다."


async def test_simultaneous_saves_let_only_one_in(d):
    doc = await d.open()
    done = await asyncio.gather(
        *(d.desk.save(ME, REF, edit(doc, f"{i} 글이다.", screen=f"w{i}", seq=1)) for i in range(5)),
        return_exceptions=True,
    )
    assert sum(not isinstance(x, Exception) for x in done) == 1
    assert (await d.open()).version == 2


async def test_new_version_with_other_text_conflicts(d):
    doc = await d.open()
    d.port.add(ME, REF, sections("AI 가 새로 쓴 글이다."))
    with pytest.raises(EditConflict) as e:
        await d.desk.autosave(ME, REF, edit(doc, "내 글이다."))
    assert (e.value.kind, e.value.version, e.value.base_version) == ("version", 2, 1)
    assert e.value.cells == [("purpose", "purpose")]


async def test_new_version_with_the_same_text_is_rebased(d):
    doc = await d.open()
    d.port.add(ME, REF, sections("첫 글이다.", "둘째 글이다."))  # 메모리 문서는 그대로도 한 버전
    out = await d.desk.autosave(ME, REF, edit(doc, "내 글이다."))
    assert out.rebased and out.version == 2 and out.id_map["s1:purpose:0"] == "s2:purpose:0"
    out = await d.desk.save(ME, REF, req(await d.open()))
    assert out.version == 3
    assert (await d.port.read(ME, REF)).raw[0].sentences[0].evidence == ["d0"]


async def test_autosaved_text_moves_or_is_left_over(d):
    doc = await d.open()
    await d.desk.autosave(ME, REF, edit(doc, "내 글이다."))
    d.port.add(ME, REF, sections("첫 글이다.", "둘째 글이다."))
    moved = await d.open()
    assert moved.version == 2 and moved.working is not None and moved.leftover is None
    assert await d.text() == "내 글이다."
    d.port.add(ME, REF, sections("AI 가 새로 쓴 글이다."))
    left = await d.open()
    assert left.working is None and await d.text() == "AI 가 새로 쓴 글이다."
    assert [c.text for c in left.leftover.cells] == ["내 글이다."]
    out = await d.desk.discard(ME, REF, base_version=left.version, base_rev=left.rev)
    gone = await d.open()
    assert gone.leftover is None and gone.rev == out.rev


# ── 같은 화면의 재시도 ──────────────────────────────────────
async def test_retry_after_a_lost_answer(d):
    doc = await d.open()
    await d.desk.autosave(ME, REF, edit(doc, "가 글이다.", screen="a", seq=1))  # 응답을 잃었다
    out = await d.desk.autosave(ME, REF, edit(doc, "나 글이다.", screen="a", seq=2))
    assert out.saved and await d.text() == "나 글이다."
    late = await d.desk.autosave(ME, REF, edit(doc, "가 글이다.", screen="a", seq=1))
    assert late.saved is False and await d.text() == "나 글이다."


async def test_saved_version_retry_does_not_make_two(d):
    doc = await d.open()
    first = await d.desk.save(ME, REF, edit(doc, "고친 글이다.", screen="a", seq=1))
    again = await d.desk.save(ME, REF, edit(doc, "고친 글이다.", screen="a", seq=1))
    assert (again.version, again.saved, again.id_map) == (first.version, False, first.id_map)
    on = await d.desk.autosave(ME, REF, edit(doc, "이어 쓴 글이다.", screen="a", seq=2))
    assert on.version == 2 and on.id_map["s1:purpose:0"] == "s2:purpose:0"
    await d.desk.save(ME, REF, req(await d.open()))
    assert (await d.port.read(ME, REF)).raw[0].sentences[0].evidence == ["d0"]


# ── 잠긴 칸·문서 ───────────────────────────────────────────
async def test_fixed_cell(d):
    doc = await d.open()
    same = req(doc, CellPatch(key="app", blocks=doc.cell("app").blocks))
    assert (await d.desk.autosave(ME, REF, same)).saved
    with pytest.raises(CellNotEditable):
        await d.desk.autosave(ME, REF, edit(doc, "바꾼 글", key="app"))


async def test_locked_document_keeps_text_and_lets_discard(d):
    doc = await d.open()
    out = await d.desk.autosave(ME, REF, edit(doc, "내 글이다."))
    d.port.lock = "검토 중입니다."
    seen = await d.open()
    assert not seen.editable and seen.reason == "검토 중입니다."
    assert await d.text() == "내 글이다."
    doc = doc.model_copy(update={"rev": out.rev})
    for work in (d.desk.autosave(ME, REF, edit(doc, "또")), d.desk.save(ME, REF, edit(doc, "또"))):
        with pytest.raises(EditClosed):
            await work
    with pytest.raises(EditClosed):
        await d.desk.restore(ME, REF, 1, base_version=1, base_rev=out.rev)
    await d.desk.discard(ME, REF, base_version=1, base_rev=out.rev)
    assert await d.text() == "첫 글이다.\n둘째 글이다."


# ── 이전 버전·되돌리기 ─────────────────────────────────────
async def test_restore_keeps_history_and_my_text(d):
    doc = await d.open()
    await d.desk.save(ME, REF, edit(doc, "고친 글이다."))
    old = await d.open(1)
    assert not old.editable and old.version == 1 and old.working is None
    doc = await d.open()
    out = await d.desk.autosave(ME, REF, edit(doc, "저장 안 한 글이다."))
    with pytest.raises(EditConflict):
        await d.desk.restore(ME, REF, 1, base_version=2, base_rev=out.rev - 1)
    back = await d.desk.restore(ME, REF, 1, base_version=2, base_rev=out.rev)
    assert back.version == 3 and back.saved
    now = await d.open()
    assert now.rev == back.rev and await d.text() == "첫 글이다.\n둘째 글이다."
    assert [c.text for c in now.leftover.cells] == ["저장 안 한 글이다."]
    assert edit_map.text_of((await d.open(2)).cell("purpose").blocks) == "고친 글이다."


async def test_missing(d):
    others = (("p", REF), (ME, "x-1"), (ME, "mem-9"))
    for work in (d.open(9), *(d.desk.open(*o) for o in others)):
        with pytest.raises(EditMissing):
            await work


async def test_autosaved_text_the_settings_no_longer_allow_is_left_over(d):
    doc = await d.open()
    await d.desk.autosave(ME, REF, edit(doc, "제법 길게 적어 둔 글이다."))
    d.port.allow = d.port.allow.model_copy(update={"max_chars": 5})
    seen = await d.open()
    assert seen.working is None and seen.leftover.cells[0].text == "제법 길게 적어 둔 글이다."
