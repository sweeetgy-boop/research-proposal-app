"""서식 등록 정보의 도메인 규칙 (ADR 0090) — 등록 정보 검증·값의 모양·필수 누락·이어받기·blank."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from rra.domain.models.form import FormAnchor, FormSpec
from rra.domain.rules import forms
from tests.form_helpers import spec_of


def _section(**over):
    return {"key": "a", "title": "가", "kind": "text", **over}


def _spec(sections, **over) -> FormSpec:
    return spec_of(sections=sections, inherits=over.pop("inherits", []), **over)


# ── 등록 정보의 모양 (모델) ─────────────────────────────────
def test_spec_rejects_unknown_keys_and_bad_names():
    with pytest.raises(ValidationError):
        spec_of(extra_key=1)
    with pytest.raises(ValidationError):
        _spec([_section(surprise=True)])
    with pytest.raises(ValidationError):
        _spec([_section(key="Bad-Key")])
    with pytest.raises(ValidationError):
        spec_of(id="../etc")
    with pytest.raises(ValidationError):
        spec_of(original="../secret.hwpx")
    with pytest.raises(ValidationError):
        spec_of(sections=[])


@pytest.mark.parametrize("tail", ["\n", "\r\n", " ", "\x00"])
def test_identifiers_do_not_let_a_trailing_newline_through(tail):
    """`^…$` 는 끝의 줄바꿈 앞에서도 맞는다 — 식별자는 처음부터 끝까지 맞아야 한다."""
    from rra.domain.models.form import is_form_id

    assert is_form_id("abc") and not is_form_id("abc" + tail)
    with pytest.raises(ValidationError):
        spec_of(id="test_form" + tail)
    with pytest.raises(ValidationError):
        spec_of(original="test_form_original.hwpx" + tail)
    with pytest.raises(ValidationError):
        spec_of(doc_kind="proposal" + tail)
    with pytest.raises(ValidationError):
        _spec([_section(key="a" + tail)])
    with pytest.raises(ValidationError):
        _spec([_section()], inherits=[{"from": "proposal" + tail, "map": {"title": "a"}}])
    with pytest.raises(ValidationError):
        _spec([_section()], inherits=[{"from": "proposal", "map": {"title" + tail: "a"}}])


def test_titles_stay_short_so_regulation_text_is_not_copied():
    with pytest.raises(ValidationError, match="80자"):
        _spec([_section(title="가" * 81)])


@pytest.mark.parametrize(
    "anchor",
    [
        {},  # 머리글도 주소도 없다
        {"label": "가", "table": 0, "row": 0},  # 둘 다
        {"table": 0},  # 표 순번만 — 행이 없다
        {"label": "가", "col": 1},  # 열만
        {"label": "가", "until": "나"},  # until 은 same 일 때만
        {"label": "가", "fill": "right", "take": 1},  # take 는 after 일 때만
    ],
)
def test_anchor_must_pick_one_way(anchor):
    with pytest.raises(ValidationError):
        FormAnchor.model_validate(anchor)


def test_anchor_address_can_ride_on_a_label():
    anchor = FormAnchor.model_validate({"label": "머리", "row": 2, "col": 1})
    assert anchor.by_address and anchor.table is None
    assert not FormAnchor.model_validate({"label": "머리"}).by_address


# ── 등록 정보 검증 (규칙) ───────────────────────────────────
def test_valid_spec_has_no_problems():
    spec = spec_of()
    assert forms.spec_problems(spec) == []
    assert forms.check_spec(spec) is spec


@pytest.mark.parametrize(
    ("sections", "inherits", "needle"),
    [
        ([_section(), _section()], [], "항목 key 가 겹칩니다: a"),
        ([_section(kind="table")], [], "열(columns)이 없습니다"),
        (
            [
                _section(
                    kind="table",
                    columns=[{"key": "x", "title": "엑스"}, {"key": "x", "title": "또"}],
                )
            ],
            [],
            "열 key 가 겹칩니다: x",
        ),
        ([_section(kind="choice")], [], "선택지(options)가 없습니다"),
        ([_section(columns=[{"key": "x", "title": "엑스"}])], [], "kind: table 에만"),
        ([_section(kind="blank", required=True)], [], "필수(required)가 될 수 없습니다"),
        (
            [_section(kind="paragraphs", anchor={"label": "가", "fill": "same"})],
            [],
            "same·before 를 쓸 수 없습니다",
        ),
        ([_section(anchor={"label": "가", "row": 1})], [], "col 이 없습니다"),
        (
            [_section(kind="choice", mark="cell", options=[{"key": "y", "label": "네"}])],
            [],
            "선택지마다 anchor",
        ),
        ([_section()], [{"from": "proposal", "map": {"title": "nope"}}], "대상 항목이 없습니다"),
        (
            [_section(kind="blank")],
            [{"from": "proposal", "map": {"title": "a"}}],
            "비워 두는 칸에는 옮길 수 없습니다",
        ),
    ],
)
def test_spec_problems_are_reported(sections, inherits, needle):
    spec = _spec(sections, inherits=inherits)
    problems = forms.spec_problems(spec)
    assert any(needle in p for p in problems), problems
    with pytest.raises(forms.FormSpecError):
        forms.check_spec(spec)


def test_form_fill_spec_needs_an_original_file_name():
    assert any("original" in p for p in forms.spec_problems(spec_of(original="")))
    assert forms.spec_problems(spec_of(original="", renderer="outline")) == []


def test_registry_checks_ids_doc_kinds_and_inherit_sources():
    proposal = _spec([_section(key="title")], id="src_form", doc_kind="proposal")
    review = spec_of()  # proposal 의 title·objective 를 이어받는다
    problems = forms.registry_problems({"src_form": proposal, "test_form": review})
    assert problems == ["test_form: 이어받기(proposal) 원본 항목이 src_form 에 없음: objective"]

    clash = _spec([_section()], id="other", doc_kind="feasibility_review")
    problems = forms.registry_problems({"test_form": review, "other": clash, "x": clash})
    assert any("등록 이름과 id 가 다릅니다" in p for p in problems)
    assert any("문서 종류 feasibility_review" in p for p in problems)
    with pytest.raises(forms.FormSpecError):
        forms.check_registry({"x": clash})


def test_inherit_from_a_doc_kind_without_a_form_is_allowed():
    assert forms.registry_problems({"test_form": spec_of()}) == []


# ── 값의 모양 ──────────────────────────────────────────────
def test_normalize_shapes_every_kind_and_fills_missing_with_blanks():
    spec = spec_of()
    out = forms.normalize(
        spec,
        {
            "title": "  시험\n과제  ",
            "background": "첫 줄\n\n둘째 줄",
            "review": ["하나", " ", "둘\n셋"],
            "field": "technology",
            "prior": [{"org": " 기관 ", "content": ""}, {}, {"use": 3}, {}],
        },
    )
    assert out["title"] == "시험 과제"
    assert out["background"] == ["첫 줄", "둘째 줄"]
    assert out["review"] == ["하나", "둘", "셋"]
    assert out["field"] == ["technology"]
    assert out["prior"] == [{"org": "기관"}, {}, {"use": "3"}]  # 끝의 빈 행은 없는 것
    assert out["objective"] == [] and out["project"] == "" and out["task_type"] == []
    assert list(out) == spec.keys()


def test_blank_sections_stay_blank_whatever_comes_in():
    spec = spec_of()
    out = forms.normalize(spec, {"grade": "A", "sign": ["홍길동"]})
    assert out["grade"] == "" and out["sign"] == ""
    assert forms.blank_keys(spec) == ["grade", "sign"]
    assert forms.normalize_value(spec.section("grade"), {"any": "thing"}) == ""


@pytest.mark.parametrize(
    "values",
    [
        {"nope": "x"},  # 모르는 항목
        {"field": "sales"},  # 모르는 선택지
        {"field": ["management", "technology"]},  # 하나만 고르는 항목
        {"prior": [{"budget": "1"}]},  # 모르는 열
        {"prior": "표가 아님"},
        {"title": {"a": 1}},
        {"title": True},
    ],
)
def test_normalize_rejects_values_that_do_not_fit(values):
    with pytest.raises(forms.FormValueError):
        forms.normalize(spec_of(), values)


def test_fixed_row_table_accepts_rows_by_key_and_never_grows():
    section = {
        "key": "budget",
        "title": "총괄표",
        "kind": "table",
        "rows": [{"key": "labor", "title": "인건비"}, {"key": "direct", "title": "직접비"}],
        "columns": [{"key": "amount", "title": "금액"}],
    }
    spec = _spec([section])
    out = forms.normalize(spec, {"budget": {"direct": {"amount": "30"}}})
    assert out["budget"] == [{}, {"amount": "30"}]
    with pytest.raises(forms.FormValueError, match="모르는 행"):
        forms.normalize(spec, {"budget": {"etc": {"amount": "1"}}})
    with pytest.raises(forms.FormValueError, match="행이 너무 많습니다"):
        forms.normalize(spec, {"budget": [{"amount": "1"}] * 3})


def test_multiple_choice_keeps_registered_order():
    section = _section(
        kind="choice",
        multiple=True,
        options=[{"key": "x", "label": "엑스"}, {"key": "y", "label": "와이"}],
    )
    assert forms.normalize(_spec([section]), {"a": ["y", "x", "y"]})["a"] == ["x", "y"]


# ── 필수 누락 ──────────────────────────────────────────────
def test_missing_required_lists_empty_required_items_in_order():
    spec = spec_of()
    assert forms.missing_required(spec, {}) == ["title", "background"]
    assert forms.missing_required(spec, {"title": " ", "background": ["  "]}) == [
        "title",
        "background",
    ]
    assert forms.missing_required(spec, {"title": "과제", "background": "배경"}) == []


def test_required_table_is_missing_when_all_rows_are_empty():
    section = _section(kind="table", required=True, columns=[{"key": "x", "title": "엑스"}])
    spec = _spec([section])
    assert forms.missing_required(spec, {"a": [{}, {"x": " "}]}) == ["a"]
    assert forms.missing_required(spec, {"a": [{"x": "1"}]}) == []


# ── 이어받기 ───────────────────────────────────────────────
def test_carry_over_moves_mapped_items_and_leaves_the_rest_blank():
    spec = spec_of()
    out = forms.carry_over(
        spec,
        {"proposal": {"title": "시험 과제", "objective": ["목적 하나.", "목적 둘."], "etc": "x"}},
    )
    assert out["title"] == "시험 과제"
    assert out["objective"] == ["목적 하나.", "목적 둘."]
    assert out["background"] == [] and out["prior"] == [] and out["grade"] == ""
    assert list(out) == spec.keys()


def test_carry_over_without_sources_is_all_blank():
    spec = spec_of()
    blank = {s.key: forms.empty_value(s) for s in spec.sections}
    assert forms.carry_over(spec, {}) == blank
    assert forms.carry_over(spec, None) == blank
    assert forms.carry_over(spec, {"proposal": {}, "other": {"title": "딴 문서"}}) == blank


def test_carry_over_never_invents_values_for_mismatched_shapes():
    spec = spec_of()
    out = forms.carry_over(spec, {"proposal": {"title": {"nested": 1}, "objective": 12}})
    assert out["title"] == ""  # 글이 아닌 값은 옮기지 않는다
    assert out["objective"] == ["12"]


def test_carry_over_joins_paragraph_sources_and_keeps_first_for_text():
    sections = [
        _section(key="reason", kind="paragraphs"),
        _section(key="name"),
        _section(
            key="kind",
            kind="choice",
            options=[{"key": "basic", "label": "기초"}, {"key": "applied", "label": "응용"}],
        ),
        _section(key="rows", kind="table", columns=[{"key": "org", "title": "기관"}]),
        _section(key="sign", kind="blank"),
    ]
    inherits = [
        {
            "from": "proposal",
            "map": {
                "policy": "reason",
                "tech": "reason",
                "title": "name",
                "task_type": "kind",
                "prior": "rows",
            },
        },
        {"from": "plan", "map": {"title": "name", "extra": "reason"}},
    ]
    spec = _spec(sections, inherits=inherits)
    out = forms.carry_over(
        spec,
        {
            "proposal": {
                "policy": ["정책 문장."],
                "tech": ["기술 문장.", "정책 문장."],
                "title": "",
                "task_type": ["applied", "unknown"],
                "prior": [{"org": "기관1", "budget": "9"}, "잘못된 행"],
            },
            "plan": {"title": "계획 제목", "extra": "덧붙임"},
        },
    )
    assert out["reason"] == ["정책 문장.", "기술 문장.", "덧붙임"]  # 차례로 잇고 같은 문장은 한 번
    assert out["name"] == "계획 제목"  # 앞 원본이 비어 다음 원본에서
    assert out["kind"] == ["applied"]  # 모르는 선택지는 버린다
    assert out["rows"] == [{"org": "기관1"}]  # 모르는 열·잘못된 행은 버린다
    assert out["sign"] == ""
