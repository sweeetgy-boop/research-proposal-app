"""타당성 검토서 규칙 (ADR 0094) — 제13조② 점검·제14조① 4개 기준 표·중복성 행·AI 응답 검증·
자가 점검 보기. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import itertools
import random
from pathlib import Path

import pytest
from pydantic import ValidationError

from rra.config_loader import forms_config
from rra.domain.models import OverlapAlert
from rra.domain.models.feasibility import (
    CRITERIA,
    FeasibilityReview,
    Opinion,
    SelfCheck,
)
from rra.domain.rules import feasibility as rules
from rra.domain.rules import forms as form_rules
from rra.settings import Settings

ROOT_CONFIG = Path(__file__).parents[2] / "config"
GRADE_KEYS = {"suggested_grade", "grade_reason", "grade_basis", "grade"}


@pytest.fixture(scope="module")
def forms():
    return forms_config(Settings(_env_file=None, config_dir=ROOT_CONFIG))


@pytest.fixture(scope="module")
def spec(forms):
    return forms["bylaw_annex02"]


@pytest.fixture(scope="module")
def review_spec(forms):
    return forms["standard_annex02"]


def full(spec, **over):
    """여섯 사항이 모두 적힌 지어낸 제안서."""
    values = {
        "title": "시험 배수 개선 연구",
        "budget_account": "시험연구비",
        "budget_amount": "12,000",
        "tech_importance": ["배수로가 자주 막혀 노반이 젖는다."],
        "objective": ["배수 상태를 미리 알아낸다."],
        "method": ["현장 조사 뒤 시험 구간에 센서를 둔다."],
        "expected_management": ["점검 일을 줄인다."],
        "expected_technology": ["감지 기술을 얻는다."],
        "expected_standing": ["안전 관리 사례가 된다."],
        "utilization": ["시설 점검 계획에 넣는다."],
        "department": "시험연구처",
    }
    values.update(over)
    return form_rules.normalize(spec, values)


def alert(doc_id: str, **kw) -> OverlapAlert:
    base = {"title": f"지어낸 과제 {doc_id}", "tier": "own", "similarity": 0.81, "blocking": False}
    base.update(kw)
    return OverlapAlert(doc_id=doc_id, **base)


# ── 제13조② 필수 기재사항 ────────────────────────────────
def test_all_six_items_filled(spec):
    checks = rules.required_checks(spec, full(spec))
    assert [c.key for c in checks] == [
        "method",
        "content",
        "necessity",
        "utilization",
        "effects",
        "budget",
    ]
    assert [c.label for c in checks] == [
        "연구방법",
        "연구내용",
        "연구의 필요성",
        "활용계획",
        "기대효과",
        "필요한 예산",
    ]
    assert all(c.status == "filled" and c.empty == [] for c in checks)
    assert rules.missing_required(checks) == []
    assert rules.required_advice(checks) == []


@pytest.mark.parametrize(
    ("blank", "key", "status"),
    [
        ({"method": []}, "method", "missing"),
        ({"method": []}, "content", "missing"),
        ({"tech_importance": []}, "necessity", "missing"),
        ({"utilization": []}, "utilization", "missing"),
        ({"expected_management": []}, "effects", "partial"),
        (
            {"expected_management": [], "expected_technology": [], "expected_standing": []},
            "effects",
            "missing",
        ),
        ({"budget_amount": ""}, "budget", "missing"),
    ],
)
def test_each_item_is_reported_when_empty(spec, blank, key, status):
    checks = {c.key: c for c in rules.required_checks(spec, full(spec, **blank))}
    assert checks[key].status == status
    assert {k for k, v in blank.items() if not v} & set(checks[key].items) <= set(checks[key].empty)
    assert checks[key].empty_titles  # 화면 이름 (서식 항목 제목)
    others = [c for k, c in checks.items() if k != key and c.status != "filled"]
    assert all(set(c.items) & set(blank) for c in others)  # 다른 사항은 그대로


@pytest.mark.parametrize("sample", ["00", "- 00", "  ", "○", "0", "( )", "-"])
def test_form_sample_text_counts_as_empty(spec, sample):
    values = full(spec, method=[sample], budget_amount=sample if sample.strip() else "")
    checks = {c.key: c for c in rules.required_checks(spec, values)}
    assert checks["method"].status == "missing"
    assert checks["budget"].status == "missing"


def test_one_of_several_items_is_enough_where_any_counts(spec):
    values = full(spec, tech_importance=[], policy_importance=["정책 문장."])
    assert {c.key: c.status for c in rules.required_checks(spec, values)}["necessity"] == "filled"
    values = full(spec, utilization=[], utilization_methods=["manual"])
    assert {c.key: c.status for c in rules.required_checks(spec, values)}["utilization"] == "filled"
    budget = {c.key: c.status for c in rules.required_checks(spec, full(spec, budget_amount="1"))}
    assert budget["budget"] == "filled"  # 0 이 아닌 금액은 경계에서도 기재됨


def test_advice_names_the_empty_items(spec):
    advice = rules.required_advice(rules.required_checks(spec, full(spec, budget_amount="")))
    assert [a.text for a in advice] == [
        "'필요한 예산' 기재가 비어 있습니다 — 소요예산(추정액) 금액(천원) 항목을 채워 주십시오."
    ]


# ── 제14조① 4개 기준 표 ─────────────────────────────────
def test_criteria_table_is_always_four_rows_in_article_order(spec):
    for found in ({}, None, {"method": rules.CriterionRow(key="method", label="x", verdict="met")}):
        table = rules.criteria_table(found, spec)
        assert [r.key for r in table] == ["scope", "overlap", "method", "practical"]
        assert [r.label for r in table] == [label for _, label in CRITERIA]
        assert all(r.verdict_label for r in table)
    table = rules.criteria_table({}, spec)
    assert all(r.verdict == "unknown" and r.reason == "" and r.basis == [] for r in table)


# ── 중복성 행 = 엔진 결과 그대로 ─────────────────────────
def test_overlap_rows_keep_engine_rows_exactly():
    alerts = [
        alert("own:a", blocking=True, judgment="same"),
        alert("ntis:b", judgment="partial"),
        alert("alio:c", judgment="different"),
        alert("own:d"),
    ]
    rng = random.Random(7)
    for _ in range(10):
        shuffled = alerts[:]
        rng.shuffle(shuffled)
        rows = rules.overlap_rows(shuffled, {"ntis:b"})
        assert [r.doc_id for r in rows] == [a.doc_id for a in shuffled]  # 더하기·빼기·순서 없음
        assert [r.blocking for r in rows] == [a.blocking for a in shuffled]
        assert [r.similar for r in rows] == [a.doc_id == "ntis:b" for a in shuffled]
    assert rules.overlap_rows([], set()) == []
    row = rules.overlap_rows(alerts[:1], set())[0]
    assert row.judgment_label == "같음" and row.source_label and row.title == "지어낸 과제 own:a"


def test_overlap_lines_summarise_without_new_judgment():
    rows = rules.overlap_rows([alert("own:a", blocking=True), alert("own:b")], {"own:a"})
    lines = rules.overlap_lines(rows)
    assert (
        lines[0] == "유사과제 검색 결과 2건 가운데 확인이 필요한 과제 1건, 유사함으로 본 과제 1건"
    )
    assert len(lines) == 2 and "지어낸 과제 own:a" in lines[1]
    assert rules.overlap_lines([]) == ["유사과제 검색에서 비슷한 과제를 찾지 못했습니다."]


# ── 등급 값 ─────────────────────────────────────────────
def test_grade_values_are_only_a_b_c():
    base = {"origin": "run"}
    assert FeasibilityReview(**base, suggested_grade="b").suggested_grade == "B"
    assert FeasibilityReview(**base, suggested_grade=None).suggested_grade is None
    assert FeasibilityReview(**base, suggested_grade="").suggested_grade is None
    for bad in ("D", "AB", "A+", 1, "에이"):
        with pytest.raises(ValidationError):
            FeasibilityReview(**base, suggested_grade=bad)


# ── AI 응답 검증 ────────────────────────────────────────
def _ai(spec, proposal, rows=(), **data):
    return rules.parse_ai(data, spec=spec, proposal=proposal, rows=list(rows))


def test_opinions_with_made_up_numbers_or_unknown_items_are_dropped(spec):
    proposal = full(spec)
    out = _ai(
        spec,
        proposal,
        necessity=[
            {"text": "배수 개선이 필요함.", "basis": ["tech_importance"]},
            {"text": "사고가 30% 줄어듦.", "basis": ["tech_importance"]},  # 제안서에 없는 수치
            {"text": "다른 항목을 봄.", "basis": ["no_such_item"]},  # 서식에 없는 항목
            {"text": "정책상 필요함.", "basis": ["policy_importance"]},  # 빈 항목만 가리킴
            {"text": "근거 없음.", "basis": []},
            {"text": "문서 own:abc 와 같음.", "basis": ["method"]},  # 내부 번호
            "글자만",
        ],
        rd_cost=[{"text": "소요예산 12,000천원은 조사 범위에 맞음.", "basis": ["budget_amount"]}],
    )
    assert [o.text for o in out.necessity] == ["배수 개선이 필요함."]
    assert [o.text for o in out.rd_cost] == ["소요예산 12,000천원은 조사 범위에 맞음."]
    assert out.dropped == 6


def test_row_references_are_checked_against_the_overlap_table(spec):
    rows = rules.overlap_rows([alert("own:a", blocking=True), alert("own:b")], set())
    out = _ai(
        spec,
        full(spec),
        rows=rows,
        criteria={
            "overlap": {"verdict": "partly", "reason": "확인 필요 과제가 있음.", "rows": ["S1"]},
            "scope": {"verdict": "met", "reason": "범위가 맞음.", "rows": ["S9"]},  # 없는 행
            "method": {"verdict": "great", "reason": "방법이 있음.", "basis": ["method"]},
        },
    )
    assert out.criteria["overlap"].rows == ["own:a"]  # 행 번호 → 엔진 결과의 문서 (화면은 제목)
    assert "scope" not in out.criteria
    assert out.criteria["method"].verdict == "unknown"  # 모르는 판단 값은 판단 보류
    assert out.dropped == 1


def test_no_budget_means_no_cost_opinions(spec):
    out = _ai(
        spec,
        full(spec, budget_amount=""),
        rd_cost=[{"text": "예산이 적정함.", "basis": ["method"]}],
    )
    assert out.rd_cost == [] and out.dropped == 1
    assert rules.rd_cost_lines(full(spec, budget_amount=""), [Opinion(text="x")]) == []


def test_grade_needs_a_valid_value_and_grounded_reason(spec):
    proposal = full(spec)
    ok = _ai(spec, proposal, grade={"value": "a", "reason": "필요함.", "basis": ["objective"]})
    assert ok.grade == "A" and ok.grade_reason == "필요함." and ok.grade_basis == ["objective"]
    for bad in (
        {"value": "D", "reason": "필요함.", "basis": ["objective"]},
        {"value": "A", "reason": "필요함.", "basis": []},
        {"value": "A", "reason": "3년 안에 끝남.", "basis": ["objective"]},
        {"value": None, "reason": "모름."},
        "A",
    ):
        assert _ai(spec, proposal, grade=bad).grade is None
    assert rules.parse_ai(["not", "object"], spec=spec, proposal=proposal, rows=[]) is None


# ── 서식 칸 값 ──────────────────────────────────────────
def test_form_values_leave_grade_and_reviewer_cells_blank(spec, review_spec):
    rows = rules.overlap_rows([alert("own:a", blocking=True)], set())
    values = rules.form_values(
        review_spec,
        full(spec),
        rows=rows,
        overlap_checked=True,
        necessity=[Opinion(text="필요함.")],
        rd_cost=[Opinion(text="적정함.")],
    )
    assert values["grade"] == "" and values["result_reason"] == []
    assert values["other_opinion"] == [] and values["reviewer"] == ""
    assert values["reviewed_on"] == "" and values["contact"] == ""
    assert values["project_title"] == "시험 배수 개선 연구"
    assert values["proposer_department"] == ["시험연구처"]
    assert values["research_objective"] == ["배수 상태를 미리 알아낸다."]
    assert values["review_background"] == [
        "시험연구처에서 제안한 「시험 배수 개선 연구」 과제의 연구과제 타당성 검토 "
        "(수행기준 제11조)"
    ]
    assert values["prior_research"][0].startswith("유사과제 검색 결과 1건")
    assert values["necessity"] == ["필요함."]
    assert values["rd_cost"] == ["제안서 소요예산(추정액): 시험연구비 12,000천원", "적정함."]
    unchecked = rules.form_values(
        review_spec, full(spec, budget_amount=""), rows=[], overlap_checked=False
    )
    assert unchecked["prior_research"] == [] and unchecked["rd_cost"] == []


# ── 자가 점검 보기 ──────────────────────────────────────
def _keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


def test_self_check_view_never_carries_grade_fields():
    assert not GRADE_KEYS & set(SelfCheck.model_fields)
    inputs = []
    for grade, reason in itertools.product(("A", "B", "C", None), ("", "사유 문장.")):
        inputs.append(FeasibilityReview(origin="run", suggested_grade=grade, grade_reason=reason))
        inputs.append(
            {
                "origin": "upload",
                "suggested_grade": grade,
                "grade_reason": reason,
                "grade": grade,
                "grade_basis": ["method"],
                "notices": ["안내"],
            }
        )
    for item in inputs:
        view = rules.self_check_view(item)
        assert isinstance(view, SelfCheck)
        dumped = view.model_dump(mode="json")
        assert not GRADE_KEYS & _keys(dumped)
    assert rules.self_check_view(inputs[1]).notices == ["안내"]  # 나머지 내용은 그대로
