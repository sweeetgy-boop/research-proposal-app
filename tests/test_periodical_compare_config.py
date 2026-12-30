"""정기 보고서 견주기의 배포 설정과 조립 (ADR 0147) — 부르지 않는다."""

from __future__ import annotations

from types import SimpleNamespace

from pydantic import SecretStr

from rra import composition
from rra.application.ports.llm_cost import LLMCostMeterPort
from rra.application.usecases.compare_sentences import CompareSentences
from rra.compose_ext import _periodical_parts as outer
from rra.config_loader import feature_config, llm_config
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_compare as rules
from rra.settings import Settings

STAGES = ("periodical_compare", "periodical_rewrite")


def shipped():
    return Settings(_env_file=None, gemini_api_key=SecretStr("gemini-test-not-a-real-key"))


def parts(s, fake=False):
    return SimpleNamespace(
        settings=s,
        fake=fake,
        ask=lambda stage: composition.build_ask(s, stage),
        prompts=composition.build_prompt_library(s),
    )


def on(cfg):
    return cfg.model_copy(update={"compare": cfg.compare.model_copy(update={"enabled": True})})


def test_it_is_merged_switched_off():
    cfg = feature_config(shipped(), "periodicals", PeriodicalSettings)
    assert cfg.compare.enabled is False and outer.comparer(parts(shipped()), cfg) is None


def test_both_stages_use_the_main_model():
    for stage in STAGES:
        assert llm_config(shipped(), stage)["tier"] == "main"


def test_the_local_model_never_answers_instead():
    cfg = on(feature_config(shipped(), "periodicals", PeriodicalSettings))
    made = outer.comparer(parts(shipped()), cfg)
    assert isinstance(made._compare, CompareSentences)
    assert made._compare._read is rules.read and made._compare._look_for is rules.LOOK_FOR
    assert made._compare._ask.local is None and made._rewriter._ask.local is None
    assert made._compare._ask.argon is not None


def test_the_cost_of_comparing_is_measured():
    assert isinstance(outer.cost_meter(parts(shipped())), LLMCostMeterPort)
