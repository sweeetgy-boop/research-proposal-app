"""연구계획서 연구개발비 계산 (ADR 0095) — 기대값은 손으로 계산한 표다. 금액 단위는 천원.

| 줄 | 대표호봉(월) | 참여율 | 기간 | 손 계산 | 천원 미만 버림 |
|---|---|---|---|---|---|
| A | 5,000 | 50% | 12 | 5,000×12×0.5 = 30,000 | 30,000 |
| B | 4,321 | 33.3% | 12 | 4,321×12×0.333 = 17,266.716 | 17,266 |
| 경계1 | 1,001 | 50% | 1 | 500.5 | 500 |
| 경계2 | 999.999 | 100% | 1 | 999.999 | 999 |
"""

from __future__ import annotations

from datetime import date

import pytest

from rra.domain.models.plans import BudgetInput
from rra.domain.rules import forms as form_rules
from rra.domain.rules import plan_budget as pb


def labor(base: str, rate: str, **kw) -> dict:
    return {"kind": "참여연구원", "base": base, "rate": rate, **kw}


def full_input(**over) -> BudgetInput:
    raw = {
        "months": "12",
        "internal": [labor("5,000", "50"), labor("4321", "33.3")],
        "none": ["external", "commissioned"],
        "equipment": [{"item": "시험용 계측기", "amount": "5,000"}],
        "activity": {
            "domestic_travel": {"basis": "현장 조사", "amount": "1,200"},
            "printing": {"basis": "보고서 인쇄", "amount": "300"},
        },
        "indirect": [{"item": "성과 홍보물", "amount": "2,000"}],
    }
    raw.update(over)
    return BudgetInput.model_validate(raw)


def amounts(result) -> dict[str, int | None]:
    return {ln.key: ln.amount for ln in result.lines}


# ── 내부인건비 ──────────────────────────────────────────────
@pytest.mark.parametrize(
    ("base", "rate", "months", "expected"),
    [
        ("5000", "50", 12, 30_000),
        ("4321", "33.3", 12, 17_266),
        ("1001", "50", 1, 500),  # 500.5 → 500 (버림)
        ("999.999", "100", 1, 999),  # 999.999 → 999
        ("3000", "100", 6, 18_000),  # 딱 떨어짐
    ],
)
def test_internal_labor_is_base_times_months_times_rate_floored(base, rate, months, expected):
    b, _ = pb.parse_base(base)
    r, _ = pb.parse_rate(rate)
    assert pb.labor_amount(b, months, r) == expected


def test_full_budget_by_hand():
    result = pb.compute(full_input())
    assert result.internal_amounts == [30_000, 17_266]
    assert amounts(result) == {
        "labor_internal": 47_266,
        "labor_external": 0,  # '해당 없음'
        "labor_subtotal": 47_266,
        "direct_equipment": 5_000,
        "direct_activity": 1_500,
        "direct_subtotal": 6_500,
        "commissioned": 0,  # '해당 없음'
        "indirect": 2_000,
        "total": 55_766,
    }
    assert result.indirect_cap == 2_363  # 47,266 × 5% = 2,363.3 → 2,363
    assert not result.indirect_over
    assert result.problems == [] and result.warnings == []


# ── 과학문화활동비 상한 ─────────────────────────────────────
@pytest.mark.parametrize(
    ("indirect", "over"),
    [("1,000", False), ("1,001", True), ("999", False)],
)
def test_indirect_cap_is_five_percent_of_labor_exactly_five_passes(indirect, over):
    inp = full_input(
        internal=[labor("2000", "100", note="")],  # 2,000 × 10 × 100% = 20,000 → 상한 1,000
        months="10",
        indirect=[{"item": "홍보", "amount": indirect}],
    )
    result = pb.compute(inp)
    assert amounts(result)["labor_subtotal"] == 20_000
    assert result.indirect_cap == 1_000
    assert result.indirect_over is over
    assert any("5%" in w for w in result.warnings) is over


def test_indirect_cap_compares_with_the_unrounded_five_percent():
    # 21,517 × 5% = 1,075.85 — 화면 상한은 1,075, 1,075 는 통과, 1,076 은 넘음
    inp = full_input(
        months="1",
        internal=[labor("21517", "100")],
        indirect=[{"item": "홍보", "amount": "1076"}],
    )
    result = pb.compute(inp)
    assert result.indirect_cap == 1_075 and result.indirect_over
    ok = full_input(
        months="1", internal=[labor("21517", "100")], indirect=[{"item": "홍보", "amount": "1075"}]
    )
    assert not pb.compute(ok).indirect_over


