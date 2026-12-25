"""[4] config/live_search.yaml 로더 — 저장소 설정·파일 없음(꺼짐)·모르는 키·캐시 경로."""

from __future__ import annotations

import pytest

from rra.config_loader import data_location, live_search_config
from rra.settings import Settings


def test_repo_config_is_on_with_four_sources():
    """2026-11-09 KIPRIS 키 투입 뒤 kipris_kr(국내 특허, top_n 20) 추가 — 나머지 셋은 종전."""
    cfg = live_search_config(Settings(_env_file=None))
    assert cfg.enabled is True and cfg.fake_mode is False
    assert cfg.enabled_sources() == ["scienceon", "ntis", "openalex", "kipris_kr"]
    # 2026-12-14 전체 제한·기다리는 상한 15 → 25: 넓힌 검색어로 다시 찾는 시간 (ADR 0080)
    assert cfg.per_source_timeout_seconds == 10 and cfg.overall_timeout_seconds == 25
    assert cfg.wait_seconds == 25 and cfg.cache_hours == 24
    assert all(cfg.source(n).top_n == 30 for n in ("scienceon", "ntis", "openalex"))
    assert cfg.source("kipris_kr").top_n == 20 and cfg.source("kipris_kr").max_requests == 3
    assert cfg.keywords.stage == "keywords"  # llm.yaml stages.keywords (ADR 0084)


def test_repo_config_widens_sparse_sources_and_composition_gives_a_scorer_only_when_real():
    """넓힌 검색어(ADR 0080) — 설정은 켜져 있고, 거를 재순위 모델이 없는 가짜 모드는 넓히지
    않는다."""
    from rra.composition import build_live_search

    w = live_search_config(Settings(_env_file=None)).widen
    assert w.enabled is True and (w.min_results, w.max_queries, w.per_query) == (10, 4, 10)
    assert (w.weak_ratio, w.min_score) == (0.1, 0.02) and "역사" in w.skip_terms
    assert live_search_config(Settings(_env_file=None)).source("scienceon").widen_queries == 2
    # 저장소는 쓰지 않는다 — 임베딩 패키지가 없는 곳(CI)에서도 돌게 넣어 준다
    fake = build_live_search(Settings(_env_file=None, fake_llm=True), repo=object())
    assert fake.scorer is None and fake._widen_on() is False


def test_missing_file_is_off_and_unknown_key_rejected(tmp_path):
    settings = Settings(_env_file=None, config_dir=tmp_path, data_dir=tmp_path / "data")
    assert live_search_config(settings).enabled is False
    (tmp_path / "live_search.yaml").write_text("enabled: true\nbogus: 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="bogus"):
        live_search_config(settings)


def test_cache_dir_under_data_dir(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    assert data_location(settings, "live_search_cache") == tmp_path / "data/cache/live_search"


def test_kipris_daily_cap_in_repo_config():
    cfg = live_search_config(Settings(_env_file=None))
    assert cfg.source("kipris_kr").daily_cap == 2000
    assert cfg.source("scienceon").daily_cap is None  # 다른 자료원은 상한 없음(종전)
