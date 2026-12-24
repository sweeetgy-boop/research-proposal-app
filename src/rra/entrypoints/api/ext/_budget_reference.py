"""예상 연구비(안) — 유사과제 연구비 참고 경로 (ADR 0118). `ext/budget.py` 가 한 줄로 부른다
(밑줄 모듈이라 기능으로 세지 않는다).

- POST /v1/budget/{doc_id}/ai/reference   유사과제를 다시 확인해 연구비를 찾는다(본문 없음).
  `{budget, based_on, found, message}` — 찾지 못하면 200 + found=false + 까닭이고 앞서 찾은 결과가
  남는다. `based_on` = 결과를 얹은 문서 버전(화면이 그 사이 다른 저장이 있었는지 안다).

유사과제 엔진이 AI 판정을 부를 수 있어 경로에 `ai` 구간이 있다(공용 계정 상한에 센다). 브라우저가
끊으면 멈추고 저장하지 않는다. 저장된 결과는 `GET /v1/budget/{doc_id}` 의 `reference` 로 나간다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import HTTPException, Request

from rra.application.ports.run_store import DocNotFound, ProjectNotFound
from rra.application.services.project_manager import DocConflict, DocRejected
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import DOC_NOT_FOUND


def register(
    app: Any,
    ctx: Any,
    finder: Any,  # ReferenceFinder
    own: Callable[[Request, str], tuple[str, Any]],
    show: Callable[[Any, dict[str, Any] | None], dict[str, Any]],
) -> None:
    @app.post(f"{ctx.prefix}/budget/{{doc_id}}/ai/reference")
    async def reference_route(request: Request, doc_id: str) -> dict[str, Any]:
        ctx.require_login(request)
        owner, doc = own(request, doc_id)
        try:
            found = await cancel_on_disconnect(request, finder.find(owner, doc))
        except (DocNotFound, ProjectNotFound):  # 찾는 동안 지웠다
            raise HTTPException(404, DOC_NOT_FOUND) from None
        except DocConflict as exc:
            raise HTTPException(409, str(exc)) from None
        except DocRejected as exc:
            raise HTTPException(422, str(exc)) from None
        return {
            "budget": show(found.doc, await finder.desk.body_state(owner, found.doc)),
            "based_on": found.based_on,
            "found": found.ok,
            "message": found.message,
        }
