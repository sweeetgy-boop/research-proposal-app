"""연구동향보고서 REST (ADR 0100) — 서비스는 `TrendReports`(조립 `rra.compose_ext.trends`).

- GET  /v1/trends                     내 보고서 목록 (최근 고친 것부터)
- POST /v1/trends/ai/report           새 보고서 `{topic, keywords?, project_id?}` — 이때만 검색·AI
- GET  /v1/trends/{doc_id}            보고서 (공유받은 사람에게도 지금 버전)
- PUT  /v1/trends/{doc_id}            고친 문장 저장 `{base_version, sections}` — 출처 없는 문장 422
- POST /v1/trends/{doc_id}/ai/refresh 다시 만들기 `{base_version}` (사용자가 눌렀을 때만) → 새 버전
- GET  /v1/trends/{doc_id}/hwpx       한글 파일 (정리본 — 구획 6개 + 출처 표)

로그인한 누구나 쓴다. 자료 범위는 문서(과제에 달면 과제) **소유자 기준** — 관리자가 공용 계정의
보고서를 다시 만들거나 공용 계정 과제에 만들어도 internal 자료는 들지 않는다. 남의 문서·다른 종류의
문서·없는 것은 같은 404. AI·실시간 검색을 부르는 POST 는 경로에 `/ai/` 구간이 있다(공용 계정 상한
규약). 응답에는 내부 문서 번호가 없다 — 출처는 번호·제목·기관·연도·자료원·링크로만. 글은 모두
`clean` 을 거친다. 로직은 여기 두지 않는다 — 서비스 호출과 응답 모양 변환만.

화면·응답·한글 파일은 저장 내용을 그대로 그리지 않고 `rules.verified` 를 거친다 — 출처 줄은 만들 때
문서 meta 에 둔 원본 출처 목록(지문)과 맞는 것만 남기고 표시 글도 원본에서 가져온다(meta 는 공용
저장 경로가 바꿀 수 없다). 공용 경로에는 저장 규칙(`ctx.add_doc_guard`)을 건다 — 만들기는 거절,
고치기는 문장 글·기존 출처 번호 고르기만(`rules.apply_full_content` → 전용 경로와 같은
`apply_edit`), 앱이 정한 칸은 지금 문서의 값을 둔다. 꺼지면 틀이 이 종류를 공용 경로로 만들거나
고칠 수 없게 한다.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports import DocNotFound, DocUnreadable, ProjectNotFound, ProjectUnreadable
from rra.application.ports.renderer import RenderRejected
from rra.application.services.project_manager import DocConflict, DocRejected, ProjectRejected
from rra.application.usecases.argon_first import reason_label
from rra.domain.models.trend_report import (
    CATEGORY_LABELS,
    PART_TITLES,
    SECTION_PART,
    SECTION_TITLES,
)
from rra.domain.rules import trend_report as rules
from rra.domain.rules.project_docs import GuardRejected
from rra.domain.rules.run_title import safe_title
from rra.domain.rules.shared_view import shared_response
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import DOC_NOT_FOUND, PROJECT_NOT_FOUND
from rra.entrypoints.views import content_disposition

# 이 기능이 가진 문서 종류 — 켜졌으면 저장 규칙(add_doc_guard)이 있어야 앱이 뜨고, 꺼졌으면 공용
# 경로로 이 종류의 내용을 만들거나 고칠 수 없다(ADR 0092 덧붙임, 메인 #227)
DOC_KINDS = ("trend_report",)
HWPX_MEDIA_TYPE = "application/hwp+zip"
RENDER_FAILED = "한글 파일을 만들지 못했습니다. 관리자에게 알려 주십시오."
PARTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("summary", ("summary",)),
    ("research", ("domestic", "foreign")),
    ("patents", ("patents",)),
    ("own", ("own",)),
    ("implications", ("implications",)),
    ("sources", ()),
)


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReportIn(_In):
    topic: str = Field(max_length=1000)
    keywords: list[str] = Field(default_factory=list, max_length=20)
    project_id: str | None = Field(default=None, max_length=40)


class RefreshIn(_In):
    base_version: int = Field(ge=1, le=10_000)


class SentenceIn(_In):
    text: str = Field(max_length=4000)
    sources: list[int] = Field(default_factory=list, max_length=20)


class SectionIn(_In):
    key: str = Field(max_length=40)
    sentences: list[SentenceIn] = Field(default_factory=list, max_length=60)


class EditIn(_In):
    base_version: int = Field(ge=1, le=10_000)
    sections: list[SectionIn] = Field(max_length=12)


# ── 응답 모양 ───────────────────────────────────────────
def _source_row(entry: Any) -> dict[str, Any]:
    return {
        "n": entry.n,
        "title": entry.title,
        "by": entry.by,
        "year": entry.year,
        "source_label": entry.source_label,
        "url": entry.url,
        "category_label": CATEGORY_LABELS.get(entry.category or "", ""),
    }


def shown_content(doc: Any) -> Any:
    """보일 보고서 — 저장 내용을 원본 출처 목록(meta)과 대조한 것(`rules.verified`)."""
    return rules.verified(rules.read_content(doc.content), rules.read_catalog(doc.meta))


def report_view(ctx: Any, doc: Any, *, shared: bool = False) -> dict[str, Any]:
    content = shown_content(doc)
    sections = []
    for section in content.sections:
        shown = section.sentences
        status = "ok" if shown else section.status
        sections.append(
            {
                "key": section.key,
                "title": SECTION_TITLES[section.key],
                "part": SECTION_PART[section.key],
                "status": status,
                "status_label": None if shown else rules.status_label(status),
                "found": section.found,
                "sentences": [{"text": s.text, "sources": list(s.sources)} for s in shown],
                "materials": [_source_row(m) for m in section.materials],
            }
        )
    ai = content.ai
    search = content.search
    view = {
        "doc_id": doc.id,
        "version": doc.version,
        "title": doc.title,
        "topic": content.topic,
        "keywords": list(content.keywords),
        "project_id": None if shared else doc.project_id,
        "updated_at": doc.updated_at,
        "shared": shared,
        "editable": not shared,
        "edited": content.edited,
        "notice": rules.header_notice(search.searched_at),
        "searched_at": rules.shown_time(search.searched_at),
        "search": {
            "queries": list(search.queries),
            "found": [{"label": c.label, "count": c.count} for c in search.found],
            "live_label": rules.live_overall_label(search.live_status),
            "live": [
                {
                    "label": c.label,
                    "count": c.count,
                    "status_label": rules.live_state_label(c.status),
                }
                for c in search.live
            ],
        },
        "dropped": content.dropped.total,
        "dropped_notice": rules.dropped_notice(content.dropped.total),
        "ai": {
            "ok": ai.ok,
            "called": ai.called,
            "notice": None if ai.ok else rules.ai_failed_notice(reason_label(ai.reason)),
        },
        "parts": [
            {"key": key, "title": PART_TITLES[key], "sections": list(keys)} for key, keys in PARTS
        ],
        "sections": sections,
        "sources": [_source_row(s) for s in content.sources],
        "trust": "untrusted",
    }
    out = ctx.clean_data(view)
    return shared_response("trends", out) if shared else out


def list_row(ctx: Any, doc: Any) -> dict[str, Any]:
    content = shown_content(doc)
    return ctx.clean_data(
        {
            "doc_id": doc.id,
            "title": doc.title,
            "topic": content.topic,
            "version": doc.version,
            "project_id": doc.project_id,
            "updated_at": doc.updated_at,
            "searched_at": rules.shown_time(content.search.searched_at),
            "sources": len(content.sources),
            "ai_ok": content.ai.ok,
        }
    )


def register(app, ctx) -> None:
    svc = ctx.services["trends"]
    base = f"{ctx.prefix}/trends"

    def guard(doc: Any, content: dict[str, Any], who: Any) -> dict[str, Any]:
        """공용 경로(`POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`)의 저장 규칙 — 동기·부작용
        없음. 만들기는 거절(이 기능의 AI 경로로만 만든다), 고치기는 문장 글·기존 출처 번호 고르기만
        받고 앱이 정한 칸은 지금 문서의 값을 둔다. 규칙 위반은 화면 문구로(GuardRejected)."""
        if doc is None:
            raise GuardRejected(rules.CREATE_ELSEWHERE)
        try:
            return svc.common_save(doc, content)
        except rules.TrendInputError as exc:
            raise GuardRejected(str(exc)) from None

    ctx.add_doc_guard("trends", rules.DOC_KIND, guard)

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
    async def list_reports(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        docs = svc.list_reports(ctx.owner_key(request))
        return {"reports": [list_row(ctx, d) for d in docs]}

    @app.post(f"{base}/ai/report", status_code=201)
    async def make_report(request: Request, body: ReportIn) -> dict[str, Any]:
        """새 보고서 — 이 요청을 받았을 때만 실시간 검색·저장 자료 검색·AI 를 부른다. 오래 걸릴 수
        있다(실시간 검색 대기 + AI). 브라우저가 끊으면 작업을 멈춘다(499, 저장하지 않는다)."""
        ctx.require_login(request)
        owner = ctx.owner_key(request)
        project_id = None
        if body.project_id:
            # 남의 과제·없는 과제 404. 과제에 달면 문서 소유자 = 과제 소유자(자료 범위도 그 사람)
            owner, project = ctx.own_project(request, body.project_id)
            project_id = project.id
        try:
            doc = await cancel_on_disconnect(
                request,
                svc.create(owner, topic=body.topic, keywords=body.keywords, project_id=project_id),
            )
        except rules.TrendInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except ProjectNotFound:
            raise HTTPException(404, PROJECT_NOT_FOUND) from None
        except ProjectUnreadable:
            raise ctx.unreadable("project", project_id or "") from None
        except (DocRejected, ProjectRejected) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"report": report_view(ctx, doc)}

    @app.get(f"{base}/{{doc_id}}")
    async def get_report(request: Request, doc_id: str) -> dict[str, Any]:
        view = _read(request, doc_id)
        return {"report": report_view(ctx, view.doc, shared=view.shared)}

    @app.put(f"{base}/{{doc_id}}")
    async def save_report(request: Request, doc_id: str, body: EditIn) -> dict[str, Any]:
        owner, doc = _own(request, doc_id)
        edits = [s.model_dump() for s in body.sections]
        try:
            result = svc.save_edit(owner, doc, base_version=body.base_version, edits=edits)
        except rules.TrendInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        except DocUnreadable:
            raise ctx.unreadable("doc", doc_id) from None
        except DocConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except DocRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"report": report_view(ctx, result.doc), "saved": result.saved}

    @app.post(f"{base}/{{doc_id}}/ai/refresh")
    async def refresh_report(request: Request, doc_id: str, body: RefreshIn) -> dict[str, Any]:
        """다시 만들기 — 사용자가 눌렀을 때만. 지금 다시 검색해 같은 문서의 새 버전으로 저장한다."""
        ctx.require_login(request)
        owner, doc = _own(request, doc_id)  # 자료 범위는 문서 소유자 기준(누른 사람이 관리자여도)
        if body.base_version != doc.version:
            raise HTTPException(
                409, "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 눌러 주십시오."
            )
        try:
            result = await cancel_on_disconnect(
                request, svc.refresh(owner, doc, base_version=body.base_version)
            )
        except rules.TrendInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        except DocConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except DocRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"report": report_view(ctx, result.doc), "saved": result.saved}

    @app.get(f"{base}/{{doc_id}}/hwpx")
    async def report_hwpx(request: Request, doc_id: str) -> Response:
        view = _read(request, doc_id)
        doc = view.doc
        try:
            data = svc.render(doc, shared=view.shared)
        except (RenderRejected, RuntimeError):
            raise HTTPException(409, RENDER_FAILED) from None
        content = shown_content(doc)
        stamp = ctx.today().strftime("%Y%m%d")
        name = safe_title(f"연구동향보고서 {content.topic}".strip())
        return Response(
            content=data,
            media_type=HWPX_MEDIA_TYPE,
            headers={
                "content-disposition": content_disposition(
                    f"{name}_{stamp}.hwpx", f"trend-report-{stamp}.hwpx"
                ),
                "x-rra-version": str(doc.version),
            },
        )
