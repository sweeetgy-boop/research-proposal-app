"""올리기를 끊으면 차례 기다리기·읽기가 멈춘다 (ADR 0113 · 0038) — 타당성 검토서·문서 다듬기·보고서
(새 문서·다시 올리기) 네 경로. 가짜 모드 앱(build_api), 실제 포트는 열지 않는다.

끊김은 ASGI 요청을 직접 보내 흉내 낸다 — 본문을 다 보낸 뒤 `drop()` 하면 서버의 수신이
`http.disconnect` 를 받는다(서버가 실제로 보는 것과 같은 신호). 끊기지 않는 올리기는 여느 시험처럼
httpx 로 보낸다. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import pytest

from rra.adapters.parsing import proposal_hwpx, report_hwpx
from tests.entrypoints.test_projects_api import TODAY, client_for, make_settings, staff
from tests.entrypoints.test_reports_api import again, outline_file, project
from tests.entrypoints.test_reports_api import upload as upload_report
from tests.fakes_feasibility import proposal_hwpx as fake_proposal
from tests.fakes_refine import refine_hwpx
from tests.fakes_reports import REPORT_VALUES

OCTET = {"content-type": "application/octet-stream"}
CANCELLED = "요청을 취소했습니다."
PATHS = ["feasibility", "refine", "report_new", "report_again"]
FEATURES = ("feasibility", "refine", "reports")
HOLD_LIMIT = 15.0  # 가짜 자식이 붙잡는 시간의 안전선 — 시험이 멈춰 서지 않게


def app_with(tmp_path, cap: str):
    """세 기능 모두 같은 상한 설정(`cap` — yaml 두 줄)을 쓴 앱."""
    settings = make_settings(tmp_path)
    for name in FEATURES:
        (settings.config_dir / f"{name}.yaml").write_text(f"enabled: true\n{cap}", encoding="utf-8")
    from rra.composition import build_api

    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


class HeldChild:
    """`run_parser` 자리에 끼운다(제안서·보고서 어댑터 둘 다). `hold()` 뒤에 들어온 읽기는
    `release` 가 켜질 때까지 붙잡았다가 실제 자식으로 읽는다."""

    def __init__(self, real):
        self.real = real
        self.release = asyncio.Event()
        self.release.set()
        self.inside = self.calls = self.cancelled = 0

    def hold(self) -> None:
        self.release.clear()
        self.calls = 0

    async def __call__(self, fd, fmt, limits):
        self.calls += 1
        self.inside += 1
        try:
            await asyncio.wait_for(self.release.wait(), HOLD_LIMIT)
            return await self.real(fd, fmt, limits)
        except asyncio.CancelledError:
            self.cancelled += 1  # 읽는 중에 작업이 취소됐다 (실제 자식이라면 여기서 죽는다)
            raise
        finally:
            self.inside -= 1

    async def until_inside(self, n: int) -> None:
        for _ in range(400):
            if self.inside >= n:
                return
            await asyncio.sleep(0.005)
        raise AssertionError(f"읽기 {n}개가 자식까지 오지 않았다 (지금 {self.inside})")


@pytest.fixture
def child(monkeypatch):
    held = HeldChild(proposal_hwpx.run_parser)
    monkeypatch.setattr(proposal_hwpx, "run_parser", held)
    monkeypatch.setattr(report_hwpx, "run_parser", held)
    return held


class RawUpload:
    """ASGI 요청 하나를 직접 보낸다. `drop()` — 브라우저가 연결을 끊었다."""

    def __init__(self, app, c, h, path: str, query: str, body: bytes):
        cookie = "; ".join(f"{k}={v}" for k, v in c.cookies.items())
        self.app, self.body = app, body
        self.gone = asyncio.Event()
        self.status: int | None = None
        self.chunks: list[bytes] = []
        self.scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": query.encode(),
            "root_path": "",
            "headers": [
                (b"host", b"t"),
                (b"content-type", b"application/octet-stream"),
                (b"content-length", str(len(body)).encode()),
                (b"cookie", cookie.encode()),
                (b"x-rra-csrf", h["X-RRA-CSRF"].encode()),
            ],
            "client": ("127.0.0.1", 50000),
            "server": ("t", 80),
        }
        self._sent = False

    def drop(self) -> None:
        self.gone.set()

    async def _receive(self) -> dict[str, Any]:
        if not self._sent:
            self._sent = True
            return {"type": "http.request", "body": self.body, "more_body": False}
        await self.gone.wait()  # 끊기기 전에는 더 올 것이 없다
        return {"type": "http.disconnect"}

    async def _send(self, message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            self.status = message["status"]
        elif message["type"] == "http.response.body":
            self.chunks.append(message.get("body", b""))

    async def __call__(self) -> tuple[int | None, dict[str, Any]]:
        await self.app(self.scope, self._receive, self._send)
        return self.status, json.loads(b"".join(self.chunks) or b"{}")


@dataclass
class Case:
    """경로 하나 — 끊을 올리기(raw), 같은 올리기를 끊지 않고(plain), 자리를 쥘 올리기(holder)."""

    path: str
    query: str
    body: bytes
    ok: int  # 끊기지 않았을 때의 응답 코드
    plain: Callable[[], Awaitable[Any]]
    holder: Callable[[], Awaitable[Any]]
    state: Callable[[], Awaitable[list[tuple[str, int]]]]  # [(문서, 버전)] — 만든·바꾼 것이 보인다
    makes_doc: bool = True  # False = 있는 문서의 값을 바꾼다(다시 올리기)


async def make_case(c, h, which: str) -> Case:
    if which in ("feasibility", "refine"):
        path = f"/v1/{which}/files"
        body = fake_proposal() if which == "feasibility" else refine_hwpx()

        async def send():
            return await c.post(path, headers={**h, **OCTET}, content=body)

        async def state():
            docs = (await c.get(f"/v1/{which}", headers=h)).json()["docs"]
            return sorted((d["doc_id"], d["version"]) for d in docs)

        return Case(path, "", body, 201, send, send, state)

    pid = await project(c, h)
    body = outline_file()

    async def new():
        return await upload_report(c, h, pid)

    async def state():
        links = (await c.get(f"/v1/projects/{pid}", headers=h)).json()["project"]["documents"]
        out = []
        for link in links:
            doc = (await c.get(f"/v1/docs/{link['doc_id']}", headers=h)).json()["doc"]
            out.append((doc["id"], doc["version"]))
        return sorted(out)

    if which == "report_new":
        query = f"project_id={pid}&phase=interim"
        return Case("/v1/reports/files", query, body, 201, new, new, state)
    made = await new()  # 다시 올릴 보고서 — 붙잡기 전에 만들어 둔다
    assert made.status_code == 201, made.text
    doc_id = made.json()["doc"]["id"]
    # 값이 다른 파일로 다시 올린다 (같은 값이면 새 버전이 생기지 않는다)
    body = outline_file({**REPORT_VALUES, "project_title": "다시 올린 지어낸 과제"})

    async def replace():
        return await again(c, h, doc_id, body, base_version=1)

    return Case(
        f"/v1/reports/{doc_id}/files", "base_version=1", body, 200, replace, new, state, False
    )


@pytest.mark.parametrize("which", PATHS)
async def test_dropped_while_waiting_leaves_the_queue_and_makes_nothing(
    tmp_path, child, which, caplog
):
    """① 차례를 기다리는 중 끊김 → 자리를 받지 않고 끝난다, 만든 것 없음, 뒤의 올리기는 정상."""
    app = app_with(tmp_path, "max_parallel: 1\nqueue_wait_sec: 20\n")
    async with client_for(app) as c:
        h = await staff(c)
        case = await make_case(c, h, which)
        before = await case.state()
        child.hold()
        first = asyncio.create_task(case.holder())  # 자리를 쥔다
        await child.until_inside(1)
        raw = RawUpload(app, c, h, case.path, case.query, case.body)
        dropped = asyncio.create_task(raw())
        await asyncio.sleep(0.2)
        assert not dropped.done() and child.calls == 1  # 줄에서 기다린다
        with caplog.at_level(logging.INFO, logger="rra.api.cancel"):
            raw.drop()
            status, body = await asyncio.wait_for(dropped, 5.0)  # 차례 상한(20초)까지 가지 않는다
        assert status == 499 and body["detail"] == CANCELLED and body["status"] == 499
        assert [r.getMessage() for r in caplog.records] == ["api.cancel.client_disconnected"]
        assert child.calls == 1 and child.inside == 1  # 끊긴 올리기는 자식을 띄우지 않았다
        assert await case.state() == before  # 아직 아무것도 만들거나 바꾸지 않았다
        behind = asyncio.create_task(case.plain())  # 뒤에 온 올리기
        await asyncio.sleep(0.1)
        child.release.set()
        assert (await first).status_code == 201
        assert (await behind).status_code == case.ok  # 끊긴 것 대신 차례를 받았다
        assert child.calls == 2  # 자리를 쥔 것 + 뒤에 온 것 — 끊긴 것은 끝내 읽히지 않았다
        after = await case.state()
        if case.makes_doc:
            assert len(after) == len(before) + 2
        else:  # 다시 올리기: 새 문서 하나(자리를 쥔 올리기) + 그 보고서가 한 번만 바뀌었다
            assert len(after) == len(before) + 1
            assert dict(after)[before[0][0]] == 2


@pytest.mark.parametrize("which", PATHS)
async def test_dropped_while_reading_stops_the_read_and_returns_the_slot(tmp_path, child, which):
    """② 읽는 중 끊김 → 읽기가 취소되고 자리 반납, 만든 것 없음. (자식이 실제로 죽는 것은
    `tests/adapters/test_proposal_read_cap.py` 가 실제 자식으로 본다.)"""
    app = app_with(tmp_path, "max_parallel: 1\nqueue_wait_sec: 0.05\n")
    async with client_for(app) as c:
        h = await staff(c)
        case = await make_case(c, h, which)
        before = await case.state()
        child.hold()
        raw = RawUpload(app, c, h, case.path, case.query, case.body)
        dropped = asyncio.create_task(raw())
        await child.until_inside(1)  # 자식까지 갔다
        raw.drop()
        status, body = await asyncio.wait_for(dropped, 5.0)
        assert status == 499 and body["detail"] == CANCELLED
        assert child.cancelled == 1 and child.inside == 0  # 읽기가 취소됐다
        assert await case.state() == before  # 문서 0건 · 값 그대로
        child.release.set()
        # 자리가 샜다면 기다림 상한 0.05초에 걸려 503 이다
        again_ok = await asyncio.wait_for(case.plain(), 10.0)
        assert again_ok.status_code == case.ok, again_ok.text
        assert len(await case.state()) == len(before) + (1 if case.makes_doc else 0)


@pytest.mark.parametrize("which", PATHS)
async def test_an_upload_that_stays_connected_is_answered_as_before(tmp_path, child, which):
    """③ 끊기지 않은 올리기는 종전 그대로 — 같은 방식으로 직접 보낸 요청도 끝까지 읽힌다."""
    app = app_with(tmp_path, "max_parallel: 2\nqueue_wait_sec: 20\n")
    async with client_for(app) as c:
        h = await staff(c)
        case = await make_case(c, h, which)
        before = await case.state()
        raw = RawUpload(app, c, h, case.path, case.query, case.body)
        status, body = await asyncio.wait_for(raw(), 20.0)
        assert status == case.ok, body
        assert body["doc"]  # 문서가 응답에 실려 온다
        after = await case.state()
        assert len(after) == len(before) + (1 if case.makes_doc else 0)
        assert child.cancelled == 0


@pytest.mark.parametrize("which", PATHS)
async def test_a_slow_read_is_not_cut_while_the_browser_waits(tmp_path, child, which):
    """끊지 않고 기다리면 오래 걸려도 끝까지 간다(끊김 확인 간격 0.5초를 넘겨 붙잡아 본다)."""
    app = app_with(tmp_path, "max_parallel: 1\nqueue_wait_sec: 20\n")
    async with client_for(app) as c:
        h = await staff(c)
        case = await make_case(c, h, which)
        child.hold()
        raw = RawUpload(app, c, h, case.path, case.query, case.body)
        waiting = asyncio.create_task(raw())
        await child.until_inside(1)
        await asyncio.sleep(1.2)  # 끊김 확인이 두 번은 지나간다
        assert not waiting.done()
        child.release.set()
        status, _body = await asyncio.wait_for(waiting, 20.0)
        assert status == case.ok and child.cancelled == 0


# ── 취소는 읽기 구간에만 걸린다 ─────────────────────────────
@pytest.mark.parametrize(
    ("module", "cls", "method"),
    [
        ("rra.application.usecases.feasibility_docs", "FeasibilityDesk", "upload"),
        ("rra.application.usecases.refine", "RefineDesk", "upload"),
        ("rra.application.usecases.report_upload", "ReportUploadDesk", "create"),
        ("rra.application.usecases.report_upload", "ReportUploadDesk", "replace"),
    ],
)
def test_upload_flows_wait_only_for_the_read(module, cls, method):
    """올리기 흐름에서 기다리는 지점(`await`)은 파일 읽기 하나뿐이다 — 그래야 끊김(취소)이 읽기에만
    걸리고, 읽은 뒤의 문서 만들기·값 바꾸기·원본 보관이 반쯤 된 채 멈추지 않는다. 여기에 기다리는
    지점을 더하면 그 구간을 취소에서 지켜야 한다(경로가 `cancel_on_disconnect` 로 감싸고 있다)."""
    import ast
    import importlib
    import inspect

    source = inspect.getsource(importlib.import_module(module))
    klass = next(
        n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ClassDef) and n.name == cls
    )
    func = next(n for n in klass.body if isinstance(n, ast.AsyncFunctionDef) and n.name == method)
    waits = [n for n in ast.walk(func) if isinstance(n, ast.Await | ast.AsyncWith | ast.AsyncFor)]
    assert len(waits) == 1 and isinstance(waits[0], ast.Await)
    assert ast.unparse(waits[0].value).startswith("self.read_hwpx(")
    # 읽기가 흐름의 첫 저장보다 앞이다 — 읽기 앞에는 저장소를 고치는 호출이 없다
    before_read = [
        ast.unparse(n.func)
        for n in ast.walk(func)
        if isinstance(n, ast.Call) and n.lineno < waits[0].lineno
    ]
    assert not [name for name in before_read if name.startswith("self.projects.")]
