"""과제 폴더·작업 문서 경로 (ADR 0092, docs/architecture.md §4.33).

- GET    /v1/projects                 내 과제 (과제에 달리지 않은 제안서는 이때 과제로 들어간다)
- POST   /v1/projects                 새 과제
- GET    /v1/projects/{id}            과제 폴더 — 단계·문서·기한·확장이 더한 칸
- PATCH  /v1/projects/{id}            제목·착수일·완료예정일
- DELETE /v1/projects/{id}            빈 과제만 (문서가 남아 있으면 409)
- POST   /v1/projects/{id}/docs       과제에 새 작업 문서
- GET    /v1/docs/{id}                작업 문서 (`?version=N` 이면 그 버전)
- PUT    /v1/docs/{id}                저장 — 바뀐 것이 있을 때만 새 버전 (`saved`)
- DELETE /v1/docs/{id}
- GET    /v1/docs/{id}/versions       버전 목록
- GET    /v1/docs/{id}/hwpx           서식이 있는 문서를 한글 파일로 (FormRendererPort)
- GET    /v1/forms                    등록된 서식과 항목 구조
- GET    /v1/runs/{id}/project        그 제안서가 든 과제 (화면의 경로 표시용)

로직은 여기 두지 않는다 — ProjectManager 호출과 응답 모양 변환만. 모든 경로는 로그인이 필요하고
(인증 미들웨어) 바꾸는 요청은 CSRF 헤더가 필요하다. 남의 과제·문서·없는 것은 같은 404. 새 POST
경로는 `domain/rules/guest_cap` 의 새 기능 규약(접두어 아래, `ai` 구간 없음 = 일반 요청)에 걸린다.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response

from rra.application.ports import DocNotFound, ProjectNotFound, RunNotFound
from rra.application.ports.form_renderer import FormFillIncomplete
from rra.application.ports.renderer import RenderRejected
from rra.application.services.project_manager import DocConflict, DocRejected, ProjectRejected
from rra.domain.models import Principal
from rra.domain.models.form import FormSpec
from rra.domain.models.project import Project, WorkDoc
from rra.domain.rules import forms as form_rules
from rra.domain.rules import project_deadlines as deadline_rules
from rra.domain.rules.project_docs import UNSET
from rra.domain.rules.run_title import safe_title
from rra.entrypoints.api.context import DOC_NOT_FOUND, PROJECT_NOT_FOUND, ApiContext
from rra.entrypoints.api.schemas_projects import DocCreateIn, DocSaveIn, ProjectIn, ProjectPatchIn
from rra.entrypoints.views import content_disposition
from rra.entrypoints.views_projects import (
    doc_payload,
    doc_version_payload,
    form_payload,
    project_payload,
    stages_payload,
)

HWPX_MEDIA_TYPE = "application/hwp+zip"
RUN_NOT_FOUND = "제안서를 찾을 수 없습니다."
NO_FORM = "서식이 없는 문서는 한글 파일로 내려받을 수 없습니다."
UNKNOWN_FORM = "모르는 서식입니다."
PROPOSAL_FORM = "제안서는 제안서 화면의 [최종 마무리]에서 내려받습니다."
VALUES = "values"  # 서식이 있는 문서의 내용에서 항목 값이 든 칸
# 과제 폴더가 차지하는 주소 앞머리 — 꺼져 있으면 이 아래는 어떤 메서드로 와도 404
PREFIXES: tuple[str, ...] = ("projects", "docs", "forms")


def register(app: FastAPI, ctx: ApiContext, *, list_forms: Any | None = None) -> None:
    projects = ctx.projects
    base = ctx.prefix

    # ── 응답 조립 ─────────────────────────────────────────
    def _project_out(project: Project, who: Principal) -> dict[str, Any]:
        today = ctx.today()
        deadlines = deadline_rules.merge_deadlines(
            deadline_rules.own_deadlines(project),
            *(source(project, today) for source in ctx.deadline_sources),
        )
        extra: dict[str, Any] = {}
        for enrich in ctx.project_enrichers:
            for key, value in (enrich(project, who) or {}).items():
                if key in extra:
                    raise ValueError(f"과제 응답의 칸이 겹칩니다: {key}")
                extra[key] = value
        return project_payload(
            project, today=today, clean=ctx.clean, deadlines=deadlines, extra=extra
        )

    def _form(doc: WorkDoc) -> FormSpec | None:
        return ctx.forms.get(doc.form_id) if doc.form_id else None

    def _doc_out(owner: str, doc: WorkDoc, *, latest: int | None = None) -> dict[str, Any]:
        project = None
        if doc.project_id:
            try:
                project = projects.get_project(owner, doc.project_id)
            except ProjectNotFound:
                project = None
        return doc_payload(
            doc,
            clean=ctx.clean,
            clean_data=ctx.clean_data,
            project=project,
            form=_form(doc),
            files=projects.list_files(owner, doc.id),
            latest=latest,
        )

    def _content(form: FormSpec | None, content: dict[str, Any] | None) -> dict[str, Any] | None:
        """저장할 내용 — 글자는 clean 을 거치고, 서식이 있는 문서의 값은 서식 모양으로 맞춘다."""
        if content is None:
            return None
        cleaned = ctx.clean_data(content)
        if form is not None and VALUES in cleaned:
            try:
                cleaned[VALUES] = form_rules.normalize(form, cleaned[VALUES])
            except form_rules.FormValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        return cleaned

    # ── 과제 ──────────────────────────────────────────────
    @app.get(f"{base}/projects")
    async def list_projects_route(request: Request) -> dict[str, Any]:
        who = ctx.require_login(request)
        if who.is_admin:  # 관리자: 모든 사용자의 과제 (제안서와 같은 규칙)
            owners = sorted({*projects.store.list_users(), ctx.owner_key(request)})
        else:
            owners = [ctx.owner_key(request)]
        found: list[Project] = []
        for owner in owners:
            found.extend(projects.list_projects(owner))
        if len(owners) > 1:
            found.sort(key=lambda p: (_project_stamp(p), p.id), reverse=True)
        return {
            "projects": [_project_out(p, who) for p in found],
            "stages": stages_payload(),
        }

    @app.post(f"{base}/projects", status_code=201)
    async def create_project_route(request: Request, body: ProjectIn) -> dict[str, Any]:
        who = ctx.require_login(request)
        try:
            project = projects.create_project(
                ctx.owner_key(request),
                ctx.clean(body.title),
                started_on=body.started_on,
                due_on=body.due_on,
            )
        except ProjectRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"project": _project_out(project, who), "stages": stages_payload()}

    @app.get(f"{base}/projects/{{project_id}}")
    async def get_project_route(request: Request, project_id: str) -> dict[str, Any]:
        _, project = ctx.own_project(request, project_id)
        return {"project": _project_out(project, ctx.who(request)), "stages": stages_payload()}

    @app.patch(f"{base}/projects/{{project_id}}")
    async def patch_project_route(
        request: Request, project_id: str, body: ProjectPatchIn
    ) -> dict[str, Any]:
        owner = ctx.project_owner(request, project_id)
        sent = body.model_fields_set
        if "title" in sent and body.title is None:
            raise HTTPException(422, "과제 제목을 적어 주십시오.")
        try:
            project = projects.update_project(
                owner,
                project_id,
                title=ctx.clean(body.title) if "title" in sent and body.title else UNSET,
                started_on=body.started_on if "started_on" in sent else UNSET,
                due_on=body.due_on if "due_on" in sent else UNSET,
            )
        except ProjectNotFound:
            raise HTTPException(404, PROJECT_NOT_FOUND) from None
        except ProjectRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"project": _project_out(project, ctx.who(request)), "stages": stages_payload()}

    @app.delete(f"{base}/projects/{{project_id}}", status_code=204)
    async def delete_project_route(request: Request, project_id: str) -> Response:
        owner = ctx.project_owner(request, project_id)
        try:
            projects.delete_project(owner, project_id)
        except ProjectNotFound:
            raise HTTPException(404, PROJECT_NOT_FOUND) from None
        except ProjectRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        return Response(status_code=204)

    @app.get(f"{base}/runs/{{run_id}}/project")
    async def run_project_route(request: Request, run_id: str) -> dict[str, Any]:
        """그 제안서가 든 과제 — 없으면 과제 하나를 만든다(목록을 볼 때와 같은 길)."""
        try:
            owner, rid = await ctx.own_run(request, run_id)
            project = projects.ensure_project_for_run(owner, rid)
        except (RunNotFound, ProjectNotFound):
            raise HTTPException(404, RUN_NOT_FOUND) from None
        return {"project": {"id": project.id, "title": ctx.clean(project.title)}}

    # ── 작업 문서 ─────────────────────────────────────────
    @app.post(f"{base}/projects/{{project_id}}/docs", status_code=201)
    async def create_doc_route(
        request: Request, project_id: str, body: DocCreateIn
    ) -> dict[str, Any]:
        owner = ctx.project_owner(request, project_id)
        form = None
        if body.form_id:
            form = ctx.forms.get(body.form_id)
            if form is None:
                raise HTTPException(422, UNKNOWN_FORM)
        content = _content(form, body.content)
        if content is None:
            content = {VALUES: form_rules.normalize(form, {})} if form is not None else {}
        try:
            doc = projects.create_doc(
                owner,
                kind=body.kind,
                title=ctx.clean(body.title),
                project_id=project_id,
                form_id=form.id if form is not None else None,
                content=content,
            )
        except ProjectNotFound:
            raise HTTPException(404, PROJECT_NOT_FOUND) from None
        except (DocRejected, ProjectRejected) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"doc": _doc_out(owner, doc)}

    @app.get(f"{base}/docs/{{doc_id}}")
    async def get_doc_route(
        request: Request,
        doc_id: str,
        version: int | None = Query(default=None, ge=1, le=10_000),
    ) -> dict[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id, version=version)
        latest = projects.get_doc(owner, doc_id).version if version is not None else None
        return {"doc": _doc_out(owner, doc, latest=latest)}

    @app.put(f"{base}/docs/{{doc_id}}")
    async def save_doc_route(request: Request, doc_id: str, body: DocSaveIn) -> dict[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id, write=True)
        content = _content(_form(doc), body.content)
        try:
            result = projects.save_doc(
                owner,
                doc_id,
                title=ctx.clean(body.title) if body.title is not None else UNSET,
                status=body.status if body.status is not None else UNSET,
                content=content if content is not None else UNSET,
                base_version=body.base_version,
            )
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        except DocConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except DocRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"doc": _doc_out(owner, result.doc), "saved": result.saved}

    @app.delete(f"{base}/docs/{{doc_id}}", status_code=204)
    async def delete_doc_route(request: Request, doc_id: str) -> Response:
        owner, _ = ctx.own_doc(request, doc_id, write=True)
        try:
            projects.delete_doc(owner, doc_id)
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        return Response(status_code=204)

    @app.get(f"{base}/docs/{{doc_id}}/versions")
    async def doc_versions_route(request: Request, doc_id: str) -> dict[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id)
        versions = projects.doc_versions(owner, doc_id)
        return {
            "doc_id": doc.id,
            "current": doc.version,
            "versions": [doc_version_payload(v, ctx.clean) for v in versions],
        }

    @app.get(f"{base}/docs/{{doc_id}}/hwpx")
    async def doc_hwpx_route(
        request: Request,
        doc_id: str,
        version: int | None = Query(default=None, ge=1, le=10_000),
    ) -> Response:
        """서식이 있는 문서 → 한글 파일. 양식 원본이 있으면 그 칸만 채우고, 없으면 항목 정리본."""
        _, doc = ctx.own_doc(request, doc_id, version=version)
        form = _form(doc)
        values = doc.content.get(VALUES)
        if form is None or not isinstance(values, dict) or ctx.form_renderer is None:
            raise HTTPException(409, NO_FORM)
        if form.renderer == "proposal":
            raise HTTPException(409, PROPOSAL_FORM)
        try:
            data = ctx.form_renderer.render(form, form_rules.normalize(form, values))
        except form_rules.FormValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except FormFillIncomplete as exc:
            names = [s.title if (s := form.section(key)) else key for key in exc.unfilled]
            detail = "양식 원본에서 칸을 찾지 못한 항목이 있습니다: " + ", ".join(names)
            return ctx.problem(409, detail, code="form_fill_incomplete")
        except RenderRejected as exc:
            raise HTTPException(409, str(exc)) from exc
        stamp = ctx.today().strftime("%Y%m%d")
        filename = f"{safe_title(form.name)}_{stamp}.hwpx"
        return Response(
            content=data,
            media_type=HWPX_MEDIA_TYPE,
            headers={
                "content-disposition": content_disposition(filename, f"{form.id}-{stamp}.hwpx"),
                "x-rra-version": str(doc.version),
            },
        )

    # ── 서식 ──────────────────────────────────────────────
    @app.get(f"{base}/forms")
    async def forms_route(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        listings = {row.id: row for row in list_forms()} if list_forms is not None else {}
        return {"forms": [form_payload(spec, listings.get(fid)) for fid, spec in ctx.forms.items()]}


def _project_stamp(project: Project) -> str:
    stamps = [project.updated_at, *(d.updated_at for d in project.documents)]
    return max((s for s in stamps if s), default="")
