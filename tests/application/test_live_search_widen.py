"""넓힌 검색어 (ADR 0080) — 긴 구로 결과가 적으면 핵심어 1~2개로 다시 찾고 재순위 점수로 거른다.

ScienceON·NTIS 는 검색어의 낱말을 모두 포함한 자료만 돌려준다. 가짜 자료원이 그 방식을 흉내 낸다
(검색어의 모든 낱말이 제목에 있어야 준다). 네트워크·모델 없음.
"""

from __future__ import annotations

import asyncio
import json

from rra.adapters import system
from rra.adapters.persistence.file_cache import FileCache
from rra.adapters.runs import AsyncioTaskRunner
from rra.application.usecases.live_search import LiveKeywordMaker, LiveSearch
from rra.domain.models import Document, ProposalRequest
from rra.domain.models.live_search import LiveSearchConfig, LiveSourceConfig, LiveWidenConfig
from rra.domain.rules.keywords import KeywordRule
from rra.domain.rules.live_search import (
    WIDENED_MARK,
    cache_key,
    keep_widened,
    relevance_query,
    widened_queries,
)
from tests.fakes import FakeLLM, InMemoryRepository

KW = {
    "ko": ["비둘기 유입 감지", "철도 역사 조류 퇴치", "조류 퇴치 설비 기준"],
    "en": ["pigeon intrusion detection", "bird deterrent"],
}
RULE = KeywordRule().with_extra_generic(["철도"])
SKIP = ("역사", "설비", "기준")


def req() -> ProposalRequest:
    return ProposalRequest(
        title_hint="역사 내 비둘기 유입 관리",
        current_state="승강장에 비둘기가 들어와 위생 민원이 반복됨",
        root_cause="유입 경로를 알지 못함",
        limitation="임시 그물은 효과가 오래가지 않음",
        goal="비둘기 유입 경로를 감지하고 조류 퇴치 설비 기준을 마련함",
    )


def doc(doc_id: str, title: str) -> Document:
    return Document(
        doc_id=doc_id,
        source=doc_id.split(":")[0],
        doc_type="paper",
        title=title,
        abstract=f"{title} 에 관한 연구.",
        text_basis="abstract",
    )


class AndSource:
    """검색어의 낱말이 모두 제목에 있는 자료만 준다 (ScienceON·NTIS 방식)."""

    def __init__(self, source: str, docs: list[Document], *, lang: str = "ko", fail_on: str = ""):
        self.source, self.lang, self.docs, self.fail_on = source, lang, docs, fail_on
        self.calls: list[tuple[list[str], int]] = []

    async def fetch(self, queries, limit):
        self.calls.append((list(queries), limit))
        if self.fail_on and self.fail_on in queries:
            raise RuntimeError("boom")
        out: dict[str, Document] = {}
        for q in queries:
            for d in self.docs:
                if all(word in d.title for word in q.split()):
                    out.setdefault(d.doc_id, d)
        return list(out.values())[:limit]


class TitleScorer:
    """제목에 든 낱말로 점수를 준다 — 재순위 모델 대역."""

    def __init__(self, scores: dict[str, float], *, delay: float = 0.0, error: bool = False):
        self.scores, self.delay, self.error = scores, delay, error
        self.calls: list[tuple[str, list[str]]] = []

    async def score_texts(self, query, texts):
        self.calls.append((query, list(texts)))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise RuntimeError("model")
        return [
            max((v for word, v in self.scores.items() if word in t.split("\n")[0]), default=0.0)
            for t in texts
        ]


PIGEON = [
    doc("ntis:1", "비둘기 침투방지 장치"),
    doc("ntis:2", "조류 퇴치 장치"),
    doc("ntis:3", "비둘기 시 문학 연구"),
    doc("ntis:4", "비둘기 유입 경로 조사"),
    doc("ntis:5", "조류 인플루엔자 바이러스"),
]
SCORES = {"침투방지": 0.5, "퇴치": 0.2, "유입": 0.08, "문학": 0.01, "인플루엔자": 0.03}


