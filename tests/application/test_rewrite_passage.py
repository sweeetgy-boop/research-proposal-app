"""고른 문단 고치기 유스케이스 (ADR 0134) — 가짜 문서·가짜 AI. 저장하는 길이 없는 것까지 본다."""

from __future__ import annotations

import dataclasses
import json
import threading
from types import SimpleNamespace

import pytest

from rra.adapters.editing import (
    FileEditMemo,
    InMemoryEditableDoc,
    InMemoryEditMemo,
    ProposalEditor,
    ProposalGrounds,
)
from rra.adapters.editing.grounds import _texts
from rra.application.ports.edit_ai import (
    EditAiPort,
    EditMemoReaderPort,
    EditReaderPort,
    Ground,
    GroundsPort,
)
from rra.application.ports.editable_doc import EditClosed, EditConflict, EditMissing
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.rewrite_passage import (
    AI_FAILED,
    PRIVATE,
    UNKNOWN,
    RewritePassage,
    RewriteRequestIn,
)
from rra.domain.models.document import Chunk
from rra.domain.models.draft import Section, Sentence
from rra.domain.models.edit_doc import (
    CellState,
    EditMemo,
    EditParagraph,
    EditRun,
    RewriteAction,
    RewriteSettings,
)
from rra.domain.models.run import RetrievalSnapshot
from rra.domain.models.table_fact import TableFact
from rra.domain.rules import edit_asks
from rra.domain.rules import edit_rewrite as rules
from rra.domain.rules.edit_compare import KINDS, Compared, Found
from rra.domain.rules.edit_map import CellNotEditable, CellRejected

ME, REF = "o", "mem-1"
BUILD = "선로 주변 배수 상태를 살피는 점검 체계를 구축한다."
OTHER = "점검 대상은 역 7곳이다."
SETTINGS = RewriteSettings(
    enabled=True,
    max_paragraphs=2,
    max_chars=200,
    max_instruction_chars=30,
    actions={
        "shorten": RewriteAction(label="짧게", prompt="줄인다", max_ratio=0.9),
        "custom": RewriteAction(label="직접 입력", prompt="요청대로", instruction=True),
    },
)


def sections(*texts, method="다른 칸에는 현장 99곳이 있다."):
    def section(key, lines):
        said = [Sentence(text=t, evidence=[], origin="llm") for t in lines]
        return Section(key=key, sentences=said)

    return [section("purpose", texts), section("method", [method]), section("app", ["앱의 글"])]


class Ai:
    """차례로 답하는 가짜 — check 는 진짜처럼 부른다. None 이면 답을 못 받은 것이다."""

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    async def ask(self, prompt, *, system, check, max_tokens=None):
        self.prompts.append(prompt)
        assert system == "지시문" and max_tokens == SETTINGS.max_tokens
        answer = self.answers.pop(0) if self.answers else None
        if isinstance(answer, Exception):
            raise answer
        value = None
        if answer is not None:
            value, _ = check(answer if isinstance(answer, str) else reply(answer))
        return SimpleNamespace(value=value)


def reply(rows):
    found = [{"ref": f"p{i + 1}", "texts": t} for i, t in enumerate(rows)]
    return json.dumps({"paragraphs": found}, ensure_ascii=False)


class Grounds:
    def __init__(self, found):
        self.found = found

    def handles(self, ref):
        return True

    async def grounds(self, owner, ref, base):
        return self.found


class Desk:
    def __init__(
        self, *answers, grounds=None, send_internal=True, texts=(BUILD, OTHER), compare=None
    ):
        self.docs = InMemoryEditableDoc(fixed=["app"])
        self.docs.add(ME, REF, sections(*texts))
        self.memos, self.ai = InMemoryEditMemo(), Ai(*answers)
        self.desk = RewritePassage(
            [self.docs],
            self.memos,
            [Grounds(grounds)] if grounds is not None else [],
            ask=self.ai,
            system="지시문",
            settings=SETTINGS,
            mark=lambda: "x",
            send_internal=send_internal,
            compare=compare,
        )

    async def ask(self, *blocks, **kw):
        blocks = blocks or (para(BUILD),)
        base = {"base_version": 1, "base_rev": 0, "cell": "purpose", "action": "shorten"}
        return await self.desk.rewrite(ME, REF, RewriteRequestIn(blocks=blocks, **{**base, **kw}))


