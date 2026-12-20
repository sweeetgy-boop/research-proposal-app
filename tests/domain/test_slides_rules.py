"""보고회 발표자료 규칙 (ADR 0105) — 순수 함수. 자료는 모두 지어낸 것이다.

착수보고회 순서 = 세칙 제27조 제1항 항목 순서(이름 표로 고정), 근거 없는 수치·결과 글머리 버림,
결과 없는 슬라이드 자리 표시, 발표자 칸 빈칸, 표는 문서 값 그대로, 사람 고치기의 새 수치 거절.
"""

from __future__ import annotations

import pytest

from rra.domain.models.form import FormSpec
from rra.domain.models.slides import (
    KICKOFF_ITEMS,
    NO_CONTENT,
    NO_RESULTS,
    PRESENTER_FIELDS,
    SlidesSettings,
)
from rra.domain.rules import slides as rules
from rra.domain.rules.project_docs import GuardRejected

# 세칙 제27조 제1항 각 호 — 항목 이름·순서만 (조문 문장은 옮기지 않는다)
ARTICLE_27_ITEMS = [
    "연구기간 및 연구범위",
    "연구과제 수행 방법",
    "연구성과에 대한 실용화 방안",
    "관계부서의 협조가 필요한 사항",
]
CFG = SlidesSettings()


def spec(form_id: str, sections: list[dict]) -> FormSpec:
    return FormSpec.model_validate(
        {"id": form_id, "number": "시험 서식", "name": "시험 서식", "sections": sections}
    )


PROPOSAL = spec(
    "bylaw_annex02",
    [
        {"key": "title", "title": "연구과제명", "kind": "text"},
        {"key": "objective", "title": "연구목적", "kind": "paragraphs"},
        {"key": "method", "title": "연구 방법 및 주요내용", "kind": "paragraphs"},
        {"key": "utilization", "title": "실용화 계획", "kind": "paragraphs"},
        {"key": "budget_amount", "title": "소요예산(추정액) 금액(천원)", "kind": "text"},
    ],
)
PLAN = spec(
    "bylaw_annex03",
    [
        {"key": "project_title", "title": "연구과제명", "kind": "text"},
        {"key": "period", "title": "연구기간", "kind": "text"},
        {"key": "final_goal", "title": "최종목표", "kind": "paragraphs"},
        {"key": "dept_cooperating", "title": "협조부서", "kind": "text"},
        {
            "key": "utilization_methods",
            "title": "실용화방안(해당 항목)",
            "kind": "choice",
            "multiple": True,
            "options": [
                {"key": "software", "label": "소프트웨어"},
                {"key": "manual", "label": "매뉴얼"},
            ],
        },
        {
            "key": "schedule",
            "title": "연구내용별 추진일정",
            "kind": "table",
            "columns": [
                {"key": "content", "title": "연구내용"},
                {"key": "weight", "title": "보합(%)"},
                {"key": "m01", "title": "추진일정 1"},
            ],
        },
        {
            "key": "budget_total",
            "title": "연구개발비 총괄표",
            "kind": "table",
            "rows": [{"key": "labor", "title": "인건비"}, {"key": "total", "title": "총계"}],
            "columns": [{"key": "year1", "title": "연도별 1"}, {"key": "sum", "title": "계"}],
        },
    ],
)
REPORT = spec(
    "bylaw_annex06",
    [
        {"key": "project_title", "title": "연구과제명", "kind": "text"},
        {"key": "goal", "title": "2. 연구목표", "kind": "paragraphs"},
        {"key": "main_content", "title": "3. 주요 연구내용", "kind": "paragraphs"},
        {"key": "results", "title": "5. 연구개발 결과", "kind": "paragraphs"},
        {"key": "fund_total", "title": "연구개발비 합계(천원)", "kind": "text"},
    ],
)

