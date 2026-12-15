"""DB 유지보수 포트 — 재색인·백업. 구현은 adapters/persistence (SQLite)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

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


@runtime_checkable
class BackupRestorePort(Protocol):
    """복원 파일 작업 (ADR 0087). 구현은 adapters/persistence/restore.py."""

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
