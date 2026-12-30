#!/usr/bin/env python3
"""정기 보고서(ADR 0147)가 켜져 있는데 PDF 를 찍을 크로미움이 없으면 알린다. 늘 0 으로 끝난다 —
배포를 막지 않는다. 꺼져 있으면 아무 말도 하지 않는다.

    python tools/check_browser.py [등록된 plist]

브라우저를 두는 곳은 서비스에 등록된 plist 의 `PLAYWRIGHT_BROWSERS_PATH` 다(저장소의 것이 아니라 —
등록하지 않은 값은 서비스가 모른다)."""

from __future__ import annotations

import plistlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLIST = Path.home() / "Library/LaunchAgents/com.rra.api.plist"
NAME = "PLAYWRIGHT_BROWSERS_PATH"
HOW = 'deploy/README.md "정기 보고서 PDF" 를 보십시오.'


def problem(config: Path, plist: Path) -> str:
    """알릴 말. 없으면 빈 글."""
    import yaml

    if not config.exists() or not (yaml.safe_load(config.read_text("utf-8")) or {}).get("enabled"):
        return ""
    try:
        env = plistlib.loads(plist.read_bytes()).get("EnvironmentVariables") or {}
    except (OSError, plistlib.InvalidFileException):
        return f"정기 보고서가 켜져 있으나 등록된 {plist.name} 을 읽지 못했습니다. {HOW}"
    if not env.get(NAME):
        return f"정기 보고서가 켜져 있으나 등록된 서비스에 {NAME} 가 없습니다. {HOW}"
    if not any(Path(env[NAME]).expanduser().glob("chromium_headless_shell-*")):
        return f"정기 보고서가 켜져 있으나 PDF 를 만드는 크로미움이 없습니다. {HOW}"
    return ""


def main() -> int:
    try:
        told = problem(ROOT / "config/periodicals.yaml", Path((sys.argv[1:] or [PLIST])[0]))
    except Exception as exc:  # noqa: BLE001 — 알리기만 하는 일이 배포를 막지 않게
        told = f"정기 보고서의 크로미움을 확인하지 못했습니다 ({type(exc).__name__})."
    if told:
        print(f"[deploy] 알림: {told}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
