"""운영 의존성 점검 — pyproject 의 선택 의존성 묶음(기본 `server`)이 이 가상환경에 다 깔렸는지 본다.

    .venv/bin/python tools/check_deps.py [묶음 …]     # 기본: server

`tools/deploy.sh` 는 패키지를 설치하지 않는다(재시작만). 그래서 새 의존성(예: 현황 사진의
pillow-heif, ADR 0086)이 들어온 PR 을 배포하면 운영 가상환경에 빠진 채 재시작될 수 있다.
deploy.sh 가 재시작 전에 이 점검을 돌려, 빠진 것이 있으면 멈추고 설치 명령을 알려 준다.
출력은 패키지 이름·버전 조건뿐이다.

종료 코드: 0 = 모두 있음, 1 = 빠지거나 버전이 맞지 않음, 2 = 묶음 이름이 없음.
"""

from __future__ import annotations

import importlib.metadata as metadata
import re
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXTRAS = ("server",)
_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$")


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirements(pyproject: dict, extras: tuple[str, ...]) -> list[str]:
    """묶음 이름들 → 요구 사항 문자열(자기 참조 `<프로젝트>[a,b]` 는 펼친다). 같은 줄은 한 번만."""
    project = pyproject.get("project") or {}
    own = _normalize(str(project.get("name") or ""))
    table = project.get("optional-dependencies") or {}
    out: list[str] = []
    seen: set[str] = set()

    def visit(extra: str) -> None:
        if extra in seen:
            return
        if extra not in table:
            raise KeyError(extra)
        seen.add(extra)
        for req in table[extra]:
            m = _NAME.match(req)
            if m and _normalize(m.group(1)) == own:
                for sub in (m.group(2) or "[]").strip("[]").split(","):
                    if sub.strip():
                        visit(sub.strip())
            elif req not in out:
                out.append(req)

    for extra in extras:
        visit(extra)
    for req in project.get("dependencies") or []:
        if req not in out:
            out.append(req)
    return out


def missing(reqs: list[str], version_of: Callable[[str], str | None]) -> list[str]:
    """깔리지 않았거나 버전 조건에 맞지 않는 요구 사항. 환경 표식(; sys_platform …)이 이 기계에
    해당하지 않는 줄은 건너뛴다."""
    try:
        from packaging.requirements import Requirement
    except ImportError:  # packaging 이 없으면 이름만 본다
        Requirement = None  # noqa: N806
    bad: list[str] = []
    for text in reqs:
        if Requirement is not None:
            req = Requirement(text)
            if req.marker is not None and not req.marker.evaluate():
                continue
            have = version_of(req.name)
            too_old = bool(req.specifier) and have is not None
            if have is None or (too_old and not req.specifier.contains(have, prereleases=True)):
                bad.append(f"{text} (있음: {have or '없음'})")
        else:
            m = _NAME.match(text.split(";", 1)[0])
            name = m.group(1) if m else text
            if version_of(name) is None:
                bad.append(f"{text} (있음: 없음)")
    return bad


def _installed(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def main(argv: list[str]) -> int:
    extras = tuple(argv) or DEFAULT_EXTRAS
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    try:
        reqs = requirements(pyproject, extras)
    except KeyError as exc:
        print(f"[check_deps] pyproject 에 선택 의존성 묶음 {exc} 이 없습니다.", file=sys.stderr)
        return 2
    bad = missing(reqs, _installed)
    joined = ",".join(extras)
    if bad:
        print(f"[check_deps] [{joined}] 에 빠진 패키지 {len(bad)}개:", file=sys.stderr)
        for line in bad:
            print(f"  - {line}", file=sys.stderr)
        print(f'[check_deps] 설치: uv pip install -e ".[{joined}]"', file=sys.stderr)
        return 1
    print(f"[check_deps] [{joined}] 의존성 {len(reqs)}개 모두 있음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
