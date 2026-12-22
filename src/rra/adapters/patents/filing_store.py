"""[특허 출원 완료] 표시 저장 — 파일 (ADR 0104 덧붙임 — E1).

    <데이터 폴더>/patents/filing/<소유자 키>/<과제 id>.json
    {"project_id", "project_created_at", "filed_on"}

소유자 키는 제안서·사진·알림 저장소와 같은 가명 키이고, 꼴(`[a-z0-9][a-z0-9_-]{0,31}`)이 맞을 때만
폴더 이름이 된다(사번 원문은 어디에도 없다). 과제 id 도 꼴(`p-<12자>`)이 맞을 때만 파일 이름이 된다.
폴더 700·파일 600, 같은 폴더의 임시 파일에 쓰고 바꿔치기(쓰다 멈춰도 옛 파일이 남는다),
쓰기·지우기는 폴더 잠금(flock) 안에서. 이 저장소가 만드는 폴더는 세 단계 모두 700 이다 — 기능 폴더
(`patents`, `root` 의 부모)·`filing`·소유자 폴더. 이미 더 넓은 권한(755)으로 만들어진 폴더도 다음
쓰기·지우기 때, 그리고 **읽기 때도**(폴더가 있으면 — 만들지는 않는다) 700 으로 고친다(ADR 0107 —
처음에는 `filing` 과 소유자 폴더만 700 이었다. 읽기 때도 고치는 것은 배포 뒤 첫 조회에서 운영의
755 폴더가 고쳐지게 하려는 것). 권한을 고치는 것은 **이 저장소가 만든 세 단계뿐**이다 — `root` 의
부모는 `root`(`filing`)가 이미 있거나(전에 이 저장소가 그 안에 만들었다) 이번에 부모까지 함께 만들
때만 이 저장소의 것으로 본다. `root` 가 아직 없는데 부모만 있으면(다른 것이 만든 폴더일 수 있다) 그
부모는 건드리지 않는다. 권한을 고치지 못해도(chmod 실패) 읽기·쓰기는 계속한다.

파일이 깨졌으면(JSON 이 아니거나 모양이 다르거나 다른 과제의 것이면) 없는 것으로 읽지 않는다 — 옆에
`<이름>.corrupt-<시각>` 으로 옮겨 두고 `FilingStoreUnreadable` 을 낸다. 옮긴 파일이 남아 있는 동안
그 과제의 읽기·쓰기·지우기는 계속 이 예외로 닫힌다(관리자가 살펴보고 치운다 — 공유 저장소와
같은 방식, ADR 0103). 다른 디스크 오류(`OSError`)도 같은 예외다. 로그는 일어난 일과 갈래만.

과제를 지워도 이 파일은 남을 수 있다 — 표시에는 과제를 만든 시각이 있어 같은 id 로 새로 만든
과제에는 붙지 않는다(`domain/rules/patent_filing.mark_applies`). 같은 제안서에서 다시 옮겨진
과제(만든 시각도 같다)에는 다시 붙는다 — 같은 주인이 켠 표시라 해롭지 않다.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from rra.application.ports.patent_filing_store import FilingStoreUnreadable
from rra.domain.models.patent_filing import FilingMark
from rra.domain.rules.project_ids import is_project_id

logger = logging.getLogger("rra.patents")

try:  # POSIX 만 — 없으면 잠금 없이 돈다(원자적 쓰기는 그대로)
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

DIR_MODE = 0o700
FILE_MODE = 0o600
LOCK_NAME = ".lock"
CORRUPT_TAG = ".corrupt-"
_OWNER = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


def _ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(path, DIR_MODE)
    return path


@contextlib.contextmanager
def _disk(what: str) -> Iterator[None]:
    """디스크 오류(OSError)를 저장소 예외로 — 500 대신 닫힌 안내. 로그에는 갈래와 오류 종류만."""
    try:
        yield
    except FilingStoreUnreadable:
        raise
    except OSError as exc:
        logger.warning("patents.filing_store_failed op=%s error=%s", what, type(exc).__name__)
        raise FilingStoreUnreadable() from None


class FilePatentFilingStore:
    """PatentFilingStorePort — `root` 는 기능 폴더 아래 `filing`(`data/patents/filing`)."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def __repr__(self) -> str:
        return "FilePatentFilingStore()"

    # ── 경로 ─────────────────────────────────────────────
    def _path(self, owner: str, project_id: str) -> Path | None:
        if not isinstance(owner, str) or not _OWNER.fullmatch(owner):
            return None
        if not is_project_id(project_id):
            return None
        return self.root / owner / f"{project_id}.json"

    @contextlib.contextmanager
    def _locked(self, folder: Path) -> Iterator[None]:
        # 기능 폴더(`data/patents`)는 mkdir(parents) 가 755 로 만든다 — 이 저장소의 것일 때만
        # 700 으로: `filing` 이 이미 있거나(전에 이 저장소가 만든 자리), 지금 기능 폴더까지 함께
        # 만들 때
        owns_parent = self.root.is_dir() or not self.root.parent.exists()
        _ensure_dir(self.root)
        if owns_parent:
            _ensure_dir(self.root.parent)
        _ensure_dir(folder)
        fd = os.open(folder / LOCK_NAME, os.O_RDWR | os.O_CREAT, FILE_MODE)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def _tighten(self, folder: Path) -> None:
        """(읽기) 이미 있는 폴더의 권한만 700 으로 — 폴더를 만들지 않는다. 고치지 못해도 읽기는
        계속한다. `filing` 이 아직 없으면 이 저장소가 만든 것이 하나도 없다 — 부모를 건드리지
        않는다."""
        if not self.root.is_dir():
            return
        for level in (self.root.parent, self.root, folder):
            with contextlib.suppress(OSError):
                if level.is_dir() and (level.stat().st_mode & 0o777) != DIR_MODE:
                    os.chmod(level, DIR_MODE)

    @staticmethod
    def _quarantined(path: Path) -> bool:
        return path.parent.is_dir() and any(path.parent.glob(f"{path.name}{CORRUPT_TAG}*"))

    @staticmethod
    def _quarantine(path: Path) -> FilingStoreUnreadable:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
        with contextlib.suppress(OSError):
            os.replace(path, path.with_name(f"{path.name}{CORRUPT_TAG}{stamp}"))
        logger.warning("patents.filing_store_corrupt")
        return FilingStoreUnreadable()

    def _read(self, path: Path, project_id: str) -> FilingMark | None:
        if self._quarantined(path):
            raise FilingStoreUnreadable()
        try:
            text = path.read_text(encoding="utf-8")
        except (FileNotFoundError, NotADirectoryError):
            return None
        try:
            mark = FilingMark.model_validate(json.loads(text))
        except (ValueError, ValidationError, TypeError):
            mark = None
        if mark is None or mark.project_id != project_id:
            raise self._quarantine(path)
        return mark

    @staticmethod
    def _write(path: Path, mark: FilingMark) -> None:
        folder = path.parent
        body = json.dumps(mark.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=f".{path.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, FILE_MODE)
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    # ── 포트 ─────────────────────────────────────────────
    def get(self, owner: str, project_id: str) -> FilingMark | None:
        path = self._path(owner, project_id)
        if path is None:
            return None
        with _disk("read"):
            self._tighten(path.parent)
            return self._read(path, project_id)

    def put(self, owner: str, mark: FilingMark) -> None:
        path = self._path(owner, mark.project_id)
        if path is None:
            raise ValueError("소유자 키나 과제 번호의 꼴이 맞지 않습니다.")
        with _disk("write"), self._locked(path.parent):
            self._read(path, mark.project_id)  # 깨진 파일이면 덮어쓰지 않고 닫는다
            self._write(path, mark)

    def delete(self, owner: str, project_id: str) -> bool:
        path = self._path(owner, project_id)
        if path is None:
            return False
        with _disk("write"), self._locked(path.parent):
            if self._read(path, project_id) is None:
                return False
            path.unlink()
            return True
