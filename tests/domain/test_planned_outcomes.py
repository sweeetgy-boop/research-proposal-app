"""보고서의 "계획했던 성과" 묶기와 내보낼 분야 칸 (ADR 0124). 자료는 지어낸 것이다."""

from __future__ import annotations

import pytest
import yaml

from rra.domain.models.outcome_kinds import DEFAULT_KINDS
from rra.domain.models.outcomes import OutcomesContent, OutcomesSettings
from rra.domain.rules.planned_outcomes import GROUP_LABELS, lost_choice, planned_outcomes
from rra.domain.rules.report_phase import with_confirmed_field
from tests.fakes_reports import report_spec

with open("config/outcomes.yaml", encoding="utf-8") as _f:
    KINDS = OutcomesSettings.model_validate(yaml.safe_load(_f)).kinds
SPEC = report_spec()


def content(chosen=(), more_chosen=(), *, patent="배수 감지 장치", manual="배수 점검 매뉴얼"):
    def more(kind, label, title):
        return {"id": f"{kind}-1", "kind": kind, "kind_label": label, "title": title}

    return OutcomesContent.model_validate(
        {
            "candidates": [
                {"id": "patent-1", "branch": "patent", "title": patent},
                {"id": "paper-1", "branch": "paper", "title": "배수 판독 논문"},
            ],
            "chosen": list(chosen),
            "more": [
                more("manual", "옛 매뉴얼 이름", manual),
                more("software", "컴퓨터 프로그램", "배수 판독 프로그램"),
                more("prototype", "시제품·장치", "배수 감지 장치"),
                more("utility_design", "실용신안·디자인", "감지기 덮개"),
                more("gone_kind", "교육 영상", "배수 교육 영상"),
            ],
            "more_chosen": list(more_chosen),
        }
    )


def shape(groups):
    return {g.label: [(i.title, i.kind_label) for i in g.items] for g in groups}


ALL_MORE = ("gone_kind-1", "utility_design-1", "prototype-1", "software-1", "manual-1")


def test_chosen_ones_go_to_the_four_report_cells_in_order():
    got = planned_outcomes([content(("paper-1", "patent-1"), ALL_MORE)], KINDS)
    assert [g.key for g in got] == list(GROUP_LABELS)
    assert all(SPEC.section(key) is not None for key in GROUP_LABELS)  # 별지 제6호의 칸
    assert shape(got) == {
        "지식재산권": [
            ("배수 감지 장치", "특허"),
            ("배수 판독 프로그램", "컴퓨터 프로그램"),
            ("감지기 덮개", "실용신안·디자인"),
        ],
        "논문": [("배수 판독 논문", "논문")],
        "시제품": [("배수 감지 장치", "시제품·장치")],  # 종류가 다르면 제목이 같아도 다른 성과
        # 이름은 지금 설정의 것, 설정에서 빠진 종류는 받을 때의 이름으로 맨 뒤
        "기타성과": [("배수 점검 매뉴얼", "매뉴얼·지침"), ("배수 교육 영상", "교육 영상")],
    }


def test_only_chosen_ones_and_nothing_when_none():
    assert planned_outcomes([content()], KINDS) == []
    assert planned_outcomes([], KINDS) == []
    assert shape(planned_outcomes([content((), ("manual-1",))], KINDS)) == {
        "기타성과": [("배수 점검 매뉴얼", "매뉴얼·지침")]
    }
    # 다른 칸의 번호로는 고른 것이 되지 않는다
    assert planned_outcomes([content(("manual-1",), ("patent-1",))], KINDS) == []


def test_every_document_is_merged_and_the_same_title_shows_once():
    new = content(("patent-1",), ("manual-1",))
    old = content(("patent-1", "paper-1"), ("manual-1",), patent="배수  감지·장치", manual="새 책")
    assert shape(planned_outcomes([new, old], KINDS)) == {
        "지식재산권": [
            ("배수 감지 장치", "특허")
        ],  # 띄어쓰기·가운뎃점만 다르면 같은 것 — 새 문서의 글
        "논문": [("배수 판독 논문", "논문")],
        "기타성과": [("배수 점검 매뉴얼", "매뉴얼·지침"), ("새 책", "매뉴얼·지침")],
    }


