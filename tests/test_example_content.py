"""저장소에 든 예시 과제의 내용 (ADR 0130) — 네 문서가 서로 맞고, 앱이 실제로 만드는 꼴인가.

글을 눈으로 맞추지 않는다. 앱의 규칙(이어 쓰기·타당성 검토서 칸·유사과제 판정사유·연구개발비 계산·
지어낸 주장 검사·예상 성과 검증)으로 다시 만들어 자료와 견준다. 규칙이 바뀌면 예시도 함께 고친다.
"""

from __future__ import annotations

import math
import re
from datetime import date
from pathlib import Path

import pytest

from rra.adapters.examples import FileExampleLibrary
from rra.config_loader import feature_config, forms_config
from rra.domain.models.example import ExamplesSettings
from rra.domain.models.feasibility import (
    CRITERIA,
    GRADE_LABELS,
    REQUIRED_STATUS_LABELS,
    Opinion,
    OverlapRow,
)
from rra.domain.models.outcomes import Material, OutcomesContent, OutcomesSettings
from rra.domain.models.plans import ACTIVITY_KEYS, BudgetInput, PlansSettings
from rra.domain.rules import examples as rules
from rra.domain.rules import feasibility as feas
from rra.domain.rules import forms as form_rules
from rra.domain.rules import outcome_checks, outcome_kinds, outcomes, plan_budget, plans
from rra.domain.rules import proposal_values as pv
from rra.settings import Settings

ROOT = Path(__file__).parents[1]
CONFIG = ROOT / "config"
IDS = FileExampleLibrary(CONFIG / "examples").ids()
START, END = date(2027, 1, 1), date(2027, 12, 31)


@pytest.fixture(scope="module")
def settings():
    return Settings(_env_file=None, config_dir=CONFIG)


@pytest.fixture(scope="module")
def cfg(settings):
    return feature_config(settings, "examples", ExamplesSettings)


@pytest.fixture(scope="module")
def forms(settings):
    return forms_config(settings)


@pytest.fixture(scope="module")
def source():
    return FileExampleLibrary(CONFIG / "examples").load("platform-lighting")


def _values(source, forms, cfg, kind):
    form = next(k.form for k in cfg.kinds if k.kind == kind)
    return form_rules.normalize(forms[form], source.documents[kind].values)


@pytest.fixture(scope="module")
def proposal(source, forms, cfg):
    return _values(source, forms, cfg, "proposal")


@pytest.fixture(scope="module")
def review(source, forms, cfg):
    return _values(source, forms, cfg, "feasibility_review")


@pytest.fixture(scope="module")
def plan(source, forms, cfg):
    return _values(source, forms, cfg, "research_plan")


def _block(doc, title):
    return next(b for b in doc.sections if b.title.startswith(title))


@pytest.fixture(scope="module")
def overlap(source):
    """유사과제 표(화면용) → 엔진 결과 행. 번호는 이 시험에서만 붙인다."""
    codes = {v: k for k, v in feas.JUDGMENT_LABELS.items()}
    table = _block(source.documents["feasibility_review"], "유사과제 검색 결과").table
    return [
        OverlapRow(
            doc_id=f"own:{i}",
            title=title,
            source="own",
            source_label=label,
            judgment=codes[judged],
            judgment_label=judged,
            blocking=blocking == "예",
            similar=similar == "예",
        )
        for i, (title, label, judged, blocking, similar) in enumerate(table.rows)
    ]


# ── 설정과 묶음 ─────────────────────────────────────────────
@pytest.mark.parametrize("example_id", IDS)
def test_every_bundle_in_the_repo_is_shown(example_id, cfg, forms):
    loaded = FileExampleLibrary(CONFIG / "examples").load(example_id)
    assert rules.settings_problems(cfg, forms) == []
    assert rules.problems(loaded, cfg, forms) == []


def test_there_is_an_example_and_the_switch_is_on(cfg):
    assert "platform-lighting" in IDS
    assert cfg.enabled and cfg.mark == "지어낸 예시"


