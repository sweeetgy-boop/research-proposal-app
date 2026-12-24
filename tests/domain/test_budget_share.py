"""산출내역의 공유 본문 (ADR 0115 덧붙임) — 순수 함수. 숫자·글은 지어낸 것이고 기대값은 손으로 센
값이다(세 산출내역은 `test_budget_appendix.py` 의 것)."""

from __future__ import annotations

import pytest

from rra.domain.models.shares import WHOLE_KEY, ShareItem
from rra.domain.rules import shares as rules
from rra.domain.rules.budget_share import share_items
from tests.domain.test_budget_appendix import FULL, MIXED, PARTIAL, SETTINGS

KEYS = [
    "months",
    "total_table",
    "net_total",
    "gross_total",
    "detail_labor_internal",
    "detail_labor_external",
    "detail_direct_equipment",
    "detail_direct_activity",
    "detail_commissioned",
    "detail_indirect",
]


def texts(budget, **content) -> dict[str, str]:
    return {i.key: i.text for i in share_items({"budget": budget, **content}, SETTINGS)}


def test_full_estimate():
    items = share_items({"budget": FULL}, SETTINGS)
    assert [i.key for i in items] == KEYS
    assert [(i.group, i.title) for i in items] == [
        ("", "연구기간"),
        ("", "총괄표"),
        ("", "실제 소요예산(내부인건비 제외)"),
        ("", "총계(내부인건비 포함)"),
        ("비목별 명세", "내부인건비 (미지급)"),
        ("비목별 명세", "외부인건비"),
        ("비목별 명세", "연구시설·장비·재료비"),
        ("비목별 명세", "연구활동비"),
        ("비목별 명세", "위탁연구비"),
        ("비목별 명세", "과학문화활동비"),
    ]
    text = {i.key: i.text for i in items}
    assert text["months"] == "12개월"
    assert text["total_table"].split("\n") == [
        "내부인건비 (미지급): 22,933천원",
        "외부인건비: 20,000천원",
        "인건비 소계: 42,933천원",
        "연구시설·장비·재료비: 13,750천원",
        "연구활동비: 2,300천원",
        "직접비 소계: 16,050천원",
        "위탁연구비: 20,000천원",
        "과학문화활동비: 2,100천원",
    ]
    assert (text["net_total"], text["gross_total"]) == ("58,150천원", "81,083천원")
    assert text["detail_labor_internal"].split("\n") == [
        "1. 책임연구원 · 기술 · 2급 · 대표호봉(월) 5,000천원 × 12개월 × 참여율 30% · "
        "금액 18,000천원",
        "2. 참여연구원 · 대표호봉(월) 1,234.5천원 × 12개월 × 참여율 33.3% · 금액 4,933천원 · "
        "비고: 하반기",
        "합계 22,933천원",
    ]
    assert text["detail_labor_external"].split("\n")[1] == "2. 사무원 · 금액 2,000천원"
    assert text["detail_direct_equipment"].split("\n") == [
        "1. 재료 · 진동 센서 · 3축 · 수량 3개 × 단가 1,250천원 · 금액 3,750천원",
        "2. 장비 · 기록 장치 · 금액 10,000천원 · 비고: 임차",
        "합계 13,750천원",
    ]
    assert text["detail_direct_activity"].split("\n") == [
        "1. 국내여비 · 산출근거: 현장 조사 4회 · 금액 1,500천원",
        "2. 인쇄비 · 산출근거: 보고서 인쇄 · 금액 800천원",
        "합계 2,300천원",
    ]
    assert text["detail_commissioned"].split("\n") == [
        "1. 현장 시험 · 용역 · 시작일 2027. 3. · 종료일 2027. 8. · 개월수 6 · 금액 20,000천원",
        "합계 20,000천원",
    ]
    assert text["detail_indirect"].startswith("1. 성과 홍보물 · 산출근거: 소책자 300부 · ")


