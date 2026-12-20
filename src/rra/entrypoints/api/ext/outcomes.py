"""예상 성과 추천 REST (ADR 0097) — 서비스는 `OutcomeDesk`(조립 `rra.compose_ext.outcomes`).

- POST /v1/outcomes/ai/suggest          새 추천 `{run_id | plan_doc_id | idea, project_id?}`
                                        — 이때만 검색·AI
- GET  /v1/outcomes                     내 예상 성과(안) 목록 (`?project_id=` 이면 그 과제의 것만)
- GET  /v1/outcomes/{doc_id}            한 건 (공유받은 사람에게도 지금 버전)
- PUT  /v1/outcomes/{doc_id}/choices    고른 후보 저장 `{base_version, chosen}`
- POST /v1/outcomes/{doc_id}/apply      고른 후보를 연구계획서 기대효과·활용방안 칸에 넣기
                                        `{plan_doc_id, base_version}` (AI 없음 — 규칙 문장)

로그인한 누구나 쓴다(사번·공용 계정) — 자기 제안서·과제·문서만, 남의 것·다른 종류·없는 것은
같은 404. 자료 범위는 문서 소유자 기준(공용 계정은 internal 자료 제외). AI·실시간 검색을 부르는
POST 는 경로에 `/ai/` 구간이 있다(공용 계정 상한 규약). 응답에는 내부 문서 번호가 없다 — 비슷한
기존 건은 제목·기관·연도·자료원·링크로만. 글은 모두 `clean` 을 거친다. 로직은 두지 않는다 —
서비스 호출과 응답 모양만.

공용 경로(`POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`)에는 저장 규칙을 건다 — 만들기는 거절,
고치기는 고른 후보(`chosen`)만, 후보·유사 건·검색 요약은 지금 값. [넣기]는 연구계획서의 저장 규칙
(`ctx.guard_content("research_plan", …)` — 연구계획서 기능이 꺼져 있으면 그 종류는 거절된다)을 지난
뒤 `base_version` 으로 저장한다.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from rra.application.ports import DocNotFound, DocUnreadable, ProjectNotFound, ProjectUnreadable
from rra.application.ports.run_store import RunNotFound
from rra.application.services.project_manager import DocConflict, DocRejected, ProjectRejected
from rra.application.usecases.argon_first import reason_label
from rra.application.usecases.outcomes import NotAPlan, PlanConflict, ProjectMismatch
from rra.application.usecases.proposal_values import ProposalNotReady
from rra.domain.models.outcomes import (
    BRANCH_LABELS,
    BRANCHES,
    DOC_KIND,
    NO_SIMILAR,
    PLAN_KIND,
    SHOWN_NAME,
)
from rra.domain.models.request import ProposalRequest, validation_message
from rra.domain.rules import outcomes as rules
from rra.domain.rules import trend_report as tr
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import DOC_NOT_FOUND, PROJECT_NOT_FOUND

DOC_KINDS = (DOC_KIND,)
RUN_NOT_FOUND = "제안서를 찾을 수 없습니다."
EMPTY_RUN = "제안서 초안이 아직 없습니다. 초안을 만든 뒤 다시 시도해 주십시오."
OTHER_OWNER = "과제(또는 연구계획서)와 주인이 다릅니다."
OTHER_PROJECT = "이 과제의 제안서·연구계획서가 아닙니다. 그 과제 폴더에서 다시 받아 주십시오."
ONE_SOURCE = "제안서·연구계획서·입력 가운데 하나만 주십시오."
SOURCE_LABELS = {"run": "제안서", "plan": "연구계획서", "idea": "유사과제 확인 단계의 입력"}
NOTICE = (
    "요청한 시점({at})에 찾은 기존 특허·논문과 견준 예상 성과(안)입니다. 확정된 성과가 아니며, "
    "고른 것만 연구계획서의 기대효과·활용방안 칸에 넣을 수 있습니다."
)


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OutcomesSuggestIn(_In):
    run_id: str | None = Field(default=None, max_length=64)
    plan_doc_id: str | None = Field(default=None, max_length=64)
    idea: dict[str, Any] | None = None
    project_id: str | None = Field(default=None, max_length=64)


class OutcomesChoicesIn(_In):
    base_version: int = Field(ge=1, le=10_000)
    chosen: list[str] = Field(default_factory=list, max_length=20)


class OutcomesApplyIn(_In):
    plan_doc_id: str = Field(min_length=1, max_length=64)
    base_version: int = Field(ge=1, le=10_000)


# ── 응답 모양 ───────────────────────────────────────────
def _similar(s: Any) -> dict[str, Any]:
    return {
        "ref": s.ref,
        "title": s.title,
        "by": s.by,
        "year": s.year,
        "source_label": s.source_label,
        "url": s.url,
    }


def outcomes_view(ctx: Any, doc: Any, *, shared: bool = False) -> dict[str, Any]:
    content = rules.read_content(doc.content)
    chosen = set(content.chosen)
    ai = content.ai
    branches = []
    for b in BRANCHES:
        rows = [c for c in content.candidates if c.branch == b]
        branches.append(
            {
                "key": b,
                "label": BRANCH_LABELS[b],
                "notice": rules.branch_notice(content.candidates, b) if ai.ok else None,
                "candidates": [
                    {
                        "id": c.id,
                        "title": c.title,
                        "basis": [
                            {"key": k, "title": t}
                            for k, t in zip(c.basis, c.basis_titles, strict=False)
                        ],
                        "similar": [_similar(s) for s in c.similar],
                        "no_similar": not c.similar,
                        "difference": c.difference if c.similar else NO_SIMILAR,
                        "chosen": c.id in chosen,
                    }
                    for c in rows
                ],
            }
        )
    search = content.search
    at = tr.shown_time(search.searched_at)
    view = {
        "doc_id": doc.id,
        "version": doc.version,
        "title": doc.title,
        "name": SHOWN_NAME,
        "project_id": None if shared else doc.project_id,
        "updated_at": doc.updated_at,
        "shared": shared,
        "editable": not shared,
        "source": {
            "origin": content.source.origin,
            "label": SOURCE_LABELS.get(content.source.origin, ""),
            "title": content.source.title,
        },
        "notice": NOTICE.format(at=at or "-"),
        "searched_at": at,
        "search": {
            # 첫 줄은 과제 글로 만든 검색 글(길다) — 화면에는 실시간 검색어만
            "keywords": list(search.queries[1:]),
            "found": [
                {"key": b, "label": BRANCH_LABELS[b], "count": int(search.found.get(b, 0))}
                for b in BRANCHES
            ],
            "live_label": tr.live_overall_label(search.live_status),
            "live": [
                {"label": c.label, "count": c.count, "status_label": tr.live_state_label(c.status)}
                for c in search.live
            ],
        },
        "branches": branches,
        "chosen": list(content.chosen),
        "dropped": rules.dropped_total(content.dropped),
        "dropped_notice": rules.dropped_notice(content.dropped),
        "ai": {
            "ok": ai.ok,
            "called": ai.called,
            "notice": None if ai.ok else rules.ai_failed_notice(reason_label(ai.reason)),
        },
        "applied": [
            {"plan_doc_id": r.plan_doc_id, "count": len(r.ids), "at": tr.shown_time(r.at)}
            for r in content.applied
        ][-5:],
        "trust": "untrusted",
    }
    return ctx.clean_data(view)


def list_row(ctx: Any, doc: Any) -> dict[str, Any]:
    content = rules.read_content(doc.content)
    return ctx.clean_data(
        {
            "doc_id": doc.id,
            "title": doc.title,
            "version": doc.version,
            "project_id": doc.project_id,
            "origin": content.source.origin,
            "source_title": content.source.title,
            "updated_at": doc.updated_at,
            "candidates": len(content.candidates),
            "chosen": len(content.chosen),
        }
    )


def register(app, ctx) -> None:
    desk = ctx.services["outcomes"]
    base = f"{ctx.prefix}/outcomes"

    ctx.add_doc_guard(
        "outcomes",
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

    def _write_error(exc: Exception) -> HTTPException:
        if isinstance(exc, rules.OutcomesInputError):
            return HTTPException(422, str(exc))
        if isinstance(exc, RunNotFound):
            return HTTPException(404, RUN_NOT_FOUND)
        if isinstance(exc, ProposalNotReady):
            return HTTPException(409, EMPTY_RUN)
        if isinstance(exc, ProjectMismatch):
            return HTTPException(422, OTHER_PROJECT)
        if isinstance(exc, NotAPlan | PlanConflict | DocConflict):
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
        rules.OutcomesInputError,
        RunNotFound,
        ProposalNotReady,
        ProjectMismatch,
        NotAPlan,
        PlanConflict,
        DocConflict,
        DocRejected,
        ProjectRejected,
        ProjectNotFound,
        ProjectUnreadable,
        DocNotFound,
        DocUnreadable,
    )

    @app.post(f"{base}/ai/suggest", status_code=201)
    async def suggest_route(request: Request, body: OutcomesSuggestIn) -> dict[str, Any]:
        """새 예상 성과(안) — 이 요청을 받았을 때만 실시간 검색·저장 자료 검색·AI 를 부른다.
        브라우저가 끊으면 작업을 멈춘다(499, 저장하지 않는다)."""
        ctx.require_login(request)
        given = [x for x in (body.run_id, body.plan_doc_id, body.idea) if x]
        if len(given) != 1:
            raise HTTPException(422, ONE_SOURCE)
        owner = ctx.owner_key(request)
        project_id = body.project_id or None
        if project_id:
            owner, _ = ctx.own_project(request, project_id)  # 남의 과제 404
        kwargs: dict[str, Any] = {"project_id": project_id}
        if body.run_id:
            try:
                run_owner, rid = await ctx.own_run(request, body.run_id)
            except RunNotFound:
                raise HTTPException(404, RUN_NOT_FOUND) from None
            if project_id and run_owner != owner:
                raise HTTPException(422, OTHER_OWNER)
            owner, kwargs["run_id"] = run_owner, rid
        elif body.plan_doc_id:
            plan_owner, plan = ctx.own_doc(request, body.plan_doc_id)
            if plan.kind != PLAN_KIND:
                raise HTTPException(404, DOC_NOT_FOUND)
            if project_id and plan_owner != owner:
                raise HTTPException(422, OTHER_OWNER)
            owner, kwargs["plan_doc"] = plan_owner, plan
        else:
            try:
                kwargs["idea"] = ProposalRequest.model_validate(body.idea)
            except ValidationError as exc:
                raise HTTPException(422, validation_message(exc)) from None
        try:
            doc = await cancel_on_disconnect(request, desk.suggest(owner, **kwargs))
        except handled as exc:
            raise _write_error(exc) from exc
        return {"outcomes": outcomes_view(ctx, doc)}

    @app.get(base)
    async def list_route(request: Request, project_id: str | None = None) -> dict[str, Any]:
        ctx.require_login(request)
        owner = ctx.owner_key(request)
        if project_id:
            owner, _ = ctx.own_project(request, project_id)
        docs = desk.list_docs(owner, project_id=project_id or None)[:50]
        return {"docs": [list_row(ctx, d) for d in docs]}

    @app.get(f"{base}/{{doc_id}}")
    async def get_route(request: Request, doc_id: str) -> dict[str, Any]:
        view = ctx.read_doc(request, doc_id)
        if view.doc.kind != DOC_KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        return {"outcomes": outcomes_view(ctx, view.doc, shared=view.shared)}

    @app.put(f"{base}/{{doc_id}}/choices")
    async def choices_route(
        request: Request, doc_id: str, body: OutcomesChoicesIn
    ) -> dict[str, Any]:
        owner, doc = _own(request, doc_id)
        try:
            saved = desk.save_choices(
                owner, doc, base_version=body.base_version, chosen=body.chosen
            )
        except handled as exc:
            raise _write_error(exc) from exc
        return {"outcomes": outcomes_view(ctx, saved.doc), "saved": saved.saved}

    @app.post(f"{base}/{{doc_id}}/apply")
    async def apply_route(request: Request, doc_id: str, body: OutcomesApplyIn) -> dict[str, Any]:
        """고른 후보만 연구계획서 기대효과·활용방안 칸에 덧붙인다 — AI 없음(규칙 문장). 연구계획서의
        저장 규칙을 지난다(거절이면 그 안내 그대로 422), base_version 이 다르면 409."""
        who = ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        plan_owner, plan = ctx.own_doc(request, body.plan_doc_id)
        if plan.kind != PLAN_KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        if plan_owner != owner:
            raise HTTPException(422, OTHER_OWNER)

        def guard(content: dict[str, Any]) -> dict[str, Any]:
            return ctx.guard_content(PLAN_KIND, plan, content, who)

        try:
            result = desk.apply(owner, doc, plan, base_version=body.base_version, guard=guard)
        except handled as exc:
            raise _write_error(exc) from exc
        return {
            "outcomes": outcomes_view(ctx, result.outcomes),
            "plan": {
                "doc_id": result.plan.doc.id,
                "version": result.plan.doc.version,
                "project_id": result.plan.doc.project_id,
            },
            "added": result.added,
        }
