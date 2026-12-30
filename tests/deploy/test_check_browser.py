"""tools/check_browser.py — 켜진 정기 보고서에 크로미움이 없으면 알리기만 한다 (ADR 0147)."""

import importlib.util
import plistlib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
_spec = importlib.util.spec_from_file_location("check_browser", ROOT / "tools/check_browser.py")
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)


@pytest.fixture
def place(tmp_path):
    """(스위치, plist 의 환경 변수) → 알리는 말."""

    def told(enabled, env):
        config, plist = tmp_path / "periodicals.yaml", tmp_path / "api.plist"
        config.write_text(f"enabled: {str(enabled).lower()}\n")
        plist.unlink(missing_ok=True)
        if env is not None:
            plist.write_bytes(plistlib.dumps({"EnvironmentVariables": env}))
        return check.problem(config, plist)

    return told


def test_nothing_is_said_when_the_switch_is_off(place, tmp_path):
    assert place(False, None) == ""
    assert check.problem(tmp_path / "none.yaml", tmp_path / "none.plist") == ""


def test_what_is_missing_is_said(place, tmp_path):
    here = {check.NAME: str(tmp_path)}
    assert "읽지 못했습니다" in place(True, None)
    assert check.NAME in place(True, {})
    assert "크로미움이 없습니다" in place(True, here)
    (tmp_path / "chromium_headless_shell-1").mkdir()
    assert place(True, here) == ""


def test_the_deploy_is_never_stopped(monkeypatch, capsys):
    def broken(*_):
        raise RuntimeError("x")

    monkeypatch.setattr(check, "problem", broken)
    monkeypatch.setattr(check.sys, "argv", ["check_browser.py"])
    assert check.main() == 0
    assert "확인하지 못했습니다" in capsys.readouterr().out
    script = (ROOT / "tools/deploy.sh").read_text("utf-8")
    assert 'tools/check_browser.py" || true' in script
