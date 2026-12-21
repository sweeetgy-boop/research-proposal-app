"""연구계획서 이어 쓰기 + 평가 기준 자가 점검 REST (ADR 0095). 서비스는 `compose_ext/plans.py`.

- POST /v1/plans/ai/from-proposal     {run_id, project_id?} → 연구계획서 문서(별지 제3호)
- POST /v1/plans/{doc_id}/budget       {budget} → 연구개발비 계산만(AI 없음, 저장하지 않음)
- POST /v1/plans/{doc_id}/ai/self-eval → 평가 기준 자가 점검 문서(별지 제4호, 참고 점수)
- GET  /v1/plans                       내 연구계획서·자가 점검 목록

저장은 공용 `PUT /v1/docs/{id}`(base_version) — 아래 저장 규칙이 서명 칸을 비우고 연구개발비 칸을
다시 계산한다. 한글 파일은 공용 `GET /v1/docs/{id}/hwpx`. **로그인한 누구나**(사번·공용 계정) 자기
제안서·과제·문서만 — 남의 것은 404. 로직은 두지 않는다.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports import ProjectNotFound, ProjectUnreadable
from rra.application.ports.run_store import RunNotFound
from rra.application.usecases.plans import (
    PLAN_KIND,
    SELF_EVAL_KIND,
    NotAPlan,
    ProjectMismatch,
)
from rra.application.usecases.proposal_values import ProposalNotReady
from rra.domain.models.project import kind_label
from rra.domain.rules import plans as guard_rules
from rra.domain.rules.project_docs import DocRejected
from rra.entrypoints.api.cancellable import cancel_on_disconnect

RUN_NOT_FOUND = "제안서를 찾을 수 없습니다."
EMPTY_RUN = "제안서 초안이 아직 없습니다. 초안을 만든 뒤 다시 시도해 주십시오."
OTHER_OWNER = "제안서와 과제의 주인이 다릅니다."
OTHER_PROJECT = "이 제안서가 든 과제가 아닙니다. 제안서의 과제 폴더에서 이어 쓰십시오."
NOT_PLAN = "연구계획서 문서가 아닙니다."
BAD_BUDGET = "연구개발비 입력의 모양을 확인해 주십시오."

# 이 기능이 만드는 문서 종류 — 공용 경로는 아래 저장 규칙을 거친다
# (꺼지면 공용 경로로 만들기·고치기 422)
DOC_KINDS = (PLAN_KIND, SELF_EVAL_KIND)


class PlansFromProposalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1, max_length=64)
    project_id: str | None = Field(default=None, max_length=64)


class PlansBudgetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget: dict[str, Any] = Field(default_factory=dict)


def register(app, ctx) -> None:
    desk = ctx.services["plans"]
    base = f"{ctx.prefix}/plans"

    ctx.add_doc_guard(
        "plans",
        PLAN_KIND,
        lambda doc, content, who: guard_rules.guard_plan(
            desk.plan_spec,
            doc.content if doc is not None else None,
            content,
            project_period=desk.project_period(doc) if doc is not None else None,
        ),
    )
    ctx.add_doc_guard(
        "plans",
        SELF_EVAL_KIND,
        lambda doc, content, who: guard_rules.guard_self_eval(
            desk.eval_spec, doc.content if doc is not None else None, content
        ),
    )

    def _brief(owner: str, doc: Any) -> dict[str, Any]:
        project = None
        if doc.project_id and ctx.projects is not None:
            found = ctx.projects.project_brief(owner, doc.project_id)
            project = {"id": found.id, "title": ctx.clean(found.title)} if found else None
        return {
            "doc_id": doc.id,
            "kind": doc.kind,
            "kind_label": kind_label(doc.kind),
            "title": ctx.clean(doc.title),
            "version": doc.version,
            "updated_at": doc.updated_at,
            "project": project,
        }

    def _write_error(exc: Exception) -> HTTPException:
        if isinstance(exc, ProjectNotFound):
            return HTTPException(404, "과제를 찾을 수 없습니다.")
        if isinstance(exc, ProjectUnreadable):
            return ctx.unreadable("project", "")
        return HTTPException(422, str(exc))

    @app.post(f"{base}/ai/from-proposal", status_code=201)
    async def from_proposal_route(request: Request, body: PlansFromProposalIn) -> dict[str, Any]:
        who = ctx.require_login(request)
        try:
            owner, rid = await ctx.own_run(request, body.run_id)
        except RunNotFound:
            raise HTTPException(404, RUN_NOT_FOUND) from None
        if body.project_id:
            project_owner, _ = ctx.own_project(request, body.project_id)
            if project_owner != owner:
                raise HTTPException(422, OTHER_OWNER)
        try:
            work = desk.from_proposal(owner, rid, who, body.project_id or None)
            doc = await cancel_on_disconnect(request, work)  # [취소] → 499 (ADR 0038)
        except RunNotFound:
            raise HTTPException(404, RUN_NOT_FOUND) from None
        except ProposalNotReady:
            raise HTTPException(409, EMPTY_RUN) from None
        except ProjectMismatch:
            raise HTTPException(422, OTHER_PROJECT) from None
        except (DocRejected, ProjectNotFound, ProjectUnreadable) as exc:
            raise _write_error(exc) from exc
        return {
            "doc": _brief(owner, doc),
            "plan": ctx.clean_data(doc.content.get("plan")),
            "budget_result": doc.content.get("budget_result"),
        }

    @app.post(f"{base}/{{doc_id}}/budget")
    async def budget_route(request: Request, doc_id: str, body: PlansBudgetIn) -> dict[str, Any]:
        ctx.require_login(request)
        _, doc = ctx.own_doc(request, doc_id)
        try:
            result, values = desk.budget(doc, body.budget)
        except NotAPlan:
            raise HTTPException(409, NOT_PLAN) from None
        except ValueError:
            raise HTTPException(422, BAD_BUDGET) from None
        return {"result": result.model_dump(mode="json"), "values": ctx.clean_data(values)}

    @app.post(f"{base}/{{doc_id}}/ai/self-eval", status_code=201)
    async def self_eval_route(request: Request, doc_id: str) -> dict[str, Any]:
        who = ctx.require_login(request)
        owner, doc = ctx.own_doc(request, doc_id)
        try:
            created = await cancel_on_disconnect(request, desk.self_eval(owner, doc, who))
        except NotAPlan:
            raise HTTPException(409, NOT_PLAN) from None
        except (DocRejected, ProjectNotFound, ProjectUnreadable) as exc:
            raise _write_error(exc) from exc
        return {"doc": _brief(owner, created), "eval": ctx.clean_data(created.content.get("eval"))}

    @app.get(base)
    async def list_route(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        owner = ctx.owner_key(request)
        return {"docs": [_brief(owner, d) for d in desk.list_docs(owner)]}
