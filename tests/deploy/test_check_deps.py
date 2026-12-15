"""tools/check_deps.py — 운영 설치 묶음(server)을 펼쳐 빠진 패키지를 찾는다.
deploy.sh 가 재시작 전에 쓴다."""

import importlib.util
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[2]
_spec = importlib.util.spec_from_file_location("check_deps", ROOT / "tools/check_deps.py")
check_deps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_deps)

FAKE = {
    "project": {
        "name": "demo-app",
        "dependencies": ["pyyaml>=6.0"],
        "optional-dependencies": {
            "a": ["httpx>=0.27"],
            "b": ["demo-app[a]", "pillow>=13", "pillow-heif>=1.0"],
            "server": ["demo_app[b]"],
        },
    }
}


def test_self_references_are_expanded_once():
    reqs = check_deps.requirements(FAKE, ("server",))
    assert reqs == ["httpx>=0.27", "pillow>=13", "pillow-heif>=1.0", "pyyaml>=6.0"]


def test_missing_and_too_old_packages_are_reported():
    have = {"pillow": "12.3.0", "httpx": "0.28.1", "pyyaml": "6.0.2"}
    bad = check_deps.missing(check_deps.requirements(FAKE, ("server",)), have.get)
    assert any(b.startswith("pillow>=13") and "12.3.0" in b for b in bad)
    assert any(b.startswith("pillow-heif") and "없음" in b for b in bad)
    assert len(bad) == 2


def test_server_extra_in_pyproject_covers_what_production_needs():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    names = {
        check_deps._normalize(check_deps._NAME.match(r).group(1))
        for r in check_deps.requirements(pyproject, ("server",))
    }
    # API·HWPX·현황 사진(HEIC, ADR 0086)·임베딩·MCP — 운영에서 빠지면 기능이 멈춘다
    need_all = ("fastapi", "uvicorn", "python-hwpx", "pillow", "pillow-heif", "mcp")
    for need in (*need_all, "sentence-transformers"):
        assert need in names, need


def test_unknown_extra_exits_2(capsys):
    assert check_deps.main(["no-such-extra"]) == 2
