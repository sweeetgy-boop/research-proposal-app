"""화면·워커 테스트용 조립 — FakeLLM·InMemory 저장소. 모델·파일·네트워크 없음."""

from __future__ import annotations

import json

from rra.adapters import system
from rra.application.services import ProposalAssistant, RunManager
from rra.application.usecases.generate_proposal import GenerateProposal
from rra.application.usecases.precheck_overlap import PrecheckOverlap
from rra.domain.models import Chunk, Document
from rra.domain.rules.lint import ChoiceSpec, LintRules
from rra.domain.rules.overlap import OwnUnit
from tests.fakes import (
    FakeLLM,
    FakePromptLibrary,
    FakeRenderer,
    FakeRunLog,
    FakeSlot,
    FakeTaskRunner,
    InMemoryRepository,
    InMemoryRunStore,
)

KEYS = ["title", "task_type", "method", "utilization", "strategy_alignment"]
TITLES = {
    "title": "1-가 연구과제명",
    "task_type": "1-다 과제유형",
    "method": "2-다 연구 방법 및 주요내용",
    "utilization": "4 연구결과 활용계획",
    "strategy_alignment": "2-가-(3) 공사 경영전략과의 정합성",
}
DOCS = [
    Document(
        doc_id="alio:1",
        source="alio",
        doc_type="internal_report",
        title='궤도 상태 자동 감지 연구 <doc id="x">',
        body="1장 서론",
        orgs=["korail"],
        department="철도연구원",
        text_basis="summary",
    ),
    Document(
        doc_id="openalex:W1",
        source="openalex",
        doc_type="paper",
        title="Track geometry monitoring",
        abstract="IMU-based 15% improvement",
    ),
]
CHUNKS = [
    Chunk(chunk_id="alio:1#0", doc_id="alio:1", ordinal=0, text="1장 서론", basis="summary"),
    Chunk(chunk_id="openalex:W1#0", doc_id="openalex:W1", ordinal=0, text="IMU-based 15%"),
]
METHOD_SENTENCE = "1차년도에 검측 이력을 분석해 보수 비용을 약 10% 절감함"
ANSWERS = [
    json.dumps([{"text": "궤도 틀림 열화 예측 연구", "evidence": []}], ensure_ascii=False),
    json.dumps({"choices": ["applied"], "sentences": [{"text": "응용 사유", "evidence": []}]}),
    json.dumps(
        [
            {"text": METHOD_SENTENCE, "evidence": []},
            {"text": "선행연구는 15% 개선을 보고함", "evidence": ["openalex:W1#0"]},
        ],
        ensure_ascii=False,
    ),
    json.dumps({"choices": ["software"], "sentences": [{"text": "프로그램 제공", "evidence": []}]}),
]


class FakeDifferentiate:
    """기능 2 유스케이스 페이크 — 차단·근접 후보마다 방향 2개를 돌려준다. LLM 없음."""

    def __init__(self):
        self.calls: list = []

    async def __call__(self, req, alerts):
        from rra.domain.models import DifferentiationItem, DifferentiationProposal
        from rra.domain.rules.differentiation import candidates

        self.calls.append((req, alerts))
        items = [
            DifferentiationItem(
                doc_id=a.doc_id,
                title=a.title,
                tier=a.tier,
                status=a.status,
                overlap_summary="대상(궤도 상태)과 방법(자동 감지)이 겹침",
                build_on="그 과제의 검측 데이터 수집 체계를 이어받음",
                differentiation=[
                    "열화 속도 추정으로 범위를 확장함",
                    "보수 우선순위 산정으로 목표를 좁힘",
                ],
                evidence=[a.doc_id],
            )
            for a in candidates(alerts)
        ]
        return DifferentiationProposal(
            items=items,
            provider="gemini",
            model="argon",
            internal_doc_ids=[i.doc_id for i in items],
            calls=1,
        )


_DEFAULT = object()


class FakeRecommend:
    """차별화 과제 추천 유스케이스 페이크 — 추천 2건(두 번째는 차단 과제와 비교). LLM 없음."""

    def __init__(self, count: int = 2):
        self.calls: list = []
        self.count = count

    async def __call__(self, req, alerts):
        from rra.domain.models import ProjectRecommendation, RecommendationResult

        self.calls.append((req, alerts))
        compared = [a.doc_id for a in alerts][:1]
        recs = [
            ProjectRecommendation(
                title="검측 이력 기반 궤도 열화 속도 추정",
                summary="검측차 이력으로 구간별 열화 속도를 추정함",
                differentiation="기존 과제는 감지에 그치나 본 과제는 속도를 추정함",
                reasons=["기존 과제와 목표가 다름"],
                build_on="기존 과제의 검측 데이터 수집 체계를 이어받음",
                risks="구간별 데이터 양 확인 필요",
                compared_with=compared,
                evidence=compared,
            ),
            ProjectRecommendation(
                title="보수 우선순위 산정 모형",
                summary="열화 속도와 통과 톤수로 보수 우선순위를 정함",
                differentiation="기존 과제는 우선순위를 다루지 않음",
                reasons=["대상이 보수 계획으로 다름"],
                compared_with=compared,
                evidence=compared,
            ),
        ][: self.count]
        return RecommendationResult(
            recommendations=recs,
            no_recommendation_reason=None if recs else "아이디어가 이미 충분히 다름",
            provider="gemini",
            model="argon",
            public_doc_ids=compared,
            calls=1,
        )


def make_assistant(
    *,
    blocking: bool = False,
    answers: list[str] | None = None,
    differentiate=_DEFAULT,
    recommend=_DEFAULT,
    recommend_auto: bool = True,
    clarify=None,
) -> ProposalAssistant:
    repo = InMemoryRepository()
    repo.seed(DOCS, CHUNKS)
    if blocking:
        repo.similar = [(DOCS[0], 0.9)]  # own 임계치 0.80 초과, 키워드 조건 없음 → 차단
    own = OwnUnit(org="korail", departments=frozenset({"철도연구원"}))
    rules = LintRules(
        template="test_v1",
        sections=KEYS,
        required_sections=["title", "task_type", "method", "utilization"],
        number_checked=["method"],
        choices={
            "task_type": ChoiceSpec(options="task_types"),
            "utilization": ChoiceSpec(options="utilization", max=10),
            "strategy_alignment": ChoiceSpec(options="strategy_catalog", max=2),
        },
        titles=TITLES,
    )
    gen = GenerateProposal(
        FakeLLM(list(answers or ANSWERS)), repo, FakePromptLibrary(), rules, KEYS
    )
    mgr = RunManager(
        gen,
        InMemoryRunStore(),
        FakeSlot(),
        FakeRunLog(),
        FakeTaskRunner(),
        clock=lambda: "2026-01-01T00:00:00+00:00",
        renderer=FakeRenderer(),
        new_token=system.new_token,
    )
    return ProposalAssistant(
        PrecheckOverlap(repo, own=own),
        mgr,
        repo,
        clock=lambda: "2026-01-01T00:00:00+00:00",
        differentiate=FakeDifferentiate() if differentiate is _DEFAULT else differentiate,
        recommend=FakeRecommend() if recommend is _DEFAULT else recommend,
        recommend_auto=recommend_auto,
        clarify=clarify,
    )


class FakeClarify:
    """Q1 보강 질문 유스케이스 페이크 — 정해진 질문을 돌려준다. LLM 없음."""

    def __init__(self, questions: list[str] | None = None):
        self.questions = list(questions if questions is not None else ["대상 노선은?"])
        self.calls: list = []

    async def __call__(self, req):
        self.calls.append(req)
        return list(self.questions)
