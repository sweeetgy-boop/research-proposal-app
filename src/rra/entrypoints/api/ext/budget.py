"""제안서 "예상 연구비(안)" REST (ADR 0115) — 서비스는 `BudgetDesk`(조립 `rra.compose_ext.budget`).

- GET  /v1/budget/config            화면이 쓰는 비목·계산식 설명·근거 조항·개정일 (설정에서)
- POST /v1/budget {run_id}          그 제안서의 산출내역 문서 — 만들면 201, 있던 것이면 200,
                                    잠겨 있으면 409(새로 만들지 않는다)
- GET  /v1/budget/runs/{run_id}     그 제안서의 산출내역 요약 — 없으면 200 + null
                                    (잠겨 있으면 `locked` 에 제목·안내)
- GET  /v1/budget/{doc_id}          한 건 (공유받은 사람에게도 지금 버전)
- PUT  /v1/budget/{doc_id}          저장 `{base_version, budget, body_basis, account, attach}` —
                                    다시 계산하고, 고른 금액·예산과목을 제안서 본문 칸에 맞춘다
- PUT  /v1/budget/{doc_id}/attach   `{base_version, attach}` 별첨으로 붙일지만 바꾼다(마무리 화면)
- POST /v1/budget/{doc_id}/compute  `{budget}` 계산만 (저장하지 않는다 — 치는 동안 보이는 값)
- POST /v1/budget/{doc_id}/ai/reference  유사과제 연구비 참고 (`_budget_reference`, ADR 0118)
- POST /v1/budget/{doc_id}/ai/suggest    AI 품목·산출근거 제안 (`_budget_suggest`, ADR 0119)

`ai` 구간이 있는 둘(reference·suggest)만 AI·검색을 부른다. 로그인한 누구나(공용 계정 포함) **자기
제안서·자기 문서만** — 남의 것·다른 종류·없는 것은 같은 404, 잠긴 문서는 409(틀), 스위치 off 면 404.
공용 경로(`POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`)에는 저장 규칙을 건다 — 만들기는 거절,
고치기는 같은 계산·성명 비우기·설정 밖 비목 거절(결과 칸은 늘 서버가 다시 계산). 본문 금액은 이
모듈의 PUT 만 제안서에 써 넣는다. 로직은 두지 않는다 — 서비스 호출과 응답 모양만.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports import ProjectNotFound, ProjectUnreadable
from rra.application.ports.run_store import RunNotFound
from rra.application.services.project_manager import DocConflict, DocRejected
from rra.application.usecases.budget import KIND, BudgetDesk, EstimateLocked
from rra.domain.models.budget import APPENDIX_NAME, CAP, SHOWN_NAME
from rra.domain.rules import budget_estimate as rules
from rra.domain.rules import budget_reference as reference_rules
from rra.domain.rules.project_docs import ProjectRejected
from rra.domain.rules.shared_view import shared_response
from rra.entrypoints.api.context import (
    DOC_NOT_FOUND,
    PROJECT_NOT_FOUND,
    DocLockedProblem,
)
from rra.entrypoints.api.ext import _budget_reference
from rra.entrypoints.api.ext._budget_suggest import register_suggest
from rra.entrypoints.views_projects import locked_doc_payload

DOC_KINDS = (KIND,)  # 공용 경로는 아래 저장 규칙을 거친다(꺼지면 공용 경로로 만들기·고치기 422)
CAPS = (CAP,)  # 되돌리기 표식(ADR 0108) — 이 규칙을 모르는 코드에서는 산출내역 문서가 잠긴다
RUN_NOT_FOUND = "제안서를 찾을 수 없습니다."


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BudgetOpenIn(_In):
    run_id: str = Field(min_length=1, max_length=64)


class BudgetComputeIn(_In):
    budget: dict[str, Any] = Field(default_factory=dict)


class BudgetSaveIn(_In):
    base_version: int = Field(ge=1, le=10_000)
    budget: dict[str, Any] = Field(default_factory=dict)
    body_basis: str = Field(default="none", max_length=10)
    account: str = Field(default="", max_length=400)
    attach: bool = True


class BudgetAttachIn(_In):
    base_version: int = Field(ge=1, le=10_000)
    attach: bool


def budget_view(
    ctx: Any, desk: BudgetDesk, doc: Any, body: dict[str, Any] | None, *, shared: bool = False
) -> dict[str, Any]:
    content = desk.content(doc)
    result = content.budget_result
    view = {
        "doc_id": doc.id,
        "version": doc.version,
        "title": doc.title,
        "name": SHOWN_NAME,
        "appendix_name": APPENDIX_NAME,
        "project_id": None if shared else doc.project_id,
        "run_id": None if shared else (desk.run_id_of(doc) or None),
        "updated_at": doc.updated_at,
        "shared": shared,
        "editable": not shared,
        "input": content.budget.model_dump(mode="json"),
        "result": result.model_dump(mode="json"),
        "summary": rules.summary(result, desk.settings),
        # 주인의 제안서 본문에 넣는 값(기준·예산과목) — 공유받은 사람에게는 비운다
        "body_basis": "" if shared else content.body_basis,
        "account": "" if shared else content.account,
        "attach": content.attach,
        "appendix_problem": desk.appendix_problem(content.budget.model_dump(mode="json")),
        "body": body,
        # 다른 과제의 제목·연구비라 공유받은 사람에게는 주지 않는다 (ADR 0118)
        "reference": None
        if shared
        else reference_rules.view(reference_rules.read_reference(doc.meta)),
    }
    out = ctx.clean_data(view)
    return shared_response("budget", out) if shared else out


def brief_view(ctx: Any, desk: BudgetDesk, doc: Any, body: dict[str, Any]) -> dict[str, Any]:
    """제안서 화면·과제 폴더가 쓰는 요약 — 두 금액과 본문 금액 상태."""
    content = desk.content(doc)
    summary = rules.summary(content.budget_result, desk.settings)
    return ctx.clean_data(
        {
            "doc_id": doc.id,
            "version": doc.version,
            "title": doc.title,
            "updated_at": doc.updated_at,
            "net": summary["net"],
            "gross": summary["gross"],
            "body_basis": content.body_basis,
            "attach": content.attach,
            "appendix": desk.appendix_state(content),
            "body": body,
        }
    )


def register(app, ctx) -> None:
    desk: BudgetDesk = ctx.services["budget"]
    base = f"{ctx.prefix}/budget"
    register_suggest(app, ctx, desk)

    ctx.add_doc_guard("budget", KIND, lambda doc, content, who: desk.guard(doc, content))

    def _own(request: Request, doc_id: str) -> tuple[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id)
        if doc.kind != KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        return owner, doc

    _budget_reference.register(  # 유사과제 연구비 참고 (ADR 0118)
        app, ctx, desk.reference, _own, lambda doc, state: budget_view(ctx, desk, doc, state)
    )

    async def _run(request: Request, run_id: str) -> tuple[str, str]:
        try:
            return await ctx.own_run(request, run_id)
        except RunNotFound:
            raise HTTPException(404, RUN_NOT_FOUND) from None

    def _write_error(exc: Exception) -> Exception:
        if isinstance(exc, EstimateLocked):
            return DocLockedProblem(exc.doc, exc.reason)
        if isinstance(exc, rules.EstimateRejected):
            return HTTPException(422, str(exc))
        if isinstance(exc, DocConflict):
            return HTTPException(409, str(exc))
        if isinstance(exc, RunNotFound):
            return HTTPException(404, RUN_NOT_FOUND)
        if isinstance(exc, ProjectNotFound):
            return HTTPException(404, PROJECT_NOT_FOUND)
        if isinstance(exc, ProjectUnreadable):
            return ctx.unreadable("project", "")
        return HTTPException(422, str(exc))

    handled = (
        EstimateLocked,
        rules.EstimateRejected,
        DocConflict,
        DocRejected,
        ProjectRejected,
        RunNotFound,
        ProjectNotFound,
        ProjectUnreadable,
    )

    @app.get(f"{base}/config")
    async def config_route(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        return {"config": rules.config_view(desk.settings)}

    @app.post(base)
    async def open_route(request: Request, body: BudgetOpenIn, response: Response) -> dict:
        """그 제안서의 산출내역 — 없으면 제안서의 과제에 하나 만든다(같은 제안서에 두 번 불러도
        같은 문서). 초안이 없는 제안서도 된다. 남의 제안서·없는 제안서는 404."""
        ctx.require_login(request)
        owner, rid = await _run(request, body.run_id)
        try:
            opened = await desk.open_for_run(owner, rid)
        except handled as exc:
            raise _write_error(exc) from exc
        response.status_code = 201 if opened.created else 200
        state = await desk.body_state(owner, opened.doc)
        return {"budget": budget_view(ctx, desk, opened.doc, state), "created": opened.created}

    @app.get(f"{base}/runs/{{run_id}}")
    async def run_route(request: Request, run_id: str) -> dict[str, Any]:
        """그 제안서의 산출내역 요약 — 없으면 200 + null(제안서 화면·과제 폴더가 묻는다). 잠긴
        산출내역이 있으면 `budget` 은 null 이고 `locked` 에 제목·안내만 싣는다(내용 없음)."""
        ctx.require_login(request)
        owner, rid = await _run(request, run_id)
        if not await desk.has_run(owner, rid):  # 남의 제안서·없는 제안서는 같은 404
            raise HTTPException(404, RUN_NOT_FOUND)
        doc = desk.find_for_run(owner, rid)
        if doc is None:
            lock = await desk.locked_for_run(owner, rid)
            if lock is None:
                return {"budget": None}
            return {
                "budget": None,
                "locked": locked_doc_payload(lock.doc, ctx.clean, lock.reason),
            }
        return {"budget": brief_view(ctx, desk, doc, await desk.body_state(owner, doc))}

    @app.get(f"{base}/{{doc_id}}")
    async def get_route(request: Request, doc_id: str) -> dict[str, Any]:
        found = ctx.read_doc(request, doc_id)
        if found.doc.kind != KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        # 공유로 열린 문서에는 주인의 제안서 상태를 주지 않는다(본문만)
        state = None if found.shared else await desk.body_state(found.owner, found.doc)
        return {"budget": budget_view(ctx, desk, found.doc, state, shared=found.shared)}

    @app.post(f"{base}/{{doc_id}}/compute")
    async def compute_route(request: Request, doc_id: str, body: BudgetComputeIn) -> dict:
        """계산만 — 저장하지 않는다(AI 없음). 치는 동안의 표를 그대로 계산해 보인다."""
        ctx.require_login(request)
        _own(request, doc_id)
        raw = ctx.clean_data(body.budget)
        try:
            result = desk.compute(raw)
        except rules.EstimateRejected as exc:
            raise HTTPException(422, str(exc)) from None
        return ctx.clean_data(
            {
                "result": result.model_dump(mode="json"),
                "summary": rules.summary(result, desk.settings),
                "appendix_problem": desk.appendix_problem(raw),
            }
        )

    @app.put(f"{base}/{{doc_id}}/attach")
    async def attach_route(request: Request, doc_id: str, body: BudgetAttachIn) -> dict[str, Any]:
        """별첨으로 붙일지만 바꾼다 — 표와 본문 금액은 그대로. 응답은 제안서별 요약과 같은 꼴."""
        ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        try:
            saved = desk.set_attach(owner, doc, base_version=body.base_version, attach=body.attach)
        except handled as exc:
            raise _write_error(exc) from exc
        return {"budget": brief_view(ctx, desk, saved, await desk.body_state(owner, saved))}

    @app.put(f"{base}/{{doc_id}}")
    async def save_route(request: Request, doc_id: str, body: BudgetSaveIn) -> dict[str, Any]:
        """저장 — 다시 계산하고 고른 금액·예산과목을 제안서 본문 칸에 맞춘다. 본문 금액을 넣지
        못하는 상태여도 산출내역은 저장된다(`body_sync.message` 에 까닭)."""
        ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        try:
            saved = await desk.save(
                owner,
                doc,
                base_version=body.base_version,
                budget=ctx.clean_data(body.budget),
                body_basis=body.body_basis,
                account=ctx.clean(body.account),
                attach=body.attach,
            )
        except handled as exc:
            raise _write_error(exc) from exc
        state = await desk.body_state(owner, saved.doc)
        return {
            "budget": budget_view(ctx, desk, saved.doc, state),
            "saved": saved.saved,
            "body_sync": ctx.clean_data(saved.sync.view()),
        }
