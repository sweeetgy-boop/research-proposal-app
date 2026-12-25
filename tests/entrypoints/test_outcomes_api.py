"""예상 성과 추천 REST (ADR 0097) — 가짜 모드 앱(build_api). 실제 포트·외부 호출 없음.

경로·분류(`/ai/`), 로그인 필요, 스위치 off 404·features false, 남의 문서 404, 제안서에서 받기 →
고르기 → 연구계획서에 넣기(고른 것만, B2 저장 규칙을 지남, base_version 충돌 409), ② 입력에서 받기,
공용 경로 저장 규칙(만들기 422, 후보 바꾸기 → 유지), AI 실패 안내, 응답에 내부 번호 없음.
자료는 모두 가짜 모드의 지어낸 시드 문서다.
"""

from __future__ import annotations

import json
import re

import pytest

from rra.domain.rules import guest_cap
from rra.domain.rules.doc_refs import DOC_ID
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_settings,
    new_run,
    staff,
)

ROUTES = {
    ("POST", "/v1/outcomes/ai/suggest"),
    ("GET", "/v1/outcomes"),
    ("GET", "/v1/outcomes/{doc_id}"),
    ("PUT", "/v1/outcomes/{doc_id}/choices"),
    ("POST", "/v1/outcomes/{doc_id}/apply"),
    ("GET", "/v1/outcomes/{doc_id}/checks"),
    ("POST", "/v1/outcomes/{doc_id}/checks"),
    ("POST", "/v1/outcomes/{doc_id}/apply-proposal"),
    ("GET", "/v1/outcomes/projects/{project_id}/field"),
    ("PUT", "/v1/outcomes/projects/{project_id}/field"),
}
IDEA = {
    "current_state": "선로 배수로가 낙엽으로 자주 막힌다",
    "root_cause": "배수로 점검 주기가 길다",
    "limitation": "순회 점검으로만 막힘을 찾는다",
    "goal": "배수로 막힘을 영상으로 조기에 감지한다",
    "title_hint": "선로 배수 막힘 영상 감지",
}


def build(tmp_path, *, outcomes_yaml: str | None = None):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    if outcomes_yaml is not None:
        (settings.config_dir / "outcomes.yaml").write_text(outcomes_yaml, encoding="utf-8")
    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def app(tmp_path):
    return build(tmp_path)


@pytest.fixture
async def client(app):
    async with client_for(app) as c:
        yield c


def no_internal_ids(payload) -> None:
    text = json.dumps(payload, ensure_ascii=False)
    assert not DOC_ID.search(text), DOC_ID.search(text)
    assert not re.search(r"\bD\d{1,3}\b", text)  # 프롬프트 표식도 나가지 않는다