def test_blank_list_covers_every_personal_and_confirming_cell(cfg):
    """설정에서 빼먹으면 성명·확정 칸을 채운 예시가 지나간다 — 기능들의 목록과 견준다."""
    blank = {k.kind: set(k.blank) for k in cfg.kinds}
    assert pv.PERSONAL_KEYS - {"seal"} <= blank["proposal"]
    assert set(feas.HUMAN_KEYS) <= blank["feasibility_review"]
    assert set(plans.SIGN_KEYS) - {"seal"} <= blank["research_plan"]
    assert "name" in cfg.blank_columns


# ── 제안서 → 타당성 검토서 ───────────────────────────────────
def test_review_is_what_the_app_would_fill(review, proposal, overlap, forms):
    expected = feas.form_values(
        forms["standard_annex02"],
        proposal,
        rows=overlap,
        overlap_checked=True,
        necessity=[Opinion(text=t) for t in review["necessity"]],
        rd_cost=[Opinion(text=t) for t in review["rd_cost"][1:]],
    )
    assert review == expected


def test_review_screen_tables_follow_the_app(source, proposal, overlap, forms):
    doc = source.documents["feasibility_review"]
    criteria = _block(doc, "제안서 평가 기준").table.rows
    assert [r[0] for r in criteria] == [label for _, label in CRITERIA]
    engine = feas.overlap_criterion(overlap, "checked")
    assert criteria[1] == (engine.label, engine.verdict_label, engine.reason)
    required = _block(doc, "필수 기재사항").table.rows
    checks = feas.required_checks(forms["bylaw_annex02"], proposal)
    assert required == tuple((c.label, c.status_label) for c in checks)
    assert {r[1] for r in required} == {REQUIRED_STATUS_LABELS["filled"]}
    grade = _block(doc, "AI가 제안한 참고 등급").lines[0]
    assert grade == f"참고 제안: B ({GRADE_LABELS['B']})"


def test_review_opinions_pass_the_app_checks(source, review, proposal, overlap, forms):
    spec = forms["bylaw_annex02"]
    grounds = feas.Grounds.of(spec, proposal, overlap)
    doc = source.documents["feasibility_review"]
    texts = [*review["necessity"], *review["rd_cost"][1:], *_block(doc, "보완할 점").lines]
    texts += [r[2] for i, r in enumerate(_block(doc, "제안서 평가 기준").table.rows) if i != 1]
    for text in texts:
        assert feas.opinion({"text": text, "basis": ["method"]}, grounds), text


# ── 제안서 → 연구계획서 ──────────────────────────────────────
def test_plan_carries_the_proposal(plan, proposal, forms):
    carried, keys = plans.carry(forms["bylaw_annex03"], proposal)
    for key in keys:
        now = plan[key]
        if key == outcomes.EFFECT_KEY:  # 뒤에 예상 성과(안) 줄이 붙어 있다
            now = [ln for ln in now if not ln.startswith("예상 성과(안):")]
        assert now == carried[key], key


def test_plan_overlap_cells_are_the_engine_result(plan, overlap):
    prior = [{k: v for k, v in r.items() if v} for r in plans.prior_table(overlap)]
    assert plan["prior_research"] == prior
    assert plan["overlap_reason"] == plans.overlap_reason(overlap, "checked")


def test_plan_sentences_pass_the_app_checks(plan, proposal, forms):
    """AI 초안이 들어가는 칸의 문장은 제안서에 없는 수치·이름을 들여오지 않는다."""
    grounds = plans.proposal_grounds(forms["bylaw_annex02"], proposal)
    basis = sorted(grounds.filled)
    for key in plans.DRAFT_KEYS:
        for text in plan[key]:
            if not text.startswith("예상 성과(안):"):
                assert plans.checked_sentence({"text": text, "basis": basis}, grounds), text
    assert plans.yearly_hints(plan["yearly_goals"]) == []


