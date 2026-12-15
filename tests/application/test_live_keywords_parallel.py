"""검색어 만들기 — 외부 모델과 로컬 모델에 동시에 묻는다 (ADR 0085). 외부 모델이 정한 시간 안에
오면 그 결과, 늦거나 실패하면 로컬 결과, 둘 다 실패했을 때만 규칙 검색어. 네트워크·모델 없음."""

from __future__ import annotations

import asyncio
import json
import logging

from rra.application.usecases.live_search import LiveKeywordMaker
from rra.domain.models import ProposalRequest

EXTERNAL = {"ko": ["비둘기 유입 감지", "조류 퇴치 설비"], "en": ["pigeon intrusion detection"]}
LOCAL = {"ko": ["비둘기 퇴치", "역사 위생 관리"], "en": ["bird deterrent"]}


def req() -> ProposalRequest:
    return ProposalRequest(
        title_hint="역사 내 비둘기 유입 관리",
        current_state="승강장에 비둘기가 들어와 위생 민원이 반복됨",
        root_cause="유입 경로를 알지 못함",
        limitation="임시 그물은 효과가 오래가지 않음",
        goal="비둘기 유입 경로를 감지하고 조류 퇴치 설비 기준을 마련함",
    )


class Model:
    """delay 뒤에 answer 를 돌려준다. answer 가 예외면 던진다. 끊긴 요청은 cancelled 로 센다."""

    def __init__(self, answer, delay: float = 0.0):
        self.answer, self.delay = answer, delay
        self.calls = self.cancelled = 0
        self.started_at: float | None = None

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        self.calls += 1
        self.started_at = asyncio.get_running_loop().time()
        try:
            await asyncio.sleep(self.delay)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        if isinstance(self.answer, Exception):
            raise self.answer
        if isinstance(self.answer, str):
            return self.answer
        return json.dumps(self.answer, ensure_ascii=False)


def source_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "live.keywords_source" in r.getMessage()]


async def test_both_models_are_asked_at_the_same_time():
    external, local = Model(EXTERNAL, 0.05), Model(LOCAL, 0.05)
    await LiveKeywordMaker(primary=external, local=local, timeout=1, local_timeout=1)(req())
    assert external.calls == 1 and local.calls == 1
    assert abs(external.started_at - local.started_at) < 0.02  # 차례로가 아니라 함께 시작


async def test_external_answer_in_time_wins_and_the_local_request_is_dropped(caplog):
    caplog.set_level(logging.INFO, logger="rra.live_search")
    external, local = Model(EXTERNAL, 0.02), Model(LOCAL, 0.5)
    found = await LiveKeywordMaker(primary=external, local=local, timeout=1, local_timeout=1)(req())
    assert found.origin == "argon" and found.ko[0] == "비둘기 유입 감지"
    await asyncio.sleep(0)
    assert local.cancelled == 1  # 쓰지 않은 로컬 요청은 끊는다
    assert source_lines(caplog) == []  # 외부 모델 결과를 쓰면 남길 것이 없다


async def test_external_answer_in_time_wins_even_when_local_was_faster():
    external, local = Model(EXTERNAL, 0.08), Model(LOCAL, 0.01)
    found = await LiveKeywordMaker(primary=external, local=local, timeout=1, local_timeout=1)(req())
    assert found.origin == "argon"


async def test_late_external_answer_gives_way_to_the_local_one(caplog):
    caplog.set_level(logging.INFO, logger="rra.live_search")
    external, local = Model(EXTERNAL, 0.5), Model(LOCAL, 0.02)
    loop = asyncio.get_running_loop()
    began = loop.time()
    found = await LiveKeywordMaker(primary=external, local=local, timeout=0.1, local_timeout=1)(
        req()
    )
    assert found.origin == "local" and found.ko[0] == "비둘기 퇴치"
    assert loop.time() - began < 0.3  # 외부 모델을 끝까지 기다리지 않는다
    await asyncio.sleep(0)
    assert external.cancelled == 1
    assert source_lines(caplog) == ["live.keywords_source source=local reason=late"]


async def test_failed_external_call_uses_the_local_answer_without_waiting_out_the_limit(caplog):
    caplog.set_level(logging.INFO, logger="rra.live_search")
    external, local = Model(RuntimeError("boom"), 0.0), Model(LOCAL, 0.05)
    loop = asyncio.get_running_loop()
    began = loop.time()
    found = await LiveKeywordMaker(primary=external, local=local, timeout=5, local_timeout=5)(req())
    assert found.origin == "local"
    assert loop.time() - began < 1
    assert source_lines(caplog) == ["live.keywords_source source=local reason=failed"]


async def test_unreadable_external_answer_counts_as_failed():
    external, local = Model("검색어를 드리겠습니다"), Model(LOCAL, 0.02)
    found = await LiveKeywordMaker(primary=external, local=local, timeout=1, local_timeout=1)(req())
    assert found.origin == "local"


async def test_when_local_fails_the_external_model_gets_more_time():
    """로컬을 쓸 수 없으면 규칙 검색어로 내려가기 전에 외부 모델을 hard_timeout 까지 기다린다."""
    external, local = Model(EXTERNAL, 0.15), Model(RuntimeError("down"), 0.0)
    maker = LiveKeywordMaker(
        primary=external, local=local, timeout=0.05, local_timeout=0.05, hard_timeout=1
    )
    found = await maker(req())
    assert found.origin == "argon"


async def test_rule_words_only_when_both_fail(caplog):
    caplog.set_level(logging.INFO, logger="rra.live_search")
    external, local = Model(RuntimeError("x")), Model(RuntimeError("y"))
    found = await LiveKeywordMaker(primary=external, local=local)(req())
    assert found.origin == "rule" and found.ko
    assert source_lines(caplog) == ["live.keywords_source source=rule reason=failed"]


async def test_rule_words_when_both_are_late(caplog):
    caplog.set_level(logging.INFO, logger="rra.live_search")
    external, local = Model(EXTERNAL, 0.5), Model(LOCAL, 0.5)
    maker = LiveKeywordMaker(
        primary=external, local=local, timeout=0.02, local_timeout=0.04, hard_timeout=0.06
    )
    found = await maker(req())
    assert found.origin == "rule"
    await asyncio.sleep(0)
    assert external.cancelled == 1 and local.cancelled == 1
    assert source_lines(caplog) == ["live.keywords_source source=rule reason=late"]


async def test_local_only_and_external_only_still_work():
    assert (await LiveKeywordMaker(local=Model(LOCAL), local_timeout=1)(req())).origin == "local"
    only = LiveKeywordMaker(primary=Model(EXTERNAL, 0.1), timeout=0.02, hard_timeout=1)
    assert (await only(req())).origin == "argon"  # 로컬이 없으면 외부 모델을 더 기다린다
