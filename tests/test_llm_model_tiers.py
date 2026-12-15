"""외부 모델 이름표 (ADR 0084) — 모델 이름은 llm.yaml providers.<provider>.models 한 곳에서,
작업(단계)은 `tier` 로 칸을 고른다. 코드에는 모델 이름이 없다."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from rra.config_loader import llm_config, model_labels
from rra.settings import Settings

LLM_YAML = {
    "provider": "mlx",
    "providers": {
        "mlx": {"base_url": "http://127.0.0.1:8080/v1", "model": "local-7b"},
        "gemini": {
            "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
            "models": {
                "main": {"model": "model-big", "label": "큰 모델", "reasoning_effort": "low"},
                "fast": {
                    "model": "model-quick",
                    "label": "빠른 모델",
                    "reasoning_effort": "medium",
                },
            },
        },
    },
    "stages": {
        "compose": {"max_tokens": 2000},
        "review": {"provider": "gemini", "max_tokens": 6000},
        "keywords": {"provider": "gemini", "tier": "fast", "max_tokens": 400},
        "pinned": {"provider": "gemini", "tier": "fast", "model": "model-pinned"},
        "effort": {"provider": "gemini", "reasoning_effort": "high"},
        "nowhere": {"provider": "gemini", "tier": "huge"},
        "local_fast": {"tier": "fast"},
    },
}


def settings_for(tmp_path, data=LLM_YAML) -> Settings:
    (tmp_path / "llm.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return Settings(_env_file=None, config_dir=tmp_path)


def test_a_stage_without_tier_uses_the_main_model(tmp_path):
    cfg = llm_config(settings_for(tmp_path), "review")
    assert (cfg["model"], cfg["served_model"], cfg["tier"]) == ("model-big", "model-big", "main")
    assert cfg["label"] == "큰 모델" and cfg["reasoning_effort"] == "low"


def test_a_stage_picks_its_tier(tmp_path):
    cfg = llm_config(settings_for(tmp_path), "keywords")
    assert (cfg["model"], cfg["served_model"], cfg["tier"]) == (
        "model-quick",
        "model-quick",
        "fast",
    )
    assert cfg["reasoning_effort"] == "medium"  # 모델별 설정도 이름표에서


def test_a_provider_override_gets_the_main_model_of_that_provider(tmp_path):
    """작성 단계(compose)는 기본이 로컬이고, 외부 작성일 때 provider 만 바꿔 부른다."""
    s = settings_for(tmp_path)
    assert llm_config(s, "compose")["model"] == "local-7b"
    assert llm_config(s, "compose")["tier"] is None
    assert llm_config(s, "compose", provider="gemini")["model"] == "model-big"


def test_stage_level_model_and_effort_still_win(tmp_path):
    s = settings_for(tmp_path)
    pinned = llm_config(s, "pinned")
    assert pinned["model"] == "model-pinned" and pinned["served_model"] == "model-pinned"
    assert llm_config(s, "effort")["reasoning_effort"] == "high"


def test_unknown_tier_is_an_error_but_a_tier_on_a_local_stage_is_ignored(tmp_path):
    s = settings_for(tmp_path)
    with pytest.raises(KeyError, match="huge"):
        llm_config(s, "nowhere")
    assert llm_config(s, "local_fast")["model"] == "local-7b"  # 이름표가 없는 provider


def test_changing_one_name_in_the_table_changes_every_stage_of_that_tier(tmp_path):
    data = yaml.safe_load(yaml.safe_dump(LLM_YAML))
    data["providers"]["gemini"]["models"]["main"]["model"] = "model-next"
    s = settings_for(tmp_path, data)
    assert llm_config(s, "review")["model"] == "model-next"
    assert llm_config(s, "compose", provider="gemini")["model"] == "model-next"
    assert llm_config(s, "keywords")["model"] == "model-quick"


def test_labels_for_the_screen_come_from_the_table(tmp_path):
    assert model_labels(settings_for(tmp_path)) == {"main": "큰 모델", "fast": "빠른 모델"}
    plain = {**LLM_YAML, "providers": {"mlx": LLM_YAML["providers"]["mlx"]}}
    assert model_labels(settings_for(tmp_path, plain)) == {}


def test_a_table_without_labels_falls_back_to_model_names(tmp_path):
    data = yaml.safe_load(yaml.safe_dump(LLM_YAML))
    del data["providers"]["gemini"]["models"]["fast"]["label"]
    assert model_labels(settings_for(tmp_path, data))["fast"] == "model-quick"


# ── 저장소 설정 ────────────────────────────────────────────
def test_shipped_config_names_external_models_only_in_the_table():
    s = Settings(_env_file=None)
    gemini = yaml.safe_load(Path("config/llm.yaml").read_text(encoding="utf-8"))["providers"][
        "gemini"
    ]
    assert "model" not in gemini and "served_model" not in gemini  # 이름표만 쓴다
    names = {t["model"] for t in gemini["models"].values()}
    for stage in ("review", "keywords", "judge", "diagnose", "recommend", "brief", "differentiate"):
        assert llm_config(s, stage)["model"] in names
    assert llm_config(s, "compose", provider="gemini")["model"] == gemini["models"]["main"]["model"]
    # 종료된 모델 이름이 설정에 남아 있지 않다 (2026-12-15 종료 — 자동 연결에 맡기지 않는다)
    assert "gemini-4-argon" not in names
    for stage in ("keywords", "judge", "diagnose"):
        assert llm_config(s, stage)["tier"] == "fast"
    # 2026-12-15 측정 결과 짧은 작업도 Carbon (fast 칸 = main 과 같은 모델, 바꿀 때는 이 칸만)
    assert (
        gemini["models"]["fast"]["model"] == gemini["models"]["main"]["model"] == "gemini-4-carbon"
    )
    assert llm_config(s, "review")["tier"] == "main"


def test_no_external_model_name_is_written_in_the_code():
    """모델 이름은 설정에만 둔다 — 코드(src)에 gemini-<숫자>… 꼴의 이름이 없어야 한다."""
    pattern = re.compile(r"gemini-\d[\w.\-]*")
    hits = []
    for path in Path("src/rra").rglob("*.py"):
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                hits.append(f"{path}:{no}")
    assert hits == []