def test_items_follow_the_kind_order_across_documents():
    one, two = content((), ("gone_kind-1", "software-1")), content(("patent-1",), ("manual-1",))
    assert shape(planned_outcomes([one, two], KINDS)) == {
        "지식재산권": [("배수 감지 장치", "특허"), ("배수 판독 프로그램", "컴퓨터 프로그램")],
        "기타성과": [("배수 점검 매뉴얼", "매뉴얼·지침"), ("배수 교육 영상", "교육 영상")],
    }


def test_similar_but_different_titles_are_both_kept():
    one = content(("patent-1",), patent="선로 배수로 막힘 영상 자동 감지 장치")
    two = content(("patent-1",), patent="선로 배수로 막힘 영상 자동 감지 장치 개선")
    assert len(planned_outcomes([one, two], KINDS)[0].items) == 2


@pytest.mark.parametrize(
    ("one", "two", "same"),
    [
        ("1.5톤 받침 장치", "15톤 받침 장치", False),
        ("3-1공구 배수 장치", "31공구 배수 장치", False),
        ("1·2호선 배수 장치", "12호선 배수 장치", False),
        ("C++ 판독 장치", "C 판독 장치", False),
        ("1.5톤 받침 장치", "1.5톤  받침·장치", True),
        ("ＡＢ 받침 장치", "ab 받침 장치", True),
    ],
)
def test_signs_between_digits_tell_titles_apart(one, two, same):
    docs = [content(("patent-1",), patent=one), content(("patent-1",), patent=two)]
    got = planned_outcomes(docs, KINDS)[0].items
    assert [i.title for i in got] == ([one] if same else [one, two])


def test_blank_titles_are_skipped_and_sign_only_titles_are_kept():
    blank = content(("patent-1", "paper-1"), ("manual-1",), patent=" \t ", manual="")
    assert shape(planned_outcomes([blank], KINDS)) == {"논문": [("배수 판독 논문", "논문")]}
    signs = [content(("patent-1",), patent=t) for t in ("—", "…", "—")]
    assert [i.title for i in planned_outcomes(signs, KINDS)[0].items] == ["—", "…"]


def test_a_choice_without_its_candidate_is_lost():
    assert not lost_choice(content(("patent-1",), ("manual-1",)))
    assert not lost_choice(content())
    assert lost_choice(content(("patent-9",)))
    assert lost_choice(content((), ("manual-9",)))


def test_the_group_comes_from_the_config():
    moved = [
        k.model_copy(update={"report_group": "prototype"}) if k.key == "manual" else k
        for k in KINDS
    ]
    got = planned_outcomes([content((), ("manual-1",))], moved)
    assert shape(got) == {"시제품": [("배수 점검 매뉴얼", "매뉴얼·지침")]}
    # 특허·논문만 있는 설정에서도 옛 후보가 보인다
    got = planned_outcomes([content((), ("software-1",))], DEFAULT_KINDS)
    assert shape(got) == {"기타성과": [("배수 판독 프로그램", "컴퓨터 프로그램")]}


@pytest.mark.parametrize("empty", [None, "", []])
def test_an_empty_field_cell_takes_the_confirmed_field(empty):
    values = {"field": empty, "goal": ["목표"]}
    got = with_confirmed_field(SPEC, "report", values, "management")
    assert got == {"field": ["management"], "goal": ["목표"]}
    assert values["field"] == empty  # 받은 값은 바꾸지 않는다
    assert with_confirmed_field(SPEC, "report", {}, "technology") == {"field": ["technology"]}


def test_a_picked_field_is_never_overwritten_and_others_are_left_alone():
    picked = {"field": ["technology"]}
    assert with_confirmed_field(SPEC, "report", picked, "management") == picked
    assert with_confirmed_field(SPEC, "report", {"field": []}, None) == {"field": []}
    assert with_confirmed_field(SPEC, "report", {"field": []}, "elsewhere") == {"field": []}
    assert with_confirmed_field(SPEC, "research_plan", {"field": []}, "management") == {"field": []}
    no_field = SPEC.model_copy(
        update={"sections": tuple(s for s in SPEC.sections if s.key != "field")}
    )
    assert with_confirmed_field(no_field, "report", {}, "management") == {}
