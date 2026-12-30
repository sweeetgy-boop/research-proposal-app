"""정기 보고서 견주기의 배포 설정과 조립 (ADR 0147) — 부르지 않는다."""

from __future__ import annotations

from types import SimpleNamespace

from pydantic import SecretStr

from rra import composition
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
    assert made._compare._kinds is rules.KINDS
    assert made._compare._ask.local is None and made._rewriter._ask.local is None
    assert made._compare._ask.argon is not None


def test_the_cost_is_measured_once_a_meter_exists():
    """비용을 재는 어댑터(`build_llm_cost_meter`)가 합쳐지면 `cost_meter` 를 잇지 않은 채로는 이
    시험이 실패한다 — 상한이 견주기만 빼고 걸리지 않게."""
    have = hasattr(composition, "build_llm_cost_meter")
    assert (outer.cost_meter(parts(shipped())) is not None) == have