def para(text, id_="s1:purpose:0", **kw):
    return EditParagraph(id=id_, runs=[EditRun(text=text)], **kw)


def text(block):
    return "".join(r.text for r in block.runs)


def test_ports():
    d = Desk()
    assert isinstance(d.docs, EditReaderPort) and isinstance(d.memos, EditMemoReaderPort)
    assert isinstance(Grounds({}), GroundsPort) and issubclass(ArgonFirst, EditAiPort)
    assert issubclass(ProposalEditor, EditReaderPort) and issubclass(ProposalGrounds, GroundsPort)


async def test_candidate_and_diff():
    d = Desk([["배수 상태 점검 체계 구축"]])
    out = await d.ask()
    assert (out.status, out.cell, out.action) == ("ok", "purpose", "shorten")
    (c,) = out.changes
    assert c.id == c.blocks[0].id == "s1:purpose:0" and c.before == BUILD
    assert text(c.blocks[0]) == "배수 상태 점검 체계 구축"
    assert {p.op for p in c.diff} == {"same", "add", "del"}


async def test_nothing_is_saved():
    d = Desk([["배수 점검 체계를 구축한다."]])
    d.memos.save(ME, REF, EditMemo(rev=3, base_version=1))
    before = (d.docs.__dict__ | {}, d.memos.load(ME, REF))
    docs = {k: [list(v) for v in vs] for k, vs in d.docs._docs.items()}
    await d.ask()
    assert d.memos.load(ME, REF) == before[1]
    assert {k: [list(v) for v in vs] for k, vs in d.docs._docs.items()} == docs


async def test_the_text_on_the_screen_is_what_is_rewritten():
    """아직 저장하지 않은 글 — 서버의 옛 글은 근거가 되지 않는다."""
    d = Desk([["역 3곳의 배수 상태를 살핀다."]])
    out = await d.ask(para("역 3곳에서 배수 상태를 자세히 살핀다."))
    assert out.status == "ok" and out.changes[0].before.startswith("역 3곳에서")
    assert BUILD not in d.ai.prompts[0]


async def test_same_cell_is_ground_but_other_cells_are_not():
    d = Desk([["역 7곳의 배수 점검 체계를 구축한다."]])
    out = await d.ask()
    assert out.status == "ok"
    assert "from_elsewhere" in [n.code for n in out.changes[0].notices]
    d = Desk([["현장 99곳의 배수 점검 체계를 구축한다."]])
    out = await d.ask()
    assert "99곳" in d.ai.prompts[0]  # 흐름을 보라고 주지만
    assert out.status == "none" and out.changes[0].dropped[0].reason == "number"  # 옮기지 못한다


async def test_autosaved_text_of_the_cell_is_used():
    d = Desk([["역 8곳의 배수 점검 체계를 구축한다."]])
    kept = [para(BUILD), para("점검 대상은 역 8곳이다.", "s1:purpose:1")]
    d.memos.save(ME, REF, EditMemo(rev=1, base_version=1, cells={"purpose": kept}))
    assert (await d.ask()).status == "ok"
    d = Desk([["역 8곳의 배수 점검 체계를 구축한다."]])
    d.memos.save(ME, REF, EditMemo(rev=1, base_version=9, cells={"purpose": kept}))
    assert (await d.ask()).status == "none"  # 다른 버전에 저장한 글은 얹지 않는다


