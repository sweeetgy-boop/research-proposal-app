"""예상 성과 추천 유스케이스 (ADR 0097) — 가짜 검색·가짜 AI 로 전 과정, AI 실패(추천 없음 + 사유),
공용 계정 internal 제외, 검색이 요청 때만, 제안서·연구계획서 출처, 고르기·연구계획서에 넣기.
자료는 모두 지어낸 것이다."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from rra.adapters import system
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.outcomes import (
    NotAPlan,
    OutcomeDesk,
    PlanConflict,
    ProjectMismatch,
)
from rra.application.usecases.proposal_values import ProposalNotReady
from rra.composition import build_forms
from rra.domain.models import Chunk, Document, Principal, ProposalRequest
from rra.domain.models.live_search import LiveKeywords, LiveSearchSummary, LiveSourceResult
from rra.domain.models.outcomes import NO_SIMILAR, OutcomesSettings
from rra.domain.models.proposal_values import ParsedProposal
from rra.domain.rules import outcomes as rules
from rra.domain.rules.relevance import RelevanceFloor
from tests.fakes import FakeLLM, InMemoryRepository

FORMS = build_forms()
OWNER = "staff-0123456789ab"
GUEST_OWNER = "guest-visitor"
NOW = "2026-12-21T00:30:00+00:00"
IDEA = ProposalRequest(
    current_state="선로 배수로가 낙엽으로 자주 막힌다",
    root_cause="배수로 점검 주기가 길다",
    limitation="순회 점검으로만 막힘을 찾는다",
    goal="배수로 막힘을 영상으로 조기에 감지한다",
    title_hint="선로 배수 막힘 영상 감지",
)


def _doc(doc_id, doc_type="paper", **kw) -> Document:
    return Document(doc_id=doc_id, source=doc_id.split(":", 1)[0], doc_type=doc_type, **kw)


DOCS = [
    _doc("kipris_kr:1020990000001", "patent", title="배수 상태 감지 장치"),
    _doc("scienceon:a1", title="배수로 영상 분석 연구", url="https://example.org/a1"),
    _doc("alio:own1", "paper", title="사내 배수 영상 논문", visibility="internal"),
    _doc("ntis:p1", "rnd_project", title="배수 감지 국가 과제"),
]
CHUNKS = [
    Chunk(
        chunk_id=f"{d.doc_id}#0",
        doc_id=d.doc_id,
        ordinal=0,
        text=f"{d.title} 요약",
        **({"visibility": "internal"} if d.visibility == "internal" else {}),
    )
    for d in DOCS
]


def answer(patent=(), paper=()) -> str:
    return json.dumps({"patent": list(patent), "paper": list(paper)}, ensure_ascii=False)


GOOD = answer(
    patent=[
        {
            "title": "선로 배수 막힘 영상 감지 장치",
            "basis": ["title_hint", "goal"],
            "similar": ["D1"],
            "difference": "센서로 감지하는 기존 건과 달리 영상으로 막힘을 감지한다.",
        },
        {"title": "배수 상태 감지 장치", "basis": ["goal"], "similar": []},  # 같은 내용 — 버린다
    ],
    paper=[
        {
            "title": "배수로 막힘 조기 감지를 위한 영상 학습 연구",
            "basis": ["goal"],
            "similar": ["D2"],
            "difference": "배수로 영상 분석에서 나아가 막힘을 조기에 감지한다.",
        },
        {"title": "배수로 점검 주기 분석", "basis": ["root_cause"], "similar": []},
        {
            "title": "배수 감지 정확도 95% 달성 연구",
            "basis": ["goal"],
            "similar": [],
        },  # 지어낸 수치
    ],
)


# 연구계획서에서 받을 때 — 근거 key 는 별지 제3호 항목
GOOD_PLAN = (
    GOOD.replace('"title_hint"', '"project_title"')
    .replace('"goal"', '"project_title"')
    .replace('"root_cause"', '"effect_technical"')
)


@dataclass
class FakeLive:
    enabled: bool = True
    calls: list[tuple[str, Any]] = field(default_factory=list)

    async def prepare(self, owner, req):
        self.calls.append((owner, req))
        return LiveSearchSummary(
            status="done",
            keywords=LiveKeywords(ko=["배수 막힘"], en=["drain clogging"], origin="argon"),
            sources=[LiveSourceResult(source="kipris_kr", status="ok", count=2)],
        )


@dataclass
class Doc:
    id: str
    user: str
    kind: str
    title: str
    project_id: str | None
    content: dict
    version: int = 1
    created_at: str = NOW
    updated_at: str = NOW


@dataclass
class Saved:
    doc: Doc
    saved: bool


@dataclass
class Project:
    id: str


class FakeProjects:
    def __init__(self):
        self.docs: dict[str, Doc] = {}
        self.run_project = Project("p-run")

    def create_doc(self, user, *, kind, title="", project_id=None, content=None, **_):
        doc = Doc(f"d-{len(self.docs):012d}", user, kind, title, project_id, dict(content or {}))
        self.docs[doc.id] = doc
        return doc

    def save_doc(self, user, doc_id, *, base_version, content, **_):
        doc = self.docs[doc_id]
        assert base_version == doc.version
        doc.content, doc.version = dict(content), doc.version + 1
        return Saved(doc, True)

    def list_docs(self, user, *, kind=None, project_id=None):
        return [d for d in self.docs.values() if d.user == user and d.kind == kind]

    def ensure_project_for_run(self, user, run_id):
        return self.run_project

    def get_project(self, user, project_id):
        return Project(project_id)


class FakeProposalValues:
    def __init__(self, values=None, ready=True):
        self.values = values or {}
        self.ready = ready
        self.calls = 0

    async def __call__(self, user, run_id):
        self.calls += 1
        if not self.ready:
            raise ProposalNotReady(run_id)
        return ParsedProposal(origin="run", values=self.values, title="", run_id=run_id)

    async def request(self, user, run_id):
        return IDEA


def make(llm=None, *, live=None, repo=None, remote_internal=True, values=None, ready=True):
    if repo is None:
        repo = InMemoryRepository()
        repo.seed(DOCS, CHUNKS)
    scopes: list[Principal] = []
    projects = FakeProjects()
    desk = OutcomeDesk(
        settings=OutcomesSettings(),
        projects=projects,
        proposal_values=FakeProposalValues(values, ready),
        proposal_spec=FORMS[rules.PROPOSAL_FORM],
        plan_spec=FORMS[rules.PLAN_FORM],
        ask=ArgonFirst(None, llm if llm is not None else FakeLLM([GOOD])),
        system="시스템",
        repository=lambda who: (scopes.append(who), repo)[1],
        live_search=live if live is not None else FakeLive(),
        floor=RelevanceFloor(min_per_source=0),
        clock=lambda: NOW,
        remote_internal=remote_internal,
        today=system.today,
    )
    desk.scopes = scopes
    return desk, projects


async def test_full_flow_from_idea_saves_checked_candidates():
    llm = FakeLLM([GOOD])
    live = FakeLive()
    desk, projects = make(llm, live=live)
    doc = await desk.suggest(OWNER, idea=IDEA, project_id="p-1")
    assert doc.kind == "expected_outcomes" and doc.project_id == "p-1"
    assert doc.title == "예상 성과(안) — 선로 배수 막힘 영상 감지"
    c = rules.read_content(doc.content)
    assert [(x.id, x.title) for x in c.candidates] == [
        ("patent-1", "선로 배수 막힘 영상 감지 장치"),
        ("paper-1", "배수로 막힘 조기 감지를 위한 영상 학습 연구"),
        ("paper-2", "배수로 점검 주기 분석"),
    ]
    first = c.candidates[0]
    assert first.basis_titles == ["가제", "해결 목표"]
    assert [s.title for s in first.similar] == ["배수 상태 감지 장치"]
    assert c.candidates[2].difference == NO_SIMILAR
    assert c.dropped == {"same_existing": 1, "invented": 1}
    assert c.search.found == {"patent": 1, "paper": 2}  # 사번 계정에는 internal 사내 논문도
    assert c.search.live_status == "done" and "배수 막힘" in c.search.queries
    assert c.source.origin == "idea" and c.ai.ok
    # 실시간 검색은 ② 입력 그대로, 소유자 기준
    assert live.calls == [(OWNER, IDEA)]
    assert [p.kind for p in desk.scopes] == ["staff"]
    # 프롬프트: 근거 항목·기존 건 표식, 내부 문서 번호 없음
    prompt = llm.calls[0]
    assert '<item key="goal"' in prompt and '<doc id="D1" branch="patent"' in prompt
    assert "kipris_kr:1020990000001" not in prompt


async def test_internal_material_for_staff_and_not_for_guest():
    desk, _ = make(FakeLLM([answer()]))
    doc = await desk.suggest(OWNER, idea=IDEA)
    assert rules.read_content(doc.content).search.found == {"patent": 1, "paper": 2}
    llm = FakeLLM([answer()])
    desk, _ = make(llm)
    doc = await desk.suggest(GUEST_OWNER, idea=IDEA)
    # 공용 계정 소유 문서 — 저장소도 공용 계정 범위, 고르는 단계에서도 internal 제외
    assert [p.kind for p in desk.scopes] == ["guest"]
    assert rules.read_content(doc.content).search.found == {"patent": 1, "paper": 1}
    assert "사내 배수 영상 논문" not in llm.calls[0]


async def test_ai_failure_is_not_an_empty_success():
    desk, _ = make(FakeLLM([], fail_at={0}))
    doc = await desk.suggest(OWNER, idea=IDEA)
    c = rules.read_content(doc.content)
    assert c.candidates == [] and not c.ai.ok and c.ai.reason == "error"
    assert "만들지 못했습니다" in rules.ai_failed_notice("응답 없음")


async def test_all_filtered_is_no_recommendation_not_failure():
    bad = answer(patent=[{"title": "배수 상태 감지 장치", "basis": ["goal"], "similar": []}])
    desk, _ = make(FakeLLM([bad]))
    doc = await desk.suggest(OWNER, idea=IDEA)
    c = rules.read_content(doc.content)
    assert c.candidates == [] and c.ai.ok and c.dropped == {"same_existing": 1}
    assert rules.branch_notice(c.candidates, "patent") == "추천할 예상 성과가 없습니다(근거 부족)"


async def test_search_happens_only_on_request():
    live = FakeLive()
    calls = []

    class CountingRepo(InMemoryRepository):
        async def hybrid_search(self, *a, **kw):
            calls.append("search")
            return await super().hybrid_search(*a, **kw)

    repo = CountingRepo()
    repo.seed(DOCS, CHUNKS)
    desk, _ = make(FakeLLM([GOOD]), live=live, repo=repo)
    assert live.calls == [] and calls == []  # 조립만으로는 부르지 않는다
    doc = await desk.suggest(OWNER, idea=IDEA)
    assert len(live.calls) == 1 and calls
    n = len(calls)
    saved = desk.save_choices(OWNER, doc, base_version=doc.version, chosen=["patent-1"])
    assert rules.read_content(saved.doc.content).chosen == ["patent-1"]
    assert len(live.calls) == 1 and len(calls) == n  # 고르기는 검색하지 않는다


async def test_live_off_or_failing_still_uses_stored_material():
    class Broken(FakeLive):
        async def prepare(self, owner, req):
            raise RuntimeError("down")

    for live in (FakeLive(enabled=False), Broken()):
        desk, _ = make(FakeLLM([GOOD]), live=live)
        doc = await desk.suggest(OWNER, idea=IDEA)
        c = rules.read_content(doc.content)
        assert c.search.live_status == "off" and c.candidates


async def test_remote_prompt_hides_internal_when_policy_says_so():
    llm = FakeLLM([answer()])
    desk, _ = make(llm, remote_internal=False)
    await desk.suggest(OWNER, idea=IDEA)
    assert "사내 배수 영상 논문" not in llm.calls[0]


async def test_from_run_attaches_to_its_project_and_needs_a_draft():
    values = {
        "title": "선로 배수 막힘 영상 감지",
        "objective": ["배수로 막힘을 영상으로 조기에 감지한다"],
    }
    desk, projects = make(FakeLLM([answer()]), values=values)
    doc = await desk.suggest(OWNER, run_id="r-1")
    c = rules.read_content(doc.content)
    assert doc.project_id == "p-run" and c.source.origin == "run" and c.source.run_id == "r-1"
    assert [b.key for b in c.basis] == ["title", "objective"]
    with pytest.raises(ProjectMismatch):
        await desk.suggest(OWNER, run_id="r-1", project_id="p-other")
    desk, _ = make(values=values, ready=False)
    with pytest.raises(ProposalNotReady):
        await desk.suggest(OWNER, run_id="r-1")
    desk, _ = make(values={"proposer_name": "가상 이름"})
    with pytest.raises(rules.OutcomesInputError):
        await desk.suggest(OWNER, run_id="r-1")


def plan_doc(projects, values=None, kind="research_plan", project_id="p-1"):
    return projects.create_doc(
        OWNER,
        kind=kind,
        title="계획서",
        project_id=project_id,
        content={
            "values": values
            or {"project_title": "선로 배수 막힘 영상 감지", "effect_technical": ["기존 효과"]},
            "plan": {"notices": []},
        },
    )


async def test_from_plan_and_apply_only_chosen_through_the_guard():
    desk, projects = make(FakeLLM([GOOD_PLAN]))
    plan = plan_doc(projects)
    doc = await desk.suggest(OWNER, plan_doc=plan)
    c = rules.read_content(doc.content)
    assert c.source.origin == "plan" and doc.project_id == "p-1"
    ids = [x.id for x in c.candidates]
    assert ids  # 계획서 과제명만으로도 후보가 남는다
    with pytest.raises(rules.OutcomesInputError):  # 고르기 전에는 넣을 것이 없다
        desk.apply(OWNER, doc, plan, base_version=plan.version, guard=lambda x: x)
    doc = desk.save_choices(OWNER, doc, base_version=doc.version, chosen=ids[:1]).doc
    seen: list[dict] = []

    def guard(content):
        seen.append(content)
        return {**content, "values": {**content["values"], "seal": ""}}

    with pytest.raises(PlanConflict):
        desk.apply(OWNER, doc, plan, base_version=plan.version + 1, guard=guard)
    result = desk.apply(OWNER, doc, plan, base_version=plan.version, guard=guard)
    assert len(seen) == 1 and result.added == 2
    values = result.plan.doc.content["values"]
    chosen = c.candidates[0]
    assert values["effect_technical"] == [
        "기존 효과",
        f"예상 성과(안): {'특허' if chosen.branch == 'patent' else '논문'} 「{chosen.title}」",
    ]
    assert len(values["dissemination"]) == 1 and values["seal"] == ""  # guard 결과로 저장
    others = [x.title for x in c.candidates[1:]]
    assert not any(t in " ".join(values["effect_technical"]) for t in others)
    rec = rules.read_content(result.outcomes.content).applied
    assert rec[-1].plan_doc_id == plan.id and rec[-1].ids == ids[:1]
    with pytest.raises(NotAPlan):
        other = plan_doc(projects, kind="trend_report")
        desk.apply(OWNER, result.outcomes, other, base_version=other.version, guard=guard)


async def test_guard_rejection_stops_the_save():
    desk, projects = make(FakeLLM([GOOD_PLAN]))
    plan = plan_doc(projects)
    doc = await desk.suggest(OWNER, plan_doc=plan)
    doc = desk.save_choices(OWNER, doc, base_version=doc.version, chosen=["patent-1"]).doc

    class Refused(Exception):
        pass

    def guard(content):
        raise Refused("규칙 거절")

    with pytest.raises(Refused):
        desk.apply(OWNER, doc, plan, base_version=plan.version, guard=guard)
    assert plan.version == 1 and plan.content["values"]["effect_technical"] == ["기존 효과"]


async def test_one_source_only():
    desk, projects = make()
    with pytest.raises(rules.OutcomesInputError):
        await desk.suggest(OWNER)
    with pytest.raises(rules.OutcomesInputError):
        await desk.suggest(OWNER, run_id="r-1", idea=IDEA)
