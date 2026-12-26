"""예상 성과 추천 REST (ADR 0097·0122) — 서비스는 `OutcomeDesk`(조립 `rra.compose_ext.outcomes`).

- POST /v1/outcomes/ai/suggest          새 추천 `{run_id | plan_doc_id | idea, project_id?}`
                                        — 이때만 검색·AI
- GET  /v1/outcomes                     내 예상 성과(안) 목록 (`?project_id=` 이면 그 과제의 것만)
- GET  /v1/outcomes/{doc_id}            한 건 (공유받은 사람에게도 지금 버전)
- PUT  /v1/outcomes/{doc_id}/choices    고른 후보 저장 `{base_version, chosen}`
- POST /v1/outcomes/{doc_id}/apply      고른 후보를 연구계획서 기대효과·활용방안 칸에 넣기
                                        `{plan_doc_id, base_version}` (AI 없음 — 규칙 문장).
                                        고른 모든 종류
- GET  /v1/outcomes/{doc_id}/checks     고른 성과로 제안하는 실용화 계획 체크 항목
                                        `?run_id=`(내 제안서) 또는 `?plan_doc_id=`(내 연구계획서)
- POST /v1/outcomes/{doc_id}/checks     제안된 항목 가운데 고른 것만 체크 `{run_id | plan_doc_id,
                                        base_version(연구계획서만), keys}` — 있던 체크는 그대로
- POST /v1/outcomes/{doc_id}/apply-proposal   고른 성과를 제안서 기대효과·실용화 계획 칸에 넣어 새
                                        버전으로 `{run_id, base_version, again}` — 전에 넣은
                                        성과는 `again` 일 때만 다시(연구계획서의 apply 도 같다)
- GET  /v1/outcomes/projects/{project_id}/field   과제의 분야 `{field, field_label, confirmed_on,
                                        guess, options}` — guess 는 앱의 짐작(제안으로만)
- PUT  /v1/outcomes/projects/{project_id}/field   확인·바꾸기·지우기
                                        `{"field": "management"|"technology"|null}`. 과제 응답 칸
                                        `outcomes = {field, field_label}`

후보 목록(`branches`)은 종류마다 한 묶음이다 — 특허·논문과 설정(`config/outcomes.yaml kinds`)의 다른
종류. 확인한 분야가 있으면 그 순서, 없거나 공유받은 사람이면 기본 순서.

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
from rra.application.ports.outcome_field_store import FieldStoreUnreadable
from rra.application.ports.run_store import RunNotFound
from rra.application.services.project_manager import DocConflict, DocRejected, ProjectRejected
from rra.application.usecases.argon_first import reason_label
from rra.application.usecases.outcome_use import ProposalBlocked
from rra.application.usecases.outcomes import NotAPlan, PlanConflict, ProjectMismatch
from rra.application.usecases.proposal_values import ProposalNotReady
from rra.domain.models.outcome_kinds import SEARCHED_KINDS
from rra.domain.models.outcomes import (
    BRANCH_LABELS,
    BRANCHES,
    DOC_KIND,
    NO_SIMILAR,
    NONE_FOUND,
    PLAN_KIND,
    SHOWN_NAME,
)
from rra.domain.models.request import ProposalRequest, validation_message
from rra.domain.models.research_field import FIELD_LABELS, FIELDS, ResearchField
from rra.domain.models.selection import UTILIZATION
from rra.domain.rules import outcomes as rules
from rra.domain.rules import trend_report as tr
from rra.domain.rules.outcome_kinds import ordered_kinds
from rra.domain.rules.shared_view import shared_response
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
    "고른 것만 제안서·연구계획서의 기대효과·활용방안 칸에 넣을 수 있습니다."
)


SHARED_NOTICE = (
    "공유받은 예상 성과(안)입니다. 문서 주인이 고른 것만 보이고, 확정된 성과가 아닙니다."
)
ONE_TARGET = "제안서·연구계획서 가운데 하나만 주십시오."
NEED_VERSION = "연구계획서의 버전이 필요합니다. 새로 불러온 뒤 다시 눌러 주십시오."
HELD_NOTICE = (
    "전에 넣은 성과인데 그때 넣은 줄이 지금 글에 없어 다시 넣지 않습니다: {items}. 줄을 고쳤다면 "
    "다시 넣을 때 같은 성과가 두 번 들어갑니다. 줄을 지웠거나 전 버전으로 되돌렸다면 "
    "다시 넣으십시오."
)
HELD_IN_PLAN = (
    "전에 이 연구계획서나 이어받은 제안서에 넣은 성과인데 그때 넣은 줄이 지금 글에 없어 다시 넣지 "
    "않습니다: {items}. 줄을 고쳤다면 다시 넣을 때 같은 성과가 두 번 들어갑니다. 줄을 지웠다면 "
    "다시 넣으십시오."
)
LEFT_NOTICE = (
    "전에 고른 성과로 체크한 항목인데, 지금 고른 성과와는 이어지지 않습니다: {items}. "
    "체크는 그대로 두었습니다. 필요 없으면 직접 푸십시오."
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
    chosen: list[str] = Field(default_factory=list, max_length=200)


class OutcomesApplyIn(_In):
    plan_doc_id: str = Field(min_length=1, max_length=64)
    base_version: int = Field(ge=1, le=10_000)
    again: bool = False  # 전에 넣은 성과도 다시 넣는다 — 화면이 겹칠 수 있음을 알린 뒤에만


class OutcomesChecksIn(_In):
    run_id: str | None = Field(default=None, max_length=64)
    plan_doc_id: str | None = Field(default=None, max_length=64)
    base_version: int | None = Field(default=None, ge=1, le=10_000)  # 연구계획서일 때 꼭
    keys: list[str] = Field(min_length=1, max_length=20)


class OutcomesProposalIn(_In):
    run_id: str = Field(min_length=1, max_length=64)
    base_version: int = Field(ge=1, le=10_000)
    again: bool = False


class OutcomesFieldIn(_In):
    field: ResearchField | None  # 꼭 보낸다 — null 이면 확인을 지운다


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


def _options() -> list[dict[str, str]]:
    return [{"key": f, "label": FIELD_LABELS[f]} for f in FIELDS]


def _guess_view(guess: Any) -> dict[str, str] | None:
    if guess is None:
        return None
    return {"field": guess.field, "label": FIELD_LABELS[guess.field], "why": guess.why}


def _basis_view(c: Any) -> list[dict[str, str]]:
    return [{"key": k, "title": t} for k, t in zip(c.basis, c.basis_titles, strict=False)]


def _facts_view(c: Any, chosen: set[str]) -> dict[str, Any]:
    """종류와 무관한 칸 — 이름·나오는 내용·쓸 부서·적용 대상."""
    return {
        "id": c.id,
        "title": c.title,
        "basis": _basis_view(c),
        "quote": c.quote,
        "department": c.department,
        "target": c.target,
        "chosen": c.id in chosen,
    }


def _branch_views(settings: Any, content: Any, field: Any) -> list[dict[str, Any]]:
    """종류마다 한 묶음 — 물은 종류만, 확인한 분야의 순서로. 설정에서 빠진 종류의 옛 후보는
    받을 때의 이름으로 맨 뒤에."""
    chosen = set(content.all_chosen())
    asked = {a.key: a for a in content.asked}
    out: list[dict[str, Any]] = []
    for k in ordered_kinds(settings.kinds, field):
        if k.key in SEARCHED_KINDS:
            rows = [
                {
                    **_facts_view(c, chosen),
                    "similar": [_similar(s) for s in c.similar],
                    "no_similar": not c.similar,
                    "difference": c.difference if c.similar else NO_SIMILAR,
                }
                for c in content.candidates
                if c.branch == k.key
            ]
            ok = content.ai.ok and (k.key not in asked or asked[k.key].ok)
        elif k.key in asked or any(c.kind == k.key for c in content.more):
            rows = _more_rows(content, k.key, chosen)
            ok = asked[k.key].ok if k.key in asked else True
        else:
            continue  # 이 문서를 만들 때는 묻지 않은 종류
        out.append(_branch(k.key, k.label, k.rule, rows, ok))
    known = {k.key for k in settings.kinds}
    gone = {c.kind: c.kind_label for c in content.more if c.kind not in known}
    out.extend(
        _branch(key, label, "", _more_rows(content, key, chosen), True)
        for key, label in gone.items()
    )
    return out


def _more_rows(content: Any, key: str, chosen: set[str]) -> list[dict[str, Any]]:
    # 비슷한 기존 건은 특허·논문만 찾는다 — 다른 종류에는 그 칸이 없다
    return [
        {**_facts_view(c, chosen), "similar": [], "no_similar": False, "difference": ""}
        for c in content.more
        if c.kind == key
    ]


def _branch(key: str, label: str, rule: str, rows: list[Any], ok: bool) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "rule": rule,
        "notice": NONE_FOUND if ok and not rows else None,
        "failed": not ok,  # "추천 없음"이 아니라 AI 의 답을 받지 못했다
        "candidates": rows,
    }


def _ai_notice(content: Any) -> str | None:
    """AI 가 답하지 못한 종류 안내 — 모두면 종전 문구, 일부면 그 이름들."""
    failed = [a for a in content.asked if not a.ok]
    ai = content.ai
    if not content.asked or (not ai.ok and len(failed) == len(content.asked)):
        return None if ai.ok else rules.ai_failed_notice(reason_label(ai.reason))
    if not failed:
        return None
    return rules.partly_failed_notice([a.label for a in failed], reason_label(failed[0].reason))


def outcomes_view(ctx: Any, doc: Any, *, shared: bool = False) -> dict[str, Any]:
    """`shared` 면 `read_doc` 이 이미 고른 것만 남긴 내용이다(`rules/outcomes_share`) — 받은 때·
    검색·버린 수처럼 빠진 칸은 비우고, 고른 것이 없는 종류는 싣지 않는다."""
    desk = ctx.services["outcomes"]
    content = rules.read_content(doc.content)
    ai = content.ai
    # 확인한 분야는 과제 주인의 화면에만 — 공유받은 사람은 기본 순서
    field = None if shared else desk.project_field(doc.user, doc.project_id)
    branches = _branch_views(desk.settings, content, field)
    if shared:
        branches = [b for b in branches if b["candidates"]]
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
        "notice": SHARED_NOTICE if shared else NOTICE.format(at=at or "-"),
        "searched_at": at,
        "search": {
            # 첫 줄은 과제 글로 만든 검색 글(길다) — 화면에는 실시간 검색어만
            "keywords": list(search.queries[1:]),
            "found": [
                {"key": b, "label": BRANCH_LABELS[b], "count": int(search.found.get(b, 0))}
                for b in BRANCHES
                if not shared
            ],
            "live_label": "" if shared else tr.live_overall_label(search.live_status),
            "live": [
                {"label": c.label, "count": c.count, "status_label": tr.live_state_label(c.status)}
                for c in search.live
            ],
        },
        "branches": branches,
        "chosen": content.all_chosen(),
        # 다른 종류를 묻지 않은 옛 문서 — 다시 받으면 나온다
        "others_notice": (
            rules.OTHERS_NOTICE
            if not shared and not content.asked and desk.settings.other_kinds()
            else None
        ),
        "field": (
            None
            if shared or not doc.project_id
            else {
                "value": field,
                "label": FIELD_LABELS.get(field or ""),
                "guess": _guess_view(content.field_guess),
                "options": _options(),
            }
        ),
        "dropped": rules.dropped_total(content.dropped),
        "dropped_notice": rules.dropped_notice(content.dropped),
        "ai": {
            "ok": ai.ok,
            "called": ai.called,
            "notice": _ai_notice(content),
        },
        "applied": [
            {"plan_doc_id": r.plan_doc_id, "count": len(r.ids), "at": tr.shown_time(r.at)}
            for r in content.applied
        ][-5:],
        "trust": "untrusted",
    }
    out = ctx.clean_data(view)
    return shared_response("outcomes", out) if shared else out


def _held_notice(held: list[str], *, plan: bool = False) -> str | None:
    text = HELD_IN_PLAN if plan else HELD_NOTICE
    return text.format(items=", ".join(held)) if held else None


def checks_view(ctx: Any, view: Any, outcomes_version: int) -> dict[str, Any]:
    """체크 제안 — 제안일 뿐이라 화면은 "AI 제안"처럼 미리 체크하지 않는다."""
    left = [UTILIZATION[k] for k in view.left]
    return ctx.clean_data(
        {
            "target": view.target,
            "version": view.version,
            "outcomes_version": outcomes_version,
            "rows": [
                {
                    "key": r.key,
                    "label": r.label,
                    "because": list(r.because),
                    "checked": r.checked,
                }
                for r in view.rows
            ],
            "left": left,
            "left_notice": LEFT_NOTICE.format(items=", ".join(left)) if left else None,
            "blocked": view.blocked,
            "body_blocked": view.body_blocked,
            "to_add": view.to_add,
            "held": view.held,
            "held_notice": _held_notice(view.held, plan=view.target == "plan"),
            "trust": "untrusted",
        }
    )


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
            "candidates": len(content.candidates) + len(content.more),
            "chosen": len(content.all_chosen()),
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

    # 보고서 화면 같은 다른 기능이 읽는 확인한 분야 — 과제 응답 칸 `outcomes`
    ctx.add_project_field(
        "outcomes", lambda project, who: desk.fields.response_field(project.user, project)
    )

    def _field_view(owner: str, project: Any, mark: Any) -> dict[str, Any]:
        return ctx.clean_data(
            {
                "field": mark.field if mark else None,
                "field_label": FIELD_LABELS.get(mark.field if mark else ""),
                "confirmed_on": mark.confirmed_on.isoformat() if mark else None,
                "guess": _guess_view(desk.guessed_field(owner, project.id)),
                "options": _options(),
            }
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
        if isinstance(exc, NotAPlan | PlanConflict | DocConflict | ProposalBlocked):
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
        ProposalBlocked,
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

    @app.get(f"{base}/projects/{{project_id}}/field")
    async def field_get_route(request: Request, project_id: str) -> dict[str, Any]:
        """과제의 분야 — 확인한 값과 앱의 짐작. 과제 주인만(남의 과제·공유받은 사람 404)."""
        ctx.require_login(request)
        owner, project = ctx.own_project(request, project_id)
        try:
            return _field_view(owner, project, desk.fields.get(owner, project))
        except FieldStoreUnreadable as exc:
            raise HTTPException(409, str(exc)) from None

    @app.put(f"{base}/projects/{{project_id}}/field")
    async def field_put_route(
        request: Request, project_id: str, body: OutcomesFieldIn
    ) -> dict[str, Any]:
        """분야를 확인하거나 바꾼다(null 이면 지운다)."""
        ctx.require_login(request)
        owner, project = ctx.own_project(request, project_id)
        try:
            return _field_view(owner, project, desk.fields.set(owner, project, body.field))
        except FieldStoreUnreadable as exc:
            raise HTTPException(409, str(exc)) from None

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

    async def _run(request: Request, run_id: str, owner: str) -> str:
        """내 제안서 번호 — 남의 것·없는 것은 404, 예상 성과(안)와 주인이 다르면 422."""
        try:
            run_owner, rid = await ctx.own_run(request, run_id)
        except RunNotFound:
            raise HTTPException(404, RUN_NOT_FOUND) from None
        if run_owner != owner:
            raise HTTPException(422, OTHER_OWNER)
        return rid

    def _plan(request: Request, plan_doc_id: str, owner: str) -> Any:
        plan_owner, plan = ctx.own_doc(request, plan_doc_id)
        if plan.kind != PLAN_KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        if plan_owner != owner:
            raise HTTPException(422, OTHER_OWNER)
        return plan

    @app.get(f"{base}/{{doc_id}}/checks")
    async def checks_get_route(
        request: Request, doc_id: str, run_id: str | None = None, plan_doc_id: str | None = None
    ) -> dict[str, Any]:
        """고른 성과로 제안하는 실용화 계획 체크 항목과 까닭 — 저장하지 않는다. 내 문서만."""
        ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        if bool(run_id) == bool(plan_doc_id):
            raise HTTPException(422, ONE_TARGET)
        try:
            if run_id:
                rid = await _run(request, run_id, owner)
                view = await desk.use.proposal_checks(owner, doc, rid)
            else:
                view = desk.use.plan_checks(doc, _plan(request, plan_doc_id or "", owner))
        except handled as exc:
            raise _write_error(exc) from exc
        return {"checks": checks_view(ctx, view, doc.version)}

    @app.post(f"{base}/{{doc_id}}/checks")
    async def checks_post_route(
        request: Request, doc_id: str, body: OutcomesChecksIn
    ) -> dict[str, Any]:
        """사용자가 고른 항목만 체크한다 — 이미 체크된 항목은 지우지 않는다. 제안된 항목이 아니면
        422, 마무리했거나 검토 중인 제안서·바뀐 연구계획서는 409."""
        who = ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        if bool(body.run_id) == bool(body.plan_doc_id):
            raise HTTPException(422, ONE_TARGET)
        try:
            if body.run_id:
                rid = await _run(request, body.run_id, owner)
                result = await desk.use.check_proposal(owner, doc, rid, body.keys)
            else:
                plan = _plan(request, body.plan_doc_id or "", owner)
                if body.base_version is None:
                    raise HTTPException(422, NEED_VERSION)
                result, _saved = desk.use.check_plan(
                    owner,
                    doc,
                    plan,
                    body.keys,
                    base_version=body.base_version,
                    guard=lambda content: ctx.guard_content(PLAN_KIND, plan, content, who),
                )
        except handled as exc:
            raise _write_error(exc) from exc
        return {
            "checks": checks_view(ctx, result.view, result.outcomes.version),
            "outcomes": outcomes_view(ctx, result.outcomes),
            "added": len(result.added),
        }

    @app.post(f"{base}/{{doc_id}}/apply-proposal")
    async def apply_proposal_route(
        request: Request, doc_id: str, body: OutcomesProposalIn
    ) -> dict[str, Any]:
        """고른 성과의 줄을 제안서 기대효과(기술혁신 측면)·실용화 계획 끝에 넣는다 — AI 없음.
        ④ 편집과 같은 길이라 새 버전이 된다. 이미 있는 줄은 넣지 않는다."""
        ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        rid = await _run(request, body.run_id, owner)
        try:
            out = await desk.use.apply_proposal(
                owner, doc, rid, base_version=body.base_version, again=body.again
            )
        except handled as exc:
            raise _write_error(exc) from exc
        return ctx.clean_data(
            {
                "version": out.version,
                "added": out.added,
                "over": out.over,
                "held_notice": _held_notice(out.held),
            }
        )

    @app.post(f"{base}/{{doc_id}}/apply")
    async def apply_route(request: Request, doc_id: str, body: OutcomesApplyIn) -> dict[str, Any]:
        """고른 후보만 연구계획서 기대효과·활용방안 칸에 덧붙인다 — AI 없음(규칙 문장). 연구계획서의
        저장 규칙을 지난다(거절이면 그 안내 그대로 422), base_version 이 다르면 409."""
        who = ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        plan = _plan(request, body.plan_doc_id, owner)

        def guard(content: dict[str, Any]) -> dict[str, Any]:
            return ctx.guard_content(PLAN_KIND, plan, content, who)

        try:
            result = desk.apply(
                owner, doc, plan, base_version=body.base_version, guard=guard, again=body.again
            )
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
            "held_notice": ctx.clean_data(_held_notice(result.held, plan=True)),
        }
