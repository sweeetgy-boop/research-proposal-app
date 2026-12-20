"""연구계획서 이어 쓰기·평가 기준 자가 점검 규칙 (ADR 0095). 자료는 모두 지어낸 것이다."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from rra.config_loader import forms_config
from rra.domain.models.feasibility import OverlapRow
from rra.domain.models.plans import EVAL_KEYS, BudgetInput
from rra.domain.rules import forms as form_rules
from rra.domain.rules import plans as rules
from rra.domain.rules.project_docs import GuardRejected
from rra.settings import Settings

ROOT = Path(__file__).parents[2] / "config"


@pytest.fixture(scope="module")
def forms():
    return forms_config(Settings(_env_file=None, config_dir=ROOT))


@pytest.fixture(scope="module")
def plan_spec(forms):
    return forms["bylaw_annex03"]


@pytest.fixture(scope="module")
def proposal_spec(forms):
    return forms["bylaw_annex02"]


@pytest.fixture(scope="module")
def eval_spec(forms):
    return forms["standard_annex04"]


PROPOSAL = {
    "title": "시험 배수로 점검 자동화 연구",
    "tech_importance": ["배수로 막힘을 사람이 눈으로 확인해 점검 주기가 길다."],
    "objective": ["배수로 막힘 감지 정확도 90% 이상 달성", "점검 시간 30% 단축"],
    "method": ["영상 판독 모형을 만들고 시험 구간에서 검증한다."],
    "expected_management": ["점검 인력 운용을 효율화한다."],
    "expected_technology": ["영상 판독 기술을 시설 점검에 넓힌다."],
    "expected_standing": ["시설 점검 사례를 대외에 알린다."],
    "utilization": ["점검 절차서에 반영한다."],
    "department": "시험시설처",
    "budget_amount": "150,000",
    "proposer_name": "홍길동",
}


def norm(spec, raw):
    return form_rules.normalize(spec, raw)


# ── 이어 쓰기 ─────────────────────────────────────────────
@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("시험 배수로 점검 자동화 연구", "시험 배수로 점검 자동화"),
        ("시험 배수로 점검 자동화연구", "시험 배수로 점검 자동화"),
        ("시험 배수로 점검 자동화", "시험 배수로 점검 자동화"),
        ("연구", "연구"),
        ("", ""),
    ],
)
def test_title_does_not_become_yeongu_yeongu(title, expected):
    assert rules.form_title(title) == expected


def test_carry_moves_proposal_items_and_leaves_signatures_blank(plan_spec, proposal_spec):
    values, carried = rules.carry(plan_spec, norm(proposal_spec, PROPOSAL))
    assert values["project_title"] == "시험 배수로 점검 자동화"
    assert values["final_goal"] == PROPOSAL["objective"]
    assert values["dept_proposer"] == "시험시설처"
    for key in rules.SIGN_KEYS:
        assert form_rules.is_empty(plan_spec.section(key), values[key])
    assert "홍길동" not in str(values)  # 제안자 개인정보는 옮기지 않는다
    assert "final_goal" in carried and "seal" not in carried
    # 제안서 소요예산은 총괄표에 넣지 않는다
    assert all(not row for row in values["budget_total"])


def row(doc_id, title, *, blocking=False, similar=False):
    return OverlapRow(
        doc_id=doc_id,
        title=title,
        source="own",
        source_label="사내 과제",
        tier="own",
        similarity=0.8,
        blocking=blocking,
        similar=similar,
    )


def test_prior_table_is_engine_rows_flagged_first_without_invented_columns():
    rows = [row("a", "가 과제"), row("b", "나 과제", blocking=True), row("c", "다 과제")]
    table = rules.prior_table(rows, weak_ids={"c"}, limit=8)
    assert [t["content"] for t in table] == ["나 과제 (사내 과제)", "가 과제 (사내 과제)"]
    assert all(t["org"] == "" and t["usage"] == "" for t in table)
    assert len(rules.prior_table(rows * 5, limit=3)) == 3


def test_overlap_reason_and_reading():
    assert rules.overlap_reason([], "failed") == ""
    assert "찾지 못했습니다" in rules.overlap_reason([], "checked")
    rows = [row("b", "나 과제", blocking=True)]
    assert "「나 과제」" in rules.overlap_reason(rows, "checked")
    assert "서명" in rules.overlap_reading(rows, "checked")
    assert "중복되지 않음" in rules.overlap_reading([row("a", "가")], "checked")


# ── AI 초안 ───────────────────────────────────────────────
def grounds(proposal_spec):
    return rules.proposal_grounds(proposal_spec, norm(proposal_spec, PROPOSAL))


def s(text, *basis):
    return {"text": text, "basis": list(basis)}


def test_draft_keeps_grounded_sentences_and_drops_invented_numbers(proposal_spec):
    data = {
        "items": {
            "importance_economic": [
                s("점검 인력 운용을 효율화해 비용을 줄일 수 있다.", "expected_management"),
                s("연간 12억원을 절감한다.", "expected_management"),  # 지어낸 수치
                s("근거 없는 문장.", "proposer_name"),  # 개인정보 칸은 근거가 아니다
                s("모르는 칸.", "nope"),
                s("이 과제는 A등급 수준이다.", "objective"),  # 등급 말투
                s("평가에서 9점을 받을 만하다.", "objective"),  # 점수 말투
            ],
            "proposer_name": [s("범위 밖", "objective")],  # 대상 아닌 칸은 읽지 않는다
        }
    }
    out = rules.parse_draft(data, grounds=grounds(proposal_spec), targets=rules.DRAFT_KEYS, years=1)
    assert out.items == {"importance_economic": ["점검 인력 운용을 효율화해 비용을 줄일 수 있다."]}
    assert out.dropped == 5


def test_yearly_goal_needs_a_proposal_number_otherwise_blank_with_hint(proposal_spec):
    data = {
        "yearly_goals": [
            {
                "goal": s("막힘 감지 정확도 90% 이상", "objective"),
                "content": s("영상 판독 모형 개발", "method"),
            },
            {"goal": s("현장 시험으로 점검 시간을 줄인다", "objective")},  # 수치 없음
            {"goal": s("감지 정확도 99% 달성", "objective")},  # 지어낸 수치
        ]
    }
    out = rules.parse_draft(data, grounds=grounds(proposal_spec), targets=(), years=3)
    assert out.yearly[0] == {
        "year": "1차년도",
        "goal": "막힘 감지 정확도 90% 이상",
        "content": "영상 판독 모형 개발",
    }
    assert "goal" not in out.yearly[1] and "goal" not in out.yearly[2]
    hints = {h.year: h for h in out.hints}
    assert set(hints) == {"2차년도", "3차년도"}
    assert hints["2차년도"].hint == rules.GOAL_HINT
    assert hints["2차년도"].draft == "현장 시험으로 점검 시간을 줄인다"  # 참고 초안(칸 밖)
    assert hints["3차년도"].draft == ""  # 지어낸 수치 문장은 참고로도 남기지 않는다
    assert "99" not in str(out.yearly)


def test_hint_has_no_example_number_and_empty_yearly_has_no_goal():
    assert not rules.quantitative(rules.GOAL_HINT)
    rows, hints = rules.empty_yearly(2)
    assert rows == [{"year": "1차년도"}, {"year": "2차년도"}] and len(hints) == 2


@pytest.mark.parametrize(
    ("text", "quant"),
    [("1차년도 목표", False), ("2027년 착수", False), ("정확도 90%", True), ("3건 등록", True)],
)
def test_quantitative(text, quant):
    assert rules.quantitative(text) is quant


def test_draft_rejects_non_objects(proposal_spec):
    assert rules.parse_draft([], grounds=grounds(proposal_spec), targets=(), years=1) is None


# ── 평가 기준 자가 점검 ──────────────────────────────────────
def plan_values(plan_spec, proposal_spec, **over):
    values, _ = rules.carry(plan_spec, norm(proposal_spec, PROPOSAL))
    values.update(over)
    return norm(plan_spec, values)


def test_self_eval_ten_items_scores_in_range_and_grounded(plan_spec, proposal_spec):
    plan = plan_values(plan_spec, proposal_spec)
    g = rules.plan_grounds(plan_spec, plan)
    data = {
        "items": {
            "title": {"score": 8, "reason": "과제명이 대상을 밝힌다.", "basis": ["project_title"]},
            "need_1": {
                "score": 11,
                "reason": "필요성이 적혀 있다.",
                "basis": ["importance_technical"],
            },
            "goal": {
                "score": 7,
                "reason": "최종목표가 있다.",
                "basis": ["effect_technical"],
            },  # 다른 항목 칸
            "effect": {"score": 0, "reason": "효과가 있다.", "basis": ["effect_technical"]},
            "utilization": {"score": True, "reason": "x", "basis": ["utilization_plan"]},
            "plan": {"score": 6, "reason": "일정 칸.", "basis": ["schedule"]},  # 칸이 비어 있음
        }
    }
    rows, dropped = rules.parse_self_eval(data, plan_spec=plan_spec, grounds=g)
    assert [r.key for r in rows] == list(EVAL_KEYS)
    by = {r.key: r for r in rows}
    assert by["title"].score == 8 and by["title"].basis_titles == ["연구과제명"]
    for key in ("need_1", "goal", "effect", "utilization"):
        assert by[key].score is None, key
    assert by["plan"].empty and by["plan"].score is None and "채워 주십시오" in by["plan"].advice[0]
    assert by["budget"].empty  # 연구개발비 칸이 비었다
    assert dropped == 4
    total = rules.self_eval(rows)
    assert total.reference_total is None and total.scored == 1


def test_reference_total_only_when_all_ten_scored(plan_spec, proposal_spec):
    from rra.domain.models.plans import EvalRow

    rows = [EvalRow(key=k, label=k, points=10, score=7) for k in EVAL_KEYS]
    assert rules.self_eval(rows).reference_total == 70


def test_eval_form_values_leave_decision_cells_blank(eval_spec, plan_spec, proposal_spec):
    from rra.domain.models.plans import EvalRow

    plan = plan_values(plan_spec, proposal_spec)
    rows = [EvalRow(key=k, label=k, points=10, score=6, advice=["보완 권고"]) for k in EVAL_KEYS]
    values = rules.eval_form_values(eval_spec, plan, rules.self_eval(rows), None)
    assert values["project_title"] == "시험 배수로 점검 자동화 연구"
    assert values["evaluation"][0] == {"score": "참고 6", "opinion": "보완 권고"}
    for key in ("security_grade", "total_score", "verdict", "signature"):
        assert values[key] == ""
    # 값이 와도 확정 칸은 빈칸
    forced = form_rules.normalize(eval_spec, {**values, "total_score": "90", "verdict": "선정"})
    assert forced["total_score"] == "" and forced["verdict"] == ""


# ── 저장 규칙 ─────────────────────────────────────────────
def stored(plan_spec, proposal_spec):
    values = plan_values(
        plan_spec,
        proposal_spec,
        prior_research=[{"content": "나 과제 (사내 과제)"}],
        overlap_reason="엔진이 쓴 사유",
    )
    budget = {
        "months": "12",
        "internal": [{"base": "5000", "rate": "50"}],
        "none": ["external", "equipment", "activity", "commissioned", "indirect"],
    }
    return rules.plan_content(plan_spec, {"values": values, "budget_ctx": {}}, {}, budget)


def test_guard_refuses_create(plan_spec, eval_spec):
    with pytest.raises(GuardRejected):
        rules.guard_plan(plan_spec, None, {"values": {}})
    with pytest.raises(GuardRejected):
        rules.guard_self_eval(eval_spec, None, {"values": {}})


def test_guard_blanks_signatures_keeps_app_cells_and_recomputes(plan_spec, proposal_spec):
    current = stored(plan_spec, proposal_spec)
    assert current["values"]["budget_total"][0]["year1"] == "30,000"
    incoming = {
        "values": {
            **current["values"],
            "submitter_name": "직접 쓴 이름",
            "overlap_status": ["none"],
            "prior_research": [{"content": "바꾼 행"}],
            "budget_total": [{"year1": "999,999"}],
            "importance_other": ["사람이 고친 문장"],
        },
        "plan": {"overlap_reading": "바꾼 판단"},
        "budget_result": {"lines": []},
    }
    out = rules.guard_plan(plan_spec, current, incoming)
    v = out["values"]
    assert v["submitter_name"] == "" and v["overlap_status"] == []
    assert v["prior_research"] == [{"content": "나 과제 (사내 과제)"}]
    assert v["overlap_reason"] == "엔진이 쓴 사유"
    assert v["budget_total"][0]["year1"] == "30,000"  # 조작한 계산 칸 → 다시 계산
    assert v["importance_other"] == ["사람이 고친 문장"]
    assert out.get("plan", {}).get("overlap_reading") != "바꾼 판단"
    assert out["budget_result"]["lines"]  # 앱이 계산한 결과


def test_guard_new_budget_input_is_recomputed(plan_spec, proposal_spec):
    current = stored(plan_spec, proposal_spec)
    budget = dict(current["budget"]) | {"months": "6"}
    out = rules.guard_plan(plan_spec, current, {"values": current["values"], "budget": budget})
    assert out["values"]["budget_total"][0]["year1"] == "15,000"
    with pytest.raises(GuardRejected):
        rules.guard_plan(plan_spec, current, {"values": {}, "budget": {"internal": "x"}})


def test_guard_self_eval_keeps_scores(eval_spec, plan_spec, proposal_spec):
    from rra.domain.models.plans import EvalRow

    plan = plan_values(plan_spec, proposal_spec)
    rows = [EvalRow(key=k, label=k, points=10, score=6) for k in EVAL_KEYS]
    values = rules.eval_form_values(eval_spec, plan, rules.self_eval(rows), None)
    current = {"values": values, "eval": {"rows": []}}
    incoming = {
        "values": {
            **values,
            "evaluation": [{"score": "10", "opinion": "조작"}],
            "total_score": "100",
            "signature": "서명",
            "period": "사람이 고친 기간",
        }
    }
    out = rules.guard_self_eval(eval_spec, current, incoming)
    assert out["values"]["evaluation"][0]["score"] == "참고 6"
    assert out["values"]["total_score"] == "" and out["values"]["signature"] == ""
    assert out["values"]["period"] == "사람이 고친 기간"


def test_budget_input_model_matches_guard():
    assert BudgetInput().months == ""


# ── 수치 근거는 그 문장이 가리킨 항목의 글만 (검토 #229-2) ────────────
def test_numbers_must_come_from_the_basis_item_and_not_from_app_text(proposal_spec):
    proposal = norm(
        proposal_spec,
        {
            **PROPOSAL,
            # 앱이 쓴 특이사항(유사과제 판정 기준 문구) — 수치 근거가 아니다
            "overlap_review": ["유사도 0.80 이상이고 재순위 0.90 이상이면 확인이 필요하다."],
        },
    )
    g = rules.proposal_grounds(proposal_spec, proposal)
    data = {
        "yearly_goals": [
            {"goal": s("감지 정확도 0.90 이상", "overlap_review")},  # 앱 글의 수치
            {"goal": s("감지 정확도 90% 이상", "method")},  # 다른 항목의 수치
            {"goal": s("막힘 감지 정확도 90% 이상", "objective")},  # 그 항목의 수치
        ]
    }
    out = rules.parse_draft(data, grounds=g, targets=(), years=3)
    assert "goal" not in out.yearly[0] and "goal" not in out.yearly[1]
    assert out.yearly[2]["goal"] == "막힘 감지 정확도 90% 이상"
    # 다른 칸의 초안도 같은 규칙
    items = {"importance_economic": [s("점검 시간 30% 단축 효과가 있다.", "expected_management")]}
    out = rules.parse_draft({"items": items}, grounds=g, targets=rules.DRAFT_KEYS, years=1)
    assert out.items == {} and out.dropped == 1
    ok = {"importance_economic": [s("점검 시간을 30% 단축한다.", "objective")]}
    out = rules.parse_draft({"items": ok}, grounds=g, targets=rules.DRAFT_KEYS, years=1)
    assert out.items == {"importance_economic": ["점검 시간을 30% 단축한다."]}


def test_cooperation_is_never_drafted():
    assert "cooperation" not in rules.DRAFT_KEYS and "cooperation" in rules.NO_DRAFT_KEYS
    assert "협조 기관·전문가를 적어 주십시오" in rules.COOPERATION_HINT


# ── 지어낸 주장 (검토 #229-3, 공용 규칙 invented_claims) ──────────────
@pytest.mark.parametrize(
    ("text", "basis"),
    [
        ("유지보수 비용을 절반으로 줄임.", "expected_management"),
        ("국토교통부 철도안전 종합계획과 연계해 추진함.", "tech_importance"),
        ("한국철도기술연구원과 공동 수행함.", "method"),
        ("특허 두 건을 확보한 실적이 있음.", "method"),
        ("점검 시간이 두 배 가까이 줄어듦.", "objective"),
        ("국내 최초로 영상 판독을 시설 점검에 적용함.", "expected_technology"),
    ],
)
def test_invented_claims_are_dropped(proposal_spec, text, basis):
    out = rules.parse_draft(
        {"items": {"importance_economic": [s(text, basis)]}},
        grounds=grounds(proposal_spec),
        targets=rules.DRAFT_KEYS,
        years=1,
    )
    assert out.items == {} and out.dropped == 1


@pytest.mark.parametrize(
    ("text", "basis"),
    [
        ("관계 부서와 협력해 점검 절차서에 반영함.", "utilization"),
        ("시험시설처와 함께 시험 구간에서 영상 판독 모형을 검증함.", "method"),  # 입력의 제안부서
        ("배수로 막힘 감지 정확도 90% 이상을 달성함.", "objective"),  # basis 글의 수치
    ],
)
def test_grounded_sentences_stay(proposal_spec, text, basis):
    out = rules.parse_draft(
        {"items": {"importance_economic": [s(text, basis)]}},
        grounds=grounds(proposal_spec),
        targets=rules.DRAFT_KEYS,
        years=1,
    )
    assert out.items == {"importance_economic": [text]}


def test_yearly_goal_with_korean_number_is_blank(proposal_spec):
    data = {"yearly_goals": [{"goal": s("점검 시간을 두 배로 줄임", "objective")}]}
    out = rules.parse_draft(data, grounds=grounds(proposal_spec), targets=(), years=1)
    assert "goal" not in out.yearly[0] and out.hints[0].draft == ""


def test_self_eval_reason_with_invented_org_has_no_score(plan_spec, proposal_spec):
    plan = plan_values(plan_spec, proposal_spec)
    g = rules.plan_grounds(plan_spec, plan)
    data = {
        "items": {
            "title": {
                "score": 8,
                "reason": "한국철도기술연구원의 과제명 기준에 맞음.",
                "basis": ["project_title"],
            },
            "effect": {
                "score": 7,
                "reason": "기술적 효과가 적혀 있음.",
                "basis": ["effect_technical"],
            },
        }
    }
    rows, dropped = rules.parse_self_eval(data, plan_spec=plan_spec, grounds=g)
    by = {r.key: r for r in rows}
    assert by["title"].score is None and by["effect"].score == 7 and dropped == 1


@pytest.mark.parametrize(
    ("start", "due", "expected"),
    [
        (date(2027, 1, 1), date(2028, 12, 31), "2027.01.01 ~ 2028.12.31"),
        (date(2027, 3, 2), date(2027, 3, 2), "2027.03.02 ~ 2027.03.02"),
        (date(2027, 3, 2), date(2027, 3, 1), ""),  # 순서가 거꾸로면 짐작하지 않는다
        (None, date(2027, 12, 31), ""),
        (date(2027, 1, 1), None, ""),
        (None, None, ""),
    ],
)
def test_period_text_from_project_dates(start, due, expected):
    assert rules.period_text(start, due) == expected


def test_period_alone_does_not_make_the_plan_item_scorable(plan_spec):
    """연구추진 계획 — 앱이 채운 연구기간만 있으면 빈칸 + 권고, 추진일정·공정이 있으면 점수 대상."""
    keys = frozenset(plan_spec.keys())

    def row(filled):
        return rules.empty_eval_row(plan_spec, rules.Grounds(keys, frozenset(filled), {}), "plan")

    only_period = row({"period"})
    assert only_period.empty is True and any("비어 있어" in a for a in only_period.advice)
    assert "연구기간" not in " ".join(only_period.advice)
    for filled in ({"period", "schedule"}, {"progress"}):
        assert row(filled).empty is False and row(filled).advice == []
    # 다른 항목의 빈칸 판정은 그대로
    assert (
        rules.empty_eval_row(
            plan_spec, rules.Grounds(keys, frozenset({"project_title"}), {}), "title"
        ).empty
        is False
    )


def test_plan_content_drops_the_app_filled_mark_when_period_differs(plan_spec):
    base = {
        "values": {"period": "2027.01.01 ~ 2027.12.31"},
        "plan": {"from_project": ["period"]},
    }
    keep = rules.plan_content(plan_spec, base, {}, {}, project_period="2027.01.01 ~ 2027.12.31")
    assert keep["plan"]["from_project"] == ["period"]
    edited = {"period": "2027.02.01 ~ 2027.12.31"}
    gone = rules.plan_content(plan_spec, base, edited, {}, project_period="2027.01.01 ~ 2027.12.31")
    assert gone["plan"]["from_project"] == []
    # 과제 날짜를 모르면(빈칸) 표시를 남기지 않는다, 과제 날짜를 주지 않는 만들기 경로는 그대로
    unknown = rules.plan_content(plan_spec, base, {}, {}, project_period="")
    assert unknown["plan"]["from_project"] == []
    assert rules.plan_content(plan_spec, base, edited, {})["plan"]["from_project"] == ["period"]
