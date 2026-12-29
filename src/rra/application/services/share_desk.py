"""공유와 의견 창구 (ADR 0103) — 작업 문서를 사번 계정 사용자에게 보기만·의견 쓰기로 연다.

받는 사람은 사번으로 지정한다 — 로그인과 같은 정규화·HMAC(`AuthStorePort.verify_staff`)으로 소유자
키를 만들어 그 키만 저장한다(사번 원문은 저장·응답·로그 어디에도 남기지 않는다). 등록되지 않은
사번을 자꾸 넣으면 잠시 막는다(사번 맞히기 방지).

권한은 `domain/rules/shares.allows` 한 곳이 판정하고, 이 창구는 그 판정대로 저장소를 고치고 알림을
보낸다(알림 포트 — 공유받음 → 받은 사람, 새 의견 → 문서 주인, 해결 → 의견 쓴 사람). 알림이 실패해도
공유·의견은 그대로 된다.

본문은 이 창구가 고치지 않는다(읽기만 — `body`: 누가 보든 허용 목록을 지난 것을 항목으로).
문서가 지워지면 그 문서의 공유·의견은 정리(`sweep`)가 지운다 — 받은 문서 목록·주인의 공유 목록을
열 때는 늘, 과제 응답의 `shares` 칸을 셈할 때는 `sweep_interval_seconds` 에 한 번. 공유 목록의
문서와 의견 파일이 있는 문서를 모두 훑고, 문서 주인(공유·의견에 적힌 소유자 키)의 저장소에 그
문서가 없으면 지운다. 마지막 공유를 거둘 때도 그 문서를 바로 확인한다.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from rra.application.ports import DocNotFound, DocUnreadable
from rra.application.ports.clock import NewToken, Stamp
from rra.application.ports.share_notices import ShareNoticePort
from rra.application.ports.share_store import ShareStorePort, ShareStoreUnreadable
from rra.domain.models import Principal
from rra.domain.models.notification import Notification
from rra.domain.models.project import Project, WorkDoc, kind_label
from rra.domain.models.shares import (
    ID_BYTES,
    Share,
    ShareComment,
    ShareItem,
    ShareLevel,
    SharesSettings,
    comment_id,
    share_id,
)
from rra.domain.rules import auth_policy, share_items, shared_view
from rra.domain.rules import shares as rules
from rra.domain.rules.share_items import SharedBody
from rra.domain.rules.shares import Action, Role, ShareRejected
from rra.domain.rules.staff_roster import normalize_staff_no

logger = logging.getLogger("rra.shares")

NOT_FOUND = "공유를 찾을 수 없습니다."
NOT_SHAREABLE = "이 종류의 문서는 공유할 수 없습니다."
COMMENT_NOT_FOUND = "의견을 찾을 수 없습니다."
FORBIDDEN = {
    "manage": "문서를 만든 사람만 공유를 관리할 수 있습니다.",
    "comment": "의견을 쓸 수 있는 권한이 없습니다.",
    "edit": "자기 의견만 고칠 수 있습니다. 해결 표시가 붙은 의견은 다시 연 뒤에 고칩니다.",
    "delete": "자기 의견만 지울 수 있습니다(문서를 만든 사람은 남의 의견도 지울 수 있습니다).",
    "resolve": "문서를 만든 사람만 해결 표시를 할 수 있습니다.",
    "read": "이 문서를 볼 수 있는 권한이 없습니다.",
}
THROTTLED = "사번을 여러 번 잘못 넣었습니다. 잠시 뒤에 다시 시도해 주십시오."
TOO_MANY_SHARES = "이 문서는 {n}명까지 공유할 수 있습니다."
TOO_MANY_COMMENTS = "이 문서에는 의견을 {n}건까지 남길 수 있습니다."
FAIL_WINDOW = 3600.0


class ShareNotFound(LookupError):
    """없는 공유·의견(남의 것 포함) — 404."""


class ShareForbidden(PermissionError):
    """권한 표가 거절했다 — 403. 메시지는 화면 문구."""


class ShareThrottled(RuntimeError):
    """등록되지 않은 사번을 너무 자주 넣었다 — 429."""


@dataclass(frozen=True)
class DocRole:
    """한 사람이 한 문서에 갖는 역할 — 경로가 `ctx.read_doc` 로 연 문서에 대해 `role()` 로
    만든다."""

    doc: Any  # WorkDoc — 제안서 공유(ADR 0128)는 SharedProposal
    viewer: str  # 보는 사람의 소유자 키
    kind: str  # 보는 사람의 계정 종류
    role: Role
    share: Share | None = None  # 보는 사람에게 걸린 공유(받은 사람일 때)

    def can(self, action: Action) -> bool:
        return rules.allows(self.role, action, kind=self.kind)


@dataclass(frozen=True)
class ReceivedDoc:
    share: Share
    doc: WorkDoc
    open_comments: int


class ShareDesk:
    link_source = "doc"  # 과제 연결(DocLink.source) 가운데 이 창구가 세는 것

    def __init__(
        self,
        store: ShareStorePort,
        projects: Any,
        auth: Any,
        notifier: Any,
        settings: SharesSettings,
        *,
        clock: Stamp,
        new_token: NewToken,  # 공유·의견 번호
        forms: dict[str, Any] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        readers: Mapping[str, Callable[[Mapping[str, Any] | None], list[ShareItem]]] | None = None,
        failures: dict[str, list[float]] | None = None,
        notices: Mapping[str, ShareNoticePort] | None = None,
    ) -> None:
        self.store = store
        self.projects = projects  # ProjectManager (동기 메서드)
        self.auth = auth  # AuthStorePort — verify_staff 만 쓴다
        self.notifier = notifier
        self.settings = settings
        self.clock = clock
        self._new_token = new_token
        self.forms = forms or {}
        self.readers = readers or {}  # 설정이 필요한 종류(산출내역) → 읽는 함수(내용만 받는다)
        self.notices = dict(notices or {})  # 문서 종류 → 지금 상태로 정하는 안내
        self._monotonic = monotonic
        # 등록되지 않은 사번을 넣은 때 — 제안서 공유 창구와 같은 표를 쓴다(횟수를 따로 세지 않게)
        self.failures: dict[str, list[float]] = {} if failures is None else failures
        self.proposals: Any = None  # 제안서 공유 창구(ProposalDesk, ADR 0128). None = 꺼짐
        self._last_sweep: float | None = None

    # ── 판정 ───────────────────────────────────────────────
    @staticmethod
    def viewer_key(who: Principal) -> str:
        return auth_policy.run_user(who)

    def _share_of(self, doc: WorkDoc, viewer: str) -> Share | None:
        for share in self.store.shares():
            if share.doc_id == doc.id and share.owner == doc.user and share.recipient == viewer:
                return share
        return None

    def readable(self, doc: WorkDoc, who: Principal) -> bool:
        """과제 폴더 틀의 문서 읽기 훅(`ctx.add_doc_access`) — 사번 계정이고 그 사람에게 걸린 공유가
        있으면 지금 버전의 본문을 연다. 공용 계정은 공유받을 수 없다."""
        if who.kind != "staff":
            return False
        return self._share_of(doc, self.viewer_key(who)) is not None

    def role(self, doc: WorkDoc, who: Principal) -> DocRole:
        viewer = self.viewer_key(who)
        share = None if who.kind == "admin" or viewer == doc.user else self._share_of(doc, viewer)
        role = rules.role_of(
            doc_owner=doc.user,
            viewer=viewer,
            kind=who.kind,
            level=share.level if share is not None else None,
        )
        return DocRole(doc=doc, viewer=viewer, kind=who.kind, role=role, share=share)

    @staticmethod
    def _need(r: DocRole, action: Action, message: str) -> None:
        if not r.can(action):
            raise ShareForbidden(message)

    # ── 본문 ───────────────────────────────────────────────
    def body(self, doc: WorkDoc, services: Mapping[str, Any] | None = None) -> SharedBody:
        """공유 문서 화면의 본문 — 주인·관리자가 열어도 **받은 사람이 보는 그대로**(허용 목록을
        지난 것, ADR 0125·0127). 볼 수 있는지는 부르는 쪽이 `ctx.read_doc` 로 먼저 정한다.
        받은 사람의 `doc` 은 이미 걸러져 깨진 모양을 알 수 없으므로 저장된 문서에서 다시 읽는다.
        `services` 는 지금 상태로 정하는 안내(`notices`)에 준다. 거르거나 읽지 못하면 까닭 한 줄과
        '문서 전체'만."""
        try:
            stored = self.projects.get_doc(doc.user, doc.id)
            body = share_items.open_body(stored, self.forms, self.readers.get(doc.kind))
            live = self.notices.get(doc.kind)
            if live is not None:  # 주인·과제는 거르기 전 문서에서 — 안내 글만 나간다
                lines = live.lines(stored, services or {})
                body = body._replace(notices=(*body.notices, *lines))
            return body
        except Exception as exc:  # noqa: BLE001 — 읽지 못한 본문은 내보내지 않는다
            logger.warning("shares.body_failed kind=%s error=%s", doc.kind, type(exc).__name__)
            return share_items.unreadable()

    def items(self, doc: WorkDoc) -> list[ShareItem]:
        return self.body(doc).items

    def has_hwpx(self, doc: WorkDoc) -> bool:
        """공용 경로 `GET /v1/docs/{id}/hwpx` 로 내려받을 수 있는 문서인가(서식 + 값, 제안서 서식
        아님)."""
        form = self.forms.get(doc.form_id) if doc.form_id else None
        values = (doc.content or {}).get("values")
        return form is not None and form.renderer != "proposal" and isinstance(values, dict)

    # ── 공유 ───────────────────────────────────────────────
    def doc_shares(self, doc_id: str) -> list[Share]:
        return [s for s in self.store.shares() if s.doc_id == doc_id]

    def _resolve_staff(self, sharer: str, staff_no: str) -> str | None:
        """사번 → 소유자 키(등록되지 않았으면 None). 사번 원문은 이 함수 밖으로 나가지 않는다."""
        now = self._monotonic()
        times = [t for t in self.failures.get(sharer, []) if now - t < FAIL_WINDOW]
        self.failures[sharer] = times
        if rules.too_many_failures(times, now, self.settings.lookup_failures_per_hour, FAIL_WINDOW):
            raise ShareThrottled(THROTTLED)
        number = normalize_staff_no(staff_no)
        digest = self.auth.verify_staff(number) if auth_policy.valid_staff_no(number) else None
        if digest is None:
            times.append(now)
            logger.info("shares.lookup_failed")  # 사번·소유자 키 없이 일어난 일만
            return None
        return auth_policy.run_user(auth_policy.staff_principal(digest))

    def _check_shareable(self, r: DocRole) -> None:
        if not shared_view.shareable(r.doc.kind):  # 보일 칸을 정하지 않은 종류 (ADR 0125)
            raise ShareRejected(NOT_SHAREABLE)

    async def share(
        self, r: DocRole, *, staff_no: str, level: str, memo: str = ""
    ) -> tuple[Share, bool]:
        """공유 만들기 — (공유, 새로 만들었나). 이미 공유한 사람이면 권한·메모만 바꾼다(알림
        없음)."""
        self._need(r, "manage", FORBIDDEN["manage"])
        self._check_shareable(r)
        chosen: ShareLevel = rules.check_level(level)
        memo = rules.clean_memo(memo, self.settings.memo_max_chars)
        target = rules.check_target(
            sharer=r.viewer, sharer_kind=r.kind, target=self._resolve_staff(r.viewer, staff_no)
        )
        now = self.clock()
        shares = self.doc_shares(r.doc.id)
        for found in shares:
            if found.recipient == target:
                changed = found.model_copy(
                    update={"level": chosen, "memo": memo, "updated_at": now}
                )
                self.store.save_share(changed)
                return changed, False
        if len(shares) >= self.settings.max_shares_per_doc:
            raise ShareRejected(TOO_MANY_SHARES.format(n=self.settings.max_shares_per_doc))
        seq = rules.seq_for(target, shares, self.store.comments(r.doc.id))
        share = Share(
            id=share_id(self._new_token(ID_BYTES)),
            doc_id=r.doc.id,
            owner=r.doc.user,
            recipient=target,
            level=chosen,
            seq=seq,
            memo=memo,
            created_at=now,
            updated_at=now,
        )
        self.store.save_share(share)
        logger.info("shares.created level=%s", chosen)
        await self._notify(
            target, rules.notice_title(rules.NOTICE_SHARED, self._title(r.doc)), r.doc, r.viewer
        )
        return share, True

    def get_share(self, share_id: str) -> Share:
        if not rules.is_share_id(share_id):
            raise ShareNotFound(NOT_FOUND)
        for share in self.store.shares():
            if share.id == share_id:
                return share
        raise ShareNotFound(NOT_FOUND)

    def update_share(
        self, r: DocRole, share_id: str, *, level: str | None = None, memo: str | None = None
    ) -> Share:
        self._need(r, "manage", FORBIDDEN["manage"])
        share = self.get_share(share_id)
        if share.doc_id != r.doc.id:
            raise ShareNotFound(NOT_FOUND)
        update: dict[str, Any] = {"updated_at": self.clock()}
        if level is not None:
            update["level"] = rules.check_level(level)
        if memo is not None:
            update["memo"] = rules.clean_memo(memo, self.settings.memo_max_chars)
        changed = share.model_copy(update=update)
        self.store.save_share(changed)
        return changed

    def revoke(self, r: DocRole, share_id: str) -> None:
        self._need(r, "manage", FORBIDDEN["manage"])
        share = self.get_share(share_id)
        if share.doc_id != r.doc.id or not self.store.delete_share(share_id):
            raise ShareNotFound(NOT_FOUND)
        logger.info("shares.revoked")
        if not self.doc_shares(r.doc.id) and self._gone(r.doc.id, r.doc.user):
            self.store.drop_doc(r.doc.id)  # 마지막 공유를 거둘 때 문서가 이미 없으면 의견도 정리

    def received(self, who: Principal) -> list[ReceivedDoc]:
        """나에게 공유된 문서 — 최근에 공유받은 것이 앞. 없어진 문서의 공유·의견은 여기서 지운다."""
        if who.kind != "staff":
            return []
        self.sweep(force=True)
        me = self.viewer_key(who)
        out: list[ReceivedDoc] = []
        for share in self.store.shares():
            if share.recipient != me:
                continue
            try:
                doc = self.projects.get_doc(share.owner, share.doc_id)
            except DocNotFound:
                self.store.drop_doc(share.doc_id)
                logger.info("shares.dropped_missing_doc")
                continue
            except DocUnreadable:
                continue
            if doc.user != share.owner:
                continue
            try:
                opened = rules.open_count(self.store.comments(doc.id))
            except ShareStoreUnreadable:  # 그 문서의 의견 파일만 닫혀 있다 — 목록은 보인다
                opened = 0
            out.append(ReceivedDoc(share, doc, opened))
        out.sort(key=lambda x: (x.share.created_at, x.share.id), reverse=True)
        return out

    def owner_shares(self, r: DocRole) -> list[Share]:
        """문서 주인·관리자가 보는 그 문서의 공유 목록(먼저 지워진 문서를 정리한다)."""
        if r.role not in ("owner", "admin"):
            raise ShareForbidden(FORBIDDEN["manage"])
        self.sweep(force=True)
        return self.doc_shares(r.doc.id)

    # ── 지워진 문서 정리 ───────────────────────────────────
    def _gone(self, doc_id: str, owner: str) -> bool:
        """문서가 없어졌는가. 주인 소유자 키를 알면 그 저장소만 본다(문서는 주인을 옮기지 않는다),
        모르면 모든 사용자에서 찾는다. 읽을 수 없는 문서는 있는 것으로 본다(지우지 않는다)."""
        if not owner:
            return self.projects.find_doc_owner(doc_id) is None
        try:
            self.projects.get_doc(owner, doc_id)
        except DocNotFound:
            return True
        except DocUnreadable:
            return False
        return False

    def _comment_owner(self, doc_id: str) -> str:
        try:
            comments = self.store.comments(doc_id)
        except ShareStoreUnreadable:
            return ""
        return next((c.doc_owner for c in comments if c.doc_owner), "")

    def sweep(self, *, force: bool = False) -> int:
        """지워진 문서의 공유·의견을 지운다 — 지운 문서 수. `force` 가 아니면 설정한 간격에 한 번만.
        저장소를 읽지 못하면 아무것도 지우지 않는다."""
        now = self._monotonic()
        interval = self.settings.sweep_interval_seconds
        if not force and self._last_sweep is not None and now - self._last_sweep < interval:
            return 0
        self._last_sweep = now
        try:
            hints: dict[str, str] = {}
            for share in self.store.shares():
                hints.setdefault(share.doc_id, share.owner)
            doc_ids = set(hints) | set(self.store.comment_doc_ids())
        except ShareStoreUnreadable:
            return 0
        dropped = 0
        for doc_id in sorted(doc_ids):
            if not self._gone(doc_id, hints.get(doc_id) or self._comment_owner(doc_id)):
                continue
            try:
                self.store.drop_doc(doc_id)
            except ShareStoreUnreadable:
                continue
            dropped += 1
        if dropped:
            logger.info("shares.swept count=%d", dropped)
        return dropped

    def memos(self, r: DocRole) -> dict[int, str]:
        """순번 → 메모 이름 — 문서 주인에게만(받은 사람에게는 빈 표)."""
        if r.role != "owner":
            return {}
        return {s.seq: s.memo for s in self.doc_shares(r.doc.id) if s.memo}

    def project_summary(self, project: Project, who: Principal) -> dict[str, Any] | None:
        """과제 응답의 `shares` 칸 — {문서 id: {shares, open_comments}}(공유나 의견이 있는 문서만).
        과제 주인(사번 계정)과 관리자에게만, 공용 계정은 None."""
        if who.kind == "guest" or (who.kind == "staff" and self.viewer_key(who) != project.user):
            return None
        self.sweep()  # 과제마다 불리므로 간격에 한 번만
        docs = {d.doc_id for d in project.documents if d.source == self.link_source}
        out: dict[str, Any] = {}
        counts: dict[str, int] = {}
        for share in self.store.shares():
            if share.doc_id in docs and share.owner == project.user:
                counts[share.doc_id] = counts.get(share.doc_id, 0) + 1
        for doc_id in sorted(docs):
            comments = self.store.comments(doc_id)
            if counts.get(doc_id) or comments:
                out[doc_id] = {
                    "shares": counts.get(doc_id, 0),
                    "open_comments": rules.open_count(comments),
                }
        return out

    # ── 의견 ───────────────────────────────────────────────
    def comments(self, r: DocRole) -> list[ShareComment]:
        self._need(r, "read", FORBIDDEN["read"])
        return self.store.comments(r.doc.id)

    def _comment(self, r: DocRole, comment_id: str) -> ShareComment:
        if rules.is_comment_id(comment_id):
            for c in self.store.comments(r.doc.id):
                if c.id == comment_id:
                    return c
        raise ShareNotFound(COMMENT_NOT_FOUND)

    async def add_comment(self, r: DocRole, *, item_key: str, body: str) -> ShareComment:
        self._need(r, "comment", FORBIDDEN["comment"])
        key = rules.check_item(self.items(r.doc), item_key)
        text = rules.clean_comment(body, self.settings.comment_max_chars)
        existing = self.store.comments(r.doc.id)
        if len(existing) >= self.settings.max_comments_per_doc:
            raise ShareRejected(TOO_MANY_COMMENTS.format(n=self.settings.max_comments_per_doc))
        now = self.clock()
        comment = ShareComment(
            id=comment_id(self._new_token(ID_BYTES)),
            doc_id=r.doc.id,
            item_key=key,
            author=r.viewer,
            author_seq=0 if r.role == "owner" else (r.share.seq if r.share else 0),
            doc_owner=r.doc.user,
            body=text,
            created_at=now,
            updated_at=now,
        )
        self.store.save_comment(comment)
        logger.info("shares.comment_added")
        if r.role != "owner":  # 받은 사람이 남긴 의견 → 문서 주인에게
            title = rules.notice_title(rules.NOTICE_COMMENT, self._title(r.doc))
            await self._notify(r.doc.user, title, r.doc, r.viewer)
        return comment

    def edit_comment(self, r: DocRole, comment_id: str, *, body: str) -> ShareComment:
        comment = self._comment(r, comment_id)
        if not rules.can_change_comment(r.role, comment, viewer=r.viewer, kind=r.kind):
            raise ShareForbidden(FORBIDDEN["edit"])
        text = rules.clean_comment(body, self.settings.comment_max_chars)
        changed = comment.model_copy(update={"body": text, "updated_at": self.clock()})
        self.store.save_comment(changed)
        return changed

    def delete_comment(self, r: DocRole, comment_id: str) -> None:
        comment = self._comment(r, comment_id)
        if not rules.can_delete_comment(r.role, comment, viewer=r.viewer, kind=r.kind):
            raise ShareForbidden(FORBIDDEN["delete"])
        self.store.delete_comment(r.doc.id, comment.id)

    async def resolve(self, r: DocRole, comment_id: str, *, resolved: bool) -> ShareComment:
        self._need(r, "resolve", FORBIDDEN["resolve"])
        comment = self._comment(r, comment_id)
        if comment.resolved == resolved:
            return comment
        update = (
            {"resolved_at": self.clock(), "resolved_by": r.viewer}
            if resolved
            else {"resolved_at": None, "resolved_by": None}
        )
        changed = comment.model_copy(update=update)
        self.store.save_comment(changed)
        if resolved and comment.author != r.viewer:  # 해결 → 의견 쓴 사람에게
            title = rules.notice_title(rules.NOTICE_RESOLVED, self._title(r.doc))
            await self._notify(comment.author, title, r.doc, r.viewer)
        return changed

    # ── 알림 ───────────────────────────────────────────────
    @staticmethod
    def _title(doc: WorkDoc) -> str:
        return doc.title or kind_label(doc.kind)

    async def _notify(self, user: str, title: str, doc: WorkDoc, actor: str) -> None:
        if self.notifier is None:
            return
        try:
            await self.notifier.notify(
                Notification(
                    audience="user",
                    user=user,
                    kind="share",
                    title=title,
                    link=rules.doc_link(doc.id),
                    actor=actor,
                )
            )
        except Exception as exc:  # noqa: BLE001 — 알림이 공유·의견을 실패시키지 않는다
            logger.warning("shares.notify_failed error=%s", type(exc).__name__)