def cfg(**widen) -> LiveSearchConfig:
    sources = {
        "ntis": LiveSourceConfig(top_n=30),
        "scienceon": LiveSourceConfig(top_n=30, widen_queries=2),
        "openalex": LiveSourceConfig(enabled=False),
        "kipris_kr": LiveSourceConfig(enabled=False),
    }
    w = LiveWidenConfig(**{"enabled": True, "min_results": 3, "skip_terms": SKIP, **widen})
    return LiveSearchConfig(enabled=True, cache_hours=24, sources=sources, widen=w)


def live(sources, *, scorer, config=None, cache=None, repo=None) -> LiveSearch:
    maker = LiveKeywordMaker(primary=FakeLLM([json.dumps(KW, ensure_ascii=False)] * 9), rule=RULE)
    return LiveSearch(
        config or cfg(),
        repo or InMemoryRepository(),
        AsyncioTaskRunner(),
        sources=sources,
        keywords=maker,
        cache=cache,
        scorer=scorer,
        wall_clock=system.unix_time,
    )


# ── 규칙 ───────────────────────────────────────────────────
def test_widened_queries_take_the_first_two_words_then_the_first_word_of_each_keyword():
    got = widened_queries(KW["ko"], RULE, skip=SKIP, limit=4)
    # "철도"(일반어)·"역사"(넓은 낱말)는 고르지 않는다. 같은 질의는 한 번만
    assert got == ["비둘기 유입", "비둘기", "조류 퇴치", "조류"]
    assert widened_queries(KW["ko"], RULE, skip=SKIP, limit=2) == ["비둘기 유입", "비둘기"]


def test_widened_queries_never_repeat_a_keyword_that_was_already_sent():
    assert widened_queries(["조류 퇴치", "비둘기"], RULE, skip=SKIP) == ["조류"]
    assert widened_queries(["철도 역사"], RULE, skip=SKIP) == []  # 남는 핵심어가 없다
    assert widened_queries([], RULE) == []


def test_broad_words_are_not_used_alone_but_may_complete_a_pair():
    # "에너지" 하나만 남으면 뺀 낱말(역사)을 붙여 둘을 채운다 — 원래 순서대로. 하나짜리는 핵심어만
    assert widened_queries(["철도 역사 에너지 관리"], RULE, skip=("역사",)) == [
        "역사 에너지",
        "에너지",
    ]
    assert widened_queries(["설비별 전력 계측"], RULE, skip=("설비",)) == ["전력 계측", "전력"]


def test_keep_widened_uses_the_best_score_and_a_floor():
    scores = [0.5, 0.06, 0.04, 0.019, 0.0]
    assert keep_widened(scores, 0.5, weak_ratio=0.1, min_score=0.02) == [
        True,
        True,
        False,  # 1위의 10%(0.05) 미만
        False,
        False,
    ]
    # 1위가 낮으면(모두 무관) 바닥값이 막는다
    assert keep_widened([0.015, 0.003], 0.015, weak_ratio=0.1, min_score=0.02) == [False, False]
    assert keep_widened([], 0.0, weak_ratio=0.1, min_score=0.02) == []


def test_relevance_query_is_title_and_goal():
    assert relevance_query(req()) == (
        "역사 내 비둘기 유입 관리 비둘기 유입 경로를 감지하고 조류 퇴치 설비 기준을 마련함"
    )
    bare = req().model_copy(update={"title_hint": ""})
    assert relevance_query(bare) == "비둘기 유입 경로를 감지하고 조류 퇴치 설비 기준을 마련함"


def test_cache_key_differs_for_widening_instances():
    assert cache_key("ntis", ["a"], 30) != cache_key("ntis", ["a"], 30, variant="widen1")
    assert cache_key("ntis", ["a"], 30) == cache_key("ntis", ["a"], 30, variant="")


