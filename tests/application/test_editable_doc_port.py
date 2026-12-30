"""`EditableDocPort` 계약 (ADR 0132·0136) — 가짜와 편집 화면이 여는 문서가 **같은 시험**을 지난다.
작업 문서의 자료는 `editor_doc_cases` 의 것이다(종류를 더하면 거기에 한 줄). 모두 지어낸 것이다."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any

import pytest

from rra.adapters.editing import FileEditMemo, InMemoryEditableDoc, InMemoryEditMemo
from rra.adapters.editing import memo as memo_file
from rra.application.ports.editable_doc import (
    EditableDocPort,
    EditMemoPort,
    EditMissing,
    EditRaced,
    EditRefused,
    EditUnavailable,
)
from rra.domain.models.draft import Section, Sentence
from rra.domain.models.edit_doc import EditLeftover, EditMemo, EditParagraph, EditRun, LeftoverCell
from rra.domain.rules import edit_map
from tests.domain.test_edit_report import CONTENT as REPORT
from tests.entrypoints.editor_doc_cases import CASES as WORK_DOCS
from tests.entrypoints.editor_helpers import PLAN_VALUES, drafted, editor_app
from tests.entrypoints.test_final_report_api import make_app as report_app
from tests.entrypoints.test_projects_api import client_for, staff


@dataclass
class Case:
    port: Any
    owner: str
    ref: str
    cell: str  # 문단 여럿을 둘 수 있는 고칠 수 있는 칸
    guard: Any = None
    keeps: bool = False  # 새 문단은 저장 규칙이 받지 않는다(출처) — 있던 문단의 글을 바꾼다

    def write(self, base, text: str) -> list[EditParagraph]:
        made = new(text)
        if self.keeps:
            made[0] = made[0].model_copy(update={"id": base.cells()[self.cell].blocks[0].id})
        return made


async def memory(tmp_path):
    port = InMemoryEditableDoc()
    said = [Sentence(text="첫 문장이다.", evidence=["d1"], origin="llm")]
    empty = Section(key="method", sentences=[])
    port.add("o", "mem-1", [Section(key="purpose", sentences=said), empty])
    yield Case(port, "o", "mem-1", "purpose")


async def proposal(tmp_path):
    app = editor_app(tmp_path)
    async with client_for(app) as c:
        rid = await drafted(c, await staff(c))
        ctx = app.state.api_context
        owner = ctx.runs.find_owner(rid)
        port = next(d for d in ctx.services["editor"].desk.docs if d.handles(rid))
        yield Case(port, owner, rid, "tech_importance")


def work_doc(
    kind: str, cell: str, content, *, form_id=None, meta=None, keeps=False, app=editor_app
):
    async def make(tmp_path):
        ctx = app(tmp_path).state.api_context
        owner = "staff:aaaaaaaaaaaa"
        doc = ctx.projects.create_doc(
            owner,
            kind=kind,
            title="지어낸 문서",
            project_id=ctx.projects.create_project(owner, title="지어낸 과제").id,
            form_id=form_id,
            content=copy.deepcopy(content),
            meta=copy.deepcopy(meta or {}),
        )
        port = next(d for d in ctx.services["editor"].desk.docs if d.handles(doc.id))

        def guard(now, content):
            return ctx.guard_content(now.kind, now, content, None)

        yield Case(port, owner, doc.id, cell, guard, keeps)

    return make


# 작업 문서마다 문단 여럿을 둘 수 있는 칸 하나
CELLS = {
    "report": "goal",
    "feasibility_review": "necessity",
    "trend_report": "domestic",
    "prior_art": "summary",
    "invention_disclosure": "solution",
    "patent_spec": "embodiment",
    "promo": "news_body",
    "slides": "period_scope",
    "refined_proposal": "objective",
}
CASES = {
    "memory": memory,
    # 저장은 그 기능의 서비스가 한다 (`OwnSavePort`)
    "final_report": work_doc("final_report", "s2.0", REPORT, app=report_app),
    "proposal": proposal,
    "plan": work_doc(
        "research_plan", "final_goal", {"values": PLAN_VALUES}, form_id="bylaw_annex03"
    ),
    **{
        kind: work_doc(
            kind,
            CELLS[kind],
            made.content,
            form_id=made.form_id,
            meta=made.meta,
            keeps=CELLS[kind] in made.no_new,
        )
        for kind, made in WORK_DOCS.items()
    },
}


@pytest.fixture(params=sorted(CASES))
async def case(request, tmp_path):
    async for made in CASES[request.param](tmp_path):
        yield made


def new(text: str) -> list[EditParagraph]:
    return [EditParagraph(id="n:1", runs=[EditRun(text=text)])]


async def save(case, text: str, base=None) -> int:
    base = base or await case.port.read(case.owner, case.ref)
    change = case.port.convert(base, {case.cell: case.write(base, text)})
    return await case.port.save(case.owner, case.ref, base, change, guard=case.guard)


async def test_is_a_port_and_knows_its_refs(case):
    assert isinstance(case.port, EditableDocPort)
    assert case.port.handles(case.ref) and not case.port.handles("../x")


async def test_untouched_document_converts_to_nothing(case):
    base = await case.port.read(case.owner, case.ref)
    everything = {c.key: c.blocks for c in base.doc.cells}
    change = case.port.convert(base, everything)
    assert change.cells == {} and change.notices == []
    assert case.port.show(base, change) == base.doc


async def test_ids_are_unique_and_carry_the_version(case):
    base = await case.port.read(case.owner, case.ref)
    ids = [b.id for c in base.doc.cells for b in c.blocks]
    assert len(ids) == len(set(ids))
    mine = [b.id for b in base.cells()[case.cell].blocks if b.kind == "paragraph"]
    assert [edit_map.parse_id(i, base.doc.version, case.cell) for i in mine] == [*range(len(mine))]


async def test_convert_is_stable(case):
    base = await case.port.read(case.owner, case.ref)
    once = case.port.convert(base, {case.cell: case.write(base, "새로 쓴 글이다.")})
    again = case.port.convert(base, once.cells)
    assert list(once.cells) == [case.cell]
    assert again.cells == once.cells and again.payload == once.payload


async def test_save_makes_one_new_version_and_shows_what_was_promised(case):
    base = await case.port.read(case.owner, case.ref)
    change = case.port.convert(base, {case.cell: case.write(base, "새로 쓴 글이다.")})
    promised = case.port.show(base, change)
    number = await case.port.save(case.owner, case.ref, base, change, guard=case.guard)
    assert number == base.doc.version + 1
    after = await case.port.read(case.owner, case.ref)
    assert after.doc.version == number
    assert edit_map.same_text(promised.cells, after.doc.cells)
    old = await case.port.read(case.owner, case.ref, base.doc.version)  # 이전 버전은 그대로
    assert edit_map.same_text(old.doc.cells, base.doc.cells)


async def test_a_work_document_is_never_saved_without_its_rules(case):
    if case.guard is None:  # 제안서는 자기 저장 길(RunManager)이 규칙이다
        return
    case.guard = None
    before = (await case.port.read(case.owner, case.ref)).doc.version
    with pytest.raises(EditRefused):
        await save(case, "규칙을 지나지 않은 글이다.")
    assert (await case.port.read(case.owner, case.ref)).doc.version == before


async def test_stale_base_is_a_race_not_an_overwrite(case):
    stale = await case.port.read(case.owner, case.ref)
    await save(case, "다른 화면의 글이다.")
    with pytest.raises(EditRaced):
        await save(case, "늦은 글이다.", stale)
    now = await case.port.read(case.owner, case.ref)
    assert edit_map.text_of(now.cells()[case.cell].blocks).startswith("다른 화면의 글이다.")


async def test_restore_brings_back_the_text_as_a_new_version(case):
    first = await case.port.read(case.owner, case.ref)
    await save(case, "고친 글이다.")
    base = await case.port.read(case.owner, case.ref)
    number = await case.port.restore(
        case.owner, case.ref, base, first.doc.version, guard=case.guard
    )
    assert number == base.doc.version + 1
    after = await case.port.read(case.owner, case.ref)
    assert edit_map.same_text(first.doc.cells, after.doc.cells)


async def test_missing_things_are_missing(case):
    with pytest.raises(EditMissing):
        await case.port.read(case.owner, case.ref, 99)
    with pytest.raises(EditMissing):
        await case.port.read("staff:bbbbbbbbbbbb", case.ref)


async def test_mirror_and_outside_agree(case):
    base = await case.port.read(case.owner, case.ref)
    assert await case.port.outside(case.owner, case.ref, base) is None
    change = case.port.convert(base, {case.cell: case.write(base, "임시로 쓴 글이다.")})
    await case.port.mirror(case.owner, case.ref, base, change)
    seen = await case.port.outside(case.owner, case.ref, base)
    assert (seen is not None) is case.port.shares_working
    if seen is not None:
        assert {k: edit_map.text_of(v) for k, v in seen.cells.items()} == {
            k: edit_map.text_of(v) for k, v in change.cells.items()
        }
    await case.port.mirror(case.owner, case.ref, base, case.port.convert(base, {}))
    assert await case.port.outside(case.owner, case.ref, base) is None


# ── 자동 저장 기록 ─────────────────────────────────────────
@pytest.fixture(params=["file", "memory"])
def memos(request, tmp_path):
    if request.param == "memory":
        return InMemoryEditMemo()

    def folder(owner, ref):
        path = tmp_path / owner / ref
        path.mkdir(parents=True, exist_ok=True)
        return path

    return FileEditMemo(folder)


def test_memo_port(memos):
    assert isinstance(memos, EditMemoPort)
    assert memos.load("o", "r") == EditMemo()
    memo = EditMemo(rev=2, cells={"purpose": [EditParagraph(id="n:2", split_from="s1:purpose:0")]})
    memos.save("o", "r", memo)
    assert memos.load("o", "r") == memo and memos.load("o", "other") == EditMemo()


def test_file_memo_is_private_and_survives_a_broken_file(tmp_path):
    memos = FileEditMemo(lambda owner, ref: tmp_path)
    memos.save("o", "r", EditMemo(rev=1))
    path = tmp_path / "editor_working.json"
    assert path.stat().st_mode & 0o777 == 0o600
    path.write_text("{", "utf-8")
    found = memos.load("o", "r")
    assert found.broken and found.cells == {}
    assert found.rev > 1_000_000_000_000  # 전에 준 번호와 겹치지 않는다
    assert memos.load("o", "r") == found  # 새 번호가 바로 적혔다
    assert [p.read_text("utf-8") for p in tmp_path.glob("*.corrupt-*")] == ["{"]


def test_file_memo_saves_the_readable_part(tmp_path):
    memos = FileEditMemo(lambda owner, ref: tmp_path)
    good = [EditParagraph(id="n:1", runs=[EditRun(text="살릴 글")])]
    memos.save("o", "r", EditMemo(rev=7, cells={"purpose": good, "method": good}, screen="a"))
    path = tmp_path / "editor_working.json"
    data = json.loads(path.read_text("utf-8"))
    data["cells"]["method"][0]["kind"] = "nothing"
    path.write_text(json.dumps(data), "utf-8")
    found = memos.load("o", "r")
    assert found.cells == {"purpose": good} and found.broken and found.rev > 7
    assert found.screen == "" and len(list(tmp_path.glob("*.corrupt-*"))) == 1


def test_file_memo_reads_what_a_newer_version_wrote(tmp_path):
    memos = FileEditMemo(lambda owner, ref: tmp_path)
    left = EditLeftover(id="l1", base_version=1, cells=[LeftoverCell(key="purpose", text="글")])
    memo = EditMemo(rev=7, cells={"purpose": new("글"), "method": new("글")}, leftover=[left])
    memos.save("o", "r", memo)
    path = tmp_path / "editor_working.json"
    data = json.loads(path.read_text("utf-8"))
    data["new"] = data["leftover"][0]["new"] = data["leftover"][0]["cells"][0]["new"] = 1
    for blocks in data["cells"].values():
        blocks[0]["new"] = blocks[0]["runs"][0]["new"] = {"a": 1}
    path.write_text(json.dumps(data), "utf-8")
    assert memos.load("o", "r") == memo and not list(tmp_path.glob("*.corrupt-*"))


def test_file_memo_read_error_is_not_an_empty_record(tmp_path, monkeypatch):
    memos = FileEditMemo(lambda owner, ref: tmp_path)
    memos.save("o", "r", EditMemo(rev=3))

    def fail(*a):
        raise OSError(24, "too many open files")

    monkeypatch.setattr(memo_file, "read_json", fail)
    with pytest.raises(EditUnavailable):
        memos.load("o", "r")
    monkeypatch.setattr(memo_file, "write_json", fail)
    with pytest.raises(EditUnavailable):
        memos.save("o", "r", EditMemo())
    monkeypatch.undo()
    assert memos.load("o", "r").rev == 3


def test_store_without_folders_keeps_the_record_in_memory():
    memos = FileEditMemo(lambda owner, ref: None)
    memos.save("o", "r", EditMemo(rev=3))
    assert memos.load("o", "r").rev == 3
