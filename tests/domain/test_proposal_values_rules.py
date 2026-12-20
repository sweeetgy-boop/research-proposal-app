"""제안서 → 세칙 별지 제2호서식 항목 값 규칙 (ADR 0094). 자료는 모두 지어낸 것이다."""

from __future__ import annotations

from pathlib import Path

import pytest

from rra.config_loader import forms_config
from rra.domain.models.draft import Section, Sentence
from rra.domain.models.request import Budget, ProposalRequest
from rra.domain.models.selection import Confirmation
from rra.domain.rules import proposal_values as pv
from rra.settings import Settings

ROOT_CONFIG = Path(__file__).parents[2] / "config"


@pytest.fixture(scope="module")
def spec():
    return forms_config(Settings(_env_file=None, config_dir=ROOT_CONFIG))["bylaw_annex02"]


def sec(key: str, *texts: str) -> Section:
    return Section(key=key, sentences=[Sentence(text=t) for t in texts])


def req(**over) -> ProposalRequest:
    base = {
        "current_state": "시험 현황",
        "root_cause": "시험 원인",
        "limitation": "시험 한계",
        "goal": "시험 목표",
    }
    base.update(over)
    return ProposalRequest(**base)


# ── 앱 제안서 ───────────────────────────────────────────
def test_from_draft_maps_sections_inputs_and_confirmed_choices(spec):
    sections = [
        sec("title", "시험 배수", "개선 연구"),
        sec("tech_importance", "첫 문장.", "  둘째   문장. "),
        sec("method", "방법 문장."),
        sec("utilization", "활용 문장."),
        sec("overlap_review", "검토 문장."),
        sec("task_type", "응용연구로 본다."),  # 선택형 섹션의 글은 옮기지 않는다
        sec("unknown_key", "버린다"),
    ]
    values = pv.from_draft(
        spec,
        sections,
        request=req(
            budget=Budget(account="시험연구비", amount_thousand_krw=12000),
            department="시험연구처",
            remarks="덧붙인 말",
        ),
        confirmation=Confirmation(
            choices={"task_type": ["applied"], "utilization": ["manual", "nope", "software"]}
        ),
    )
    assert values["title"] == "시험 배수 개선 연구"
    assert values["tech_importance"] == ["첫 문장.", "둘째 문장."]
    assert values["method"] == ["방법 문장."]
    assert values["overlap_review"] == ["검토 문장.", "덧붙인 말"]
    assert values["budget_account"] == "시험연구비" and values["budget_amount"] == "12,000"
    assert values["department"] == "시험연구처"
    assert values["task_type"] == ["applied"]
    assert values["utilization_methods"] == ["software", "manual"]  # 서식 순서, 모르는 값은 버림
    assert set(values) == set(spec.keys())  # normalize 모양 — 모든 항목 key
    for key in pv.PERSONAL_KEYS:
        assert values[key] == ""  # 개인정보·제안일자는 늘 빈칸


def test_unconfirmed_choices_and_missing_inputs_stay_blank(spec):
    values = pv.from_draft(spec, [sec("method", "방법.")], request=req(title_hint="가제"))
    assert values["task_type"] == [] and values["utilization_methods"] == []
    assert values["title"] == "가제"  # 연구과제명 섹션이 없으면 가제
    assert values["budget_amount"] == "" and values["department"] == ""