# ── 유스케이스 ─────────────────────────────────────────────
async def test_sparse_source_is_searched_again_with_core_terms_and_filtered():
    ntis = AndSource("ntis", PIGEON)
    scorer = TitleScorer(SCORES)
    search = live({"ntis": ntis}, scorer=scorer)
    summary = await search.prepare("u", req())

    # 긴 구(세 낱말이 모두 든 제목)는 0건 → 넓힌 검색어를 하나씩 따로 보낸다
    assert ntis.calls[0] == (KW["ko"], 30)
    assert [c[0] for c in ntis.calls[1:]] == [["비둘기 유입"], ["비둘기"], ["조류 퇴치"], ["조류"]]
    assert {c[1] for c in ntis.calls[1:]} == {10}
    row = next(s for s in summary.sources if s.source == "ntis")
    # 1위 0.5 의 10%(0.05) 이상만: 침투방지 0.5·퇴치 0.2·유입 0.08.
    # 문학 0.01·인플루엔자 0.03 은 뺀다
    assert (row.status, row.count, row.widened, row.widened_dropped) == ("ok", 3, 3, 2)
    assert row.widened_queries == ["비둘기 유입", "비둘기", "조류 퇴치", "조류"]
    stored = {d.doc_id: d for d in search.repo.docs.values()}
    assert set(stored) == {"ntis:1", "ntis:2", "ntis:4"}
    assert all(
        d.raw.get(WIDENED_MARK) is True and d.raw.get("live") is True for d in stored.values()
    )
    assert summary.doc_ids == ["ntis:1", "ntis:2", "ntis:4"]  # 점수 높은 순
    # 재순위 질의는 가제 + 목표, 글은 제목 + 초록 앞부분
    query, texts = scorer.calls[0]
    assert query == relevance_query(req()) and texts[0].startswith("비둘기 ")
    # 화면 응답과 기록
    payload = next(s for s in summary.payload()["sources"] if s["source"] == "ntis")
    assert (payload["widened"], payload["widened_dropped"]) == (3, 2)
    assert payload["widened_queries"] == row.widened_queries
    manifest = next(s for s in summary.manifest()["sources"] if s["source"] == "ntis")
    assert manifest["widened"] == 3 and "widened_queries" not in manifest  # 기록에는 건수만


async def test_source_with_enough_results_is_left_alone():
    many = [doc(f"ntis:{i}", f"비둘기 유입 감지 {i}") for i in range(5)]
    ntis = AndSource("ntis", many)
    scorer = TitleScorer(SCORES)
    summary = await live({"ntis": ntis}, scorer=scorer).prepare("u", req())
    row = next(s for s in summary.sources if s.source == "ntis")
    assert (row.count, row.widened, row.widened_dropped, row.widened_queries) == (5, 0, None, [])
    assert len(ntis.calls) == 1 and scorer.calls == []


async def test_long_phrase_results_are_kept_and_set_the_scale():
    # 긴 구로 1건(점수 0.9) — 넓힌 후보는 그 10%(0.09) 이상이어야 남는다
    docs = [doc("ntis:0", "비둘기 유입 감지 침투방지"), *PIGEON]
    ntis = AndSource("ntis", docs)
    scorer = TitleScorer({**SCORES, "감지": 0.9})
    summary = await live({"ntis": ntis}, scorer=scorer).prepare("u", req())
    row = next(s for s in summary.sources if s.source == "ntis")
    assert (row.count, row.widened) == (3, 2)  # 긴 구 1 + 침투방지 0.5·퇴치 0.2 (유입 0.08 은 뺀다)
    assert summary.doc_ids[0] == "ntis:0"


async def test_per_source_query_limit_and_only_sparse_sources_widen():
    so = AndSource("scienceon", [doc("scienceon:1", "비둘기 침투방지 장치")])
    ntis = AndSource("ntis", [doc(f"ntis:{i}", f"비둘기 유입 감지 {i}") for i in range(4)])
    summary = await live({"scienceon": so, "ntis": ntis}, scorer=TitleScorer(SCORES)).prepare(
        "u", req()
    )
    assert [c[0] for c in so.calls[1:]] == [["비둘기 유입"], ["비둘기"]]  # widen_queries 2
    assert len(ntis.calls) == 1
    rows = {s.source: s for s in summary.sources}
    assert (rows["scienceon"].count, rows["scienceon"].widened) == (1, 1)
    assert (rows["ntis"].count, rows["ntis"].widened) == (4, 0)


async def test_no_widening_without_a_scorer_or_when_switched_off():
    for scorer, config in ((None, cfg()), (TitleScorer(SCORES), cfg(enabled=False))):
        ntis = AndSource("ntis", PIGEON)
        summary = await live({"ntis": ntis}, scorer=scorer, config=config).prepare("u", req())
        row = next(s for s in summary.sources if s.source == "ntis")
        assert (row.status, row.count, row.widened) == ("ok", 0, 0)
        assert len(ntis.calls) == 1  # 거를 수 없으면 넓히지 않는다


