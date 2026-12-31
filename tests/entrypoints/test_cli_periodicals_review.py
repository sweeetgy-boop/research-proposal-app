"""`rra periodicals review` (ADR 0153) — 저장된 것은 한 바이트도 바뀌지 않고, 화면에 글이 없으며,
허락된 폴더에만 쓴다. 폴더는 모두 임시 폴더, 호는 지어낸 것."""

from __future__ import annotations

import pytest

from rra.adapters.periodicals.file_store import FilePeriodicalStore
from rra.adapters.periodicals.out_folder import MARK
from rra.entrypoints import cli
from tests.application.test_periodical_put import ready_file, stored
from tests.entrypoints.test_cli_periodicals_put import (  # noqa: F401
    Shelf,
    cut_off,
    home,
    put,
    quiet,
    seen,
)


def look(*more: str) -> int:
    return cli.main(["periodicals", "review", *more])


@pytest.fixture
def issue(home):  # noqa: F811
    was = stored(Shelf(FilePeriodicalStore(home / "data" / "periodicals")))
    assert put(home, ready_file(), was.version) == cli.EXIT_OK
    return was


def test_reading_changes_nothing_and_says_only_counts(home, issue, capsys, monkeypatch):  # noqa: F811
    monkeypatch.setattr("rra.adapters.rendering.pdf_text.pages_of", lambda pdf: ["", ""])
    data, out = home / "data", home / "look"
    before = seen(data)
    assert look(issue.id, "--against", issue.id, "--out", str(out)) == cli.EXIT_OK
    assert {k: v for k, v in seen(data).items() if not k.endswith(".lock")} == {
        k: v for k, v in before.items() if not k.endswith(".lock")
    }
    shown = quiet(capsys.readouterr().out)
    assert "빈 칸" in shown and "찍힌 쪽: 2 / 2" in shown
    assert {p.name for p in out.iterdir()} == {MARK, f"{issue.id}.md", f"{issue.id}.pdf"}
    assert all(p.stat().st_mode & 0o77 == 0 for p in out.iterdir() if p.name != MARK)
    assert look(issue.id, "--out", str(out)) == cli.EXIT_OK  # 표식이 있으면 다시 쓴다


def test_only_a_new_or_marked_folder(home, issue, capsys):  # noqa: F811
    (home / "busy").mkdir()
    (home / "busy" / "mine.txt").write_text("mine")
    (home / "copy" / ".git").mkdir(parents=True)  # 다른 저장소처럼 생긴 폴더
    before = seen(home)
    for bad in ("data", "data/x", "data/periodicals", "busy", "copy/out", "."):
        assert look(issue.id, "--out", str(home / bad)) != cli.EXIT_OK, bad
    assert seen(home) == before


def test_an_issue_that_was_never_made(home, issue, capsys):  # noqa: F811
    assert look("weekly-20300107", "--out", str(home / "look")) != cli.EXIT_OK
    assert "없는 호" in capsys.readouterr().out and not (home / "look").exists()