async def test_grounds_belong_to_their_paragraph():
    answer = [["점검 대상 128곳의 배수 상태를 살핀다."]]
    found = {"s1:purpose:0": [Ground("점검 대상 128곳")]}
    d = Desk(answer, grounds=found)
    assert (await d.ask()).status == "ok" and "128곳" in d.ai.prompts[0]
    d = Desk(answer, grounds={"s1:purpose:1": [Ground("점검 대상 128곳")]})
    assert (await d.ask()).status == "none" and "128곳" not in d.ai.prompts[0]
    d = Desk(answer, grounds=found)  # 나눈 문단은 나온 문단의 근거를 본다
    assert (await d.ask(para(BUILD, "n:1", split_from="s1:purpose:0"))).status == "ok"


async def test_own_grounds_and_those_before_the_split_both_count():
    """번호에도 `from` 에도 근거가 있으면 둘 다 본다 — 하나만 보면 사내 근거를 놓친다."""
    found = {
        "s1:purpose:0": [Ground("점검 대상 128곳")],
        "s1:purpose:1": [Ground("사내 자료 글", internal=True)],
    }
    picked = para(BUILD, "s1:purpose:0", split_from="s1:purpose:1")
    d = Desk([["배수 점검 체계를 구축한다."]], grounds=found)
    assert (await d.ask(picked)).status == "ok"
    assert "128곳" in d.ai.prompts[0] and "사내 자료 글" in d.ai.prompts[0]
    d = Desk([["배수 점검 체계를 구축한다."]], grounds=found, send_internal=False)
    assert ((await d.ask(picked)).message, d.ai.prompts) == (PRIVATE, [])


async def test_checking_never_holds_the_server(monkeypatch):
    """글 검사는 몇 초가 걸릴 수 있다 — 첫 답도 두 번째 답도 서버의 스레드 밖에서 본다."""
    seen, real = [], rules.assess

    def assess(*args, **kw):
        seen.append(threading.get_ident())
        return real(*args, **kw)

    monkeypatch.setattr(rules, "assess", assess)
    long = "배수 점검 체계를 구축한다. " * 400
    d = Desk([[long]], [["배수 점검 체계를 구축한다."]])
    await d.ask()
    assert len(d.ai.prompts) == 2 and len(seen) >= 2
    assert threading.get_ident() not in seen


async def test_only_the_part_of_a_ground_that_was_sent_counts():
    body = "가나 " * SETTINGS.ground_chars + "점검 대상 128곳"
    d = Desk([["점검 대상 128곳의 배수 상태를 살핀다."]], grounds={"s1:purpose:0": [Ground(body)]})
    out = await d.ask()
    assert "128곳" not in d.ai.prompts[0]
    assert out.changes[0].dropped[0].reason == "number"


async def test_internal_grounds_are_not_sent_when_the_setting_forbids():
    found = {"s1:purpose:0": [Ground("사내 자료 글", internal=True)]}
    d = Desk([["배수 점검 체계를 구축한다."]], grounds=found, send_internal=False)
    out = await d.ask()
    assert (out.status, out.message, d.ai.prompts) == ("none", PRIVATE, [])
    # 다른 문단을 고칠 때도 그 문단은 함께 보내지 않는다
    await d.ask(para(OTHER, "s1:purpose:1"))
    assert BUILD not in d.ai.prompts[0]
    d = Desk([["배수 점검 체계를 구축한다."]], grounds=found)
    assert (await d.ask()).status == "ok"


async def test_unknown_origin_is_not_sent_when_the_setting_forbids():
    """연구계획서처럼 글의 출처를 알려 줄 곳이 없는 문서."""
    d = Desk([["배수 점검 체계를 구축한다."]], send_internal=False)
    out = await d.ask()
    assert (out.status, out.message, d.ai.prompts) == ("none", UNKNOWN, [])


async def test_internal_paragraph_of_another_cell_is_not_sent_as_context():
    found = {"s1:method:0": [Ground("사내", internal=True)]}
    d = Desk([["배수 점검 체계를 구축한다."]], grounds=found, send_internal=False)
    assert (await d.ask()).status == "ok" and "99곳" not in d.ai.prompts[0]
    d = Desk([["배수 점검 체계를 구축한다."]], grounds=found)
    await d.ask()
    assert "99곳" in d.ai.prompts[0]