PROPOSAL_VALUES = {
    "title": "가상 승강장 혼잡 안내 연구",
    "objective": ["승강장 혼잡을 실시간으로 안내한다."],
    "method": ["역사 카메라 영상으로 혼잡도를 추정한다. 안내판에 표시한다."],
    "utilization": ["역 운영 부서의 안내 업무에 쓴다."],
    "budget_amount": "80,000",
}
PLAN_VALUES = {
    "project_title": "가상 승강장 혼잡 안내 연구",
    "period": "2027.1.1 ~ 2027.12.31",
    "final_goal": ["혼잡도 추정 모델과 안내 화면을 만든다."],
    "dept_cooperating": "가상 역운영부",
    "utilization_methods": ["software"],
    "schedule": [{"content": "자료 수집", "weight": "30", "m01": "●"}, {"content": "모델 개발"}],
    "budget_total": [{"year1": "40,000", "sum": "40,000"}, {"year1": "80,000", "sum": "80,000"}],
}


def docs(*, plan=True, report=None):
    out = {"proposal": (PROPOSAL, PROPOSAL_VALUES)}
    if plan:
        out["research_plan"] = (PLAN, PLAN_VALUES)
    if report is not None:
        out["report"] = (REPORT, report)
    return out


# ── 구성·순서 ─────────────────────────────────────────────
def test_kickoff_order_is_article_27_items():
    assert [t for _, t in KICKOFF_ITEMS] == ARTICLE_27_ITEMS
    titles = [s.title for s in rules.outline("kickoff")]
    assert titles[:4] == ARTICLE_27_ITEMS
    assert [s.extra for s in rules.outline("kickoff")] == [False] * 4 + [True]
    slides = rules.build_slides("kickoff", docs(), CFG)
    assert [s.title for s in slides][:4] == ARTICLE_27_ITEMS
    assert rules.order_note("kickoff").startswith("세칙 제27조")


def test_interim_and_final_are_app_order_with_notice():
    for meeting in ("interim", "final"):
        assert [s.key for s in rules.outline(meeting)][:4] == [
            "purpose",
            "progress",
            "results",
            "next",
        ]
        assert rules.order_note(meeting) == "규정에 정한 순서 없음 — 앱의 구성"
    assert rules.basis_note("interim") == "세칙 제29조(중간보고회)"
    assert rules.basis_note("final") == "세칙 제30조(최종보고회)"
    with pytest.raises(rules.SlidesInputError):
        rules.outline("weekly")


def test_basis_items_carry_source_and_choice_labels():
    slides = {s.key: s for s in rules.build_slides("kickoff", docs(), CFG)}
    period = slides["period_scope"]
    assert [(b.source, b.key) for b in period.basis] == [
        ("research_plan", "period"),
        ("research_plan", "final_goal"),
        ("proposal", "objective"),
    ]
    assert [b.ref for b in period.basis] == ["period_scope-1", "period_scope-2", "period_scope-3"]
    use = slides["practical_use"]
    assert use.basis[0].text == "소프트웨어"  # 선택은 선택지 이름
    assert slides["cooperation"].basis[0].text == "가상 역운영부"


def test_tables_are_document_values_as_they_are():
    slides = {s.key: s for s in rules.build_slides("kickoff", docs(), CFG)}
    sched = slides["period_scope"].table
    assert sched is not None and sched.columns == ["연구내용", "보합(%)", "추진일정 1"]
    assert sched.rows == [["자료 수집", "30", "●"], ["모델 개발", "", ""]]
    budget = slides["budget"].table
    assert budget.columns == ["구분", "연도별 1", "계"]
    assert budget.rows == [["인건비", "40,000", "40,000"], ["총계", "80,000", "80,000"]]
    # 연구계획서가 없으면 제안서의 소요예산 그대로
    slides = {s.key: s for s in rules.build_slides("kickoff", docs(plan=False), CFG)}
    assert slides["budget"].table.rows == [["소요예산(추정액)", "80,000"]]


def test_table_rows_are_capped_not_summed():
    many = {**PLAN_VALUES, "schedule": [{"content": f"작업 {i}"} for i in range(15)]}
    out = rules.table_of(("research_plan", "schedule"), {"research_plan": (PLAN, many)}, 10)
    assert len(out.rows) == 10 and out.truncated


