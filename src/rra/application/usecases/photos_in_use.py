"""지금 있는 제안서가 쓰는 사진 (ADR 0144) — 없어진 원본과 지운 제안서를 가른다. 읽기만 한다."""

from __future__ import annotations

from collections.abc import Iterator

from rra.application.ports.run_store import RunNotFound, RunStorePort
from rra.domain.models.photo import PhotoGroup
from rra.domain.rules.photo_audit import place_of

ALL = 1_000_000  # 사용자마다 제안서 전부


class PhotosUsedByProposals:
    def __init__(self, store: RunStorePort) -> None:
        self.store = store

    def __call__(self) -> frozenset[str]:
        return frozenset(
            place_of(user, state.run_id, photo.id)
            for user in self.store.list_users()
            for state in self.store.list_runs(user, ALL)
            for group in self._groups(user, state.run_id)
            for photo in group.photos
        )

    def _groups(self, user: str, run_id: str) -> Iterator[PhotoGroup]:
        """모든 버전의 묶음(이전 버전으로 되돌릴 수 있다). 아직 버전이 없으면 요청의 것."""
        try:
            versions = self.store.list_versions(user, run_id)
            if not versions:
                yield from self.store.load_request(user, run_id).photos
        except (RunNotFound, FileNotFoundError, ValueError):  # 지워졌거나 기록이 깨졌다
            return
        for number in versions:
            try:
                version = self.store.load_version(user, run_id, number)
            except (RunNotFound, FileNotFoundError, ValueError):
                continue
            if version is not None:
                yield from version.photos
