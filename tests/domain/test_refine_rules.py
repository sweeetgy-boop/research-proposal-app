"""문서 다듬기 규칙 (ADR 0099) — 순수 함수. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

from pathlib import Path

import pytest

from rra.domain.models.refine import Decision, DraftOutcome, ItemDraft, RefineContent
from rra.domain.rules import proposal_values as pv
from rra.domain.rules import refine as R
from rra.domain.rules.project_docs import GuardRejected
from tests.fakes_refine import REFINE_LINES, SHUFFLED_LINES

ROOT_CONFIG = Path(__file__).parents[2] / "config"


@pytest.fixture(scope="module")
def spec():
    from rra.config_loader import forms_config
    from rra.settings import Settings

    return forms_config(Settings(_env_file=None, config_dir=ROOT_CONFIG))[R.FORM_ID]


@pytest.fixture(scope="module")
def parsed(spec):
    return pv.from_lines(R.lenient_spec(spec), REFINE_LINES)


def _item(report, key):
    return next(it for it in report.items if it.key == key)


def _kinds(report, key):
    return [p.kind for p in _item(report, key).problems]


# ── 읽기 ────────────────────────────────────────────────
def test_lenient_spec_keeps_two_marks_and_order_does_not_matter(spec, parsed):
    values, not_found = parsed
    assert values["task_type"] == ["applied", "development"]
    assert pv.from_lines(R.lenient_spec(spec), SHUFFLED_LINES)[0] == values
    assert "method" in not_found and "expected_standing" in not_found
    assert spec.section("task_type").multiple is False  # 원래 서식은 그대로


# ── ① 빠진 항목 ─────────────────────────────────────────
def test_missing_items_follow_article_13_and_form_required(spec, parsed):
    values, not_found = parsed
    report = R.check(spec, values, not_found)
    method = _item(report, "method")
    assert method.problems[0].kind == "missing"
    assert "제13조②" in method.problems[0].text and "연구방법" in method.problems[0].text
    assert method.guide.startswith("이 항목에 들어갈 내용:") and "채우지 않습니다" in method.guide
    assert "기대효과" in _item(report, "expected_standing").problems[0].text
    # 서식 필수(특이사항 "없음" 은 빈칸)
    assert "서식 필수" in _item(report, "overlap_review").problems[0].text
    # 비워 둘 수 있는 항목은 '찾지 못함' 으로만
    assert "비워 둘 수 있는" in _item(report, "department").problems[0].text
    effects = next(r for r in report.required if r.label == "기대효과")
    assert effects.status == "partial" and effects.empty_titles == ["대외위상 측면"]
    # 개인정보·날인·제안일자는 점검하지 않는다
    assert not {it.key for it in report.items} & set(pv.PERSONAL_KEYS)


def test_filled_items_are_not_missing(spec):
    values, nf = pv.from_lines(
        R.lenient_spec(spec),
        [*REFINE_LINES[:-1], "다. 연구 방법 및 주요내용", "- 현장 조사 뒤 시험 구간에 센서를 둠."],
    )
    report = R.check(spec, values, nf)
    assert "missing" not in _kinds(report, "method")


# ── ② 근거 부족 ─────────────────────────────────────────
@pytest.mark.parametrize(
    ("text", "flag"),
    [
        ("배수로 막힘이 연간 40건 발생함.", True),
        ("점검 시간이 30% 줄어듦.", True),
        ("제4차 국가철도망 구축계획 반영이 필요함.", True),
        ("「시험 안전 관리 지침」 개정이 필요함.", True),
        ("2025년 통계에 따르면 연간 40건 발생함.", False),
        ("시험 보고서(2024) 기준 30% 수준임.", False),
        ("2단계로 나누어 수행함.", False),  # 단계·연도는 근거가 필요한 수치가 아니다
        ("시설 점검 계획에 넣음.", False),  # 일반어 + 맨 '계획' 은 이름이 아니다
    ],
)
def test_grounds_marking(text, flag):
    assert R.needs_grounds(text) is flag


def test_policy_importance_without_a_policy_name(spec, parsed):
    report = R.check(spec, *parsed)
    policy = _item(report, "policy_importance")
    assert policy.problems[0].kind == "grounds" and "정책" in policy.problems[0].text
    assert "정책 근거" in policy.guide
    tech = _item(report, "tech_importance")
    assert [(p.kind, p.sentence) for p in tech.problems] == [("grounds", 0)]
    assert tech.problems[0].excerpt.startswith("배수로 막힘")


def test_policy_importance_empty_is_flagged(spec):
    lines = [ln for ln in REFINE_LINES if ln != "- 안전 관리를 강화해야 한다."]
    report = R.check(spec, *pv.from_lines(R.lenient_spec(spec), lines))
    assert "정책 근거가 적혀 있지 않습니다." in [
        p.text for p in _item(report, "policy_importance").problems
    ]


# ── ③ 형식 ──────────────────────────────────────────────
def test_style_and_choice_problems(spec, parsed):
    report = R.check(spec, *parsed)
    objective = _item(report, "objective")
    assert objective.problems[0].kind == "format" and "개조식" in objective.problems[0].text
    task = _item(report, "task_type")
    assert task.problems[0].kind == "format" and "2개" in task.problems[0].text


def test_char_limit_long_sentence_and_marks(spec):
    long = "가" * 200 + "함."
    lines = [*REFINE_LINES[:12], f"- {long}", "- **강조** 문장임.", "- **강조** 문장임."]
    values, nf = pv.from_lines(R.lenient_spec(spec), lines)
    limits = R.char_limits(spec, {"objective": 100, "task_type": 300}, {"department": 24})
    assert limits == {"objective": 100, "department": 24}
    texts = [p.text for p in _item(R.check(spec, values, nf, limits=limits), "objective").problems]
    assert any("202자로 깁니다" in t for t in texts)
    assert any("양식 기준(100자)" in t for t in texts)
    assert any("기호" in t for t in texts)
    assert any("되풀이" in t for t in texts)


def test_empty_choice_is_a_format_problem(spec):
    lines = [
        "아. 매뉴얼 작성 및 배포 (   )" if ln.startswith("아. 매뉴얼") else ln
        for ln in REFINE_LINES
    ]
    values, nf = pv.from_lines(R.lenient_spec(spec), lines)
    item = _item(R.check(spec, values, nf), "utilization_methods")
    assert [p.kind for p in item.problems] == ["format"]


# ── AI 초안 검증 ────────────────────────────────────────
def test_draft_targets_skip_missing_items(spec, parsed):
    report = R.check(spec, *parsed)
    targets = R.draft_targets(report, parsed[0], 8)
    assert "method" not in targets and "expected_standing" not in targets
    assert targets[:2] == ["policy_importance", "tech_importance"]
    assert R.draft_targets(report, parsed[0], 1) == ["policy_importance"]


@pytest.mark.parametrize(
    ("sentence", "reason"),
    [
        ("배수로 막힘이 연간 40건 발생함.", None),  # 원문 수치 그대로
        ("배수로 막힘이 연간 55건 발생함.", "number"),
        ("시험선로 정비계획에 반영함.", "policy_name"),
        ("시험기술진흥원과 함께 개발함.", "org"),
        ("관련 특허를 보유하고 있음.", R.DROP_ACHIEVEMENT),
        ("현장 조사에 따르면 막힘이 잦음.", "source"),
        ("**강조한** 문장임.", R.DROP_SHAPE),
        ("국내 최초로 배수 막힘을 감지함.", "superlative"),
        ("배수로 막힘이 연간 40건으로 두 배 늘어남.", "korean_number"),
    ],
)
def test_drop_reason(parsed, sentence, reason):
    assert R.drop_reason(sentence, pv.all_texts(parsed[0])) == reason


def test_parse_draft_drops_invented_facts_and_untargeted_items(spec, parsed):
    data = {
        "items": [
            {
                "key": "tech_importance",
                "sentences": ["배수로 막힘이 연간 40건 발생함.", "연간 90건임."],
            },
            {"key": "expected_management", "sentences": ["점검 시간이 50% 줄어듦."]},
            {"key": "method", "sentences": ["현장 조사를 함."]},  # 빠진 항목 — 받지 않는다
        ]
    }
    targets = ["tech_importance", "expected_management"]
    items, dropped = R.parse_draft(data, spec=spec, original=parsed[0], targets=targets)
    assert items["tech_importance"].value == ["배수로 막힘이 연간 40건 발생함."]
    assert items["tech_importance"].dropped == 1
    assert items["expected_management"].value is None  # 모두 버림 → 초안 없음
    assert "method" not in items and dropped == 3
    assert R.parse_draft("not json", spec=spec, original=parsed[0], targets=targets) is None


# ── 결정 → 최종 글 ──────────────────────────────────────
def _content(spec, parsed) -> RefineContent:
    values, nf = parsed
    report = R.check(spec, values, nf)
    draft = DraftOutcome(
        status="ok",
        items={
            "objective": ItemDraft(
                key="objective", value=["배수 상태를 미리 알아내는 방법을 개발함."]
            ),
            "tech_importance": ItemDraft(key="tech_importance", value=None, dropped=1),
        },
    )
    return RefineContent(
        original=values,
        not_found=nf,
        check=report,
        draft=draft,
        final=R.build_final(spec, values, draft, {}),
    )


def test_final_has_only_accepted_drafts(spec, parsed):
    content = _content(spec, parsed)
    original = dict(content.original)
    assert content.final["objective"] == original["objective"]  # 결정 없음 → 원문
    decisions = R.apply_decisions(
        spec,
        content,
        {
            "objective": {"choice": "accept"},
            "tech_importance": {"choice": "keep"},
            "utilization": {"choice": "edit", "value": "시설 점검 계획에 넣음.\n교육 자료로 씀."},
        },
    )
    final = R.build_final(spec, content.original, content.draft, decisions)
    assert final["objective"] == ["배수 상태를 미리 알아내는 방법을 개발함."]
    assert final["tech_importance"] == original["tech_importance"]
    assert final["utilization"] == ["시설 점검 계획에 넣음.", "교육 자료로 씀."]
    assert final["policy_importance"] == original["policy_importance"]
    assert all(final[k] in ("", []) for k in pv.PERSONAL_KEYS)
    assert content.original == original  # 원문은 바뀌지 않는다


def test_decision_rules(spec, parsed):
    content = _content(spec, parsed)
    with pytest.raises(GuardRejected, match="초안이 없는"):
        R.apply_decisions(spec, content, {"tech_importance": {"choice": "accept"}})
    with pytest.raises(GuardRejected, match="모르는 항목"):
        R.apply_decisions(spec, content, {"proposer_name": {"choice": "edit", "value": "x"}})
    with pytest.raises(GuardRejected, match="하나만"):
        R.apply_decisions(
            spec, content, {"task_type": {"choice": "edit", "value": ["basic", "applied"]}}
        )
    ok = R.apply_decisions(spec, content, {"task_type": {"choice": "edit", "value": ["applied"]}})
    assert R.build_final(spec, content.original, content.draft, ok)["task_type"] == ["applied"]
    # None 은 결정을 지운다
    cleared = R.apply_decisions(
        spec, content.model_copy(update={"decisions": ok}), {"task_type": None}
    )
    assert cleared == {}
    assert R.reset_accepts({"a": Decision(choice="accept"), "b": Decision(choice="keep")}) == {
        "b": Decision(choice="keep")
    }


# ── 공용 경로 저장 규칙 ─────────────────────────────────
def test_guard_refuses_create_and_keeps_app_fields(spec, parsed):
    with pytest.raises(GuardRejected, match="화면에서"):
        R.guard(spec, None, {})
    current = _content(spec, parsed).model_dump(mode="json")
    tampered = {
        **current,
        "original": {**current["original"], "title": "바꾼 과제명"},
        "check": {"items": [], "required": [], "counts": {}},
        "draft": None,
        "decisions": {"objective": {"choice": "accept"}},
        "final": {**current["final"], "department": "고친 부서"},
    }
    out = R.guard(spec, current, tampered)
    assert out["original"] == current["original"]
    assert out["check"] == current["check"] and out["draft"] == current["draft"]
    assert out["decisions"]["objective"] == {"choice": "accept", "value": None}
    assert out["decisions"]["department"] == {"choice": "edit", "value": "고친 부서"}
    assert out["final"]["objective"] == ["배수 상태를 미리 알아내는 방법을 개발함."]
    # 바꾼 것 없는 저장은 그대로
    assert R.guard(spec, current, current) == RefineContent.model_validate(current).model_dump(
        mode="json"
    )
    with pytest.raises(GuardRejected):
        R.guard(spec, current, {"decisions": {"tech_importance": {"choice": "accept"}}})


def test_counts(spec, parsed):
    content = _content(spec, parsed)
    decisions = R.apply_decisions(spec, content, {"objective": {"choice": "accept"}})
    n = R.counts(content.model_copy(update={"decisions": decisions}))
    assert n["drafted"] == 1 and n["accepted"] == 1 and n["missing"] >= 2


# ── 검토 보완 (#230 검토) ───────────────────────────────
def test_draft_numbers_are_checked_against_the_same_item_only(spec, parsed):
    """현황의 수치가 다른 항목(기대효과)의 수치를 허락하지 않는다."""
    values = dict(parsed[0])
    data = {
        "items": [
            {"key": "expected_management", "sentences": ["막힘이 연간 40건 줄어듦."]},
            {"key": "tech_importance", "sentences": ["배수로 막힘이 연간 40건 발생하고 있음."]},
        ]
    }
    items, dropped = R.parse_draft(
        data, spec=spec, original=values, targets=["expected_management", "tech_importance"]
    )
    assert items["expected_management"].value is None and dropped == 1
    assert items["tech_importance"].value == ["배수로 막힘이 연간 40건 발생하고 있음."]


def test_draft_sentence_count_is_capped(spec, parsed):
    many = [
        "배수로 막힘이 잦음.",
        "현장 점검은 사람이 걸어서 함.",
        "점검을 함.",
        "막힘이 잦음.",
        "점검이 필요함.",
        "현장 점검이 필요함.",
    ]
    items, dropped = R.parse_draft(
        {"items": [{"key": "tech_importance", "sentences": many}]},
        spec=spec,
        original=parsed[0],
        targets=["tech_importance"],
    )
    # 원문 2문장 → 4문장까지
    assert len(items["tech_importance"].value) == 4 and dropped == 2


def test_ai_cannot_fill_an_item_without_original_text(spec):
    """정책적 중요도가 빈 원문 + AI 가 그 key 로 글을 냄 → 초안 없음."""
    lines = [ln for ln in REFINE_LINES if ln != "- 안전 관리를 강화해야 한다."]
    values, _ = pv.from_lines(R.lenient_spec(spec), lines)
    assert values["policy_importance"] == []
    items, dropped = R.parse_draft(
        {"items": [{"key": "policy_importance", "sentences": ["안전 관리를 강화함."]}]},
        spec=spec,
        original=values,
        targets=["policy_importance"],  # 대상에 들어 있어도
    )
    assert "policy_importance" not in items and dropped == 1


def test_build_final_blanks_personal_cells_even_if_present(spec, parsed):
    """개인정보 빈칸 첫째 겹 — 원문 값에 성명·연락처·제안일자가 있어도 최종 글은 빈칸."""
    values = dict(parsed[0]) | {
        "proposer_name": "지어낸 이름",
        "proposer_phone": "000-0000",
        "proposed_on": "2026. 12. 1.",
    }
    final = R.build_final(spec, values, None, {})
    assert final["proposer_name"] == "" and final["proposer_phone"] == ""
    assert final["proposed_on"] == ""


def test_unclear_cells_from_the_shared_reader_are_format_problems(spec):
    """공용 입구가 알아보지 못해 비운 칸(`unclear` — no_mark 등)은 형식 문제로 보인다. 둘 이상 표시는
    `lenient_spec` 으로 원문에 그대로 남아 '하나만' 문제로 보인다."""
    lines = [
        "다. 과제유형(해당사항에 체크) : 기초연구, 응용연구, 개발연구"
        if ln.startswith("다. 과제유형")
        else ln
        for ln in REFINE_LINES
    ]
    found = pv.read_lines(R.lenient_spec(spec), lines)
    assert found.unclear == {"task_type": "no_mark"}
    report = R.check(spec, found.values, found.not_found, unclear=found.unclear)
    task = _item(report, "task_type")
    texts = [p.text for p in task.problems if p.kind == "format"]
    assert any("알아보지 못했습니다" in t and pv.UNCLEAR_LABELS["no_mark"] in t for t in texts)
    assert not any("선택한 항목이 없습니다" in t for t in texts)  # 같은 칸을 두 번 알리지 않는다
    both = pv.read_lines(R.lenient_spec(spec), REFINE_LINES)
    assert both.unclear == {} and both.values["task_type"] == ["applied", "development"]