def test_placeholders_when_documents_lack_content():
    slides = {s.key: s for s in rules.build_slides("kickoff", docs(plan=False), CFG)}
    assert slides["cooperation"].placeholder == NO_CONTENT
    assert slides["method"].placeholder == ""
    later = {s.key: s for s in rules.build_slides("final", docs(), CFG)}
    assert later["results"].placeholder == NO_RESULTS
    assert later["progress"].placeholder == NO_RESULTS
    assert later["progress"].table is not None  # 계획 일정표는 그대로 보인다
    assert later["purpose"].placeholder == ""
    assert later["next"].placeholder == NO_CONTENT  # 시험 서식에 실용화 계획 칸이 없다
    assert rules.placeholder_count(list(later.values())) == 3
    # 보고서가 있으면 결과 슬라이드에 근거가 생긴다
    report = {"results": ["시험 구간에서 안내 화면을 운영했다."], "fund_total": "70,000"}
    later = {s.key: s for s in rules.build_slides("final", docs(report=report), CFG)}
    assert later["results"].placeholder == "" and later["results"].basis[0].source == "report"
    assert later["budget"].table.rows == [["합계", "70,000"]]


def test_no_budget_slide_without_a_table():
    bare = {"proposal": (PROPOSAL, {**PROPOSAL_VALUES, "budget_amount": ""})}
    assert "budget" not in [s.key for s in rules.build_slides("kickoff", bare, CFG)]


# ── AI 글머리 검증 ────────────────────────────────────────
def test_check_bullets_drops_invented_numbers_and_foreign_refs():
    slides = rules.build_slides("kickoff", docs(), CFG)
    data = {
        "slides": [
            {
                "key": "method",
                "bullets": [
                    {"text": "역사 카메라 영상으로 혼잡도 추정", "basis": ["method-1"]},
                    {"text": "혼잡도 추정 정확도 95% 달성", "basis": ["method-1"]},  # 수치
                    {"text": "세 배 빠른 안내", "basis": ["method-1"]},  # 한글 수사
                    {"text": "가상전자㈜와 협력한 안내판 구축", "basis": ["method-1"]},  # 회사
                    {"text": "국내 최초 혼잡 안내", "basis": ["method-1"]},  # 실적형
                    {"text": "자료 수집", "basis": ["period_scope-1"]},  # 다른 슬라이드 근거
                    {"text": "역사 카메라 영상으로 혼잡도 추정", "basis": ["method-1"]},  # 같은 글
                    {"text": "<b>안내판</b>에 표시", "basis": "method-1"},
                ],
            },
            {"key": "cooperation", "bullets": [{"text": "x", "basis": ["cooperation-9"]}]},
            {"key": "nope", "bullets": [{"text": "x", "basis": []}]},
        ]
    }
    picked, drops = rules.check_bullets(data, slides, CFG, title=PLAN_VALUES["project_title"])
    assert [b.text for b in picked["method"]] == [
        "역사 카메라 영상으로 혼잡도 추정",
        "안내판에 표시",
    ]
    assert picked["method"][0].origin == "ai" and picked["method"][0].basis == ["method-1"]
    assert drops["invented"] == 4
    assert drops["basis"] == 2 and drops["duplicate"] == 1 and drops["unknown_slide"] == 1
    assert "cooperation" not in picked
    assert "문서에 없는 수치·이름·결과 4" in rules.dropped_notice(drops)


def test_check_bullets_limits_and_bad_shapes():
    slides = rules.build_slides("kickoff", docs(), CFG)
    long_text = "역사 카메라 영상으로 혼잡도를 추정한다 " * 10
    data = {"slides": [{"key": "method", "bullets": [{"text": long_text, "basis": ["method-1"]}]}]}
    _, drops = rules.check_bullets(data, slides, CFG)
    assert drops == {"long": 1}
    assert rules.check_bullets({"slides": "x"}, slides, CFG)[1] == {"bad_shape": 1}
    many = {
        "slides": [
            {
                "key": "method",
                "bullets": [
                    {"text": f"혼잡도 추정 {w}", "basis": ["method-1"]} for w in "가나다라마바사"
                ],
            }
        ]
    }
    picked, drops = rules.check_bullets(many, slides, SlidesSettings(max_bullets=2))
    assert len(picked["method"]) == 2 and drops["too_many"] == 5


def test_finish_falls_back_to_document_text():
    slides = rules.build_slides("kickoff", docs(), CFG)
    done = {s.key: s for s in rules.finish(slides, {}, CFG)}
    method = done["method"].bullets
    assert [b.origin for b in method] == ["doc"]
    assert method[0].text == "역사 카메라 영상으로 혼잡도를 추정한다."  # 첫 문장 그대로
    assert done["cooperation"].bullets[0].text == "가상 역운영부"
    # 자리 표시 슬라이드는 비어 있다
    bare = {s.key: s for s in rules.finish(rules.build_slides("final", docs(), CFG), {}, CFG)}
    assert bare["results"].bullets == [] and bare["results"].placeholder == NO_RESULTS