def test_period_months_and_schedule_agree(plan):
    assert plan["period"] == plans.period_text(START, END)
    assert plan["cost_period"] == str(plan_budget.first_year_months(START, END))
    num = lambda text: int(text.replace(",", ""))  # noqa: E731
    months = [f"m{i:02d}" for i in range(1, 13)]
    total = num(plan["budget_total"][-1]["sum"])
    assert sum(num(r["weight"]) for r in plan["schedule"]) == 100
    assert sum(num(r["cost"]) for r in plan["schedule"]) == total
    for row in plan["schedule"]:
        assert num(row["cost"]) == total * num(row["weight"]) // 100
    monthly, cumulative, cost = plan["progress"]
    running = 0
    for m in months:
        running += num(monthly[m])
        assert num(cumulative[m]) == running
        assert num(cost[m]) == total * num(monthly[m]) // 100
    assert running == 100 and sum(num(cost[m]) for m in months) == total
    # 그 달까지의 공정은 그때까지 끝난 일의 보합보다 작을 수 없다
    for i, m in enumerate(months):
        ended = [r for r in plan["schedule"] if max(k for k in r if k in months) <= m]
        assert num(cumulative[m]) >= sum(num(r["weight"]) for r in ended), months[i]


def test_budget_is_computed_by_the_app_rule(source, plan, proposal, settings):
    inp = BudgetInput.model_validate(
        {
            "months": plan["cost_period"],
            "internal": [
                {k: v for k, v in r.items() if k != "amount"} for r in plan["cost_labor_internal"]
            ],
            "external": plan["cost_labor_external"],
            "equipment": plan["cost_equipment"],
            "activity": dict(zip(ACTIVITY_KEYS, plan["cost_activity"], strict=True)),
            "indirect": plan["cost_indirect"],
            "none": ["commissioned"],
            "single_year": True,
        }
    )
    percent = feature_config(settings, "plans", PlansSettings).indirect_rate_percent
    result = plan_budget.compute(inp, derive=True, rate_percent=percent)
    assert result.problems == [] and result.warnings == [] and not result.indirect_over
    computed = plan_budget.form_values(inp, result)
    rows = [key for key, _ in plan_budget.LINE_TITLES]
    assert plan["budget_total"] == [computed["budget_total"][k] for k in rows]
    assert plan["budget_year"] == [computed["budget_year"][k] for k in rows]
    assert [r["amount"] for r in plan["cost_labor_internal"]] == [
        r["amount"] for r in computed["cost_labor_internal"]
    ]
    # 제안서의 소요예산 = 내부인건비(미지급)를 뺀 금액
    assert proposal["budget_amount"] == plan_budget.fmt(plan_budget.net_total(result))
    # 표를 읽는 법의 금액도 같은 셈이다
    said = " ".join(_block(source.documents["research_plan"], "연구개발비 표를").lines)
    first = {r["year1"] for r in (plan["budget_total"][0], plan["budget_total"][-1])}
    assert set(re.findall(r"[\d,]+(?=천원)", said)) == {*first, proposal["budget_amount"]}
    # 참여율은 업무분담표와 소요명세서가 같다
    labor = [*plan["cost_labor_internal"], *plan["cost_labor_external"]]
    assert [r["rate"] for r in plan["staff"]] == [r["rate"] for r in labor]


def test_equipment_and_schedule_match_the_proposal(plan, proposal):
    """제안서 본문의 수량·기간 = 계획서의 장비 수량·일정의 달 수."""
    method = " ".join(proposal["method"])
    said = {
        item: re.search(rf"{item} (\d+)[개대]", method).group(1)
        for item in ("조도 센서", "제어기", "수집 장치")
    }
    bought = {r["item"]: r["quantity"] for r in plan["cost_equipment"]}
    assert len(bought) == len(said)
    for item, count in said.items():
        assert [q for name, q in bought.items() if name.endswith(item)] == [count], item
    months = {r["content"]: sum(k.startswith("m") for k in r) for r in plan["schedule"]}
    measure = re.search(r"(\d+)개월 동안 자리별 밝기와 이용 현황을 측정", method).group(1)
    trial = re.search(r"시험 장치를 (\d+)개월 동안 운영", method).group(1)
    assert months["자리별 밝기와 이용 현황 측정"] == int(measure)
    assert months["시험 장치 운영과 효과 비교"] == int(trial)
    assert f"{trial}개월 운영" in plan["yearly_goals"][0]["content"]


