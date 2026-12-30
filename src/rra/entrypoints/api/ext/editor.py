"""보면서 고치는 편집 화면 REST (ADR 0132, 계약 docs/contracts/editor.md).

- GET    /v1/editor/{ref}[?version=N]   중립 문서 (자동 저장해 둔 글을 얹은 것 / 옛 버전은 보기만)
- PUT    /v1/editor/{ref}/working       자동 저장 — 버전은 오르지 않는다
- DELETE /v1/editor/{ref}/working       자동 저장해 둔 글·남은 글 버리기
- POST   /v1/editor/{ref}/versions      [저장] — 새 버전 (같은 내용이면 그대로)
- POST   /v1/editor/{ref}/restore       이전 버전의 내용으로 새 버전
- GET    /v1/editor/ai/actions          고른 문단을 AI 로 고치는 방식과 상한 (ADR 0134)
- POST   /v1/editor/{ref}/ai/rewrite    고친 글의 후보와 차이 — 저장하지 않는다

ref 는 제안서 번호 또는 작업 문서 번호. **자기 것만** — 소유 확인은 기존 `own_run`·`own_doc`
(남의 것·없는 것·공유받은 것은 404, 잠긴 문서는 409, 주인만 고치는 종류는 관리자도 404).
작업 문서는 공용 경로와 같은 저장 규칙(`ctx.guard_content`)을 거친다.
AI 는 `/ai/rewrite` 만 부른다(끊으면 멈춘다).
409 충돌은 `conflict` 에 지금 버전·번호를 싣는다.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from rra.application.ports.editable_doc import (
    EditClosed,
    EditConflict,
    EditMissing,
    EditRefused,
    EditUnavailable,
    EditUnsupported,
)
from rra.application.usecases.edit_document import EditRequestIn, EditSaved
from rra.application.usecases.editor_tools import EditorTools
from rra.application.usecases.rewrite_passage import RewriteRequestIn
from rra.domain.models.edit_doc import MAX_CELLS, CellPatch, EditParagraph
from rra.domain.models.review import MAX_MEMO_CHARS
from rra.domain.rules.edit_map import CellNotEditable, CellRejected
from rra.domain.rules.project_docs import OWNER_ONLY_KINDS
from rra.domain.rules.project_ids import is_doc_id
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import ApiProblem
from rra.entrypoints.api.doc_content import checked_content

NOT_FOUND = "문서를 찾을 수 없습니다."
UNSUPPORTED = "이 문서는 아직 이 화면에서 고칠 수 없습니다. 기존 화면에서 열어 주십시오."
UNAVAILABLE = (
    "지금은 저장해 둔 글을 읽거나 쓰지 못합니다. 글은 화면에 그대로 있습니다. "
    "잠시 뒤 다시 해 주십시오."
)
ID_ONLY_LEFTOVER = "하나만 버리는 것은 남은 글에서만 됩니다. 아무것도 지우지 않았습니다."
MAX_REV = 2**53 - 1  # 화면(자바스크립트)이 정확히 나타내는 가장 큰 수
BAD_CELLS = "보낸 글의 모양을 확인해 주십시오."

Version = Annotated[int, Field(ge=0, le=100_000)]
Rev = Annotated[int, Field(ge=0, le=MAX_REV)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EditorWorkingIn(_In):
    base_version: Version
    base_rev: Rev
    screen: str = Field(default="", max_length=40, pattern=r"^[A-Za-z0-9_-]*$")
    seq: int = Field(default=0, ge=0, le=1_000_000_000)
    cells: list[CellPatch] = Field(default_factory=list, max_length=MAX_CELLS)


class EditorVersionIn(EditorWorkingIn):
    note: str = Field(default="", max_length=MAX_MEMO_CHARS)


class EditorRestoreIn(_In):
    version: int = Field(ge=1, le=100_000)
    base_version: Version
    base_rev: Rev


class EditorRewriteIn(_In):
    base_version: Version
    base_rev: Rev
    cell: str = Field(max_length=80)
    blocks: list[EditParagraph] = Field(max_length=50)
    action: str = Field(max_length=80)
    instruction: str = Field(default="", max_length=2000)


def register(app, ctx) -> None:
    tools: EditorTools = ctx.services["editor"]
    tools.connect(ctx.services)
    desk = tools.desk
    base = f"{ctx.prefix}/editor/{{ref}}"

    async def _own(request: Request, ref: str) -> tuple[str, str]:
        """(소유자 키, 번호) — 기존 소유 확인 그대로."""
        if is_doc_id(ref):
            owner, doc = ctx.own_doc(request, ref)
            if doc.kind in OWNER_ONLY_KINDS and owner != ctx.owner_key(request):
                raise HTTPException(404, NOT_FOUND)
            return owner, ref
        return await ctx.own_run(request, ref)

    def _cells(cells: list[CellPatch]) -> list[CellPatch]:
        """글은 다른 저장 경로처럼 제어 문자를 지우고 받는다."""
        try:
            return [
                CellPatch.model_validate(ctx.clean_data(c.model_dump(by_alias=True))) for c in cells
            ]
        except ValidationError:
            raise CellRejected(BAD_CELLS) from None

    def _request(body: EditorWorkingIn) -> EditRequestIn:
        return EditRequestIn(
            base_version=body.base_version,
            base_rev=body.base_rev,
            cells=_cells(body.cells),
            screen=body.screen,
            seq=body.seq,
        )

    def _guard(request: Request):
        """작업 문서의 저장 규칙 — 공용 `PUT /v1/docs/{id}` 와 같은 함수."""

        def run(doc: Any, content: dict[str, Any]) -> dict[str, Any]:
            try:
                form = ctx.forms.get(doc.form_id) if doc.form_id else None
                return checked_content(ctx, doc.kind, form, doc, content, ctx.who(request))
            except HTTPException as exc:
                raise EditRefused(str(exc.detail)) from None

        return run

    def _saved(out: EditSaved) -> dict[str, Any]:
        return {
            "version": out.version,
            "rev": out.rev,
            "saved": out.saved,
            "late": out.late,
            "saved_at": out.saved_at,
            "rebased": out.rebased,
            "id_map": out.id_map,
            "notices": ctx.clean_data([n.model_dump() for n in out.notices]),
        }

    def _conflict(exc: EditConflict) -> JSONResponse:
        body = {
            "type": "about:blank",
            "title": "충돌",
            "status": 409,
            "detail": str(exc),
            "code": "edit_conflict",
            "conflict": {
                "kind": exc.kind,
                "version": exc.version,
                "rev": exc.rev,
                "base_version": exc.base_version,
                "saved_at": exc.saved_at,
                "by": exc.by,
                "cells": [{"key": k, "title": ctx.clean(t)} for k, t in exc.cells],
            },
        }
        return JSONResponse(body, status_code=409, media_type="application/problem+json")

    async def _answer(work) -> Any:
        """유스케이스 결과 또는 화면 문구가 있는 오류."""
        try:
            return await work
        except EditConflict as exc:
            return _conflict(exc)
        except EditMissing:
            raise HTTPException(404, NOT_FOUND) from None
        except EditClosed as exc:
            raise ApiProblem(409, str(exc), code="edit_locked") from None
        except EditUnavailable:
            raise ApiProblem(503, UNAVAILABLE, code="edit_unavailable") from None
        except EditUnsupported:
            raise ApiProblem(422, UNSUPPORTED, code="editor_unsupported") from None
        except CellNotEditable as exc:
            raise ApiProblem(422, ctx.clean(str(exc)), code="cell_not_editable") from None
        except (CellRejected, EditRefused) as exc:
            raise ApiProblem(422, ctx.clean(str(exc)), code="edit_rejected") from None

    if tools.rewriter is not None:
        _register_rewrite(app, ctx, tools.rewriter, base, _own, _answer)

    @app.get(base)
    async def open_editor(
        request: Request,
        ref: str,
        version: int | None = Query(default=None, ge=1, le=100_000),
    ) -> Any:
        async def work():
            owner, rid = await _own(request, ref)
            doc = await desk.open(owner, rid, version)
            out = ctx.clean_data(doc.model_dump(mode="json", by_alias=True))
            # 꺼져 있으면 그 주소가 없다 — 화면이 물어보고 404 를 남기지 않게 여기서 말한다
            return {**out, "ai": tools.rewriter is not None}

        return await _answer(work())

    @app.put(f"{base}/working")
    async def autosave_editor(request: Request, ref: str, body: EditorWorkingIn) -> Any:
        async def work():
            owner, rid = await _own(request, ref)
            return _saved(await desk.autosave(owner, rid, _request(body)))

        return await _answer(work())

    @app.delete(f"{base}/working")
    async def discard_editor(
        request: Request,
        ref: str,
        base_version: int = Query(ge=0, le=100_000),
        base_rev: int = Query(ge=0, le=MAX_REV),
        what: Literal["all", "working", "leftover"] = "all",
        entry: str = Query(default="", alias="id", max_length=40, pattern=r"^[A-Za-z0-9_-]*$"),
    ) -> Any:
        async def work():
            owner, rid = await _own(request, ref)
            if entry and what != "leftover":  # 하나만 지우려던 것이 전부 지우기가 되지 않게
                raise ApiProblem(422, ID_ONLY_LEFTOVER, code="edit_rejected")
            out = await desk.discard(
                owner,
                rid,
                base_version=base_version,
                base_rev=base_rev,
                what=what,
                entry=entry,
            )
            return {"version": out.version, "rev": out.rev}

        return await _answer(work())

    @app.post(f"{base}/versions")
    async def save_editor(request: Request, ref: str, body: EditorVersionIn) -> Any:
        async def work():
            owner, rid = await _own(request, ref)
            note = ctx.clean(body.note).strip()
            return _saved(
                await desk.save(owner, rid, _request(body), note=note, guard=_guard(request))
            )

        return await _answer(work())

    @app.post(f"{base}/restore")
    async def restore_editor(request: Request, ref: str, body: EditorRestoreIn) -> Any:
        async def work():
            owner, rid = await _own(request, ref)
            out = await desk.restore(
                owner,
                rid,
                body.version,
                base_version=body.base_version,
                base_rev=body.base_rev,
                guard=_guard(request),
            )
            return {"version": out.version, "rev": out.rev, "saved": out.saved}

        return await _answer(work())


def _register_rewrite(app, ctx, rewriter, base: str, own, answer) -> None:
    """고른 문단을 AI 로 고치기 — 후보와 차이만 돌려준다."""

    @app.get(f"{ctx.prefix}/editor/ai/actions")
    async def editor_rewrite_actions(request: Request) -> Any:
        ctx.who(request)
        return rewriter.options()

    @app.post(f"{base}/ai/rewrite")
    async def rewrite_editor_passage(request: Request, ref: str, body: EditorRewriteIn) -> Any:
        async def work():
            owner, rid = await own(request, ref)
            try:
                blocks = [
                    EditParagraph.model_validate(ctx.clean_data(b.model_dump(by_alias=True)))
                    for b in body.blocks
                ]
            except ValidationError:
                raise CellRejected(BAD_CELLS) from None
            req = RewriteRequestIn(
                base_version=body.base_version,
                base_rev=body.base_rev,
                cell=body.cell,
                blocks=blocks,
                action=body.action,
                instruction=ctx.clean(body.instruction),
            )
            out = await cancel_on_disconnect(request, rewriter.rewrite(owner, rid, req))
            return ctx.clean_data(out.model_dump(mode="json", by_alias=True))

        return await answer(work())
