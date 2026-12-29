"""예시 과제 REST (ADR 0130) — 서비스는 `application/usecases/examples.ExampleShelf`. 읽기만.

- `GET /v1/examples` — 볼 수 있는 예시 묶음(제목·소개·문서 이름).
- `GET /v1/examples/{example_id}` — 묶음 하나의 문서 전부(화면이 그대로 그리는 모양).

로그인한 누구나(공용 계정 포함). 바꾸는 경로가 없고 AI·검색을 부르지 않는다.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException, Request

from rra.application.ports.example_library import ExampleMissing, ExampleUnreadable

logger = logging.getLogger("rra.api.examples")

NEEDS_PROJECTS = False
NOT_FOUND = "예시를 찾을 수 없습니다."
UNREADABLE = "예시를 불러오지 못했습니다. 관리자에게 알려 주십시오."


def _unreadable(exc: ExampleUnreadable) -> HTTPException:
    logger.warning("api.examples.unreadable reason=%s", exc)
    return HTTPException(503, UNREADABLE)


def register(app, ctx) -> None:
    svc = ctx.services["examples"]
    base = f"{ctx.prefix}/examples"

    @app.get(base)
    def list_examples(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        try:
            views = svc.list()
        except ExampleUnreadable as exc:
            raise _unreadable(exc) from None
        return {
            "examples": [
                v.model_dump(mode="json", include={"id", "mark", "title", "summary"})
                | {"documents": [{"kind": d.kind, "label": d.label} for d in v.documents]}
                for v in views
            ]
        }

    @app.get(f"{base}/{{example_id}}")
    def get_example(request: Request, example_id: str) -> dict[str, Any]:
        ctx.require_login(request)
        try:
            return svc.get(example_id).model_dump(mode="json")
        except ExampleMissing:
            raise HTTPException(404, NOT_FOUND) from None
        except ExampleUnreadable as exc:
            raise _unreadable(exc) from None
