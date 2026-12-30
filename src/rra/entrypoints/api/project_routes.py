"""과제 폴더·작업 문서 경로 (ADR 0092, docs/architecture.md §4.33).

- GET    /v1/projects                 내 과제 (과제에 달리지 않은 제안서는 이때 과제로 들어간다)
- POST   /v1/projects                 새 과제
- GET    /v1/projects/{id}            과제 폴더 — 단계·문서·기한·확장이 더한 칸
- PATCH  /v1/projects/{id}            제목·착수일·완료예정일
- DELETE /v1/projects/{id}            빈 과제만 (문서가 남아 있으면 409)
- POST   /v1/projects/{id}/docs       과제에 새 작업 문서
- GET    /v1/docs/{id}                작업 문서 (`?version=N` 이면 그 버전)
- PUT    /v1/docs/{id}                저장 — `base_version` 필수, 바뀐 것이 있을 때만 새 버전
                                     (만들기·저장 때 기능의 저장 규칙 `add_doc_guard`)
- DELETE /v1/docs/{id}
- GET    /v1/docs/{id}/versions       버전 목록
- GET    /v1/docs/{id}/hwpx           서식이 있는 문서를 한글 파일로 (FormRendererPort)
- GET    /v1/forms                    등록된 서식과 항목 구조
- GET    /v1/runs/{id}/project        그 제안서가 든 과제 (화면의 경로 표시용)

공유(`ctx.add_doc_access`)로 열린 남의 문서는 `GET /v1/docs/{id}`(지금 버전 본문)와 `…/hwpx`(지금
버전)만 열린다 — 옛 버전·버전 목록·첨부 이름·소유자의 과제는 주지 않는다.

잠긴 문서(ADR 0108 — 이 코드가 모르는 종류·모르는 규칙 `meta.needs` 가 걸린 문서): 과제 응답의
문서 줄에 `locked: true` 로 보이고(과제에 달리지 않은 것은 `GET /v1/projects` 의 `locked_docs`),
`DELETE /v1/docs/{id}` 만 된다. 읽기·저장·버전·한글 파일은 409 `code=doc_locked` — 응답의 `doc` 에
제목·종류 이름·`locked` 만 싣는다(내용 없음). 요청 모델은 `meta` 를 받지 않는다(표식을 공용
경로로 건드릴 수 없다).

로직은 여기 두지 않는다 — ProjectManager 호출과 응답 모양 변환만. 모든 경로는 로그인이 필요하고
(인증 미들웨어) 바꾸는 요청은 CSRF 헤더가 필요하다. 남의 과제·문서·없는 것은 같은 404. 새 POST
경로는 `domain/rules/guest_cap` 의 새 기능 규약(접두어 아래, `ai` 구간 없음 = 일반 요청)에 걸린다.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from rra.application.ports import (
    DocNotFound,
    DocUnreadable,
    ProjectNotFound,
    ProjectUnreadable,
    RunNotFound,
)
from rra.application.ports.form_renderer import FormFillIncomplete
from rra.application.ports.renderer import RenderRejected
from rra.application.services.project_manager import (
    DocConflict,
    DocRejected,
    LockedDoc,
    ProjectRejected,
)
from rra.application.usecases.planned_outcomes import confirmed_field
from rra.domain.models import Principal
from rra.domain.models.form import FormSpec
from rra.domain.models.project import Project, WorkDoc
from rra.domain.rules import forms as form_rules
from rra.domain.rules import project_docs as doc_rules
from rra.domain.rules import report_phase as report_rules
from rra.domain.rules.project_docs import UNSET, last_updated
from rra.domain.rules.run_title import safe_title
from rra.domain.rules.shared_view import shared_doc
from rra.entrypoints.api.context import (
    DOC_NOT_FOUND,
    PROJECT_NOT_FOUND,
    ApiContext,
    DocLockedProblem,
)
from rra.entrypoints.api.schemas_projects import DocCreateIn, DocSaveIn, ProjectIn, ProjectPatchIn
from rra.entrypoints.views import content_disposition
from rra.entrypoints.views_projects import (
    doc_payload,
    doc_version_payload,
    form_payload,
    locked_doc_payload,
    project_payload,
    stages_payload,
)

HWPX_MEDIA_TYPE = "application/hwp+zip"
RUN_NOT_FOUND = "제안서를 찾을 수 없습니다."
NO_FORM = "서식이 없는 문서는 한글 파일로 내려받을 수 없습니다."
UNKNOWN_FORM = "모르는 서식입니다."
PROPOSAL_FORM = "제안서는 제안서 화면의 [최종 마무리]에서 내려받습니다."
RENDER_FAILED = "한글 파일을 만들지 못했습니다. 관리자에게 알려 주십시오."
logger = logging.getLogger("rra.api.projects")
VALUES = "values"  # 서식이 있는 문서의 내용에서 항목 값이 든 칸
# 과제 폴더가 차지하는 주소 앞머리 — 꺼져 있으면 이 아래는 어떤 메서드로 와도 404
PREFIXES: tuple[str, ...] = ("projects", "docs", "forms")
# 과제 폴더 틀이 아는 규칙 이름(ADR 0108 — `meta.needs` 표식). 틀이 문서에 새 확인 절차·저장 규칙을
# 걸면 여기에 `"projects.<규칙>"` 을 적고 그 문서를 만들 때 표식을 단다.
CAPS: tuple[str, ...] = ()


def form_values(form: FormSpec, values: Any) -> dict[str, Any]:
    """서식 값 맞추기 — 맞지 않으면 422. 안내에는 서식 이름과 항목 제목만 쓴다(서식 id·항목 key 같은
    내부 이름은 내보내지 않는다)."""
    if not isinstance(values, dict):
        raise HTTPException(422, f"{form.name} — 항목 값의 모양이 올바르지 않습니다.")
    if any(form.section(str(key)) is None for key in values):
        raise HTTPException(422, f"{form.name} — 서식에 없는 항목이 들어 있습니다.")
    out: dict[str, Any] = {}
    for section in form.sections:
        try:
            out[section.key] = form_rules.normalize_value(section, values.get(section.key))
        except form_rules.FormValueError:
            detail = f"{form.name} — '{section.title}' 항목의 값을 확인해 주십시오."
            raise HTTPException(422, detail) from None
    return out


def register(app: FastAPI, ctx: ApiContext, *, list_forms: Any | None = None) -> None:
    projects = ctx.projects
    base = ctx.prefix
    ctx.learn_caps("projects", CAPS)

    async def _doc_locked(_request: Request, exc: DocLockedProblem) -> JSONResponse:
        """잠긴 문서 — 409 problem+json 에 제목·종류 이름·`locked` 만 붙인다(내용 없음). 공용
        경로와 기능 경로(`ctx.own_doc`·`ctx.read_doc`)가 모두 이 응답으로 나간다."""
        plain = ctx.problem(exc.status, exc.detail, code=exc.code)
        body = json.loads(bytes(plain.body))
        body["doc"] = locked_doc_payload(exc.doc, ctx.clean, exc.reason)
        return JSONResponse(body, status_code=plain.status_code, media_type=plain.media_type)

    app.add_exception_handler(DocLockedProblem, _doc_locked)

    # ── 응답 조립 (확장 훅의 예외는 ctx 가 그 훅만 건너뛴다 — 여기서 500 이 나지 않는다) ──
    def _project_out(project: Project, who: Principal) -> dict[str, Any]:
        today = ctx.today()
        return project_payload(
            project,
            today=today,
            clean=ctx.clean,
            deadlines=ctx.deadlines_of(project, today),
            extra=ctx.extra_fields(project, who),
        )

    def _form(doc: WorkDoc) -> FormSpec | None:
        return ctx.forms.get(doc.form_id) if doc.form_id else None

    def _report_spec(form: FormSpec | None) -> FormSpec | None:
        """보고서 값을 견줄 서식(ADR 0114) — 붙은 서식, 없으면 보고서 서식(별지 제6호)."""
        return form if form is not None else ctx.forms.get(report_rules.REPORT_FORM)

    def _doc_out(
        owner: str, doc: WorkDoc, *, latest: int | None = None, shared: bool = False
    ) -> dict[str, Any]:
        project = files = None
        if not shared:  # 공유로 열린 문서에는 소유자의 과제·첨부 이름을 주지 않는다
            project = projects.project_brief(owner, doc.project_id) if doc.project_id else None
            files = projects.list_files(owner, doc.id)
        return doc_payload(
            doc,
            clean=ctx.clean,
            clean_data=ctx.clean_data,
            project=project,
            form=_form(doc),
            files=files or (),
            latest=latest,
            shared=shared,
        )

    def _for_reader(request: Request, owner: str, doc: WorkDoc) -> WorkDoc:
        """주인만 보는 칸이 있는 문서를 관리자가 열면 공유받은 사람과 같은 칸만."""
        if doc.kind in doc_rules.OWNER_ONLY_KINDS and owner != ctx.owner_key(request):
            seen = shared_doc(doc, ctx.forms)
            return seen.model_copy(update={"project_id": doc.project_id})
        return doc

    def _content(form: FormSpec | None, content: dict[str, Any] | None) -> dict[str, Any] | None:
        """저장할 내용 — 글자는 clean 을 거치고, 서식이 있는 문서의 값은 서식 모양으로 맞춘다."""
        if content is None:
            return None
        cleaned = ctx.clean_data(content)
        if form is not None and VALUES in cleaned:
            cleaned[VALUES] = form_values(form, cleaned[VALUES])
        return cleaned

    # ── 과제 ──────────────────────────────────────────────
    @app.get(f"{base}/projects")
    async def list_projects_route(request: Request) -> dict[str, Any]:
        who = ctx.require_login(request)
        if who.is_admin:  # 관리자: 모든 사용자의 과제 (제안서와 같은 규칙)
            owners = sorted({*projects.owners(), ctx.owner_key(request)})
        else:
            owners = [ctx.owner_key(request)]
        found: list[Project] = []
        stray: list[LockedDoc] = []  # 과제에 달리지 않은 잠긴 문서 (ADR 0108 — 사라지지 않게)
        for owner in owners:
            mine = projects.list_projects(owner)
            found.extend(mine)
            shown = {d.doc_id for p in mine for d in p.documents}
            stray.extend(d for d in projects.locked_docs(owner) if d.doc.id not in shown)
        if len(owners) > 1:
            found.sort(key=lambda p: (last_updated(p), p.id), reverse=True)
            stray.sort(key=lambda d: (d.doc.updated_at or d.doc.created_at, d.doc.id), reverse=True)
        return {
            "projects": [_project_out(p, who) for p in found],
            "stages": stages_payload(),
            "locked_docs": [locked_doc_payload(d.doc, ctx.clean, d.reason) for d in stray],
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
        except ProjectUnreadable:
            raise ctx.unreadable("project", project_id) from None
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
        except ProjectUnreadable:
            raise ctx.unreadable("project", project_id) from None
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
        except ProjectUnreadable:
            raise ctx.unreadable("project", "") from None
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
        try:
            if form is not None:  # 문서 종류와 서식의 짝 (domain 규칙)
                doc_rules.check_form_kind(body.kind, form.doc_kind, form.renderer)
            content = _content(form, body.content)
            if content is None:
                content = {VALUES: form_values(form, {})} if form is not None else {}
            # 기능이 정한 저장 규칙(`ctx.add_doc_guard`) — 공용 경로로 규칙을 건너뛰지 못하게
            content = ctx.guard_content(body.kind, None, content, ctx.who(request))
            content = _content(form, content)  # 규칙이 돌려준 값도 같은 정리(제어 문자·서식 값)
            # 보고서의 중간·완료 고른 값(ADR 0106 덧붙임) — 모르는 값은 422
            content = report_rules.report_content(body.kind, content or {}, spec=_report_spec(form))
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
        except ProjectUnreadable:
            raise ctx.unreadable("project", project_id) from None
        except (DocRejected, ProjectRejected, report_rules.ReportPhaseError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"doc": _doc_out(owner, doc)}

    @app.get(f"{base}/docs/{{doc_id}}")
    async def get_doc_route(
        request: Request,
        doc_id: str,
        version: int | None = Query(default=None, ge=1, le=10_000),
    ) -> dict[str, Any]:
        if version is not None:  # 옛 버전은 소유자(와 관리자)만
            owner, doc = ctx.own_doc(request, doc_id, version=version)
            latest = ctx.own_doc(request, doc_id)[1].version
            return {"doc": _doc_out(owner, _for_reader(request, owner, doc), latest=latest)}
        view = ctx.read_doc(request, doc_id)  # 지금 버전 — 공유받은 사람에게도 열린다
        found = view.doc if view.shared else _for_reader(request, view.owner, view.doc)
        return {"doc": _doc_out(view.owner, found, shared=view.shared)}

    @app.put(f"{base}/docs/{{doc_id}}")
    async def save_doc_route(request: Request, doc_id: str, body: DocSaveIn) -> dict[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id)
        if doc.kind in doc_rules.OWNER_ONLY_KINDS and owner != ctx.owner_key(request):
            raise HTTPException(404, DOC_NOT_FOUND)
        content = _content(_form(doc), body.content)
        if content is not None:  # 기능이 정한 저장 규칙(`ctx.add_doc_guard`)
            content = _content(
                _form(doc), ctx.guard_content(doc.kind, doc, content, ctx.who(request))
            )
            try:  # 보고서의 중간·완료 — 보내지 않으면 지금 값을 둔다(ADR 0106 덧붙임)
                content = report_rules.report_content(
                    doc.kind, content or {}, doc.content, spec=_report_spec(_form(doc))
                )
            except report_rules.ReportPhaseError as exc:
                raise HTTPException(422, str(exc)) from exc
        try:
            result = projects.save_doc(
                owner,
                doc_id,
                base_version=body.base_version,
                title=ctx.clean(body.title) if body.title is not None else UNSET,
                status=body.status if body.status is not None else UNSET,
                content=content if content is not None else UNSET,
            )
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        except DocUnreadable:
            raise ctx.unreadable("doc", doc_id) from None
        except DocConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except DocRejected as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"doc": _doc_out(owner, result.doc), "saved": result.saved}

    @app.delete(f"{base}/docs/{{doc_id}}", status_code=204)
    async def delete_doc_route(request: Request, doc_id: str) -> Response:
        owner, _ = ctx.own_doc(request, doc_id, allow_locked=True)  # 잠긴 문서도 지울 수 있다
        try:
            projects.delete_doc(owner, doc_id)
        except DocNotFound:
            raise HTTPException(404, DOC_NOT_FOUND) from None
        return Response(status_code=204)

    @app.get(f"{base}/docs/{{doc_id}}/versions")
    async def doc_versions_route(request: Request, doc_id: str) -> dict[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id)  # 버전 목록은 소유자(와 관리자)만
        try:
            versions = projects.doc_versions(owner, doc_id)
        except DocUnreadable:
            raise ctx.unreadable("doc", doc_id) from None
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
        """서식이 있는 문서 → 한글 파일. 양식 원본이 있으면 그 칸만 채우고, 없으면 항목 정리본.
        옛 버전은 소유자(와 관리자)만, 지금 버전은 공유받은 사람도.
        보고서의 지금 버전을 소유자가 받을 때, 분야 칸이 비어 있으면 과제에서 확인한 분야로 채워
        나간다(ADR 0124 — 저장하지 않는다). 옛 버전과 공유받은 사람의 파일은 저장된 값 그대로."""
        field = None
        if version is not None:
            _, doc = ctx.own_doc(request, doc_id, version=version)
        else:
            view = ctx.read_doc(request, doc_id)
            doc = view.doc
            if doc.kind == report_rules.REPORT_KIND and not view.shared:
                field = confirmed_field(ctx.services.get("outcomes"), view.owner, doc.project_id)
        form = _form(doc)
        values = doc.content.get(VALUES)
        if VALUES not in doc.content and doc.kind == report_rules.REPORT_KIND:
            values = {}  # 화면에서 갓 붙인 보고서에는 값 칸이 없다 — 빈 양식을 준다
        if form is None or not isinstance(values, dict) or ctx.form_renderer is None:
            raise HTTPException(409, NO_FORM)
        if form.renderer == "proposal":
            raise HTTPException(409, PROPOSAL_FORM)
        try:
            filled = report_rules.with_confirmed_field(
                form, doc.kind, form_values(form, values), field
            )
            data = ctx.form_renderer.render(form, filled)
        except FormFillIncomplete as exc:
            names = [s.title if (s := form.section(key)) else "항목" for key in exc.unfilled]
            detail = "양식 원본에서 칸을 찾지 못한 항목이 있습니다: " + ", ".join(names)
            return ctx.problem(409, detail, code="form_fill_incomplete")
        except RenderRejected as exc:  # 메시지에 서식 id 가 들어 있을 수 있다 — 종류만 로그에
            logger.warning("api.projects.render_rejected error=%s", type(exc).__name__)
            raise HTTPException(409, RENDER_FAILED) from None
        original = form.renderer == "form_fill" and ctx.form_renderer.has_original(form)
        stamp = ctx.today().strftime("%Y%m%d")
        filename = f"{safe_title(form.name)}_{stamp}.hwpx"
        return Response(
            content=data,
            media_type=HWPX_MEDIA_TYPE,
            headers={
                "content-disposition": content_disposition(filename, f"{form.id}-{stamp}.hwpx"),
                "x-rra-version": str(doc.version),
                "x-rra-form": "original" if original else "outline",  # 원본 채움인가 정리본인가
            },
        )

    # ── 서식 ──────────────────────────────────────────────
    @app.get(f"{base}/forms")
    async def forms_route(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        listings = {row.id: row for row in list_forms()} if list_forms is not None else {}
        return {"forms": [form_payload(spec, listings.get(fid)) for fid, spec in ctx.forms.items()]}