async def test_context_is_cut():
    d = Desk([["배수 점검 체계를 구축한다."]])
    d.desk.settings = SETTINGS.model_copy(update={"context_chars": 10})
    await d.ask()
    assert "다른 칸에" in d.ai.prompts[0] and "99곳" not in d.ai.prompts[0]


async def test_signature_cells_are_not_sent():
    d = Desk([["배수 점검 체계를 구축한다."]])
    real = d.docs.read

    async def read(*a, **kw):
        base = await real(*a, **kw)
        cells = [
            c.model_copy(update={"state": CellState.SIGNATURE}) if c.key == "method" else c
            for c in base.doc.cells
        ]
        return dataclasses.replace(base, doc=base.doc.model_copy(update={"cells": cells}))

    d.docs.read = read
    await d.ask()
    assert "99곳" not in d.ai.prompts[0]


def changed_cell(d, **update):
    """고르는 칸만 바꿔 읽는 문서."""
    real = d.docs.read

    async def read(*a, **kw):
        base = await real(*a, **kw)
        cells = [
            c.model_copy(update={k: v(c) for k, v in update.items()}) if c.key == "purpose" else c
            for c in base.doc.cells
        ]
        return dataclasses.replace(base, doc=base.doc.model_copy(update={"cells": cells}))

    d.docs.read = read


async def test_locked_paragraph_is_refused():
    d = Desk([["배수 점검 체계를 구축한다."]])
    lock = {"locked": True}
    changed_cell(d, blocks=lambda c: [c.blocks[0].model_copy(update=lock), *c.blocks[1:]])
    with pytest.raises(CellNotEditable, match="앱이 붙이는 글"):
        await d.ask()
    assert d.ai.prompts == []


async def test_only_text_cells():
    d = Desk([["배수 점검 체계를 구축한다."]])
    changed_cell(d, shape=lambda c: "table")
    with pytest.raises(CellRejected, match="글 칸"):
        await d.ask()
    assert d.ai.prompts == []


async def test_other_paragraphs_take_up_room():
    """칸에 문단 셋까지이고 둘이 차 있으면 하나만 더 만들 수 있다."""
    pieces = ["배수 상태를 살핀다.", "점검 체계를 짓는다.", "체계 구축."]
    d = Desk([pieces], [pieces])
    changed_cell(d, allow=lambda c: c.allow.model_copy(update={"max_blocks": 3}))
    out = await d.ask()
    assert "too_many" in [n.code for n in out.changes[0].notices]
    assert "2개까지 나눌 수 있다" in d.ai.prompts[0]


async def test_planned_lines_are_not_ground():
    plan = "예상 성과(안): 특허 55건"
    d = Desk([["특허 55건을 내는 배수 점검 체계를 구축한다."]], texts=(BUILD, plan))
    assert (await d.ask()).status == "none" and "55건" not in d.ai.prompts[0]
    with pytest.raises(CellNotEditable, match="예상 성과"):
        await d.ask(para(plan, "s1:purpose:1"))


async def test_too_long_is_asked_once_more():
    d = Desk([[BUILD]], [["배수 점검 체계를 구축한다."]])
    out = await d.ask()
    assert out.status == "ok" and len(d.ai.prompts) == 2 and "글자 수를" in d.ai.prompts[1]
    d = Desk(*[[[BUILD + " 배수 상태를 살핀다."]]] * 3)
    out = await d.ask()
    assert len(d.ai.prompts) == 2  # 세 번은 하지 않는다
    assert "length_off" in [n.code for n in out.changes[0].notices]


async def test_first_answer_is_used_when_the_second_fails():
    long = "선로 주변 배수 상태 점검 체계를 살펴 구축한다."
    d = Desk([[long]], None)
    out = await d.ask()
    assert len(d.ai.prompts) == 2 and text(out.changes[0].blocks[0]) == long


