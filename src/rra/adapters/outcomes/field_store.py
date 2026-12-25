"""확인한 과제 분야 저장 — 파일 (ADR 0122).

    <데이터 폴더>/outcomes/fields/<소유자 키>/<과제 id>.json
    {"project_id", "project_created_at", "field", "confirmed_on"}

과제 파일(`runs/<소유자>/_projects/<id>.json`)에 두지 않는다 — 그 폴더의 `p-*.json` 은 과제로
읽히고, `Project` 에 칸을 더하면 직전 코드가 저장할 때 버린다(ADR 0108). 소유자 키·과제 id 는
꼴이 맞을 때만 경로 조각이 된다. 폴더 700·파일 600, 같은 폴더의 임시 파일에 쓰고 바꿔치기. 깨진
파일은 `<이름>.corrupt-<시각>` 으로 옮기고 확인하지 않은 것으로 본다(다시 확인하면 된다).
다른 디스크 오류는 `FieldStoreUnreadable`. 로그에는 일어난 일과 갈래만.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import tempfile
from collections.abc import Collection, Iterator
from datetime import UTC, datetime
from pathlib import Path

from rra.application.ports.outcome_field_store import FieldStoreUnreadable
from rra.domain.models.research_field import FieldMark
from rra.domain.rules.project_ids import is_project_id

logger = logging.getLogger("rra.outcomes")

DIR_MODE = 0o700
FILE_MODE = 0o600
_OWNER = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


@contextlib.contextmanager
def _disk(what: str) -> Iterator[None]:
    try:
        yield
    except OSError as exc:
        logger.warning("outcomes.field_store_failed op=%s error=%s", what, type(exc).__name__)
        raise FieldStoreUnreadable() from None


class FileOutcomeFieldStore:
    """OutcomeFieldStorePort — `root` 는 `data/outcomes/fields`."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def __repr__(self) -> str:
        return "FileOutcomeFieldStore()"

    def _folder(self, owner: str) -> Path | None:
        ok = isinstance(owner, str) and _OWNER.fullmatch(owner)
        return self.root / owner if ok else None

    def _path(self, owner: str, project_id: str) -> Path | None:
        folder = self._folder(owner)
        return folder / f"{project_id}.json" if folder and is_project_id(project_id) else None

    def get(self, owner: str, project_id: str) -> FieldMark | None:
        path = self._path(owner, project_id)
        if path is None:
            return None
        with _disk("read"):
            try:
                text = path.read_text(encoding="utf-8")
            except (FileNotFoundError, NotADirectoryError):
                return None
            except UnicodeDecodeError:
                text = ""
            try:
                mark = FieldMark.model_validate(json.loads(text))
            except (ValueError, RecursionError):
                mark = None
            if mark is None or mark.project_id != project_id:
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
                with contextlib.suppress(FileNotFoundError):
                    os.replace(path, path.with_name(f"{path.name}.corrupt-{stamp}"))
                logger.warning("outcomes.field_store_corrupt")
                return None
            return mark

    def put(self, owner: str, mark: FieldMark) -> None:
        path = self._path(owner, mark.project_id)
        if path is None:
            raise ValueError("소유자 키나 과제 번호의 꼴이 맞지 않습니다.")
        with _disk("write"):
            for folder in (self.root.parent, self.root, path.parent):
                folder.mkdir(parents=True, exist_ok=True)
                os.chmod(folder, DIR_MODE)
            body = json.dumps(mark.model_dump(mode="json"), separators=(",", ":"))
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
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

    def delete(self, owner: str, project_id: str) -> bool:
        path = self._path(owner, project_id)
        if path is None:
            return False
        with _disk("delete"):
            try:
                path.unlink()
            except (FileNotFoundError, NotADirectoryError):
                return False
            return True

    def prune(self, owner: str, keep: Collection[str]) -> int:
        folder = self._folder(owner)
        if folder is None:
            return 0
        removed = 0
        with _disk("prune"):
            for path in folder.glob("p-*.json*") if folder.is_dir() else ():
                if path.name.split(".", 1)[0] not in keep:  # 옮겨 둔 깨진 파일도 함께
                    path.unlink(missing_ok=True)
                    removed += 1
        return removed
