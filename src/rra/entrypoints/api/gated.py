"""정해진 사람만 부르는 주소 — 본문과 주소를 읽기 **전에** 거절한다.

처리 함수 안에서 거절하면 값이 틀린 요청에는 403 보다 422 가 먼저 나간다. 권한이 없는 사람은 무엇을
보내든 같은 거절을 받아야 한다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.routing import APIRoute


def gated(app: FastAPI, gate: Callable[[Request], object]) -> Callable[..., Callable]:
    """`only("PUT", path)` 로 주소를 단다. `gate` 가 예외를 내면 그 요청은 거기서 끝난다."""

    class Gated(APIRoute):
        gated = True  # 공유 점검이 이 주소는 거절되는지를 본다

        def get_route_handler(self) -> Callable[[Request], Any]:
            run = super().get_route_handler()

            async def handler(request: Request) -> Any:
                gate(request)
                return await run(request)

            return handler

    def only(method: str, path: str, *, status_code: int | None = None) -> Callable:
        def put(f: Callable) -> Callable:
            app.router.add_api_route(
                path, f, methods=[method], status_code=status_code, route_class_override=Gated
            )
            return f

        return put

    return only
