"""제안서 검토 = 연구과제 타당성 검토서 REST (ADR 0094). 서비스는 `compose_ext/feasibility.py`.

- POST /v1/feasibility/files          올린 제안서 HWPX → 검토서 문서(검토 전) + 읽은 항목 미리보기
- POST /v1/feasibility/ai/review      {run_id} 또는 {upload_doc_id} (+ project_id) → 검토서 문서
- POST /v1/feasibility/ai/self-check  {run_id} → 제출 전 자가 점검 문서 (등급·사유 칸 없음)
- GET  /v1/feasibility                내 검토서·자가 점검 목록

문서 본문·저장·한글 파일은 공용 `/v1/docs/{id}`·`PUT`(base_version)·`/hwpx` 를 쓴다. 한글 파일에는
서식 칸 값(`content.values`)만 들어가고 확정 등급 칸은 늘 빈칸이다(서식의 blank). 모두 **사번
계정(과 관리자)만** — 자가 점검만 `config/feasibility.yaml self_check_staff_only: false` 로 공용
계정에 연다.
남의 제안서·문서·과제는 404. 로직은 두지 않는다 — 서비스 호출과 응답 모양 바꾸기만.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports import DocFileRejected, ProjectNotFound, ProjectUnreadable
from rra.application.ports.proposal_reader import ProposalUnreadable
from rra.application.ports.run_store import RunNotFound
from rra.application.services.project_manager import DocConflict
from rra.application.usecases.feasibility_docs import (
    REVIEW_KIND,
    SELF_CHECK_KIND,
    NotAnUpload,
    ProposalEmpty,
)
from rra.application.usecases.proposal_values import ProposalNotReady
from rra.domain.models.project import kind_label
from rra.domain.rules import feasibility as guard_rules
from rra.domain.rules import proposal_values as pv
from rra.domain.rules.project_docs import DocRejected
from rra.entrypoints.api.cancellable import cancel_on_disconnect

RUN_NOT_FOUND = "제안서를 찾을 수 없습니다."
PICK_ONE = "제안서 하나를 고르거나 제안서 파일을 올려 주십시오."
EMPTY_RUN = "제안서 초안이 아직 없습니다. 초안을 만든 뒤 다시 시도해 주십시오."
EMPTY_FILE = (
    "올린 파일에서 제안서 항목을 찾지 못했습니다. "
    "연구과제 제안서 양식의 한글 파일인지 확인해 주십시오."
)
NOT_UPLOAD = "올린 제안서가 담긴 검토서가 아닙니다."
OTHER_OWNER = "제안서와 과제의 주인이 다릅니다."
OTHER_PROJECT = "올린 제안서의 검토서는 올릴 때 고른 과제에 달려 있습니다. 과제를 바꿀 수 없습니다."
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
PREVIEW_CHARS = 200


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str | None = Field(default=None, max_length=64)
    upload_doc_id: str | None = Field(default=None, max_length=64)
    project_id: str | None = Field(default=None, max_length=64)


class SelfCheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1, max_length=64)


# 이 기능이 만드는 문서 종류 — 공용 경로(`POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`)는
# 아래 저장 규칙을 거친다. 기능이 꺼져 있으면 공용 경로로 이 종류를 만들거나 고칠 수 없다(#227).
DOC_KINDS = ("feasibility_review", "self_check")


def register(app, ctx) -> None:
    svc = ctx.services["feasibility"]
    desk = svc.desk
    base = f"{ctx.prefix}/feasibility"

    # 공용 경로 저장 규칙 — 규칙은 도메인(`domain/rules/feasibility.guard_*`), 부작용 없는 동기 함수
    ctx.add_doc_guard(
        "feasibility",
        REVIEW_KIND,
        lambda doc, content, who: guard_rules.guard_review(
            svc.review_spec, doc.content if doc is not None else None, content
        ),
    )
    ctx.add_doc_guard(
        "feasibility",
        SELF_CHECK_KIND,
        lambda doc, content, who: guard_rules.guard_self_check(
            doc.content if doc is not None else None, content
        ),
    )

    def _who_for_self_check(request: Request):
        if svc.settings.self_check_staff_only:
            return ctx.require_staff(request)
        return ctx.require_login(request)

    async def _run_owner(request: Request, run_id: str) -> tuple[str, str]:
        try:
            return await ctx.own_run(request, run_id)
        except RunNotFound:
            raise HTTPException(404, RUN_NOT_FOUND) from None

    def _brief(owner: str, doc: Any) -> dict[str, Any]:
        project = None
        if doc.project_id and ctx.projects is not None:
            found = ctx.projects.project_brief(owner, doc.project_id)
            project = {"id": found.id, "title": ctx.clean(found.title)} if found else None
        review = doc.content.get("review") if doc.kind == REVIEW_KIND else None
        return {
            "doc_id": doc.id,
            "kind": doc.kind,
            "kind_label": kind_label(doc.kind),
            "title": ctx.clean(doc.title),
            "status": doc.status,
            "version": doc.version,
            "updated_at": doc.updated_at,
            "project": project,
            "reviewed": doc.kind == SELF_CHECK_KIND or isinstance(review, dict),
            "origin": (doc.content.get("source") or {}).get("origin"),
        }

    def _write_errors(exc: Exception) -> Exception:
        if isinstance(exc, ProjectNotFound):
            return HTTPException(404, "과제를 찾을 수 없습니다.")
        if isinstance(exc, ProjectUnreadable):
            return ctx.unreadable("project", "")
        if isinstance(exc, DocConflict):
            return HTTPException(409, str(exc))
        return HTTPException(422, str(exc))

    @app.post(f"{base}/files", status_code=201)
    async def upload_route(
        request: Request, project_id: str | None = Query(default=None, max_length=64)
    ) -> dict[str, Any]:
        ctx.require_staff(request)
        owner = ctx.owner_key(request)
        if project_id:
            owner, _ = ctx.own_project(request, project_id)
        data = await request.body()
        try:
            # 브라우저가 올리기를 끊으면 차례 기다리기·읽기를 멈춘다 — 499 (ADR 0038·0113).
            # 취소는 읽기 구간에만 걸린다(읽은 뒤 문서 만들기·원본 보관은 한 번에 끝난다)
            created = await cancel_on_disconnect(
                request, desk.upload(owner, data, project_id or None)
            )
        except ProposalUnreadable as exc:
            if exc.code == "busy":  # 동시에 읽는 파일이 많다 — 잠시 뒤 다시 (문서는 만들지 않았다)
                raise HTTPException(503, BUSY) from None
            raise HTTPException(422, READ_FAILED.get(exc.code, READ_FAILED["unreadable"])) from None
        except ProposalEmpty:
            raise HTTPException(422, EMPTY_FILE) from None
        except (DocRejected, DocFileRejected, ProjectNotFound, ProjectUnreadable) as exc:
            raise _write_errors(exc) from exc
        values = created.parsed.values
        found = []
        for section in svc.proposal_spec.sections:
            if section.key in pv.PERSONAL_KEYS or section.kind == "blank":
                continue
            if section.kind == "choice":
                picked = values.get(section.key) or []
                text = ", ".join(o.label for o in section.options if o.key in picked)
            else:
                text = pv.item_text(values, section.key)
            if text:
                found.append(
                    {
                        "key": section.key,
                        "title": section.title,
                        "text": ctx.clean(text[:PREVIEW_CHARS]),
                    }
                )
        not_found = [
            s.title for k in created.parsed.not_found if (s := svc.proposal_spec.section(k))
        ]
        return {
            "doc": _brief(owner, created.doc),
            "found": found,
            "not_found": not_found,
            # 확인 필요 — 제목은 찾았는데 값 꼴이 맞지 않아 그 칸만 비운 항목(표시가 둘 이상 등)
            "unclear": [
                {
                    "key": k,
                    "title": s.title,
                    "reason": pv.UNCLEAR_LABELS.get(code, pv.UNCLEAR_LABELS[pv.UNCLEAR_VALUE]),
                }
                for k, code in created.parsed.unclear.items()
                if (s := svc.proposal_spec.section(k))
            ],
            "truncated": created.parsed.truncated,
        }

    @app.post(f"{base}/ai/review", status_code=201)
    async def review_route(request: Request, body: ReviewIn) -> dict[str, Any]:
        who = ctx.require_staff(request)
        if bool(body.run_id) == bool(body.upload_doc_id):
            raise HTTPException(422, PICK_ONE)
        try:
            if body.run_id:
                owner, rid = await _run_owner(request, body.run_id)
                if body.project_id:
                    project_owner, _ = ctx.own_project(request, body.project_id)
                    if project_owner != owner:
                        raise HTTPException(422, OTHER_OWNER)
                work = desk.review_run(owner, rid, who, body.project_id or None)
            else:
                owner, doc = ctx.own_doc(request, str(body.upload_doc_id))
                if body.project_id and body.project_id != doc.project_id:
                    raise HTTPException(422, OTHER_PROJECT)  # 올린 문서의 과제는 올릴 때 정했다
                work = desk.review_upload(owner, doc, who)
            # 브라우저가 요청을 끊으면([취소]) 작업도 멈춘다 — 499 (ADR 0038)
            doc = await cancel_on_disconnect(request, work)
        except RunNotFound:
            raise HTTPException(404, RUN_NOT_FOUND) from None
        except (ProposalNotReady, ProposalEmpty):
            raise HTTPException(409, EMPTY_RUN) from None
        except NotAnUpload:
            raise HTTPException(409, NOT_UPLOAD) from None
        except (DocRejected, DocConflict, ProjectNotFound, ProjectUnreadable) as exc:
            raise _write_errors(exc) from exc
        return {
            "doc": _brief(owner, doc),
            "review": ctx.clean_data(doc.content.get("review")),
        }

    @app.post(f"{base}/ai/self-check", status_code=201)
    async def self_check_route(request: Request, body: SelfCheckIn) -> dict[str, Any]:
        who = _who_for_self_check(request)
        owner, rid = await _run_owner(request, body.run_id)
        try:
            doc = await cancel_on_disconnect(request, desk.self_check(owner, rid, who))
        except RunNotFound:
            raise HTTPException(404, RUN_NOT_FOUND) from None
        except (ProposalNotReady, ProposalEmpty):
            raise HTTPException(409, EMPTY_RUN) from None
        except (DocRejected, ProjectNotFound, ProjectUnreadable) as exc:
            raise _write_errors(exc) from exc
        return {"doc": _brief(owner, doc), "check": ctx.clean_data(doc.content.get("check"))}

    @app.get(base)
    async def list_route(request: Request) -> dict[str, Any]:
        ctx.require_staff(request)
        owner = ctx.owner_key(request)
        return {"docs": [_brief(owner, d) for d in desk.list_docs(owner)]}
