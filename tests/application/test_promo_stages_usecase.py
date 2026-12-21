"""연구과제 홍보문 유스케이스 — 시작·중간·종료(과제 문서) 갈래 (ADR 0106 덧붙임).

단계별 자료 고르기(연구계획서 있음 / 없으면 제안서, 중간 보고서 없음 → 안내, 중간보고회 자료만),
특허 출원 전 주의(방법 칸 제외·방법 낱말 문장 버림, 출원 완료 표시면 없음, 다른 기능이 없거나
예외면 없음), 공개 확인(없으면 한글 파일 거절, 다시 만들기 → 지움, 사람 편집 → 그대로).
자료는 모두 지어낸 것이다(`tests/fakes_promo`).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.promo import CautionSources, PromoDesk, PromoNotConfirmed
from rra.domain.models.form import FormSpec
from rra.domain.models.promo import PromoSettings
from rra.domain.rules import promo as rules
from rra.domain.rules import promo_stages as S
from tests.fakes import FakeLLM, InMemoryRepository
from tests.fakes_promo import (
    PLAN_VALUES,
    PROPOSAL_VALUES,
    REPORT_VALUES,
    FakeOutcomes,
    FakePatents,
    FakeProjects,
    FakePromoRenderer,
    FakeProposalValues,
)

TODAY = date(2026, 12, 21)
OWNER = "staff-0123456789ab"
PID = "p-000000000001"
FORMS_DIR = Path(__file__).parents[2] / "config" / "forms"


def forms() -> dict[str, FormSpec]:
    return {
        fid: FormSpec.model_validate(yaml.safe_load((FORMS_DIR / f"{fid}.yaml").read_text("utf-8")))
        for fid in ("bylaw_annex02", "bylaw_annex03", "bylaw_annex06")
    }


def answer(**kinds) -> str:
    return json.dumps(kinds, ensure_ascii=False)


START_ANSWER = answer(
    press={
        "title": "선로 배수 영상 판독 연구 착수",
        "subtitle": "판독 정확도 90% 목표",
        "body": [
            "선로 배수로 막힘을 영상으로 자동 판독하는 기술을 만들 계획이다.",
            "판독 정확도 90%를 목표로 한다.",
            "판독 시스템 개발을 완료했다.",  # 버린다(결과 표현)
            "판독 정확도 99%를 목표로 한다.",  # 버린다(계획서에 없는 수치)
            "배수 불량 구간을 빨리 찾아 보수 비용을 줄일 수 있다.",  # 버린다(계획 꼴 아님)
            "LiDAR 점군 정합으로 배수로 경계를 분할할 계획이다.",  # 주의면 버린다(방법 낱말)
        ],
    }
)
INTERIM_ANSWER = answer(
    news={
        "title": "선로 배수 영상 판독 연구 중간 소개",
        "body": [
            "시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다.",
            "최종 성과를 모두 정리했다.",  # 버린다(최종 성과 꼴)
            "시험 구간 30곳에서 견주었다.",  # 버린다(자료에 없는 수치)
        ],
    }
)


def make(llm=None, *, proposals=None, renderer=None):
    projects = FakeProjects()
    projects.add_project(OWNER, PID, runs=tuple((proposals or {}).keys()))
    desk = PromoDesk(
        settings=PromoSettings(),
        projects=projects,
        ask=ArgonFirst(None, llm or FakeLLM([START_ANSWER])),
        system_prompt="SYSTEM",
        repository=lambda principal: InMemoryRepository(),
        renderer=renderer or FakePromoRenderer(),
        proposal_values=FakeProposalValues(proposals or {}),
        forms=forms(),
        clock=lambda: "2026-12-21T01:00:00+00:00",
        today=lambda: TODAY,
    )
    return desk, projects


def add(projects, kind, title, content, form_id=None):
    return projects.create_doc(
        OWNER, kind=kind, title=title, project_id=PID, content=content, form_id=form_id
    )


# ── 자료 고르기 ───────────────────────────────────────────
async def test_start_uses_the_research_plan_first():
    llm = FakeLLM([START_ANSWER])
    desk, projects = make(llm, proposals={"r-1": PROPOSAL_VALUES})
    add(projects, "research_plan", "지어낸 연구계획서", {"values": PLAN_VALUES}, "bylaw_annex03")
    doc = await desk.create(OWNER, stage="start", kinds=["press"], project_id=PID)
    content = rules.read_content(doc.content)
    meta = rules.stage_meta(doc.meta)
    assert content.stage == "start" and meta.basis == "project" and meta.project_id == PID
    assert [s.kind for s in meta.sources] == ["research_plan"]
    prompt = llm.calls[0]
    assert "[홍보 단계]\n시작" in prompt and "판독 정확도 90%를 목표로 한다" in prompt
    assert "딥러닝 분할 모델" not in prompt  # 제안서는 계획서가 있으면 쓰지 않는다
    assert "홍길동" not in prompt  # 참여연구원 표(이름)는 읽지 않는다
    assert content.press.body == [
        "선로 배수로 막힘을 영상으로 자동 판독하는 기술을 만들 계획이다.",
        "판독 정확도 90%를 목표로 한다.",
        "LiDAR 점군 정합으로 배수로 경계를 분할할 계획이다.",  # 주의가 아니면 남는다
    ]
    assert content.press.title == "선로 배수 영상 판독 연구 착수"
    assert content.press.subtitle == "판독 정확도 90% 목표"
    assert content.dropped.by_reason == {"result_claim": 1, "number": 1, "not_plan": 1}
    assert doc.title == "연구과제 홍보문(시작) — 지어낸 배수 점검 과제"
    assert not meta.caution and "LiDAR" in meta.method_terms


async def test_start_falls_back_to_the_proposal():
    llm = FakeLLM([START_ANSWER])
    desk, _ = make(llm, proposals={"r-1": PROPOSAL_VALUES})
    doc = await desk.create(OWNER, stage="start", kinds=["press"], project_id=PID)
    meta = rules.stage_meta(doc.meta)
    assert [s.kind for s in meta.sources] == ["proposal"]
    assert "선로 배수로 막힘을 영상으로 판독하는 방법을 만든다" in llm.calls[0]
    assert "김영희" not in llm.calls[0]  # 제안자 칸은 읽지 않는다


async def test_start_without_documents_is_a_notice():
    desk, _ = make()
    with pytest.raises(rules.PromoInputError, match="연구계획서나 제안서"):
        await desk.create(OWNER, stage="start", kinds=["press"], project_id=PID)


async def test_interim_uses_interim_reports_and_interim_slides_only():
    llm = FakeLLM([INTERIM_ANSWER])
    desk, projects = make(llm)
    add(projects, "report", "연구완료 (중간) 보고서", {"values": REPORT_VALUES}, "bylaw_annex06")
    add(projects, "report", "2027 연구완료보고서", {"values": REPORT_VALUES}, "bylaw_annex06")
    with pytest.raises(rules.PromoInputError, match="중간 보고서로 고른"):
        await desk.create(OWNER, stage="interim", kinds=["news"], project_id=PID)
    add(
        projects,
        "slides",
        "중간보고회 발표자료",
        {
            "meeting": "interim",
            "slides": [
                {
                    "key": "results",
                    "title": "중간 결과",
                    "bullets": [
                        {"text": "시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다."}
                    ],
                }
            ],
        },
    )
    add(projects, "slides", "착수보고회", {"meeting": "kickoff", "slides": []})
    doc = await desk.create(OWNER, stage="interim", kinds=["news"], project_id=PID)
    meta = rules.stage_meta(doc.meta)
    assert [(s.kind, s.title) for s in meta.sources] == [("slides", "중간보고회 발표자료")]
    content = rules.read_content(doc.content)
    assert content.news.body == ["시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다."]
    assert content.dropped.by_reason == {"final_claim": 1, "number": 1}


async def test_interim_report_titled_interim_is_used():
    llm = FakeLLM([INTERIM_ANSWER])
    desk, projects = make(llm)
    add(projects, "report", "2027 중간보고서", {"values": REPORT_VALUES}, "bylaw_annex06")
    doc = await desk.create(OWNER, stage="interim", kinds=["news"], project_id=PID)
    assert [s.kind for s in rules.stage_meta(doc.meta).sources] == ["report"]
    assert "[보고서 · 5. 연구개발 결과]" in llm.calls[0]
    assert "홍길동" not in llm.calls[0]  # 책임자 칸은 읽지 않는다


async def test_final_from_a_completed_report_needs_confirm():
    llm = FakeLLM([INTERIM_ANSWER])
    desk, projects = make(llm)
    add(projects, "report", "연구완료보고서", {"values": REPORT_VALUES}, "bylaw_annex06")
    doc = await desk.create(OWNER, stage="final", kinds=["news"], project_id=PID)
    assert rules.stage_meta(doc.meta).basis == "project" and desk.needs_confirm(doc)
    with pytest.raises(PromoNotConfirmed):
        desk.render(doc)


async def test_picked_documents_must_be_candidates():
    desk, projects = make()
    plan = add(projects, "research_plan", "계획서", {"values": PLAN_VALUES}, "bylaw_annex03")
    with pytest.raises(rules.PromoInputError, match="목록에 있는 문서만"):
        await desk.create(
            OWNER, stage="start", kinds=["press"], project_id=PID, source_docs=["d-999999999999"]
        )
    doc = await desk.create(
        OWNER, stage="start", kinds=["press"], project_id=PID, source_docs=[plan.id]
    )
    assert rules.stage_meta(doc.meta).sources[0].doc_id == plan.id


async def test_stage_without_project_or_summary_with_stage_is_rejected():
    desk, _ = make()
    with pytest.raises(rules.PromoInputError, match="과제 폴더에서"):
        await desk.create(OWNER, stage="start", kinds=["press"])
    with pytest.raises(rules.PromoInputError, match="종료 단계에서만"):
        await desk.create(
            OWNER, stage="start", source_ref="alio:x", kinds=["press"], project_id=PID
        )


# ── 특허 출원 전 주의 ─────────────────────────────────────
@pytest.mark.parametrize(
    ("caution", "on"),
    [
        (CautionSources(patents=FakePatents(has_docs=True)), True),
        (CautionSources(outcomes=FakeOutcomes(chose=True)), True),
        (CautionSources(patents=FakePatents(has_docs=True, filed=True)), False),
        (
            CautionSources(patents=FakePatents(filed=True), outcomes=FakeOutcomes(chose=True)),
            False,
        ),
        (
            CautionSources(patents=FakePatents(boom=True)),
            True,
        ),  # 못 읽으면 주의 쪽(E1 과 같은 방향)
        (CautionSources(), False),  # 기능이 없으면 거짓
    ],
)
async def test_patent_caution_drops_method_details(caution, on):
    llm = FakeLLM([START_ANSWER])
    desk, projects = make(llm)
    add(projects, "research_plan", "지어낸 연구계획서", {"values": PLAN_VALUES}, "bylaw_annex03")
    doc = await desk.create(OWNER, stage="start", kinds=["press"], project_id=PID, caution=caution)
    prompt = llm.calls[0]
    body = rules.read_content(doc.content).press.body
    meta = rules.stage_meta(doc.meta)
    assert meta.caution is on
    if on:
        assert "LiDAR" not in prompt and "CNN" not in prompt and S.CAUTION_GUIDE in prompt
        assert all("점군" not in b for b in body)
        assert rules.read_content(doc.content).dropped.by_reason.get("method_detail") == 1
    else:
        assert "LiDAR" in prompt and S.CAUTION_GUIDE not in prompt
        assert not rules.read_content(doc.content).dropped.by_reason.get("method_detail")
    assert desk.caution_now(doc, caution) is on


async def test_caution_is_seen_again_now():
    desk, projects = make()
    add(projects, "research_plan", "계획서", {"values": PLAN_VALUES}, "bylaw_annex03")
    patents = FakePatents(has_docs=True)
    doc = await desk.create(
        OWNER,
        stage="start",
        kinds=["press"],
        project_id=PID,
        caution=CautionSources(patents=patents),
    )
    assert desk.caution_now(doc, CautionSources(patents=patents))
    assert desk.notice_now(doc, CautionSources(patents=patents)) == "caution"
    patents.filed = True  # 그 사이 출원 완료 표시를 했다 → 안내 한 줄
    assert not desk.caution_now(doc, CautionSources(patents=patents))
    assert desk.notice_now(doc, CautionSources(patents=patents)) == "filed_notice"
    assert patents.calls[-1] == (OWNER, PID)


# ── 공개 확인 ─────────────────────────────────────────────
async def test_confirm_then_redraft_clears_and_edit_keeps():
    renderer = FakePromoRenderer()
    desk, projects = make(FakeLLM([START_ANSWER, START_ANSWER]), renderer=renderer)
    add(projects, "research_plan", "계획서", {"values": PLAN_VALUES}, "bylaw_annex03")
    doc = await desk.create(OWNER, stage="start", kinds=["press"], project_id=PID)
    with pytest.raises(PromoNotConfirmed):
        desk.render(doc)
    saved = desk.confirm(OWNER, doc, ok=True)
    assert rules.confirmed_at(saved.doc.meta) == "2026-12-21T01:00:00+00:00"
    desk.render(saved.doc)
    assert renderer.calls[-1].lines[0] == "홍보 단계: 시작"
    edited = await desk.save_edit(
        OWNER, saved.doc, base_version=saved.doc.version, edits={"press": {"title": "고친 제목"}}
    )
    assert rules.confirmed_at(edited.doc.meta)  # 사람 편집은 확인 유지
    again = await desk.redraft(OWNER, edited.doc, base_version=edited.doc.version)
    assert rules.confirmed_at(again.doc.meta) is None  # 새 내용은 다시 확인
    with pytest.raises(PromoNotConfirmed):
        desk.render(again.doc)
    off = desk.confirm(OWNER, desk.confirm(OWNER, again.doc, ok=True).doc, ok=False)
    assert rules.confirmed_at(off.doc.meta) is None


async def test_human_edit_numbers_are_checked_against_the_plan():
    desk, projects = make()
    add(projects, "research_plan", "계획서", {"values": PLAN_VALUES}, "bylaw_annex03")
    doc = await desk.create(OWNER, stage="start", kinds=["press"], project_id=PID)
    ok = await desk.save_edit(
        OWNER, doc, base_version=1, edits={"press": {"body": ["정확도 90%를 목표로 한다."]}}
    )
    assert ok.doc.version == 2
    with pytest.raises(rules.PromoInputError, match="수치"):
        await desk.save_edit(
            OWNER, ok.doc, base_version=2, edits={"press": {"body": ["정확도 95%를 목표로 한다."]}}
        )


async def test_stage_options_default_and_candidates():
    desk, projects = make(proposals={"r-1": PROPOSAL_VALUES})
    add(projects, "report", "2027 중간보고서", {"values": REPORT_VALUES}, "bylaw_annex06")
    project = projects.get_project(OWNER, PID)
    opts = await desk.stage_options(
        OWNER, project, caution=CautionSources(outcomes=FakeOutcomes(chose=True))
    )
    assert opts["project_stage"] == "running" and opts["default_stage"] == "interim"
    rows = {r["stage"]: r for r in opts["stages"]}
    assert [s.kind for s in rows["start"]["sources"]] == ["proposal"]
    assert [s.kind for s in rows["interim"]["sources"]] == ["report"]
    assert rows["final"]["sources"] == [] and "완료 보고서로 고른" in rows["final"]["missing"]
    assert [rows[s]["patent"] for s in ("start", "interim", "final")] == [
        "caution",
        "caution",
        "none",
    ]
    filed = CautionSources(patents=FakePatents(filed=True))  # 특허 문서 없음 + 출원 완료 표시
    opts = await desk.stage_options(OWNER, project, caution=filed)
    assert [r["patent"] for r in opts["stages"]] == ["filed_notice"] * 3


# ── 보고서 중간·완료: 고른 값 → 제목 → 묻기 (소유자 지시) ─────────────
async def test_chosen_phase_wins_and_unknown_reports_are_asked_then_saved():
    llm = FakeLLM([INTERIM_ANSWER, INTERIM_ANSWER])
    desk, projects = make(llm)
    chosen = add(
        projects,
        "report",
        "연구완료 (중간) 보고서",
        {"values": REPORT_VALUES, "report_phase": "interim"},
        "bylaw_annex06",
    )
    unknown = add(
        projects, "report", "연구완료 (중간) 보고서", {"values": REPORT_VALUES}, "bylaw_annex06"
    )
    project = projects.get_project(OWNER, PID)
    opts = await desk.stage_options(OWNER, project)
    rows = {r["stage"]: r for r in opts["stages"]}
    assert [s.doc_id for s in rows["interim"]["sources"]] == [chosen.id]  # 고른 값 그대로
    assert [s.doc_id for s in rows["interim"]["ask"]] == [unknown.id]  # 모름 → 묻는다
    assert [s.doc_id for s in rows["final"]["ask"]] == [unknown.id]
    assert rows["final"]["sources"] == [] and rows["final"]["missing"] is None
    # 화면에서 '완료'를 고르면 그 문서에 남기고 종료 자료가 된다 — 다음에는 묻지 않는다
    doc = await desk.create(
        OWNER, stage="final", kinds=["news"], project_id=PID, report_phases={unknown.id: "final"}
    )
    assert projects.docs[unknown.id].content["report_phase"] == "final"
    assert projects.docs[unknown.id].content["values"] == REPORT_VALUES
    assert [s.doc_id for s in rules.stage_meta(doc.meta).sources] == [unknown.id]
    assert desk.unknown_reports(OWNER, PID) == []
    # 이미 정해진 보고서·모르는 id·모르는 값은 거절
    for phases in ({chosen.id: "final"}, {"d-999999999999": "final"}):
        with pytest.raises(rules.PromoInputError, match="목록에 있는 문서만"):
            await desk.create(
                OWNER, stage="interim", kinds=["news"], project_id=PID, report_phases=phases
            )


async def test_unknown_report_with_a_bad_phase_is_rejected():
    desk, projects = make()
    unknown = add(projects, "report", "보고서", {"values": REPORT_VALUES}, "bylaw_annex06")
    with pytest.raises(rules.PromoInputError, match="중간 보고서"):
        await desk.create(
            OWNER, stage="interim", kinds=["news"], project_id=PID, report_phases={unknown.id: "x"}
        )
    assert "report_phase" not in projects.docs[unknown.id].content


async def test_start_keeps_background_sentences_copied_from_the_plan():
    """계획서 원문에 그대로 있는 배경 문장("~하고 있다")은 남긴다 — 원문에 없는 배경 문장은
    버린다."""
    background = "사람이 영상을 하나씩 보는 점검은 시간이 오래 걸리고 있다."
    plan = {**PLAN_VALUES, "importance_technical": [background]}
    llm = FakeLLM(
        [
            answer(
                news={
                    "title": "착수",
                    "body": [
                        background,
                        "점검 인력이 부족하고 있다.",
                        "판독 정확도 90%를 목표로 한다.",
                    ],
                }
            )
        ]
    )
    desk, projects = make(llm)
    add(projects, "research_plan", "계획서", {"values": plan}, "bylaw_annex03")
    doc = await desk.create(OWNER, stage="start", kinds=["news"], project_id=PID)
    content = rules.read_content(doc.content)
    assert content.news.body == [background, "판독 정확도 90%를 목표로 한다."]
    assert content.dropped.by_reason == {"not_plan": 1}


# ── 검토 반영 ─────────────────────────────────────────────
async def test_outcomes_exception_is_also_on_the_caution_side():
    desk, projects = make()
    add(projects, "research_plan", "계획서", {"values": PLAN_VALUES}, "bylaw_annex03")
    caution = CautionSources(outcomes=FakeOutcomes(boom=True))
    assert caution.facts(OWNER, PID) == (False, False, True)
    assert CautionSources(patents=FakePatents(boom=True)).facts(OWNER, PID) == (True, False, False)
    assert CautionSources().facts(OWNER, PID) == (False, False, False)  # 기능이 없으면 거짓
    doc = await desk.create(OWNER, stage="start", kinds=["press"], project_id=PID, caution=caution)
    assert rules.stage_meta(doc.meta).caution


async def test_interim_with_caution_drops_plan_method_terms_in_report_sentences():
    report = {
        **REPORT_VALUES,
        "results": ["점군 정합으로 경계를 나누어 시험 구간 12곳에서 견주었다."],
    }
    body = [
        "점군 정합으로 경계를 나누어 시험 구간 12곳에서 견주었다.",
        "선로 배수로 막힘을 영상으로 자동 판독한다.",
    ]
    llm = FakeLLM([answer(news={"title": "중간 소개", "body": body})] * 2)
    desk, projects = make(llm)
    add(projects, "research_plan", "계획서", {"values": PLAN_VALUES}, "bylaw_annex03")
    add(projects, "report", "중간", {"values": report, "report_phase": "interim"}, "bylaw_annex06")
    on = CautionSources(patents=FakePatents(has_docs=True))
    doc = await desk.create(OWNER, stage="interim", kinds=["news"], project_id=PID, caution=on)
    content = rules.read_content(doc.content)
    assert content.news.body == ["선로 배수로 막힘을 영상으로 자동 판독한다."]
    assert content.dropped.by_reason.get("method_detail") == 1
    assert "LiDAR" in rules.stage_meta(doc.meta).method_terms  # 계획서 방법 칸 낱말도 남겨 둔다
    # 주의가 아니면 남는다(낱말은 그래도 저장 — 나중에 주의가 걸리면 편집 경고)
    doc2 = await desk.create(OWNER, stage="interim", kinds=["news"], project_id=PID)
    assert len(rules.read_content(doc2.content).news.body) == 2
    # 주의가 아니면 계획서·제안서는 읽지 않는다 — 보고서 자체의 방법 칸 낱말만
    assert "CNN" in rules.stage_meta(doc.meta).method_terms  # 계획서 차별화 칸에만 있는 낱말
    assert "CNN" not in rules.stage_meta(doc2.meta).method_terms


async def test_empty_reports_are_listed_and_not_used():
    desk, projects = make()
    empty = add(projects, "report", "중간 보고서", {"report_phase": "interim"}, "bylaw_annex06")
    project = projects.get_project(OWNER, PID)
    opts = await desk.stage_options(OWNER, project)
    rows = {r["stage"]: r for r in opts["stages"]}
    assert [s.doc_id for s in rows["interim"]["empty"]] == [empty.id]
    assert rows["interim"]["sources"] == [] and rows["start"]["empty"] == []
    assert S.EMPTY_REPORT == "내용이 없어 홍보문 자료로 쓰이지 않습니다"
