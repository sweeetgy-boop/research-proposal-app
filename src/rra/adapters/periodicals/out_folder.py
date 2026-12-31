"""보고서의 글이 든 결과를 둘 폴더 (ADR 0152·0153) — **허용한 곳만** 된다: 비어 있거나 아직 없는
폴더, 또는 이 도구들의 표식이 있는 폴더. 운영 데이터와 저장소는 거절한다.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

MARK = ".month-trial"  # 이 도구들이 만든 폴더의 표식
REPOSITORY = (".git", "pyproject.toml")
APP_DATA = ("rra.sqlite", "auth", "runs", "periodicals", "backup", "deploy", "photos")


def inside(path: Path, folder: Path) -> bool:
    """맥의 디스크는 대소문자를 가리지 않는다 — 이름이 아니라 같은 폴더인지로 본다."""
    return path.is_relative_to(folder) or (
        folder.exists() and any(p.samefile(folder) for p in (path, *path.parents) if p.exists())
    )


def refused(path: Path, ours: Collection[Path]) -> str:
    """쓸 수 없는 폴더인 까닭. 써도 되면 빈칸. `ours` 는 앱의 데이터 폴더들. 그 위의 폴더가 저장소나
    앱의 데이터여도 거절한다: 운영 앱은 이 저장소와 다른 사본일 수 있어 정해 둔 경로로는 가릴 수
    없다. 링크는 가리키는 곳으로 본다."""
    path = path.expanduser().resolve()
    above = (path, *path.parents)
    if any(inside(path, d) or inside(d, path) for d in ours):
        return "운영 데이터 폴더는 쓸 수 없습니다. 새 폴더를 주십시오."
    if any((p / mark).exists() for p in above for mark in REPOSITORY):
        return "저장소 안에는 둘 수 없습니다. 저장소 밖의 새 폴더를 주십시오."
    if any((p / mark).exists() for p in above for mark in APP_DATA if not (p / MARK).is_file()):
        return "앱의 데이터 폴더로 보입니다. 새 폴더를 주십시오."
    if path.exists() and not path.is_dir():
        return "폴더가 아닙니다."
    if path.exists() and any(path.iterdir()) and not (path / MARK).is_file():
        return "이 도구가 만들지 않은 폴더입니다. 새 폴더를 주십시오."
    return ""


def claim(folder: Path) -> None:
    """이 도구들의 폴더라는 표식. 글이 들어가므로 주인만 연다."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    (folder / MARK).write_text("정기 보고서 도구가 만든 폴더\n", encoding="utf-8")


class OutFolder:
    """허락된 폴더 하나. `refused` 가 빈칸일 때만 쓴다."""

    def __init__(self, path: Path, ours: Collection[Path]):
        self.path = path.expanduser().resolve()
        self.refused = refused(path, ours)

    def write(self, files: dict[str, bytes]) -> None:
        if self.refused:
            raise PermissionError(self.refused)
        claim(self.path)
        for name, data in files.items():
            target = self.path / name
            target.unlink(missing_ok=True)  # 링크를 따라가 다른 곳에 쓰지 않는다
            target.touch(mode=0o600)
            target.write_bytes(data)
