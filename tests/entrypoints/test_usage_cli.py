"""`rra auth staff mark-test-owner --run <제안서 번호>` (ADR 0101) — 이미 지운 시험 계정이 남긴
제안서의 소유자를 시험 계정으로 표시한다. 출력은 결과 낱말뿐(소유자 키·사번 없음). 임시 폴더만
쓴다. 사번·가명은 지어낸 것이다."""

from __future__ import annotations

import logging

import pytest

from rra.adapters.auth import FileAuthStore
from rra.adapters.runs.file_run_store import FileRunStore
from rra.domain.models import ProposalRequest
from rra.domain.rules.auth_policy import run_user, staff_principal
from rra.entrypoints import cli
from rra.settings import Settings

TRIAL_NO = "TEST-9999"
GONE = "staff-0123456789ab"  # 표시 기능 전에 지운 시험 계정(지어낸 가명)


@pytest.fixture
def settings(tmp_path, monkeypatch):
    value = Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs")
    monkeypatch.setattr("rra.composition.load_settings", lambda: value)
    return value


def _run(settings, owner: str) -> str:
    req = ProposalRequest(
        current_state="선로 배수 불량", root_cause="배수로 막힘", limitation="주기", goal="개선"
    )
    store = FileRunStore(settings.runs_dir)
    return store.create(owner, req, ["brief"], "2026-12-18T01:00:00+00:00").run_id


def _cli(monkeypatch, capsys, caplog, *argv, secret: str | None = None):
    if secret is not None:
        monkeypatch.setattr("getpass.getpass", lambda prompt="": secret)
    with caplog.at_level(logging.DEBUG):
        code = cli.main(list(argv))
    out = capsys.readouterr()
    text = out.out + out.err + caplog.text
    assert "staff-" not in text and TRIAL_NO not in text, "가명·사번이 출력에 섞였다"
    return code, out.out.strip()


def test_mark_test_owner_cli(settings, monkeypatch, capsys, caplog):
    store = FileAuthStore(settings.data_dir / "auth")
    gone_run = _run(settings, GONE)
    mark = ("auth", "staff", "mark-test-owner", "--run")
    code, out = _cli(monkeypatch, capsys, caplog, *mark, gone_run)
    assert (code, out) == (cli.EXIT_OK, "표시했습니다.")
    assert store.is_test_owner(GONE)
    code, out = _cli(monkeypatch, capsys, caplog, *mark, gone_run)
    assert (code, out) == (cli.EXIT_OK, "이미 표시됨.")
    code, out = _cli(monkeypatch, capsys, caplog, *mark, "20261218000000-deadbeef")
    assert (code, out) == (cli.EXIT_USAGE, "없는 제안서입니다.")
    guest_run = _run(settings, "guest-pilot")
    code, out = _cli(monkeypatch, capsys, caplog, *mark, guest_run)
    assert code == cli.EXIT_USAGE and out.startswith("사번 계정의 제안서가 아닙니다")


def test_deploy_check_flow_keeps_the_test_account_excluded(settings, monkeypatch, capsys, caplog):
    """배포 확인 절차 — add --test → 제안서 → remove 뒤에도 시험 계정이다."""
    code, _ = _cli(monkeypatch, capsys, caplog, "auth", "staff", "add", "--test", secret=TRIAL_NO)
    assert code == cli.EXIT_OK
    store = FileAuthStore(settings.data_dir / "auth")
    owner = run_user(staff_principal(store.verify_staff(TRIAL_NO)))
    run_id = _run(settings, owner)
    code, out = _cli(monkeypatch, capsys, caplog, "auth", "staff", "remove", secret=TRIAL_NO)
    assert code == cli.EXIT_OK and "삭제했습니다." in out
    assert store.is_test_owner(owner)
    code, out = _cli(
        monkeypatch, capsys, caplog, "auth", "staff", "mark-test-owner", "--run", run_id
    )
    assert out == "이미 표시됨."
