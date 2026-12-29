"""`SharedProposalPort` 구현 (ADR 0128) — 제안서 저장소와 사진 저장소를 읽기만 한다."""

from __future__ import annotations

import logging

from rra.adapters.rendering import photo_crop
from rra.adapters.rendering.image_clean import strip_metadata
from rra.application.ports import PhotoStorePort, RunNotFound, RunStorePort
from rra.application.ports.shared_proposals import (
    ProposalMissing,
    ProposalOwnerUnseen,
    ProposalUnreadable,
)
from rra.domain.models.shared_proposal import SharedImage, StoredProposal

logger = logging.getLogger("rra.shares")

PHOTO_WIDTH_HU = 6 * photo_crop.HWPUNIT_PER_INCH  # 200dpi 로 가로 1200픽셀까지


class RunFolderProposals:
    def __init__(self, store: RunStorePort, photos: PhotoStorePort | None = None) -> None:
        self.store = store
        self.photos = photos

    def read(self, owner: str, run_id: str) -> StoredProposal:
        try:
            return self._read(owner, run_id)
        except RunNotFound:
            if owner not in self.store.list_users():
                raise ProposalOwnerUnseen(run_id) from None
            raise ProposalMissing(run_id) from None
        except Exception as exc:  # noqa: BLE001 — 깨진 파일·디스크 오류
            raise ProposalUnreadable(type(exc).__name__) from None

    def _read(self, owner: str, run_id: str) -> StoredProposal:
        state = self.store.load_state(owner, run_id)
        n = state.draft_version
        return StoredProposal(
            status=state.status,
            draft_version=n,
            template=state.template,
            section_keys=tuple(state.section_keys),
            version=self.store.load_version(owner, run_id, n) if n >= 1 else None,
            marks=self.store.load_marks(owner, run_id, n) if n >= 1 else None,
            figure_job=self.store.load_figure_job(owner, run_id),
            confirmation=self.store.load_confirmation(owner, run_id),
        )

    def owner_of(self, run_id: str) -> str | None:
        for user in self.store.list_users():
            try:
                self.store.load_state(user, run_id)
            except RunNotFound:
                continue
            except Exception:  # noqa: BLE001, S110 — 못 읽어도 거기 있다
                pass
            return user
        return None

    def picture(self, owner: str, run_id: str, image: SharedImage) -> tuple[bytes, str] | None:
        try:
            if image.kind == "figure":
                loaded = self.store.load_figure_image(owner, run_id, image.ref)
                return (strip_metadata(loaded[0]), loaded[1]) if loaded else None
            loaded = self.photos.load(owner, run_id, image.ref) if self.photos else None
            if loaded is None:
                return None
            return strip_metadata(self._crop(loaded[0], image)), "image/jpeg"
        except (RunNotFound, ValueError, OSError) as exc:
            logger.warning("shares.image_unreadable error=%s", type(exc).__name__)
            return None

    @staticmethod
    def _crop(data: bytes, image: SharedImage) -> bytes:
        return photo_crop.derive(
            data,
            aspect=image.aspect,
            focus_x=image.focus_x,
            focus_y=image.focus_y,
            width_hu=PHOTO_WIDTH_HU,
            height_hu=max(1, round(PHOTO_WIDTH_HU / image.aspect)),
        )[0]
