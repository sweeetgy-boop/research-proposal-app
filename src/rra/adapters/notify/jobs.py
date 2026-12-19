""" "하루 한 번 할 일"의 마지막 실행 — `<알림 폴더>/jobs.json` (ADR 0093). 날짜·결과·예외 종류만."""

from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from rra.adapters.notify import _files
from rra.domain.models.notification import JobRun

JOBS_FILE = "jobs.json"


class FileJobState:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def load(self) -> dict[str, JobRun]:
        out: dict[str, JobRun] = {}
        for name, row in _files.read_json(self.root / JOBS_FILE).items():
            try:
                out[str(name)] = JobRun.model_validate(row)
            except ValidationError:
                continue
        return out

    def save(self, name: str, run: JobRun) -> None:
        path = self.root / JOBS_FILE
        with _files.locked(self.root):
            table = _files.read_json(path)
            table[name] = run.model_dump(mode="json")
            _files.write_json(path, table)