def test_unknown_values_are_a_dash_and_never_zero():
    text = texts(PARTIAL)
    assert text["months"] == text["net_total"] == text["gross_total"] == "—"
    assert "연구시설·장비·재료비: —" in text["total_table"]
    assert "외부인건비: 4,000천원" in text["total_table"]
    assert text["detail_direct_equipment"] == "1. 계측기 · 수량 2\n합계 —"
    assert text["detail_indirect"] == ""  # 채운 줄이 없다 — 화면이 "비어 있는 항목"으로 접는다
    assert "0천원" not in text["total_table"].replace("4,000천원", "")
    empty = share_items(None, SETTINGS)
    assert [i.key for i in empty] == KEYS  # 비어 있어도 항목은 그대로 — 단 의견이 남는다
    assert all(i.text == "" for i in empty if i.key.startswith("detail_"))


def test_none_categories_say_so():
    text = texts(MIXED)
    lines = text["total_table"].split("\n")
    assert lines[0] == "내부인건비 (미지급): 해당 없음" and "위탁연구비: 해당 없음" in lines
    assert text["detail_commissioned"] == text["detail_labor_internal"] == "해당 없음"
    assert text["net_total"] == text["gross_total"] == "250천원"
    # 넣은 줄이 있으면 줄이 먼저다(계산 규칙과 같다)
    both = texts({"none": ["indirect"], "indirect": [{"item": "홍보물", "amount": "10"}]})
    assert both["detail_indirect"] == "1. 홍보물 · 금액 10천원\n합계 10천원"


def test_stored_results_and_everything_else_are_ignored():
    budget = {**FULL, "internal": [{**FULL["internal"][0], "name": "지어낸이름"}]}
    text = texts(
        budget,
        budget_result={"net_total": {"key": "net_total", "title": "위조", "amount": 987654321}},
        body_basis="gross",
        account="비밀과목",
        reference={"title": "다른 과제"},
    )
    assert text["net_total"] == "58,150천원"
    dump = "\n".join(text.values())
    hidden = ("위조", "987,654,321", "지어낸이름", "비밀과목", "다른 과제", "gross", "labor_")
    for word in hidden:
        assert word not in dump, word


def test_numbers_that_cannot_be_read_stay_as_typed_and_lines_stay_single():
    row = {"item": "센서\n묶음", "quantity": "두 개", "price": "1250"}
    text = texts({"equipment": [row], "activity": {"printing": {"amount": "약 천"}}})
    assert text["detail_direct_equipment"] == ("1. 센서 묶음 · 수량 두 개 × 단가 1,250천원\n합계 —")
    assert text["detail_direct_activity"] == "1. 인쇄비\n합계 —"


@pytest.mark.parametrize(
    ("quantity", "unit", "shown"),
    [
        ("1", "1식", "수량 1 (단위 1식)"),
        ("2", "100m", "수량 2 (단위 100m)"),
        ("2", ".5m", "수량 2 (단위 .5m)"),
        ("2", ",5", "수량 2 (단위 ,5)"),
        ("2", "½식", "수량 2 (단위 ½식)"),
        ("1000", "개", "수량 1,000개"),
        ("1", "", "수량 1"),
        ("", "1식", "단위 1식"),
    ],
)
def test_a_unit_never_reads_as_part_of_the_quantity(quantity, unit, shown):
    row = {"item": "센서", "quantity": quantity, "unit": unit}
    line = texts({"equipment": [row]})["detail_direct_equipment"].split("\n")[0]
    assert line == f"1. 센서 · {shown}"