def test_long_document_sentence_is_cut_with_ellipsis():
    item = "가" * 300
    assert rules._first_sentence(item, 120).endswith("…")
    assert len(rules._first_sentence(item, 120)) == 120


# ── 사람이 고치기 ─────────────────────────────────────────
def content_of(meeting="kickoff"):
    slides = rules.finish(rules.build_slides(meeting, docs(), CFG), {}, CFG)
    return rules.read_content(
        {
            "meeting": meeting,
            "title": "가상 승강장 혼잡 안내 연구",
            "slides": [s.model_dump() for s in slides],
        }
    )


def test_apply_edits_keeps_origin_and_rejects_new_numbers():
    content = content_of()
    method = next(s for s in content.slides if s.key == "method")
    keep = method.bullets[0].text
    out = rules.apply_edits(
        content, [{"key": "method", "bullets": [keep, "보합 30 기준으로 일정 관리"]}]
    )
    edited = next(s for s in out.slides if s.key == "method")
    assert [b.origin for b in edited.bullets] == ["doc", "user"]  # 30 은 일정표 값(근거)
    assert edited.title == method.title and edited.basis == method.basis
    with pytest.raises(rules.SlidesInputError, match="12%"):
        rules.apply_edits(content, [{"key": "method", "bullets": ["오류 12% 감소"]}])
    with pytest.raises(rules.SlidesInputError):
        rules.apply_edits(content, [{"key": "zz", "bullets": []}])
    with pytest.raises(rules.SlidesInputError):
        rules.apply_edits(content, [{"key": "method", "bullets": ["가"] * 9}])
    with pytest.raises(rules.SlidesInputError):
        rules.apply_edits(content, [{"key": "method", "bullets": ["가" * 201]}])
    # 제어 문자는 지우고 빈 줄은 뺀다
    out = rules.apply_edits(content, [{"key": "cooperation", "bullets": ["협조\x00 요청", "  "]}])
    assert next(s for s in out.slides if s.key == "cooperation").bullets[0].text == "협조 요청"


def test_guard_content_refuses_create_and_keeps_structure():
    content = content_of().model_dump(mode="json")
    with pytest.raises(GuardRejected):
        rules.guard_content(None, content)
    incoming = {**content, "slides": [dict(s) for s in content["slides"]]}
    incoming["slides"][0] = {**incoming["slides"][0], "title": "바꾼 제목", "basis": []}
    out = rules.guard_content(content, incoming)
    assert out["slides"][0]["title"] == "연구기간 및 연구범위" and out["slides"][0]["basis"]
    bad = {**content, "slides": [{"key": "method", "bullets": [{"text": "99건 처리"}]}]}
    with pytest.raises(GuardRejected, match="99건"):
        rules.guard_content(content, bad)
    with pytest.raises(GuardRejected):
        rules.guard_content(content, {"slides": "x"})


# ── 파일에 넘기는 모양 ─────────────────────────────────────
def test_deck_text_cover_notice_and_blank_presenter():
    deck = rules.deck_text(content_of())
    assert deck.title == "가상 승강장 혼잡 안내 연구"
    assert deck.subtitle == "착수보고회 발표자료"
    assert deck.notice == "초안 — 내용을 확인한 뒤 쓰십시오"
    assert deck.presenter_fields == PRESENTER_FIELDS == ("발표자", "부서")
    assert [s.title for s in deck.slides][:4] == ARTICLE_27_ITEMS
    assert deck.slides[0].notes.startswith("근거: 연구계획서 — 연구기간")
    final = rules.deck_text(content_of("final"))
    results = next(s for s in final.slides if s.title == "연구 결과")
    assert results.placeholder == NO_RESULTS and results.bullets == ()


def test_sanitize_removes_control_characters_and_keeps_markup_text():
    assert rules.sanitize("a\x00b\x1fc\x7f<&>\n d") == "a b c <&> d"
    assert rules.clean_ai_text("<script>x</script>안내 **강조**") == "x안내 강조"
