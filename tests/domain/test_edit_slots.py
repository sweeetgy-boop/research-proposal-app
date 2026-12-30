"""칸 표로 읽고 되돌리기 (ADR 0136) — 순수 규칙. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import copy

import pytest

from rra.composition import build_forms
from rra.domain.models.edit_doc import CellState, EditAllow, EditCell, EditParagraph, EditRun
from rra.domain.models.form import FormColumn, FormRow, FormSection
from rra.domain.models.patents import PatentsSettings
from rra.domain.models.project import WorkDoc
from rra.domain.rules import edit_slots as slots
from rra.domain.rules import edit_tables as tables
from rra.domain.rules import patents as pat
from rra.domain.rules.edit_cells import CellRules
from rra.domain.rules.edit_slots import Layout, Slot, SlotMissing
from tests.entrypoints.editor_doc_cases import CASES

LINES = FormSection(key="body", title="본문", kind="paragraphs")


def allow(shape):
    kind = {"table": "table", "choice": "choice"}.get(shape, "paragraph")
    return EditAllow(blocks=(kind,), max_blocks=1 if shape == "line" else 50)


def p(text: str, ref: str = "n:1", **kw) -> EditParagraph:
    return EditParagraph(id=ref, runs=[EditRun(text=text)], **kw)


def run(layout: Layout, patches, version=1):
    now = {c.key: c for c in slots.cells(layout, version, allow)}
    return slots.apply(layout, version, now, patches)


def doc(kind: str, content=None) -> WorkDoc:
    case = CASES[kind]
    return WorkDoc(
        id="d-0123456789ab",
        user="staff:aaaaaaaaaaaa",
        project_id="p-0123456789ab",
        kind=kind,
        form_id=case.form_id,
        title="지어낸 문서",
        content=content or case.content,
        meta=case.meta,
        created_at="2026-12-20T00:00:00Z",
        updated_at="2026-12-20T00:00:00Z",
    )


# ── 자리 ──────────────────────────────────────────────────
def test_put_changes_only_that_place():
    content = {"a": {"b": 1}, "list": [{"key": "x", "v": 1}, {"key": "y", "v": 2}], "c": [3]}
    before = copy.deepcopy(content)
    made = slots.put(content, ("list", ("key", "y"), "v"), 9)
    assert content == before
    assert made["list"] == [{"key": "x", "v": 1}, {"key": "y", "v": 9}]
    assert made["a"] is content["a"] and made["list"][0] is content["list"][0]
    assert slots.get(made, ("list", ("key", "y"), "v")) == 9
    assert slots.put({}, ("sections", "title"), ["글"]) == {"sections": {"title": ["글"]}}


@pytest.mark.parametrize("path", [("none",), ("list", ("key", "z")), ("a", "b", "c")])
def test_a_missing_place_is_said(path):
    with pytest.raises(SlotMissing):
        slots.get({"a": {"b": 1}, "list": []}, path)


def test_an_item_that_is_not_there_is_never_made():
    with pytest.raises(SlotMissing):
        slots.put({"list": [{"key": "x"}]}, ("list", ("key", "z"), "v"), 1)


def test_filled_writes_the_empty_value_of_open_cells_only():
    closed = FormSection(key="sign", title="서명", kind="blank")
    layout = Layout(
        content={"v": {}},
        slots=(
            Slot(LINES, path=("v", "body")),
            Slot(closed, path=("v", "sign"), state=CellState.SIGNATURE),
        ),
    )
    assert slots.filled(layout) == {"v": {"body": []}} and layout.content == {"v": {}}


# ── 읽기 ──────────────────────────────────────────────────
@pytest.mark.parametrize("raw", [{"a": 1}, [{"b": 1}]])
def test_a_value_of_another_shape_is_locked_not_emptied(raw):
    layout = Layout(content={"body": raw}, slots=(Slot(LINES, path=("body",)),))
    cell = slots.cells(layout, 1, allow)[0]
    assert cell.state is CellState.FIXED and cell.reason and cell.blocks == []
    assert run(layout, {"body": [p("덮어쓰는 글")]}).content == {"body": raw}


def test_a_slot_only_narrows_the_limits():
    layout = Layout(
        content={"body": []}, slots=(Slot(LINES, path=("body",), max_blocks=3, max_chars=10**6),)
    )
    got = slots.cells(layout, 1, allow)[0].allow
    assert got.max_blocks == 3 and got.max_chars == allow("lines").max_chars


# ── 되돌리기 ──────────────────────────────────────────────
def test_untouched_places_are_the_very_same_objects():
    layout = Layout(
        content={"body": ["하나다."], "other": {"깊은": ["값"]}},
        slots=(Slot(LINES, path=("body",)),),
    )
    made = run(layout, {"body": [p("고쳤다.", "s1:body:0")]})
    assert made.content["other"] is layout.content["other"]
    assert made.content["body"] == ["고쳤다."] and list(made.cells) == ["body"]
    same = run(layout, {"body": [p("하나다.", "s1:body:0")]})
    assert same.cells == {} and same.content == layout.content


def test_what_the_rule_would_erase_is_erased_first_and_told():
    layout = Layout(
        content={"body": []},
        slots=(Slot(LINES, path=("body",), clean=lambda _, t: t.replace("[1]", "").strip()),),
    )
    made = run(layout, {"body": [p("글이다 [1]"), p("[1]", "n:2"), p("띄어쓰기만 ", "n:3")]})
    assert made.content["body"] == ["글이다", "띄어쓰기만"]
    assert [(n.code, n.block) for n in made.notices] == [
        ("text_cleaned", "n:1"),
        ("text_cleaned", "n:2"),
    ]
    # 화면은 이 글로 바꿔 보인다 — 지운 뒤에 저장된 글이어야 한다
    assert [n.text for n in made.notices] == ["글이다", ""]


def test_sources_follow_and_are_never_invented():
    codec = slots.sourced(lambda raw: ["".join(f"[{n}]" for n in s["sources"]) for s in raw or []])
    raw = [
        {"text": "앞의 문장은 여기에 있다.", "sources": [2, 1]},
        {"text": "뒤의 문장은 저기에 있다.", "sources": [3]},
    ]
    layout = Layout(content={"body": raw}, slots=(Slot(LINES, path=("body",), codec=codec),))
    made = run(
        layout,
        {
            "body": [
                p("뒤의 문장은 저기에 있다.", "s1:body:1"),
                p("앞의 문장은", "s1:body:0"),
                p("여기에 있다.", "n:5", split_from="s1:body:0"),
                p("새 문장이다.", "n:6"),
                p("모르는 문단이다.", "s9:body:0", mark="[1]"),
            ]
        },
    )
    assert [s["sources"] for s in made.content["body"]] == [[3], [1, 2], [1, 2], [], []]
    assert [b.mark for b in made.cells["body"]] == ["[3]", "[1][2]", "[1][2]", "", ""]


def test_owned_rows_stay_with_their_owner():
    section = FormSection(
        key="cmp",
        title="대비",
        kind="table",
        columns=(FormColumn(key="a", title="가"), FormColumn(key="b", title="나")),
        rows=(FormRow(key="r1", title="하나"), FormRow(key="r2", title="둘")),
    )
    codec = slots.owned_rows("ref", ["p1", "p2"])
    raw = [{"ref": "p2", "a": "둘의 글"}]
    layout = Layout(content={"cmp": raw}, slots=(Slot(section, path=("cmp",), codec=codec),))
    table = slots.cells(layout, 1, allow)[0].blocks[0]
    assert [r.cells for r in table.rows] == [{}, {"a": "둘의 글"}]
    table.rows[0].cells["b"] = "하나의 글"
    made = run(layout, {"cmp": [table]})
    assert made.content["cmp"] == [{"ref": "p1", "b": "하나의 글"}, {"ref": "p2", "a": "둘의 글"}]


# ── 칸 표 ─────────────────────────────────────────────────
FORMS = build_forms()
LAYOUTS = {
    "report": tables.report_layout(FORMS),
    "feasibility_review": tables.review_layout(FORMS["standard_annex02"]),
    "refined_proposal": tables.refined_layout(FORMS["bylaw_annex02"]),
    "trend_report": tables.trend_layout,
    "prior_art": tables.prior_art_layout,
    "invention_disclosure": tables.disclosure_layout,
    "patent_spec": tables.spec_layout(PatentsSettings()),
    "promo": tables.promo_layout,
    "slides": tables.slides_layout,
}


def test_every_work_document_has_a_table_here():
    assert set(LAYOUTS) == set(CASES)


@pytest.mark.parametrize("kind", sorted(LAYOUTS))
def test_reading_changes_nothing_and_open_cells_have_a_place(kind):
    made = doc(kind)
    before = copy.deepcopy(made.content)
    layout = LAYOUTS[kind](made)
    cells = slots.cells(layout, 1, allow)
    assert layout.readable and made.content == before
    keys = [c.key for c in cells]
    assert len(keys) == len(set(keys))
    for slot in layout.slots:
        assert (slot.state is CellState.EDITABLE) <= bool(slot.path), slot.section.key
        assert slot.state is CellState.EDITABLE or slot.reason, slot.section.key
    everything = {c.key: c.blocks for c in cells}
    assert run(layout, everything).cells == {}


@pytest.mark.parametrize("kind", ["trend_report", "prior_art", "patent_spec", "promo", "slides"])
def test_a_document_the_rules_cannot_read_is_closed(kind):
    assert LAYOUTS[kind](doc(kind, {"ai": "깨짐"})).readable is False


def test_a_report_without_a_form_uses_the_report_form():
    made = doc("report").model_copy(update={"form_id": None})
    keys = [s.section.key for s in LAYOUTS["report"](made).slots]
    assert keys == [s.key for s in FORMS["bylaw_annex06"].sections]


def test_a_reason_given_by_the_document_wins():
    section = FormSection(key="grade", title="등급", kind="blank")
    slot = tables.form_slots([section], CellRules(reasons={"grade": "검토자가 정합니다."}))[0]
    assert slot.reason == "검토자가 정합니다." and slot.state is not CellState.EDITABLE


# ── 청구항 ────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("line", "want"),
    [
        ("감지부를 둔 장치.", ("independent", None, "감지부를 둔 장치.")),
        ("제1항에 있어서, 덮개를 둔 장치.", ("dependent", 1, "덮개를 둔 장치.")),
        ("제 12 항에 있어서 덮개를 둔 장치.", ("dependent", 12, "덮개를 둔 장치.")),
    ],
)
def test_a_claim_line_reads_back_as_written(line, want):
    assert pat.read_claim(line) == want


@pytest.mark.parametrize(
    "line", ["제1항 또는 제2항에 있어서, 덮개를 둔 장치.", "장치로서 제1항에 있어서, 덮개를 둔 것."]
)
def test_other_ways_of_citing_are_not_guessed(line):
    assert pat.read_claim(line)[:2] == ("independent", None)


# ── 무엇이 달라지는지 말하기 ────────────────────────────────
def lines_cell(*lines: str, title="목적") -> EditCell:
    blocks = [p(t, f"n:{i}") for i, t in enumerate(lines)]
    return EditCell(key="goal", title=title, state=CellState.EDITABLE, shape="lines", blocks=blocks)


@pytest.mark.parametrize(
    ("wrote", "made", "says"),
    [
        (("가  나",), ("가 나",), "목적: “가  나” 부근의 띄어쓰기가 바뀝니다."),
        (("물이 5센티 찬다",), ("물이 5cm 찬다",),
         "목적: “물이 5센티 찬다”이(가) “물이 5cm 찬다”(으)로 바뀝니다."),
        (("첫째다.", "둘째다."), ("첫째다.",), "목적: “둘째다.”이(가) 빠집니다."),
        (("첫째다.",), (), "목적: “첫째다.”이(가) 빠집니다."),
        (("가",), ("가", "나"), "목적: 줄이나 꾸밈이 바뀝니다."),
        (("앞말이 아주아주 길게 이어지는 문장의 끝이 다",),
         ("앞말이 아주아주 길게 이어지는 문장의 끝이다",),
         "목적: “…이어지는 문장의 끝이 다” 부근의 띄어쓰기가 바뀝니다."),
    ],
)  # fmt: skip
def test_it_says_what_would_change(wrote, made, says):
    assert slots.altered([(lines_cell(*wrote), lines_cell(*made))]) == says


def test_many_changed_cells_are_counted_not_listed():
    pair = (lines_cell("가"), lines_cell("나"))
    said = slots.altered([pair] * (slots.MAX_TOLD + 2))
    assert said.count("목적:") == slots.MAX_TOLD and said.endswith("그 밖에 2칸")


def test_a_one_line_value_is_squeezed_before_it_is_shown_as_saved():
    """한 줄 항목은 값의 모양이 띄어쓰기를 하나로 만든다 — 저장한 뒤 알게 되지 않게 먼저 맞춘다."""
    section = FormSection(key="title", title="제목", kind="text")
    layout = Layout(content={"title": "가"}, slots=(Slot(section, path=("title",)),))
    done = run(layout, {"title": [p("가  나\u00a0 다")]})
    assert done.content["title"] == "가 나 다"
    assert [b.runs[0].text for b in done.cells["title"]] == ["가 나 다"]
    assert done.notices == []


def test_the_same_bullet_keeps_its_stored_item():
    """글만 고치는 목록 — 같은 글은 저장된 항목(딸린 값까지)이고 바뀐 글만 새 항목이다."""
    raw = [
        {"text": "가", "basis": "p1"},
        {"text": "가", "basis": "p2"},
        {"text": "나", "basis": "p3"},
    ]
    made = slots.TEXTS.write(raw, ["나", "가", "다", "가"], []).raw
    assert made == [raw[2], raw[0], {"text": "다"}, raw[1]]


# ── 거절된 까닭에 덧붙일 말 ──────────────────────────────────────
def test_advice_is_only_for_the_changed_cell_the_message_names():
    def slot(key, title, refused):
        return Slot(FormSection(key=key, title=title, kind="paragraphs"), (key,), refused=refused)

    layout = Layout(
        {},
        (slot("a", "요약", "요약 안내"), slot("b", "시사점", "시사점 안내"), slot("c", "목록", "")),
    )
    said = "'시사점' 칸의 글을 저장할 수 없습니다."
    assert slots.advice(layout, ["a", "b"], said) == "시사점 안내"
    for keys, message in (
        (["a"], said),  # 고치지 않은 칸
        (["a", "b"], "저장할 수 없습니다."),  # 어느 칸인지 말하지 않았다
        (["b"], "시사점을 저장할 수 없습니다."),  # 칸 이름은 따옴표 안에 있다
        (["c"], "'목록' 칸"),  # 덧붙일 말이 없는 칸
    ):
        assert slots.advice(layout, keys, message) == ""
