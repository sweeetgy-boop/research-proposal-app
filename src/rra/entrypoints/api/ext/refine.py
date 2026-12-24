"""문서 다듬기 REST (ADR 0099). 서비스는 `compose_ext/refine.py`(RefineDesk).

- POST /v1/refine/files[?project_id]       올린 제안서 HWPX → 다듬는 문서 + 규칙 점검 (AI 없음)
- GET  /v1/refine                          내 다듬는 문서 목록
- GET  /v1/refine/{doc_id}                 항목별 비교(원문·보완 초안·문제·결정·최종 글)
- POST /v1/refine/{doc_id}/ai/draft        문제 항목의 AI 보완 초안 (사용자가 눌렀을 때)
- PUT  /v1/refine/{doc_id}/decisions       항목별 받아들이기·원문 유지·직접 고치기
                                           {base_version, decisions}
- GET  /v1/refine/{doc_id}/hwpx            최종 글 → 별지 제2호서식 한글 파일

로그인한 누구나(공용 계정 포함) **자기 문서만** — 남의 문서·과제는 404. 공용 문서 경로(`PUT
/v1/docs/{id}`)도 같은 저장 규칙(`domain/rules/refine.guard`)을 거친다. 로직은 두지 않는다 — 서비스
호출과 응답 모양 바꾸기만. 올린 글·AI 글은 `ctx.clean_data` 를 거쳐 나간다.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports import DocFileRejected, ProjectNotFound, ProjectUnreadable
from rra.application.ports.proposal_reader import ProposalUnreadable
from rra.application.ports.renderer import RenderRejected
from rra.application.services.project_manager import DocConflict
from rra.application.usecases.refine import NotRefineDoc, RefineEmpty
from rra.domain.models.project import kind_label
from rra.domain.rules import refine as rules
from rra.domain.rules.project_docs import DocRejected, GuardRejected
from rra.domain.rules.run_title import safe_title
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.views import content_disposition

logger = logging.getLogger("rra.api.refine")

DOC_KINDS = ("refined_proposal",)
HWPX_MEDIA_TYPE = "application/hwp+zip"
NOT_FOUND = "문서를 찾을 수 없습니다."
EMPTY_FILE = (
    "올린 파일에서 제안서 항목을 찾지 못했습니다. "
    "연구과제 제안서 양식의 한글 파일인지 확인해 주십시오."
)
# 격리 자식 동시 실행 상한에 걸렸다(ADR 0113) — 파일 탓이 아니다. 보고서 올리기와 같은 문구
BUSY = "지금 올리는 파일이 많습니다. 잠시 뒤 다시 올려 주십시오."
READ_FAILED = {
    "empty": "빈 파일입니다.",
    "not_hwpx": (
        "한글(HWPX) 파일만 올릴 수 있습니다. 한/글에서 'HWPX' 형식으로 저장해 올려 주십시오."
    ),
    "too_large": "파일이 너무 크거나 압축이 지나치게 큽니다.",
    "unsafe": "파일 안의 구성이 안전하지 않아 열지 않았습니다.",
    "unreadable": "파일을 읽지 못했습니다. 한/글에서 다시 저장해 올려 주십시오.",
}
RENDER_FAILED = "한글 파일을 만들지 못했습니다. 잠시 뒤 다시 시도해 주십시오."
BROKEN = "다듬는 문서의 내용을 읽을 수 없습니다."


class RefineDecisionsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    # {항목 key: {"choice": "accept"|"keep"|"edit", "value": …} | null(결정 지우기)}
    decisions: dict[str, Any] = Field(default_factory=dict, max_length=64)


def register(app, ctx) -> None:
    desk = ctx.services["refine"]
    spec = desk.spec
    base = f"{ctx.prefix}/refine"

    # 공용 경로 저장 규칙 — 만들기 거절, 고치기는 이 화면의 결정과 같은 규칙
    ctx.add_doc_guard(
        "refine",
        rules.KIND,
        lambda doc, content, who: rules.guard(
            spec,
            doc.content if doc is not None else None,
            content,
            max_edit_chars=desk.settings.max_edit_chars,
        ),
    )

    def _own(request: Request, doc_id: str):
        owner, doc = ctx.own_doc(request, doc_id)
        if doc.kind != rules.KIND:
            raise HTTPException(404, NOT_FOUND)
        return owner, doc

    def _content(doc):
        try:
            return desk.content(doc)
        except NotRefineDoc:
            raise HTTPException(409, BROKEN) from None

    def _brief(owner: str, doc) -> dict[str, Any]:
        project = None
        if doc.project_id and ctx.projects is not None:
            found = ctx.projects.project_brief(owner, doc.project_id)
            project = {"id": found.id, "title": ctx.clean(found.title)} if found else None
        try:
            counts = rules.counts(desk.content(doc))
        except NotRefineDoc:
            counts = {}
        return {
            "doc_id": doc.id,
            "kind": doc.kind,
            "kind_label": kind_label(doc.kind),
            "title": ctx.clean(doc.title),
            "status": doc.status,
            "version": doc.version,
            "updated_at": doc.updated_at,
            "project": project,
            "counts": counts,
        }

    def _view(owner: str, doc) -> dict[str, Any]:
        content = _content(doc)
        draft = content.draft
        return {
            "doc": _brief(owner, doc),
            "items": ctx.clean_data(rules.view_items(spec, content)),
            "required": ctx.clean_data([r.model_dump() for r in content.check.required]),
            "counts": rules.counts(content),
            "not_found": [s.title for k in content.not_found if (s := spec.section(k))],
            "truncated": content.truncated,
            "draft": None
            if draft is None
            else {
                "status": draft.status,
                "reason": ctx.clean(draft.reason),
                "dropped": draft.dropped,
                "asked": len(draft.asked),
                "made_at": draft.made_at,
            },
            "render_mode": desk.render_mode,
        }

    def _write_errors(exc: Exception) -> HTTPException:
        if isinstance(exc, ProjectNotFound):
            return HTTPException(404, "과제를 찾을 수 없습니다.")
        if isinstance(exc, DocConflict):
            return HTTPException(409, str(exc))
        return HTTPException(422, str(exc))

    @app.post(f"{base}/files", status_code=201)
    async def upload_route(
        request: Request, project_id: str | None = Query(default=None, max_length=64)
    ) -> dict[str, Any]:
        ctx.require_login(request)
        owner = ctx.owner_key(request)
        if project_id:
            owner, _ = ctx.own_project(request, project_id)
        data = await request.body()
        if len(data) > desk.settings.max_upload_bytes:
            raise HTTPException(413, READ_FAILED["too_large"])
        try:
            # 브라우저가 올리기를 끊으면 차례 기다리기·읽기를 멈춘다 — 499 (ADR 0038·0113).
            # 취소는 읽기 구간에만 걸린다(읽은 뒤 문서 만들기·원본 보관은 한 번에 끝난다)
            doc = await cancel_on_disconnect(request, desk.upload(owner, data, project_id or None))
        except ProposalUnreadable as exc:
            if exc.code == "busy":  # 동시에 읽는 파일이 많다 — 잠시 뒤 다시 (문서는 만들지 않았다)
                raise HTTPException(503, BUSY) from None
            raise HTTPException(422, READ_FAILED.get(exc.code, READ_FAILED["unreadable"])) from None
        except RefineEmpty:
            raise HTTPException(422, EMPTY_FILE) from None
        except ProjectUnreadable:
            raise ctx.unreadable("project", project_id or "") from None
        except (DocRejected, DocFileRejected, ProjectNotFound) as exc:
            raise _write_errors(exc) from exc
        return _view(owner, doc)

    @app.get(base)
    async def list_route(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        owner = ctx.owner_key(request)
        return {"docs": [_brief(owner, d) for d in desk.list_docs(owner)]}

    @app.get(f"{base}/{{doc_id}}")
    async def view_route(request: Request, doc_id: str) -> dict[str, Any]:
        owner, doc = _own(request, doc_id)
        return _view(owner, doc)

    @app.post(f"{base}/{{doc_id}}/ai/draft")
    async def draft_route(request: Request, doc_id: str) -> dict[str, Any]:
        owner, doc = _own(request, doc_id)
        _content(doc)
        try:
            # 브라우저가 요청을 끊으면([취소]) 작업도 멈춘다 — 499 (ADR 0038)
            doc = await cancel_on_disconnect(request, desk.draft(owner, doc))
        except (DocRejected, DocConflict) as exc:
            raise _write_errors(exc) from exc
        return _view(owner, doc)

    @app.put(f"{base}/{{doc_id}}/decisions")
    async def decide_route(
        request: Request, doc_id: str, body: RefineDecisionsIn
    ) -> dict[str, Any]:
        owner, doc = _own(request, doc_id)
        _content(doc)
        try:
            doc = desk.decide(owner, doc, body.decisions, body.base_version)
        except GuardRejected as exc:
            raise HTTPException(422, ctx.clean(str(exc))) from None
        except (DocRejected, DocConflict) as exc:
            raise _write_errors(exc) from exc
        return _view(owner, doc)

    @app.get(f"{base}/{{doc_id}}/hwpx")
    async def hwpx_route(request: Request, doc_id: str) -> Response:
        _owner, doc = _own(request, doc_id)
        _content(doc)
        try:
            data = desk.render(doc)
        except RenderRejected as exc:  # 메시지에 칸 이름이 들어 있을 수 있다 — 종류만 로그에
            logger.warning("api.refine.render_rejected error=%s", type(exc).__name__)
            raise HTTPException(409, RENDER_FAILED) from None
        stamp = ctx.today().strftime("%Y%m%d")
        title = desk.content(doc).final.get("title") or "제안서"
        filename = f"{safe_title(str(title))}_다듬은_제안서_{stamp}.hwpx"
        return Response(
            content=data,
            media_type=HWPX_MEDIA_TYPE,
            headers={
                "content-disposition": content_disposition(filename, f"refined-{stamp}.hwpx"),
                "x-rra-version": str(doc.version),
            },
        )
