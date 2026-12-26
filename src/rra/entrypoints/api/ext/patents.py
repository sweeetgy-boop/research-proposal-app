"""특허 문서 3종 REST (ADR 0104) — 서비스는 `PatentDesk`(조립 `rra.compose_ext.patents`).

- POST /v1/patents/ai/prior-art         선행기술 조사서 `{run_id | plan_doc_id, project_id?}` —
이때만 검색·AI
- POST /v1/patents/{doc_id}/ai/disclosure  조사서 → 직무발명 신고서 초안 (AI)
- POST /v1/patents/{doc_id}/ai/spec     신고서 → 특허 명세서·청구항 초안 (AI, 만든 뒤 자동 점검)
- POST /v1/patents/{doc_id}/check       도면 부호·용어 점검 — AI 없음, 저장하지 않음
                                        (몸통에 고치는 중인 글을 주면 그 글을, 없으면 저장된 글을)
- GET  /v1/patents                      내 특허 문서 목록 (`?project_id=` 이면 그 과제의 것만)
- GET  /v1/patents/{doc_id}             한 건 (공유받은 사람에게도 지금 버전)
- GET  /v1/patents/{doc_id}/hwpx        한글 파일 (정리본 — 첫 줄 "변리사 검토용 초안")
- GET  /v1/patents/projects/{project_id}/filing  [특허 출원 완료] 표시 `{has_patent_docs, filed,
                                        filed_on}` (E1 — AI 없음)
- PUT  /v1/patents/projects/{project_id}/filing  표시 켜기·끄기 `{"filed": bool}` — 켠 날짜만 저장
                                        (출원번호 등 다른 값은 받지 않는다). 과제 응답 칸
                                        `patents = {filed, filed_on}`

로그인한 누구나 쓴다(사번·공용 계정) — 자기 제안서·과제·문서만, 남의 것·다른 종류·없는 것은 같은
404.
자료 범위는 문서 소유자 기준(공용 계정은 internal 자료 제외). AI·실시간 검색을 부르는 POST 는 경로에
`/ai/` 구간이 있다(공용 계정 상한 규약). 응답에는 내부 문서 번호가 없다 — 선행 특허는 출원번호(공개
번호)·명칭·출원인 기관·요지·자료원·링크로만. 글은 모두 `clean` 을 거친다. 출원번호 칸·서명 칸·제출
단추는 없다(출원 서류로 바로 쓰지 않는다). 로직은 두지 않는다 — 서비스 호출과 응답 모양만.

고치기는 공용 `PUT /v1/docs/{id}`(base_version) — 아래 저장 규칙(`ctx.add_doc_guard`)이 종류마다
사람이
고칠 수 있는 칸만 받는다: 조사서는 요약·대비 분석 글(검색 결과 표·검색식·조사 시각은 지금 값),
신고서는
발명 내용·공개 여부(발명자·기여도는 늘 빈칸, 관련 과제·선행기술 조사 결과는 지금 값), 명세서는 본문·
부호의 설명·청구항(저장할 때마다 부호·용어 점검을 다시 한다). 공용 경로로 만들기는 거절.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from rra.application.ports import DocNotFound, DocUnreadable, ProjectNotFound, ProjectUnreadable
from rra.application.ports.patent_filing_store import FilingStoreUnreadable
from rra.application.ports.renderer import RenderRejected
from rra.application.ports.run_store import RunNotFound
from rra.application.services.project_manager import DocConflict, DocRejected, ProjectRejected
from rra.application.usecases.patents import NotAPlan, ProjectMismatch, WrongStep
from rra.application.usecases.proposal_values import ProposalNotReady
from rra.domain.models.patent_filing import FILING_UNREADABLE
from rra.domain.models.patents import (
    BLANK_NOTE,
    DISCLOSURE_KIND,
    DRAWINGS_NOTE,
    FORM_NOTE,
    KIND_NAMES,
    NEXT_KIND,
    PRIOR_ART_KIND,
    REVIEW_BANNER,
    SPEC_KIND,
    STEP_NO,
)
from rra.domain.models.patents import DOC_KINDS as PATENT_KINDS
from rra.domain.models.project import DocKind
from rra.domain.rules import patent_terms as terms
from rra.domain.rules import patents as rules
from rra.domain.rules import trend_report as tr
from rra.domain.rules.project_docs import GuardRejected
from rra.domain.rules.run_title import safe_title
from rra.domain.rules.shared_view import shared_response
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import DOC_NOT_FOUND, PROJECT_NOT_FOUND
from rra.entrypoints.views import content_disposition

# 이 기능이 가진 문서 종류 — 켜졌으면 저장 규칙이 있어야 앱이 뜨고, 꺼졌으면 공용 경로로 이 종류의
# 내용을
# 만들거나 고칠 수 없다(ADR 0092 덧붙임)
DOC_KINDS = PATENT_KINDS
PLAN_KIND = DocKind.RESEARCH_PLAN.value
HWPX_MEDIA_TYPE = "application/hwp+zip"
RENDER_FAILED = "한글 파일을 만들지 못했습니다. 관리자에게 알려 주십시오."
RUN_NOT_FOUND = "제안서를 찾을 수 없습니다."
EMPTY_RUN = "제안서 초안이 아직 없습니다. 초안을 만든 뒤 다시 시도해 주십시오."
OTHER_OWNER = "과제(또는 연구계획서)와 주인이 다릅니다."
OTHER_PROJECT = "이 과제의 제안서·연구계획서가 아닙니다. 그 과제 폴더에서 다시 시작해 주십시오."
ONE_SOURCE = "제안서·연구계획서 가운데 하나만 주십시오."
SOURCE_LABELS = {"run": "제안서", "plan": "연구계획서"}
FILE_STEMS = {
    PRIOR_ART_KIND: "prior-art",
    DISCLOSURE_KIND: "invention-disclosure",
    SPEC_KIND: "patent-spec",
}


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PatentsPriorArtIn(_In):
    run_id: str | None = Field(default=None, max_length=64)
    plan_doc_id: str | None = Field(default=None, max_length=64)
    project_id: str | None = Field(default=None, max_length=64)


class PatentsSignIn(_In):
    sign: str = Field(default="", max_length=20)
    name: str = Field(default="", max_length=200)


class PatentsClaimIn(_In):
    kind: str = Field(default="independent", max_length=20)
    refers: int | None = Field(default=None, ge=1, le=999)
    text: str = Field(default="", max_length=4000)


class PatentsFilingIn(_In):
    """[특허 출원 완료] 표시 켜기·끄기 — 켠 날짜는 서버가 오늘로 둔다(다른 값은 받지 않는다)."""

    filed: StrictBool


class PatentsCheckIn(_In):
    """고치는 중인(저장 전) 명세서 글 — 비우면 저장된 글을 점검한다."""

    sections: dict[str, list[str]] | None = None
    reference_signs: list[PatentsSignIn] | None = Field(default=None, max_length=200)
    claims: list[PatentsClaimIn] | None = Field(default=None, max_length=50)


# ── 응답 모양 ───────────────────────────────────────────
def _ai(desk: Any, ai: Any, what: str) -> dict[str, Any]:
    return {"ok": ai.ok, "called": ai.called, "notice": desk.ai_notice(ai, what)}


def _source(source: Any) -> dict[str, Any]:
    return {
        "origin": source.origin,
        "label": SOURCE_LABELS.get(source.origin, ""),
        "title": source.title,
    }


def _issue(i: Any) -> dict[str, Any]:
    return {
        "code": i.code,
        "label": terms.CODE_LABELS.get(i.code, ""),
        "message": i.message,
        "sign": i.sign,
        "name": i.name,
        "values": list(i.values),
        "where": list(i.where),
    }


def check_view(issues: list[Any], checked_at: str = "") -> dict[str, Any]:
    counts = terms.counts(issues)
    return {
        "ok": not issues,
        "total": len(issues),
        "counts": [
            {"code": c, "label": terms.CODE_LABELS[c], "count": counts.get(c, 0)}
            for c in terms.CODES
        ],
        "issues": [_issue(i) for i in issues],
        "checked_at": tr.shown_time(checked_at) if checked_at else "",
    }


def _prior_art(desk: Any, content: Any) -> dict[str, Any]:
    comps = {c.ref: c for c in content.comparisons}
    search = content.search
    return {
        "source": _source(content.source),
        "summary": list(content.summary),
        "search": {
            "searched_at": tr.shown_time(search.searched_at),
            # 검색식 — 첫 줄은 과제 글로 만든 저장 자료 검색 글, 나머지는 실시간 검색어
            "query_text": search.queries[0] if search.queries else "",
            "keywords": list(search.queries[1:]),
            "found": search.found,
            "live_label": tr.live_overall_label(search.live_status),
            "live": [
                {"label": c.label, "count": c.count, "status_label": tr.live_state_label(c.status)}
                for c in search.live
            ],
        },
        "patents": [
            {
                "ref": p.ref,
                "no": i,
                "number": p.number,
                "title": p.title,
                "applicant": p.applicant,
                "gist": p.gist,
                "year": p.year,
                "source_label": p.source_label,
                "url": p.url,
                "common": comps[p.ref].common if p.ref in comps else "",
                "difference": comps[p.ref].difference if p.ref in comps else "",
                "no_comparison": p.ref not in comps,
            }
            for i, p in enumerate(content.patents, start=1)
        ],
        "notices": rules.prior_art_notices(content, None),
        "dropped": rules.dropped_total(content.dropped),
        "dropped_notice": rules.dropped_notice(content.dropped),
        "ai": _ai(desk, content.ai, "대비 분석"),
    }


def _disclosure(desk: Any, content: Any) -> dict[str, Any]:
    values = rules.disclosure_shown(content)
    empty = set(content.empty)
    items = []
    for key, title, kind, who, group in rules.DISCLOSURE_ITEMS:
        value = values.get(key)
        blank = not rules.flat(value)
        hint = rules.DISCLOSURE_HINTS.get(key)
        if hint is None and who == "ai" and (key in empty or blank):
            hint = rules.NO_EFFECT_BASIS if key == "effects" and blank else rules.EMPTY_HINT
        items.append(
            {
                "key": key,
                "title": title,
                "kind": kind,
                "who": who,
                "group": group,
                "editable": who in ("ai", "human"),
                "value": value,
                "hint": hint if blank or who in ("blank", "human") else None,
            }
        )
    return {
        "source": _source(content.source),
        "form_note": FORM_NOTE,
        "blank_note": BLANK_NOTE,
        "items": items,
        "dropped": rules.dropped_total(content.dropped),
        "dropped_notice": rules.dropped_notice(content.dropped),
        "ai": _ai(desk, content.ai, "신고서 초안"),
    }


def _spec(desk: Any, content: Any) -> dict[str, Any]:
    return {
        "source": _source(content.source),
        "drawings_note": DRAWINGS_NOTE,
        "sections": [
            {"key": k, "title": t, "lines": list(content.sections.get(k) or [])}
            for k, t in rules.SPEC_SECTIONS
        ],
        "reference_signs": [{"sign": s.sign, "name": s.name} for s in content.reference_signs],
        "claims": [
            {
                "n": c.n,
                "kind": c.kind,
                "refers": c.refers,
                "text": c.text,
                "line": rules.claim_line(c),
            }
            for c in content.claims
        ],
        "independent": sum(1 for c in content.claims if c.kind == "independent"),
        "check": check_view(content.check, content.checked_at),
        "dropped": rules.dropped_total(content.dropped),
        "dropped_notice": rules.dropped_notice(content.dropped),
        "ai": _ai(desk, content.ai, "명세서 초안"),
    }


def patent_view(
    ctx: Any, desk: Any, owner: str, doc: Any, *, shared: bool = False
) -> dict[str, Any]:
    nxt = NEXT_KIND.get(doc.kind)
    view: dict[str, Any] = {
        "doc_id": doc.id,
        "kind": doc.kind,
        "kind_label": KIND_NAMES[doc.kind],
        "step": STEP_NO[doc.kind],
        "version": doc.version,
        "title": doc.title,
        "project_id": None if shared else doc.project_id,
        "updated_at": doc.updated_at,
        "shared": shared,
        "editable": not shared,
        "banner": REVIEW_BANNER,
        "next_kind": nxt,
        "next_label": KIND_NAMES[nxt] if nxt else None,
        "chain": {k: None for k in PATENT_KINDS} if shared else desk.chain(owner, doc),
        "trust": "untrusted",
    }
    if doc.kind == PRIOR_ART_KIND:
        view["prior_art"] = _prior_art(desk, rules.read_prior_art(doc.content))
    elif doc.kind == DISCLOSURE_KIND:
        view["disclosure"] = _disclosure(desk, rules.read_disclosure(doc.content))
    else:
        view["spec"] = _spec(desk, rules.read_spec(doc.content))
    out = ctx.clean_data(view)
    return shared_response("patents", out) if shared else out


def filing_view(status: Any) -> dict[str, Any]:
    return {
        "has_patent_docs": status.has_patent_docs,
        "filed": status.filed,
        "filed_on": status.filed_on.isoformat() if status.filed_on else None,
    }


def list_row(ctx: Any, doc: Any) -> dict[str, Any]:
    source = (doc.content or {}).get("source") or {}
    return ctx.clean_data(
        {
            "doc_id": doc.id,
            "kind": doc.kind,
            "kind_label": KIND_NAMES.get(doc.kind, ""),
            "step": STEP_NO.get(doc.kind, 0),
            "title": doc.title,
            "project_title": str(source.get("title") or "") if isinstance(source, dict) else "",
            "version": doc.version,
            "project_id": doc.project_id,
            "updated_at": doc.updated_at,
        }
    )


def register(app, ctx) -> None:
    desk = ctx.services["patents"]
    base = f"{ctx.prefix}/patents"

    for kind in PATENT_KINDS:

        def guard(doc: Any, content: dict[str, Any], who: Any, kind: str = kind) -> dict[str, Any]:
            return desk.common_save(kind, doc, content)

        ctx.add_doc_guard("patents", kind, guard)

    filing = desk.filing
    # 과제 응답 칸 `patents = {filed, filed_on}` — 과제 응답은 주인·관리자에게만 나간다(공용 계정은
    # 자기 과제). 표시를 읽지 못하면 이 칸만 빠진다(훅 규칙).
    ctx.add_project_field("patents", lambda project, who: filing.field(project.user, project))

    handled = (
        rules.PatentsInputError,
        GuardRejected,
        RunNotFound,
        ProposalNotReady,
        ProjectMismatch,
        NotAPlan,
        WrongStep,
        DocConflict,
        DocRejected,
        ProjectRejected,
        ProjectNotFound,
        ProjectUnreadable,
        DocNotFound,
        DocUnreadable,
    )

    def _error(exc: Exception) -> HTTPException:
        if isinstance(exc, rules.PatentsInputError | GuardRejected):
            return HTTPException(422, str(exc))
        if isinstance(exc, RunNotFound):
            return HTTPException(404, RUN_NOT_FOUND)
        if isinstance(exc, ProposalNotReady):
            return HTTPException(409, EMPTY_RUN)
        if isinstance(exc, ProjectMismatch):
            return HTTPException(422, OTHER_PROJECT)
        if isinstance(exc, NotAPlan | WrongStep | DocConflict):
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

    def _own(request: Request, doc_id: str) -> tuple[str, Any]:
        owner, doc = ctx.own_doc(request, doc_id)
        if doc.kind not in PATENT_KINDS:
            raise HTTPException(404, DOC_NOT_FOUND)
        return owner, doc

    def _read(request: Request, doc_id: str) -> Any:
        view = ctx.read_doc(request, doc_id)
        if view.doc.kind not in PATENT_KINDS:
            raise HTTPException(404, DOC_NOT_FOUND)
        return view

    def _out(owner: str, doc: Any) -> dict[str, Any]:
        return {"patent": patent_view(ctx, desk, owner, doc)}

    # ── [특허 출원 완료] 표시 (E1) — AI 없음, 과제 주인·관리자만(남의 과제 404) ──
    @app.get(f"{base}/projects/{{project_id}}/filing")
    async def filing_get_route(request: Request, project_id: str) -> dict[str, Any]:
        ctx.require_login(request)
        owner, project = ctx.own_project(request, project_id)
        try:
            return filing_view(filing.status(owner, project))
        except FilingStoreUnreadable:
            raise HTTPException(409, FILING_UNREADABLE) from None

    @app.put(f"{base}/projects/{{project_id}}/filing")
    async def filing_put_route(
        request: Request, project_id: str, body: PatentsFilingIn
    ) -> dict[str, Any]:
        ctx.require_login(request)
        owner, project = ctx.own_project(request, project_id)
        try:
            return filing_view(filing.set(owner, project, filed=body.filed))
        except FilingStoreUnreadable:
            raise HTTPException(409, FILING_UNREADABLE) from None

    @app.post(f"{base}/ai/prior-art", status_code=201)
    async def prior_art_route(request: Request, body: PatentsPriorArtIn) -> dict[str, Any]:
        """선행기술 조사서 — 이 요청을 받았을 때만 실시간 검색·저장 자료 검색·AI 를 부른다.
        브라우저가
        끊으면 작업을 멈춘다(499, 저장하지 않는다)."""
        ctx.require_login(request)
        if bool(body.run_id) == bool(body.plan_doc_id):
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
        else:
            plan_owner, plan = ctx.own_doc(request, body.plan_doc_id or "")
            if plan.kind != PLAN_KIND:
                raise HTTPException(404, DOC_NOT_FOUND)
            if project_id and plan_owner != owner:
                raise HTTPException(422, OTHER_OWNER)
            owner, kwargs["plan_doc"] = plan_owner, plan
        try:
            doc = await cancel_on_disconnect(request, desk.prior_art(owner, **kwargs))
        except handled as exc:
            raise _error(exc) from exc
        return _out(owner, doc)

    @app.post(f"{base}/{{doc_id}}/ai/disclosure", status_code=201)
    async def disclosure_route(request: Request, doc_id: str) -> dict[str, Any]:
        """선행기술 조사서 → 직무발명 신고서 초안 (AI). 발명자·기여도는 빈칸."""
        ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        try:
            created = await cancel_on_disconnect(request, desk.disclosure(owner, doc))
        except handled as exc:
            raise _error(exc) from exc
        return _out(owner, created)

    @app.post(f"{base}/{{doc_id}}/ai/spec", status_code=201)
    async def spec_route(request: Request, doc_id: str) -> dict[str, Any]:
        """직무발명 신고서 → 특허 명세서·청구항 초안 (AI). 만든 뒤 도면 부호·용어를 자동
        점검한다."""
        ctx.require_login(request)
        owner, doc = _own(request, doc_id)
        try:
            created = await cancel_on_disconnect(request, desk.spec(owner, doc))
        except handled as exc:
            raise _error(exc) from exc
        return _out(owner, created)

    @app.post(f"{base}/{{doc_id}}/check")
    async def check_route(
        request: Request, doc_id: str, body: PatentsCheckIn | None = None
    ) -> dict[str, Any]:
        """도면 부호·용어 점검 — AI 없음, 저장하지 않는다. 고치는 중인 글을 주면 그 글을 본다."""
        ctx.require_login(request)
        _, doc = _own(request, doc_id)
        submitted = None
        if body is not None and any(
            v is not None for v in (body.sections, body.reference_signs, body.claims)
        ):
            submitted = body.model_dump(exclude_none=True)
        try:
            issues = desk.check(doc, submitted)
        except handled as exc:
            raise _error(exc) from exc
        return {"check": ctx.clean_data(check_view(issues)), "banner": REVIEW_BANNER}

    @app.get(base)
    async def list_route(request: Request, project_id: str | None = None) -> dict[str, Any]:
        ctx.require_login(request)
        owner = ctx.owner_key(request)
        if project_id:
            owner, _ = ctx.own_project(request, project_id)
        docs = desk.list_docs(owner, project_id=project_id or None)[:100]
        return {"docs": [list_row(ctx, d) for d in docs], "banner": REVIEW_BANNER}

    @app.get(f"{base}/{{doc_id}}")
    async def get_route(request: Request, doc_id: str) -> dict[str, Any]:
        view = _read(request, doc_id)
        return {"patent": patent_view(ctx, desk, view.owner, view.doc, shared=view.shared)}

    @app.get(f"{base}/{{doc_id}}/hwpx")
    async def hwpx_route(request: Request, doc_id: str) -> Response:
        view = _read(request, doc_id)
        doc = view.doc
        try:
            data = desk.render(doc, shared=view.shared)
        except (RenderRejected, RuntimeError, WrongStep):
            raise HTTPException(409, RENDER_FAILED) from None
        stamp = ctx.today().strftime("%Y%m%d")
        name = safe_title(KIND_NAMES[doc.kind])
        return Response(
            content=data,
            media_type=HWPX_MEDIA_TYPE,
            headers={
                "content-disposition": content_disposition(
                    f"{name}_{stamp}.hwpx", f"{FILE_STEMS[doc.kind]}-{stamp}.hwpx"
                ),
                "x-rra-version": str(doc.version),
            },
        )
