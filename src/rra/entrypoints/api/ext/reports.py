"""보고서 한글 파일 올리기 REST (ADR 0110). 서비스는 `compose_ext/reports.py`(ReportUploadDesk).

- POST /v1/reports/files?project_id=…&phase=interim|final      올린 별지 제6호서식 HWPX → 새 보고서
                                                               문서(칸 값·중간/완료·원본 보관)
- POST /v1/reports/{doc_id}/files?base_version=N[&phase=…]     있는 보고서에 다시 올리기 — 값을
                                                               파일의 것으로 바꾼다
- GET  /v1/reports/{doc_id}/upload                             그 보고서에 마지막으로 올린 파일을
                                                               읽은 결과(없으면 null)
- GET  /v1/reports/projects/{project_id}/planned               "계획했던 성과" — 그 과제의 예상
                                                               성과(안)에서 고른 것만, 네 묶음으로
                                                               (참고용 — 보고서 값에 넣지 않는다,
                                                               ADR 0124)

몸통 = 파일(`…/files` 규약 — 본문 상한 20 MB). 읽기·고치기·한글 파일 내려받기는 공용 문서 경로
(`GET·PUT /v1/docs/{id}`, `GET /v1/docs/{id}/hwpx`) 그대로 — 새 PUT·새 문서 종류·저장 규칙 훅이 없다
(`report` 종류의 저장 규칙은 공용 경로가 부르는 `report_phase.report_content` — 중간·완료 확인,
글 칸·표 칸 5,000자, 서식 없이 붙인 보고서의 값 모양(ADR 0114). 올리기는 그 규칙을 지나지 않고
읽은 대로 넣는다). 올린 원본은 보관만 한다(내려받는 경로 없음). AI 를 부르지 않는다(경로에 `ai`
구간 없음).

로그인한 누구나(공용 계정 포함) **자기 과제·자기 문서만** — 남의 것은 404, 관리자는 소유자의 것으로.
로직은 두지 않는다 — 서비스 호출과 응답 모양 바꾸기만. 응답의 글은 `ctx.clean_data` 를 거친다.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Query, Request

from rra.application.ports import DocFileRejected, ProjectNotFound, ProjectUnreadable
from rra.application.ports.report_reader import ReportUnreadable
from rra.application.services.project_manager import DocConflict
from rra.application.usecases.planned_outcomes import planned_for_project
from rra.application.usecases.report_upload import NotAReport
from rra.domain.rules import report_phase as phase_rules
from rra.domain.rules import report_upload as rules
from rra.domain.rules.project_docs import DocRejected, ProjectRejected
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.views_projects import doc_payload

NOT_FOUND = "문서를 찾을 수 없습니다."
PHASE_NEEDED = "중간 보고서인지 완료 보고서인지 고르십시오."
VERSION_NEEDED = "문서를 새로 불러온 뒤 다시 올려 주십시오."
BUSY = "지금 올리는 파일이 많습니다. 잠시 뒤 다시 올려 주십시오."
READ_FAILED = {
    "empty": "빈 파일입니다.",
    "not_hwpx": (
        "한글(HWPX) 파일만 올릴 수 있습니다. 한/글에서 'HWPX' 형식으로 저장해 올려 주십시오."
    ),
    "too_large": "파일이 너무 크거나 압축이 지나치게 큽니다.",
    "unsafe": "파일 안의 구성이 안전하지 않아 열지 않았습니다.",
    "unreadable": "파일을 읽지 못했습니다. 한/글에서 다시 저장해 올려 주십시오.",
    "wrong_form": (
        "연구완료(중간) 보고서 서식이 아닙니다. "
        "세칙 별지 제6호서식의 한글 파일인지 확인해 주십시오."
    ),
    "blank_form": (
        "올린 파일에서 적힌 내용을 찾지 못했습니다. "
        "내용을 적은 연구완료(중간) 보고서 파일인지 확인해 주십시오."
    ),
}


def register(app, ctx) -> None:
    desk = ctx.services["reports"]
    spec = desk.spec
    base = f"{ctx.prefix}/reports"

    def _out(owner: str, doc: Any, *, saved: bool = True) -> dict[str, Any]:
        project = ctx.projects.project_brief(owner, doc.project_id) if doc.project_id else None
        return {
            "doc": doc_payload(
                doc,
                clean=ctx.clean,
                clean_data=ctx.clean_data,
                project=project,
                form=ctx.forms.get(doc.form_id) if doc.form_id else None,
                files=ctx.projects.list_files(owner, doc.id),
            ),
            "upload": _view(doc),
            "saved": saved,
        }

    def _view(doc: Any) -> dict[str, Any] | None:
        found = doc.meta.get(rules.META_KEY)
        if not isinstance(found, dict):
            return None
        chosen = str(doc.content.get(phase_rules.PHASE_KEY) or "")
        values = doc.content.get("values")
        # 올린 뒤 고친 칸은 '확인할 칸'에서 빠진다(지금 값과 올린 값의 지문을 견준다)
        now = values if isinstance(values, dict) else {}
        return ctx.clean_data(rules.upload_view(spec, found, chosen, now))

    def _phase(value: str | None, *, required: bool) -> str | None:
        if not value:
            if required:
                raise HTTPException(422, PHASE_NEEDED)
            return None
        try:
            return phase_rules.clean_phase(value)
        except phase_rules.ReportPhaseError as exc:
            raise HTTPException(422, str(exc)) from None

    async def _body(request: Request) -> bytes:
        data = await request.body()
        if len(data) > desk.settings.max_upload_bytes:
            raise HTTPException(413, READ_FAILED["too_large"])
        return data

    def _refused(exc: Exception) -> HTTPException:
        if isinstance(exc, ReportUnreadable):
            if exc.code == "busy":  # 동시에 읽는 파일이 많다 — 잠시 뒤 다시
                return HTTPException(503, BUSY)
            return HTTPException(422, READ_FAILED.get(exc.code, READ_FAILED["unreadable"]))
        if isinstance(exc, ProjectNotFound):
            return HTTPException(404, "과제를 찾을 수 없습니다.")
        if isinstance(exc, DocConflict):
            return HTTPException(409, str(exc))
        # DocRejected·ProjectRejected(문서 수 상한)·DocFileRejected·ReportPhaseError 의 화면 문구
        return HTTPException(422, str(exc))

    @app.post(f"{base}/files", status_code=201)
    async def upload_route(
        request: Request,
        project_id: str = Query(default="", max_length=64),
        phase: str = Query(default="", max_length=16),
    ) -> dict[str, Any]:
        ctx.require_login(request)
        owner, _ = ctx.own_project(request, project_id)
        chosen = _phase(phase, required=True)
        data = await _body(request)
        try:
            # 브라우저가 올리기를 끊으면 차례 기다리기·읽기를 멈춘다 — 499 (ADR 0038·0113)
            doc, _read = await cancel_on_disconnect(
                request, desk.create(owner, data, project_id, chosen)
            )
        except ProjectUnreadable:
            raise ctx.unreadable("project", project_id) from None
        except (
            ReportUnreadable,
            DocRejected,
            ProjectRejected,
            DocFileRejected,
            ProjectNotFound,
            phase_rules.ReportPhaseError,
        ) as exc:
            raise _refused(exc) from None
        return _out(owner, doc)

    @app.post(f"{base}/{{doc_id}}/files")
    async def reupload_route(
        request: Request,
        doc_id: str,
        base_version: int | None = Query(default=None, ge=1, le=10_000_000),
        phase: str = Query(default="", max_length=16),
    ) -> dict[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id)
        if not desk.is_report(doc):
            raise HTTPException(404, NOT_FOUND)
        if base_version is None:
            raise HTTPException(422, VERSION_NEEDED)
        chosen = _phase(phase, required=False)
        data = await _body(request)
        try:
            # 끊으면 읽기를 멈춘다 — 값·읽은 결과·원본은 읽은 뒤 한 번에 바뀐다(반쯤 바뀌지 않는다)
            saved, _read = await cancel_on_disconnect(
                request, desk.replace(owner, doc, data, base_version, chosen)
            )
        except NotAReport:
            raise HTTPException(404, NOT_FOUND) from None
        except (
            ReportUnreadable,
            DocConflict,
            DocRejected,
            ProjectRejected,
            DocFileRejected,
            phase_rules.ReportPhaseError,
        ) as exc:
            raise _refused(exc) from None
        return _out(owner, saved.doc, saved=saved.saved)

    @app.get(f"{base}/projects/{{project_id}}/planned")
    async def planned_route(request: Request, project_id: str) -> dict[str, Any]:
        """고른 예상 성과(안)를 지식재산권·논문·시제품·기타성과로 묶은 참고 — 과제 주인·관리자만.
        고른 것이 없거나 예상 성과 기능이 꺼졌으면 빈 목록.
        `unreadable` = 읽지 못해 빠진 예상 성과(안) 문서 수."""
        ctx.require_login(request)
        owner, project = ctx.own_project(request, project_id)
        outcomes = ctx.services.get("outcomes")
        view = planned_for_project(outcomes, ctx.projects, owner, project.id)
        groups = [g.model_dump(mode="json") for g in view.groups]
        return ctx.clean_data({"groups": groups, "unreadable": view.unreadable})

    @app.get(f"{base}/{{doc_id}}/upload")
    async def upload_result_route(request: Request, doc_id: str) -> dict[str, Any]:
        _owner, doc = ctx.own_doc(request, doc_id)  # 소유자(와 관리자)만 — 공유받은 사람은 404
        if not desk.is_report(doc):
            raise HTTPException(404, NOT_FOUND)
        return {"upload": _view(doc)}
