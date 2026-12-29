"""특허 문서 3종 유스케이스 (ADR 0104) — 가짜 검색·가짜 AI.

선행 특허 표 = 검색 결과 그대로(발명자 이름 없음), 지어낸 수치·효과 문장은 버림, AI 실패 경로(표는
남고
서술은 빈칸 + 사유), 검색은 조사서 요청 때만, 공용 계정 internal 제외, 외부 전송 범위(internal 은
외부
프롬프트에 없음), 신고서 발명자·기여도 빈칸, 명세서 자동 점검·잇기. 자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from rra.adapters import system
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.patents import NotAPlan, PatentDesk, ProjectMismatch, WrongStep
from rra.application.usecases.proposal_values import ProposalNotReady
from rra.composition import build_forms
from rra.domain.models import Chunk, Document
from rra.domain.models.live_search import LiveKeywords, LiveSearchSummary, LiveSourceResult
from rra.domain.models.patents import REVIEW_BANNER, PatentsSettings
from rra.domain.models.proposal_values import ParsedProposal
from rra.domain.models.request import ProposalRequest
from rra.domain.rules import patents as rules
from rra.domain.rules.relevance import RelevanceFloor
from tests.fakes import FakeLLM, InMemoryRepository

FORMS = build_forms()
OWNER = "staff-0123456789ab"
GUEST_OWNER = "guest-visitor"
NOW = "2026-12-21T00:30:00+00:00"
VALUES = {
    "title": "선로 배수 막힘 영상 감지",
    "objective": ["배수로 막힘을 영상으로 조기에 감지한다."],
    "method": ["카메라 영상을 분석해 막힘 정도를 판단한다."],
    "expected_technology": ["배수로 점검 시간을 줄이고 침수 피해를 예방한다."],
}
IDEA = ProposalRequest(
    current_state="선로 배수로가 낙엽으로 자주 막힌다",
    root_cause="배수로 점검 주기가 길다",
    limitation="순회 점검으로만 막힘을 찾는다",
    goal="배수로 막힘을 영상으로 조기에 감지한다",
    title_hint="선로 배수 막힘 영상 감지",
)


def _doc(doc_id, doc_type="patent", **kw) -> Document:
    return Document(doc_id=doc_id, source=doc_id.split(":", 1)[0], doc_type=doc_type, **kw)


DOCS = [
    _doc(
        "kipris_kr:1020990000001",
        title="배수 상태 감지 장치",
        abstract="배수로의 수위를 센서로 감지하는 장치에 관한 것이다.",
        application_no="1020990000001",
        raw={"applicants": ["가상기술 주식회사"], "inventors": ["가상 발명자"]},
    ),
    _doc("scienceon:a1", "paper", title="배수로 영상 분석 연구"),
    _doc("kipris_kr:1020990000002", title="사내 배수 감지 특허", visibility="internal"),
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

PRIOR = json.dumps(
    {
        "summary": [
            "조사 대상 기술은 선로 배수 막힘 영상 감지이다.",
            "이 기술은 감지 정확도를 37% 높인다.",  # 지어낸 수치 — 버린다
        ],
        "comparisons": [
            {
                "patent": "D1",
                "common": "두 기술 모두 배수 상태를 감지한다.",
                "difference": "과제는 센서 대신 카메라 영상을 분석한다.",
            },
            {"patent": "D7", "difference": "검색 집합 밖."},
        ],
    },
    ensure_ascii=False,
)
DISCLOSURE = json.dumps(
    {
        "items": {
            "invention_title": "선로 배수 막힘 영상 감지 장치",
            "tech_field": ["본 발명은 선로 배수 막힘 영상 감지에 관한 것이다."],
            "background": ["배수로의 수위를 센서로 감지하는 장치가 있다."],
            "problem": ["배수로 막힘을 영상으로 조기에 감지한다."],
            "solution": ["카메라 영상을 분석해 막힘 정도를 판단한다."],
            "effects": [
                "배수로 점검 시간을 줄인다.",
                "현장 시험 결과 침수가 90% 줄었다.",  # 지어낸 시험 결과·수치 — 버린다
                "운전자의 피로를 덜어 준다.",  # 과제 글에 근거가 없는 효과 — 버린다
            ],
            "embodiment": [
                "카메라가 배수로를 촬영하고 분석부가 막힘 정도를 판단해 표시부에 보인다."
            ],
            "inventors": "가상 발명자",
        }
    },
    ensure_ascii=False,
)
SPEC = json.dumps(
    {
        "sections": {
            "tech_field": ["본 발명은 선로 배수 막힘 영상 감지에 관한 것이다."],
            "solution": ["감지 장치(100)는 카메라(110)와 분석부(120)를 포함한다."],
            "effects": ["배수로 점검 시간을 줄인다."],
            "drawings": ["도 1은 감지 장치(100)의 구성도이다."],
            "embodiment": [
                "카메라(110)는 배수로를 촬영한다.",
                "판단부(120)는 카메라(110)의 영상으로 막힘 정도를 판단한다.",
            ],
        },
        "reference_signs": [
            {"sign": "100", "name": "감지 장치"},
            {"sign": "110", "name": "카메라"},
            {"sign": "120", "name": "분석부"},
            {"sign": "130", "name": "표시부"},
        ],
        "claims": [
            {
                "n": 1,
                "kind": "independent",
                "text": "배수로를 촬영하는 카메라(110); 및 상기 카메라의 영상으로 막힘 정도를 "
                "판단하는 "
                "분석부(120)를 포함하는 감지 장치.",
            },
            {
                "n": 2,
                "kind": "dependent",
                "refers": 1,
                "text": "상기 경보부는 막힘을 알리는 감지 장치.",
            },
        ],
    },
    ensure_ascii=False,
)


@dataclass
class FakeLive:
    enabled: bool = True
    calls: list[tuple[str, Any]] = field(default_factory=list)

    async def prepare(self, owner, req):
        self.calls.append((owner, req))
        return LiveSearchSummary(
            status="done",
            keywords=LiveKeywords(ko=["배수 막힘 감지"], en=["drain clogging"], origin="argon"),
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
class Project:
    id: str


class FakeProjects:
    def __init__(self):
        self.docs: dict[str, Doc] = {}

    def create_doc(self, user, *, kind, title="", project_id=None, content=None, **_):
        doc = Doc(f"d-{len(self.docs):012d}", user, kind, title, project_id, dict(content or {}))
        self.docs[doc.id] = doc
        return doc

    def list_docs(self, user, *, kind=None, project_id=None):
        return [
            d
            for d in self.docs.values()
            if d.user == user
            and d.kind == kind
            and (project_id is None or d.project_id == project_id)
        ]

    def ensure_project_for_run(self, user, run_id):
        return Project("p-run")

    def get_project(self, user, project_id):
        return Project(project_id)


class FakeProposalValues:
    def __init__(self, values=None, ready=True):
        self.values = VALUES if values is None else values
        self.ready = ready

    async def __call__(self, user, run_id):
        if not self.ready:
            raise ProposalNotReady(run_id)
        return ParsedProposal(origin="run", values=self.values, title="", run_id=run_id)

    async def request(self, user, run_id):
        return IDEA


def make(responses=None, *, llm=None, live=None, remote_internal=True, values=None, ready=True):
    repo = InMemoryRepository()
    repo.seed(DOCS, CHUNKS)
    scopes: list[Any] = []
    projects = FakeProjects()
    llm = llm if llm is not None else FakeLLM(list(responses or [PRIOR, DISCLOSURE, SPEC]))
    desk = PatentDesk(
        settings=PatentsSettings(),
        projects=projects,
        proposal_values=FakeProposalValues(values, ready),
        proposal_spec=FORMS[rules.PROPOSAL_FORM],
        plan_spec=FORMS[rules.PLAN_FORM],
        ask=ArgonFirst(None, llm),
        systems={"prior_art": "s1", "disclosure": "s2", "spec": "s3"},
        repository=lambda who: (scopes.append(who), repo)[1],
        live_search=live if live is not None else FakeLive(),
        floor=RelevanceFloor(min_per_source=0),
        clock=lambda: NOW,
        remote_internal=remote_internal,
        today=system.today,
    )
    desk.scopes = scopes
    return desk, projects, llm


async def test_prior_art_table_is_search_results_as_is_and_text_is_checked():
    live = FakeLive()
    desk, projects, llm = make(live=live)
    doc = await desk.prior_art(OWNER, run_id="r-1")
    assert doc.kind == "prior_art" and doc.project_id == "p-run"
    assert doc.title == "선행기술 조사서 — 선로 배수 막힘 영상 감지"
    c = rules.read_prior_art(doc.content)
    assert c.banner == REVIEW_BANNER
    # 표 = 검색 결과의 특허만(논문 빠짐), 글 그대로, 발명자 이름 없음
    assert [p.title for p in c.patents] == ["배수 상태 감지 장치", "사내 배수 감지 특허"]
    first = c.patents[0]
    assert first.gist == "배수로의 수위를 센서로 감지하는 장치에 관한 것이다."
    assert first.number == "10-2099-0000001" and first.applicant == "가상기술 주식회사"
    assert "가상 발명자" not in json.dumps(doc.content, ensure_ascii=False)
    assert all(p.marker == "" for p in c.patents)  # 프롬프트 표식은 저장하지 않는다
    # AI 글 — 지어낸 수치·검색 집합 밖 표식은 버린다
    assert c.summary == ["조사 대상 기술은 선로 배수 막힘 영상 감지이다."]
    assert [(x.ref, x.difference) for x in c.comparisons] == [
        (first.ref, "과제는 센서 대신 카메라 영상을 분석한다.")
    ]
    assert c.dropped == {"invented": 1, "outside": 1}
    # 검색식 — 저장 자료 검색 글 + 실시간 검색어, 조사 시각
    assert c.search.searched_at == NOW and "배수 막힘 감지" in c.search.queries
    assert live.calls == [(OWNER, IDEA)]  # ② 입력 그대로, 소유자 기준
    prompt = llm.calls[0]
    assert prompt.startswith("[선행기술 조사서]") and '<doc id="D1"' in prompt
    assert "kipris_kr:1020990000001" not in prompt and "가상 발명자" not in prompt


async def test_whole_chain_and_disclosure_blanks_and_spec_check():
    live = FakeLive()
    desk, projects, llm = make(live=live)
    prior = await desk.prior_art(OWNER, run_id="r-1")
    disc = await desk.disclosure(OWNER, prior)
    d = rules.read_disclosure(disc.content)
    assert disc.kind == "invention_disclosure" and disc.project_id == "p-run"
    assert d.values["inventors"] == "" and d.values["contribution"] == ""  # AI 가 써도 빈칸
    assert d.values["disclosure_status"] == ""
    assert d.values["effects"] == ["배수로 점검 시간을 줄인다."]
    assert d.dropped["invented"] == 1 and d.dropped["effect"] == 1
    assert d.values["prior_art"][0].startswith("「배수 상태 감지 장치」")
    assert d.values["related_project"] == "선로 배수 막힘 영상 감지"
    assert d.source.prior_art_doc_id == prior.id
    assert '<doc id="D1"' in llm.calls[1]  # 신고서 프롬프트에도 표식을 다시 단다

    spec = await desk.spec(OWNER, disc)
    s = rules.read_spec(spec.content)
    assert len(s.claims) == 2 and s.claims[0].kind == "independent"
    codes = [i.code for i in s.check]
    # "판단부(120)" 문장은 부호표 이름(분석부)과 달라 괄호 숫자가 수치로 남아 버려진다 → 130
    # 표시부는
    # 쓰이지 않고, 청구항의 경보부는 설명에도 신고서·과제 글에도 없다(경고)
    assert codes == ["unused_sign", "claim_term", "claim_unsupported"]
    assert s.sections["embodiment"] == ["카메라(110)는 배수로를 촬영한다."]
    assert s.dropped.get("invented", 0) >= 1
    assert s.checked_at == NOW and s.source.disclosure_doc_id == disc.id
    assert live.calls == [(OWNER, IDEA)]  # 검색은 조사서 요청 때 한 번뿐
    assert desk.chain(OWNER, prior) == {
        "prior_art": prior.id,
        "invention_disclosure": disc.id,
        "patent_spec": spec.id,
    }
    assert desk.chain(OWNER, spec)["prior_art"] == prior.id
    # 저장 전 글 점검 — 부호를 고치면 문제가 줄어든다
    fixed = {
        "sections": {**s.sections, "embodiment": ["카메라(110)는 배수로를 촬영한다."]},
        "reference_signs": [x.model_dump() for x in s.reference_signs if x.sign != "130"],
        "claims": [s.claims[0].model_dump()],
    }
    assert desk.check(spec, fixed) == []
    with pytest.raises(WrongStep):
        desk.check(prior)


async def test_ai_failure_keeps_the_table_and_says_why():
    desk, _, _ = make(llm=FakeLLM([], fail_at={0}))
    doc = await desk.prior_art(OWNER, run_id="r-1")
    c = rules.read_prior_art(doc.content)
    assert len(c.patents) == 2 and c.summary == [] and c.comparisons == []
    assert c.ai.ok is False and c.ai.reason == "error"
    assert "만들지 못했습니다" in desk.ai_notice(c.ai, "대비 분석")


async def test_ai_answer_with_nothing_grounded_is_not_a_failure():
    bad = json.dumps({"summary": ["정확도가 99% 오른다."], "comparisons": []})
    desk, _, _ = make([bad, bad])
    c = rules.read_prior_art((await desk.prior_art(OWNER, run_id="r-1")).content)
    assert c.ai.ok is True and c.summary == [] and c.dropped.get("invented", 0) >= 1


async def test_disclosure_ai_failure_leaves_ai_items_blank():
    desk, _, _ = make(llm=FakeLLM([PRIOR], fail_at={1}))
    prior = await desk.prior_art(OWNER, run_id="r-1")
    d = rules.read_disclosure((await desk.disclosure(OWNER, prior)).content)
    assert d.ai.ok is False
    assert set(d.empty) == set(rules.DISCLOSURE_AI_KEYS)
    assert d.values["prior_art"] and d.values["related_project"]  # 앱 칸은 규칙으로 채운다


async def test_guest_scope_excludes_internal_patents():
    desk, _, _ = make()
    c = rules.read_prior_art((await desk.prior_art(GUEST_OWNER, run_id="r-1")).content)
    assert [p.title for p in c.patents] == ["배수 상태 감지 장치"]
    assert [p.kind for p in desk.scopes] == ["guest"]


async def test_remote_prompt_has_no_internal_patents_when_policy_says_so():
    desk, _, llm = make(remote_internal=False)
    prior = await desk.prior_art(OWNER, run_id="r-1")
    assert "사내 배수 감지 특허" not in llm.calls[0]
    c = rules.read_prior_art(prior.content)
    assert len(c.patents) == 2  # 표에는 사번 계정 범위대로 남는다
    await desk.disclosure(OWNER, prior)
    assert "사내 배수 감지 특허" not in llm.calls[1]
    disc = list(desk.projects.docs.values())[-1]
    # 외부 모델이 공개 자료만으로 썼다 — AI 칸은 깨끗하고 선행기술 조사 결과 칸만 internal 을 담는다
    assert rules.read_disclosure(disc.content).internal_sections == ["prior_art"]
    await desk.spec(OWNER, disc)
    assert "사내 배수 감지 특허" not in llm.calls[2]  # 선행기술 칸은 외부 프롬프트에서 뺀다
    assert "카메라가 배수로를 촬영하고" in llm.calls[2]  # 깨끗한 칸은 보낸다


async def test_disclosure_written_by_local_model_with_internal_keeps_those_sections_from_remote():
    """외부 모델이 신고서에서 실패해 로컬 모델이 internal 특허를 본 프롬프트로 썼다 → 그 칸들은
    include_internal=false 인 명세서의 외부 프롬프트에서 빠진다(로컬 프롬프트에는 들어간다)."""
    remote = FakeLLM([PRIOR, SPEC], fail_at={1})
    local = FakeLLM([DISCLOSURE, SPEC])
    desk, projects, _ = make(remote_internal=False)
    desk.ask = ArgonFirst(local, remote)
    prior = await desk.prior_art(OWNER, run_id="r-1")
    disc = await desk.disclosure(OWNER, prior)
    d = rules.read_disclosure(disc.content)
    assert "사내 배수 감지 특허" in local.calls[0]  # 로컬 프롬프트에는 전부
    assert set(d.internal_sections) >= {"tech_field", "solution", "embodiment", "prior_art"}
    await desk.spec(OWNER, disc)
    remote_spec = remote.calls[-1]
    assert remote_spec.startswith("[명세서]")
    assert "카메라가 배수로를 촬영하고" not in remote_spec  # internal 을 본 칸은 빠진다
    assert "본 발명은 선로 배수 막힘 영상 감지에 관한 것이다." not in remote_spec
    assert "선로 배수 막힘 영상 감지" in remote_spec  # 과제 글은 남는다


async def test_remote_internal_allowed_sends_everything():
    desk, _, llm = make(remote_internal=True)
    prior = await desk.prior_art(OWNER, run_id="r-1")
    disc = await desk.disclosure(OWNER, prior)
    assert set(rules.read_disclosure(disc.content).internal_sections) >= {"tech_field", "prior_art"}
    await desk.spec(OWNER, disc)
    assert "카메라가 배수로를 촬영하고" in llm.calls[2]


async def test_inputs_and_steps():
    desk, _, _ = make(values={})
    with pytest.raises(rules.PatentsInputError):
        await desk.prior_art(OWNER, run_id="r-1")  # 과제 글이 비었다
    desk, _, _ = make(ready=False)
    with pytest.raises(ProposalNotReady):
        await desk.prior_art(OWNER, run_id="r-1")
    desk, _, _ = make()
    with pytest.raises(rules.PatentsInputError):
        await desk.prior_art(OWNER)
    with pytest.raises(ProjectMismatch):
        await desk.prior_art(OWNER, run_id="r-1", project_id="p-other")
    with pytest.raises(NotAPlan):
        await desk.prior_art(OWNER, plan_doc=Doc("d-x", OWNER, "trend_report", "", None, {}))
    prior = await desk.prior_art(OWNER, run_id="r-2")
    with pytest.raises(WrongStep):
        await desk.spec(OWNER, prior)  # 명세서는 신고서에서
    with pytest.raises(WrongStep):
        await desk.disclosure(OWNER, Doc("d-y", OWNER, "patent_spec", "", None, {}))


async def test_prior_art_from_a_research_plan():
    live = FakeLive()
    desk, _, _ = make(live=live)
    plan = Doc(
        "d-plan",
        OWNER,
        "research_plan",
        "",
        "p-plan",
        {
            "values": {
                "project_title": "선로 배수 막힘 영상 감지",
                "final_goal": ["배수로 막힘을 영상으로 감지한다."],
            }
        },
    )
    doc = await desk.prior_art(OWNER, plan_doc=plan)
    c = rules.read_prior_art(doc.content)
    assert (
        doc.project_id == "p-plan"
        and c.source.origin == "plan"
        and c.source.plan_doc_id == "d-plan"
    )
    assert live.calls and live.calls[0][1].title_hint  # 주제 한 줄로 만든 검색 요청


async def test_render_all_three_with_banner():
    from rra.adapters.rendering.patent_draft import PatentDraftRenderer

    desk, _, _ = make()
    desk.renderer = PatentDraftRenderer()
    prior = await desk.prior_art(OWNER, run_id="r-1")
    disc = await desk.disclosure(OWNER, prior)
    spec = await desk.spec(OWNER, disc)
    for doc in (prior, disc, spec):
        assert desk.render(doc)[:2] == b"PK"


async def test_common_save_guards_by_kind():
    desk, _, _ = make()
    prior = await desk.prior_art(OWNER, run_id="r-1")
    out = desk.common_save("prior_art", prior, {"summary": ["사람이 고친 요약."]})
    assert out["summary"] == ["사람이 고친 요약."] and out["patents"] == prior.content["patents"]
