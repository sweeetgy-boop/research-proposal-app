"""산출내역의 AI 품목·산출근거 제안 REST (ADR 0119) — `ext/budget.py` 가 등록한다.

- POST /v1/budget/{doc_id}/ai/suggest `{budget?}` → `{suggestions, dropped, dropped_notices, notice,
  failed}`. **저장하지 않는다.** `budget` 은 지금 화면의 입력(없으면 저장된 것) — 이미 적은 품목을
  다시 제안하지 않는 데만 쓰고 AI 에 보내지 않는다. `ai` 구간이라 공용 계정 AI 호출로 센다.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict

from rra.application.ports.run_store import RunNotFound
from rra.application.usecases.proposal_values import ProposalNotReady
from rra.domain.rules.budget_estimate import DOC_KIND, EstimateRejected
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import DOC_NOT_FOUND

NO_RUN = "이 산출내역의 제안서를 찾을 수 없어 제안을 받을 수 없습니다."
NOT_READY = "제안서 초안이 아직 없습니다. 초안을 만든 뒤 다시 시도해 주십시오."


class BudgetSuggestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget: dict[str, Any] | None = None


def register_suggest(app, ctx, desk) -> None:
    if desk.suggester is None:
        return

    @app.post(f"{ctx.prefix}/budget/{{doc_id}}/ai/suggest")
    async def suggest_route(request: Request, doc_id: str, body: BudgetSuggestIn) -> dict[str, Any]:
        ctx.require_login(request)
        owner, doc = ctx.own_doc(request, doc_id)  # 남의 것 404, 잠긴 문서 409
        if doc.kind != DOC_KIND:
            raise HTTPException(404, DOC_NOT_FOUND)
        raw = body.budget
        if raw is None:
            raw = desk.content(doc).budget.model_dump(mode="json")
        try:
            work = desk.suggester(owner, desk.run_id_of(doc), ctx.clean_data(raw))
            return ctx.clean_data(await cancel_on_disconnect(request, work))
        except EstimateRejected as exc:
            raise HTTPException(422, str(exc)) from None
        except ProposalNotReady:
            raise HTTPException(409, NOT_READY) from None
        except RunNotFound:
            raise HTTPException(409, NO_RUN) from None