def test_activity_basis_text_multiplies_to_its_amount(plan):
    for row in [*plan["cost_activity"], *plan["cost_indirect"]]:
        factors = re.findall(r"([\d,]+)(?:명|회|부|천원)", row["basis"])
        product = math.prod(int(f.replace(",", "")) for f in factors)
        assert product == int(row["amount"].replace(",", "")), row["basis"]


# ── 예상 성과 ───────────────────────────────────────────────
@pytest.fixture(scope="module")
def picked_outcomes(source, proposal, forms, settings):
    """화면용 표 → 앱의 추천 검증을 지난 후보. 지나지 못하면 여기서 실패한다."""
    cfg = feature_config(settings, "outcomes", OutcomesSettings)
    spec = forms["bylaw_annex02"]
    basis = outcomes.basis_from_values(spec, proposal, outcomes.PROPOSAL_BASIS_KEYS, chars=800)
    keys = {b.title: b.key for b in basis}
    labels = {k.label: k for k in cfg.kinds}
    content = {"candidates": [], "chosen": [], "more": [], "more_chosen": []}
    for n, block in enumerate(source.documents["expected_outcomes"].sections[1:], start=1):
        kind = labels[block.group]
        cells = dict(block.table.rows)
        title = block.title.removeprefix("[고름] ")
        item = {
            "title": title,
            "basis": [keys[cells["나온 항목"]]],
            "quote": cells["과제의 그 구절"],
            "target": cells["적용 대상"],
        }
        if kind.key in ("patent", "paper"):
            similar = cells["비슷한 기존 건"]
            found = []
            if similar != outcomes.NO_SIMILAR:
                found = [Material(marker="D1", doc_id="x:1", branch=kind.key, title=similar)]
                item |= {"similar": ["D1"], "difference": cells["차이점"]}
            kept, drops = outcomes.check_candidates({kind.key: [item]}, basis, found, cfg)
            assert drops == {}, title
            cand, where = kept[0], ("candidates", "chosen")
            assert cand.difference == cells.get("차이점", outcomes.NO_SIMILAR)
        else:
            cand, reason = outcome_kinds.check_kind(
                item, kind, basis={b.key: b for b in basis}, settings=cfg
            )
            assert reason is None, (title, reason)
            cand, where = cand.model_copy(update={"id": f"{kind.key}-{n}"}), ("more", "more_chosen")
        assert (cand.quote, cand.target) == (item["quote"], item["target"]), title
        content[where[0]].append(cand)
        if block.title.startswith("[고름] "):
            content[where[1]].append(cand.id)
    return cfg, OutcomesContent.model_validate(content)


def test_outcomes_pass_the_app_checks_and_order(picked_outcomes, source):
    cfg, _content = picked_outcomes
    shown = [b.group for b in source.documents["expected_outcomes"].sections[1:]]
    assert shown == [k.label for k in cfg.kinds if k.label in shown]


def test_chosen_outcomes_are_in_the_plan(picked_outcomes, plan, proposal):
    cfg, content = picked_outcomes
    effects, uses = outcome_checks.chosen_lines(cfg, content)
    assert effects
    for key, lines in ((outcomes.EFFECT_KEY, effects), (outcomes.USE_KEY, uses)):
        assert [ln for ln in plan[key] if ln.startswith("예상 성과(안):")] == lines
    checks = {r.key for r in outcome_checks.check_rows(cfg, content, ())}
    assert checks <= set(proposal["utilization_methods"])
    assert proposal["utilization_methods"] == plan["utilization_methods"]


# ── 지어낸 것임이 드러나는가 ─────────────────────────────────
def test_summary_says_it_is_invented(source):
    assert "지어낸" in source.summary


def test_other_projects_and_departments_say_they_are_invented(overlap, plan, proposal):
    assert all(r.title.startswith("지어낸 다른 과제") for r in overlap)
    names = [plan[k] for k in ("dept_proposer", "dept_cooperating", "dept_user")]
    assert all(n.startswith("예시") for n in [*names, proposal["department"]])
