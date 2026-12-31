"""`config/periodicals.yaml sources` 와 조립 (ADR 0147) — 켜진 줄은 모두 만들어진다."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from rra.adapters.sources.periodical._source import PeriodicalSource
from rra.compose_ext import _periodical_parts, periodicals
from rra.compose_ext._periodical_sources import periodical_sources
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.settings import Settings

ROOT = Path(__file__).parents[1]
CODE = ROOT / "src/rra/adapters/sources/periodical"


@pytest.fixture
def cfg():
    return PeriodicalSettings.model_validate(
        yaml.safe_load((ROOT / "config/periodicals.yaml").read_text(encoding="utf-8"))
    )


@pytest.fixture
def settings():
    return Settings(_env_file=None, config_dir=ROOT / "config")


def test_every_source_that_is_on(cfg, settings):
    built = periodical_sources(settings, cfg)
    assert [s.id for s in built] == [s.id for s in cfg.sources if s.enabled]
    assert {lane for s in built for lane in s.lanes} == {lane.id for lane in cfg.lanes}
    for source in built:
        assert source.client.allowed == set(source.hosts), source.id
        assert source.seconds == cfg.find.seconds_per_source


def test_the_desk_gets_the_real_sources(cfg, settings, tmp_path, monkeypatch):
    """가짜 모드가 아니면 설정에서 켠 자료원이 그대로 이어진다."""
    monkeypatch.setattr(_periodical_parts, "writer", lambda parts, cfg: object())
    for name in ("studies", "implied"):
        monkeypatch.setattr(_periodical_parts, name, lambda *a, **k: None)
    monkeypatch.setattr(_periodical_parts, "printing", lambda parts, cfg: (None, None, None))
    parts = SimpleNamespace(
        fake=False,
        settings=settings,
        feature_config=lambda name, model: cfg.model_copy(update={"enabled": True}),
        data_dir=lambda name: tmp_path / name,
        tasks=None,
        clock=None,
        today=None,
        new_token=None,
    )
    desk = periodicals.build(parts)
    assert list(desk.sources) == [s.id for s in cfg.sources if s.enabled]
    assert all(isinstance(s, PeriodicalSource) for s in desk.sources.values())


def test_waiting_for_the_owner(cfg):
    off = {s.id for s in cfg.sources if not s.enabled}
    assert off == {"korail", "uic"}


def test_unknown_adapter(cfg, settings):
    row = cfg.sources[0].model_copy(update={"adapter": "nowhere"})
    with pytest.raises(ValueError, match="nowhere"):
        periodical_sources(settings, cfg.model_copy(update={"sources": (row,)}))
    off = row.model_copy(update={"enabled": False})
    assert periodical_sources(settings, cfg.model_copy(update={"sources": (off,)})) == []


def test_nothing_is_written_down():
    """받은 글을 파일에 적는 부름이 없다 — 첨부를 자식에 넘기는 이름 없는 임시 파일 하나뿐."""
    writers = {"open", "write", "write_text", "write_bytes", "mkdir", "dump", "NamedTemporaryFile"}
    found = {
        (path.name, name)
        for path in CODE.glob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and (name := getattr(node.func, "attr", getattr(node.func, "id", ""))) in writers
    }
    assert found == {("_attachments.py", "write")}
