"""DB 유지보수 포트 — 재색인·백업. 구현은 adapters/persistence (SQLite)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, NamedTuple, Protocol, runtime_checkable

from rra.domain.models import Document


@runtime_checkable
class DatabaseMaintenancePort(Protocol):
    async def reindex(self) -> dict[str, Any]:
        """모든 청크를 현재 임베딩 모델로 다시 색인. {"chunks", "dim", "model"}."""
        ...

    async def backup(self, out: str | Path) -> Path:
        """일관된 DB 사본을 out 에 만든다 (덮어쓰지 않음). 만든 경로."""
        ...


@runtime_checkable
class DocumentReclassifyPort(Protocol):
    """자료 분류 이주(`rra db reclassify`, ADR 0040) — 자료원별 문서 읽기와 doc_type·raw 바꾸기만.
    청크·벡터는 건드리지 않는다(본문이 같으므로 재색인 없음)."""

    async def documents_of(self, source: str, *, limit: int | None = None) -> list[Document]: ...

    async def reclassify(self, changes: Sequence[tuple[str, str, dict[str, Any]]]) -> int:
        """(doc_id, doc_type, raw) 목록을 한 트랜잭션으로 반영. 바꾼 행 수."""
        ...


class ArchiveRejected(Exception):
    """백업 묶음·목록을 풀지 않는다 — code: unsafe_path·link·special·too_big·too_many·corrupt.
    메시지에 묶음 안 이름·내용을 넣지 않는다."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class RestoreRefused(Exception):
    """복원 대상이 비어 있지 않다 — 살아 있는 데이터를 덮어쓰지 않는다 (ADR 0087)."""


@runtime_checkable
class RunArchivePort(Protocol):
    """run 폴더 묶음 (ADR 0087). 구현은 adapters/runs/archive.py (tar.gz)."""

    def pack(self, dest: Path) -> dict[str, int]:
        """run 폴더 전체를 dest 한 파일로 (600, 덮어쓰지 않음). 링크는 따라가지 않고, 락·임시 파일은
        뺀다. {"runs", "files", "bytes", "skipped"} — 건수만."""
        ...

    def unpack(self, archive: Path, dest: Path) -> dict[str, int]:
        """묶음을 dest 아래에 푼다 (폴더 700, 파일 600). 위험한 이름·링크·특수 파일·상한 초과는
        ArchiveRejected. {"runs", "files", "bytes"}."""
        ...


class StoredCopy(NamedTuple):
    """창고에 사진 하나를 둔 결과."""

    copied: bool
    bytes: int  # 창고 파일의 크기
    doubtful: bool = False  # 창고 것이 사진 기록(`<id>.json`)과 맞지 않는다


@runtime_checkable
class BackupShelfPort(Protocol):
    """사본 폴더의 파일 일 (ADR 0139) — 옆 파일·사진 창고·보관 정리. 구현은
    adapters/backup/shelf.py. 잠금·제 이름 주기·온전함은 BackupFilesPort(ADR 0129)."""

    def copies(self, folder: Path, stem: str) -> list[Path]:
        """폴더의 `<stem>-*.sqlite` 파일 (순서 없음, 이름 꼴은 부르는 쪽이 본다)."""
        ...

    def remove_copy(self, copy: Path) -> None:
        """사본과 그 옆 파일(`<사본 stem>.*`)을 지운다."""
        ...

    def add_file(self, src: Path, dest: Path) -> bool:
        """src 를 dest 로 (600). 원본 파일이 없으면 False."""
        ...

    def open_store(self, store: Path) -> None:
        """사진 창고 폴더를 만든다(있으면 그대로). 권한은 늘 700. 앞선 백업이 끊기며 남긴
        조각을 치운다(방금 생긴 것은 둔다)."""
        ...

    def add_photo(self, store: Path, rel: str, src: Path) -> StoredCopy:
        """창고에 없으면 복사한다(폴더 700, 파일 600). 이미 있으면
        `backup_archive.stored_photo_action` 이 정한 대로 — 끊긴 것만 원본으로 덮는다. 끝까지 된
        것만 제 이름을 얻고, 원본이 없어진 창고 사진은 건드리지 않는다."""
        ...

    def write_listing(self, listing: Path, rows: Sequence[tuple[str, int]]) -> None:
        """사본의 사진 목록 [(상대 경로, 바이트)] (600)."""
        ...

    def note_doubtful(self, folder: Path, count: int) -> None:
        """이 폴더의 마지막 백업이 찾은 "기록과 맞지 않는 사진" 수를 적는다 — 앱이 읽어 관리자에게
        알린다(ADR 0144). 못 적어도 예외를 내지 않는다."""
        ...

    def listed_photos(self, folder: Path) -> set[str] | None:
        """폴더에 있는 모든 목록의 상대 경로. 하나라도 못 읽으면 None."""
        ...

    def has_store(self, store: Path) -> bool: ...

    def stored_photos(self, store: Path) -> list[str]:
        """창고에 있는 파일의 상대 경로 (경로 순)."""
        ...

    def remove_photo(self, store: Path, rel: str) -> bool:
        """창고 파일 하나를 지운다. 이미 없으면 False."""
        ...


@runtime_checkable
class BackupRestorePort(Protocol):
    """복원 파일 작업 (ADR 0087). 구현은 adapters/persistence/restore.py."""

    def has_file(self, path: Path) -> bool:
        """그 자리에 파일이 있는가 (링크는 따라가서 본다)."""
        ...

    def names(self, folder: Path) -> list[str]:
        """폴더 안의 이름 (이름순)."""
        ...

    def size_of(self, path: Path) -> int | None:
        """일반 파일의 바이트 수. 없거나 링크·폴더면 None."""
        ...

    def read_record(self, path: Path) -> bytes | None:
        """사진 옆 기록(`<id>.json`)의 글. 없거나 링크이거나 기록으로 보기엔 크면 None."""
        ...

    def sha256_of(self, path: Path) -> str:
        """파일 내용의 지문 (링크 거절)."""
        ...

    def prepare(self, to: Path) -> None:
        """대상 폴더를 만든다(700). 이미 있고 비어 있지 않으면 RestoreRefused."""
        ...

    def copy_file(self, src: Path, dest: Path) -> int:
        """src → dest (600, 상위 폴더 700, 덮어쓰지 않음, 링크 거절). 복사한 바이트 수."""
        ...

    def read_listing(self, path: Path) -> list[tuple[str, int]]:
        """사진 창고 목록(<stem>.photos.json) → [(상대 경로, 바이트)]. 못 읽으면 ArchiveRejected."""
        ...

    def check_db(self, path: Path) -> dict[str, int]:
        """복원한 DB 를 읽기 전용으로 열어 표별 행 수 (가상 표 제외). 깨졌으면 ArchiveRejected."""
        ...
