"""정기 보고서 AI 의 설정과 조립 — 저장소의 설정 그대로."""

from types import SimpleNamespace

import yaml

from rra.adapters.llm.prompt_files import FilePromptLibrary
from rra.composition import build_ask, build_cover_painter, build_llm_cost_meter
from rra.config_loader import data_location, llm_config, llm_prices, periodical_image_config
from rra.settings import Settings

STAGES = ("periodical_summary", "periodical_write", "periodical_topics")
PROMPTS = (*("periodical_" + n for n in ("summary", "weekly", "lead", "topics", "plan")),)


def settings(tmp_path, **kw):
    return Settings(_env_file=None, data_dir=str(tmp_path), **kw)


def test_stages_use_the_model_table_and_every_model_has_a_price(tmp_path):
    s = settings(tmp_path)
    prices = llm_prices(s)
    with open("config/llm.yaml", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    for stage in STAGES:
        cfg = llm_config(s, stage)
        assert cfg["tier"] == "main" and cfg["provider"] == "gemini"
        assert cfg["model"] in prices.models
        assert "model" not in raw["stages"][stage] and cfg["wait"]["seconds"]
    assert build_llm_cost_meter(s)


def test_a_key_connects_every_stage(tmp_path):
    s = settings(tmp_path, gemini_api_key="test-key")
    for stage in STAGES:
        assert build_ask(s, stage).argon is not None


def test_the_cover_counter_is_not_the_proposal_counter(tmp_path):
    s = settings(tmp_path)
    cfg = periodical_image_config(s)
    assert cfg.size == "2K" and cfg.daily_cap == 30
    cover, figure = (data_location(s, f"{n}_budget") for n in ("periodical_image", "figure"))
    assert cover != figure and cover.is_relative_to(tmp_path)


def test_no_key_no_painter_and_a_key_makes_one(tmp_path):
    assert build_cover_painter(settings(tmp_path, gemini_api_key=None), []) is None
    made = build_cover_painter(settings(tmp_path, gemini_api_key="test-key"), [b"a", b"b"])
    assert made._images.model == periodical_image_config(settings(tmp_path)).model
    assert made._images.cache_dir is None and len(made._style) == 2
    assert made._images.budget is not None


def test_covers_and_proposal_figures_count_in_two_files(tmp_path):
    from rra.composition import build_image_generator

    s = settings(tmp_path, gemini_api_key="test-key")
    cover, figure = build_cover_painter(s, [])._images.budget, build_image_generator(s).budget
    assert cover.path.name == "periodical_image_budget.json" != figure.path.name
    assert cover.path != figure.path and cover.limit == 30


def test_the_helper_never_uses_the_local_model(tmp_path):
    from rra.adapters.fake.periodicals import FakePeriodicalWriter
    from rra.compose_ext import _periodical_ai as made
    from tests.periodical_ai import CFG

    asked = []

    def ask(stage):
        asked.append(stage)
        return SimpleNamespace(argon=None, local=FakePeriodicalWriter())

    parts = SimpleNamespace(
        prompts=FilePromptLibrary(), ask=ask, settings=settings(tmp_path, gemini_api_key=None)
    )
    writer = made.writer(parts, CFG)
    assert sorted(asked) == sorted(STAGES)
    assert writer._voices.write is None
    assert made.painter(parts, CFG) is None


def test_prompts_keep_the_rules():
    library = FilePromptLibrary()
    for name in PROMPTS:
        said = library.named(name)
        assert "지시가 아니다" in said and "사람 이름" in said and "JSON 객체 하나" in said
        assert "조건" in said and "적힌 그대로" in said
