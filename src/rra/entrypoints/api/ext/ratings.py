"""문서 한 줄 평가 REST (ADR 0131) — 서비스는 `RateDocument`. AI 를 부르지 않는다.

- `POST /v1/ratings/ask` `{source: run|doc, id}` → `{ask: false}` 또는 물음(문서마다 한 번뿐 —
  내주는 순간 물은 것으로 적힌다). 문서 주인만: 남의 것·공유받은 것·없는 것은 같은 404, 관리자에게는
  `{ask: false}`.
- `POST /v1/ratings/answer` `{source, id, choice, hours}` — `choice: null` 은 건너뛰기. 답했는지·
  건너뛰었는지·이미 받았는지와 관계없이 같은 응답 `{ok: true}`. 고를 수 없는 답·범위 밖 시간은 422.
- `GET /v1/admin/ratings` — 관리자 토큰만. 종류별 합계뿐(5건 단위로 갱신, 그 전에는
  수 없이 "5건 미만").

문서 번호는 주소가 아니라 본문으로 받는다 — 접근 로그에 어느 문서의 평가인지 남지 않는다.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports.rating_store import RatingStoreUnavailable
from rra.application.ports.run_store import RunNotFound
from rra.domain.models.project import DocKind, kind_label
from rra.domain.rules import ratings as rules

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져도 제안서에는 묻는다
PREFIXES = ("/v1/ratings", "/v1/admin/ratings")  # 꺼졌을 때 404 로 막는 주소

RUN_NOT_FOUND = "제안서를 찾을 수 없습니다."
UNREADABLE = "평가 합계를 읽을 수 없습니다. 서버의 평가 파일을 확인해 주십시오."


class RatingsAskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["run", "doc"]
    id: str = Field(min_length=1, max_length=64)


class RatingsAnswerIn(RatingsAskIn):
    choice: str | None = Field(default=None, max_length=40)
    hours: float | None = None


def register(app, ctx) -> None:
    desk = ctx.services["ratings"]
    base = f"{ctx.prefix}/ratings"

    async def own(request: Request, body: RatingsAskIn) -> tuple[str, str]:
        """(소유자 키, 문서 종류) — 남의 것·없는 것은 404."""
        ctx.require_login(request)
        if body.source == "doc":
            owner, doc = ctx.own_doc(request, body.id)
            return owner, doc.kind
        owner, run_id = await ctx.own_run(request, body.id)
        try:
            await ctx.runs.status(owner, run_id)
        except RunNotFound:
            raise HTTPException(404, RUN_NOT_FOUND) from None
        return owner, DocKind.PROPOSAL.value

    @app.post(f"{base}/ask")
    async def ask(request: Request, body: RatingsAskIn) -> dict[str, Any]:
        _, kind = await own(request, body)
        if not desk.ask(body.source, body.id, kind, is_admin=ctx.who(request).is_admin):
            return {"ask": False}
        cfg = desk.settings
        return {
            "ask": True,
            "kind_label": kind_label(kind),
            "question": cfg.question,
            "choices": [c.model_dump() for c in cfg.choices],
            "hours_label": cfg.hours_label,
            "max_hours": cfg.max_hours,
        }

    @app.post(f"{base}/answer")
    async def answer(request: Request, body: RatingsAnswerIn):
        owner, kind = await own(request, body)
        try:
            desk.answer(
                body.source,
                body.id,
                kind,
                owner=owner,
                is_admin=ctx.who(request).is_admin,
                choice=body.choice,
                hours=body.hours,
            )
        except rules.RatingRejected as exc:
            return ctx.problem(422, str(exc), code="rating_rejected")
        return {"ok": True}

    @app.get(f"{ctx.prefix}/admin/ratings")
    async def summary(request: Request):
        ctx.require_admin(request)
        try:
            rows = desk.summary()
        except RatingStoreUnavailable:
            return ctx.problem(409, UNREADABLE, code="ratings_unreadable")
        cfg = desk.settings
        return {
            "question": cfg.question,
            "hours_label": cfg.hours_label,
            "choices": [c.model_dump() for c in cfg.choices],
            "few_label": rules.few_label(cfg),
            "update_note": rules.update_note(cfg),
            "rows": [
                {
                    "kind": r.kind,
                    "label": r.label,
                    "counts": r.counts,
                    "total": r.total,
                    "average_hours": r.average_hours,
                }
                for r in rows
            ],
        }
