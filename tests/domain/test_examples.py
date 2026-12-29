"""예시 과제의 규칙 (ADR 0130) — 자료의 어떤 문제를 막는가, 화면 모양이 어떻게 나오는가."""

from __future__ import annotations

import pytest

from rra.domain.models.example import ExampleSource, ExamplesSettings
from rra.domain.models.form import FormSpec
from rra.domain.rules import examples as rules

FORM = FormSpec.model_validate(
    {
        "id": "sample_form",
        "number": "지어낸 별지 제1호서식",
        "name": "지어낸 서식",
        "regulation": "지어낸 규정",
        "sections": [
            {"key": "title", "title": "과제명", "kind": "text", "required": True},
            {"key": "body", "title": "내용", "kind": "paragraphs", "group": "1. 본문"},
            {"key": "memo", "title": "비고", "kind": "text"},
            {
                "key": "pick",
                "title": "유형",
                "kind": "choice",
                "options": [{"key": "a", "label": "가"}, {"key": "b", "label": "나"}],
            },
            {
                "key": "people",
                "title": "사람",
                "kind": "table",
                "columns": [{"key": "role", "title": "구분"}, {"key": "name", "title": "성명"}],
            },
            {
                "key": "cost",
                "title": "금액",
                "kind": "table",
                "columns": [{"key": "amount", "title": "금액"}],
                "rows": [{"key": "x", "title": "장비"}, {"key": "y", "title": "여비"}],
            },
            {"key": "reviewer", "title": "검토자", "kind": "text"},
            {"key": "seal", "title": "서명", "kind": "blank"},
        ],
    }
)
FORMS = {"sample_form": FORM}
CFG = ExamplesSettings.model_validate(
    {
        "enabled": True,
        "notice": "모두 지어낸 것",
        "blank_note": "비워 둠",
        "empty_note": "빈칸",
        "blank_columns": ["name"],
        "kinds": [
            {
                "kind": "paper",
                "label": "문서",
                "form": "sample_form",
                "title_key": "title",
                "blank": ["reviewer"],
            },
            {"kind": "extra", "label": "덧붙임"},
        ],
    }
)
VALUES = {
    "title": "[지어낸 예시] 과제",
    "body": ["첫 문단", "둘째 문단"],
    "pick": ["b"],
    "people": [{"role": "책임"}],
    "cost": {"y": {"amount": "10"}},
}


def source(*, title="[지어낸 예시] 과제", drop=(), more=None, sections=None, **values):
    merged = {k: v for k, v in {**VALUES, **values}.items() if k not in drop}
    documents = {
        "paper": {"values": merged},
        "extra": {"sections": sections or [{"title": "글", "lines": ["한 줄"]}]},
        **(more or {}),
    }
    return ExampleSource.model_validate(
        {
            "id": "sample",
            "title": title,
            "summary": "소개",
            "documents": {k: v for k, v in documents.items() if v is not None},
        }
    )


def test_good_source_has_no_problem():
    assert rules.settings_problems(CFG, FORMS) == []
    assert rules.problems(source(), CFG, FORMS) == []


