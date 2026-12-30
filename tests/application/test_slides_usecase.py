"""보고회 발표자료 흐름 (ADR 0105) — SlidesDesk 를 가짜 부품으로. 실제 AI·파일 저장 없음.

문서 모으기(최근 문서·빈 서식 문서 건너뛰기·초안 전 제안서 건너뛰기), AI 1회·근거 글만 프롬프트에,
지어낸 글머리 버림, AI 실패 → 문서 글 그대로, 문서 없음 → SlidesInputError, 저장·파일.
자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.proposal_values import ProposalNotReady
from rra.application.usecases.slides import SlidesDesk
from rra.config_loader import forms_config
from rra.domain.models.slides import KICKOFF_ITEMS, NO_CONTENT, SlidesSettings
from rra.domain.rules import slides as rules
from rra.settings import Settings
from tests.fakes import FakeLLM

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def forms():
    return forms_config(Settings(_env_file=None, config_dir=ROOT / "config"))


@dataclass
class Doc:
    id: str
    kind: str
    form_id: str | None
    content: dict
    updated_at: str
    version: int = 1
    title: str = ""
    project_id: str = "p-aaaaaaaaaaaa"
    meta: dict = field(default_factory=dict)


@dataclass
class FakeProjects:
    docs: list[Doc] = field(default_factory=list)
    runs: list[str] = field(default_factory=list)
    created: list[dict] = field(default_factory=list)

    def get_project(self, owner, project_id):
        links = [
            SimpleNamespace(source="run", doc_id=r, updated_at=f"2026-12-0{i + 1}")
            for i, r in enumerate(self.runs)
        ]
        return SimpleNamespace(id=project_id, title="가상 과제", documents=links)

    def list_docs(self, owner, *, project_id=None, kind=None):
        return [d for d in self.docs if kind is None or d.kind == kind]

    def create_doc(self, owner, **kwargs):
        self.created.append(kwargs)
        return Doc(
            id="d-bbbbbbbbbbbb",
            kind=kwargs["kind"],
            form_id=None,
            content=kwargs["content"],
            updated_at="",
            meta=kwargs.get("meta") or {},
        )

    def save_doc(self, owner, doc_id, *, base_version, content):
        return SimpleNamespace(
            doc=SimpleNamespace(content=content, version=base_version + 1), saved=True
        )


class FakeProposalValues:
    def __init__(self, ready: dict[str, dict]):
        self.ready = ready

    async def __call__(self, owner, run_id):
        if run_id not in self.ready:
            raise ProposalNotReady(run_id)
        values = self.ready[run_id]
        return SimpleNamespace(values=values, version=2, title=values.get("title", ""))


class FakeRenderer:
    def __init__(self):
        self.decks: list[Any] = []

    def render(self, deck):
        self.decks.append(deck)
        return b"PK-fake"


PROPOSAL = {
    "title": "가상 터널 조명 점검 연구",
    "objective": ["터널 조명 고장을 영상으로 찾는다."],
    "method": ["점검 차량에 카메라를 달아 조명 영상을 모은다."],
}
PLAN = {
    "project_title": "가상 터널 조명 점검 연구",
    "final_goal": ["조명 고장 탐지 시험 장치를 만든다."],
    "dept_cooperating": "가상 전기처",
}


def desk(forms, projects, values, llm=None):
    return SlidesDesk(
        settings=SlidesSettings(),
        projects=projects,
        proposal_values=values,
        forms=forms,
        ask=ArgonFirst(None, llm),
        system="시험 지시문",
        renderer=FakeRenderer(),
        clock=lambda: "2026-12-21T00:00:00Z",
    )


def answer(slides: dict[str, list[tuple[str, str]]]) -> str:
    return json.dumps(
        {
            "slides": [
                {"key": k, "bullets": [{"text": t, "basis": [r]} for t, r in v]}
                for k, v in slides.items()
            ]
        },
        ensure_ascii=False,
    )


async def test_draft_reads_latest_documents_and_checks_ai(forms):
    projects = FakeProjects(
        docs=[
            Doc(
                "d-1",
                "research_plan",
                "bylaw_annex03",
                {"values": {"project_title": "옛 계획"}},
                "2026-11-01",
            ),
            Doc("d-2", "research_plan", "bylaw_annex03", {"values": PLAN}, "2026-12-01"),
            Doc("d-3", "research_plan", "bylaw_annex03", {"values": {}}, "2026-12-10"),  # 빈 문서
        ],
        runs=["r-old", "r-new"],
    )
    values = FakeProposalValues({"r-old": PROPOSAL})  # 가장 최근 제안서는 초안 전
    llm = FakeLLM(
        [
            answer(
                {
                    "method": [
                        ("점검 차량 카메라로 조명 영상 수집", "method-1"),
                        ("고장 탐지율 98% 달성", "method-1"),
                    ],
                    "cooperation": [("가상 전기처 협조", "cooperation-1")],
                }
            )
        ]
    )
    d = desk(forms, projects, values, llm)
    doc = await d.draft("staff-x", "p-aaaaaaaaaaaa", "kickoff")
    assert len(llm.calls) == 1
    prompt = llm.calls[0]
    assert "조명 고장 탐지 시험 장치" in prompt and "옛 계획" not in prompt
    content = rules.read_content(doc.content)
    assert [s.title for s in content.slides][:4] == [t for _, t in KICKOFF_ITEMS]
    assert content.title == "가상 터널 조명 점검 연구"
    by_key = {s.key: s for s in content.slides}
    assert [b.text for b in by_key["method"].bullets] == ["점검 차량 카메라로 조명 영상 수집"]
    assert by_key["cooperation"].bullets[0].origin == "ai"
    # AI 가 쓰지 않은 슬라이드는 문서 글 그대로
    assert by_key["period_scope"].bullets[0].origin == "doc"
    assert content.dropped == {"invented": 1}
    assert [s.source for s in content.sources] == ["proposal", "research_plan"]
    assert (
        projects.created[0]["kind"] == "slides"
        and projects.created[0]["project_id"] == "p-aaaaaaaaaaaa"
    )


async def test_ai_failure_keeps_document_text(forms):
    projects = FakeProjects(runs=["r-1"])
    llm = FakeLLM(fail_at={0, 1})
    d = desk(forms, projects, FakeProposalValues({"r-1": PROPOSAL}), llm)
    content = rules.read_content((await d.draft("o", "p-aaaaaaaaaaaa", "interim")).content)
    assert not content.ai.ok and content.ai.reason
    purpose = next(s for s in content.slides if s.key == "purpose")
    assert purpose.bullets and all(b.origin == "doc" for b in purpose.bullets)
    assert purpose.bullets[0].text == "터널 조명 고장을 영상으로 찾는다."


async def test_only_placeholder_slides_skip_the_ai(forms):
    projects = FakeProjects(
        docs=[
            Doc("d-9", "report", "bylaw_annex06", {"values": {"project_title": "가상 보고"}}, "x")
        ]
    )
    llm = FakeLLM()
    d = desk(forms, projects, FakeProposalValues({}), llm)
    content = rules.read_content((await d.draft("o", "p-aaaaaaaaaaaa", "final")).content)
    assert llm.calls == [] and content.ai.called is False
    assert content.title == "가상 보고"
    assert all(s.placeholder for s in content.slides)


async def test_no_documents_raise(forms):
    d = desk(forms, FakeProjects(), FakeProposalValues({}), FakeLLM())
    with pytest.raises(rules.SlidesInputError):
        await d.draft("o", "p-aaaaaaaaaaaa", "kickoff")
    with pytest.raises(rules.SlidesInputError):
        await d.draft("o", "p-aaaaaaaaaaaa", "weekly")


async def test_save_and_pptx(forms):
    projects = FakeProjects(runs=["r-1"])
    d = desk(forms, projects, FakeProposalValues({"r-1": PROPOSAL}), FakeLLM(fail_at={0, 1}))
    doc = await d.draft("o", "p-aaaaaaaaaaaa", "kickoff")
    saved = d.save(
        "o", doc, base_version=1, edits=[{"key": "cooperation", "bullets": ["전기 담당 부서 협조"]}]
    )
    slides = {s["key"]: s for s in saved.doc.content["slides"]}
    assert slides["cooperation"]["bullets"][0]["origin"] == "user"
    assert (
        slides["cooperation"]["placeholder"] == NO_CONTENT
    )  # 문구는 남고 파일·화면은 글머리를 쓴다
    with pytest.raises(rules.SlidesInputError):
        d.save(
            "o", doc, base_version=1, edits=[{"key": "cooperation", "bullets": ["7개 부서 협조"]}]
        )
    assert d.pptx(doc) == b"PK-fake"
    deck = d.renderer.decks[0]
    assert deck.notice == "초안 — 내용을 확인한 뒤 쓰십시오"
    with pytest.raises(rules.SlidesInputError):
        d.pptx(Doc("d-x", "report", None, {}, ""))


async def test_who_wrote_is_kept_in_meta_not_in_the_content(forms):
    """규칙에 모두 걸린 초안은 main 이 대신하고, 그 기록은 meta 에만 (ADR 0146)."""
    projects = FakeProjects(
        docs=[Doc("d-1", "research_plan", "bylaw_annex03", {"values": PLAN}, "2026-12-01")]
    )
    bad = answer({"cooperation": [("고장 탐지율 98% 달성", "cooperation-1")]})
    good = answer({"cooperation": [("가상 전기처 협조", "cooperation-1")]})
    d = desk(forms, projects, FakeProposalValues({}))
    d.ask = ArgonFirst(
        None,
        FakeLLM([bad]),
        argon_model="m-light",
        tier="light",
        backup=FakeLLM([good]),
        backup_model="m-main",
        backup_tier="main",
    )
    doc = await d.draft("staff-x", "p-aaaaaaaaaaaa", "kickoff")
    assert doc.meta["ai_model"] == {"tier": "main", "model": "m-main", "backup": True}
    assert "made_by" not in json.dumps(doc.content) and "m-main" not in json.dumps(doc.content)
    assert rules.read_content(doc.content).ai.ok
