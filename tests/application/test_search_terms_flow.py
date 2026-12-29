"""② 검색어 고치기 (ADR 0082) — 실시간 검색은 고친 검색어로, 차단 판정은 제안 내용만으로."""

from __future__ import annotations

import json

from rra.adapters import system
from rra.adapters.runs import AsyncioTaskRunner
from rra.application.usecases.live_search import LiveKeywordMaker, LiveSearch
from rra.application.usecases.precheck_overlap import PrecheckOverlap
from rra.domain.models import Document, ProposalRequest
from rra.domain.models.live_search import LiveSearchConfig
from rra.domain.rules.keywords import KeywordRule
from tests.fakes import FakeLLM, InMemoryRepository

AUTO_KO = ["궤도 틀림 검측", "궤도 유지보수", "검측 이력 분석"]
AUTO = json.dumps({"ko": AUTO_KO, "en": ["track geometry", "track maintenance", "tamping"]})
BASE = {
    "title_hint": "궤도 틀림 예측",
    "current_state": "궤도 틀림이 반복 발생함",
    "root_cause": "다짐 효과가 오래 가지 않음",
    "limitation": "주기적 보수로는 진행 속도를 반영하지 못함",
    "goal": "검측 이력 기반 보수 우선순위 산정",
}
TERMS = {"ko": ["열화 예측", "궤도 틀림 검측"], "en": ["track decay"]}


def req(terms=None) -> ProposalRequest:
    return ProposalRequest(**BASE, search_terms=terms)


class Source:
    def __init__(self, source: str, lang: str):
        self.source, self.lang = source, lang
        self.calls: list[list[str]] = []

    async def fetch(self, queries, limit):
        self.calls.append(list(queries))
        return []


def live(llm: FakeLLM, **kw) -> tuple[LiveSearch, dict[str, Source]]:
    sources = {"ntis": Source("ntis", "ko"), "openalex": Source("openalex", "en")}
    search = LiveSearch(
        LiveSearchConfig(enabled=True, cache_hours=0),
        InMemoryRepository(),
        AsyncioTaskRunner(),
        sources=sources,
        keywords=LiveKeywordMaker(primary=llm),
        wall_clock=system.unix_time,
        **kw,
    )
    return search, sources


async def test_live_search_uses_the_edited_terms_without_asking_the_model():
    llm = FakeLLM([AUTO])
    search, sources = live(llm, user_terms=True)
    summary = await search.prepare("u", req(TERMS))
    assert llm.calls == []  # 검색어를 만들지 않는다
    assert (summary.keywords.ko, summary.keywords.en) == (TERMS["ko"], TERMS["en"])
    assert summary.keywords.origin == "user"
    assert sources["ntis"].calls == [TERMS["ko"]] and sources["openalex"].calls == [TERMS["en"]]
    # 고치지 않은 같은 입력은 다른 세션 — 자동 검색어로 다시 검색한다
    auto = await search.prepare("u", req())
    assert auto.keywords.origin == "argon" and auto.keywords.ko == AUTO_KO
    assert auto.session != summary.session


async def test_instances_that_make_their_own_keywords_ignore_the_edited_terms():
    """새로움 확인·유추 검색의 인스턴스(user_terms 기본 꺼짐)는 고친 검색어를 쓰지 않는다."""
    llm = FakeLLM([AUTO])
    search, sources = live(llm)
    summary = await search.prepare("u", req(TERMS))
    assert summary.keywords.origin == "argon" and len(llm.calls) == 1
    assert sources["ntis"].calls == [AUTO_KO]


def doc(doc_id: str, title: str) -> Document:
    return Document(
        doc_id=doc_id,
        source=doc_id.split(":")[0],
        doc_type="rnd_project",
        title=title,
        abstract=f"{title} 에 관한 과제.",
        text_basis="abstract",
    )


async def test_display_search_adds_the_terms_and_leaves_the_content_judgment_alone():
    repo = InMemoryRepository()
    repo.similar = [
        (doc("own:1", "궤도 틀림 검측 장치"), 0.9),
        (doc("own:2", "열화 예측 모형"), 0.85),
    ]
    pre = PrecheckOverlap(repo, keywords=KeywordRule())
    plain, edited = req(), req(TERMS)

    content = await pre.rule_stage(plain, core_keywords=["궤도 틀림 검측"], remember=True)
    assert pre.memo(plain) is not None
    queries = [args["text"] for kind, args in repo.calls if kind == "find_similar"]
    assert set(queries) == {plain.search_text()}

    repo.calls.clear()
    shown = await pre.rule_stage(edited, core_keywords=TERMS["ko"], display=True, remember=True)
    queries = [args["text"] for kind, args in repo.calls if kind == "find_similar"]
    assert set(queries) == {
        plain.search_text() + " 열화 예측 궤도 틀림 검측"
    }  # 고친 검색어를 더해 찾는다
    assert shown.core_keywords == TERMS["ko"]
    # 표시용 검색은 판정 기록을 덮어쓰지 않는다 — 고친 검색어가 실린 요청도 같은 기록을 본다
    kept = pre.memo(edited)
    assert kept is not None and kept.core_keywords == content.core_keywords == ["궤도 틀림 검측"]
    assert [a.doc_id for a in await pre(edited)] == [a.doc_id for a in content.alerts]