async def project_of(c, headers, rid) -> str:
    r = await c.get(f"/v1/runs/{rid}/project", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["project"]["id"]


async def suggest(c, headers, **body) -> dict:
    r = await c.post("/v1/outcomes/ai/suggest", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["outcomes"]


def candidates(view) -> list[dict]:
    return [c for b in view["branches"] for c in b["candidates"]]


# ── 경로·분류·스위치 ─────────────────────────────────────
async def test_routes_and_post_classification(app):
    found = {
        (m, r.path)
        for r in app.routes
        for m in (getattr(r, "methods", None) or set())
        if getattr(r, "include_in_schema", False) and r.path.startswith("/v1/outcomes")
    }
    assert found == ROUTES
    assert guest_cap.is_ai_call("POST", "/v1/outcomes/ai/suggest")
    assert guest_cap.is_plain_post("/v1/outcomes/d-abc/apply")  # 넣기는 AI 없음(규칙 문장)
    ctx = app.state.api_context
    assert "outcomes" not in ctx.daily_job_fns  # 예약·하루 일 없음
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["features"]["outcomes"] is True


async def test_login_required(client):
    assert (await client.get("/v1/outcomes")).status_code == 401
    r = await client.post("/v1/outcomes/ai/suggest", json={"idea": IDEA})
    assert r.status_code in (401, 403)


async def test_switch_off_is_404_and_shared_paths_refuse_the_kind(tmp_path):
    app = build(tmp_path, outcomes_yaml="enabled: false\n")
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["outcomes"] is False
        for method, path in ROUTES:
            r = await c.request(method, path.replace("{doc_id}", "d-abc"), headers=h, json={})
            assert r.status_code == 404, path
        rid = await new_run(c, h)
        pid = await project_of(c, h, rid)
        r = await c.post(
            f"/v1/projects/{pid}/docs",
            headers=h,
            json={"kind": "expected_outcomes", "title": "직접", "content": {"chosen": []}},
        )
        assert r.status_code == 422


# ── 전 과정: 제안서 → 고르기 → 연구계획서에 넣기 ──────────
async def test_run_suggest_choose_and_apply_into_plan(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    pid = await project_of(client, h, rid)
    view = await suggest(client, h, run_id=rid)
    assert view["name"] == "예상 성과(안)" and view["project_id"] == pid
    # 특허·논문이 앞에 그대로 있고 다른 종류가 뒤에 붙는다 (ADR 0122 — test_outcomes_kinds_api)
    assert [b["label"] for b in view["branches"]][:2] == ["특허", "논문"]
    searched = [c for b in view["branches"][:2] for c in b["candidates"]]
    rows = searched
    assert 1 <= len([r for r in rows if r["id"].startswith("patent")]) <= 5
    assert all(r["basis"] and r["basis"][0]["title"] for r in rows)
    assert any(r["similar"] and r["difference"] for r in rows)  # 비슷한 기존 건 + 차이점
    assert any(r["no_similar"] and r["difference"] == "확인된 유사 건 없음" for r in rows)
    assert view["dropped"] >= 2 and "같은 내용의 기존 건이 이미 있음" in view["dropped_notice"]
    assert view["ai"]["ok"] and view["source"]["label"] == "제안서"
    no_internal_ids(view)
    assert not re.search(r"점수|확률|%", json.dumps(view["branches"], ensure_ascii=False))

    # 목록·한 건
    listed = (await client.get(f"/v1/outcomes?project_id={pid}", headers=h)).json()["docs"]
    assert [d["doc_id"] for d in listed] == [view["doc_id"]]
    got = (await client.get(f"/v1/outcomes/{view['doc_id']}", headers=h)).json()["outcomes"]
    assert got["branches"] == view["branches"]

    # 둘 고르기
    picked = [rows[0]["id"], rows[-1]["id"]]
    r = await client.put(
        f"/v1/outcomes/{view['doc_id']}/choices",
        headers=h,
        json={"base_version": view["version"], "chosen": picked},
    )
    assert r.status_code == 200, r.text
    chosen_view = r.json()["outcomes"]
    assert chosen_view["chosen"] == picked
    r = await client.put(
        f"/v1/outcomes/{view['doc_id']}/choices",
        headers=h,
        json={"base_version": chosen_view["version"], "chosen": ["patent-9"]},
    )
    assert r.status_code == 422

    # 연구계획서 (B2) — 넣기 전에 서명 칸에 값을 몰래 심어 둔다(공용 경로를 거치지 않고)
    r = await client.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid})
    assert r.status_code == 201, r.text
    plan_id = r.json()["doc"]["doc_id"]
    ctx = app.state.api_context
    owner = ctx.projects.find_doc_owner(plan_id)
    plan = ctx.projects.get_doc(owner, plan_id)
    planted = {**plan.content, "values": {**plan.content["values"], "seal": "가짜 날인"}}
    plan = ctx.projects.save_doc(owner, plan_id, base_version=plan.version, content=planted).doc
    before = list(plan.content["values"].get("effect_technical") or [])

    # base_version 충돌
    r = await client.post(
        f"/v1/outcomes/{view['doc_id']}/apply",
        headers=h,
        json={"plan_doc_id": plan_id, "base_version": plan.version - 1},
    )
    assert r.status_code == 409
    r = await client.post(
        f"/v1/outcomes/{view['doc_id']}/apply",
        headers=h,
        json={"plan_doc_id": plan_id, "base_version": plan.version},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["added"] == 4 and out["plan"]["version"] == plan.version + 1
    assert out["outcomes"]["applied"][-1]["count"] == 2
    doc = (await client.get(f"/v1/docs/{plan_id}", headers=h)).json()["doc"]
    values = doc["content"]["values"]
    effect = values["effect_technical"]
    assert effect[: len(before)] == before
    added = effect[len(before) :]
    titles = {r["id"]: r["title"] for r in rows}
    assert len(added) == 2 and all(ln.startswith("예상 성과(안): ") for ln in added)
    assert all(any(titles[i] in ln for ln in added) for i in picked)
    unpicked = [titles[i] for i in titles if i not in picked]
    assert not any(t in " ".join(effect) for t in unpicked)
    assert sum(ln.startswith("예상 성과(안): ") for ln in values["dissemination"]) == 2
    assert values["seal"] == ""  # B2 저장 규칙(서명 칸 빈칸)을 지났다
    # 다시 넣어도 같은 줄은 한 번
    r = await client.post(
        f"/v1/outcomes/{view['doc_id']}/apply",
        headers=h,
        json={"plan_doc_id": plan_id, "base_version": doc["version"]},
    )
    assert r.status_code == 200 and r.json()["added"] == 0

    # 연구계획서에서 다시 받기 — 넣은 줄은 근거가 되지 않는다
    again = await suggest(client, h, plan_doc_id=plan_id)
    assert again["source"]["label"] == "연구계획서" and again["project_id"] == pid


async def test_others_cannot_see_or_touch(app, tmp_path):
    async with client_for(app) as a, client_for(app) as b:
        ha = await staff(a, "E2E-0001")
        hb = await staff(b, "E2E-0002")
        view = await suggest(a, ha, idea=IDEA)
        did = view["doc_id"]
        assert (await b.get(f"/v1/outcomes/{did}", headers=hb)).status_code == 404
        r = await b.put(
            f"/v1/outcomes/{did}/choices", headers=hb, json={"base_version": 1, "chosen": []}
        )
        assert r.status_code == 404
        r = await b.post(
            f"/v1/outcomes/{did}/apply", headers=hb, json={"plan_doc_id": did, "base_version": 1}
        )
        assert r.status_code == 404
        assert (await b.get("/v1/outcomes", headers=hb)).json()["docs"] == []
        # 남의 제안서로 받기 404
        rid = await new_run(a, ha)
        r = await b.post("/v1/outcomes/ai/suggest", headers=hb, json={"run_id": rid})
        assert r.status_code == 404
        # 연구계획서가 아닌 문서에 넣기 404
        r = await a.post(
            f"/v1/outcomes/{did}/apply", headers=ha, json={"plan_doc_id": did, "base_version": 1}
        )
        assert r.status_code == 404


async def test_idea_input_and_validation(client):
    h = await guest(client)
    view = await suggest(client, h, idea=IDEA)
    assert view["source"]["label"] == "유사과제 확인 단계의 입력" and view["project_id"] is None
    assert "궤도 상태 자동 감지 연구 (가짜)" not in json.dumps(view, ensure_ascii=False)
    r = await client.post(
        "/v1/outcomes/ai/suggest", headers=h, json={"idea": {**IDEA, "goal": " "}}
    )
    assert r.status_code == 422
    r = await client.post(
        "/v1/outcomes/ai/suggest", headers=h, json={"idea": IDEA, "run_id": "r-x"}
    )
    assert r.status_code == 422


async def test_ai_failure_shows_reason_not_empty_success(client):
    h = await staff(client)
    view = await suggest(client, h, idea={**IDEA, "goal": "AI 실패 시험"})
    assert (
        view["ai"]["ok"] is False
        and "AI가 예상 성과(안)를 만들지 못했습니다" in view["ai"]["notice"]
    )
    assert candidates(view) == [] and all(b["notice"] is None for b in view["branches"])


# ── 공용 경로 저장 규칙 ──────────────────────────────────
async def test_shared_paths_create_refused_and_put_keeps_candidates(client):
    h = await staff(client)
    rid = await new_run(client, h)
    pid = await project_of(client, h, rid)
    r = await client.post(
        f"/v1/projects/{pid}/docs",
        headers=h,
        json={"kind": "expected_outcomes", "title": "직접", "content": {"chosen": []}},
    )
    assert r.status_code == 422 and "받기" in r.json()["detail"]
    view = await suggest(client, h, run_id=rid)
    doc = (await client.get(f"/v1/docs/{view['doc_id']}", headers=h)).json()["doc"]
    forged = {
        **doc["content"],
        "candidates": [{"id": "patent-1", "branch": "patent", "title": "지어낸 특허"}],
        "chosen": ["paper-1"],
    }
    r = await client.put(
        f"/v1/docs/{view['doc_id']}",
        headers=h,
        json={"base_version": doc["version"], "content": forged},
    )
    assert r.status_code == 200, r.text
    after = (await client.get(f"/v1/outcomes/{view['doc_id']}", headers=h)).json()["outcomes"]
    assert candidates(after)[0]["title"] == candidates(view)[0]["title"]
    assert "지어낸 특허" not in json.dumps(after, ensure_ascii=False)
    assert after["chosen"] == ["paper-1"]
    r = await client.put(
        f"/v1/docs/{view['doc_id']}",
        headers=h,
        json={"base_version": after["version"], "content": {"chosen": ["made-up"]}},
    )
    assert r.status_code == 422


async def test_admin_cannot_put_one_owners_outcomes_into_anothers_plan(app):
    """관리자는 소유자를 찾아 열 수 있지만, 예상 성과와 연구계획서의 주인이 다르면
    넣지 않는다(422)."""
    async with client_for(app) as a, client_for(app) as b, client_for(app) as admin:
        ha = await staff(a, "E2E-0001")
        hb = await staff(b, "E2E-0002")
        rid_a = await new_run(a, ha)
        view = await suggest(a, ha, run_id=rid_a)
        first = candidates(view)[0]["id"]
        r = await a.put(
            f"/v1/outcomes/{view['doc_id']}/choices",
            headers=ha,
            json={"base_version": view["version"], "chosen": [first]},
        )
        assert r.status_code == 200, r.text
        rid_b = await new_run(b, hb)
        r = await b.post("/v1/plans/ai/from-proposal", headers=hb, json={"run_id": rid_b})
        assert r.status_code == 201, r.text
        plan_b = r.json()["doc"]
        r = await admin.post(
            f"/v1/outcomes/{view['doc_id']}/apply",
            headers=AUTH,
            json={"plan_doc_id": plan_b["doc_id"], "base_version": plan_b["version"]},
        )
        assert r.status_code == 422 and "주인이 다릅니다" in r.json()["detail"]
        after = (await b.get(f"/v1/docs/{plan_b['doc_id']}", headers=hb)).json()["doc"]
        assert after["version"] == plan_b["version"]
        assert not any(
            ln.startswith("예상 성과(안)")
            for ln in after["content"]["values"].get("effect_technical") or []
        )
        # 같은 주인의 계획서에는 관리자도 넣을 수 있다
        r = await a.post("/v1/plans/ai/from-proposal", headers=ha, json={"run_id": rid_a})
        plan_a = r.json()["doc"]
        r = await admin.post(
            f"/v1/outcomes/{view['doc_id']}/apply",
            headers=AUTH,
            json={"plan_doc_id": plan_a["doc_id"], "base_version": plan_a["version"]},
        )
        assert r.status_code == 200, r.text
        assert r.json()["added"] == 2
