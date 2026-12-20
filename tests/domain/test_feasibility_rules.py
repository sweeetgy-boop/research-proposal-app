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
            # '중복 여부' 는 AI 가 써도 받지 않는다 — 엔진 결과로만 (overlap_criterion)
            "overlap": {"verdict": "met", "reason": "중복되는 과제가 없음.", "rows": ["S1"]},
            "practical": {"verdict": "partly", "reason": "확인 필요 과제가 있음.", "rows": ["S1"]},
            "scope": {"verdict": "met", "reason": "범위가 맞음.", "rows": ["S9"]},  # 없는 행
            "method": {"verdict": "great", "reason": "방법이 있음.", "basis": ["method"]},
        },
    )
    assert "overlap" not in out.criteria
    assert out.criteria["practical"].rows == ["own:a"]  # 행 번호 → 엔진 결과의 문서 (화면은 제목)
    assert "scope" not in out.criteria
    assert out.criteria["method"].verdict == "unknown"  # 모르는 판단 값은 판단 보류
    method = _ai(
        spec,
        full(spec),
        criteria={"method": {"verdict": "no_overlap", "reason": "방법.", "basis": ["method"]}},
    )
    assert method.criteria["method"].verdict == "unknown"  # 중복 전용 판단 값은 AI 가 쓸 수 없다
    assert out.dropped == 1


def test_overlap_criterion_comes_only_from_the_engine():
    blocking = rules.overlap_rows([alert("own:a", blocking=True), alert("own:b")], {"own:b"})
    row = rules.overlap_criterion(blocking, "checked")
    assert (row.verdict, row.verdict_label) == ("needs_check", "확인 필요")
    assert row.rows == ["own:a", "own:b"]
    assert (
        row.reason == "유사과제 검색 결과 2건 가운데 확인이 필요한 과제 1건, 유사함으로 본 과제 1건"
    )
    similar = rules.overlap_criterion(rules.overlap_rows([alert("own:b")], {"own:b"}), "checked")
    assert (similar.verdict, similar.verdict_label) == ("partial_overlap", "일부 겹침")
    clear = rules.overlap_criterion(rules.overlap_rows([alert("own:c")], set()), "checked")
    assert (clear.verdict, clear.verdict_label) == ("no_overlap", "확인된 유사 과제 없음")
    assert clear.rows == []
    for status in ("failed", "skipped"):
        none = rules.overlap_criterion(blocking, status)
        assert none.verdict == "unknown" and none.rows == []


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


# ── 등급을 가리키는 글 ──────────────────────────────────
@pytest.mark.parametrize(
    "text",
    [
        "B등급 수준의 제안임.",
        "A 등급으로 볼 만함.",
        "등급은 C 로 보임.",
        "등급: A",
        "B등급에 가까움.",
        "C등급으로 판단됨.",
        "A등급을 부여할 만함.",
        "검토결과 등급은 B 가 적절함.",
        "A등급 제안으로 볼 수 있음.",
        "평가 등급 B",
        "평가 등급은 A 임.",
        "B급 제안임.",
        "C급 과제로 봄.",
        "B 등급이 타당함.",
        "참고 등급을 높게 줄 수 있음.",
    ],
)
def test_grade_talk_is_recognised(text):
    assert rules.mentions_grade(text)


@pytest.mark.parametrize(
    "text", ["배수 개선이 필요함.", "B-1 구간을 시험함.", "보안 수준이 높음.", "ABC 분석"]
)
def test_plain_text_is_not_grade_talk(text):
    assert not rules.mentions_grade(text)


def test_grade_talk_is_dropped_outside_the_grade_reason(spec):
    out = _ai(
        spec,
        full(spec),
        necessity=[{"text": "B등급 수준으로 필요함.", "basis": ["tech_importance"]}],
        advice=[{"text": "등급은 A 로 올릴 수 있음.", "basis": ["method"]}],
        criteria={
            "scope": {"verdict": "met", "reason": "A등급 수준의 범위임.", "basis": ["objective"]}
        },
        grade={"value": "B", "reason": "B등급 — 세부 검토가 필요함.", "basis": ["method"]},
    )
    assert out.necessity == [] and out.advice == [] and "scope" not in out.criteria
    assert out.grade == "B" and out.grade_reason.startswith("B등급")  # 등급 사유만 등급을 말한다
    no_grade = rules.parse_ai(
        {"grade": {"value": "A", "reason": "필요함.", "basis": ["method"]}},
        spec=spec,
        proposal=full(spec),
        rows=[],
        want_grade=False,
    )
    assert no_grade.grade is None and no_grade.dropped == 0  # 자가 점검은 등급 칸을 읽지 않는다


