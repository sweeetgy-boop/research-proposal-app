"""연구계획서 이어 쓰기·평가 기준 자가 점검 흐름 (ADR 0095) — 가짜 어댑터만. 자료는 지어냈다."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from rra.adapters.fake.plans import FakePlansLLM
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.plans import NotAPlan, PlanDesk
from rra.config_loader import forms_config
from rra.domain.models import OverlapAlert
from rra.domain.models.project import WorkDoc
from rra.domain.models.proposal_values import ParsedProposal
from rra.domain.models.request import ProposalRequest
from rra.domain.rules import forms as form_rules
from rra.settings import Settings

ROOT = Path(__file__).parents[2] / "config"
FORMS = forms_config(Settings(_env_file=None, config_dir=ROOT))
PROPOSAL = {
    "title": "시험 배수로 점검 자동화 연구",
    "tech_importance": ["배수로 막힘을 사람이 눈으로 확인해 점검 주기가 길다."],
    "objective": ["막힘 감지 정확도 90% 이상 달성", "현장 점검 절차를 바꾼다"],
    "method": ["영상 판독 모형을 만들고 시험 구간에서 검증한다."],
    "expected_management": ["점검 인력 운용을 효율화한다."],
    "expected_technology": ["영상 판독 기술을 시설 점검에 넓힌다."],
    "expected_standing": ["시설 점검 사례를 알린다."],
    "utilization": ["점검 절차서에 반영한다."],
    "department": "시험시설처",
}
REQUEST = ProposalRequest(
    current_state="배수로 막힘을 눈으로 점검한다",
    root_cause="점검 수단이 없다",
    limitation="점검 주기가 길다",
    goal="자동 감지",
    title_hint="시험 배수로 점검 자동화 연구",
    acknowledged=True,
)


class Values:
    def __init__(self):
        self.values = form_rules.normalize(FORMS["bylaw_annex02"], PROPOSAL)

    async def __call__(self, user, run_id):
        return ParsedProposal(
            origin="run", values=self.values, title=PROPOSAL["title"], run_id=run_id, version=2
        )

    async def request(self, user, run_id):
        return REQUEST


class Projects:
    def __init__(self, start=date(2027, 1, 1), due=date(2028, 12, 31)):
        self.project = SimpleNamespace(id="p-test", started_on=start, due_on=due)
        self.docs: list[WorkDoc] = []

    def ensure_project_for_run(self, user, run_id):
        return self.project

    def get_project(self, user, project_id):
        return self.project

    def create_doc(self, user, *, kind, title, project_id, form_id, content):
        doc = WorkDoc(
            id=f"d-{len(self.docs) + 1:012d}",
            user=user,
            kind=kind,
            title=title,
            project_id=project_id,
            form_id=form_id,
            content=content,
        )
        self.docs.append(doc)
        return doc

    def list_docs(self, user):
        return self.docs


class Scripted:
    def __init__(self, answer):
        self.answer = answer

    async def complete(self, prompt, *, system="", max_tokens=None, json_mode=False):
        return self.answer if isinstance(self.answer, str) else json.dumps(self.answer)


def alert(doc_id, title, *, blocking=False):
    return OverlapAlert(doc_id=doc_id, title=title, tier="own", similarity=0.8, blocking=blocking)


def desk(llm, *, overlap=None, projects=None):
    async def found(req, principal):
        return [alert("own:a", "가 과제", blocking=True), alert("own:b", "나 과제")]

    return PlanDesk(
        projects=projects or Projects(),
        proposal_values=Values(),
        overlap=found if overlap is None else overlap,
        ask=ArgonFirst(None, llm),
        system="계획서",
        eval_system="점검",
        plan_spec=FORMS["bylaw_annex03"],
        proposal_spec=FORMS["bylaw_annex02"],
        eval_spec=FORMS["standard_annex04"],
    )


WHO = SimpleNamespace(kind="staff", is_admin=False)


async def test_fake_ai_plan_two_years_numbers_only_from_proposal():
    d = desk(FakePlansLLM())
    doc = await d.from_proposal("u1", "r-1", WHO)
    v = doc.content["values"]
    assert [r["year"] for r in v["yearly_goals"]] == ["1차년도", "2차년도"]
    assert v["yearly_goals"][0]["goal"] == "막힘 감지 정확도 90% 이상 달성"
    assert "goal" not in v["yearly_goals"][1]  # 수치 없는 목표 → 빈칸
    hints = doc.content["plan"]["goal_hints"]
    assert [h["year"] for h in hints] == ["2차년도"] and hints[0]["draft"]
    assert v["prior_research"][0]["content"].startswith("가 과제")
    assert "가 과제" in v["overlap_reason"]
    assert v["overlap_status"] == []
    assert doc.content["budget_ctx"]["project_months"] == 12  # 1차년도(2027-01~12) 기준
    assert doc.content["budget_ctx"]["year_note"] == "1차년도(2027년) 기준"
    assert doc.content["budget_ctx"]["single_year"] is False
    assert "importance_economic" in doc.content["plan"]["drafted"]
    assert "final_goal" in doc.content["plan"]["carried"]


async def test_invented_numbers_are_dropped_and_counted():
    answer = {
        "items": {
            "importance_economic": [
                {"text": "연간 30억원 절감 효과가 있다.", "basis": ["expected_management"]}
            ]
        },
        "yearly_goals": [
            {"goal": {"text": "정확도 99% 달성", "basis": ["objective"]}},
            {"goal": {"text": "정확도 90% 이상", "basis": ["objective"]}},
        ],
    }
    doc = await desk(Scripted(answer)).from_proposal("u1", "r-1", WHO)
    v = doc.content["values"]
    assert v["importance_economic"] == []
    assert "goal" not in v["yearly_goals"][0] and v["yearly_goals"][1]["goal"] == "정확도 90% 이상"
    assert "99" not in json.dumps(doc.content, ensure_ascii=False)
    assert doc.content["plan"]["ai"]["dropped"] == 2


async def test_ai_failure_keeps_carried_items_and_blank_goals_with_hints():
    doc = await desk(Scripted("형식이 아닌 답")).from_proposal("u1", "r-1", WHO)
    v = doc.content["values"]
    assert v["final_goal"] == PROPOSAL["objective"]
    assert all("goal" not in r for r in v["yearly_goals"])
    assert len(doc.content["plan"]["goal_hints"]) == 2
    assert doc.content["plan"]["ai"]["status"] == "failed"


async def test_overlap_failure_leaves_prior_table_blank():
    async def broken(req, principal):
        raise RuntimeError("검색 실패")

    doc = await desk(FakePlansLLM(), overlap=broken).from_proposal("u1", "r-1", WHO)
    assert doc.content["values"]["prior_research"] == []
    assert any("유사과제 검색을 하지 못했습니다" in n for n in doc.content["plan"]["notices"])


async def test_months_hint_when_dates_are_not_whole_months():
    projects = Projects(start=date(2027, 3, 2), due=date(2027, 12, 31))
    doc = await desk(FakePlansLLM(), projects=projects).from_proposal("u1", "r-1", WHO)
    assert doc.content["budget_ctx"]["project_months"] is None
    assert any("달 단위" in n for n in doc.content["plan"]["notices"])


async def test_self_eval_scores_and_failure():
    d = desk(FakePlansLLM())
    plan = await d.from_proposal("u1", "r-1", WHO)
    ev = await d.self_eval("u1", plan, WHO)
    rows = ev.content["eval"]["rows"]
    assert len(rows) == 10
    assert all(r["score"] is None or 1 <= r["score"] <= 10 for r in rows)
    assert ev.content["values"]["total_score"] == ""
    failed = await desk(Scripted("{}")).self_eval("u1", plan, WHO)
    assert all(r["score"] is None for r in failed.content["eval"]["rows"])
    with pytest.raises(NotAPlan):
        await d.self_eval("u1", ev, WHO)


async def test_out_of_range_scores_are_blank():
    answer = {
        "items": {
            "title": {"score": 12, "reason": "과제명이 있다.", "basis": ["project_title"]},
            "effect": {"score": 8, "reason": "효과가 적혀 있다.", "basis": ["effect_technical"]},
        }
    }
    d = desk(FakePlansLLM())
    plan = await d.from_proposal("u1", "r-1", WHO)
    ev = await desk(Scripted(answer)).self_eval("u1", plan, WHO)
    by = {r["key"]: r for r in ev.content["eval"]["rows"]}
    assert by["title"]["score"] is None and by["effect"]["score"] == 8


async def test_period_cell_is_filled_from_project_dates():
    """6. 연구추진계획 — 연구기간 칸: 과제 날짜가 있으면 앱이 채운다. 그 칸만으로는 자가 점검
    '연구추진 계획' 점수 대상이 아니다(날짜 범위로는 추진계획이 적정한지 볼 수 없다 — 메인 결정)."""
    d = desk(FakePlansLLM())
    doc = await d.from_proposal("u1", "r-1", WHO)
    assert doc.content["values"]["period"] == "2027.01.01 ~ 2028.12.31"
    assert doc.content["plan"]["from_project"] == ["period"]
    assert doc.content["values"]["schedule"] == [] and doc.content["values"]["progress"] == []
    ev = await d.self_eval("u1", doc, WHO)
    row = next(r for r in ev.content["eval"]["rows"] if r["key"] == "plan")
    assert row["empty"] is True and row["score"] is None
    assert any("비어 있어" in a and "연구기간" not in a for a in row["advice"])


async def test_plan_item_is_scored_once_schedule_is_written():
    """추진일정이 차 있으면 점수 대상 — 연구기간은 근거로 가리킬 수 있다."""
    d = desk(FakePlansLLM())
    doc = await d.from_proposal("u1", "r-1", WHO)
    values = {**doc.content["values"], "schedule": [{"content": "자료 수집", "weight": "30"}]}
    doc = doc.model_copy(update={"content": {**doc.content, "values": values}})
    ev = await d.self_eval("u1", doc, WHO)
    row = next(r for r in ev.content["eval"]["rows"] if r["key"] == "plan")
    assert row["empty"] is False and row["score"] is not None
    assert set(row["basis"]) <= {"period", "schedule", "progress"}


async def test_period_cell_stays_blank_without_dates():
    projects = Projects(start=None, due=None)
    d = desk(FakePlansLLM(), projects=projects)
    doc = await d.from_proposal("u1", "r-1", WHO)
    assert doc.content["values"]["period"] == ""
    assert doc.content["plan"]["from_project"] == []
    ev = await d.self_eval("u1", doc, WHO)
    row = next(r for r in ev.content["eval"]["rows"] if r["key"] == "plan")
    assert row["empty"] is True and row["score"] is None
    assert any("비어 있어" in a for a in row["advice"])
