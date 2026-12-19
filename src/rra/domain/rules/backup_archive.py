"""백업 묶음 규칙 (ADR 0087) — run 폴더 묶음(`<사본 stem>.runs.tar.gz`)·복원 경로 검사.

순수 함수만. 파일 I/O 는 adapters/runs/archive.py·adapters/persistence/restore.py.
"""

from __future__ import annotations

from pathlib import PurePosixPath

RUNS_SUFFIX = "runs.tar.gz"  # <사본 stem>.runs.tar.gz — run 폴더 묶음
# <사본 stem>.notifications.tar.gz — 알림 폴더 묶음(알림함·알림 설정·실패 기록·하루 일, ADR 0093)
NOTIFICATIONS_SUFFIX = "notifications.tar.gz"
PHOTOS_SUFFIX = "photos.json"  # <사본 stem>.photos.json — 사진 창고 목록 (ADR 0086)
PHOTO_STORE = "photos"  # 사본 폴더 안의 사진 창고 이름

# 묶지 않는 run 폴더 파일 — 락(살아 있는 실행 표시)과 원자적 쓰기의 임시 파일
_SCRATCH_SUFFIXES = (".lock", ".tmp")


def is_scratch(name: str) -> bool:
    """락 파일·쓰는 중인 임시 파일이면 True (묶음에 넣지 않는다)."""
    return name.endswith(_SCRATCH_SUFFIXES)


def safe_relpath(name: str) -> bool:
    """묶음 안 이름·목록 경로가 대상 폴더 밖으로 나가지 않는 상대 경로인지.
    절대 경로·`..`·빈 조각·역슬래시·드라이브 문자·NUL 은 거절한다."""
    if not name or "\x00" in name or "\\" in name or name.startswith("/"):
        return False
    parts = name.split("/")  # PurePosixPath 는 "a//b"·"a/./b" 를 접어 버린다 — 그대로 본다
    if PurePosixPath(name).is_absolute() or any(p in ("", ".", "..") for p in parts):
        return False
    return ":" not in parts[0]


def sidecar(copy_stem: str, name: str) -> tuple[str, str] | None:
    """사본 옆 파일 이름 → (종류, 사본 stem 뒤 이름). 종류: runs | photos | notifications | extra.
    사본 자신·다른 사본의 파일이면 None."""
    prefix = f"{copy_stem}."
    if not name.startswith(prefix):
        return None
    rest = name[len(prefix) :]
    if not rest or rest == "sqlite":
        return None
    if rest == RUNS_SUFFIX:
        return ("runs", rest)
    if rest == PHOTOS_SUFFIX:
        return ("photos", rest)
    if rest == NOTIFICATIONS_SUFFIX:
        return ("notifications", rest)
    return ("extra", rest)
