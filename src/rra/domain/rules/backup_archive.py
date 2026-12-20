"""백업 묶음 규칙 (ADR 0087) — run 폴더 묶음(`<사본 stem>.runs.tar.gz`)·복원 경로 검사.

기능 데이터 묶음(ADR 0102): 조립이 이름 붙인 폴더마다 `<사본 stem>.<이름>.tar.gz`
(오류·건의 접수 `feedback`, 기한 알림 보낸 기록 `deadlines` …).

순수 함수만. 파일 I/O 는 adapters/runs/archive.py·adapters/persistence/restore.py.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from pathlib import PurePosixPath

RUNS_SUFFIX = "runs.tar.gz"  # <사본 stem>.runs.tar.gz — run 폴더 묶음
# <사본 stem>.notifications.tar.gz — 알림 폴더 묶음(알림함·알림 설정·실패 기록·하루 일, ADR 0093)
NOTIFICATIONS_SUFFIX = "notifications.tar.gz"
PHOTOS_SUFFIX = "photos.json"  # <사본 stem>.photos.json — 사진 창고 목록 (ADR 0086)
PHOTO_STORE = "photos"  # 사본 폴더 안의 사진 창고 이름
ARCHIVE_EXT = ".tar.gz"  # 기능 데이터 묶음 <사본 stem>.<이름>.tar.gz (ADR 0102)

# 기능 묶음 이름 — 소문자로 시작하는 소문자·숫자·밑줄. 이미 쓰는 사본 옆 이름과 겹치면 안 된다.
_FEATURE_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
_RESERVED = frozenset({"runs", "notifications", "photos", "sqlite"})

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


def valid_feature_archive(name: str) -> bool:
    """기능 데이터 묶음 이름으로 쓸 수 있는지 (사본 옆 다른 파일과 헷갈리지 않는 이름)."""
    return bool(_FEATURE_NAME.fullmatch(name or "")) and name not in _RESERVED


def feature_archive_file(copy_stem: str, name: str) -> str:
    """기능 데이터 묶음 파일 이름 `<사본 stem>.<이름>.tar.gz`. 이름이 규칙에 어긋나면 ValueError."""
    if not valid_feature_archive(name):
        raise ValueError("invalid feature archive name")
    return f"{copy_stem}.{name}{ARCHIVE_EXT}"


def sidecar(copy_stem: str, name: str, features: Collection[str] = ()) -> tuple[str, str] | None:
    """사본 옆 파일 이름 → (종류, 사본 stem 뒤 이름). 종류: runs | photos | notifications |
    feature | extra. feature 는 features(조립이 아는 기능 묶음 이름)에 있는 `<이름>.tar.gz` 뿐이고,
    그때 둘째 값은 기능 이름이다 — 모르는 묶음은 extra(복원 때 extras/ 에 그대로).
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
    if rest.endswith(ARCHIVE_EXT):
        feature = rest[: -len(ARCHIVE_EXT)]
        if feature in features and valid_feature_archive(feature):
            return ("feature", feature)
    return ("extra", rest)
