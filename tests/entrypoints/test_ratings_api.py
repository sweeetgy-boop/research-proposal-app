"""한 줄 평가 REST (ADR 0131) — 가짜 모드 앱. 제목·답은 지어낸 것이다."""

from __future__ import annotations

import logging

import pytest

from rra.adapters.ratings import FileRatingStore
from rra.domain.models import ProposalRequest
from rra.domain.models.project import DOC_KIND_LABEL
from tests.entrypoints.test_api import AUTH
from tests.entrypoints.test_notifications_api import owner_key
from tests.entrypoints.test_projects_api import (
    client_for,
    feature_names,
    guest,
    make_app,
    make_settings,
    staff,
)

ASK, ANSWER, ADMIN = "/v1/ratings/ask", "/v1/ratings/answer", "/v1/admin/ratings"
# 내려받을 파일이 없어 묻지 않는 종류 — 새 문서 종류는 config/ratings.yaml kinds 나 여기에 적는다
NOT_ASKED = {"expected_outcomes", "budget_estimate", "self_check"}


@pytest.fixture
async def app(tmp_path):
    app = make_app(tmp_path)
    app.state.api_context.services["ratings"].store = FileRatingStore(tmp_path / "ratings")
    return app


async def new_doc(c, h, title="지어낸 보고서") -> dict:
    project = (await c.post("/v1/projects", headers=h, json={"title": title})).json()["project"]
    r = await c.post(
        f"/v1/projects/{project['id']}/docs", headers=h, json={"kind": "report", "title": title}
    )
    assert r.status_code == 201, r.text
    return {"source": "doc", "id": r.json()["doc"]["id"]}


def new_run(app, owner: str) -> dict:
    req = ProposalRequest(
        current_state="선로 배수 불량으로 노반 침하가 반복됨",
        root_cause="배수로 막힘",
        limitation="점검 주기가 길다",
        goal="배수 개선",
        title_hint="지어낸 제안서",
    )
    store = app.state.api_context.runs.store
    return {
        "source": "run",
        "id": store.create(owner, req, ["brief"], "2026-12-15T01:00:00Z").run_id,
    }


async def rows(c) -> dict:
    r = await c.get(ADMIN, headers=AUTH)
    assert r.status_code == 200, r.text
    return {row["kind"]: row for row in r.json()["rows"]}


def test_every_doc_kind_is_decided(tmp_path):
    from rra.config_loader import feature_config
    from rra.domain.models.rating import RatingsSettings

    kinds = set(feature_config(make_settings(tmp_path), "ratings", RatingsSettings).kinds)
    assert kinds | NOT_ASKED == set(DOC_KIND_LABEL) and not kinds & NOT_ASKED


async def test_asks_the_owner_once_per_document(app):
    async with client_for(app) as c:
        h = await staff(c)
        doc = await new_doc(c, h)
        got = (await c.post(ASK, headers=h, json=doc)).json()
        assert got["ask"] is True and got["question"] == "도움이 됐나요?"
        assert [x["label"] for x in got["choices"]] == ["예", "보통", "아니오"]
        assert got["kind_label"] == "보고서"
        assert (await c.post(ASK, headers=h, json=doc)).json() == {"ask": False}
        # 시간이 잘못되면 고쳐 다시 보낼 수 있다
        bad = await c.post(ANSWER, headers=h, json={**doc, "choice": "good", "hours": 0})
        assert bad.status_code == 422 and "비워 두어도" in bad.json()["detail"]
        for body in ({"choice": "good", "hours": 2}, {"choice": "poor"}, {"choice": None}):
            r = await c.post(ANSWER, headers=h, json={**doc, **body})
            assert (r.status_code, r.json()) == (200, {"ok": True})  # 응답으로도 갈리지 않는다
        # 다른 문서는 다시 묻는다
        assert (await c.post(ASK, headers=h, json=await new_doc(c, h))).json()["ask"] is True


async def test_proposals_and_guest_accounts(app):
    async with client_for(app) as c:
        h = await guest(c)
        run = new_run(app, await owner_key(app, c, h))
        got = (await c.post(ASK, headers=h, json=run)).json()
        assert got["ask"] is True and got["kind_label"] == "제안서"
        await c.post(ANSWER, headers=h, json={**run, "choice": "good"})
        totals = app.state.api_context.services["ratings"].store.totals()
        assert totals["proposal"].waiting.counts == {"good": 1}


