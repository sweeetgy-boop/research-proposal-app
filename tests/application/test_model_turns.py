"""이름표를 나눈 단계의 대신하기 (ADR 0146) — 언제 main 이 대신하는지, 누가 답했는지의 기록.

모델은 모두 가짜다. 가벼운 모델 = light, 대신하는 모델 = main."""

from __future__ import annotations

import json
import logging

import pytest

from rra.application.ports.auth import BudgetExhausted
from rra.application.ports.llm import RateLimited, Stalled
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.figures import FigureConfig, MakeFigures
from tests.fakes import FakeFigureRenderer, FakeImageGenerator, FakeLLM, FakePromptLibrary
from tests.figure_v2_helpers import AS_IS, CATALOG, REQ, SECTIONS, SNAP, RoutingLLM, picks

LIGHT = {"tier": "light", "model": "m-light", "backup": False}
MAIN = {"tier": "main", "model": "m-main", "backup": True}


class Raises:
    def __init__(self, exc: Exception):
        self.exc, self.calls = exc, 0

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False):
        self.calls += 1
        raise self.exc


def check(raw: str):
    """good → 쓸 답, filtered·empty → 남은 것 없음, weak → 보일 결과는 있지만 쓸 것 없음."""
    if raw in ("filtered", "empty"):
        return None, raw
    if raw == "weak" or raw == "weak-main":
        return raw, "filtered"
    return (raw, None) if raw.startswith("good") else (None, "invalid")


def split(light, main, local=None) -> ArgonFirst:
    return ArgonFirst(
        local,
        light,
        argon_model="m-light",
        local_model="m-local",
        tier="light",
        backup=main,
        backup_model="m-main",
        backup_tier="main",
        stage="slides",
    )


async def test_light_answers_and_main_is_not_called():
    main, local = FakeLLM(["good"]), FakeLLM(["good"])
    res = await split(FakeLLM(["good"]), main, local).ask("p", system="s", check=check)
    assert (res.value, res.made_by, res.model) == ("good", LIGHT, "m-light")
    assert main.calls == local.calls == [] and res.fallback is False


@pytest.mark.parametrize("answers", [["filtered"], ["empty"], ["weak"], ["x", "x"]])
async def test_main_takes_over_once_when_nothing_is_usable(answers, caplog):
    """규칙에 모두 걸림·빈 답·쓸 것 없는 결과·교정 뒤에도 형식 오류."""
    caplog.set_level(logging.INFO)
    main, local = FakeLLM(["good-main"]), FakeLLM(["good"])
    res = await split(FakeLLM(answers), main, local).ask("비밀 글", system="s", check=check)
    assert (res.value, res.made_by, res.reason) == ("good-main", MAIN, None)
    assert len(main.calls) == 1 and local.calls == []
    assert res.fallback is False  # 로컬이 아니라 외부 모델이 대신했다
    assert res.remote_calls == res.calls == len(answers) + 1
    assert "model_turns.handed_over stage=slides tier=light" in caplog.text
    assert "tier=main model=m-main backup=True" in caplog.text
    assert "비밀 글" not in caplog.text and "good-main" not in caplog.text


@pytest.mark.parametrize("exc", [TimeoutError(), RateLimited("x"), Stalled("x"), RuntimeError("x")])
async def test_main_takes_over_on_errors_limits_and_silence(exc):
    light, main = Raises(exc), FakeLLM(["good"])
    res = await split(light, main).ask("p", system="s", check=check)
    assert res.value == "good" and res.made_by == MAIN and light.calls == 1


async def test_local_is_asked_only_when_both_remote_models_fail():
    local = FakeLLM(["good"])
    res = await split(Raises(RateLimited("x")), Raises(BudgetExhausted("x")), local).ask(
        "p", system="s", check=check
    )
    assert res.value == "good" and res.fallback is True and res.model == "m-local"
    assert res.made_by == {"tier": "local", "model": "m-local", "backup": False}


