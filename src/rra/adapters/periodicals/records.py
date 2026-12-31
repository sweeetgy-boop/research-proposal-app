"""정기 보고서의 곁기록 — 파일과 메모리 (ADR 0153).

    <root>/payments.jsonl      돈을 낸 일 한 줄씩. 덧붙이기만 한다
    <root>/<호>/trail.json     AI 가 마지막으로 쓴 글과 단계마다 걸린 시간

보관함(`file_store`)과 같은 폴더라 백업 묶음에 함께 든다. 앞 버전은 두 파일을 읽지 않는다.
"""

from __future__ import annotations

import os
import re

from pydantic import ValidationError

from rra.adapters.periodicals.file_store import _disk, _dump, _loaded, _Root
from rra.adapters.runs._fs import FILE_MODE
from rra.application.ports.periodical_store import PeriodicalNotFound
from rra.domain.models.periodical import ISSUE_ID
from rra.domain.models.periodical_records import Payment, Trail

PAYMENTS = "payments.jsonl"


class FilePeriodicalRecords(_Root):
    def pay(self, payment: Payment) -> None:
        with self._locked(), _disk():
            fd = os.open(
                self.root / PAYMENTS,
                os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW,
                FILE_MODE,
            )
            with os.fdopen(fd, "r+b") as f:
                size = f.seek(0, os.SEEK_END)
                torn = size and os.pread(f.fileno(), 1, size - 1) != b"\n"  # 적다가 꺼졌다
                f.write((b"\n" if torn else b"") + payment.model_dump_json().encode() + b"\n")
                f.flush()
                os.fsync(f.fileno())

    def payments(self) -> tuple[list[Payment], int]:
        with _disk():
            try:
                fd = os.open(self.root / PAYMENTS, os.O_RDONLY | os.O_NOFOLLOW)
            except FileNotFoundError:
                return [], 0
            with os.fdopen(fd, "rb") as f:
                lines = f.read().splitlines()
        rows, broken = [], 0
        for line in lines:
            if not line.strip():
                continue
            try:
                rows.append(Payment.model_validate_json(line))
            except ValidationError:
                broken += 1
        return rows, broken

    def _trail(self, issue_id: str):
        if not re.fullmatch(ISSUE_ID, issue_id):
            raise PeriodicalNotFound("없는 호입니다.")
        return self.root / issue_id / "trail.json"

    def trail(self, issue_id: str) -> Trail:
        data = self._json(self._trail(issue_id))
        return Trail() if data is None else _loaded(Trail, data)

    def save_trail(self, issue_id: str, trail: Trail) -> None:
        self._write(self._trail(issue_id), _dump(trail))


class MemoryPeriodicalRecords:
    def __init__(self) -> None:
        self._payments: list[Payment] = []
        self._trails: dict[str, Trail] = {}

    def pay(self, payment: Payment) -> None:
        self._payments.append(payment)

    def payments(self) -> tuple[list[Payment], int]:
        return list(self._payments), 0

    def trail(self, issue_id: str) -> Trail:
        return self._trails.get(issue_id, Trail()).model_copy(deep=True)

    def save_trail(self, issue_id: str, trail: Trail) -> None:
        self._trails[issue_id] = trail.model_copy(deep=True)
