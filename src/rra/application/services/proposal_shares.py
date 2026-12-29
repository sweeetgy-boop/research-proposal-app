"""제안서 공유 창구 (ADR 0128) — 작업 문서의 `ShareDesk` 와 같은 규칙·권한 표를 제안서에 쓴다.

- `ProposalDocs`: 포트(`SharedProposalPort`)로 읽은 제안서를 허용 목록(`rules/shared_proposal`)만 든
  문서로 바꾼다. 제안서를 만들고 고치는 서비스(RunManager)는 부르지 않는다.
- `ProposalDesk`: 공유·의견. 저장은 작업 문서 공유와 다른 폴더다(앞선 버전의 정리가 지우지 못하게).

없어진 제안서의 공유·의견은 정리가 지운다. 읽을 수 없는 제안서는 있는 것으로 본다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from rra.application.ports import DocNotFound, DocUnreadable
from rra.application.ports.shared_proposals import (
    ProposalMissing,
    ProposalOwnerUnseen,
    ProposalUnreadable,
    SharedProposalPort,
)
from rra.application.services.share_desk import FORBIDDEN, DocRole, ShareDesk
from rra.domain.models import Principal
from rra.domain.models.form import FormSpec
from rra.domain.models.run import is_valid_run_id
from rra.domain.models.shared_proposal import ProposalForm, SharedProposal
from rra.domain.models.shares import ShareComment
from rra.domain.rules import shared_proposal as rules
from rra.domain.rules.share_items import SharedBody
from rra.domain.rules.shares import ShareRejected

logger = logging.getLogger("rra.shares")


class ProposalDocs:
    """`ShareDesk` 가 쓰는 문서 읽기(`get_doc`·`find_doc_owner`)의 제안서 판."""

    def __init__(
        self, reader: SharedProposalPort, form: FormSpec, current: Callable[[], ProposalForm]
    ) -> None:
        self.reader = reader
        self.form = form
        self.current = current

    def get_doc(self, user: str, run_id: str) -> SharedProposal:
        if not is_valid_run_id(run_id):
            raise DocNotFound(run_id)
        try:
            stored = self.reader.read(user, run_id)
        except ProposalMissing:
            raise DocNotFound(run_id) from None
        except ProposalOwnerUnseen:
            raise DocUnreadable("제안서 저장소를 읽을 수 없습니다.") from None
        except ProposalUnreadable as exc:
            return self._unreadable(user, run_id, str(exc))
        try:
            return rules.view_of(
                run_id=run_id, owner=user, stored=stored, current=self.current(), form=self.form
            )
        except Exception as exc:  # noqa: BLE001 — 보이는 쪽이 아니라 닫히는 쪽으로
            return self._unreadable(user, run_id, type(exc).__name__)

    @staticmethod
    def _unreadable(user: str, run_id: str, error: str) -> SharedProposal:
        logger.warning("shares.proposal_unreadable error=%s", error)
        return rules.blocked(run_id, user, rules.UNREADABLE)

    def find_doc_owner(self, run_id: str) -> str | None:
        return self.reader.owner_of(run_id)

    def image(self, doc: SharedProposal, key: str) -> tuple[bytes, str] | None:
        """지금 버전의 본문에 든 그림·사진만. 그 밖의 열쇠(옛 버전·다른 제안서)는 None."""
        found = doc.images.get(key)
        return self.reader.picture(doc.user, doc.id, found) if found is not None else None


class ProposalDesk(ShareDesk):
    link_source = "run"

    def open(self, run_id: str, who: Principal, *, shared: bool) -> SharedProposal | None:
        """볼 수 있는 제안서 — 내 것, 관리자면 누구의 것이든, `shared` 면 나에게 공유된 것도."""
        me = self.viewer_key(who)
        owner = self.projects.find_doc_owner(run_id) if who.is_admin else me
        doc = self._get(owner, run_id) if owner else None
        if doc is not None or who.is_admin or who.kind != "staff" or not shared:
            return doc
        for share in self.store.shares():
            if share.doc_id == run_id and share.recipient == me:
                return self._get(share.owner, run_id)
        return None

    def _get(self, owner: str, run_id: str) -> SharedProposal | None:
        try:
            return self.projects.get_doc(owner, run_id)
        except (DocNotFound, DocUnreadable):
            return None

    def image(self, r: DocRole, key: str) -> tuple[bytes, str] | None:
        return self.projects.image(r.doc, key) if r.can("read") else None

    # ── ShareDesk 의 문서 종류별 자리 ─────────────────────────
    def body(self, doc: SharedProposal, services: Any = None) -> SharedBody:  # noqa: ARG002
        """의견을 달 항목과 머리 안내 — 작업 문서와 같은 꼴(ADR 0127). 읽지 못한 제안서는 까닭 한
        줄과 '문서 전체'만, 아직 볼 수 없는 제안서(초안 전·이전 양식)는 까닭만."""
        return rules.shared_body(doc)

    def has_hwpx(self, doc: SharedProposal) -> bool:  # noqa: ARG002 — 한글 파일은 주지 않는다
        return False

    @staticmethod
    def _closed(doc: SharedProposal) -> bool:
        """아직 볼 수 없는 제안서 — 읽지 못한 것은 작업 문서처럼 '문서 전체' 의견이 된다."""
        return bool(doc.blocked) and doc.blocked != rules.UNREADABLE

    def _check_shareable(self, r: DocRole) -> None:
        if r.doc.blocked:
            raise ShareRejected(r.doc.blocked)

    def comments(self, r: DocRole) -> list[ShareComment]:
        found = super().comments(r)
        return [] if self._closed(r.doc) and r.role not in ("owner", "admin") else found

    async def add_comment(self, r: DocRole, *, item_key: str, body: str) -> ShareComment:
        self._need(r, "comment", FORBIDDEN["comment"])
        if self._closed(r.doc):
            raise ShareRejected(r.doc.blocked)
        return await super().add_comment(r, item_key=item_key, body=body)