async def test_second_answer_is_taken_paragraph_by_paragraph():
    good, long, lie = "배수 점검 체계를 구축한다.", "점검 대상은 모두 역 7곳이다.", "역 90곳이다."
    d = Desk([[good], [long]], [[lie], ["대상은 역 7곳이다."]])
    out = await d.ask(para(BUILD), para(OTHER, "s1:purpose:1"))
    assert [text(c.blocks[0]) for c in out.changes] == [good, "대상은 역 7곳이다."]
    assert not out.changes[0].dropped  # 다시 받은 답의 지어낸 수는 고르지 않은 답의 것이다


@pytest.mark.parametrize("answer", [None, "말", "{}", RuntimeError("비밀 글")])
async def test_ai_failure_is_an_answer(answer, caplog):
    d = Desk(answer)
    out = await d.ask()
    assert (out.status, out.message, out.changes) == ("failed", AI_FAILED, [])
    assert "비밀" not in caplog.text


async def test_log_has_no_text(caplog):
    caplog.set_level("INFO")
    await Desk([["배수 점검 체계를 90% 구축한다."]]).ask()
    assert "reasons=number" in caplog.text
    assert "배수" not in caplog.text and "90" not in caplog.text


async def test_custom_request():
    d = Desk([["역 4곳의 배수 점검 체계를 구축한다."]])
    out = await d.ask(action="custom", instruction="역 4곳이라고\n써 줘")
    assert out.status == "ok" and '"역 4곳이라고 써 줘"' in d.ai.prompts[0]
    assert "from_instruction" in [n.code for n in out.changes[0].notices]
    d = Desk([["역 4곳의 배수 점검 체계를 구축한다."]])
    assert (
        await d.ask(instruction="역 4곳")
    ).status == "none"  # 정해진 종류는 적은 말을 보지 않는다
    assert "역 4곳" not in d.ai.prompts[0]


@pytest.mark.parametrize(
    "kw",
    [
        {"action": "nothing"},
        {"action": "custom"},
        {"action": "custom", "instruction": "가" * 31},
        {"cell": "none"},
        {"blocks": ()},
        {"blocks": (para("  "),)},
        {"blocks": (para("가"), para("나", "n:1"), para("다", "n:2"))},
        {"blocks": (para("가" * 201),)},
        {"blocks": (para("가"), para("나"))},
    ],
)
async def test_refused_requests_never_reach_the_ai(kw):
    d = Desk([["배수 점검 체계를 구축한다."]])
    req = {"base_version": 1, "base_rev": 0, "cell": "purpose", "action": "shorten"}
    req = RewriteRequestIn(**{**req, "blocks": (para(BUILD),), **kw})
    with pytest.raises(CellRejected):
        await d.desk.rewrite(ME, REF, req)
    assert d.ai.prompts == []


async def test_cells_that_cannot_be_edited():
    d = Desk()
    with pytest.raises(CellNotEditable):
        await d.ask(para("앱의 글", "s1:app:0"), cell="app")
    d.docs.lock = "마무리한 문서입니다."
    with pytest.raises(EditClosed):
        await d.ask()
    with pytest.raises(EditMissing):
        await d.desk.rewrite("other", REF, RewriteRequestIn(1, 0, "purpose", (), "shorten"))


async def test_older_version():
    d = Desk([["배수 점검 체계를 구축한다."]], grounds={"s2:purpose:0": [Ground("근거의 글")]})
    d.docs.add(ME, REF, sections(BUILD, OTHER, method="바뀐 글이다."))
    out = await d.ask()  # 이 칸의 글은 그대로다 — 번호를 옮겨 근거를 찾는다
    assert out.status == "ok" and "근거의 글" in d.ai.prompts[0]
    assert out.changes[0].blocks[0].id == "s1:purpose:0"  # 화면의 번호 그대로 돌려준다
    assert d.ai.prompts[0].count(BUILD) == 1  # 고른 문단을 '같은 칸의 다른 글' 로 또 보내지 않는다
    d.docs.add(ME, REF, sections("다른 사람이 고친 글이다.", OTHER))
    with pytest.raises(EditConflict) as err:
        await d.ask()
    assert (err.value.kind, err.value.version) == ("version", 3)


