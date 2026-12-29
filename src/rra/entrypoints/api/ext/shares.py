"""공유와 의견 REST (ADR 0103) — 서비스는 `ShareDesk`. AI 를 부르지 않는다. 사번 계정·관리자만(공용
계정 403), 관리자는 읽기만.

- `POST /v1/shares {doc_id, staff_no, level, memo?}` — 내 작업 문서를 사번 계정 사용자에게
  공유(201, 이미 공유한 사람이면 권한·메모만 바꾸고 200). 등록되지 않은 사번·자기 자신은 422(사번을
  되돌려 쓰지 않는다), 자꾸 틀리면 429.
- `GET /v1/shares?doc_id=` — 그 문서의 공유 목록(문서 주인·관리자). 받는 사람은 "직원 n"(+ 메모
  이름).
- `PATCH /v1/shares/{id} {level?, memo?}`·`DELETE /v1/shares/{id}` — 권한 바꾸기·거두기(문서
  주인).
- `GET /v1/shares/received` — 나에게 공유된 문서(제목·종류·권한, 공유한 사람은 "직원").
- `GET /v1/shares/docs/{doc_id}` — 공유 보기: 지금 버전의 본문 항목(읽기 전용)·머리 안내
  (`notices`)와 내 권한. 주인·관리자에게도 받은 사람이 보는 그대로(ADR 0127).
- 의견: `GET|POST /v1/shares/docs/{doc_id}/comments`, `PATCH|DELETE …/comments/{id}`(자기 의견만),
  `POST …/comments/{id}/resolve|reopen`(문서 주인).

받은 사람의 본문 고치기·지우기·버전 목록은 과제 폴더 틀이 막는다(`ctx.read_doc` 는 지금 버전만
연다) — 이 모듈은 본문을 고치는 경로를 두지 않는다. 사번은 요청 몸통에서만 읽고 응답·로그에 남기지
않는다.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports.share_store import STORE_UNREADABLE, ShareStoreUnreadable
from rra.application.services.share_desk import (
    DocRole,
    ShareForbidden,
    ShareNotFound,
    ShareThrottled,
)
from rra.domain.models.project import kind_label
from rra.domain.models.shares import WHOLE_KEY, ShareComment, ShareItem
from rra.domain.rules import shares as rules
from rra.domain.rules.shares import ShareRejected

ADMIN_READ_ONLY = "관리자는 공유와 의견을 읽기만 할 수 있습니다."


class SharesCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(max_length=40)
    staff_no: str = Field(max_length=64)  # 받는 사람의 사번 — 저장·응답·로그에 남기지 않는다
    level: str = Field(default="view", max_length=20)
    memo: str = Field(default="", max_length=200)


class SharesPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: str | None = Field(default=None, max_length=20)
    memo: str | None = Field(default=None, max_length=200)


class SharesCommentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_key: str = Field(max_length=64)
    body: str = Field(max_length=20_000)


class SharesCommentPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(max_length=20_000)


def _fail(exc: Exception) -> HTTPException:
    if isinstance(exc, ShareRejected):
        return HTTPException(422, str(exc))
    if isinstance(exc, ShareForbidden):
        return HTTPException(403, str(exc))
    if isinstance(exc, ShareThrottled):
        return HTTPException(429, str(exc), headers={"Retry-After": "600"})
    return HTTPException(404, str(exc) or "찾을 수 없습니다.")


def share_view(ctx: Any, share: Any, *, memo: bool = True) -> dict[str, Any]:
    """공유 한 줄 — 받는 사람의 소유자 키·사번은 없다. 메모 이름은 공유한 사람(문서 주인)에게만 —
    관리자가 보는 목록에서는 비운다."""
    return {
        "id": share.id,
        "label": rules.recipient_label(share.seq),
        "memo": ctx.clean(share.memo) if memo else "",
        "level": share.level,
        "level_label": rules.level_label(share.level),
        "created_at": share.created_at,
        "updated_at": share.updated_at,
    }


def comment_view(
    ctx: Any, r: DocRole, c: ShareComment, items: list[ShareItem], memos: dict[int, str]
) -> dict[str, Any]:
    key = c.item_key
    if r.role in ("viewer", "commenter") and all(i.key != key for i in items):
        key = WHOLE_KEY  # 지금 본문에 없는 항목의 이름은 받은 사람에게 보내지 않는다
    return {
        "id": c.id,
        "item_key": key,
        "item_title": ctx.clean(rules.item_title(items, key)),
        "body": ctx.clean(c.body),
        "author_label": ctx.clean(rules.author_label(c, viewer=r.viewer, memos=memos)),
        "mine": c.author == r.viewer,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
        "resolved": c.resolved,
        "resolved_at": c.resolved_at,
        "can_edit": rules.can_change_comment(r.role, c, viewer=r.viewer, kind=r.kind),
        "can_delete": rules.can_delete_comment(r.role, c, viewer=r.viewer, kind=r.kind),
        "can_resolve": r.can("resolve"),
    }


def register(app, ctx) -> None:
    svc = ctx.services["shares"]
    base = f"{ctx.prefix}/shares"

    async def _unreadable(_request: Request, _exc: ShareStoreUnreadable):
        # 깨진 공유 파일·디스크 오류 — 500 대신 닫힌 안내(내용·경로 없음). 로그는 저장소가 남긴다
        return ctx.problem(409, STORE_UNREADABLE, code="shares_unreadable")

    app.add_exception_handler(ShareStoreUnreadable, _unreadable)

    # 과제 폴더 틀에 꽂는다 — 공유받은 사람에게 지금 버전의 본문(과 한글 파일)만 열린다
    ctx.add_doc_access("shares", svc.readable)
    ctx.add_project_field("shares", svc.project_summary)

    def _role(request: Request, doc_id: str) -> DocRole:
        ctx.require_staff(request)
        view = ctx.read_doc(request, doc_id)  # 남의 것·없는 것·공유받지 않은 것은 404
        return svc.role(view.doc, ctx.who(request))

    def _owner_role(request: Request, doc_id: str) -> DocRole:
        ctx.require_staff(request)
        _, doc = ctx.own_doc(request, doc_id)  # 문서 주인과 관리자만, 그 밖은 404
        return svc.role(doc, ctx.who(request))

    def _comments_out(r: DocRole) -> dict[str, Any]:
        items = svc.items(r.doc)
        memos = svc.memos(r)
        rows = [comment_view(ctx, r, c, items, memos) for c in svc.comments(r)]
        return {
            "doc_id": r.doc.id,
            "comments": rows,
            "open": sum(1 for c in rows if not c["resolved"]),
        }

    # ── 공유 ───────────────────────────────────────────────
    @app.post(base, status_code=201)
    async def create_share(request: Request, response: Response, body: SharesCreateIn):
        r = _owner_role(request, body.doc_id)
        try:
            share, created = await svc.share(
                r, staff_no=body.staff_no, level=body.level, memo=body.memo
            )
        except (ShareRejected, ShareForbidden, ShareThrottled) as exc:
            raise _fail(exc) from None
        if not created:
            response.status_code = 200
        return {"share": share_view(ctx, share), "created": created}

    @app.get(base)
    async def list_shares(request: Request, doc_id: str = Query(max_length=40)) -> dict[str, Any]:
        r = _owner_role(request, doc_id)
        try:
            shares = svc.owner_shares(r)
        except ShareForbidden as exc:
            raise _fail(exc) from None
        return {
            "doc_id": r.doc.id,
            "shares": [share_view(ctx, s, memo=r.role == "owner") for s in shares],
            "limit": svc.settings.max_shares_per_doc,
            "can_manage": r.can("manage"),
        }

    def _share_role(request: Request, share_id: str) -> DocRole:
        ctx.require_staff(request)
        try:
            share = svc.get_share(share_id)
        except ShareNotFound as exc:
            raise _fail(exc) from None
        return _owner_role(request, share.doc_id)

    @app.patch(f"{base}/{{share_id}}")
    async def patch_share(request: Request, share_id: str, body: SharesPatchIn):
        r = _share_role(request, share_id)
        try:
            share = svc.update_share(r, share_id, level=body.level, memo=body.memo)
        except (ShareRejected, ShareForbidden, ShareNotFound) as exc:
            raise _fail(exc) from None
        return {"share": share_view(ctx, share)}

    @app.delete(f"{base}/{{share_id}}", status_code=204)
    async def delete_share(request: Request, share_id: str) -> Response:
        r = _share_role(request, share_id)
        try:
            svc.revoke(r, share_id)
        except (ShareForbidden, ShareNotFound) as exc:
            raise _fail(exc) from None
        return Response(status_code=204)

    @app.get(f"{base}/received")
    async def received(request: Request) -> dict[str, Any]:
        who = ctx.require_staff(request)
        rows = svc.received(who)
        return {
            "docs": [
                {
                    "doc_id": x.doc.id,
                    "title": ctx.clean(x.doc.title),
                    "kind": x.doc.kind,
                    "kind_label": kind_label(x.doc.kind),
                    "level": x.share.level,
                    "level_label": rules.level_label(x.share.level),
                    "shared_by": rules.SHARED_BY_LABEL,
                    "shared_at": x.share.created_at,
                    "updated_at": x.doc.updated_at,
                    "open_comments": x.open_comments,
                }
                for x in rows
            ]
        }

    # ── 공유 보기 (읽기 전용 본문) ───────────────────────────
    @app.get(f"{base}/docs/{{doc_id}}")
    async def shared_doc(request: Request, doc_id: str) -> dict[str, Any]:
        r = _role(request, doc_id)
        doc = r.doc
        body = svc.body(doc, ctx.services)
        return {
            "doc": {
                "id": doc.id,
                "title": ctx.clean(doc.title),
                "kind": doc.kind,
                "kind_label": kind_label(doc.kind),
                "version": doc.version,
                "updated_at": doc.updated_at,
                "has_hwpx": svc.has_hwpx(doc),
            },
            "role": r.role,
            "role_label": rules.ROLE_LABELS.get(r.role, ""),
            "level": r.share.level if r.share else None,
            "level_label": rules.level_label(r.share.level) if r.share else "",
            "can": {
                "comment": r.can("comment"),
                "resolve": r.can("resolve"),
                "manage": r.can("manage"),
                "edit_body": r.role == "owner" and r.can("edit_body"),
            },
            "notices": ctx.clean_data(list(body.notices)),
            "items": [ctx.clean_data(item.model_dump()) for item in body.items],
            "comment_max_chars": svc.settings.comment_max_chars,
            "memo_max_chars": svc.settings.memo_max_chars,
            "trust": "untrusted",
        }

    # ── 의견 ───────────────────────────────────────────────
    comments = f"{base}/docs/{{doc_id}}/comments"

    @app.get(comments)
    async def list_comments(request: Request, doc_id: str) -> dict[str, Any]:
        r = _role(request, doc_id)
        try:
            return _comments_out(r)
        except ShareForbidden as exc:
            raise _fail(exc) from None

    @app.post(comments, status_code=201)
    async def add_comment(request: Request, doc_id: str, body: SharesCommentIn):
        r = _role(request, doc_id)
        if r.role == "admin":
            raise HTTPException(403, ADMIN_READ_ONLY)
        try:
            c = await svc.add_comment(r, item_key=body.item_key, body=body.body)
        except (ShareRejected, ShareForbidden) as exc:
            raise _fail(exc) from None
        return {"comment": comment_view(ctx, r, c, svc.items(r.doc), svc.memos(r))}

    @app.patch(f"{comments}/{{comment_id}}")
    async def edit_comment(
        request: Request, doc_id: str, comment_id: str, body: SharesCommentPatchIn
    ):
        r = _role(request, doc_id)
        try:
            c = svc.edit_comment(r, comment_id, body=body.body)
        except (ShareRejected, ShareForbidden, ShareNotFound) as exc:
            raise _fail(exc) from None
        return {"comment": comment_view(ctx, r, c, svc.items(r.doc), svc.memos(r))}

    @app.delete(f"{comments}/{{comment_id}}", status_code=204)
    async def delete_comment(request: Request, doc_id: str, comment_id: str) -> Response:
        r = _role(request, doc_id)
        try:
            svc.delete_comment(r, comment_id)
        except (ShareForbidden, ShareNotFound) as exc:
            raise _fail(exc) from None
        return Response(status_code=204)

    async def _resolve(request: Request, doc_id: str, comment_id: str, resolved: bool):
        r = _role(request, doc_id)
        try:
            c = await svc.resolve(r, comment_id, resolved=resolved)
        except (ShareForbidden, ShareNotFound) as exc:
            raise _fail(exc) from None
        return {"comment": comment_view(ctx, r, c, svc.items(r.doc), svc.memos(r))}

    @app.post(f"{comments}/{{comment_id}}/resolve")
    async def resolve_comment(request: Request, doc_id: str, comment_id: str):
        return await _resolve(request, doc_id, comment_id, True)

    @app.post(f"{comments}/{{comment_id}}/reopen")
    async def reopen_comment(request: Request, doc_id: str, comment_id: str):
        return await _resolve(request, doc_id, comment_id, False)
