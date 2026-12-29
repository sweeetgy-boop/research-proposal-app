"""연구동향보고서 유스케이스 (ADR 0100) — 가짜 검색·가짜 AI 로 전 과정, AI 실패, 공용 계정의
internal 제외, 검색 포트가 요청 때만 불리는 것, 다시 만들기·사람 편집·한글 파일 값.
자료는 모두 지어낸 것이다."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pytest

from rra.adapters import system
from rra.application.services.scoped_repository import PublicOnlyRepository
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.trend_report import TrendReports
from rra.domain.models import Chunk, Document, Principal
from rra.domain.models.live_search import LiveKeywords, LiveSearchSummary, LiveSourceResult
from rra.domain.models.trend_report import TrendsSettings
from rra.domain.rules import trend_report as rules
from rra.domain.rules.overlap import OwnUnit
from rra.domain.rules.relevance import RelevanceFloor
from tests.fakes import FakeFormRenderer, FakeLLM, InMemoryRepository

STAFF = Principal(kind="staff", id="staff:aaaaaaaaaaaa")
OWNER = "staff-0123456789ab"  # 사번 계정 소유자의 저장소 키
GUEST = Principal(kind="guest", id="guest:visitor")
OWN = OwnUnit(org="korail", departments=frozenset({"가상연구처"}))
TOPIC = "선로 배수 상태 감지"
NOW = "2026-12-20T00:30:00+00:00"


def _doc(doc_id, doc_type="paper", **kw) -> Document:
    return Document(doc_id=doc_id, source=doc_id.split(":", 1)[0], doc_type=doc_type, **kw)


DOCS = [
    _doc(
        "scienceon:a1",
        title="배수 상태 감지 국내 논문",
        pub_date=date(2024, 3, 1),
        url="https://example.org/a1",
    ),
    _doc("openalex:W1", title="Drainage monitoring review", lang="en"),
    _doc(
        "kipris_kr:1020990000001",
        "patent",
        title="배수 감지 장치",
        raw={"applicants": ["가상기술 주식회사"]},
    ),
    _doc(
        "alio:own1",
        "internal_report",
        title="사내 배수 감지 연구",
        orgs=["korail"],
        department="가상연구처",
        visibility="internal",
    ),
    _doc("molit:pol1", "policy", title="배수 정책 자료"),
    _doc("scienceon:low", title="관련도 하한 아래 국내 논문"),
]
CHUNKS = [
    Chunk(
        chunk_id="scienceon:a1#0",
        doc_id="scienceon:a1",
        ordinal=0,
        text="선로 배수 막힘을 영상으로 감지한다.",
    ),
    Chunk(
        chunk_id="openalex:W1#0",
        doc_id="openalex:W1",
        ordinal=0,
        text="Drainage monitoring with sensors.",
    ),
    Chunk(
        chunk_id="kipris_kr:1020990000001#0",
        doc_id="kipris_kr:1020990000001",
        ordinal=0,
        text="선로 배수 상태를 감지하는 장치.",
    ),
    Chunk(
        chunk_id="alio:own1#0",
        doc_id="alio:own1",
        ordinal=0,
        text="사내에서 선로 배수 상태 감지를 연구했다.",
        visibility="internal",
    ),
    Chunk(chunk_id="molit:pol1#0", doc_id="molit:pol1", ordinal=0, text="선로 배수 정책."),
    # 관련도 하한 아래 — 유사도 0.5 (근거에서 빠진다)
    Chunk(
        chunk_id="scienceon:low#0",
        doc_id="scienceon:low",
        ordinal=0,
        text="선로 배수 무관.",
        similarity=0.5,
    ),
]


def answer(**sections) -> str:
    return json.dumps(
        {"sections": [{"section": k, "sentences": v} for k, v in sections.items()]},
        ensure_ascii=False,
    )


GOOD = answer(
    domestic=[
        {"text": "선로 배수 막힘을 영상으로 감지하는 국내 연구가 있다.", "sources": ["D1"]},
        {"text": "감지 정확도가 42% 높아졌다.", "sources": ["D1"]},  # 지어낸 수치 — 버린다
        {"text": "출처 없는 문장이다.", "sources": []},  # 버린다
    ],
    foreign=[{"text": "센서로 배수를 감시하는 해외 연구가 있다.", "sources": ["D2"]}],
    patents=[{"text": "배수 상태를 감지하는 장치 특허가 있다.", "sources": ["D3"]}],
    own=[{"text": "사내에서도 배수 상태 감지를 연구했다.", "sources": ["D4"]}],
    summary=[
        {"text": "국내외 연구와 특허, 사내 연구가 확인된다.", "sources": ["D1", "D2", "D3", "D4"]}
    ],
    implications=[
        {"text": "감지 방식의 차이를 견줄 필요가 있다.", "sources": ["D1", "D9"]}
    ],  # D9 밖 — 버린다
)


@dataclass
class FakeLive:
    enabled: bool = True
    calls: list[tuple[str, Any]] = field(default_factory=list)

    async def prepare(self, owner, req):
        self.calls.append((owner, req))
        return LiveSearchSummary(
            status="done",
            keywords=LiveKeywords(ko=["배수 감지"], en=["drainage monitoring"], origin="argon"),
            sources=[
                LiveSourceResult(source="scienceon", status="ok", count=3),
                LiveSourceResult(source="ntis", status="timeout"),
                LiveSourceResult(source="openalex", status="off"),
            ],
        )


@dataclass
class Doc:
    id: str
    user: str
    kind: str
    title: str
    project_id: str | None
    content: dict
    meta: dict = field(default_factory=dict)
    version: int = 1
    created_at: str = NOW
    updated_at: str = NOW


@dataclass
class Saved:
    doc: Doc
    saved: bool


class FakeProjects:
    def __init__(self):
        self.docs: dict[str, Doc] = {}

    def create_doc(self, user, *, kind, title="", project_id=None, content=None, meta=None, **_):
        doc = Doc(
            f"d-{len(self.docs):012d}",
            user,
            kind,
            title,
            project_id,
            dict(content or {}),
            dict(meta or {}),
        )
        self.docs[doc.id] = doc
        return doc

    def save_doc(self, user, doc_id, *, base_version, content, meta=None, **_):
        doc = self.docs[doc_id]
        assert base_version == doc.version
        doc.content, doc.version = dict(content), doc.version + 1
        if meta is not None:
            doc.meta = dict(meta)
        return Saved(doc, True)

    def list_docs(self, user, *, kind=None, project_id=None):
        return [
            d for d in self.docs.values() if d.user == user and (kind is None or d.kind == kind)
        ]


def make(
    llm=None,
    *,
    live=None,
    repo=None,
    guest_repo=None,
    renderer=None,
    remote_internal=True,
    ask=None,
):
    repo = repo or InMemoryRepository()
    if not repo.docs:
        repo.seed(DOCS, CHUNKS)
    projects = FakeProjects()
    scopes: list[Principal] = []
    svc = TrendReports(
        settings=TrendsSettings(),
        projects=projects,
        ask=ask or ArgonFirst(None, llm if llm is not None else FakeLLM([GOOD])),
        system_prompt="시스템",
        repository=lambda who: (
            scopes.append(who),
            (guest_repo or repo) if who.kind == "guest" else repo,
        )[1],
        live_search=live if live is not None else FakeLive(),
        renderer=renderer or FakeFormRenderer(),
        floor=RelevanceFloor(min_per_source=0),
        own=OWN,
        clock=lambda: NOW,
        remote_internal=remote_internal,
        today=system.today,
    )
    svc.scopes = scopes  # 저장소를 받은 주체(자료 범위) — 시험에서 본다
    return svc, projects, repo


async def test_full_flow_writes_sourced_sentences_and_saves_a_work_doc():
    llm = FakeLLM([GOOD])
    live = FakeLive()
    svc, projects, repo = make(llm, live=live)
    doc = await svc.create(OWNER, topic=f"  {TOPIC} ", keywords=["배수"], project_id="p-1")
    assert doc.kind == "trend_report" and doc.project_id == "p-1"
    assert doc.title == f"연구동향보고서 — {TOPIC}"
    c = rules.read_content(doc.content)
    by_key = {s.key: s for s in c.sections}
    assert [s.key for s in c.sections] == [
        "summary",
        "domestic",
        "foreign",
        "patents",
        "own",
        "implications",
    ]
    assert (
        by_key["domestic"].sentences[0].text
        == "선로 배수 막힘을 영상으로 감지하는 국내 연구가 있다."
    )
    assert len(by_key["domestic"].sentences) == 1
    assert by_key["implications"].sentences == []  # 검색 집합 밖 표식을 단 문장은 버렸다
    assert by_key["implications"].status == "no_grounded"
    assert c.dropped.total == 3 and c.dropped.number == 1 and c.dropped.no_source == 1
    # 출처 = 인용된 자료만, 요약에서 처음 나온 순서
    assert [s.title for s in c.sources] == [
        "배수 상태 감지 국내 논문",
        "Drainage monitoring review",
        "배수 감지 장치",
        "사내 배수 감지 연구",
    ]
    assert by_key["summary"].sentences[0].sources == [1, 2, 3, 4]
    assert c.sources[2].by == "가상기술 주식회사" and c.sources[0].year == 2024
    # 정책 자료·관련도 하한 아래 자료는 들지 않는다
    prompt = llm.calls[0]
    assert "배수 정책 자료" not in prompt and "scienceon:low" not in prompt
    assert all(d.doc_id not in prompt for d in DOCS)  # 프롬프트에는 표식만
    # 검색 요약 — 시각·검색어(실시간 검색어 포함)·자료원별 건수
    assert c.search.searched_at == NOW
    assert c.search.queries == [TOPIC, "배수", "배수 감지", "drainage monitoring"]
    assert [(x.label, x.count) for x in c.search.found][:2] == [
        ("ScienceON", 1),
        ("OpenAlex 논문", 1),
    ]
    assert [(x.label, x.status) for x in c.search.live] == [
        ("ScienceON", "ok"),
        ("NTIS 국가R&D", "timeout"),
    ]
    # 실시간 검색은 기존 요청 꼴로 한 번 — 키워드는 고친 검색어 길로
    ((owner, req),) = live.calls
    assert owner == OWNER and req.title_hint == TOPIC and req.search_terms.ko == ["배수"]
    assert projects.docs[doc.id] is doc
    dumped = json.dumps(doc.content, ensure_ascii=False)
    assert all(d.doc_id not in dumped for d in DOCS)  # 저장 내용에도 내부 번호 없음


async def test_ai_failure_lists_materials_without_text_and_says_why():
    svc, _, _ = make(FakeLLM(["JSON 아님", "여전히 아님"]))
    doc = await svc.create(OWNER, topic=TOPIC)
    c = rules.read_content(doc.content)
    assert not c.ai.ok and c.ai.reason == "invalid"
    assert all(not s.sentences for s in c.sections) and c.sources == []
    by_key = {s.key: s for s in c.sections}
    assert [m.title for m in by_key["domestic"].materials] == ["배수 상태 감지 국내 논문"]
    assert by_key["domestic"].status == "ai_failed"
    assert "AI 서술을 만들지 못했습니다" in rules.ai_failed_notice("호출 실패")


async def test_ai_call_error_is_failure_too():
    svc, _, _ = make(FakeLLM([], fail_at={0}))
    c = rules.read_content((await svc.create(OWNER, topic=TOPIC)).content)
    assert not c.ai.ok and c.ai.reason == "error"


async def test_everything_filtered_is_not_ai_failure_but_no_grounded():
    bad = answer(domestic=[{"text": "정확도 99% 라는 문장이다.", "sources": ["D1"]}])
    svc, _, _ = make(FakeLLM([bad]))
    c = rules.read_content((await svc.create(OWNER, topic=TOPIC)).content)
    assert c.ai.ok and c.ai.reason == "filtered" and c.dropped.number == 1
    assert {s.key: s.status for s in c.sections}["domestic"] == "no_grounded"


async def test_no_material_means_no_ai_call():
    llm = FakeLLM([GOOD])
    empty = InMemoryRepository()
    empty.seed(
        [_doc("molit:p", "policy", title="정책")],
        [Chunk(chunk_id="molit:p#0", doc_id="molit:p", ordinal=0, text="선로 배수")],
    )
    svc, _, _ = make(llm, repo=empty)
    c = rules.read_content((await svc.create(OWNER, topic=TOPIC)).content)
    assert llm.calls == [] and not c.ai.called
    assert {s.key: s.status for s in c.sections}["patents"] == "no_material"


async def test_guest_never_sees_internal_material_in_prompt_or_sources():
    repo = InMemoryRepository()
    repo.seed(DOCS, CHUNKS)
    llm = FakeLLM([GOOD])
    svc, _, _ = make(llm, repo=repo, guest_repo=PublicOnlyRepository(repo))
    c = rules.read_content((await svc.create("guest-visitor", topic=TOPIC)).content)
    assert "사내 배수 감지 연구" not in llm.calls[0]
    assert all(s.title != "사내 배수 감지 연구" for s in c.sources)
    assert {s.key: s.status for s in c.sections}["own"] == "no_material"
    # 저장소가 internal 을 내주더라도(공용 계정에 사내 자료를 여는 설정) 공용 계정 보고서에는
    # 넣지 않는다
    llm2 = FakeLLM([GOOD])
    svc2, _, _ = make(llm2, repo=repo, guest_repo=repo)
    c2 = rules.read_content((await svc2.create("guest-visitor", topic=TOPIC)).content)
    assert "사내 배수 감지 연구" not in llm2.calls[0]
    assert all(s.title != "사내 배수 감지 연구" for s in c2.sources)


async def test_search_ports_are_called_only_on_request():
    live = FakeLive()
    svc, projects, repo = make(live=live)
    assert live.calls == [] and repo.calls == []  # 만들기만 해서는 검색하지 않는다
    svc.list_reports(OWNER)
    assert live.calls == [] and repo.calls == []
    doc = await svc.create(OWNER, topic=TOPIC)
    assert len(live.calls) == 1
    searched = len(repo.calls)
    assert searched >= 1
    svc.save_edit(OWNER, doc, base_version=doc.version, edits=[])
    svc.render(doc)
    assert len(live.calls) == 1 and len(repo.calls) == searched  # 편집·한글 파일은 검색하지 않는다


async def test_live_off_or_failing_falls_back_to_stored_material():
    class Broken(FakeLive):
        async def prepare(self, owner, req):
            raise RuntimeError("자료원 오류")

    for live in (FakeLive(enabled=False), Broken()):
        svc, _, _ = make(live=live)
        c = rules.read_content((await svc.create(OWNER, topic=TOPIC)).content)
        assert c.search.live_status == "off" and c.sources


async def test_refresh_is_a_new_version_with_the_same_topic():
    live = FakeLive()
    svc, projects, _ = make(FakeLLM([GOOD, GOOD]), live=live)
    doc = await svc.create(OWNER, topic=TOPIC, keywords=["배수"])
    saved = await svc.refresh(OWNER, doc, base_version=1)
    assert saved.doc.version == 2 and len(live.calls) == 2
    assert live.calls[1][1].search_terms.ko == ["배수"]


async def test_input_rules_are_checked_before_searching():
    live = FakeLive()
    svc, _, _ = make(live=live)
    with pytest.raises(rules.TrendInputError):
        await svc.create(OWNER, topic="   ")
    with pytest.raises(rules.TrendInputError):
        await svc.create(OWNER, topic="가" * 81)
    assert live.calls == []


async def test_save_edit_requires_sources_and_render_uses_report_form():
    renderer = FakeFormRenderer()
    svc, _, _ = make(renderer=renderer)
    doc = await svc.create(OWNER, topic=TOPIC)
    with pytest.raises(rules.TrendInputError):
        svc.save_edit(
            OWNER,
            doc,
            base_version=1,
            edits=[{"key": "own", "sentences": [{"text": "출처 없음", "sources": []}]}],
        )
    saved = svc.save_edit(
        OWNER,
        doc,
        base_version=1,
        edits=[{"key": "own", "sentences": [{"text": "고친 사내 문장.", "sources": [4]}]}],
    )
    c = rules.read_content(saved.doc.content)
    assert c.edited and {s.key: s for s in c.sections}["own"].sentences[0].text == "고친 사내 문장."
    data = json.loads(svc.render(saved.doc))
    assert data["form"] == "trend_report" and data["mode"] == "outline"
    assert data["values"]["own"] == ["고친 사내 문장. [4]"]
    assert len(data["values"]["sources"]) == 4


async def test_material_below_the_relevance_floor_is_left_out():
    llm = FakeLLM([GOOD])
    svc, _, _ = make(llm)
    c = rules.read_content((await svc.create(OWNER, topic=TOPIC)).content)
    assert "관련도 하한 아래 국내 논문" not in llm.calls[0]
    assert all(s.title != "관련도 하한 아래 국내 논문" for s in c.sources)
    assert c.search.found[0].count == 1  # ScienceON 은 하한을 지난 한 건만


async def test_scope_is_the_owner_not_the_requester():
    """자료 범위는 문서·과제 소유자 기준 — 저장소를 받는 주체가 소유자에서 나온다."""
    repo = InMemoryRepository()
    repo.seed(DOCS, CHUNKS)
    llm = FakeLLM([GOOD, GOOD, GOOD])
    svc, _, _ = make(llm, repo=repo, guest_repo=repo)  # 저장소가 internal 을 내주는 설정이라도
    doc = await svc.create("guest-visitor", topic=TOPIC)
    assert svc.scopes[-1].kind == "guest"
    assert "사내 배수 감지 연구" not in llm.calls[-1]
    saved = await svc.refresh("guest-visitor", doc, base_version=1)  # 관리자가 눌러도 소유자 키로
    assert svc.scopes[-1].kind == "guest"
    assert "사내 배수 감지 연구" not in json.dumps(saved.doc.content, ensure_ascii=False)
    await svc.create(OWNER, topic=TOPIC)
    assert svc.scopes[-1].kind == "staff" and "사내 배수 감지 연구" in llm.calls[-1]


async def test_external_include_internal_false_keeps_internal_out_of_the_remote_prompt():
    remote = FakeLLM([GOOD])
    svc, _, _ = make(remote, remote_internal=False)
    c = rules.read_content((await svc.create(OWNER, topic=TOPIC)).content)
    assert "사내 배수 감지 연구" not in remote.calls[0]
    own = {s.key: s for s in c.sections}["own"]
    assert (
        own.status == "no_material" and not own.sentences
    )  # 외부 모델이 쓴 보고서 — 그 갈래는 없음
    assert all(s.title != "사내 배수 감지 연구" for s in c.sources)
    # 외부가 실패해 로컬 모델이 쓰면 로컬 프롬프트(사내 자료 포함)로 쓴다
    local = FakeLLM([GOOD])
    failing = FakeLLM([], fail_at={0, 1})
    svc2, _, _ = make(ask=ArgonFirst(local, failing), remote_internal=False)
    c2 = rules.read_content((await svc2.create(OWNER, topic=TOPIC)).content)
    assert "사내 배수 감지 연구" in local.calls[0]
    assert {s.key: s for s in c2.sections}["own"].sentences


async def test_catalog_is_kept_in_meta_and_refresh_replaces_it():
    svc, _, _ = make(FakeLLM([GOOD, GOOD]))
    doc = await svc.create(OWNER, topic=TOPIC)
    cat = rules.read_catalog(doc.meta)
    c = rules.read_content(doc.content)
    assert {s.ref for s in c.sources} <= set(cat)
    assert all(d.doc_id not in json.dumps(doc.meta) for d in DOCS)
    saved = await svc.refresh(OWNER, doc, base_version=1)
    assert rules.read_catalog(saved.doc.meta)