def test_self_check_view_scrubs_grade_talk():
    review = FeasibilityReview(
        origin="run",
        suggested_grade="B",
        criteria=[
            rules.CriterionRow(key="scope", label="x", verdict="met", reason="B등급 수준."),
            rules.CriterionRow(key="method", label="y", verdict="partly", reason="방법이 있음."),
        ],
        advice=[Opinion(text="A등급을 받으려면 고침."), Opinion(text="방법을 밝힘.")],
        necessity=[Opinion(text="등급은 C 로 봄.")],
        notices=["참고 등급 안내", "보통 안내"],
    )
    view = rules.self_check_view(review)
    assert [o.text for o in view.advice] == ["방법을 밝힘."] and view.necessity == []
    assert view.criteria[0].reason == "" and view.criteria[0].verdict == "unknown"
    assert view.criteria[1].reason == "방법이 있음."
    assert view.notices == ["보통 안내"]


# ── 근거가 될 수 없는 항목·섞인 근거 ─────────────────────
def test_title_or_department_alone_is_not_evidence(spec):
    out = _ai(
        spec,
        full(spec),
        necessity=[
            {"text": "과제명이 좋음.", "basis": ["title"]},
            {"text": "부서가 맞음.", "basis": ["department", "title"]},
            {"text": "필요함.", "basis": ["title", "tech_importance"]},
        ],
        grade={"value": "A", "reason": "제목이 분명함.", "basis": ["title"]},
    )
    assert [o.text for o in out.necessity] == ["필요함."]
    assert out.necessity[0].basis == ["tech_importance"]  # 제목은 근거 목록에서도 뺀다
    assert out.grade is None


def test_one_unknown_basis_key_drops_the_whole_opinion(spec):
    out = _ai(
        spec,
        full(spec),
        necessity=[
            {"text": "섞인 근거.", "basis": ["tech_importance", "not_a_form_item"]},
            {"text": "맞는 근거.", "basis": ["tech_importance", "method"]},
        ],
    )
    assert [o.text for o in out.necessity] == ["맞는 근거."] and out.dropped == 1


# ── 다시 검토할 때 사람이 고친 칸 ────────────────────────
def test_keep_human_edits(review_spec):
    generated = form_rules.normalize(
        review_spec, {"project_title": "옛 제목", "necessity": ["옛 의견."]}
    )
    current = dict(generated) | {
        "necessity": ["검토자가 고친 의견."],
        "reviewer": "검토 담당",
        "result_reason": ["검토자 사유."],
    }
    fresh = form_rules.normalize(
        review_spec, {"project_title": "새 제목", "necessity": ["새 의견."], "grade": "A"}
    )
    out = rules.keep_human_edits(review_spec, generated=generated, current=current, fresh=fresh)
    assert out["project_title"] == "새 제목"  # 손대지 않은 앱 칸은 새로
    assert out["necessity"] == ["검토자가 고친 의견."]  # 사람이 고친 칸은 그대로
    assert out["reviewer"] == "검토 담당" and out["result_reason"] == ["검토자 사유."]
    assert out["grade"] == ""
    legacy = rules.keep_human_edits(review_spec, generated=None, current=current, fresh=fresh)
    assert legacy["necessity"] == ["새 의견."] and legacy["reviewer"] == "검토 담당"


def test_grade_wording_already_in_the_proposal_is_kept(spec):
    """제안서 본문에 같은 등급 표현이 있으면 제안서의 말을 옮긴 것 — 거르지 않는다."""
    text = "B등급 수준 교량의 보수 주기를 정함."
    assert rules.mentions_grade(text)
    assert not rules.mentions_grade(text, ["대상은 B등급 수준 교량이다."])
    assert rules.mentions_grade(
        "B등급 수준이고 A등급을 부여함.", ["B등급 수준 교량"]
    )  # 하나라도 새 말이면 거른다
    proposal = full(spec, tech_importance=["안전점검 결과 B등급 수준 교량이 늘었다."])
    out = _ai(
        spec,
        proposal,
        necessity=[{"text": "B등급 수준 교량 보수가 필요함.", "basis": ["tech_importance"]}],
    )
    assert [o.text for o in out.necessity] == ["B등급 수준 교량 보수가 필요함."]
    # 자가 점검은 본문 허용 없이 — 판정 말투는 무조건 버린다
    view = rules.self_check_view(
        FeasibilityReview(
            origin="run", proposal=proposal, advice=[Opinion(text="B등급 수준 교량을 먼저 봄.")]
        )
    )
    assert view.advice == []


