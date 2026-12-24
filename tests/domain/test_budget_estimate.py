"""제안서 "예상 연구비(안)" 계산 규칙 (ADR 0115) — 순수 함수. 숫자는 모두 지어낸 것이고 기대값은
손으로 센 값이다(금액 단위 천원).

- 인건비 산식(내부·외부, 줄마다 천원 미만 버림), 수량 × 단가(금액 우선·어긋남 알림·하나만 있으면
  빈칸·소수 수량), 연구활동비·위탁·간접비
- 5% 상한 경계(정확히 5% 통과·1천원 넘으면 경고·인건비를 모르면 상한 빈칸)
- 빈칸 규칙(빈 칸은 0 이 아니다 — 합계 빈칸, '해당 없음'만 0, 내부인건비가 비어도 제외 합계는 나옴)
- 설정 밖 비목 거절, 성명 비움, 본문 금액 고르기 표, 문서 내용 다시 맞추기
- 연구계획서 엔진의 기존 결과 불변(직전 코드가 낸 값과 한 글자도 다르지 않다)
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from rra.domain.models.budget import (
    GROSS_TITLE,
    NET_TITLE,
    BudgetSettings,
    EstimateContent,
)
from rra.domain.models.plans import BudgetInput
from rra.domain.models.request import Budget
from rra.domain.rules import budget_estimate as rules
from rra.domain.rules import plan_budget as pb
from rra.domain.rules.project_docs import GuardRejected

ROOT = Path(__file__).parents[2]
GOLDEN = ROOT / "tests" / "fixtures" / "budget" / "plan_engine_golden.json"


def load_settings(**change) -> BudgetSettings:
    raw = yaml.safe_load((ROOT / "config" / "budget.yaml").read_text(encoding="utf-8"))
    raw.update(change)
    return BudgetSettings.model_validate(raw)


SETTINGS = load_settings()
ALL_NONE = ["internal", "external", "equipment", "activity", "commissioned", "indirect"]


def none_but(*keep: str) -> list[str]:
    return [k for k in ALL_NONE if k not in keep]


def run(raw: dict, settings: BudgetSettings = SETTINGS):
    return rules.compute(rules.clean_input(raw, settings), settings)


def amount(result, key: str):
    return result.line(key).amount


# 보고서에 싣는 계산 예시 — 손으로 센 값
EXAMPLE = {
    "months": "12",
    "internal": [
        {"kind": "책임연구원", "rank": "3급", "base": "5,000", "rate": "30"},  # 18,000
        {
            "kind": "참여연구원",
            "rank": "4급",
            "base": "4,321",
            "rate": "33.3",
        },  # 17,266.716 → 17,266
    ],
    "external": [{"kind": "공동연구원", "base": "3,000", "rate": "50"}],  # 18,000 (산식)
    "equipment": [
        {"item": "진동 센서", "unit": "개", "quantity": "3", "price": "1,250"},  # 3,750
        {"item": "시약", "unit": "kg", "quantity": "2.5", "price": "333.333"},  # 833.3325 → 833
        {"item": "계측기 임차", "amount": "5,000"},  # 직접 넣은 금액
    ],
    "activity": {
        "domestic_travel": {"basis": "현장 조사 4회", "amount": "1,500"},
        "advisory": {"basis": "자문 2회", "amount": "600"},
    },
    "commissioned": [{"task": "현장 시험", "type": "용역", "months": "6", "total": "20,000"}],
    "indirect": [{"item": "성과 홍보물", "basis": "소책자 제작", "amount": "2,400"}],
}


def test_worked_example_two_totals_and_every_line():
    r = run(EXAMPLE)
    assert r.problems == [] and r.warnings == []
    assert r.months == 12
    assert r.internal_amounts == [18_000, 17_266]
    assert r.external_amounts == [18_000]
    assert r.equipment_amounts == [3_750, 833, 5_000]
    assert {ln.key: ln.amount for ln in r.lines} == {
        "labor_internal": 35_266,
        "labor_external": 18_000,
        "labor_subtotal": 53_266,
        "direct_equipment": 9_583,
        "direct_activity": 2_100,
        "direct_subtotal": 11_683,
        "commissioned": 20_000,
        "indirect": 2_400,
        "total": 87_349,
    }
    # 실제 소요예산 = 외부인건비 + 직접비 소계 + 위탁연구비 + 과학문화활동비 (내부인건비 제외)
    assert r.net_total.amount == 18_000 + 11_683 + 20_000 + 2_400 == 52_083
    assert r.gross == 52_083 + 35_266
    assert r.indirect_cap == 2_663 and r.indirect_over is False  # 53,266 × 5% = 2,663.3
    assert rules.body_amount(r, "net").amount == 52_083
    assert rules.body_amount(r, "gross").amount == 87_349


# ── 인건비 ──────────────────────────────────────────────────
def test_internal_labor_floors_each_row_before_summing():
    # 1,001 × 1 × 50% = 500.5 → 500. 줄마다 버린 뒤 더한다 — 두 줄이면 1,000
    # (합친 뒤 버리면 1,001 이 된다 — 넘치게 잡지 않는다)
    row = {"base": "1001", "rate": "50"}
    r = run({"months": "1", "internal": [row, row], "none": none_but("internal")})
    assert r.internal_amounts == [500, 500]
    assert amount(r, "labor_internal") == 1_000
    # 3,333 × 7 × 33.33% = 7,776.2223 → 7,776
    one = run(
        {"months": "7", "internal": [{"base": "3333", "rate": "33.33"}], "none": ALL_NONE[1:]}
    )
    assert one.internal_amounts == [7_776]


def test_internal_labor_needs_months_base_and_rate():
    r = run({"internal": [{"kind": "책임연구원", "base": "5000"}], "none": none_but("internal")})
    assert r.internal_amounts == [None]
    line = r.line("labor_internal")
    assert line.amount is None and "참여율" in line.missing[0] and "연구기간" in line.missing[0]
    assert rules.MONTHS_MISSING in r.warnings  # 제안서 문구("당해연도"는 연구계획서 말)
    assert not any("당해연도" in w for w in r.warnings)


def test_external_labor_uses_the_same_formula_when_the_amount_is_empty():
    r = run(
        {
            "months": "10",
            "external": [
                {"kind": "공동연구원", "base": "3001", "rate": "33.3"},  # 9,993.33 → 9,993
                {"kind": "사무원", "amount": "4,000"},  # 직접 넣은 금액
            ],
            "none": none_but("external"),
        }
    )
    assert r.external_amounts == [9_993, 4_000]
    assert amount(r, "labor_external") == 13_993 and r.problems == []


def test_external_labor_entered_amount_wins_and_a_mismatch_is_told():
    r = run(
        {
            "months": "10",
            "external": [{"base": "3000", "rate": "50", "amount": "14,000"}],  # 산식은 15,000
            "none": none_but("external"),
        }
    )
    assert r.external_amounts == [14_000]
    (problem,) = r.problems
    assert problem.field == "external.0.amount"
    assert "15,000천원" in problem.message and "14,000천원" in problem.message
    assert "넣은 금액으로" in problem.message


@pytest.mark.parametrize(
    "row",
    [
        {"kind": "공동연구원", "base": "3000"},  # 참여율이 없다
        {"kind": "공동연구원", "rate": "50"},  # 대표호봉이 없다
        {"kind": "공동연구원"},  # 금액도 산식 재료도 없다
    ],
)
def test_external_labor_with_only_part_of_the_formula_is_blank(row):
    r = run({"months": "12", "external": [row], "none": none_but("external")})
    assert r.external_amounts == [None] and amount(r, "labor_external") is None
    assert r.net_total.amount is None and r.gross is None
    assert "외부인건비" in r.net_total.missing[0]


def test_external_labor_without_months_is_blank_even_with_base_and_rate():
    r = run({"external": [{"base": "3000", "rate": "50"}], "none": none_but("external")})
    assert r.external_amounts == [None] and r.net_total.amount is None


# ── 수량 × 단가 ─────────────────────────────────────────────
def test_quantity_times_price_floors_each_row():
    r = run(
        {
            "equipment": [
                {"item": "센서", "quantity": "3", "price": "1,250"},  # 3,750
                {"item": "시약", "quantity": "2.5", "price": "333.333"},  # 833.3325 → 833
                {"item": "전선", "quantity": "0.125", "price": "7"},  # 0.875 → 0
            ],
            "none": none_but("equipment"),
        }
    )
    assert r.equipment_amounts == [3_750, 833, 0]
    assert amount(r, "direct_equipment") == 4_583 and r.problems == []


def test_entered_amount_wins_over_quantity_times_price_and_the_gap_is_told():
    r = run(
        {
            "equipment": [{"item": "센서", "quantity": "3", "price": "1250", "amount": "4,000"}],
            "none": none_but("equipment"),
        }
    )
    assert r.equipment_amounts == [4_000] and amount(r, "direct_equipment") == 4_000
    (problem,) = r.problems
    assert problem.field == "equipment.0.amount"
    assert "수량 × 단가(3,750천원)" in problem.message and "4,000천원" in problem.message


def test_matching_amount_and_quantity_price_is_quiet():
    r = run(
        {
            "equipment": [{"item": "센서", "quantity": "3", "price": "1250", "amount": "3750"}],
            "none": none_but("equipment"),
        }
    )
    assert r.equipment_amounts == [3_750] and r.problems == []


@pytest.mark.parametrize(
    "row", [{"item": "센서", "quantity": "3"}, {"item": "센서", "price": "1250"}, {"item": "센서"}]
)
def test_only_quantity_or_only_price_leaves_the_row_blank(row):
    r = run({"equipment": [row], "none": none_but("equipment")})
    assert r.equipment_amounts == [None]
    line = r.line("direct_equipment")
    assert line.amount is None and "수량·단가" in line.missing[0]
    assert r.line("direct_subtotal").amount is None and r.net_total.amount is None


def test_quantity_allows_three_decimals_and_rejects_more_or_text():
    ok = run({"equipment": [{"quantity": "1.125", "price": "8000"}], "none": none_but("equipment")})
    assert ok.equipment_amounts == [9_000]
    bad = run(
        {
            "equipment": [
                {"item": "가", "quantity": "1.1255", "price": "8000"},
                {"item": "나", "quantity": "2대", "price": "약 500"},
                {"item": "다", "quantity": "0", "price": "500"},
            ],
            "none": none_but("equipment"),
        }
    )
    assert bad.equipment_amounts == [None, None, None]
    fields = [p.field for p in bad.problems]
    assert fields == [
        "equipment.0.quantity",
        "equipment.1.quantity",
        "equipment.1.price",
        "equipment.2.quantity",
    ]


def test_a_mistyped_amount_is_not_replaced_by_the_formula():
    r = run(
        {
            "equipment": [{"item": "센서", "quantity": "3", "price": "1250", "amount": "사천"}],
            "none": none_but("equipment"),
        }
    )
    assert r.equipment_amounts == [None]
    assert [p.field for p in r.problems] == ["equipment.0.amount"]


# ── 연구활동비·위탁·간접비 ──────────────────────────────────
def test_activity_commissioned_and_indirect_read_the_amounts():
    r = run(
        {
            "activity": {
                "domestic_travel": {"basis": "현장 조사", "amount": "1,200"},
                "conference": {"basis": "학회 1회", "amount": "800"},
                "printing": {"basis": "보고서 인쇄", "amount": "300"},
                "advisory": {"basis": "자문 1회", "amount": "400"},
            },
            "commissioned": [
                {"task": "현장 시험", "total": "9,000"},
                {"task": "분석", "total": "1,000"},
            ],
            "indirect": [{"item": "홍보물", "basis": "소책자", "amount": "0"}],
            "none": ["internal", "external", "equipment"],
        }
    )
    assert amount(r, "direct_activity") == 2_700
    assert amount(r, "commissioned") == 10_000
    assert amount(r, "indirect") == 0
    assert r.net_total.amount == r.gross == 12_700


def test_activity_row_with_a_basis_but_no_amount_is_blank():
    r = run(
        {
            "activity": {"domestic_travel": {"basis": "현장 조사"}, "printing": {"amount": "100"}},
            "none": none_but("activity"),
        }
    )
    assert amount(r, "direct_activity") is None and r.net_total.amount is None


# ── 5% 상한 ─────────────────────────────────────────────────
def labor_30000(indirect: str, **more) -> dict:
    # 5,000 × 12 × 50% = 30,000 → 5% = 1,500
    return {
        "months": "12",
        "internal": [{"base": "5000", "rate": "50"}],
        "indirect": [{"item": "홍보물", "amount": indirect}],
        "none": ["external", "equipment", "activity", "commissioned"],
        **more,
    }


def test_exactly_five_percent_passes():
    r = run(labor_30000("1500"))
    assert r.indirect_cap == 1_500 and r.indirect_over is False and r.warnings == []


def test_one_thousand_won_over_five_percent_warns_but_still_totals():
    r = run(labor_30000("1501"))
    assert r.indirect_cap == 1_500 and r.indirect_over is True
    (warning,) = r.warnings
    assert "5%" in warning and "1,501천원" in warning and "1,500천원" in warning
    assert r.gross == 31_501 and r.net_total.amount == 1_501  # 경고만 — 합계는 그대로 낸다


def test_cap_denominator_is_internal_plus_external_labor():
    # 내부 30,000 + 외부 10,010 = 40,010 → 5% = 2,000.5
    # (보이는 상한 2,000 — 2,000 은 통과, 2,001 은 경고)
    extra = {"external": [{"kind": "공동연구원", "amount": "10010"}]}
    none = ["equipment", "activity", "commissioned"]
    ok = run(labor_30000("2000", **extra) | {"none": none})
    over = run(labor_30000("2001", **extra) | {"none": none})
    assert ok.indirect_cap == over.indirect_cap == 2_000
    assert ok.indirect_over is False and over.indirect_over is True


def test_cap_is_blank_when_labor_is_unknown():
    r = run(
        {
            "internal": [{"base": "5000"}],  # 참여율·연구기간을 모른다
            "indirect": [{"item": "홍보물", "amount": "9000"}],
            "none": ["external", "equipment", "activity", "commissioned"],
        }
    )
    assert r.indirect_cap is None and r.indirect_over is False
    assert any("상한" in w and "확인할 수 없습니다" in w for w in r.warnings)


def test_cap_rate_comes_from_the_settings():
    r = rules.compute(
        rules.clean_input(labor_30000("3000"), SETTINGS), load_settings(indirect_rate_percent=10)
    )
    assert r.indirect_cap == 3_000 and r.indirect_over is False and r.indirect_rate_percent == 10


# ── 빈칸 규칙 ───────────────────────────────────────────────
def test_empty_input_is_all_blank_not_zero():
    r = run({})
    assert [ln.amount for ln in r.lines] == [None] * 9
    assert r.net_total.amount is None and r.gross is None and r.indirect_cap is None
    assert rules.money(r.gross) == "—"
    assert rules.body_amount(r, "net").amount is None


def test_only_categories_marked_none_are_zero():
    r = run({"none": ALL_NONE})
    assert [ln.amount for ln in r.lines] == [0] * 9
    assert r.net_total.amount == 0 and r.gross == 0 and r.indirect_cap == 0


def test_one_unknown_category_blanks_the_totals_that_depend_on_it():
    r = run(
        {
            "months": "12",
            "internal": [{"base": "5000", "rate": "50"}],
            "equipment": [{"item": "센서", "amount": "1000"}],
            "none": ["external", "activity", "commissioned"],
            # 과학문화활동비를 넣지도 '해당 없음'으로 하지도 않았다
        }
    )
    assert amount(r, "indirect") is None
    assert amount(r, "direct_subtotal") == 1_000 and amount(r, "labor_subtotal") == 30_000
    assert r.gross is None and r.net_total.amount is None
    assert r.net_total.missing == ["과학문화활동비를 넣거나 '해당 없음'을 고르십시오"]


def test_net_total_is_given_even_when_internal_labor_is_blank():
    r = run(
        {
            "internal": [{"kind": "책임연구원"}],  # 대표호봉·참여율을 아직 모른다
            "equipment": [{"item": "센서", "quantity": "2", "price": "500"}],
            "indirect": [{"item": "홍보물", "amount": "100"}],
            "none": ["external", "activity", "commissioned"],
        }
    )
    assert amount(r, "labor_internal") is None and amount(r, "labor_subtotal") is None
    assert r.net_total.amount == 1_100 and r.net_total.missing == []
    assert r.gross is None  # 총계는 하나라도 모르면 빈칸
    assert any("내부인건비" in m or "번째 줄" in m for m in r.line("total").missing)


def test_net_total_is_given_when_internal_labor_is_not_entered_at_all():
    r = run({"equipment": [{"amount": "700"}], "none": none_but("equipment", "internal")})
    assert amount(r, "labor_internal") is None
    assert r.net_total.amount == 700 and r.gross is None


def test_zero_typed_by_hand_is_a_value_and_differs_from_blank():
    zero = run({"equipment": [{"item": "센서", "amount": "0"}], "none": none_but("equipment")})
    blank = run({"equipment": [{"item": "센서"}], "none": none_but("equipment")})
    assert amount(zero, "direct_equipment") == 0 and amount(blank, "direct_equipment") is None


def test_row_amounts_keep_the_screen_row_order_with_blank_rows_between():
    r = run(
        {
            "months": "12",
            "internal": [{}, {"base": "1000", "rate": "50"}, {}, {"base": "abc", "rate": "10"}],
            "equipment": [{}, {"quantity": "x", "price": "1"}, {"amount": "5"}],
            "activity": {"conference": {"amount": "삼백"}},
            "none": ["external", "commissioned", "indirect"],
        }
    )
    assert r.internal_amounts == [None, 6_000, None, None]
    assert r.equipment_amounts == [None, None, 5]
    assert [p.field for p in r.problems] == [
        "internal.3.base",  # 엔진의 줄 번호(빈 줄을 뺀 1)가 화면의 줄 번호(3)로
        "equipment.1.quantity",
        "activity.conference.amount",
    ]


def test_amount_cap_from_settings_blanks_the_row():
    small = load_settings(max_amount_thousand=10_000)
    r = rules.compute(
        rules.clean_input(
            {
                "months": "12",
                "internal": [{"base": "5000", "rate": "50"}],  # 30,000 > 상한
                "equipment": [
                    {"item": "가", "quantity": "3", "price": "5000"},  # 15,000 > 상한
                    {"item": "나", "amount": "10001"},
                    {"item": "다", "amount": "10000"},
                ],
                "none": ["external", "activity", "commissioned", "indirect"],
            },
            small,
        ),
        small,
    )
    assert r.internal_amounts == [None] and r.equipment_amounts == [None, None, 10_000]
    assert {p.message for p in r.problems} == {pb.TOO_LARGE}


# ── 설정 밖 비목 · 성명 ─────────────────────────────────────
def without(key: str) -> BudgetSettings:
    raw = yaml.safe_load((ROOT / "config" / "budget.yaml").read_text(encoding="utf-8"))
    raw["categories"] = [c for c in raw["categories"] if c["key"] != key]
    return BudgetSettings.model_validate(raw)


def test_a_category_missing_from_the_settings_is_refused_and_never_shown():
    settings = without("commissioned")
    with pytest.raises(rules.EstimateRejected, match="위탁연구비"):
        rules.clean_input({"commissioned": [{"task": "현장 시험", "total": "100"}]}, settings)
    with pytest.raises(rules.EstimateRejected, match="위탁연구비"):
        rules.clean_input({"none": ["commissioned"]}, settings)
    rules.clean_input({"commissioned": [{}]}, settings)  # 빈 줄은 내용이 아니다
    r = rules.compute(rules.clean_input({"none": none_but("commissioned")}, settings), settings)
    assert "commissioned" not in [ln.key for ln in r.lines]
    assert r.gross == 0 and r.net_total.amount == 0  # 없는 비목 때문에 빈칸이 되지 않는다
    view = rules.summary(r, settings)
    assert "위탁연구비" not in json.dumps(view, ensure_ascii=False)
    assert "commissioned" not in [c["key"] for c in rules.config_view(settings)["categories"]]


@pytest.mark.parametrize(
    "raw",
    [
        {"research_allowance": [{"item": "연구수당", "amount": "100"}]},  # 별표 5 에 없는 비목
        {"activity": {"overseas_travel": {"amount": "100"}}},  # 서식에 없는 구분
        {"none": ["research_allowance"]},
        {"internal": "책임연구원"},
        {"equipment": [{"item": "센서", "maker": "지어낸 회사"}]},
        {"internal": [{}] * 31},  # 줄 수 상한(30)
        [],
    ],
)
def test_unknown_or_malformed_input_is_refused(raw):
    with pytest.raises(rules.EstimateRejected):
        rules.clean_input(raw, SETTINGS)


def test_names_are_always_blanked():
    inp = rules.clean_input(
        {
            "internal": [{"kind": "책임연구원", "name": "지어낸이름", "base": "1", "rate": "1"}],
            "external": [{"name": "다른이름", "amount": "5"}, {"name": "이름만"}],
        },
        SETTINGS,
        drop_empty=True,
    )
    assert [r.name for r in inp.internal] == [""]
    assert [r.name for r in inp.external] == [""]  # 이름만 있던 줄은 빈 줄이 되어 지워진다
    content = rules.build_content(
        SETTINGS, None, {"budget": {"internal": [{"name": "지어낸이름", "kind": "책임연구원"}]}}
    )
    assert "지어낸이름" not in json.dumps(content, ensure_ascii=False)
    assert content["budget"]["internal"] == [
        {
            "kind": "책임연구원",
            "name": "",
            "series": "",
            "rank": "",
            "base": "",
            "rate": "",
            "note": "",
        }
    ]


# ── 본문 금액 ───────────────────────────────────────────────
def test_body_amount_table():
    full = run(EXAMPLE)
    partial = run({"equipment": [{"amount": "700"}], "none": none_but("equipment", "internal")})
    empty = run({})
    table = [
        (full, "net", 52_083),
        (full, "gross", 87_349),
        (full, "none", None),
        (partial, "net", 700),
        (partial, "gross", None),  # 내부인건비를 몰라 총계를 못 낸다
        (empty, "net", None),
        (empty, "gross", None),
        (full, "something", None),  # 모르는 기준은 '넣지 않음'
    ]
    for result, basis, expected in table:
        assert rules.body_amount(result, basis).amount == expected, basis
    why = rules.body_amount(partial, "gross")
    assert GROSS_TITLE in why.reason and "바꾸지 않았습니다" in why.reason
    assert rules.body_amount(empty, "net").reason.startswith(NET_TITLE)
    assert rules.body_amount(full, "none").reason == ""


@pytest.mark.parametrize(
    ("status", "version", "legacy", "working", "expected"),
    [
        ("drafted", 1, False, False, None),
        ("editing", 3, False, False, None),
        ("final_reviewed", 2, False, False, None),
        ("finalized", 2, False, False, None),
        ("done", 1, False, False, None),  # 옛 상태 이름
        ("drafted", 1, True, False, "legacy"),
        ("running", 0, False, False, "busy"),
        ("queued", 0, False, False, "busy"),
        ("failed", 0, False, False, "no_draft"),
        ("interrupted", 1, False, False, "not_editable"),
        ("interrupted", 0, False, False, "no_draft"),
        ("running", 1, False, False, "busy"),
        ("draft_reviewing", 1, False, False, "reviewing"),
        ("final_reviewing", 2, False, False, "reviewing"),
        ("editing", 2, False, True, "working"),
        ("drafted", 0, False, False, "no_draft"),
    ],
)
def test_body_block_table(status, version, legacy, working, expected):
    got = rules.body_block(status=status, draft_version=version, legacy=legacy, working=working)
    assert got == expected
    if expected:
        assert rules.block_message(expected)
        assert "run" not in rules.block_message(expected).lower()


def content_of(raw: dict, **more) -> EstimateContent:
    built = rules.build_content(SETTINGS, None, {"budget": raw, **more})
    return rules.read_content(built, SETTINGS)


def test_body_state_tells_matched_differs_unknown_manual_and_no_run():
    net = content_of(EXAMPLE, body_basis="net", account="연구개발비")
    same = rules.body_state(net, run_found=True, run_amount=52_083, run_account="연구개발비")
    assert same["state"] == "matched" and "52,083천원" in same["message"]
    edited = rules.body_state(net, run_found=True, run_amount=40_000, run_account="연구개발비")
    assert edited["state"] == "differs" and "본문 금액이 산출내역과 다릅니다" in edited["message"]
    assert "40,000천원" in edited["message"] and "52,083천원" in edited["message"]
    blank = rules.body_state(net, run_found=True, run_amount=None, run_account="연구개발비")
    assert blank["state"] == "differs" and "본문 빈칸" in blank["message"]
    account = rules.body_state(net, run_found=True, run_amount=52_083, run_account="다른 과목")
    assert account["state"] == "differs" and "예산과목" in account["message"]
    unknown = rules.body_state(
        content_of({}, body_basis="gross"), run_found=True, run_amount=3, run_account=""
    )
    assert unknown["state"] == "unknown" and unknown["wanted"] is None
    manual = rules.body_state(
        content_of(EXAMPLE, body_basis="none"), run_found=True, run_amount=3, run_account=""
    )
    assert manual["state"] == "manual" and "3천원" in manual["message"]
    gone = rules.body_state(net, run_found=False)
    assert gone["state"] == "no_run" and gone["current"] is None


def test_account_that_differs_only_in_spaces_is_the_same():
    """①의 예산과목에 공백이 두 칸이어도 "다릅니다"로 남지 않는다."""
    assert rules.same_account("연구  개발비 ", "연구 개발비")
    assert not rules.same_account("연구개발비", "연구 개발비")
    for basis, state in (("net", "matched"), ("none", "manual")):
        content = content_of(EXAMPLE, body_basis=basis, account="연구 개발비")
        got = rules.body_state(
            content, run_found=True, run_amount=52_083, run_account="연구  개발비"
        )
        assert got["state"] == state, basis


def test_unknown_amount_with_a_different_account_can_still_be_matched():
    content = content_of({}, body_basis="net", account="새 과목")
    got = rules.body_state(content, run_found=True, run_amount=3, run_account="옛 과목")
    assert got["state"] == "differs" and "[저장]하면 맞춥니다" in got["message"]
    assert "낼 수 없어" in got["message"]


@pytest.mark.parametrize(
    ("before", "after", "message"),
    [
        ((None, ""), (5_000, ""), "본문 소요예산에 5,000천원을 넣었습니다."),
        ((4_000, ""), (5_000, ""), "본문 소요예산을 4,000천원에서 5,000천원으로 바꿨습니다."),
        ((0, ""), (5_000, ""), "본문 소요예산을 0천원에서 5,000천원으로 바꿨습니다."),
        ((5_000, ""), (5_000, "새 과목"), "본문 예산과목을 넣었습니다."),
        (
            (4_000, "옛 과목"),
            (5_000, "새 과목"),
            "본문 소요예산을 4,000천원에서 5,000천원으로 바꿨습니다. 본문 예산과목을 바꿨습니다.",
        ),
        ((5_000, "연구  개발비"), (5_000, "연구 개발비"), ""),
    ],
)
def test_sync_message_tells_what_was_changed(before, after, message):
    def budget(pair):
        return Budget(amount_thousand_krw=pair[0], account=pair[1])

    assert rules.sync_message(budget(before), budget(after)) == message


# ── 안내 문구의 세목 이름 ───────────────────────────────────
def test_messages_use_the_names_from_the_settings():
    """설정에서 세목 이름을 바꾸면 빈칸·문제·상한 안내도 그 이름을 쓴다(코드의 옛 이름이 없다)."""
    raw = yaml.safe_load((ROOT / "config" / "budget.yaml").read_text(encoding="utf-8"))
    new = {
        "labor_internal": "안쪽 인력",
        "labor_external": "바깥 인력비",
        "direct_equipment": "장비 몫",
        "direct_activity": "활동 몫",
        "commissioned": "맡긴 연구",
        "indirect": "알림 몫",
    }
    old = [c["name"] for c in raw["categories"]]
    for c in raw["categories"]:
        c["name"] = c["group"] = new[c["key"]]
    settings = BudgetSettings.model_validate(raw)
    labor = {"months": "12", "internal": [{"base": "1000", "rate": "10"}], "none": ["external"]}
    texts: list[str] = []
    for given in (
        {},
        {"external": [{"kind": "가"}], "equipment": [{"item": "나"}]},
        {"activity": {"printing": {"basis": "다"}}, "commissioned": [{"task": "라"}]},
        {"indirect": [{"item": "마", "amount": "1"}]},
        {**labor, "indirect": [{"item": "마", "amount": "61"}]},  # 1,200 의 5% = 60
    ):
        result = run(given, settings)
        view = rules.summary(result, settings)
        texts.append(json.dumps(view, ensure_ascii=False))
        texts.append(result.model_dump_json())
        texts.append(rules.body_amount(result, "net").reason)
    for bad in ({"internal": [{}] * 31}, {"activity": {"overseas_travel": {"amount": "1"}}}):
        with pytest.raises(rules.EstimateRejected) as caught:
            rules.clean_input(bad, settings)
        texts.append(str(caught.value))
    texts.append(rules.config_view(settings)["unpaid_note"])
    text = "\n".join(texts)
    for fixed in (NET_TITLE, GROSS_TITLE):  # 두 합계의 이름은 고정된 말이다
        text = text.replace(fixed, "")
    assert [name for name in old if name in text] == []
    assert "안쪽 인력을 넣거나" in text and "바깥 인력비를 넣거나" in text
    assert "장비 몫·활동 몫을 모두" in text and "알림 몫(61천원)이 인건비" in text
    assert "안쪽 인력은 계상만" in text and "알림 몫 상한(인건비 소계의 5%)" in text
    assert "안쪽 인력 줄이 너무 많습니다" in text and "활동 몫 구분이" in text
    assert "을(를)" not in text and "은(는)" not in text


def test_particle_follows_the_last_syllable():
    assert pb.particle("위탁연구비", "을", "를") == "를"
    assert pb.particle("인력", "을", "를") == "을"
    assert pb.particle("인력(내부)", "은", "는") == "은"
    assert pb.particle("R&D", "을", "를") == "을(를)"


def test_plan_wording_is_unchanged_without_names():
    """연구계획서는 이름을 주지 않는다 — 종전 문구 그대로."""
    result = pb.compute(BudgetInput())
    assert result.line("labor_internal").missing == ["내부인건비를 넣거나 '해당 없음'을 고르십시오"]
    assert result.line("labor_external").missing == [
        "외부인건비을(를) 넣거나 '해당 없음'을 고르십시오"
    ]
    with pytest.raises(ValueError, match="^연구활동비 구분이 올바르지 않습니다.$"):
        pb.coerce_input({"activity": {"x": {}}})


def test_a_bad_external_rate_is_told_and_leaves_the_row_blank():
    rows = [{"base": "3000", "rate": "150"}, {"base": "3000", "rate": "절반"}]
    r = run({"months": "12", "external": rows})
    assert r.external_amounts == [None, None]
    assert [(p.field, p.message) for p in r.problems] == [
        ("external.0.rate", "참여율은 0 보다 크고 100 이하입니다."),
        ("external.1.rate", "참여율은 숫자(%)로 넣습니다."),
    ]
    assert r.net_total.amount is None


def test_single_year_is_always_cleared():
    """연도별 열이 없다 — 무엇이 와도 비운다(저장한 내용에도)."""
    for value in (True, False):
        assert rules.clean_input({"single_year": value}, SETTINGS).single_year is None
        built = rules.build_content(SETTINGS, None, {"budget": {"single_year": value}})
        assert built["budget"]["single_year"] is None


# ── 문서 내용 ───────────────────────────────────────────────
def test_build_content_recomputes_and_ignores_a_sent_result():
    forged = {"lines": [], "net_total": {"key": "net_total", "title": "x", "amount": 1}}
    content = rules.build_content(
        SETTINGS,
        None,
        {
            "budget": EXAMPLE,
            "budget_result": forged,
            "body_basis": "gross",
            "account": " 연구 개발비 ",
        },
    )
    assert content["budget_result"]["net_total"]["amount"] == 52_083
    assert content["body_basis"] == "gross" and content["account"] == "연구 개발비"
    assert content["attach"] is True
    assert set(content) == {"budget", "budget_result", "body_basis", "account", "attach"}


def test_build_content_keeps_current_values_and_unknown_current_keys():
    current = rules.build_content(
        SETTINGS, None, {"budget": EXAMPLE, "body_basis": "net", "account": "가", "attach": False}
    )
    current["later_feature"] = {"kept": True}  # 나중 기능이 더한 칸 — 지우지 않는다
    again = rules.build_content(SETTINGS, current, {"account": "나", "smuggled": 1})
    assert again["budget"] == current["budget"] and again["body_basis"] == "net"
    assert again["account"] == "나" and again["attach"] is False
    assert again["later_feature"] == {"kept": True} and "smuggled" not in again


def test_build_content_drops_empty_rows_on_save():
    content = rules.build_content(
        SETTINGS,
        None,
        {"budget": {"equipment": [{}, {"item": "센서"}, {}], "activity": {"printing": {}}}},
    )
    assert [r["item"] for r in content["budget"]["equipment"]] == ["센서"]
    assert content["budget"]["activity"] == {}


@pytest.mark.parametrize(
    "incoming",
    [
        {"body_basis": "both"},
        {"account": 5},
        {"account": "가" * 201},
        {"attach": "yes"},
        {"budget": {"research_allowance": []}},
    ],
)
def test_build_content_refuses_bad_values(incoming):
    with pytest.raises(rules.EstimateRejected):
        rules.build_content(SETTINGS, None, incoming)


def test_guard_refuses_creating_and_recomputes_on_update():
    with pytest.raises(GuardRejected, match="산출내역 쓰기"):
        rules.guard(SETTINGS, None, {"budget": EXAMPLE})
    current = rules.build_content(SETTINGS, None, {"budget": EXAMPLE})
    out = rules.guard(
        SETTINGS, current, {"budget": {"none": ALL_NONE}, "budget_result": {"forged": True}}
    )
    assert out["budget_result"]["net_total"]["amount"] == 0
    with pytest.raises(GuardRejected, match="비목"):
        rules.guard(without("indirect"), current, {"budget": EXAMPLE})


def test_new_content_starts_from_net_unless_an_amount_was_typed_by_hand():
    fresh = rules.new_content(SETTINGS, months=18, account="연구개발비", has_amount=False)
    assert fresh["budget"]["months"] == "18" and fresh["body_basis"] == "net"
    assert fresh["account"] == "연구개발비" and fresh["attach"] is True
    typed = rules.new_content(SETTINGS, months=None, account="", has_amount=True)
    assert typed["budget"]["months"] == "" and typed["body_basis"] == "none"


def test_read_content_opens_a_broken_document_with_an_empty_input():
    content = rules.read_content({"budget": {"internal": "깨진 값"}, "body_basis": 7}, SETTINGS)
    assert content.budget == BudgetInput() and content.body_basis == "none"
    assert content.attach is True and content.budget_result.net_total.amount is None
    # 저장된 결과 칸은 믿지 않는다 — 입력에서 다시 계산한다
    stale = rules.build_content(SETTINGS, None, {"budget": EXAMPLE})
    stale["budget_result"]["net_total"]["amount"] = 1
    assert rules.read_content(stale, SETTINGS).budget_result.net_total.amount == 52_083


# ── 화면 요약·설정 보기 ─────────────────────────────────────
def test_summary_marks_internal_labor_unpaid_and_shows_both_totals():
    view = rules.summary(run(EXAMPLE), SETTINGS)
    by_key = {row["key"]: row for row in view["lines"]}
    assert by_key["labor_internal"]["note"] == "미지급"
    assert [row["note"] for key, row in by_key.items() if key != "labor_internal"] == [""] * 8
    assert by_key["total"]["title"] == GROSS_TITLE and by_key["total"]["kind"] == "total"
    assert by_key["labor_subtotal"]["kind"] == "subtotal"
    assert by_key["direct_equipment"]["group"] == "직접비"
    assert view["net"] == {
        "title": NET_TITLE,
        "amount": 52_083,
        "text": "52,083천원",
        "missing": [],
    }
    assert view["gross"]["text"] == "87,349천원"
    assert view["indirect_cap"]["text"] == "2,663천원" and view["indirect_cap"]["over"] is False
    assert "미지급" in view["unpaid_note"]
    blank = rules.summary(run({}), SETTINGS)
    assert blank["net"]["text"] == blank["gross"]["text"] == "—"
    assert blank["net"]["missing"] and blank["gross"]["missing"]


def test_config_view_carries_names_formulas_basis_and_revision_dates():
    view = rules.config_view(SETTINGS)
    assert [c["name"] for c in view["categories"]] == [
        "내부인건비",
        "외부인건비",
        "연구시설·장비·재료비",
        "연구활동비",
        "위탁연구비",
        "과학문화활동비",
    ]
    assert [c["badge"] for c in view["categories"]] == ["미지급", "", "", "", "", ""]
    assert all(c["formula_text"] and c["basis"] for c in view["categories"])
    assert "formula" not in view["categories"][0]  # 내부 계산식 이름은 화면에 주지 않는다
    assert "제18조 제2항" in view["basis_line"] and "별지 제3호서식" in view["basis_line"]
    assert [r["name"] for r in view["activity_rows"]] == [
        "국내여비",
        "학회참가비",
        "인쇄비",
        "외부전문가자문",
    ]
    assert [b["key"] for b in view["body_bases"]] == ["net", "gross", "none"]


def test_unknown_revision_date_is_shown_as_needing_a_check():
    raw = yaml.safe_load((ROOT / "config" / "budget.yaml").read_text(encoding="utf-8"))
    raw["basis"]["sources"][0]["revised"] = ""
    line = rules.basis_line(BudgetSettings.model_validate(raw))
    assert "개정일 확인 필요" in line
    assert "개정일 확인 필요" not in rules.basis_line(SETTINGS)


# ── 연구계획서로 넘기기 · 연구계획서 엔진 불변 ───────────────
def test_for_plan_writes_derived_amounts_so_the_plan_engine_totals_the_same():
    inp = rules.clean_input(EXAMPLE, SETTINGS, drop_empty=True)
    carried = pb.coerce_input(rules.for_plan(inp, SETTINGS))
    assert [r.amount for r in carried.external] == ["18000"]
    assert [r.amount for r in carried.equipment] == ["3750", "833", "5,000"]  # 넣은 금액은 그대로
    assert [r.quantity for r in carried.equipment] == ["3", "2.5", ""]
    plan = pb.compute(carried, rate_percent=5)  # 연구계획서 엔진(금액 칸만 읽는다)
    estimate = rules.compute(inp, SETTINGS)
    assert {ln.key: ln.amount for ln in plan.lines} == {ln.key: ln.amount for ln in estimate.lines}
    assert pb.net_total(plan) == estimate.net_total.amount == 52_083


def test_plan_engine_results_are_unchanged_from_the_previous_code():
    """엔진을 넓힌 뒤에도 연구계획서의 계산 결과·서식 칸 값·요약은 직전 코드가 낸 값 그대로다."""
    cases = json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]
    assert len(cases) >= 9
    for case in cases:
        inp = pb.coerce_input(case["input"])
        result = pb.compute(inp, **case["kwargs"])
        assert result.model_dump(mode="json") == case["result"], case["name"]
        assert pb.form_values(inp, result) == case["values"], case["name"]
        assert pb.summary_lines(result) == case["summary"], case["name"]


def test_plan_engine_still_reads_only_the_amount_cell_by_default():
    inp = pb.coerce_input(
        {
            "months": "10",
            "external": [{"base": "3000", "rate": "50"}],
            "equipment": [{"item": "센서", "quantity": "3", "price": "1250"}],
            "none": ["internal", "activity", "commissioned", "indirect"],
        }
    )
    plan = pb.compute(inp)
    assert (
        plan.line("labor_external").amount is None and plan.line("direct_equipment").amount is None
    )
    assert plan.problems == []
    widened = pb.compute(inp, derive=True)
    assert widened.line("labor_external").amount == 15_000
    assert widened.line("direct_equipment").amount == 3_750
    # 결과 모델의 꼴은 그대로다 — 저장된 연구계획서를 직전 코드가 읽는다
    assert set(widened.model_dump()) == set(plan.model_dump())