async def test_failed_scoring_keeps_only_the_long_phrase_results():
    ntis = AndSource("ntis", [doc("ntis:0", "비둘기 유입 감지 침투방지"), *PIGEON])
    search = live({"ntis": ntis}, scorer=TitleScorer(SCORES, error=True))
    summary = await search.prepare("u", req())
    row = next(s for s in summary.sources if s.source == "ntis")
    assert (row.status, row.count, row.widened, row.widened_queries) == ("ok", 1, 0, [])
    assert set(search.repo.docs) == {"ntis:0"}  # 거르지 못한 후보는 들이지 않는다


async def test_a_failing_widened_query_uses_what_was_already_found():
    ntis = AndSource("ntis", PIGEON, fail_on="조류 퇴치")
    summary = await live({"ntis": ntis}, scorer=TitleScorer(SCORES)).prepare("u", req())
    row = next(s for s in summary.sources if s.source == "ntis")
    assert row.widened_queries == ["비둘기 유입", "비둘기"]  # 실패한 질의부터는 보내지 않는다
    assert (row.status, row.count, row.widened) == (
        "ok",
        2,
        2,
    )  # 침투방지·유입 (퇴치 자료는 못 받음)


async def test_widening_that_would_pass_the_time_limit_is_dropped():
    ntis = AndSource("ntis", [doc("ntis:0", "비둘기 유입 감지 침투방지"), *PIGEON])
    config = cfg().model_copy(update={"overall_timeout_seconds": 1.2, "wait_seconds": 5})
    search = live({"ntis": ntis}, scorer=TitleScorer(SCORES, delay=3.0), config=config)
    summary = await search.prepare("u", req())
    row = next(s for s in summary.sources if s.source == "ntis")
    # 시간 초과로 자료원 전체를 잃지 않는다 — 긴 구 결과는 남는다
    assert (row.status, row.count, row.widened) == ("ok", 1, 0)


async def test_widening_is_skipped_when_the_source_already_took_too_long():
    class Slow(AndSource):
        async def fetch(self, queries, limit):
            if len(self.calls) == 0:
                await asyncio.sleep(0.3)
            return await super().fetch(queries, limit)

    ntis = Slow("ntis", PIGEON)
    summary = await live(
        {"ntis": ntis}, scorer=TitleScorer(SCORES), config=cfg(start_before_seconds=0.1)
    ).prepare("u", req())
    assert len(ntis.calls) == 1
    assert next(s for s in summary.sources if s.source == "ntis").widened == 0


async def test_cached_result_still_says_it_was_widened(tmp_path):
    cache = FileCache(tmp_path / "cache", ttl_sec=3600)
    first = live({"ntis": AndSource("ntis", PIGEON)}, scorer=TitleScorer(SCORES), cache=cache)
    await first.prepare("u", req())
    ntis = AndSource("ntis", PIGEON)
    again = live({"ntis": ntis}, scorer=TitleScorer(SCORES), cache=cache)
    summary = await again.prepare("u", req())
    row = next(s for s in summary.sources if s.source == "ntis")
    assert ntis.calls == [] and row.cached is True
    assert (row.count, row.widened, row.widened_dropped) == (3, 3, None)  # 뺀 건수는 캐시에 없다
    assert row.widened_queries == ["비둘기 유입", "비둘기", "조류 퇴치", "조류"]


async def test_instances_without_widening_keep_their_old_cache(tmp_path):
    cache = FileCache(tmp_path / "cache", ttl_sec=3600)
    plain = live({"ntis": AndSource("ntis", PIGEON)}, scorer=None, cache=cache)
    assert (await plain.prepare("u", req())).sources[1].count == 0  # 빈 결과가 캐시에 들어간다
    ntis = AndSource("ntis", PIGEON)
    wide = live({"ntis": ntis}, scorer=TitleScorer(SCORES), cache=cache)
    summary = await wide.prepare("u", req())
    # 넓히는 인스턴스는 그 빈 캐시를 쓰지 않는다 (배포 전 캐시가 새 동작을 24시간 가리지 않게)
    assert next(s for s in summary.sources if s.source == "ntis").count == 3
    assert len(ntis.calls) == 5
