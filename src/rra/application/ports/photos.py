"""현황 사진 포트 (ADR 0086, 계약 docs/contracts/site-photos.md 3.1절).

- `PhotoStorePort`: 사진 저장본 파일(보관함·제안서별). 동기(파일 I/O) — 유스케이스·RunManager 가
  `asyncio.to_thread` 로 부른다. 소유자 키는 run 저장소와 같은 가명(auth_policy.run_user).
- `PhotoIntakePort`: 올린 바이트를 격리 자식 프로세스에서 디코딩·회전 반영·줄임·다시 인코딩(보안 B).

프롬프트를 만드는 유스케이스는 이 포트를 받지 않는다 — 사진 파일이 외부 모델로 나갈 길을
구조로 막는다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import IO, Protocol, runtime_checkable


class PhotoRejected(Exception):
    """올리기 거절 — code 는 domain/rules/photo_intake 의 거절 코드(photo_type·photo_unreadable …).
    메시지에 파일 내용·경로를 넣지 않는다."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class StoredPhoto:
    """저장된 사진 한 장의 기록 (파일 옆 .json). 원래 파일 이름·촬영 정보는 없다."""

    id: str = ""  # 저장소가 붙인다 (secrets.token_hex(16))
    width: int = 0
    height: int = 0
    bytes: int = 0
    format: str = "jpeg"  # 저장 형식 jpeg | png
    source_format: str = "jpeg"  # 올린 형식 jpeg | png | heic
    uploaded_at: datetime | None = None
    sha256: str = ""


@dataclass(frozen=True)
class ProcessedPhoto:
    """격리 자식이 다시 인코딩한 결과."""

    data: bytes
    format: str  # jpeg | png
    width: int
    height: int
    source_format: str


@dataclass
class SweepReport:
    """보관함 정리 결과 — 건수만."""

    staged_removed: int = 0
    runs_removed: int = 0
    owners: int = 0
    kept: int = 0
    errors: list[str] = field(default_factory=list)  # 예외 클래스 이름만


@runtime_checkable
class PhotoStorePort(Protocol):
    def stage(self, user: str, data: bytes, meta: StoredPhoto) -> StoredPhoto:
        """새 id 를 붙여 보관함에 저장하고 기록을 돌려준다."""
        ...

    def staged(self, user: str, photo_ids: Sequence[str]) -> dict[str, StoredPhoto]:
        """보관함에 남아 있는 것만 {id: 기록}."""
        ...

    def load_staged(self, user: str, photo_id: str) -> tuple[bytes, str] | None:
        """(바이트, mime). 없거나 남의 것이면 None."""
        ...

    def delete_staged(self, user: str, photo_id: str) -> bool: ...

    def count_staged(self, user: str) -> int: ...

    def adopt(self, user: str, run_id: str, photo_ids: Sequence[str]) -> dict[str, StoredPhoto]:
        """보관함(또는 이미 그 제안서 폴더)의 사진을 제안서 폴더로 연결한다. 없는 id 는 빠진다."""
        ...

    def load(self, user: str, run_id: str, photo_id: str) -> tuple[bytes, str] | None: ...

    def count(self, user: str, run_id: str) -> int: ...

    def delete_run(self, user: str, run_id: str) -> None: ...

    def sweep(
        self, now: datetime, *, alive: Callable[[str, str], bool], dry_run: bool = False
    ) -> SweepReport:
        """모든 소유자의 보관함에서 기간이 지난 사진, 제안서가 없어진 runs/<id> 폴더를 지운다.
        alive(소유자, run_id) 가 False 면 그 제안서 폴더를 지운다. dry_run 이면 세기만 한다."""
        ...

    def backup_files(self) -> list[tuple[str, Path]]:
        """runs/** 의 사진 파일 — (저장소 뿌리 기준 상대 경로 "소유자/runs/run/id.jpg", 절대 경로).
        백업이 창고에 같은 상대 경로로 복사한다. 보관함(staging)은 넣지 않는다."""
        ...

    def free_bytes(self) -> int | None: ...


@runtime_checkable
class PhotoSpoolPort(Protocol):
    def take(self) -> IO[bytes]:
        """올리는 동안의 이름 없는 임시 파일 — 버퍼 없이 읽고 쓰며 `fileno()` 를 격리 자식에
        넘긴다. 닫으면 사라진다."""
        ...


@runtime_checkable
class PhotoIntakePort(Protocol):
    async def process(self, fd: int, source_format: str) -> ProcessedPhoto:
        """fd(이름 없는 임시 파일)를 격리 자식이 읽어 다시 인코딩한다.
        실패는 PhotoRejected(code)."""
        ...


@runtime_checkable
class PhotoUploadLogPort(Protocol):
    """소유자별 올리기 시각 (횟수 제한용 — 가명 키·시각뿐). 실패한 올리기도 적는다."""

    def recent(self, user: str, now: datetime) -> list[datetime]:
        """오늘(그리고 짧은 창 안)의 올리기 시각들."""
        ...

    def record(self, user: str, now: datetime) -> None: ...