def test_an_entered_amount_that_differs_from_the_formula_says_so():
    note = "(넣은 금액으로 계산)"
    labor = {"kind": "공동연구원", "base": "3000", "rate": "50"}
    item = {"quantity": "3", "price": "1250"}
    text = texts(
        {
            "months": "12",
            "external": [labor, {**labor, "amount": "17000"}, {**labor, "amount": "18000"}],
            "equipment": [
                {**item, "item": "가", "amount": "3750"},
                {},  # 빈 줄이 있어도 다음 줄에 붙는다
                {**item, "item": "나", "amount": "4000"},
                {"item": "다", "amount": "500"},  # 견줄 산식 값이 없다
                {**item, "item": "라", "amount": "약 천"},  # 잘못 친 금액 — 금액이 없다
            ],
        }
    )
    external = text["detail_labor_external"].split("\n")
    assert external[0] == (
        "1. 공동연구원 · 대표호봉(월) 3,000천원 × 12개월 × 참여율 50% · 금액 18,000천원"
    )
    assert external[1].endswith(f"금액 17,000천원{note}")
    assert [note in ln for ln in external] == [False, True, False, False]
    equipment = text["detail_direct_equipment"].split("\n")
    assert equipment[1] == f"2. 나 · 수량 3 × 단가 1,250천원 · 금액 4,000천원{note}"
    assert [note in ln for ln in equipment] == [False, True, False, False, False]
    assert "금액" not in equipment[3]


def test_indirect_note_is_shown():
    row = {"item": "홍보물", "basis": "소책자", "amount": "10", "note": "하반기"}
    text = texts({"indirect": [row]})["detail_indirect"]
    assert text == "1. 홍보물 · 산출근거: 소책자 · 금액 10천원 · 비고: 하반기\n합계 10천원"


def _own(text: str, key: str = "detail_x") -> list[ShareItem]:
    own = [ShareItem(key=key, title="비목", text=text)]
    return rules.body_items(kind="x", content={}, form=None, own_items=own)


def test_long_items_are_cut_between_lines():
    line = "1. 센서 · 금액 1,234,567천원"
    cut = _own("\n".join([line] * 2000))[0].text
    lines = cut.split("\n")
    assert len(cut) <= rules.MAX_ITEM_TEXT and len(cut) > rules.MAX_ITEM_TEXT - 100
    assert lines[-1] == "이하 줄임" and set(lines[:-1]) == {line}
    fits = "가" * rules.MAX_ITEM_TEXT
    assert _own(fits)[0].text == fits  # 꼭 상한이면 그대로
    assert _own(fits + "나")[0].text == "이하 줄임"  # 한 줄이 상한을 넘으면 그 줄을 싣지 않는다
    # 꼭 맞아떨어지는 줄은 남긴다
    head = "나" * (rules.MAX_ITEM_TEXT - len("이하 줄임") - 1)
    assert _own(f"{head}\n{'다' * 50}")[0].text == f"{head}\n이하 줄임"


def test_a_given_whole_item_does_not_double_the_whole_item():
    items = _own("넘긴 글", key=WHOLE_KEY)
    assert [(i.key, i.text) for i in items] == [(WHOLE_KEY, "")]


@pytest.mark.parametrize("broken", [[], "글", {"budget": "글"}, {"budget": {"none": 3}}])
def test_broken_content_opens_as_an_empty_estimate(broken):
    assert [i.key for i in share_items(broken, SETTINGS)] == KEYS


def test_body_items_uses_the_given_items_and_keeps_the_whole_item():
    own = share_items({"budget": FULL}, SETTINGS)
    items = rules.body_items(
        kind="budget_estimate", content={"budget": FULL}, form=None, own_items=own
    )
    assert [i.key for i in items] == [*KEYS, WHOLE_KEY]
    assert items[-1].title == "문서 전체" and items[-1].text == ""
    assert all(rules.is_item_key(i.key) for i in items)
    # 넘긴 항목이 없어도 본문의 글 칸을 모으지 않는다
    bare = rules.body_items(kind="x", content={"text": "숨은 글"}, form=None, own_items=[])
    assert [(i.key, i.text) for i in bare] == [(WHOLE_KEY, "")]
