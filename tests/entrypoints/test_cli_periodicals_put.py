"""`rra periodicals put` (ADR 0151) — 임시 폴더의 파일 보관함에 지어낸 호를 넣는다.
출력에 글이 없다."""

from __future__ import annotations

import logging

import pytest

from rra.adapters.fake.periodicals import (
    FakePeriodicalHwpx,
    FakePeriodicalPages,
    FakePeriodicalPrinter,
)
from rra.adapters.periodicals.file_store import FilePeriodicalStore
from rra.compose_ext import _periodical_parts as outer
from rra.entrypoints import cli
from tests.application.test_periodical_put import ready_file, stored
from tests.entrypoints.test_periodical_real_assembly import cut_off, real  # noqa: F401


class Shelf:
    def __init__(self, store):
        self.store = store


@pytest.fixture
def home(tmp_path, monkeypatch, cut_off, request):  # noqa: F811
    settings = real(tmp_path)
    path = settings.config_dir / "periodicals.yaml"
    text = path.read_text("utf-8")
    # 저장소의 스위치가 켜져 있든 꺼져 있든 이 시험은 켠 채로 돈다
    kept = "".join(x for x in text.splitlines(True) if not x.startswith("  research:"))
    assert kept.count("  for_new: false\n") == 1
    path.write_text(kept.replace("  for_new: false\n", "  for_new: false\n  research: true\n"))
    monkeypatch.setattr("rra.composition.load_settings", lambda: settings)
    fakes = (FakePeriodicalPages(), FakePeriodicalPrinter(), FakePeriodicalHwpx())
    monkeypatch.setattr(outer, "printing", lambda parts, cfg: fakes)
    return tmp_path


def seen(root) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def put(home, issue, base: int, *more: str) -> int:
    path = home / "in.json"
    path.write_text(issue.model_dump_json(), "utf-8")
    return cli.main(["periodicals", "put", str(path), "--base", str(base), *more])


WORDS = ("역은", "장비", "지어낸", "가상대학교", "다뤘다")


def quiet(text: str) -> str:
    assert not [w for w in WORDS if w in text], text
    return text


def test_try_then_put_then_refuse(home, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    root = home / "data" / "periodicals"
    store = FilePeriodicalStore(root)
    was = stored(Shelf(store))
    before = seen(root)

    assert put(home, ready_file(), was.version, "--dry-run") == cli.EXIT_OK
    assert "아무것도 저장하지 않았습니다" in quiet(capsys.readouterr().out)
    assert seen(root) == before

    assert put(home, ready_file("장비 8대를 분석했다."), was.version) != cli.EXIT_OK
    assert "검사에 걸린 칸" in quiet(capsys.readouterr().out)
    assert {k: v for k, v in seen(root).items() if v} == {k: v for k, v in before.items() if v}

    assert put(home, ready_file(), was.version) == cli.EXIT_OK
    out = quiet(capsys.readouterr().out)
    assert f"버전 {was.version + 1} 초안" in out and "연구 자료 2건" in out
    now = store.get(was.id)
    assert (now.version, now.status, now.layout) == (was.version + 1, "draft", "research6")
    assert store.draft(was.id, was.version) == was

    after = seen(root)
    assert put(home, ready_file(), was.version) != cli.EXIT_OK  # 앞의 버전을 적었다
    with_lock = store.claim(was.id)
    assert put(home, ready_file(), now.version) != cli.EXIT_OK
    assert "만드는 중" in quiet(capsys.readouterr().out)
    with_lock.release()
    store.save(now.model_copy(update={"status": "fixed"}), base_version=now.version)
    assert put(home, ready_file(), now.version + 1) != cli.EXIT_OK
    assert "확정" in quiet(capsys.readouterr().out)
    assert seen(root).keys() == after.keys()
    quiet(caplog.text)


def test_a_file_that_is_not_an_issue(home, capsys):
    path = home / "bad.json"
    for body in ("{", '{"id": "지어낸 글"}'):
        path.write_text(body, "utf-8")
        assert cli.main(["periodicals", "put", str(path), "--base", "1"]) != cli.EXIT_OK
    assert cli.main(["periodicals", "put", str(home / "none"), "--base", "1"]) != cli.EXIT_OK
    assert quiet(capsys.readouterr().out).count("읽지 못했습니다") == 3


def test_an_issue_that_was_never_made(home, capsys):
    assert put(home, ready_file(), 1) != cli.EXIT_OK
    assert "없는 호" in quiet(capsys.readouterr().out)
