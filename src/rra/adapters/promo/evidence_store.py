"""DisclosureEvidencePort 구현 — `data/promo/disclosure_evidence.json` (ADR 0107).

공개 확인의 근거 기록이다. 켬/끔 자체는 `disclosure_ok.json`(꼴을 바꾸지 않는다 — 직전 버전 코드가
그대로 읽는다)이 정하고, 이 파일은 그 옆의 새 파일이다(직전 버전 코드는 읽지 않는다):

    {"version": 1, "items": {"alio:…": {"source": "alio", "status": "open",
        "alio": {"kind": "catalog", "id": "…", "number": "…", "year": 2024, "basis": "published"},
        "at": "2026-12-22"}}}

요약문 doc_id·출처(alio|admin)·공개 여부·알리오 항목의 종류·번호·연도·날짜만 담긴다(제목·사람·본문
없음). 폴더 700·파일 600, 같은 폴더 임시 파일에 쓰고 바꿔치기, 읽고-고쳐-쓰기는 폴더 잠금(켬 목록과
같은 잠금 파일)으로 한 번에 하나씩. 깨진 파일(JSON 이 아니거나 모양이 다름)은
`disclosure_evidence.json.broken-<시각>` 으로 옮기고 — 읽기는 빈 기록, 그때의 쓰기는 거절
(`DisclosureStoreBroken`). 빈 기록이면 잠금(알리오 비공개)이 풀리지만 그 요약문은 '알 수 없음'으로
돌아가 기본 제외 그대로다(다시 채우면 잠긴다).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path

from pydantic import ValidationError

from rra.adapters.promo.disclosure_store import _DOC_ID, DIR_MODE, FILE_MODE, FileDisclosureOk
from rra.application.ports.promo_disclosure import DisclosureStoreBroken
from rra.domain.models.promo_disclosure import DisclosureEvidence

logger = logging.getLogger("rra.promo")

FILE_NAME = "disclosure_evidence.json"
MAX_ITEMS = 5000


class _Broken(ValueError):
    pass


def _parse(text: str) -> dict[str, DisclosureEvidence]:
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        raise _Broken("모양")
    out: dict[str, DisclosureEvidence] = {}
    for key, value in data["items"].items():
        if not (isinstance(key, str) and _DOC_ID.fullmatch(key)):
            raise _Broken("번호")
        try:
            out[key] = DisclosureEvidence.model_validate(value)
        except ValidationError:
            raise _Broken("기록") from None
    return out


class FileDisclosureEvidence:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)
        self.path = self.folder / FILE_NAME
        self.broken = False
        # 켬 목록과 같은 폴더 잠금을 쓴다(같은 `.lock` 파일) — 두 파일을 번갈아 고쳐도 순서가 선다
        self._lock = FileDisclosureOk(self.folder)._lock

    def __repr__(self) -> str:
        return "FileDisclosureEvidence()"

    def _move_broken(self) -> None:
        aside = self.path.with_name(f"{FILE_NAME}.broken-{time.strftime('%Y%m%d%H%M%S')}")
        with contextlib.suppress(OSError):
            os.replace(self.path, aside)
            os.chmod(aside, FILE_MODE)
        self.broken = True
        logger.warning("promo.disclosure_evidence_broken moved=true")  # 내용은 남기지 않는다

    def _read(self) -> dict[str, DisclosureEvidence]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except (FileNotFoundError, NotADirectoryError):
            return {}
        try:
            return _parse(text)
        except (ValueError, TypeError) as exc:
            raise _Broken(str(exc)) from None

    def load(self) -> dict[str, DisclosureEvidence]:
        with self._lock():
            try:
                return self._read()
            except _Broken:
                self._move_broken()
                return {}

    def check(self) -> None:
        with self._lock():
            try:
                self._read()
            except _Broken:
                self._move_broken()
                raise DisclosureStoreBroken(FILE_NAME) from None

    def put(
        self, changes: Mapping[str, DisclosureEvidence | None]
    ) -> dict[str, DisclosureEvidence]:
        if not all(isinstance(k, str) and _DOC_ID.fullmatch(k) for k in changes):
            raise ValueError("요약문 번호의 모양이 올바르지 않습니다.")
        with self._lock():
            try:
                items = self._read()
            except _Broken:
                self._move_broken()
                raise DisclosureStoreBroken(FILE_NAME) from None
            for doc_id, evidence in changes.items():
                if evidence is None:
                    items.pop(doc_id, None)
                else:
                    items[doc_id] = evidence
            if len(items) > MAX_ITEMS:
                raise ValueError("근거 기록이 너무 깁니다.")
            self._write({k: items[k] for k in sorted(items)})
            self.broken = False  # 다시 써졌다 — 안내를 거둔다
            return items

    def _write(self, items: dict[str, DisclosureEvidence]) -> None:
        body = {
            "version": 1,
            "items": {k: v.model_dump(mode="json", exclude_none=True) for k, v in items.items()},
        }
        text = json.dumps(body, ensure_ascii=False, indent=1)
        fd, tmp = tempfile.mkstemp(dir=self.folder, prefix=f".{FILE_NAME}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, FILE_MODE)
            os.replace(tmp, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise


__all__ = ["DIR_MODE", "FILE_MODE", "FILE_NAME", "FileDisclosureEvidence"]