# ── 올린 HWPX 의 글줄 ───────────────────────────────────
FORM_LINES = [
    "연구과제 제안서",
    "(제13조제1항 관련)",
    "1. 연구개요",
    "가. 연구과제명 : 시험 배수 개선 연구",
    "나. 소요예산(추정액) : 예산과목 시험연구비 금액 : 12,000 천원",
    "다. 과제유형(해당사항에 체크) : 기초연구(   ), 응용연구( ○ ), 개발연구(   )",
    "2. 연구배경 및 목적(제안사유)",
    "가. 연구배경 및 필요성",
    "(1) 정책적 중요도",
    "- 정책 문장.",
    "(2) 기술적 중요도",
    "○ 기술 문장 하나.",
    "○ 기술 문장 둘.",
    "(3) 공사 경영전략과의 정합성 등(공사 중장기 전략경영과 연계하여 작성)",
    "- 전략방향 : 시험 방향",
    "- 전략과제 : 시험 과제",
    "나. 연구목적",
    "목적 문장.",
    "다. 연구 방법 및 주요내용",
    "방법 문장. 연구목적에 맞춰 진행한다.",
    "3. 기대효과",
    "※ 안내 글은 읽지 않는다",
    "가. 경영혁신 측면",
    "경영 문장.",
    "나. 기술혁신 측면",
    "기술 효과 문장.",
    "다. 대외위상 측면",
    "위상 문장.",
    "4. 연구결과 활용계획",
    "가. 중장기 전략 및 주요업무계획 반영 ( ○ )",
    "나. 제도(규정 및 업무처리 기준 등) 제·개정 (   )",
    "아. 매뉴얼 작성 및 배포 ( V )",
    "실용화 계획 : 현장 적용 문장.",
    "5. 특이사항 : 특이 문장.",
    "연구개발 규정 시행세칙 제13조 1항의 규정에 따라 위와 같이 연구과제를 제안합니다.",
    "제안일자",
    "20 . . .",
    "제안부서",
    "시험연구처",
    "제안자",
    "성명",
    "지어낸이름",
    "연락처",
    "000-0000",
]


def test_form_lines_land_in_their_items(spec):
    values, not_found = pv.from_lines(spec, FORM_LINES)
    assert not_found == []
    assert values["title"] == "시험 배수 개선 연구"
    assert values["budget_account"] == "시험연구비" and values["budget_amount"] == "12,000"
    assert values["task_type"] == ["applied"]
    assert values["policy_importance"] == ["정책 문장."]
    assert values["tech_importance"] == ["기술 문장 하나.", "기술 문장 둘."]
    assert values["strategy_alignment"] == []
    assert values["strategy_direction"] == "시험 방향" and values["strategy_task"] == "시험 과제"
    assert values["objective"] == ["목적 문장."]
    assert values["method"] == [
        "방법 문장. 연구목적에 맞춰 진행한다."
    ]  # 본문 속 제목 낱말은 제목 아님
    assert values["expected_management"] == ["경영 문장."]
    assert values["expected_technology"] == ["기술 효과 문장."]
    assert values["expected_standing"] == ["위상 문장."]
    assert values["utilization_methods"] == ["strategy_plan", "manual"]
    assert values["utilization"] == ["현장 적용 문장."]
    assert values["overlap_review"] == ["특이 문장."]
    assert values["department"] == "시험연구처"
    text = repr(values)
    assert "지어낸이름" not in text and "000-0000" not in text  # 개인정보 칸은 읽지 않는다


def test_order_does_not_matter_and_missing_titles_are_reported(spec):
    moved = [
        "다. 연구 방법 및 주요내용",
        "방법 문장.",
        "가. 연구과제명 : 순서 바뀐 과제",
        "나. 연구목적",
        "목적 문장.",
    ]
    values, not_found = pv.from_lines(spec, moved)
    assert values["title"] == "순서 바뀐 과제"
    assert values["method"] == ["방법 문장."] and values["objective"] == ["목적 문장."]
    assert "tech_importance" in not_found and "budget_amount" in not_found
    assert "title" not in not_found and "method" not in not_found
    assert not set(not_found) & pv.PERSONAL_KEYS  # 읽지 않는 칸은 '못 찾음' 에 넣지 않는다
    assert values["tech_importance"] == [] and values["budget_amount"] == ""


def test_found_but_sample_only_items_are_blank_not_missing(spec):
    values, not_found = pv.from_lines(
        spec, ["가. 연구과제명 :", "나. 연구목적", "- 00", "다. 연구 방법 및 주요내용", "00"]
    )
    assert "objective" not in not_found and values["objective"] == []
    assert values["method"] == [] and values["title"] == ""


def test_heading_variants_from_the_app_generation_mode(spec):
    values, _ = pv.from_lines(
        spec,
        [
            "1-가 연구과제명",
            "생성 모드 과제",
            "2-가-(2) 기술적 중요도",
            "기술 문장.",
            "3-가 기대효과 (경영혁신 측면)",
            "경영 문장.",
        ],
    )
    assert values["title"] == "생성 모드 과제"
    assert values["tech_importance"] == ["기술 문장."]
    assert values["expected_management"] == ["경영 문장."]


