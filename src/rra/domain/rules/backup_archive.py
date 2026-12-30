"""백업 묶음 규칙 (ADR 0087) — run 폴더 묶음(`<사본 stem>.runs.tar.gz`)·복원 경로 검사.

기능 데이터 묶음(ADR 0102): 조립이 이름 붙인 폴더마다 `<사본 stem>.<이름>.tar.gz`
(오류·건의 접수 `feedback`, 기한 알림 보낸 기록 `deadlines` …).

순수 함수만. 파일 I/O 는 adapters/backup·adapters/runs/archive.py·adapters/persistence/restore.py.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import PurePosixPath

RUNS_SUFFIX = "runs.tar.gz"  # <사본 stem>.runs.tar.gz — run 폴더 묶음
# <사본 stem>.notifications.tar.gz — 알림 폴더 묶음(알림함·알림 설정·실패 기록·하루 일, ADR 0093)
NOTIFICATIONS_SUFFIX = "notifications.tar.gz"
PHOTOS_SUFFIX = "photos.json"  # <사본 stem>.photos.json — 사진 창고 목록 (ADR 0086)
PHOTO_STORE = "photos"  # 사본 폴더 안의 사진 창고 이름
# 마지막 백업이 찾은, 기록과 맞지 않는 사진 수 {"doubtful": n} — 앱이 읽어 알린다 (ADR 0144)
DOUBT_FILE = ".photo-check.json"
ARCHIVE_EXT = ".tar.gz"  # 기능 데이터 묶음 <사본 stem>.<이름>.tar.gz (ADR 0102)

# 기능 묶음 이름 — 소문자로 시작하는 소문자·숫자·밑줄. 이미 쓰는 사본 옆 이름과 겹치면 안 된다.
_FEATURE_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
_RESERVED = frozenset({"runs", "notifications", "photos", "sqlite"})

# 묶지 않는 run 폴더 파일 — 락(살아 있는 실행 표시)과 원자적 쓰기의 임시 파일
_SCRATCH_SUFFIXES = (".lock", ".tmp")

FRESH_PIECE = timedelta(minutes=1)  # 이보다 새 조각은 다음 백업이 본다
_SHA256 = re.compile(r"[0-9a-f]{64}")
_COPY = re.compile(r"^(?P<stem>.+)-\d{8}-\d{6}\.sqlite$")  # 정기 사본 <stem>-YYYYMMDD-HHMMSS.sqlite


def copy_file(stem: str, at: datetime) -> str:
    """정기 사본의 파일 이름 `<stem>-YYYYMMDD-HHMMSS.sqlite`."""
    return f"{stem}-{at:%Y%m%d-%H%M%S}.sqlite"


def copy_family(name: str) -> str | None:
    """날짜 꼴 사본 이름의 stem — 같은 stem 끼리 보관 수를 센다. 사람이 정한 이름이면 None."""
    found = _COPY.match(name)
    return found.group("stem") if found else None


def runs_file(copy_stem: str) -> str:
    return f"{copy_stem}.{RUNS_SUFFIX}"


def notifications_file(copy_stem: str) -> str:
    return f"{copy_stem}.{NOTIFICATIONS_SUFFIX}"


def listing_file(copy_stem: str) -> str:
    """이 사본의 사진 목록 이름."""
    return f"{copy_stem}.{PHOTOS_SUFFIX}"


def extra_file(copy_stem: str, folder: str, name: str) -> str:
    """사본 옆 기록 파일 이름 `<사본 stem>.<원본 부모 폴더>.<파일명>`."""
    return f"{copy_stem}.{folder}.{name}"


def inside_store(rel: str) -> bool:
    """사진의 상대 경로가 창고 밖을 가리키지 않는가."""
    path = PurePosixPath(rel)
    return ".." not in path.parts and not path.is_absolute()


def stray_photos(stored: Iterable[str], listed: Collection[str]) -> list[str]:
    """남은 사본 목록 어디에도 없는 창고 파일 — 보관하는 동안은 지운 제안서의 사진도 남는다."""
    return [rel for rel in stored if rel not in listed]


def is_torn(stored: int, source: int) -> bool:
    """창고의 사진이 복사하다 끊긴 것인가(바이트 수). 사진은 한 번 쓰면 바뀌지 않으므로 끊긴 것만
    원본보다 작다. 원본이 더 작으면 상한 쪽은 원본이다 — 창고 것을 덮으면 안 된다."""
    return stored < source


type Records = Callable[[], tuple[PhotoRecord | None, PhotoRecord | None]]  # (창고 것, 원본 것)


@dataclass(frozen=True)
class PhotoRecord:
    """사진 옆 `<id>.json` 에 적힌 원래의 크기와 내용 지문."""

    bytes: int
    sha256: str

    def fits(self, size: int | None, digest: Callable[[], str]) -> bool:
        """그 파일이 원래의 것인가. 크기가 같을 때만 내용을 읽는다."""
        return size == self.bytes and digest() == self.sha256


def record_beside(rel: str) -> str | None:
    """사진의 기록이 있을 자리. 사진이 아니면(기록 자신 등) None."""
    path = PurePosixPath(rel)
    return str(path.with_suffix(".json")) if path.suffix in (".jpg", ".png") else None


def photo_record(body: bytes | None) -> PhotoRecord | None:
    """기록 읽기. 없거나 깨졌으면 None — 그때는 크기만 견준다."""
    try:
        row = json.loads(body or b"")
        size, sha = row["bytes"], row["sha256"]
    except (ValueError, TypeError, KeyError, RecursionError):
        return None
    if type(size) is not int or size <= 0 or not isinstance(sha, str):
        return None
    return PhotoRecord(size, sha) if _SHA256.fullmatch(sha) else None


def stored_photo_action(
    stored: int,
    source: int | None,
    record: PhotoRecord | None,
    *,
    stored_digest: Callable[[], str],
    source_digest: Callable[[], str],
) -> str:
    """창고에 이미 있는 사진을 어떻게 하나 — `keep`, `copy`(원본으로 덮는다), `doubt`(둘 다 원래의
    것이 아니다, 창고 것을 두고 알린다). 기록이 있으면 기록과 맞는 쪽을 믿는다. 내용은 두 크기가
    다를 때만 읽는다 — 날마다 모든 사진을 읽지 않는다."""
    if record is None:
        return "copy" if source is not None and is_torn(stored, source) else "keep"
    if source is None or stored == source:
        return "keep" if stored == record.bytes else "doubt"
    if record.fits(stored, stored_digest):
        return "keep"
    return "copy" if record.fits(source, source_digest) else "doubt"


def stored_record_action(stored: int, source: int | None, *, records: Records) -> str:
    """창고에 이미 있는 **기록 파일**을 어떻게 하나 (`stored_photo_action` 과 같은 답). 읽히는 창고
    기록은 덮지 않는다 — 기록을 잃으면 다음 백업이 온전한 사진까지 덮을 수 있다. 내용은 두 크기가
    다를 때만 읽는다."""
    if source is None or stored == source:
        return "keep"
    kept, live = records()
    if kept is not None:
        return "keep" if kept == live else "doubt"
    return "copy" if live is not None or is_torn(stored, source) else "keep"


def photo_label(rel: str) -> str:
    """명령 출력에만 쓰는 이름 — 제안서 번호와 사진 번호(소유자는 넣지 않는다)."""
    path = PurePosixPath(rel)
    return f"제안서 {path.parent.name} · 사진 {path.stem}"


def photo_labels(rels: Iterable[str]) -> list[str]:
    """사진과 옆 기록은 한 장으로 센다."""
    return list(dict.fromkeys(map(photo_label, rels)))


def restorable(
    stored: int | None,
    listed: int,
    record: PhotoRecord | None = None,
    digest: Callable[[], str] = str,
) -> str:
    """복원할 창고 사진의 상태 — `ok`, `missing`(없음·링크), `short`(목록이나 기록보다 작음 — 끊긴
    것), `larger`(목록보다 큼 — 끊긴 채 적힌 뒤 다음 백업이 온전히 다시 복사한 것, 되살린다),
    `damaged`(기록과 내용이 다름 — 하나뿐인 사본일 수 있어 되살리고 알린다)."""
    if stored is None:
        return "missing"
    if record is not None and not record.fits(stored, digest):
        return "short" if stored < record.bytes else "damaged"
    if stored == listed or (record is not None and stored < listed):
        return "ok"
    return "short" if stored < listed else "larger"


def is_fresh_piece(written: datetime, now: datetime) -> bool:
    """방금 생긴 조각인가 — 만들고 나서 잠그기까지의 틈이라 아직 잠기지 않았을 수 있다. 시계가
    되돌아가 먼 앞날로 적힌 것은 새것이 아니다."""
    return abs(now - written) < FRESH_PIECE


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
