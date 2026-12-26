"""보고회 발표자료 초안 REST (ADR 0105) — 서비스는 `SlidesDesk`(조립 `rra.compose_ext.slides`).

- POST /v1/slides/ai/draft         새 초안 `{project_id, kind: kickoff|interim|final}` — 이때만 AI
- GET  /v1/slides/{doc_id}         한 건 (공유받은 사람에게도 지금 버전)
- PUT  /v1/slides/{doc_id}         사람이 고친 글머리 `{base_version, slides: [{key, bullets}]}`
                                   — 근거 문서에 없는 새 수치는 422
- GET  /v1/slides/{doc_id}/pptx    저장한 내용 그대로 PPTX (AI 없음)

로그인한 누구나(사번·공용 계정) — 자기 과제·문서만, 남의 것·다른 종류·없는 것은 같은 404.
근거는 과제 폴더의 문서뿐이고 검색·실시간 검색은 하지 않는다. 응답에는 내부 문서 번호가
없다(근거는 문서 종류 이름·칸 이름으로만). 글은 모두 `clean` 을 거친다. 로직은 두지 않는다 —
서비스 호출과 응답 모양만.

공용 경로(`POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`)에는 저장 규칙을 건다 — 만들기는 거절,
고치기는 글머리만(같은 규칙).
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports import DocNotFound, DocUnreadable, ProjectNotFound, ProjectUnreadable
from rra.application.ports.slides_renderer import (
    PPTX_MEDIA_TYPE,
    SlidesRendererUnavailable,
    SlidesRenderFailed,
)
from rra.application.services.project_manager import DocConflict, DocRejected
from rra.application.usecases.argon_first import reason_label
from rra.domain.models.slides import (
    DOC_KIND,
    DRAFT_NOTICE,
    MAX_BULLETS,
    MEETING_LABELS,
    PRESENTER_FIELDS,
    SHOWN_NAME,
    SOURCE_LABELS,
)
from rra.domain.rules import slides as rules
from rra.domain.rules.run_title import safe_title
from rra.domain.rules.shared_view import shared_response
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import DOC_NOT_FOUND, PROJECT_NOT_FOUND
from rra.entrypoints.views import content_disposition

logger = logging.getLogger("rra.api.slides")

DOC_KINDS = (DOC_KIND,)
RENDER_FAILED = "발표자료 파일을 만들지 못했습니다. 잠시 뒤 다시 시도해 주십시오."
# 설치 묶음에 파일 라이브러리가 없다 — 다시 시도해도 안 되므로 관리자에게 알리게 한다(503)
RENDER_UNAVAILABLE = "발표자료 파일 기능이 아직 준비되지 않았습니다 — 관리자에게 알려 주십시오."
ORIGIN_LABELS = {"ai": "AI 요약", "doc": "문서 글 그대로", "user": "직접 고침"}


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SlidesDraftIn(_In):
    project_id: str = Field(min_length=1, max_length=64)
    kind: Literal["kickoff", "interim", "final"]


class SlidesSlideIn(_In):
    key: str = Field(min_length=1, max_length=40)
    bullets: list[str] = Field(default_factory=list, max_length=MAX_BULLETS)


class SlidesSaveIn(_In):
    base_version: int = Field(ge=1, le=10_000)
    slides: list[SlidesSlideIn] = Field(default_factory=list, max_length=20)


# ── 응답 모양 ───────────────────────────────────────────
def _table(t: Any) -> dict[str, Any] | None:
    if t is None:
        return None
    return {
        "title": t.title,
        "columns": list(t.columns),
        "rows": [list(r) for r in t.rows],
        "truncated": t.truncated,
    }


def ai_notice(ai: Any) -> str | None:
    if not ai.called or ai.ok:
        return None
    why = reason_label(ai.reason)
    tail = f" (사유: {why})" if why else ""
    return f"AI 요약을 받지 못해 문서 글을 그대로 옮겼습니다{tail}. 글머리를 확인해 주십시오."


def slides_view(ctx: Any, doc: Any, *, shared: bool = False) -> dict[str, Any]:
    content = rules.read_content(doc.content)
    meeting = content.meeting
    slides = []
    for n, s in enumerate(content.slides, start=2):  # 1 은 표지
        slides.append(
            {
                "key": s.key,
                "number": n,
                "title": s.title,
                "bullets": [
                    {"text": b.text, "origin": b.origin, "origin_label": ORIGIN_LABELS[b.origin]}
                    for b in s.bullets
                ],
                "basis": [
                    {"source_label": SOURCE_LABELS[b.source], "title": b.title} for b in s.basis
                ],
                # 글머리가 없을 때 보이는 문구(화면·파일). 글머리를 채우면 보이지 않는다
                "placeholder": s.placeholder,
                "needs_results": s.needs_results,
                "extra": s.extra,
                "table": _table(s.table),
            }
        )
    view = {
        "doc_id": doc.id,
        "version": doc.version,
        "title": doc.title,
        "name": SHOWN_NAME,
        "project_id": None if shared else doc.project_id,
        "updated_at": doc.updated_at,
        "shared": shared,
        "editable": not shared,
        "meeting": meeting,
        "meeting_label": MEETING_LABELS[meeting],
        "cover": {"title": content.title, "subtitle": rules.subtitle(meeting)},
        "notice": DRAFT_NOTICE,
        "order_note": rules.order_note(meeting),
        "basis_note": rules.basis_note(meeting),
        "presenter": [{"label": name, "value": ""} for name in PRESENTER_FIELDS],
        "slides": slides,
        "sources": [
            {"label": SOURCE_LABELS[src.source], "title": src.title} for src in content.sources
        ],
        "placeholders": rules.placeholder_count(content.slides),
        "dropped": rules.dropped_total(content.dropped),
        "dropped_notice": rules.dropped_notice(content.dropped),
        "ai": {"ok": content.ai.ok, "called": content.ai.called, "notice": ai_notice(content.ai)},
        "limits": {"bullets": MAX_BULLETS, "chars": rules.MAX_BULLET_CHARS},
        "trust": "untrusted",
    }
    out = ctx.clean_data(view)
    return shared_response("slides", out) if shared else out


def register(app, ctx) -> None:
    desk = ctx.services["slides"]
    base = f"{ctx.prefix}/slides"

    ctx.add_doc_guard(
        "slides",
        DOC_KIND,
        lambda doc, content, who: rules.guard_content(
            doc.content if doc is not None else None, content
        ),
    )

    def _own(request: Request, doc_id: str) -> tuple[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id)
        if doc.kind != DOC_KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        return owner, doc

    def _read(request: Request, doc_id: str) -> Any:
        view = ctx.read_doc(request, doc_id)
        if view.doc.kind != DOC_KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        return view

    def _error(exc: Exception) -> Exception:
        if isinstance(exc, rules.SlidesInputError | DocRejected):
            return HTTPException(422, str(exc))
        if isinstance(exc, DocConflict):
            return HTTPException(409, str(exc))
        if isinstance(exc, ProjectNotFound):
            return HTTPException(404, PROJECT_NOT_FOUND)
        if isinstance(exc, ProjectUnreadable):
            return ctx.unreadable("project", "")
        if isinstance(exc, DocNotFound):
            return HTTPException(404, DOC_NOT_FOUND)
        if isinstance(exc, DocUnreadable):
            return ctx.unreadable("doc", "")
        return HTTPException(422, str(exc))

    handled = (
        rules.SlidesInputError,
        DocRejected,
        DocConflict,
        ProjectNotFound,
        ProjectUnreadable,
        DocNotFound,
        DocUnreadable,
    )

    @app.post(f"{base}/ai/draft", status_code=201)
    async def draft_route(request: Request, body: SlidesDraftIn) -> dict[str, Any]:
        """새 발표자료 초안 — 과제 폴더의 문서만 읽고 AI 를 한 번 부른다. 브라우저가 끊으면 작업을
        멈춘다(499, 저장하지 않는다)."""
        ctx.require_login(request)
        owner, project = ctx.own_project(request, body.project_id)  # 남의 과제 404
        try:
            doc = await cancel_on_disconnect(request, desk.draft(owner, project.id, body.kind))
        except handled as exc:
            raise _error(exc) from exc
        return {"slides": slides_view(ctx, doc)}

    @app.get(f"{base}/{{doc_id}}")
    async def get_route(request: Request, doc_id: str) -> dict[str, Any]:
        view = _read(request, doc_id)
        return {"slides": slides_view(ctx, view.doc, shared=view.shared)}

    @app.put(f"{base}/{{doc_id}}")
    async def save_route(request: Request, doc_id: str, body: SlidesSaveIn) -> dict[str, Any]:
        """글머리만 고친다 — 슬라이드 구성·근거·표는 그대로. 근거 문서에 없는 새 수치는 422,
        base_version 이 지금 버전이 아니면 409."""
        owner, doc = _own(request, doc_id)
        edits = [s.model_dump() for s in body.slides]
        try:
            saved = desk.save(owner, doc, base_version=body.base_version, edits=edits)
        except handled as exc:
            raise _error(exc) from exc
        return {"slides": slides_view(ctx, saved.doc), "saved": saved.saved}

    @app.get(f"{base}/{{doc_id}}/pptx")
    async def pptx_route(request: Request, doc_id: str) -> Response:
        """지금 버전 그대로 PPTX. 공유받은 사람도 지금 버전은 받는다(한글 파일과 같은 범위)."""
        doc = _read(request, doc_id).doc
        try:
            data = desk.pptx(doc)
        except SlidesRendererUnavailable:
            logger.warning("api.slides.renderer_unavailable")  # 일어난 일만 — 내용·경로 없음
            raise HTTPException(503, RENDER_UNAVAILABLE) from None
        except SlidesRenderFailed:
            logger.warning("api.slides.render_failed")
            raise HTTPException(409, RENDER_FAILED) from None
        except handled as exc:
            raise _error(exc) from exc
        content = rules.read_content(doc.content)
        stamp = ctx.today().strftime("%Y%m%d")
        label = MEETING_LABELS[content.meeting]
        name = safe_title(content.title) if content.title else SHOWN_NAME
        filename = f"{name}_{label}_발표자료_{stamp}.pptx"
        return Response(
            content=data,
            media_type=PPTX_MEDIA_TYPE,
            headers={
                "content-disposition": content_disposition(
                    filename, f"slides-{content.meeting}-{stamp}.pptx"
                ),
                "x-rra-version": str(doc.version),
            },
        )