def test_cap_is_blank_when_labor_is_blank():
    inp = full_input(none=["commissioned"])  # 외부인건비 모름 → 인건비 소계 모름
    result = pb.compute(inp)
    assert amounts(result)["labor_external"] is None
    assert amounts(result)["labor_subtotal"] is None
    assert result.indirect_cap is None and not result.indirect_over
    assert any("상한" in w for w in result.warnings)


# ── 빈칸은 0 이 아니다 ──────────────────────────────────────
def test_blank_values_never_become_zero():
    result = pb.compute(BudgetInput())
    assert all(v is None for v in amounts(result).values())
    assert result.indirect_cap is None
    by_key = {ln.key: ln for ln in result.lines}
    assert by_key["labor_external"].missing  # 까닭을 적는다
    values = pb.form_values(BudgetInput(), result)
    assert values["budget_total"]["total"]["year1"] == ""
    assert values["cost_period"] == ""


def test_one_missing_rate_blanks_that_row_and_every_total_that_needs_it():
    inp = full_input(internal=[labor("5000", "50"), labor("4000", "")])
    result = pb.compute(inp)
    assert result.internal_amounts == [30_000, None]
    a = amounts(result)
    assert a["labor_internal"] is None and a["labor_subtotal"] is None and a["total"] is None
    assert a["direct_subtotal"] == 6_500  # 기대지 않는 합계는 그대로


def test_months_missing_blanks_internal_labor():
    result = pb.compute(full_input(months=""))
    assert result.months is None and result.internal_amounts == [None, None]
    assert pb.MONTHS_MISSING in result.warnings


def test_a_row_with_text_but_no_amount_blanks_the_category():
    inp = full_input(equipment=[{"item": "시험용 계측기", "amount": "5000"}, {"item": "부품"}])
    a = amounts(pb.compute(inp))
    assert a["direct_equipment"] is None and a["direct_subtotal"] is None and a["total"] is None


def test_none_is_ignored_when_rows_exist():
    inp = full_input(
        external=[{"name": "외부 연구원", "amount": "1,000"}], none=["external", "commissioned"]
    )
    assert amounts(pb.compute(inp))["labor_external"] == 1_000


def test_typos_are_problems_and_count_as_blank():
    inp = full_input(internal=[labor("오천", "150")], months="0")
    result = pb.compute(inp)
    fields = {p.field for p in result.problems}
    assert {"months", "internal.0.base", "internal.0.rate"} <= fields
    assert result.internal_amounts == [None]


# ── 연구기간 달 수 ──────────────────────────────────────────
@pytest.mark.parametrize(
    ("start", "due", "months"),
    [
        (date(2027, 1, 1), date(2027, 12, 31), 12),
        (date(2027, 3, 1), date(2027, 8, 31), 6),
        (date(2027, 8, 31), date(2028, 2, 29), 6),  # 말일 규칙 (2028 윤년)
        (date(2027, 1, 15), date(2028, 1, 14), 12),
        (date(2027, 3, 2), date(2027, 12, 31), None),  # 달 단위로 떨어지지 않음
        (date(2027, 1, 1), None, None),
        (date(2027, 5, 1), date(2027, 4, 1), None),
    ],
)
def test_period_months_only_when_whole_months(start, due, months):
    assert pb.period_months(start, due) == months


def test_project_months_is_the_default_and_input_wins():
    inp = full_input(months="")
    r = pb.compute(inp, project_months=6)
    assert r.months == 6 and r.months_source == "project"
    r = pb.compute(full_input(months="3"), project_months=6)
    assert r.months == 3 and r.months_source == "input"


# ── 서식 칸 값 ──────────────────────────────────────────────
def test_form_values_fit_the_registered_form(plan_spec):
    inp = full_input()
    result = pb.compute(inp, project_single_year=True)
    values = pb.form_values(inp, result)
    clean = form_rules.normalize(plan_spec, values)
    total = {
        row_key: row
        for row_key, row in zip(
            [r.key for r in plan_spec.section("budget_total").rows],
            clean["budget_total"],
            strict=False,
        )
    }
    assert total["labor_internal"] == {"year1": "47,266", "sum": "47,266"}
    assert total["total"]["year1"] == "55,766"
    assert "note" not in total["labor_internal"]  # 인쇄된 '미지급' 을 덮지 않는다
    assert clean["cost_labor_internal"][1]["amount"] == "17,266"
    assert clean["cost_labor_internal"][0]["base"] == "5,000"
    assert clean["cost_period"] == "12"


def test_sum_column_only_for_single_year(plan_spec):
    inp = full_input()
    values = pb.form_values(inp, pb.compute(inp, project_single_year=False))
    assert "sum" not in values["budget_total"]["total"]
    values = pb.form_values(inp, pb.compute(inp.model_copy(update={"single_year": True})))
    assert values["budget_total"]["total"]["sum"] == "55,766"


