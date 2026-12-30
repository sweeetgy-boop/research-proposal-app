"""`config/periodicals.yaml sources` 와 조립 (ADR 0147) — 켜진 줄은 모두 만들어진다."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
import yaml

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
