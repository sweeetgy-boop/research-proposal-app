"""대기 상한 초과(Stalled, ADR 0089) 뒤의 대체 경로 — 판정은 로컬·규칙, 작성은 로컬(사유 timeout),
최종 검토는 검토 없이 마무리 가능 + 화면 안내."""

import asyncio
import time

import pytest

from rra.application.ports import Stalled
from rra.application.usecases.argon_first import call_failure, reason_label
from rra.application.usecases.generate_proposal import remote_failure_reason
from rra.application.usecases.judge_sameness import SameJudge
from rra.application.usecases.review_draft import ReviewStalled
from rra.domain.models import OverlapAlert, ProposalRequest
from rra.domain.rules import writer as writer_rules
from rra.domain.rules.precheck_view import judgment_message, judgment_stalled
from rra.entrypoints.views import judgment_payload

REQ = ProposalRequest(
    current_state="궤도 틀림", root_cause="노반", limitation="임계치", goal="예측"
)


class StallLLM:
    def __init__(self):
        self.calls = 0

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False):
        self.calls += 1
        raise Stalled("대기 상한 초과")


class SlowLLM:
    def __init__(self, delay: float, answer: str = "{}"):
        self.delay = delay
        self.answer = answer

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False):
        await asyncio.sleep(self.delay)
        return self.answer


class AnswerLLM:
    def __init__(self, answer: str):
        self.answer = answer

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False):
        return self.answer


def _alerts():
    return [
        OverlapAlert(doc_id="own:p1", title="과제 1", tier="own", similarity=0.9, blocking=True),
        OverlapAlert(doc_id="own:p2", title="과제 2", tier="own", similarity=0.85, blocking=False),
    ]


def _verdicts(ids):
    import json

    return json.dumps(
        {"items": [{"doc_id": i, "verdict": "different", "reason": "다름"} for i in ids]},
        ensure_ascii=False,
    )


async def test_judge_falls_back_to_local_when_ai_stalls_and_says_why():
    alerts = _alerts()
    judge = SameJudge(primary=StallLLM(), local=AnswerLLM(_verdicts(["own:p1", "own:p2"])))
    _, info = await judge(REQ, alerts)
    assert info.judged_by == "local" and "argon:stall" in info.errors
    payload = judgment_payload(info)
    assert payload["stalled"] is True and "늦어" in payload["message"]


async def test_judge_uses_rules_when_local_runs_past_the_total_deadline():
    judge = SameJudge(primary=StallLLM(), local=SlowLLM(5.0), deadline_seconds=0.05)
    _, info = await judge(REQ, _alerts())
    assert info.status == "rule_fallback" and "local:stall" in info.errors
    assert "늦어" in judgment_message(info.status, info.judged_by, stalled=True)


def test_judgment_stalled_only_for_ai_stall():
    assert judgment_stalled(["argon:stall"]) and not judgment_stalled(["argon:error"])
    assert not judgment_stalled(None)


def test_writer_and_argon_first_record_timeout_for_stalls():
    assert remote_failure_reason(Stalled()) == "timeout"
    assert call_failure(Stalled()) == "timeout"
    assert "timeout" in writer_rules.REASONS
    assert reason_label("timeout") == "응답 지연 (대기 상한 초과)"


async def test_review_deadline_covers_all_split_calls():
    from rra.application.usecases.review_draft import ReviewDraft

    r = ReviewDraft.__new__(ReviewDraft)  # _complete 만 본다
    r.llm = SlowLLM(5.0)
    r.deadline_seconds = 0.05

    class P:
        def review(self):
            return "s"

    r.prompts = P()
    with pytest.raises(ReviewStalled):
        await r._complete("p", time.monotonic())
    # 이미 상한을 다 쓴 뒤의 다음 조각은 보내지도 않는다
    r.llm = StallLLM()
    with pytest.raises(ReviewStalled):
        await r._complete("p", time.monotonic() - 1.0)
    assert r.llm.calls == 0


async def test_transport_timeout_inside_the_deadline_is_not_a_stall():
    from rra.application.usecases.review_draft import ReviewDraft

    class Boom:
        async def complete(self, *a, **k):
            raise TimeoutError("연결 무응답")

    r = ReviewDraft.__new__(ReviewDraft)
    r.llm = Boom()
    r.deadline_seconds = 30.0

    class P:
        def review(self):
            return "s"

    r.prompts = P()
    with pytest.raises(TimeoutError) as info:
        await r._complete("p", time.monotonic())
    assert not isinstance(info.value, ReviewStalled)


def test_flow_says_final_review_stalled_only_after_it_stopped():
    from types import SimpleNamespace

    from rra.entrypoints.views import flow_summary

    def state(error, status):
        return SimpleNamespace(review_error=error, status=status)

    assert flow_summary(state("LLMStalled", "editing"), False)["review_stalled"] is True
    assert flow_summary(state("ReviewStalled", "drafted"), False)["review_stalled"] is True
    assert flow_summary(state("LLMStalled", "final_reviewing"), False)["review_stalled"] is False
    assert flow_summary(state("ReviewParseFailed", "editing"), False)["review_stalled"] is False
    assert flow_summary(state(None, "editing"), False)["review_stalled"] is False
