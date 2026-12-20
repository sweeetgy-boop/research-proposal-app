"""사용 실적 REST (ADR 0101) — 가짜 모드 build_api. 제안서·문서는 가짜 모드 저장소에 직접 넣는다
(생성·AI 호출 없음). 제목·본문·사번은 지어낸 것이다."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

import pytest

from rra.domain.models import ProposalRequest
from rra.domain.models.project import WorkDoc
from tests.entrypoints.test_api import AUTH
from tests.entrypoints.test_feedback_api import BODY as FEEDBACK_BODY
from tests.entrypoints.test_feedback_api import Clock
from tests.entrypoints.test_notifications_api import SMTP_ENV, owner_key
from tests.entrypoints.test_projects_api import (
    TODAY,
    client_for,
    guest,
    make_app,
    make_settings,
    staff,
)

URL = "/v1/admin/usage"
TITLE = "지어낸 제목 — 사용 실적 응답에 나오면 안 된다"
BODY_TEXT = "지어낸 본문 한 줄"


@pytest.fixture(autouse=True)
def no_mail_env(monkeypatch):
    for name in SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(f"RRA_{name}", raising=False)


def _store(app):
    return app.state.api_context.services["usage"].store


def _seed(app, owner: str, *, guest_owner: str | None = None) -> None:
    """2026-12-14~19(한국 날짜) 사이의 지어낸 제안서 2·문서 2."""
    store = _store(app)
    req = ProposalRequest(
        current_state="선로 배수 불량으로 노반 침하가 반복됨",
        root_cause="배수로 막힘",
        limitation="점검 주기가 길다",
        goal="배수 개선",
        title_hint=TITLE,
    )
    state = store.create(owner, req, ["brief"], "2026-12-15T01:00:00+00:00")
    store.save_state(state.model_copy(update={"finalized_at": "2026-12-16T01:00:00+00:00"}))
    store.create(owner, req, ["brief"], "2026-12-17T01:00:00+00:00")
    for n, (user, kind) in enumerate(
        [(owner, "research_plan"), (guest_owner or owner, "feasibility_review")], start=1
    ):
        store.save_doc(
            WorkDoc(
                id=f"d-{n:012d}",
                user=user,
                kind=kind,
                title=TITLE,
                content={"text": BODY_TEXT},
                created_at="2026-12-18T01:00:00+00:00",
                updated_at="2026-12-18T01:00:00+00:00",
            )
        )


def _fixed_feedback_clock(app) -> Clock:
    clock = Clock()
    clock.now = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
    app.state.api_context.services["feedback"].clock = clock
    return clock


async def test_admin_only(tmp_path):
    app = make_app(tmp_path)
    async with client_for(app) as s, client_for(app) as g, client_for(app) as nobody:
        hs, hg = await staff(s), await guest(g)
        assert (await nobody.get(URL)).status_code == 401
        for client, headers in ((s, hs), (g, hg)):
            r = await client.get(URL, headers=headers)
            assert r.status_code == 403 and "관리자" in r.json()["detail"]
        assert (await nobody.get(URL, headers=AUTH)).status_code == 200


async def test_counts_and_no_owner_key_or_title_in_response(tmp_path):
    app = make_app(tmp_path)
    clock = _fixed_feedback_clock(app)
    async with client_for(app) as s, client_for(app) as g:
        hs, hg = await staff(s), await guest(g)
        me = await owner_key(app, s, hs)
        them = await owner_key(app, g, hg)
        _seed(app, me, guest_owner=them)
        assert (await s.post("/v1/feedback", headers=hs, json=FEEDBACK_BODY)).status_code == 201
        clock.tick(30)
        idea = {**FEEDBACK_BODY, "kind": "idea"}
        assert (await s.post("/v1/feedback", headers=hs, json=idea)).status_code == 201

        r = await s.get(f"{URL}?since=2026-12-14&until=2026-12-19&group=day", headers=AUTH)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["period"] == {
            "since": "2026-12-14",
            "until": "2026-12-19",
            "group": "day",
            "days": 6,
        }
        assert body["users"] == {"total": 2, "staff": 1, "guest": 1, "admin": 0}
        assert body["proposals"] == {"created": 2, "finalized": 1}
        docs = {d["kind"]: d["count"] for d in body["documents"]}
        assert docs["proposal"] == 2 and docs["research_plan"] == 1
        assert docs["feasibility_review"] == 1
        feats = {f["feature"]: f["count"] for f in body["features"]}
        assert feats["proposal"] == 2 and feats["finalize"] == 1
        switches = (await s.get("/healthz")).json()["features"]
        assert switches["feasibility"] is True and feats["feasibility"] == 1
        # 기능이 꺼져 있거나 아직 없으면 0 이 아니라 빈칸 — 문서 종류별 칸은 그대로 센다
        assert feats["plans"] == (1 if switches.get("plans") else None)
        assert feats["similar"] is None  # 가짜 모드는 선택 기록 파일을 읽지 않는다
        assert body["feedback"] == {"bug": 1, "idea": 1}
        assert [row["start"] for row in body["series"]][:2] == ["2026-12-14", "2026-12-15"]
        assert sum(row["proposals"] for row in body["series"]) == 2
        assert body["include_test"] is False and body["work_docs"] is True
        # 응답 어디에도 소유자 키·가명·제목·본문·사번이 없다
        for secret in (
            me,
            them,
            me.split("-", 1)[1],
            TITLE,
            BODY_TEXT,
            "E2E-0001",
            "소유자 확인용",
        ):
            assert secret not in r.text, secret


async def test_default_period_is_last_30_days_to_today(tmp_path):
    app = make_app(tmp_path)
    async with client_for(app) as c:
        body = (await c.get(URL, headers=AUTH)).json()
        assert body["period"]["until"] == TODAY.isoformat() and body["period"]["days"] == 30
        assert body["period"]["group"] == "day" and len(body["series"]) == 30
        week = (await c.get(f"{URL}?group=month", headers=AUTH)).json()
        assert [row["start"] for row in week["series"]] == ["2026-11-20", "2026-12-01"]


@pytest.mark.parametrize(
    "query",
    [
        "since=2026-12-19&until=2026-12-01",  # 시작 > 끝
        "since=2025-01-01&until=2026-12-19",  # 366일 넘음
        "group=year",
        "since=어제",
        "until=2026-13-01",
        "since=2026-12",
        "include_test=maybe",
    ],
)
async def test_bad_period_is_422(tmp_path, query):
    app = make_app(tmp_path)
    async with client_for(app) as c:
        r = await c.get(f"{URL}?{query}", headers=AUTH)
        assert r.status_code == 422, query
        detail = r.json()["detail"]
        assert isinstance(detail, str) and re.search("[가-힣]", detail), detail  # 한국어 한 줄
        assert "usage_period" not in detail


async def test_include_test_switches_the_test_account(tmp_path):
    app = make_app(tmp_path)
    svc = app.state.api_context.services["usage"]
    async with client_for(app) as s:
        hs = await staff(s)
        me = await owner_key(app, s, hs)
        _seed(app, me)

        class OnlyMe:
            def is_test_owner(self, owner: str) -> bool:
                return owner == me

        svc.trial = OnlyMe()
        q = f"{URL}?since=2026-12-14&until=2026-12-19"
        hidden = (await s.get(q, headers=AUTH)).json()
        assert hidden["users"]["total"] == 0 and hidden["proposals"]["created"] == 0
        shown = (await s.get(f"{q}&include_test=true", headers=AUTH)).json()
        assert shown["include_test"] is True
        assert shown["users"]["staff"] == 1 and shown["proposals"]["created"] == 2


async def test_alive_without_project_folder_and_feedback_switch(tmp_path):
    settings = make_settings(tmp_path)
    (settings.config_dir / "projects.yaml").write_text("enabled: false\n", "utf-8")
    path = settings.config_dir / "feedback.yaml"
    path.write_text(path.read_text("utf-8").replace("enabled: true", "enabled: false", 1), "utf-8")
    from rra.composition import build_api

    app = build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)
    async with client_for(app) as c:
        features = (await c.get("/healthz")).json()["features"]
        assert features["usage"] is True and features["projects"] is False
        _seed(app, "staff-aaaaaaaaaaaa")
        body = (await c.get(f"{URL}?since=2026-12-14&until=2026-12-19", headers=AUTH)).json()
        assert body["work_docs"] is False and body["feedback"] is None
        docs = {d["kind"]: d["count"] for d in body["documents"]}
        assert docs["proposal"] == 2
        assert all(v is None for k, v in docs.items() if k != "proposal")
        assert all(row["documents"] is None for row in body["series"])


async def test_switch_off_is_404_and_feature_false(tmp_path):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    path = settings.config_dir / "usage.yaml"
    path.write_text(path.read_text("utf-8").replace("enabled: true", "enabled: false", 1), "utf-8")
    app = build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["features"]["usage"] is False
        assert (await c.get(URL, headers=AUTH)).status_code == 404
        assert (await c.get("/v1/admin/overview", headers=AUTH)).status_code == 200


def test_unknown_setting_key_stops_startup(tmp_path):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    (settings.config_dir / "usage.yaml").write_text("enabled: true\ntypo: 1\n", "utf-8")
    with pytest.raises(ValueError, match="모르는 키"):
        build_api(settings)


def test_usage_route_is_get_only(tmp_path):
    """새 POST 가 없다 — 공용 계정 상한 표(guest_cap)에 더할 것이 없다."""
    app = make_app(tmp_path)
    found = {
        (method, route.path)
        for route in app.routes
        if getattr(route, "path", "").startswith(URL)
        for method in getattr(route, "methods", ())
    }
    assert found == {("GET", URL)}
    assert TODAY == date(2026, 12, 19)  # 기본 기간 시험이 기대는 날


async def test_switched_off_feature_cell_is_blank(tmp_path):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    path = settings.config_dir / "deadlines.yaml"
    path.write_text(path.read_text("utf-8").replace("enabled: true", "enabled: false", 1), "utf-8")
    app = build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)
    async with client_for(app) as c:
        body = (await c.get(f"{URL}?since=2026-12-14&until=2026-12-19", headers=AUTH)).json()
        feats = {f["feature"]: f["count"] for f in body["features"]}
        assert feats["deadlines"] is None and feats["proposal"] == 0
