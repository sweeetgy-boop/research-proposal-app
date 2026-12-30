"""연구보고서(최종보고서) 만들기 REST (ADR 0137) — 서비스는 `FinalReportDesk`.

- GET    /v1/final-reports/about                   안내 문장·올릴 수 있는 형식과 크기
- POST   /v1/final-reports?project_id=…            새 보고서 `{title, report_kind, field}`
- GET    /v1/final-reports/{id}                    한 건 — 내용·번호·출처, 주인에게는 자료 상태
- PUT    /v1/final-reports/{id}                    고친 내용 `{base_version, content}`
- POST   /v1/final-reports/{id}/files?name=…       몸통 = 파일 하나. 못 읽으면 까닭과 함께 422
- DELETE /v1/final-reports/{id}/sources/{source}   올린 파일 빼기
- GET    /v1/final-reports/{id}/sources/{source}/blocks/{block}   자료의 그 조각 — **주인만**
- GET    /v1/final-reports/{id}/sources/{source}/file             올린 원본 — **주인만**
- GET    /v1/final-reports/{id}/images/{sha}       내용에 놓인 그림
- GET    /v1/final-reports/{id}/versions   이전 판
- POST   /v1/final-reports/{id}/restore    이전 판의 내용을 새 버전으로
- DELETE /v1/final-reports/{id}/displaced/{item}   본문에서 빠진 글을 옮겨 적은 뒤 지우기
- GET    /v1/final-reports/{id}/outline            목차와 자료 단위, 쓰이지 않은 자료
- POST   /v1/final-reports/{id}/ai/outline         목차 제안
- PUT    /v1/final-reports/{id}/outline            목차 확정 `{base_version, plan}`
- POST   /v1/final-reports/{id}/ai/write           뒤에서 쓰기 `{chapters?}` — 202, 바로 돌아온다
- POST   /v1/final-reports/{id}/ai/numbers         고른 숫자에 걸린 문단만 다시 쓰기 — 202
- GET    /v1/final-reports/{id}/progress · POST …/stop
- PUT    /v1/final-reports/{id}/numbers/{number}   맞는 숫자 고르기 `{base_version, value}`
- POST   /v1/final-reports/{id}/found              찾은 앞붙이 값 넣기 `{base_version, accept}`
- POST   /v1/final-reports/{id}/check              출처 점검 (AI 없음, 저장하지 않는다)
- GET    /v1/final-reports/{id}/hwpx               한글 파일

사번 계정(과 관리자)만 만든다 — 공용 계정은 여러 사람이 함께 써서 원본을 "주인만" 볼 수 없다.
공유받은 사람과 관리자는 GET 한 건·그림·한글 파일만. 로직은 두지 않는다 — 서비스 호출과 응답 모양만.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal

from fastapi import HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports import (
    DocNotFound,
    DocUnreadable,
    ProjectNotFound,
    ProjectUnreadable,
)
from rra.application.ports.renderer import RenderRejected
from rra.application.ports.source_store import SourceStoreError
from rra.application.services.final_report_desk import (
    CAP,
    KIND,
    STORE_FAILED,
    ReadBusy,
    ReportBusy,
    ReportRejected,
    TooMany,
    open_doc,
)
from rra.application.services.project_manager import DocConflict, DocRejected
from rra.domain.models.final_report_work import ReportPlan
from rra.domain.models.project import kind_label
from rra.domain.rules import (
    number_marks,
    number_objects,
    report_edit,
    report_layout,
    report_share,
    report_status,
)
from rra.domain.rules.project_docs import GuardRejected, ProjectRejected
from rra.domain.rules.run_title import safe_title
from rra.domain.rules.shared_view import shared_doc, shared_response
from rra.domain.rules.source_outline import PlanRejected
from rra.domain.rules.source_refs import key_of
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import DOC_NOT_FOUND, PROJECT_NOT_FOUND
from rra.entrypoints.views import content_disposition

logger = logging.getLogger("rra.api.final_report")

PREFIXES = ("/v1/final-reports",)
DOC_KINDS = (KIND,)
CAPS = (CAP,)
HWPX = "application/hwp+zip"
RENDER_FAILED = "한글 파일을 만들지 못했습니다. 잠시 뒤 다시 시도해 주십시오."
MAKE_HERE = "연구보고서는 과제 폴더의 [연구보고서 만들기]에서 시작해 주십시오."


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FinalReportNewIn(_In):
    title: str = Field(default="", max_length=300)
    report_kind: Literal["final", "interim"] = "final"
    field: Literal["management", "technology"] = "technology"


class FinalReportSaveIn(_In):
    base_version: int = Field(ge=1, le=10_000_000)
    content: dict[str, Any]


class FinalReportOutlineIn(_In):
    base_version: int = Field(ge=1, le=10_000_000)
    plan: ReportPlan


class FinalReportRestoreIn(_In):
    base_version: int = Field(ge=1, le=10_000_000)
    version: int = Field(ge=1, le=10_000_000)


class FinalReportWriteIn(_In):
    chapters: list[str] | None = Field(default=None, max_length=100)


class FinalReportNumberIn(_In):
    base_version: int = Field(ge=1, le=10_000_000)
    value: str | None = Field(default=None, max_length=200)


class FinalReportFoundIn(_In):
    base_version: int = Field(ge=1, le=10_000_000)
    accept: list[str] = Field(max_length=200)  # 찾은 값의 번호


# ── 응답 모양 ───────────────────────────────────────────
def _numbers(report: Any, layout: Any) -> tuple[list[dict[str, str]], Any]:
    shown = report_layout.number(report, layout)
    ids = [*shown.headings, *shown.captions]
    lines = [
        {
            "id": i,
            "number": shown.numbers.get(i, ""),
            "heading": shown.headings.get(i, ""),
            "caption": shown.captions.get(i, ""),
            "inline": shown.inline.get(i, ""),
        }
        for i in ids
    ]
    pattern = layout.reference_number
    refs = report_layout.ordered_references(report.references)
    lines += [
        {"id": r.id, "number": pattern.format(n=n), "text": r.text} for n, r in enumerate(refs, 1)
    ]
    return lines, shown


def _left_places(now: Any, shown: Any, labels: Any) -> dict[str, list[dict[str, Any]]]:
    """숫자 항목마다 바뀌지 않고 남은 자리 — 장·절은 화면과 같은 이름으로."""
    names = {
        s.id: (shown.headings.get(c.id, c.title), shown.headings.get(s.id, s.title))
        for c in now.report.chapters
        for s in c.sections
    }
    names |= {a.id: (shown.headings.get(a.id, a.title), "") for a in now.report.appendices}
    names |= {f"summary.{k}": (report_share.SUMMARY, name) for k, name in labels["summary"].items()}
    names["practical"] = (report_share.PRACTICAL, "")
    chosen = {c.id: c.chosen for c in now.work.number_conflicts}
    found = number_marks.left_places(now.report, now.work)
    return {
        i: [
            {
                "chapter": names.get(p.where, ("", ""))[0],
                "section": names.get(p.where, ("", ""))[1],
                "paragraph": p.paragraph,
                "sentence": p.sentence,
                "chosen": chosen[i],
                "value": p.value,
            }
            for p in places
        ]
        for i, places in found.items()
    }


def report_view(
    ctx: Any, desk: Any, doc: Any, *, shared: bool = False, owner: bool = True
) -> dict[str, Any]:
    """owner 가 아니면(공유받은 사람·관리자) 이미 거른 문서를 받아 공유의 칸만 보낸다."""
    now = open_doc(doc)
    numbers, shown = _numbers(now.report, desk.settings.layout)
    view = {
        "doc_id": doc.id,
        "version": doc.version,
        "title": doc.title,
        "kind_label": kind_label(KIND),
        "updated_at": doc.updated_at,
        "shared": shared,
        "editable": owner,
        "report": doc.content,
        "numbers": numbers,
        "labels": report_share.labels(desk.settings.layout),
        "trust": "untrusted",
    }
    if not owner:
        # 거른 내용에는 출처가 이미 글로 풀려 있다
        marks = {
            b.id: b.refs[0].heading
            for b in (
                *report_layout.reading_blocks(now.report),
                *(p for _, p in report_layout.paragraphs(now.report)),
            )
            if b.refs
        }
        view["notes"] = [{"id": i, "text": t} for i, t in marks.items()]
        return shared_response("final_report", ctx.clean_data(view))
    work = now.work
    titles = {s.id: s.title or s.name for s in work.sources}
    marks = report_share.notes(now.report, work.sources)
    used = report_status.used_counts(now.report)
    applied = report_status.applied_numbers(now.report, work)
    left = _left_places(now, shown, view["labels"])
    missing = [*report_status.notices(now.report, work), *work.missing]
    view |= {
        "project_id": doc.project_id,
        "notes": [{"id": i, "text": t} for i, t in marks.items()],
        "broken": [{"paragraph": b.paragraph, "word": b.word} for b in shown.broken],
        "sources": [
            {
                **s.model_dump(mode="json", exclude={"sha"}),
                "used": used.get(s.id, {"paragraphs": 0, "objects": 0}),
            }
            for s in work.sources
        ],
        "outline_ready": work.outline is not None,
        "number_conflicts": [
            {
                "id": c.id,
                "item": c.item,
                "sure": c.sure,
                "chosen": c.chosen,
                "applied": c.id in applied,
                "left": left.get(c.id, []),
                "sides": [
                    {
                        "value": s.value,
                        "refs": [r.model_dump(mode="json") for r in s.refs],
                        "note": report_share.note(s.refs, {}, titles),
                    }
                    for s in c.sides
                ],
            }
            for c in work.number_conflicts
            if not c.hidden  # 넘친 수는 missing 의 안내로
        ],
        "numbers_pending": len(report_status.rewritable(now.report, work)),
        "object_notices": [
            {"id": i, "text": t}
            for i, every in number_objects.lines(now.report, work).items()
            for t in every
        ],
        "title_notices": [
            {"id": i, "value": lost, "chosen": chosen}
            for i, lost, chosen in number_objects.titles(now.report, work)
        ],
        "checks_pending": report_status.checks_pending(now.report),
        "missing": [m.model_dump(mode="json") for m in missing],
        "displaced": [d.model_dump(mode="json") for d in work.displaced],
        "found": [
            {**f.model_dump(mode="json"), "note": report_share.note([f.ref], {}, titles)}
            for f in work.found
        ],
        "limits": _limits(desk.settings),
    }
    return ctx.clean_data(view)


def _limits(cfg: Any) -> dict[str, int]:
    return {k: getattr(cfg, k) for k in ("max_sources", "max_file_bytes", "max_total_bytes")}


def _unit(u: Any, objects: Any) -> dict[str, Any]:
    return {
        "id": u.id,
        "source": u.source,
        "title": u.title,
        "level": u.level,
        "path": u.path,
        "chars": u.chars,
        "role": u.role,
        "page": u.page,
        # 이 단위를 따라가는 표·그림
        "objects": [key for b in u.blocks if (key := key_of(u.source, b)) in objects],
    }


def register(app, ctx) -> None:
    desk = ctx.services["final_report"]
    base = f"{ctx.prefix}/final-reports"

    def _guard(doc: Any, content: dict[str, Any], _who: Any) -> dict[str, Any]:
        if doc is None:
            raise GuardRejected(MAKE_HERE)
        try:
            fixed = desk.guarded(doc, content)
        except report_edit.EditRejected as exc:
            raise GuardRejected(str(exc)) from None
        return fixed.model_dump(mode="json")

    ctx.add_doc_guard("final_report", KIND, _guard)

    def _maker(request: Request) -> None:
        ctx.require_staff(request) if desk.settings.staff_only else ctx.require_login(request)

    def _own(request: Request, doc_id: str) -> tuple[str, Any]:
        """주인만 — 원본·파일 이름·목차·빠진 것이 보이는 자리라 관리자에게도 열지 않는다."""
        _maker(request)
        owner, doc = ctx.own_doc(request, doc_id)
        if doc.kind != KIND or owner != ctx.owner_key(request):
            raise HTTPException(404, DOC_NOT_FOUND)
        return owner, doc

    def _read(request: Request, doc_id: str) -> Any:
        view = ctx.read_doc(request, doc_id)
        if view.doc.kind != KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        return view

    def _error(exc: Exception) -> Exception:
        if isinstance(exc, DocConflict | ReportBusy):
            return HTTPException(409, str(exc))
        if isinstance(exc, ProjectNotFound):
            return HTTPException(404, PROJECT_NOT_FOUND)
        if isinstance(exc, DocNotFound):
            return HTTPException(404, DOC_NOT_FOUND)
        if isinstance(exc, ProjectUnreadable):
            return ctx.unreadable("project", "")
        if isinstance(exc, DocUnreadable):
            return ctx.unreadable("doc", "")
        if isinstance(exc, SourceStoreError):
            logger.warning("api.final_report.store_failed")
            return HTTPException(503, STORE_FAILED)
        if isinstance(exc, ReadBusy | TooMany):
            return HTTPException(503, str(exc))
        return HTTPException(422, str(exc))

    handled = (
        ReportRejected,
        PlanRejected,
        report_edit.EditRejected,
        DocRejected,
        ProjectRejected,
        DocConflict,
        DocNotFound,
        DocUnreadable,
        ProjectNotFound,
        ProjectUnreadable,
        SourceStoreError,
    )

    def _out(doc: Any) -> dict[str, Any]:
        return {"final_report": report_view(ctx, desk, doc)}

    def _job(job: Any) -> dict[str, Any]:
        if job is None:
            return {"job": None}
        progress = report_status.job_progress(job)
        return {"job": ctx.clean_data({**job.model_dump(mode="json"), "progress": progress})}

    @app.post(base, status_code=201)
    async def create_route(
        request: Request, body: FinalReportNewIn, project_id: str = Query(max_length=64)
    ) -> dict[str, Any]:
        _maker(request)
        owner, project = ctx.own_project(request, project_id)
        title = ctx.clean(body.title).strip() or project.title
        try:
            doc = desk.create(
                owner, project.id, title=title, kind=body.report_kind, field=body.field
            )
        except handled as exc:
            raise _error(exc) from exc
        return _out(doc)

    @app.get(f"{base}/about")
    async def about_route(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        cfg = desk.settings
        return {"about": cfg.about, "formats": list(cfg.formats), "limits": _limits(cfg)}

    @app.get(f"{base}/{{doc_id}}")
    async def get_route(request: Request, doc_id: str) -> dict[str, Any]:
        view = _read(request, doc_id)
        mine = not view.shared and view.owner == ctx.owner_key(request)
        # 관리자에게는 공유받은 사람과 같은 칸만
        doc = view.doc if mine or view.shared else shared_doc(view.doc, ctx.forms)
        try:
            return {"final_report": report_view(ctx, desk, doc, shared=view.shared, owner=mine)}
        except handled as exc:
            raise _error(exc) from exc

    @app.put(f"{base}/{{doc_id}}")
    async def save_route(request: Request, doc_id: str, body: FinalReportSaveIn) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        content = ctx.clean_data(body.content)
        try:
            doc = desk.save(owner, doc_id, base_version=body.base_version, content=content)
        except handled as exc:
            raise _error(exc) from exc
        return _out(doc)

    @app.post(f"{base}/{{doc_id}}/files", status_code=201)
    async def upload_route(
        request: Request, doc_id: str, name: str = Query(default="", max_length=300)
    ) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        data = await request.body()
        try:
            # 끊으면 읽기를 멈춘다 — 문서에 적는 것은 읽고 난 뒤 한 번이라 반쯤 올라가지 않는다
            doc = await cancel_on_disconnect(
                request, desk.add_source(owner, doc_id, ctx.clean(name), data)
            )
        except handled as exc:
            raise _error(exc) from exc
        return _out(doc)

    @app.delete(f"{base}/{{doc_id}}/sources/{{source}}")
    async def drop_route(request: Request, doc_id: str, source: str) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        try:
            doc = await desk.drop_source(owner, doc_id, source)
        except handled as exc:
            raise _error(exc) from exc
        return _out(doc)

    @app.get(f"{base}/{{doc_id}}/sources/{{source}}/blocks/{{block}}")
    async def block_route(request: Request, doc_id: str, source: str, block: str) -> dict[str, Any]:
        owner, doc = _own(request, doc_id)
        try:
            entry, found = desk.block(owner, doc, source, block)
        except handled as exc:
            raise _error(exc) from exc
        return ctx.clean_data(
            {
                "source": {"id": entry.id, "name": entry.name, "title": entry.title},
                "block": found.model_dump(mode="json", exclude={"basis"}),
                "trust": "untrusted",
            }
        )

    @app.get(f"{base}/{{doc_id}}/sources/{{source}}/file")
    async def original_route(request: Request, doc_id: str, source: str) -> Response:
        owner, doc = _own(request, doc_id)
        try:
            entry, data = desk.original(owner, doc, source)
        except handled as exc:
            raise _error(exc) from exc
        return Response(
            content=data,
            media_type="application/octet-stream",
            headers={
                "content-disposition": content_disposition(entry.name, f"{entry.id}.bin"),
                "x-content-type-options": "nosniff",
            },
        )

    @app.get(f"{base}/{{doc_id}}/images/{{sha}}")
    async def image_route(request: Request, doc_id: str, sha: str) -> Response:
        view = _read(request, doc_id)
        try:
            data = desk.image(view.owner, view.doc, sha)
        except handled as exc:
            raise _error(exc) from exc
        if data is None:
            raise HTTPException(404, "그림을 찾을 수 없습니다.")
        kind = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
        return Response(
            content=data,
            media_type=kind,
            headers={"x-content-type-options": "nosniff", "cache-control": "private, no-store"},
        )

    # ── 목차 ──────────────────────────────────────────────
    async def _outline(owner: str, doc_id: str, version: int) -> dict[str, Any]:
        found = await desk.outline(owner, doc_id)

        def thing(item: Any) -> dict[str, Any]:
            key, block, title = item
            return {"id": key, "kind": block.kind, "title": title, "page": block.page}

        return ctx.clean_data(
            {
                "version": version,
                "plan": found.plan.model_dump(mode="json") if found.plan else None,
                "units": [_unit(u, {k for k, _, _ in found.objects}) for u in found.units],
                "objects": [thing(o) for o in found.objects],
                "unused_units": [u.id for u in found.left],
                "unused_objects": [key for key, _, _ in found.left_objects],
                "trust": "untrusted",
            }
        )

    @app.get(f"{base}/{{doc_id}}/outline")
    async def outline_route(request: Request, doc_id: str) -> dict[str, Any]:
        owner, doc = _own(request, doc_id)
        try:
            return {"outline": await _outline(owner, doc_id, doc.version)}
        except handled as exc:
            raise _error(exc) from exc

    @app.post(f"{base}/{{doc_id}}/ai/outline")
    async def propose_route(request: Request, doc_id: str) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        try:
            doc = await cancel_on_disconnect(request, desk.propose(owner, doc_id))
            return {"outline": await _outline(owner, doc_id, doc.version)}
        except handled as exc:
            raise _error(exc) from exc

    @app.put(f"{base}/{{doc_id}}/outline")
    async def confirm_route(
        request: Request, doc_id: str, body: FinalReportOutlineIn
    ) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        plan = ReportPlan.model_validate(ctx.clean_data(body.plan.model_dump(mode="json")))
        try:
            doc = await desk.confirm(owner, doc_id, base_version=body.base_version, plan=plan)
        except handled as exc:
            raise _error(exc) from exc
        return _out(doc)

    # ── 쓰기 ──────────────────────────────────────────────
    @app.post(f"{base}/{{doc_id}}/ai/write", status_code=202)
    async def write_route(
        request: Request, doc_id: str, body: FinalReportWriteIn | None = None
    ) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        try:
            return _job(desk.write(owner, doc_id, body.chapters if body else None))
        except handled as exc:
            raise _error(exc) from exc

    @app.post(f"{base}/{{doc_id}}/ai/numbers", status_code=202)
    async def rewrite_route(request: Request, doc_id: str) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        try:
            return _job(desk.rewrite_numbers(owner, doc_id))
        except handled as exc:
            raise _error(exc) from exc

    @app.get(f"{base}/{{doc_id}}/progress")
    async def progress_route(request: Request, doc_id: str) -> dict[str, Any]:
        owner, doc = _own(request, doc_id)
        try:
            return {**_job(desk.progress(owner, doc_id)), "version": doc.version}
        except handled as exc:
            raise _error(exc) from exc

    @app.post(f"{base}/{{doc_id}}/stop")
    async def stop_route(request: Request, doc_id: str) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        try:
            return _job(desk.stop(owner, doc_id))
        except handled as exc:
            raise _error(exc) from exc

    # ── 이전 판 ──
    @app.get(f"{base}/{{doc_id}}/versions")
    async def versions_route(request: Request, doc_id: str) -> dict[str, Any]:
        """저장된 판 — 새것부터. 지금 판도 넣는다."""
        owner, _ = _own(request, doc_id)
        try:
            found = await asyncio.to_thread(desk.versions, owner, doc_id)
        except handled as exc:
            raise _error(exc) from exc
        return {
            "versions": [
                {"version": d.version, "saved_at": d.updated_at, "label": label}
                for d, label in found
            ]
        }

    @app.post(f"{base}/{{doc_id}}/restore")
    async def restore_route(
        request: Request, doc_id: str, body: FinalReportRestoreIn
    ) -> dict[str, Any]:
        """그 판의 내용을 새 버전으로 저장한다."""
        owner, _ = _own(request, doc_id)
        try:
            return _out(
                await desk.restore(
                    owner, doc_id, base_version=body.base_version, version=body.version
                )
            )
        except handled as exc:
            raise _error(exc) from exc

    @app.delete(f"{base}/{{doc_id}}/displaced/{{item}}")
    async def displaced_route(request: Request, doc_id: str, item: str) -> dict[str, Any]:
        """본문에서 빠진 글을 옮겨 적은 뒤 목록에서 지운다."""
        owner, _ = _own(request, doc_id)
        try:
            return _out(desk.drop_displaced(owner, doc_id, item))
        except handled as exc:
            raise _error(exc) from exc

    # ── 숫자·앞붙이·점검 ─────────────────────────────────────
    @app.put(f"{base}/{{doc_id}}/numbers/{{number}}")
    async def number_route(
        request: Request, doc_id: str, number: str, body: FinalReportNumberIn
    ) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        try:
            doc = desk.choose_number(
                owner, doc_id, number, base_version=body.base_version, value=body.value
            )
        except handled as exc:
            raise _error(exc) from exc
        return _out(doc)

    @app.post(f"{base}/{{doc_id}}/found")
    async def found_route(
        request: Request, doc_id: str, body: FinalReportFoundIn
    ) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        try:
            doc = desk.accept_found(owner, doc_id, base_version=body.base_version, ids=body.accept)
        except handled as exc:
            raise _error(exc) from exc
        return _out(doc)

    @app.post(f"{base}/{{doc_id}}/check")
    async def check_route(request: Request, doc_id: str) -> dict[str, Any]:
        owner, _ = _own(request, doc_id)
        try:
            found = await desk.check(owner, doc_id)
        except handled as exc:
            raise _error(exc) from exc
        return ctx.clean_data(
            {
                "paragraphs": found.paragraphs,
                "unsourced_count": len(found.unsourced),
                "copied_count": len(found.copied),
                "mismatched_count": len(found.mismatched),
                "unsourced": [vars(u) for u in found.unsourced],
                "copied": [vars(c) for c in found.copied],
                # 출처와 글이 맞지 않을 수 있는 문단 — 직접 고친 것만
                "mismatched": [vars(m) for m in found.mismatched],
            }
        )

    @app.get(f"{base}/{{doc_id}}/hwpx")
    async def hwpx_route(request: Request, doc_id: str) -> Response:
        """지금 버전 그대로. 알림은 머리말의 개수로만 — 문구는 `…/hwpx/notices`."""
        view = _read(request, doc_id)
        try:
            made = await desk.render(view.owner, doc_id)
        except RenderRejected:
            logger.warning("api.final_report.render_failed")
            raise HTTPException(409, RENDER_FAILED) from None
        except handled as exc:
            raise _error(exc) from exc
        stamp = ctx.today().strftime("%Y%m%d")
        name = f"{safe_title(view.doc.title) or '연구보고서'}_{stamp}.hwpx"
        return Response(
            content=made.data,
            media_type=HWPX,
            headers={
                "content-disposition": content_disposition(name, f"final-report-{stamp}.hwpx"),
                "x-rra-version": str(view.doc.version),
                "x-rra-notices": str(len(made.notices)),
            },
        )

    @app.get(f"{base}/{{doc_id}}/hwpx/notices")
    async def notices_route(request: Request, doc_id: str) -> dict[str, Any]:
        """한글 파일을 만들 때 넣지 못했거나 확인할 것 — 주인만."""
        owner, _ = _own(request, doc_id)
        try:
            made = await desk.render(owner, doc_id)
        except RenderRejected:
            raise HTTPException(409, RENDER_FAILED) from None
        except handled as exc:
            raise _error(exc) from exc
        return ctx.clean_data(
            {"notices": [{"message": n.message, "count": n.count} for n in made.notices]}
        )
