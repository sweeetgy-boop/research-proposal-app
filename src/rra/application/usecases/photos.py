"""현황 사진 올리기·보관함·정리 유스케이스 (ADR 0086, 계약 3·4절).

올리기 흐름: 크기·횟수·디스크·보관함 장수 검사(디코딩 전, 값싼 것부터) → 시도 기록(실패도 센다) →
몸통을 이름 없는 임시 파일로 → 앞머리로 형식 판별(이름·확장자·Content-Type 은 보지 않는다) →
격리 자식이 다시 인코딩 → 보관함에 저장. 거절은 `PhotoProblemError`(코드·상태·화면 문구) 하나로
올린다.

이 모듈은 프롬프트를 만들지 않는다. 사진 파일을 읽는 곳은
여기(내려주기)·RunManager.finalize(HWPX)뿐이다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from rra.application.ports import RunNotFound, RunStorePort
from rra.application.ports.clock import Clock
from rra.application.ports.photos import (
    PhotoIntakePort,
    PhotoRejected,
    PhotoSpoolPort,
    PhotoStorePort,
    PhotoUploadLogPort,
    StoredPhoto,
    SweepReport,
)
from rra.domain.models.photo import is_photo_id
from rra.domain.rules.photo_intake import (
    SNIFF_BYTES,
    PhotoProblem,
    PhotoSettings,
    problem,
    sniff,
    staging_expires_at,
    upload_refusal,
)

logger = logging.getLogger("rra.photos")


class PhotoProblemError(Exception):
    """사진 요청 거절 — 진입점이 problem+json(status·code·detail)으로 바꾼다."""

    def __init__(self, item: PhotoProblem):
        super().__init__(item.code)
        self.problem = item


@dataclass(frozen=True)
class StagedView:
    meta: StoredPhoto
    expires_at: datetime | None


class PhotoStaging:
    """① 의 보관함 — 올리기·확인·내려주기·지우기. 소유자 키는 run 저장소와 같은 가명."""

    def __init__(
        self,
        store: PhotoStorePort,
        intake: PhotoIntakePort,
        log: PhotoUploadLogPort,
        settings: PhotoSettings,
        *,
        spool: PhotoSpoolPort,
        clock: Clock,  # UTC
    ):
        self.store, self.intake, self.log = store, intake, log
        self.settings = settings
        self.spool = spool
        self._clock = clock

    def expires_at(self, meta: StoredPhoto) -> datetime | None:
        return staging_expires_at(meta.uploaded_at, self.settings) if meta.uploaded_at else None

    async def check(self, user: str, size: int) -> None:
        """몸통을 읽기 전에 — 크기·횟수·디스크·보관함 장수. 넘으면 PhotoProblemError."""
        now = self._clock()
        await asyncio.to_thread(self.store.sweep, now, alive=lambda _u, _r: True)  # 보관함만 정리
        refusal = upload_refusal(
            self.settings,
            size=size,
            recent=self.log.recent(user, now),
            now=now,
            staged=self.store.count_staged(user),
            free_bytes=self.store.free_bytes(),
        )
        if refusal is not None:
            raise PhotoProblemError(refusal)
        self.log.record(user, now)  # 이 시도부터 센다 (실패해도)

    async def upload(self, user: str, size: int, body: AsyncIterator[bytes]) -> StagedView:
        """검사 → 몸통을 임시 파일로(상한을 넘으면 413) → 판별 → 격리 다시 인코딩 → 저장."""
        await self.check(user, size)
        cap = self.settings.max_upload_bytes
        with self.spool.take() as spool:
            total = 0
            async for chunk in body:
                total += len(chunk)
                if total > cap:
                    raise PhotoProblemError(
                        problem("photo_too_large", max_mb=f"{self.settings.max_upload_mb:g}")
                    )
                spool.write(chunk)
            if total == 0:
                raise PhotoProblemError(problem("photo_type"))
            spool.seek(0)
            source = sniff(spool.read(SNIFF_BYTES))
            if source is None or source not in self.settings.formats:
                raise PhotoProblemError(problem("photo_type"))
            spool.seek(0)  # 버퍼 없는 파일 — 자식이 같은 fd 를 처음부터 읽는다
            try:
                processed = await self.intake.process(spool.fileno(), source)
            except PhotoRejected as exc:
                raise PhotoProblemError(problem(_known(exc.code))) from None
        meta = StoredPhoto(
            width=processed.width,
            height=processed.height,
            format=processed.format,
            source_format=processed.source_format,
            uploaded_at=self._clock(),
        )
        stored = await asyncio.to_thread(self.store.stage, user, processed.data, meta)
        return StagedView(meta=stored, expires_at=self.expires_at(stored))

    async def lookup(
        self, user: str, photo_ids: Sequence[str]
    ) -> tuple[list[StagedView], list[str]]:
        ids = [i for i in dict.fromkeys(photo_ids) if is_photo_id(i)]
        found = await asyncio.to_thread(self.store.staged, user, ids)
        views = [
            StagedView(meta=found[i], expires_at=self.expires_at(found[i]))
            for i in ids
            if i in found
        ]
        return views, [i for i in ids if i not in found]

    async def image(self, user: str, photo_id: str) -> tuple[bytes, str] | None:
        if not is_photo_id(photo_id):
            return None
        return await asyncio.to_thread(self.store.load_staged, user, photo_id)

    async def delete(self, user: str, photo_id: str) -> bool:
        if not is_photo_id(photo_id):
            return False
        return await asyncio.to_thread(self.store.delete_staged, user, photo_id)


def _known(code: str) -> str:
    return (
        code
        if code in {"photo_type", "photo_unreadable", "photo_heic_unavailable"}
        else ("photo_unreadable")
    )


class SweepPhotos:
    """보관함 72시간 정리 + 제안서가 없어진 사진 폴더 정리 (`rra photos sweep`, 백업 명령 앞,
    하루 한 번 할 일 `SweepPhotosDaily`).

    제안서 폴더는 신중하게 지운다: run 저장소가 비었거나(설정·경로가 다른 곳을 가리킬 때) 그
    소유자의
    run 폴더가 없으면 판단하지 않고 남긴다. 그 소유자의 run 목록이 있고 그 run 만 없을 때 지운다."""

    def __init__(self, store: PhotoStorePort, runs: RunStorePort, *, clock: Clock):  # UTC
        self.store, self.runs, self._clock = store, runs, clock

    def alive(self) -> Callable[[str, str], bool]:
        users = set(self.runs.list_users())

        def check(user: str, run_id: str) -> bool:
            if user not in users:
                return True
            try:
                self.runs.load_state(user, run_id)
            except RunNotFound:
                return False
            except Exception:  # 읽기 실패(깨진 상태 파일 등)는 지우지 않는다
                return True
            return True

        return check

    def __call__(self, *, dry_run: bool = False) -> SweepReport:
        return self.store.sweep(self._clock(), alive=self.alive(), dry_run=dry_run)


class SweepPhotosDaily:
    """하루 한 번 할 일로 거는 사진 정리 (ADR 0154) — 자동 백업을 하지 않아도 정리는 이어진다.
    건수만 로그에 남긴다. 여러 번 돌아도 결과가 같다."""

    def __init__(self, sweep: Callable[[], SweepReport]):
        self.sweep = sweep

    async def __call__(self, today: date) -> None:
        report = await asyncio.to_thread(self.sweep)
        logger.info(
            "photos.swept staged=%d runs=%d errors=%d",
            report.staged_removed,
            report.runs_removed,
            len(report.errors),
        )