@pytest.mark.parametrize(
    ("made", "said"),
    [
        (source(title="과제"), "제목에 '지어낸 예시' 표시가 없습니다"),
        (source(**{"title_": 0}), "title_"),
        (source(more={"extra": None}), "문서가 없습니다: extra"),
        (source(more={"other": {"sections": []}}), "설정에 없는 문서입니다: other"),
        (source(more={"paper": {"values": {}}}), "필수 항목이 비었습니다: title"),
        (source(more={"paper": {"values": {"title": "과제"}}}), "과제명 칸에"),
        (source(reviewer="지어낸 사람"), "비워 두는 칸에 값이 있습니다: reviewer"),
        (source(seal="서명함"), "비워 두는 칸에 값이 있습니다: seal"),
        (
            source(people=[{"role": "책임", "name": "지어낸 사람"}]),
            "비워 두는 열에 값이 있습니다: people.name",
        ),
        (source(pick=["c"]), "pick"),
        (source(people=[{"없는열": "값"}]), "people"),
        (source(more={"extra": {}}), "내용이 없습니다"),
        (source(more={"extra": {"values": {"a": "b"}}}), "values 를 쓰지 않습니다"),
        (source(sections=[{"title": "빈 것"}]), "빈 구획입니다: 빈 것"),
        (
            source(sections=[{"title": "표", "table": {"columns": ["가", "나"], "rows": [["1"]]}}]),
            "칸 수가 열 수와 다릅니다: 표",
        ),
    ],
)
def test_problems_are_named_and_block_the_view(made, said):
    found = rules.problems(made, CFG, FORMS)
    assert any(said in p for p in found), found
    with pytest.raises(rules.ExampleInvalid):
        rules.build_view(made, CFG, FORMS)


@pytest.mark.parametrize(
    ("kinds", "said"),
    [
        ([], "문서 종류(kinds)가 없습니다"),
        ([{"kind": "a", "label": "가"}] * 2, "겹칩니다"),
        ([{"kind": "a", "label": "가", "form": "none"}], "등록되지 않은 서식"),
        ([{"kind": "a", "label": "가", "form": "sample_form"}], "서식에 없는 항목"),
        (
            [
                {
                    "kind": "a",
                    "label": "가",
                    "form": "sample_form",
                    "title_key": "title",
                    "blank": ["nope"],
                }
            ],
            "서식에 없는 항목입니다: 'nope'",
        ),
        ([{"kind": "a", "label": "가", "blank": ["x"]}], "서식(form)이 있을 때만"),
    ],
)
def test_settings_problems(kinds, said):
    cfg = ExamplesSettings.model_validate({"kinds": kinds})
    assert any(said in p for p in rules.settings_problems(cfg, FORMS))


def test_switch_is_off_without_a_settings_file():
    assert ExamplesSettings().enabled is False


def test_view_is_neutral_and_marked():
    view = rules.build_view(source(), CFG, FORMS)
    assert (view.mark, view.notice) == ("지어낸 예시", "모두 지어낸 것")
    paper, extra = view.documents
    assert [d.title for d in view.documents] == ["[지어낸 예시] 문서", "[지어낸 예시] 덧붙임"]
    assert (paper.form, extra.form) == ("지어낸 별지 제1호서식", "")
    by = {s.title: s for s in paper.sections}
    assert [s.title for s in paper.sections] == [s.title for s in FORM.sections]
    assert (by["내용"].kind, by["내용"].lines) == ("paragraphs", ("첫 문단", "둘째 문단"))
    assert by["내용"].group == "1. 본문"
    assert (by["비고"].text, by["비고"].note) == ("", "빈칸")
    assert [(o.label, o.checked) for o in by["유형"].options] == [("가", False), ("나", True)]
    assert by["사람"].table.rows == (("책임", ""),)
    assert by["사람"].table.row_titles is False
    assert by["사람"].note == "성명: 비워 둠"  # 비워 두는 열의 안내
    assert by["금액"].note == ""
    # 정해진 행이 있는 표는 행 이름이 첫 열
    assert by["금액"].table.columns == ("구분", "금액")
    assert by["금액"].table.rows == (("장비", ""), ("여비", "10"))
    assert by["금액"].table.row_titles is True
    assert {t: (by[t].kind, by[t].note) for t in ("검토자", "서명")} == {
        "검토자": ("blank", "비워 둠"),
        "서명": ("blank", "비워 둠"),
    }
    assert extra.sections[0].lines == ("한 줄",)


def test_view_shows_an_untouched_choice_as_unchecked():
    view = rules.build_view(source(drop=("pick",)), CFG, FORMS)
    pick = next(s for s in view.documents[0].sections if s.title == "유형")
    assert pick.kind == "choice" and not any(o.checked for o in pick.options)