async def test_a_settled_answer_is_kept_when_main_fails():
    """가벼운 모델이 답은 했다 — main 이 오류여도 로컬까지 내려가지 않는다."""
    local = FakeLLM(["good"])
    res = await split(FakeLLM(["filtered"]), Raises(TimeoutError()), local).ask(
        "p", system="s", check=check
    )
    assert (res.value, res.reason, res.made_by) == (None, "filtered", LIGHT)
    weak = await split(FakeLLM(["weak"]), FakeLLM(["filtered"]), local).ask(
        "p", system="s", check=check
    )
    assert (weak.value, weak.reason, weak.made_by) == ("weak", None, LIGHT)
    both = await split(FakeLLM(["weak"]), FakeLLM(["weak-main"]), local).ask(
        "p", system="s", check=check
    )
    assert (both.value, both.made_by) == ("weak-main", MAIN)
    assert local.calls == []


async def test_without_a_backup_nothing_changes():
    """나누지 않은 단계는 종전 그대로 — 쓸 것 없는 답도 그대로 돌려주고 로컬에 묻지 않는다."""
    local = FakeLLM(["good"])
    res = await ArgonFirst(local, FakeLLM(["weak"])).ask("p", system="s", check=check)
    assert res.value == "weak" and local.calls == []
    res = await ArgonFirst(local, FakeLLM(["filtered"])).ask("p", system="s", check=check)
    assert res.value is None and res.reason == "filtered" and local.calls == []
    nothing = await ArgonFirst(None, Raises(TimeoutError())).ask("p", system="s", check=check)
    assert nothing.reason == "error" and nothing.made_by is None


# ── 그림 명세 ─────────────────────────────────────────────
def figures(light, main, local) -> MakeFigures:
    return MakeFigures(
        local,
        FakePromptLibrary(),
        FakeFigureRenderer(),
        images=FakeImageGenerator(),
        argon=light,
        argon_model="m-light",
        tier="light",
        backup=main,
        backup_model="m-main",
        backup_tier="main",
        config=FigureConfig(),
        catalog=CATALOG,
    )


async def test_figure_spec_rejected_by_the_rules_is_written_by_main():
    bad = {**AS_IS, "solution": "드론 자율 비행 점검"}  # 초안에 없는 글자 — 교정 뒤에도 거절
    light, main = RoutingLLM(specs={"as_is_to_be": bad}), RoutingLLM()
    local = RoutingLLM()
    got = await figures(light, main, local).make_spec(
        "as_is_to_be", "objective", SECTIONS, REQ, SNAP
    )
    assert got.spec is not None and got.model == "m-main" and got.fallback is False
    assert got.calls == 3 and local.prompts_for("[그림 명세") == []


async def test_figure_spec_by_light_records_the_light_model():
    main = RoutingLLM()
    got = await figures(RoutingLLM(), main, RoutingLLM()).make_spec(
        "as_is_to_be", "objective", SECTIONS, REQ, SNAP
    )
    assert got.model == "m-light" and main.prompts_for("[그림 명세") == []


async def test_no_technique_from_light_is_asked_again_but_an_empty_pick_stays_valid():
    none = json.loads(picks()) if isinstance(picks(), str) else picks()
    uc = figures(RoutingLLM(picks=none), RoutingLLM(picks=picks("swot")), RoutingLLM())
    got, reason, model = await uc.pick_techniques(SECTIONS, REQ, SNAP)
    assert [p.technique for p in got.picks] == ["swot"] and model == "m-main"
    uc = figures(RoutingLLM(picks=none), RoutingLLM(picks=none), RoutingLLM(picks=picks("swot")))
    got, reason, model = await uc.pick_techniques(SECTIONS, REQ, SNAP)
    assert got is not None and got.picks == [] or list(got.picks) == []
    assert reason is None and model == "m-main"