# ── 근거 어댑터·쓰지 않는 읽기 ─────────────────────────────
def chunk(id_, doc, body, visibility="public"):
    return Chunk(chunk_id=id_, doc_id=doc, ordinal=0, text=body, visibility=visibility)


def fact():
    return TableFact(doc_id="d2", item="예산", value="77", value_text="77", unit="백만원")


async def grounds_of(scope, *, facts=False, lost=False, cited=("d1",)):
    said = [
        Sentence(text="가", evidence=list(cited), origin="llm"),
        Sentence(text="나", evidence=["c2", "d9"], origin="llm"),
        Sentence(text="다", evidence=[], origin="llm"),
    ]
    found = [Section(key="need", sentences=said), Section(key="line", sentences=said[:2])]
    cells = [SimpleNamespace(key="need", shape="lines"), SimpleNamespace(key="line", shape="line")]
    base = SimpleNamespace(
        doc=SimpleNamespace(version=2, cells=cells), raw=SimpleNamespace(sections=found)
    )
    snap = RetrievalSnapshot(
        query_hash="q",
        chunks=[chunk("c1", "d1", "첫 자료"), chunk("c2", "d2", "사내", "internal")],
        facts={"d2": [fact()]} if facts else {},
    )
    snap = None if lost else snap

    class Runs:
        async def status(self, owner, ref):
            return SimpleNamespace(scope=scope)

    port = ProposalGrounds(Runs(), lambda o, r: snap)
    assert port.handles("20260101000000-aaaaaaaa") and not port.handles("d-aaaaaaaaaaaa")
    return await port.grounds("o", "r", base)


async def test_proposal_grounds():
    out = await grounds_of("all")
    assert [g.text for g in out["s2:need:0"]] == ["첫 자료"]
    # "d9" 는 검색 기록에 없다 — 일부만 못 찾아도 무엇을 인용했는지 모르므로 사내로 본다
    assert out["s2:need:1"] == [Ground("사내", internal=True), Ground("", internal=True)]
    assert "s2:need:2" not in out
    assert [g.text for g in out["s2:line:0"]] == ["첫 자료", "사내", ""]  # 한 줄 칸은 문단 하나


async def test_guest_proposal_never_sees_internal_grounds():
    out = await grounds_of("public")
    assert "s2:need:1" not in out and [g.text for g in out["s2:line:0"]] == ["첫 자료"]


async def test_table_values_follow_their_document():
    out = await grounds_of("all", facts=True)
    assert any("77" in g.text and g.internal for g in out["s2:need:1"])
    out = await grounds_of("public", facts=True)
    assert "77" not in str(out)


def test_table_values_of_a_partly_internal_document_are_hidden():
    """한 자료에 공개 조각과 사내 조각이 섞였으면 표 값은 공용 계정에 보내지 않는다 — 공개 조각만
    인용했어도."""
    snap = RetrievalSnapshot(
        query_hash="q",
        chunks=[chunk("c1", "d2", "공개 글"), chunk("c2", "d2", "사내", "internal")],
        facts={"d2": [fact()]},
    )
    for ids in (["d2"], ["c1"]):
        assert [g.text for g in _texts(snap, ids, True)] == ["공개 글"]
        assert "77" in str(_texts(snap, ids, False))


async def test_citations_that_cannot_be_checked_count_as_internal():
    out = await grounds_of("all", lost=True)
    assert out["s2:need:0"] == [Ground("", internal=True)] and "s2:need:2" not in out
    assert await grounds_of("public", lost=True) == {}


async def test_one_missing_citation_makes_the_paragraph_internal():
    out = await grounds_of("all", cited=["d1", "d9"])
    assert out["s2:need:0"] == [Ground("첫 자료"), Ground("", internal=True)]
    assert await grounds_of("public", cited=["d1", "d9"]) == {
        "s2:need:0": [Ground("첫 자료")],
        "s2:line:0": [Ground("첫 자료")],
    }