async def test_other_people_and_admin_are_not_asked(tmp_path):
    from tests.entrypoints.test_shared_proposal_api import build
    from tests.entrypoints.test_shared_proposal_api import new_run as drafted_run

    app = build(tmp_path)  # 제안서 공유까지 켠 앱
    async with client_for(app) as mine, client_for(app) as other, client_for(app) as anon:
        h = await staff(mine)
        doc = await new_doc(mine, h)
        run = {"source": "run", "id": await drafted_run(mine, h)}
        h2 = await staff(other, "E2E-0002")
        # 공유받은 사람도 주인이 아니다 — 남의 문서와 같은 404
        for target in (doc, run):  # 작업 문서도 제안서도 공유한다
            body = {"doc_id": target["id"], "staff_no": "E2E-0002", "level": "comment"}
            shared = await mine.post("/v1/shares", headers=h, json=body)
            assert shared.status_code == 201, shared.text
            read = await other.get(f"/v1/shares/docs/{target['id']}", headers=h2)
            assert read.status_code == 200, read.text  # 읽을 수는 있다
        for target in (doc, run):
            for url in (ASK, ANSWER):
                assert (await other.post(url, headers=h2, json=target)).status_code == 404
                assert (await anon.post(url, json=target)).status_code in (401, 403)
            assert (await anon.post(ASK, headers=AUTH, json=target)).json() == {"ask": False}
            assert (await mine.post(ASK, headers=h, json=target)).json()["ask"] is True


async def test_missing_documents_are_404(app):
    async with client_for(app) as c:
        h = await staff(c)
        for target in (
            {"source": "doc", "id": "d-zzzzzzzzzzzz"},
            {"source": "run", "id": "20261215-010000-abcdef12"},
            {"source": "run", "id": "../x"},
        ):
            assert (await c.post(ASK, headers=h, json=target)).status_code in (400, 404, 422)


async def test_admin_sees_only_totals_by_kind(app):
    async with client_for(app) as c, client_for(app) as adm:
        h = await staff(c)
        for n in range(5):
            assert (await rows(adm))["report"]["counts"] is None  # 0~4건은 수를 내지 않는다
            doc = await new_doc(c, h)
            await c.post(ASK, headers=h, json=doc)
            await c.post(ANSWER, headers=h, json={**doc, "choice": "good", "hours": n + 1})
        row = (await rows(adm))["report"]
        assert row == {
            "kind": "report",
            "label": "보고서",
            "counts": {"good": 5, "fair": 0, "poor": 0},
            "total": 5,
            "average_hours": 3.0,
        }
        # 다른 계정의 여섯째 답 — 앞서 본 것과 견줘도 아무것도 바뀌지 않는다
        async with client_for(app) as other:
            h2 = await guest(other)
            doc = await new_doc(other, h2)
            await other.post(ASK, headers=h2, json=doc)
            await other.post(ANSWER, headers=h2, json={**doc, "choice": "poor", "hours": 77})
        assert (await rows(adm))["report"] == row
        body = (await adm.get(ADMIN, headers=AUTH)).json()
        assert body["few_label"] == "5건 미만"
        assert set(body) == {
            "question",
            "hours_label",
            "choices",
            "few_label",
            "update_note",
            "rows",
        }
        assert (await c.get(ADMIN)).status_code == 403


async def test_nothing_stored_or_logged_tells_who_answered(app, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    async with client_for(app) as c:
        h = await staff(c)
        owner = await owner_key(app, c, h)
        doc = await new_doc(c, h, "지어낸 비밀 제목")
        caplog.clear()
        await c.post(ASK, headers=h, json=doc)
        await c.post(ANSWER, headers=h, json={**doc, "choice": "poor", "hours": 77})
    stored = "".join(p.read_text() for p in (tmp_path / "ratings").iterdir())
    for secret in (owner, doc["id"], "지어낸 비밀 제목", "E2E"):
        assert secret not in stored
    assert doc["id"] not in caplog.text and "poor" not in caplog.text


async def test_unreadable_totals(app, tmp_path):
    (tmp_path / "ratings").mkdir()
    (tmp_path / "ratings" / "totals.json").write_text("{깨짐")
    async with client_for(app) as c:
        r = await c.get(ADMIN, headers=AUTH)
        assert r.status_code == 409 and r.json()["code"] == "ratings_unreadable"


async def test_switch_off_and_without_project_folder(tmp_path):
    app = make_app(tmp_path / "off", core_only=True)
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["ratings"] is False
        assert (await c.post(ASK, headers=h, json={"source": "run", "id": "x"})).status_code == 404
        assert (await c.get(ADMIN, headers=AUTH)).status_code == 404
    assert "ratings" in feature_names()
    app = make_app(tmp_path / "no-projects", projects_yaml="enabled: false\n")
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["ratings"] is True
        gone = {"source": "doc", "id": "d-zzzzzzzzzzzz"}
        assert (await c.post(ASK, headers=h, json=gone)).status_code == 404


def test_real_wiring_uses_the_data_folder_and_the_login_store(tmp_path):
    from types import SimpleNamespace

    from rra.compose_ext import ratings
    from rra.config_loader import feature_config, feature_data_dir

    settings = make_settings(tmp_path)
    parts = SimpleNamespace(
        settings=settings,
        fake=False,
        feature_config=lambda n, m: feature_config(settings, n, m),
        data_dir=lambda k: feature_data_dir(settings, k),
    )
    desk = ratings.build(parts)
    assert desk.store.root == tmp_path / "data" / "ratings"
    assert desk._keys.root == tmp_path / "data" / "ratings_key"
    assert desk._trial.is_test_owner("staff-aaaaaaaaaaaa") is False
