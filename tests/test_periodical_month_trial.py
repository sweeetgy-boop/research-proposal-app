"""월간 시험 도구 — 가짜 모드로 끝까지, 이어 돌리기, 상한, 폴더 거절. 폴더는 모두 임시 폴더다."""

import json

import pytest

from rra.adapters.periodicals.out_folder import MARK
from rra.domain.models.periodical import Issue
from rra.settings import Settings
from tests.tools import periodical_month_trial as tool


@pytest.fixture(autouse=True)
def _no_env(monkeypatch, tmp_path):
    ours = Settings(_env_file=None, data_dir=str(tmp_path / "app"))
    monkeypatch.setattr(tool, "load_settings", lambda: ours)
    (tmp_path / "app").mkdir()


def run(tmp_path, *more, data="data", out="out"):
    args = ["--month", "2026-11", "--fake", "--data", str(tmp_path / data)]
    return tool.main([*args, "--out", str(tmp_path / out), *more])


def _issue(tmp_path) -> Issue:
    path = tmp_path / "data/periodicals/monthly-202611/issue.json"
    return Issue.model_validate_json(path.read_text(encoding="utf-8"))


def _done(tmp_path) -> list[str]:
    return json.loads((tmp_path / "data" / tool.STATE).read_text(encoding="utf-8"))["done"]


def test_steps_go_on_where_they_stopped(tmp_path, capsys):
    assert run(tmp_path, "--until", "write") == 0
    assert _done(tmp_path) == list(tool.STEPS[:3])
    before = _issue(tmp_path)
    assert run(tmp_path) == 0
    assert _done(tmp_path) == list(tool.STEPS)
    issue = _issue(tmp_path)
    assert issue.items == before.items and issue.layout == "research6"
    assert issue.studies and len(issue.content.implications.rows) == 3
    assert not any(r.checked for r in issue.content.implications.rows)  # 확인은 사람이 한다
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == [MARK, "monthly-202611.pdf"]
    shown = capsys.readouterr().out
    texts = [i.title for i in (*issue.items, *issue.studies)]
    texts += [r.title for r in issue.content.implications.rows] + [issue.cover.title]
    assert not any(t and t in shown for t in texts)  # 글은 찍지 않는다


def test_a_reached_cost_or_time_stops(tmp_path, capsys):
    assert run(tmp_path, "--limit-usd", "0.065") == 2
    assert "비용 상한" in capsys.readouterr().err
    assert "topics" not in _done(tmp_path)
    assert run(tmp_path, "--limit-minutes", "0.00001", "--again", "find") == 2
    assert "시간 상한" in capsys.readouterr().err


def _tree(tmp_path) -> dict:
    return {p: p.read_bytes() if p.is_file() else b"" for p in tmp_path.rglob("*")}


def test_only_new_or_marked_folders_are_used(tmp_path):
    """운영처럼 생긴 지어낸 폴더로 — 거절한 뒤에는 아무것도 달라지지 않는다."""
    copy = tmp_path / "copy"  # 이 저장소와 다른 사본
    (copy / ".git").mkdir(parents=True)
    for name in ("copy/data/auth", "live/auth", "live/empty", "empty"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "live/rra.sqlite").write_bytes(b"live")
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy/report.pdf").write_bytes(b"mine")
    (tmp_path / "file").write_bytes(b"mine")
    for link, to in {"to_live": "live", "to_copy": "copy/data", "to_app": "app"}.items():
        (tmp_path / link).symlink_to(tmp_path / to)
    before = _tree(tmp_path)
    bad = ["app", "app/x", "copy", "copy/data", "copy/data/x", "live", "live/x", "live/empty"]
    bad += ["to_live", "to_live/x", "to_copy/x", "to_app/x", "busy", "file", "."]
    for name in bad:
        assert run(tmp_path, data=name) == 2, name
        assert run(tmp_path, out=name) == 2, name
    assert run(tmp_path, out="data/x") == 2  # 두 폴더가 겹친다
    assert _tree(tmp_path) == before
    assert run(tmp_path, "--until", "find", data="empty") == 0
    assert run(tmp_path, "--until", "plan", data="empty") == 0  # 표식이 있으면 다시 쓴다


def test_another_month_does_not_mix(tmp_path):
    assert run(tmp_path, "--until", "find") == 0
    assert tool.main(["--month", "2026-10", "--fake", "--data", str(tmp_path / "data"),
                      "--out", str(tmp_path / "out")]) == 2  # fmt: skip