def test_blocking_and_similar_rows_are_counted_the_same_everywhere():
    rows = rules.overlap_rows(
        [alert("own:a", blocking=True), alert("own:b"), alert("own:c")], {"own:a", "own:b"}
    )
    summary = "유사과제 검색 결과 3건 가운데 확인이 필요한 과제 1건, 유사함으로 본 과제 2건"
    assert rules.overlap_counts(rows) == (3, 1, 2)
    assert rules.overlap_lines(rows)[0] == summary
    assert rules.overlap_criterion(rows, "checked").reason == summary


# ── 공용 문서 경로 저장 규칙 (#227) ──────────────────────
def test_guard_review_keeps_app_fields_and_blank_grade(review_spec):
    from rra.domain.rules.project_docs import GuardRejected

    with pytest.raises(GuardRejected):
        rules.guard_review(review_spec, None, {"values": {}})
    current = {
        "values": form_rules.normalize(review_spec, {"project_title": "제목"}),
        "review": {"suggested_grade": "B"},
        "generated": {"project_title": "제목"},
        "source": {"origin": "run"},
    }
    out = rules.guard_review(
        review_spec,
        current,
        {
            "values": {"grade": "A", "result_reason": ["사유."]},
            "review": {"suggested_grade": "A"},
            "generated": {},
            "extra": 1,
        },
    )
    assert out["values"]["grade"] == "" and out["values"]["result_reason"] == ["사유."]
    assert out["values"]["project_title"] == "제목"  # 보내지 않은 칸은 그대로
    assert out["review"] == {"suggested_grade": "B"} and out["generated"] == {
        "project_title": "제목"
    }
    assert "extra" not in out
    with pytest.raises(GuardRejected):
        rules.guard_review(review_spec, current, {"values": {"nope": "x"}})
    with pytest.raises(GuardRejected):
        rules.guard_review(review_spec, current, {"values": "글"})


def test_guard_self_check_refuses_create_grade_and_changes():
    from rra.domain.rules.project_docs import GuardRejected

    current = {"check": {"advice": []}, "source": {"origin": "run"}}
    assert rules.guard_self_check(current, dict(current)) == current
    for bad in (
        None,
        {"check": {"advice": [], "suggested_grade": "B"}, "source": {"origin": "run"}},
        {"check": {"advice": [{"text": "바꿈"}]}, "source": {"origin": "run"}},
    ):
        with pytest.raises(GuardRejected):
            if bad is None:
                rules.guard_self_check(None, current)
            else:
                rules.guard_self_check(current, bad)


BODY_GRADE = "대상 교량은 현재 C등급 수준으로 보수가 시급하다."
SELF_GRADING = "C등급 수준의 제안이므로 연구 방법을 보완하면 좋음."


def test_body_wording_does_not_cover_grading_this_proposal(spec):
    """검토자 재현 — 본문에 'C등급 수준' 이 있어도 이 제안을 등급 매기는 문장은 버린다."""
    assert rules.mentions_grade(SELF_GRADING, [BODY_GRADE])
    assert rules.mentions_grade("본 과제는 C등급 수준임.", [BODY_GRADE])
    assert not rules.mentions_grade("C등급 수준 교량부터 보수함.", [BODY_GRADE])
    proposal = full(spec, tech_importance=[BODY_GRADE])
    answer = {
        "advice": [
            {"text": SELF_GRADING, "basis": ["method"]},
            {"text": "C등급 수준 교량부터 보수 순서를 정함.", "basis": ["tech_importance"]},
        ]
    }
    review = rules.parse_ai(answer, spec=spec, proposal=proposal, rows=[])
    assert [o.text for o in review.advice] == ["C등급 수준 교량부터 보수 순서를 정함."]
    check = rules.parse_ai(answer, spec=spec, proposal=proposal, rows=[], want_grade=False)
    assert check.advice == []  # 자가 점검은 본문 허용 없음
