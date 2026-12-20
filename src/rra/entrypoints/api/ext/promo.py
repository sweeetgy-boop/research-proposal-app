"""성과 홍보문 초안 REST (ADR 0106) — 서비스는 `PromoDesk`(조립 `rra.compose_ext.promo`).

- GET  /v1/promo                       내 홍보문 목록 (최근 고친 것부터)
- GET  /v1/promo/sources?q=            고를 수 있는 공시 요약문 (과제명 검색)
- POST /v1/promo/ai/draft              새 초안 `{source_ref: {doc_id}, kinds, project_id?}`
                                       (kinds = press·news·video 가운데 하나 이상)
- GET  /v1/promo/{doc_id}              초안 (공유받은 사람에게도 지금 버전)
- PUT  /v1/promo/{doc_id}              고친 글 저장 `{base_version, press?, news?, video?}`
                                       — 요약문에 없는 수치 422
- POST /v1/promo/{doc_id}/ai/redraft   다시 만들기 `{base_version}` (사용자가 눌렀을 때만) → 새 버전
                                       (AI 실패면 저장하지 않고 503 — 지금 글 그대로)
- GET  /v1/promo/{doc_id}/hwpx         한글 파일 (정리본 — 영상 대본은 표, 문의처는 빈칸)

로그인한 누구나. 고를 수 있는 것은 완료 과제의 공시용 요약문(public)뿐 — 그 밖의 id 를 직접 보내도
422(없는 것과 같은 문구). 고르기 목록의 `ref` 는 화면이 다시 보낼 때만 쓰는 꼴(`DocRef`)이고 화면에
그 번호를 그리지 않는다. 초안 응답에는 저장소 문서 번호가 없다 — 근거는 과제명·연도·부서로만.
AI 를 부르는 POST 는 `/ai/` 구간이 있다(공용 계정 상한 규약). 글은 모두 `clean` 을 거친다.
로직은 여기 두지 않는다 — 서비스 호출과 응답 모양 변환만.

공용 경로(`POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`)에는 저장 규칙(`ctx.add_doc_guard`)을
건다 — 만들기는 거절, 고치기는 글만(요약문에 없는 수치 거절), 앱이 정한 칸은 지금 문서의 값.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports import DocNotFound, DocUnreadable, ProjectNotFound, ProjectUnreadable
from rra.application.ports.renderer import RenderRejected
from rra.application.services.project_manager import DocConflict, DocRejected, ProjectRejected
from rra.application.usecases.argon_first import reason_label
from rra.application.usecases.promo import PromoAiFailed
from rra.domain.models.promo import KIND_LABELS
from rra.domain.rules import promo as rules
from rra.domain.rules.doc_refs import doc_ref
from rra.domain.rules.project_docs import GuardRejected
from rra.domain.rules.run_title import safe_title
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import DOC_NOT_FOUND, PROJECT_NOT_FOUND
from rra.entrypoints.views import content_disposition

DOC_KINDS = ("promo",)
HWPX_MEDIA_TYPE = "application/hwp+zip"
RENDER_FAILED = "한글 파일을 만들지 못했습니다. 관리자에게 알려 주십시오."
CONFLICT = "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 눌러 주십시오."


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PromoSourceRefIn(BaseModel):
    """고르기 목록의 `ref`(DocRef 꼴) — doc_id 만 쓴다(제목 등 표시 칸은 와도 무시)."""

    model_config = ConfigDict(extra="ignore")
    doc_id: str = Field(max_length=200)


class PromoDraftIn(_In):
    source_ref: PromoSourceRefIn
    kinds: list[str] = Field(max_length=3)
    project_id: str | None = Field(default=None, max_length=40)


class PromoRedraftIn(_In):
    base_version: int = Field(ge=1, le=10_000)


class PromoPressIn(_In):
    title: str = Field(default="", max_length=1000)
    subtitle: str = Field(default="", max_length=1000)
    body: list[str] = Field(default_factory=list, max_length=60)
    contact: str = Field(default="", max_length=200)


class PromoNewsIn(_In):
    title: str = Field(default="", max_length=1000)
    body: list[str] = Field(default_factory=list, max_length=60)


class PromoSceneIn(_In):
    scene: str = Field(default="", max_length=1000)
    caption: str = Field(default="", max_length=1000)
    narration: str = Field(default="", max_length=1000)


class PromoVideoIn(_In):
    scenes: list[PromoSceneIn] = Field(default_factory=list, max_length=40)


class PromoEditIn(_In):
    base_version: int = Field(ge=1, le=10_000)
    press: PromoPressIn | None = None
    news: PromoNewsIn | None = None
    video: PromoVideoIn | None = None


# ── 응답 모양 ───────────────────────────────────────────
def source_view(ctx: Any, doc: Any) -> dict[str, Any]:
    row = rules.source_row(doc)
    ref = doc_ref(
        doc.doc_id, row["title"], source=doc.source, url=doc.url, visibility=doc.visibility
    )
    return ctx.clean_data({**row, "ref": ref, "trust": "untrusted"})


def promo_view(ctx: Any, doc: Any, *, shared: bool = False) -> dict[str, Any]:
    content = rules.read_content(doc.content)
    source = rules.read_source(doc.meta)
    drafts = {k: getattr(content, k) for k in content.kinds}
    has = rules.has_text(drafts)
    view = {
        "doc_id": doc.id,
        "version": doc.version,
        "title": doc.title,
        "project_id": None if shared else doc.project_id,
        "updated_at": doc.updated_at,
        "shared": shared,
        "editable": not shared,
        "edited": content.edited,
        "notice": rules.DRAFT_NOTICE,
        "source": {
            "title": source.title,
            "year": source.year,
            "department": source.department,
            "line": rules.source_line(source),
        },
        "kinds": [{"key": k, "label": KIND_LABELS[k]} for k in content.kinds],
        "press": content.press.model_dump() if content.press is not None else None,
        "news": content.news.model_dump() if content.news is not None else None,
        "video": content.video.model_dump() if content.video is not None else None,
        "dropped": content.dropped.total,
        "dropped_notice": rules.dropped_notice(content.dropped),
        "ai": {
            "ok": content.ai.ok,
            "called": content.ai.called,
            "notice": rules.ai_notice(
                content.ai, has_drafts=has, reason_label=reason_label(content.ai.reason)
            ),
        },
        "trust": "untrusted",
    }
    return ctx.clean_data(view)


def list_row(ctx: Any, doc: Any) -> dict[str, Any]:
    content = rules.read_content(doc.content)
    source = rules.read_source(doc.meta)
    return ctx.clean_data(
        {
            "doc_id": doc.id,
            "title": doc.title,
            "source_title": source.title,
            "source_year": source.year,
            "kinds": [KIND_LABELS[k] for k in content.kinds],
            "version": doc.version,
            "project_id": doc.project_id,
            "updated_at": doc.updated_at,
        }
    )


def register(app, ctx) -> None:
    svc = ctx.services["promo"]
    base = f"{ctx.prefix}/promo"

    def guard(doc: Any, content: dict[str, Any], who: Any) -> dict[str, Any]:
        """공용 경로의 저장 규칙 — 동기·부작용 없음. 만들기는 거절(이 기능의 AI 경로로만), 고치기는
        글만(요약문에 없는 수치 거절), 앱이 정한 칸은 지금 문서의 값."""
        if doc is None:
            raise GuardRejected(rules.CREATE_ELSEWHERE)
        try:
            return svc.common_save(doc, content)
        except rules.PromoInputError as exc:
            raise GuardRejected(str(exc)) from None

    ctx.add_doc_guard("promo", rules.DOC_KIND, guard)

    def _own(request: Request, doc_id: str) -> tuple[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id)
        if doc.kind != rules.DOC_KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        return owner, doc

    def _read(request: Request, doc_id: str) -> Any:
        view = ctx.read_doc(request, doc_id)
        if view.doc.kind != rules.DOC_KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        return view

    @app.get(base)
    async def list_promos(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        docs = svc.list_docs(ctx.owner_key(request))
        return {"promos": [list_row(ctx, d) for d in docs]}

    @app.get(f"{base}/sources")
    async def promo_sources(request: Request, q: str = "") -> dict[str, Any]:
        """고를 수 있는 공시 요약문 — 보는 사람 기준 저장소(공용 계정은 설정에 따라 internal 제외,
        internal 은 규칙이 어떤 계정에도 빼 둔다)."""
        who = ctx.require_login(request)
        docs = await svc.sources(who, q[:1000])
        return {"sources": [source_view(ctx, d) for d in docs]}

    @app.post(f"{base}/ai/draft", status_code=201)
    async def make_draft(request: Request, body: PromoDraftIn) -> dict[str, Any]:
        """새 초안 — 이 요청을 받았을 때만 AI 를 부른다. 브라우저가 끊으면 멈춘다(499, 저장
        없음)."""
        ctx.require_login(request)
        owner = ctx.owner_key(request)
        project_id = None
        if body.project_id:
            owner, project = ctx.own_project(request, body.project_id)
            project_id = project.id
        try:
            doc = await cancel_on_disconnect(
                request,
                svc.create(
                    owner,
                    source_ref=body.source_ref.doc_id,
                    kinds=body.kinds,
                    project_id=project_id,
                ),
            )
        except rules.PromoInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except ProjectNotFound:
            raise HTTPException(404, PROJECT_NOT_FOUND) from None
        except ProjectUnreadable:
            raise ctx.unreadable("project", project_id or "") from None
        except (DocRejected, ProjectRejected) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"promo": promo_view(ctx, doc)}

    @app.get(f"{base}/{{doc_id}}")
    async def get_promo(request: Request, doc_id: str) -> dict[str, Any]:
        view = _read(request, doc_id)
        return {"promo": promo_view(ctx, view.doc, shared=view.shared)}

    @app.put(f"{base}/{{doc_id}}")
    async def save_promo(request: Request, doc_id: str, body: PromoEditIn) -> dict[str, Any]:
        owner, doc = _own(request, doc_id)
        edits = {
            k: v.model_dump()
            for k, v in (("press", body.press), ("news", body.news), ("video", body.video))
            if v is not None
        }
        try:
            result = await svc.save_edit(owner, doc, base_version=body.base_version, edits=edits)
        except rules.PromoInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        except DocUnreadable:
            raise ctx.unreadable("doc", doc_id) from None
        except DocConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except DocRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"promo": promo_view(ctx, result.doc), "saved": result.saved}

    @app.post(f"{base}/{{doc_id}}/ai/redraft")
    async def redraft_promo(request: Request, doc_id: str, body: PromoRedraftIn) -> dict[str, Any]:
        """다시 만들기 — 사용자가 눌렀을 때만. 같은 요약문·같은 갈래로 새 버전."""
        ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        if body.base_version != doc.version:
            raise HTTPException(409, CONFLICT)
        try:
            result = await cancel_on_disconnect(
                request, svc.redraft(owner, doc, base_version=body.base_version)
            )
        except rules.PromoInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except PromoAiFailed as exc:
            # 저장하지 않았다 — 지금 글(사람이 고친 글 포함)은 그대로
            raise HTTPException(
                503, rules.redraft_failed_notice(reason_label(exc.reason))
            ) from None
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        except DocConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except DocRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"promo": promo_view(ctx, result.doc), "saved": result.saved}

    @app.get(f"{base}/{{doc_id}}/hwpx")
    async def promo_hwpx(request: Request, doc_id: str) -> Response:
        doc = _read(request, doc_id).doc
        try:
            data = svc.render(doc)
        except (RenderRejected, RuntimeError):
            raise HTTPException(409, RENDER_FAILED) from None
        source = rules.read_source(doc.meta)
        stamp = ctx.today().strftime("%Y%m%d")
        name = safe_title(f"성과 홍보문 {source.title}".strip())
        return Response(
            content=data,
            media_type=HWPX_MEDIA_TYPE,
            headers={
                "content-disposition": content_disposition(
                    f"{name}_{stamp}.hwpx", f"promo-{stamp}.hwpx"
                ),
                "x-rra-version": str(doc.version),
            },
        )