def test_line_caps_are_respected(spec):
    lines = ["나. 연구목적", *(f"문장 {i}." for i in range(1000))]
    values, _ = pv.from_lines(spec, lines)
    assert len(values["objective"]) == pv.MAX_ITEM_LINES


# ── 유사과제 엔진 입력 ──────────────────────────────────
def test_search_fields_fill_every_required_slot(spec):
    values, _ = pv.from_lines(spec, FORM_LINES)
    fields = pv.search_fields(values)
    assert fields is not None
    request = ProposalRequest(**fields)
    assert request.title_hint == "시험 배수 개선 연구"
    assert "기술 문장 하나." in request.current_state and request.goal == "목적 문장."
    only_method = pv.search_fields({"method": ["방법만 있다."]})
    assert only_method is not None and set(only_method.values()) == {"방법만 있다."}
    assert pv.search_fields({"title": "제목만"}) is None


def test_blank_text_rule():
    for blank in (
        None,
        "",
        "  ",
        "00",
        "- 00",
        "○",
        "( )",
        "0",
        "-",
        "□",
        "없음",
        "해당 없음",
        "- 해당사항 없음.",
    ):
        assert pv.is_blank_text(blank)
    for text in ("가", "10", "0.5", "1. 첫째", "A"):
        assert not pv.is_blank_text(text)


# ── 양식 안내 글·빈 양식·같은 제목 ───────────────────────
BLANK_FORM = [
    "연구과제 제안서",
    "1. 연구개요",
    "가. 연구과제명 :",
    "나. 소요예산(추정액) : 예산과목 금액 : 천원",
    "다. 과제유형(해당사항에 체크) : 기초연구(    ), 응용연구(    ), 개발연구(    )",
    "2. 연구배경 및 목적(제안사유)",
    "가. 연구배경 및 필요성",
    "(1) 정책적 중요도",
    "(2) 기술적 중요도",
    "(3) 공사 경영전략과의 정합성 등(공사 중장기 전략경영과 연계하여 작성)",
    "- 전략방향 :",
    "- 전략과제 :",
    "나. 연구목적",
    "다. 연구 방법 및 주요내용",
    "3. 기대효과",
    "※ 안내",
    "가. 경영혁신 측면",
    "나. 기술혁신 측면",
    "다. 대외위상 측면",
    "4. 연구결과 활용계획",
    "가. 중장기 전략 및 주요업무계획 반영 (       )",
    "실용화 계획 : 구체적으로 작성(필요시 별지 추가)",
    "5. 특이사항 :",
    "제안일자",
    "20 . . .",
]


def test_blank_form_has_no_body_and_misses_all_six(spec):
    from rra.domain.rules import feasibility

    values, not_found = pv.from_lines(spec, BLANK_FORM)
    assert values["utilization"] == []  # 안내 글은 내용이 아니다
    assert values["strategy_alignment"] == []
    assert not pv.has_body(spec, values)
    checks = feasibility.required_checks(spec, values)
    assert [c.status for c in checks] == ["missing"] * 6


def test_guidance_is_scrubbed_but_real_text_kept():
    assert pv.scrub_guidance("구체적으로 작성(필요시 별지 추가)") == ""
    assert pv.scrub_guidance("현장 적용 (필요시 별지 추가)") == "현장 적용"
    assert pv.scrub_guidance("시설 점검 계획에 넣는다.") == "시설 점검 계획에 넣는다."


def test_same_title_twice_keeps_the_first(spec):
    values, _ = pv.from_lines(
        spec,
        [
            "나. 연구목적",
            "첫 목적.",
            "다. 연구 방법 및 주요내용",
            "방법.",
            "나. 연구목적",
            "둘째 목적.",
        ],
    )
    assert values["objective"] == ["첫 목적."]
    assert values["method"] == ["방법."]  # 두 번째 제목 뒤 글은 어느 항목에도 들지 않는다


def test_has_body_ignores_title_and_department(spec):
    assert not pv.has_body(spec, {"title": "제목만", "department": "시험연구처"})
    assert pv.has_body(spec, {"title": "제목", "method": ["방법."]})


