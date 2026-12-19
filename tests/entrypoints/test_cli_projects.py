"""`rra projects migrate` (ADR 0092) — 건수만 출력한다(사용자 폴더 이름·제목 없음).

실제 파일 저장소(임시 폴더)에 지어낸 제안서를 두고 dry-run → 실행 → 되돌리기를 돌린다.
"""

from __future__ import annotations

import json

import pytest

from rra.adapters.runs import FileRunStore
from rra.domain.models import ProposalRequest
from rra.entrypoints import cli
from rra.settings import Settings

USERS = {"staff-aaaaaaaaaaaa": ["가나다 과제", "라마바 과제"], "guest-shared": ["사아자 과제"]}
REQ = dict(current_state="현황", root_cause="원인", limitation="한계", goal="목표")


@pytest.fixture
def runs(tmp_path, monkeypatch):
    root = tmp_path / "runs"
    store = FileRunStore(root)
    for user, titles in USERS.items():
        for title in titles:
            store.create(user, ProposalRequest(**REQ, title_hint=title), ["retrieve"], "2026-12-01")
    (tmp_path / "config").mkdir()
    settings = Settings(
        _env_file=None,
        config_dir=tmp_path / "config",
        runs_dir=root,
        data_dir=tmp_path / "data",
    )
    monkeypatch.setattr("rra.composition.load_settings", lambda: settings)
    return store


def _leaks(out: str) -> list[str]:
    words = [*USERS, *(t for titles in USERS.values() for t in titles), "staff-", "guest-"]
    return [w for w in words if w in out]


def test_dry_run_then_migrate_then_revert_print_counts_only(runs, capsys):
    assert cli.main(["projects", "migrate", "--dry-run"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert (
        "제안서 3건 (사용자 2명)" in out
        and "만들 과제 3건" in out
        and "이미 과제에 든 제안서 0건" in out
    )
    assert _leaks(out) == [] and all(runs.list_projects(u) == [] for u in USERS)

    assert cli.main(["projects", "migrate"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "만든 과제 3건" in out and _leaks(out) == []
    assert [len(runs.list_projects(u)) for u in USERS] == [2, 1]

    assert cli.main(["projects", "migrate"]) == cli.EXIT_OK  # 멱등
    out = capsys.readouterr().out
    assert "만든 과제 0건" in out and "이미 과제에 든 제안서 3건" in out

    # 한 과제의 제목을 고친다 — 되돌리기가 남긴다
    first = runs.list_projects("guest-shared")[0]
    runs.save_project(first.model_copy(update={"title": "고친 이름", "edited": True}))

    assert cli.main(["projects", "migrate", "--revert", "--dry-run"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "지울 과제 2건" in out and "고쳤거나 문서를 더한 과제 1건" in out and _leaks(out) == []
    assert [len(runs.list_projects(u)) for u in USERS] == [2, 1]

    assert cli.main(["projects", "migrate", "--revert"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "지운 과제 2건" in out and "제안서는 그대로" in out and _leaks(out) == []
    assert [len(runs.list_projects(u)) for u in USERS] == [0, 1]
    assert [len(runs.list_runs(u)) for u in USERS] == [2, 1]  # 제안서는 그대로


def test_json_output_is_numbers_only(runs, capsys):
    assert cli.main(["projects", "migrate", "--dry-run", "--json"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert json.loads(out) == {
        "users": 2,
        "proposals": 3,
        "already": 0,
        "created": 3,
        "dry_run": True,
        "unreadable": 0,
    }
    assert _leaks(out) == []
    assert cli.main(["projects", "migrate", "--revert", "--json"]) == cli.EXIT_OK
    body = json.loads(capsys.readouterr().out)
    assert body == {
        "users": 0,
        "removed": 0,
        "kept_touched": 0,
        "kept_user": 0,
        "dry_run": False,
        "unreadable": 0,
    }


def test_unreadable_project_files_are_counted_and_left_alone(runs, capsys):
    assert cli.main(["projects", "migrate"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "읽지 못해" not in out  # 없으면 말하지 않는다
    first = runs.list_projects("guest-shared")[0]
    path = runs.root / "guest-shared" / "_projects" / f"{first.id}.json"
    path.write_text("{깨진 json", encoding="utf-8")
    frozen = path.read_bytes()

    assert cli.main(["projects", "migrate"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "만든 과제 0건" in out and "읽지 못해 건드리지 않은 과제 파일 1건" in out
    assert _leaks(out) == [] and first.id not in out
    assert cli.main(["projects", "migrate", "--revert"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "지운 과제 2건" in out and "읽지 못해 건드리지 않은 과제 파일 1건" in out
    assert path.read_bytes() == frozen


def test_help_tells_the_operator_to_back_up_first(capsys):
    with pytest.raises(SystemExit):
        cli.main(["projects", "migrate", "--help"])
    out = capsys.readouterr().out
    assert "rra db backup" in out and "--revert" in out and "--dry-run" in out
