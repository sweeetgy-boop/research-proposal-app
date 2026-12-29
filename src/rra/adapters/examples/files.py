"""파일 예시 자료 — `<폴더>/<id>/example.yaml`(제목·소개)과 `<폴더>/<id>/<문서 종류>.yaml`.

묶음을 더하는 일은 폴더 하나를 더하는 것뿐이다. id 는 폴더 목록에 있는 것만 열어 다른 경로로
나가지 않는다. 오류 문구에는 파일 이름과 칸 이름만 싣는다(값은 싣지 않는다).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from rra.application.ports.example_library import ExampleMissing, ExampleUnreadable
from rra.domain.models.example import ID_PATTERN, ExampleSource

HEAD = "example.yaml"
MAX_BYTES = 256 * 1024
_ID = re.compile(ID_PATTERN)


class FileExampleLibrary:
    def __init__(self, root: Path):
        self._root = Path(root)

    def ids(self) -> list[str]:
        if not self._root.is_dir():
            return []
        return sorted(
            p.name for p in self._root.iterdir() if _ID.fullmatch(p.name) and (p / HEAD).is_file()
        )

    def load(self, example_id: str) -> ExampleSource:
        if example_id not in self.ids():
            raise ExampleMissing(example_id)
        folder = self._root / example_id
        head = self._read(folder / HEAD)
        documents = {p.stem: self._read(p) for p in sorted(folder.glob("*.yaml")) if p.name != HEAD}
        try:
            return ExampleSource.model_validate({**head, "id": example_id, "documents": documents})
        except ValidationError as exc:
            where = "; ".join(
                ".".join(str(part) for part in e["loc"]) + ": " + e["type"]
                for e in exc.errors()[:5]
            )
            raise ExampleUnreadable(f"{example_id}: {where}") from None

    @staticmethod
    def _read(path: Path) -> dict[str, Any]:
        where = f"{path.parent.name}/{path.name}"
        try:
            if path.stat().st_size > MAX_BYTES:
                raise ExampleUnreadable(f"{where}: 파일이 너무 큽니다.")
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            raise ExampleUnreadable(f"{where}: {type(exc).__name__}") from None
        if not isinstance(raw, dict):
            raise ExampleUnreadable(f"{where}: 키·값 표가 아닙니다.")
        return raw