def test_remarks_alone_are_not_a_proposal_body(spec):
    values, _ = pv.from_lines(spec, ["가. 연구과제명 : 제목", "5. 특이사항 : 없음"])
    assert values["overlap_review"] == [] and not pv.has_body(spec, values)
    values, _ = pv.from_lines(spec, ["가. 연구과제명 : 제목", "5. 특이사항 : 유사 과제 검토함."])
    assert values["overlap_review"] == ["유사 과제 검토함."] and not pv.has_body(spec, values)


# ── 값 꼴이 맞지 않는 칸 — 그 칸만 빈칸 + 확인 필요 ───────
def test_two_marks_on_a_single_choice_blank_only_that_item(spec):
    found = pv.read_lines(
        spec,
        [
            "가. 연구과제명 : 시험 과제",
            "다. 과제유형(해당사항에 체크) : 기초연구( ○ ), 응용연구( ○ ), 개발연구(   )",
            "나. 연구목적",
            "목적 문장.",
        ],
    )
    assert found.values["task_type"] == [] and found.unclear == {"task_type": pv.UNCLEAR_MULTIPLE}
    assert "task_type" not in found.not_found  # 제목은 찾았다 — '못 찾음' 과 따로
    assert found.values["objective"] == ["목적 문장."] and found.values["title"] == "시험 과제"
    values, not_found = pv.from_lines(spec, ["다. 과제유형 : 기초연구( ○ ), 개발연구( V )"])
    assert values["task_type"] == []  # 종전 모양도 예외 없이 빈칸


def test_normalize_lenient_blanks_any_bad_value(spec):
    raw = {
        "task_type": ["basic", "applied"],
        "utilization_methods": ["manual", "no_such_option"],
        "method": ["줄"] * 401,  # 문장 수 상한(400) 초과
        "title": {"꼴": "틀림"},
        "objective": ["목적."],
        "unknown_key": "버린다",
    }
    values, unclear = pv.normalize_lenient(spec, raw)
    assert unclear == {
        "task_type": pv.UNCLEAR_MULTIPLE,
        "utilization_methods": pv.UNCLEAR_VALUE,
        "method": pv.UNCLEAR_VALUE,
        "title": pv.UNCLEAR_VALUE,
    }
    assert values["task_type"] == [] and values["method"] == [] and values["title"] == ""
    assert values["objective"] == ["목적."] and set(values) == set(spec.keys())
    assert set(pv.UNCLEAR_LABELS[c] for c in unclear.values()) <= set(pv.UNCLEAR_LABELS.values())


def test_app_proposal_uses_the_same_rule(spec):
    many = sec("method", *[f"문장 {i}." for i in range(401)])
    values, unclear = pv.read_draft(spec, [sec("title", "제목"), many, sec("objective", "목적.")])
    assert unclear == {"method": pv.UNCLEAR_VALUE} and values["method"] == []
    assert values["objective"] == ["목적."]
    assert pv.from_draft(spec, [many])["method"] == []  # 예외 없음


@pytest.mark.parametrize(
    ("line", "code"),
    [
        ("다. 과제유형 : 특수연구( ○ ), 이상연구( V )", pv.UNCLEAR_NO_MARK),  # 모르는 선택지에 표시
        ("다. 과제유형 : 기초연구 응용연구", pv.UNCLEAR_NO_MARK),  # 괄호·표시 없음
        ("다. 과제유형 : 기초연구( ), 특수( ○ )", pv.UNCLEAR_NO_MARK),
        ("다. 과제유형 : 기초연구( ○ ), 응용연구( ○ )", pv.UNCLEAR_MULTIPLE),
        (
            "다. 과제유형(해당사항에 체크) : 기초연구(  ), 응용연구(  ), 개발연구(  )",
            None,
        ),  # 빈 양식
        ("다. 과제유형 :", None),
        ("다. 과제유형 : 응용연구", None),  # 이름 하나뿐 — 그것
    ],
)
def test_choice_items_without_a_readable_mark_are_unclear(spec, line, code):
    found = pv.read_lines(spec, [line])
    assert found.unclear.get("task_type") == code
    if code is not None:
        assert found.values["task_type"] == []
    assert pv.UNCLEAR_LABELS[pv.UNCLEAR_NO_MARK] == "표시를 찾지 못해 비웠습니다"