def test_peek_writes_nothing(tmp_path):
    memos = FileEditMemo(lambda o, r: tmp_path)
    assert memos.peek("o", "r") == EditMemo() and list(tmp_path.iterdir()) == []
    memos.save("o", "r", EditMemo(rev=2, base_version=1))
    assert memos.peek("o", "r").rev == 2
    (path,) = tmp_path.iterdir()
    path.write_text("{깨진", "utf-8")
    assert memos.peek("o", "r") == EditMemo()
    assert [p.name for p in tmp_path.iterdir()] == [path.name]  # 옮기지도 고치지도 않는다
    assert path.read_text("utf-8") == "{깨진"


# ── 원래 글과 견주는 AI (ADR 0145) ─────────────────────────────
class Compare:
    """견주는 포트의 가짜 — said: 물음의 차례 → 다르다고 한 것. None 이면 답이 없다."""

    def __init__(self, said=()):
        self.said, self.asked = said, []

    async def compare(self, items):
        self.asked.append(list(items))
        if self.said is None:
            return {}
        said = dict(self.said)
        return {i: Compared(tuple(said.get(i, ())), frozenset(KINDS)) for i in range(len(items))}


SWAPPED = "선로 주변 배수 상태를 살피는 관리 체계를 구축한다."


def told(out):
    return [n.code for n in out.changes[0].notices]


async def test_doubts_are_shown_only_when_the_ai_sees_a_difference():
    ask = {"action": "custom", "instruction": "쉽게"}
    plain = await Desk([[SWAPPED]]).ask(**ask)
    assert "swapped_words" in told(plain)  # 견주지 않으면 모두 보인다
    same = Compare()
    out = await Desk([[SWAPPED]], compare=same).ask(**ask)
    assert told(out) == []
    assert len(same.asked) == 1  # 한 번 고칠 때 한 번 묻는다
    said = [Found("target", "관리 체계를", "점검 체계를")]
    out = await Desk([[SWAPPED]], compare=Compare({0: said})).ask(**ask)
    assert told(out) == ["ai_target"]  # 규칙의 의심은 AI 가 짚은 자리로 바뀐다


async def test_no_answer_from_the_comparing_ai_still_gives_the_text():
    d = Desk([[SWAPPED]], compare=Compare(None))
    out = await d.ask(action="custom", instruction="쉽게")
    assert out.status == "ok" and {"swapped_words", "not_compared"} <= set(told(out))


async def test_comparing_ai_never_sees_what_was_dropped_or_refused():
    port = Compare()
    out = await Desk([["점검 시간이 50% 줄어든다."]], compare=port).ask()
    assert out.status == "none" and port.asked == []
    assert (await Desk(None, compare=port).ask()).status == "failed" and port.asked == []


async def test_only_the_chosen_answer_is_compared():
    long = "선로 주변 배수 상태 점검 체계를 살펴 구축한다."
    port = Compare()
    await Desk([[long]], [["배수 점검 체계를 구축한다."]], compare=port).ask()
    (items,) = port.asked
    assert [i.sentence for i in items] == ["배수 점검 체계를 구축한다."]


async def test_request_that_was_not_followed_is_said():
    d = Desk([["배수 상태를 살피는 점검 체계를 구축한다."]])
    out = await d.ask(action="custom", instruction="이미 구축한 것으로 써 줘")
    assert out.notes == [edit_asks.NOT_DONE]
    d = Desk([["배수 상태를 살피는 점검 체계를 구축한다."]])
    out = await d.ask(action="custom", instruction="10자로 써 줘")
    (note,) = out.notes
    assert "요청(10자)" in note
    assert (await Desk([["배수 점검 체계를 구축한다."]]).ask()).notes == []


async def test_length_in_the_request_is_not_a_number_to_use():
    d = Desk([["배수 상태를 90자 간격으로 살핀다."]])
    out = await d.ask(action="custom", instruction="90자로 써 줘")
    assert out.status == "none" and out.changes[0].dropped[0].reason == "number"
