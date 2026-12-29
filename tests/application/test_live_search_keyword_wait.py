"""검색어 만들기 대기 (ADR 0083) — 모델이 늦어도 규칙 검색어로 내려가지 않고, 검색어가 늦게 나와도
자료원 검색 결과를 기다린다. 네트워크·모델 없음(느린 가짜 모델)."""

from __future__ import annotations

import asyncio
import json

from rra.adapters import system
from rra.adapters.runs import AsyncioTaskRunner
from rra.application.usecases.live_search import LiveKeywordMaker, LiveSearch
from rra.domain.models import Document, ProposalRequest
from rra.domain.models.live_search import LiveKeywordConfig, LiveSearchConfig, LiveSourceConfig
from tests.fakes import InMemoryRepository

KW = {"ko": ["비둘기 유입 감지", "조류 퇴치 설비"], "en": ["pigeon intrusion detection"]}


def req() -> ProposalRequest:
    return ProposalRequest(
        title_hint="역사 내 비둘기 유입 관리",
        current_state="승강장에 비둘기가 들어와 위생 민원이 반복됨",
        root_cause="유입 경로를 알지 못함",
        limitation="임시 그물은 효과가 오래가지 않음",
        goal="비둘기 유입 경로를 감지하고 조류 퇴치 설비 기준을 마련함",
    )


class SlowLLM:
    def __init__(self, delay: float):
        self.delay, self.calls = delay, 0

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        self.calls += 1
        await asyncio.sleep(self.delay)
        return json.dumps(KW, ensure_ascii=False)


class OneDoc:
    source, lang = "ntis", "ko"

    def __init__(self, delay: float = 0.0):
        self.delay = delay

    async def fetch(self, queries, limit):
        await asyncio.sleep(self.delay)
        return [
            Document(
                doc_id="ntis:1",
                source="ntis",
                doc_type="rnd_project",
                title="비둘기 유입 감지 장치",
                abstract="비둘기 유입 감지 장치에 관한 과제.",
                text_basis="abstract",
            )
        ]


def cfg(wait: float) -> LiveSearchConfig:
    sources = {
        "ntis": LiveSourceConfig(top_n=30),
        "scienceon": LiveSourceConfig(enabled=False),
        "openalex": LiveSourceConfig(enabled=False),
        "kipris_kr": LiveSourceConfig(enabled=False),
    }
    return LiveSearchConfig(enabled=True, cache_hours=0, wait_seconds=wait, sources=sources)


def test_default_keyword_timeouts_follow_the_parallel_plan():
    # ADR 0085: 외부 모델을 기다리는 시간(timeout)은 짧게, 로컬은 시작부터 local_timeout 까지,
    # 로컬을 쓸 수 없을 때만 외부 모델을 hard_timeout 까지 더 기다린다
    k = LiveKeywordConfig()
    assert k.timeout_seconds < k.local_timeout_seconds <= k.hard_timeout_seconds
    maker = LiveKeywordMaker()
    assert maker.timeout < maker.local_timeout <= maker.hard_timeout
    assert maker.max_seconds() == 0  # 모델이 없으면 기다릴 것이 없다
    both = LiveKeywordMaker(primary=SlowLLM(0), local=SlowLLM(0), timeout=3, local_timeout=5)
    assert both.max_seconds() == both.hard_timeout
    assert LiveKeywordMaker(local=SlowLLM(0), local_timeout=5).max_seconds() == 5


async def test_a_model_slower_than_the_old_limit_still_gives_model_keywords():
    slow = SlowLLM(0.05)
    maker = LiveKeywordMaker(primary=slow, timeout=0.5)
    found = await maker(req())
    assert found.origin == "argon" and found.ko[0] == "비둘기 유입 감지"


async def test_keywords_fall_back_to_rule_words_only_after_both_models_time_out():
    maker = LiveKeywordMaker(
        primary=SlowLLM(0.3),
        local=SlowLLM(0.3),
        timeout=0.05,
        local_timeout=0.05,
        hard_timeout=0.05,
    )
    found = await maker(req())
    assert found.origin == "rule" and found.ko


async def test_waiting_does_not_count_the_time_spent_making_keywords():
    """검색어에 0.3초, 검색에 0.1초 — 기다리는 상한(0.2초)은 검색에만 쓴다. 종전에는 검색어 시간이
    상한을 다 써서 실시간 검색 결과 없이(pending) 표가 나갔다."""
    maker = LiveKeywordMaker(primary=SlowLLM(0.3), timeout=2.0)
    live = LiveSearch(
        cfg(0.2),
        InMemoryRepository(),
        AsyncioTaskRunner(),
        sources={"ntis": OneDoc(delay=0.1)},
        keywords=maker,
        wall_clock=system.unix_time,
    )
    summary = await live.prepare("u", req())
    assert summary.status == "done" and summary.doc_ids == ["ntis:1"]
    assert summary.keywords.origin == "argon"


async def test_waiting_still_stops_at_the_limit_when_the_search_itself_is_slow():
    maker = LiveKeywordMaker(primary=SlowLLM(0.01), timeout=2.0)
    live = LiveSearch(
        cfg(0.05),
        InMemoryRepository(),
        AsyncioTaskRunner(),
        sources={"ntis": OneDoc(delay=0.4)},
        keywords=maker,
        wall_clock=system.unix_time,
    )
    session = live.start("u", req())
    summary = await live.wait(session)
    assert summary.status == "pending" and summary.doc_ids == []
    await session.done.wait()  # 뒤에서 끝까지 돈다


async def test_an_explicit_wait_limit_is_kept_as_it_is():
    maker = LiveKeywordMaker(primary=SlowLLM(0.3), timeout=2.0)
    live = LiveSearch(
        cfg(5.0),
        InMemoryRepository(),
        AsyncioTaskRunner(),
        sources={"ntis": OneDoc()},
        keywords=maker,
        wall_clock=system.unix_time,
    )
    session = live.start("u", req())
    summary = await live.wait(session, timeout=0.02)  # 부른 쪽이 정한 상한은 그대로
    assert summary.status == "pending"
    await session.done.wait()