def test_coerce_input_refuses_bad_shapes():
    with pytest.raises(ValueError):
        pb.coerce_input({"activity": {"unknown_row": {"amount": "1"}}})
    with pytest.raises(ValueError):
        pb.coerce_input({"internal": [{"x": 1}]})
    with pytest.raises(ValueError):
        pb.coerce_input({"equipment": [{"amount": "1"}] * 3}, max_rows=2)


@pytest.fixture(scope="module")
def plan_spec():
    from pathlib import Path

    from rra.config_loader import forms_config
    from rra.settings import Settings

    root = Path(__file__).parents[2] / "config"
    return forms_config(Settings(_env_file=None, config_dir=root))["bylaw_annex03"]


# ── 1차년도 기준 (검토 #229-1) ────────────────────────────────
@pytest.mark.parametrize(
    ("start", "due", "months", "note"),
    [
        (date(2027, 1, 1), date(2028, 12, 31), 12, "1차년도(2027년) 기준"),  # 두 해 → 그해 말까지
        (date(2027, 7, 1), date(2028, 6, 30), 6, "1차년도(2027년) 기준"),  # 해 중간 착수
        (date(2027, 3, 1), date(2027, 8, 31), 6, "1차년도(2027년) 기준"),  # 한 해 안
        (
            date(2027, 3, 2),
            date(2028, 2, 28),
            None,
            "1차년도(2027년) 기준",
        ),  # 3-02~12-31 은 꼭 떨어지지 않음
        (date(2027, 11, 15), date(2028, 11, 14), None, "1차년도(2027년) 기준"),
        (None, None, None, "당해연도 기준"),
    ],
)
def test_first_year_months(start, due, months, note):
    assert pb.first_year_months(start, due) == months
    assert pb.year_note(start, due) == note


def test_two_year_project_puts_first_year_money_in_year1_and_leaves_sum_blank():
    # 손 계산: 2027-01-01~2028-12-31 → 1차년도 12개월, 5,000 × 12 × 50% = 30,000
    # (전체 24개월의 60,000 이 아님)
    start, due = date(2027, 1, 1), date(2028, 12, 31)
    inp = BudgetInput.model_validate(
        {
            "internal": [labor("5000", "50")],
            "none": ["external", "equipment", "activity", "commissioned", "indirect"],
        }
    )
    result = pb.compute(
        inp,
        project_months=pb.first_year_months(start, due),
        project_single_year=pb.single_year_of(start, due),
        year_note=pb.year_note(start, due),
    )
    assert result.months == 12 and result.year_note == "1차년도(2027년) 기준"
    values = pb.form_values(inp, result)
    assert values["budget_total"]["labor_internal"] == {"year1": "30,000"}  # '계' 열은 비움
    assert values["budget_year"]["total"] == {"amount": "30,000"}
    assert "금액 기준: 1차년도(2027년) 기준" in pb.summary_lines(result)


def test_mid_year_start_counts_only_the_first_year_months():
    # 2027-07-01~2028-06-30 → 1차년도 6개월, 4,000 × 6 × 25% = 6,000
    start, due = date(2027, 7, 1), date(2028, 6, 30)
    inp = BudgetInput.model_validate({"internal": [labor("4000", "25")]})
    result = pb.compute(inp, project_months=pb.first_year_months(start, due))
    assert result.internal_amounts == [6_000]


# ── 내부인건비 '해당 없음' (검토 #229-5) ─────────────────────────
def test_internal_none_is_zero_so_the_total_can_be_known():
    inp = BudgetInput.model_validate(
        {
            "none": ["internal", "external", "equipment", "activity", "indirect"],
            "commissioned": [{"task": "시험 용역", "total": "20,000"}],
        }
    )
    a = amounts(pb.compute(inp))
    assert a["labor_internal"] == 0 and a["labor_subtotal"] == 0 and a["total"] == 20_000
    blank = amounts(pb.compute(inp.model_copy(update={"none": ["external"]})))
    assert blank["labor_internal"] is None  # 고르지 않으면 여전히 빈칸


def test_row_cap_default_matches_settings():
    from rra.domain.models.plans import MAX_BUDGET_ROWS, PlansSettings

    assert PlansSettings().max_budget_rows == MAX_BUDGET_ROWS
    pb.coerce_input({"equipment": [{"amount": "1"}] * MAX_BUDGET_ROWS})
    with pytest.raises(ValueError):
        pb.coerce_input({"equipment": [{"amount": "1"}] * (MAX_BUDGET_ROWS + 1)})
