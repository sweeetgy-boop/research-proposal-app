"""`rra forms list` (ADR 0090) — 등록된 서식과 양식 원본 유무. 원본은 칸 위치만 확인한다."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rra.entrypoints import cli
from rra.settings import Settings
from tests.form_helpers import fake_form

ROOT_CONFIG = Path(__file__).parents[2] / "config"


@pytest.fixture
def settings(tmp_path, monkeypatch):
    s = Settings(_env_file=None, config_dir=ROOT_CONFIG, data_dir=tmp_path)
    monkeypatch.setattr("rra.composition.load_settings", lambda: s)
    return s


def test_forms_list_shows_every_form_and_missing_originals(settings, capsys):
    assert cli.main(["forms", "list"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    lines = out.strip().splitlines()
    assert len(lines) == 11
    assert lines[0].startswith("bylaw_annex02  세칙 별지 제2호서식 「연구과제 제안서」")
    assert "근거 제13조제1항" in lines[0] and "개정 2024.02.19." in lines[0]
    assert "standard_annex02  수행기준 별지 제2호서식" in out
    assert "개정 -" in out  # 개정 표시가 없는 서식은 빈칸
    assert out.count("양식 원본 필요") == 11
    assert lines[-1] == "[forms] 10종 · 양식 원본 필요 10종"


def test_forms_list_json_and_original_found(settings, tmp_path, capsys):
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "standard_annex02_original.hwpx").write_bytes(fake_form())
    assert cli.main(["forms", "list", "--json"]) == cli.EXIT_OK
    rows = {r["id"]: r for r in json.loads(capsys.readouterr().out)}
    assert len(rows) == 10
    review = rows["standard_annex02"]
    assert review["has_original"] is True
    # 가짜 양식에는 이 서식의 칸 머리글이 거의 없다 → 못 찾은 항목을 알린다(조용히 넘어가지 않는다)
    assert "reviewer" in review["unfilled"] and "project_title" not in review["unfilled"]
    assert review["original_status"].startswith("원본 있음 — 칸 확인 필요")
    assert rows["bylaw_annex03"]["original_status"] == "양식 원본 필요"
    assert rows["bylaw_annex03"]["inherits"] == ["proposal"]
