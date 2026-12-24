"""제안서 "예상 연구비(안)" REST (ADR 0115) — 가짜 모드 앱(build_api). 실제 포트는 열지 않는다.

만들기(같은 제안서 두 번 → 같은 문서), 저장·충돌·계산, 본문 금액이 제안서 요청·별지 제2호 값·
마무리한 한글 파일의 소요예산 칸에 들어가는지, 넣지 못하는 상태의 안내, 권한(남의 것 404·공용
계정 자기 것·스위치 off 404), 공용 PUT 저장 규칙, 설정이 어긋나면 앱이 뜨지 않는 것.
자료·숫자는 모두 지어낸 것이다.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import zipfile

import pytest
import yaml

from rra.application.usecases.proposal_values import ProposalValues
from rra.domain.models.request import Budget
from rra.domain.rules import guest_cap
from rra.entrypoints.api.ext import budget as budget_routes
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
    ("GET", "/v1/budget/config"),
    ("POST", "/v1/budget"),
    ("GET", "/v1/budget/runs/{run_id}"),
    ("GET", "/v1/budget/{doc_id}"),
    ("PUT", "/v1/budget/{doc_id}"),
    ("PUT", "/v1/budget/{doc_id}/attach"),
    ("POST", "/v1/budget/{doc_id}/compute"),
    ("POST", "/v1/budget/{doc_id}/ai/suggest"),  # ADR 0119
    ("POST", "/v1/budget/{doc_id}/ai/reference"),  # ADR 0118 — test_budget_reference_api.py
}
ALL_NONE = ["internal", "external", "equipment", "activity", "commissioned", "indirect"]
# 손 계산: 내부 5,000×12×30% = 18,000 / 외부 3,000×12×50% = 18,000 / 장비 3×1,250 = 3,750 /
# 활동비 1,500 / 위탁 20,000 / 과학문화 1,800(상한 36,000×5% = 1,800)
# 실제 소요예산 = 18,000 + (3,750 + 1,500) + 20,000 + 1,800 = 45,050 · 총계 = 63,050
BUDGET = {
    "months": "12",
    "internal": [{"kind": "책임연구원", "name": "지어낸이름", "base": "5,000", "rate": "30"}],
    "external": [{"kind": "공동연구원", "base": "3,000", "rate": "50"}],
    "equipment": [{"item": "진동 센서", "unit": "개", "quantity": "3", "price": "1,250"}],
    "activity": {"domestic_travel": {"basis": "현장 조사 4회", "amount": "1,500"}},
    "commissioned": [{"task": "현장 시험", "type": "용역", "total": "20,000"}],
    "indirect": [{"item": "성과 홍보물", "basis": "소책자", "amount": "1,800"}],
}
NET, GROSS = 45_050, 63_050


def app_with(tmp_path, *, budget_yaml: str | None = None, change=None):
    settings = make_settings(tmp_path)
    path = settings.config_dir / "budget.yaml"
    if budget_yaml is not None:
        path.write_text(budget_yaml, encoding="utf-8")
    if change is not None:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        change(raw)
        path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    from rra.composition import build_api

    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def app(tmp_path):
    return app_with(tmp_path)


@pytest.fixture
async def client(app):
    async with client_for(app) as c:
        yield c


async def open_budget(c, h, rid) -> dict:
    r = await c.post("/v1/budget", headers=h, json={"run_id": rid})
    assert r.status_code in (200, 201), r.text
    return r.json()["budget"]


async def save(c, h, doc_id, version, **body):
    payload = {"base_version": version, "budget": BUDGET, "body_basis": "net", **body}
    return await c.put(f"/v1/budget/{doc_id}", headers=h, json=payload)


async def run_budget(c, h, rid) -> dict | None:
    r = await c.get(f"/v1/runs/{rid}/request", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["request"]["budget"]


def set_status(app, rid: str, status: str) -> None:
    runs = app.state.api_context.runs
    owner = runs.find_owner(rid)
    state = runs.store.load_state(owner, rid)
    state.status = status
    runs.store.save_state(state)


# ── 경로·분류·스위치 ─────────────────────────────────────
async def test_routes_and_post_classification(app, client):
    found = {
        (m, r.path)
        for r in app.routes
        for m in (getattr(r, "methods", None) or set())
        if getattr(r, "include_in_schema", False) and r.path.startswith("/v1/budget")
    }
    assert found == ROUTES
    # 제안(`ai/suggest`) 말고는 AI·검색을 부르지 않는다 — 공용 계정의 AI 호출로 세지 않는다
    for path in ("/v1/budget", "/v1/budget/d-abc/compute"):
        assert guest_cap.is_plain_post(path) and not guest_cap.is_ai_call("POST", path)
    for path in ("/v1/budget/d-abc", "/v1/budget/d-abc/attach"):
        assert not guest_cap.is_ai_call("PUT", path)
    assert (await client.get("/healthz")).json()["features"]["budget"] is True
    assert budget_routes.DOC_KINDS == ("budget_estimate",)
    assert budget_routes.CAPS == ("budget.estimate",)
    assert "budget.estimate" in app.state.api_context.known_caps


async def test_switch_off_is_404_and_shared_paths_refuse_the_kind(tmp_path):
    app = app_with(tmp_path, budget_yaml="enabled: false\n")
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["budget"] is False
        for method, path in ROUTES:
            url = path.replace("{doc_id}", "d-abc").replace("{run_id}", "r-x")
            r = await c.request(method, url, headers=h, json={})
            assert r.status_code == 404, path
        rid = await new_run(c, h)
        pid = (await c.get(f"/v1/runs/{rid}/project", headers=h)).json()["project"]["id"]
        r = await c.post(
            f"/v1/projects/{pid}/docs", headers=h, json={"kind": "budget_estimate", "title": "직접"}
        )
        assert r.status_code == 422


async def test_config_is_read_from_the_settings_file(client):
    assert (await client.get("/v1/budget/config")).status_code == 401
    h = await guest(client)  # 로그인한 누구나
    config = (await client.get("/v1/budget/config", headers=h)).json()["config"]
    assert [c["name"] for c in config["categories"]][0] == "내부인건비"
    assert config["categories"][0]["badge"] == "미지급"
    assert "제18조 제2항" in config["basis_line"] and "2026. 2. 25." in config["basis_line"]
    assert config["indirect_rate_percent"] == 5
    assert {c["input"] for c in config["categories"]} == set(ALL_NONE)


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (lambda r: r.update(indirect_rate_percent=7), "config/plans.yaml"),  # 계획서 상한과 다르다
        (lambda r: r["categories"][0].update(key="research_allowance"), "모르는 세목"),
        (lambda r: r["categories"][2].update(formula="labor"), "계산식 이름"),
    ],
)
async def test_app_does_not_start_when_the_config_disagrees(tmp_path, change, words):
    with pytest.raises(ValueError, match=words):
        app_with(tmp_path, change=change)


# ── 만들기 ───────────────────────────────────────────────
async def test_open_creates_one_document_per_proposal(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    r = await client.post("/v1/budget", headers=h, json={"run_id": rid})
    assert r.status_code == 201 and r.json()["created"] is True
    first = r.json()["budget"]
    assert first["name"] == "예상 연구비(안)" and first["run_id"] == rid
    assert first["title"].startswith("연구개발비 산출내역(안) — ")
    assert first["body_basis"] == "net" and first["attach"] is True and first["account"] == ""
    assert first["summary"]["net"]["text"] == "—" and first["summary"]["gross"]["text"] == "—"
    assert first["body"]["state"] == "unknown"  # 아직 낼 금액이 없다 — 제안서는 건드리지 않았다
    assert await run_budget(client, h, rid) is None
    again = await client.post("/v1/budget", headers=h, json={"run_id": rid})
    assert again.status_code == 200 and again.json()["created"] is False
    assert again.json()["budget"]["doc_id"] == first["doc_id"]
    # 제안서의 과제에 달리고 표식이 달렸다
    pid = (await client.get(f"/v1/runs/{rid}/project", headers=h)).json()["project"]["id"]
    assert first["project_id"] == pid
    project = (await client.get(f"/v1/projects/{pid}", headers=h)).json()["project"]
    rows = [d for d in project["documents"] if d["kind"] == "budget_estimate"]
    assert [(d["doc_id"], d["kind_label"]) for d in rows] == [
        (first["doc_id"], "연구개발비 산출내역(안)")
    ]
    ctx = app.state.api_context
    doc = ctx.projects.get_doc(ctx.runs.find_owner(rid), first["doc_id"])
    assert doc.meta == {"run_id": rid, "needs": ["budget.estimate"]}
    # 다른 제안서는 다른 문서
    other = await open_budget(client, h, await new_run(client, h))
    assert other["doc_id"] != first["doc_id"]


async def test_open_prefills_months_from_project_dates_and_keeps_a_hand_typed_amount(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    pid = (await client.get(f"/v1/runs/{rid}/project", headers=h)).json()["project"]["id"]
    r = await client.patch(
        f"/v1/projects/{pid}", headers=h, json={"started_on": "2027-03-01", "due_on": "2028-08-31"}
    )
    assert r.status_code == 200, r.text
    runs = app.state.api_context.runs
    owner = runs.find_owner(rid)
    req = runs.store.load_request(owner, rid)
    typed = Budget(account="연구개발비", amount_thousand_krw=30_000)  # ①에서 손으로 적은 값
    runs.store.save_request(owner, rid, req.model_copy(update={"budget": typed}))
    view = await open_budget(client, h, rid)
    assert view["input"]["months"] == "18" and view["result"]["months"] == 18
    assert view["account"] == "연구개발비"
    assert view["body_basis"] == "none" and view["body"]["state"] == "manual"  # 말없이 덮지 않는다
    assert "30,000천원" in view["body"]["message"]


async def test_open_works_before_a_draft_exists(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    set_status(app, rid, "running")
    r = await client.post("/v1/budget", headers=h, json={"run_id": rid})
    assert r.status_code == 201, r.text


# ── 계산·저장 ────────────────────────────────────────────
async def test_compute_does_not_save(client):
    h = await staff(client)
    view = await open_budget(client, h, await new_run(client, h))
    did = view["doc_id"]
    r = await client.post(f"/v1/budget/{did}/compute", headers=h, json={"budget": BUDGET})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["result"]["internal_amounts"] == [18_000]
    assert out["result"]["external_amounts"] == [18_000]
    assert out["result"]["equipment_amounts"] == [3_750]
    assert out["summary"]["net"]["amount"] == NET and out["summary"]["gross"]["amount"] == GROSS
    assert out["summary"]["indirect_cap"]["amount"] == 1_800
    assert out["summary"]["lines"][0]["note"] == "미지급"
    after = (await client.get(f"/v1/budget/{did}", headers=h)).json()["budget"]
    assert after["version"] == 1 and after["input"]["internal"] == []
    bad = await client.post(
        f"/v1/budget/{did}/compute", headers=h, json={"budget": {"research_allowance": []}}
    )
    assert bad.status_code == 422 and "확인해 주십시오" in bad.json()["detail"]


async def test_save_recomputes_blanks_names_and_checks_the_version(client):
    h = await staff(client)
    rid = await new_run(client, h)
    did = (await open_budget(client, h, rid))["doc_id"]
    r = await save(client, h, did, 1, account="연구개발비")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["saved"] is True and out["budget"]["version"] == 2
    assert out["budget"]["summary"]["net"]["amount"] == NET
    assert out["budget"]["input"]["internal"][0]["name"] == ""  # 성명은 받지 않는다
    assert "지어낸이름" not in r.text
    stored = (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
    assert "지어낸이름" not in json.dumps(stored, ensure_ascii=False)
    assert stored["content"]["budget_result"]["net_total"]["amount"] == NET
    # 옛 버전 번호로 저장하면 충돌
    stale = await save(client, h, did, 1)
    assert stale.status_code == 409 and "먼저 저장" in stale.json()["detail"]
    # 같은 내용이면 버전이 오르지 않는다
    same = await save(client, h, did, 2, account="연구개발비")
    assert same.status_code == 200 and same.json()["saved"] is False
    assert same.json()["budget"]["version"] == 2
    for body in (
        {"body_basis": "both"},
        {"budget": {"none": ["research_allowance"]}},
        {"account": "가" * 201},
    ):
        bad = await save(client, h, did, 2, **body)
        assert bad.status_code == 422, body
    assert (await client.get(f"/v1/budget/{did}", headers=h)).json()["budget"]["version"] == 2


async def test_blank_cells_stay_blank_after_saving(client):
    h = await staff(client)
    did = (await open_budget(client, h, await new_run(client, h)))["doc_id"]
    budget = {"equipment": [{"item": "센서", "quantity": "3"}], "none": ["external"]}
    r = await save(client, h, did, 1, budget=budget, body_basis="gross")
    assert r.status_code == 200, r.text
    view = r.json()["budget"]
    assert view["result"]["equipment_amounts"] == [None]
    assert view["input"]["equipment"][0]["amount"] == ""  # 0 으로 바뀌지 않는다
    assert view["summary"]["gross"]["amount"] is None and view["summary"]["gross"]["text"] == "—"
    assert r.json()["body_sync"]["applied"] is False
    assert "바꾸지 않았습니다" in r.json()["body_sync"]["message"]
    assert view["body"]["state"] == "unknown"


# ── 본문 "소요예산(추정액)" ──────────────────────────────
async def test_saved_amount_reaches_the_request_the_form_values_and_the_hwpx(app, client):
    h = AUTH  # 관리자 토큰 — 마무리까지
    r = await client.post(
        "/v1/runs",
        headers=h,
        json={
            "current_state": "선로 배수 불량으로 노반 침하가 반복됨",
            "root_cause": "배수로 막힘",
            "limitation": "점검 주기가 길다",
            "goal": "배수 개선",
            "title_hint": "선로 배수 개선 연구",
            "acknowledged": True,
        },
    )
    rid = r.json()["run_id"]
    for _ in range(3000):
        if (await client.get(f"/v1/runs/{rid}", headers=h)).json()["status"] == "drafted":
            break
        await asyncio.sleep(0.01)
    did = (await open_budget(client, h, rid))["doc_id"]
    r = await save(client, h, did, 1, account="연구개발비")
    assert r.status_code == 200, r.text
    assert r.json()["body_sync"] == {
        "applied": True,
        "changed": True,
        "message": f"본문 소요예산에 {NET:,}천원을 넣었습니다. 본문 예산과목을 넣었습니다.",
        "note": "",
    }
    assert r.json()["budget"]["body"]["state"] == "matched"
    # ① 제안서 요청
    assert await run_budget(client, h, rid) == {"account": "연구개발비", "amount_thousand_krw": NET}
    # ② 별지 제2호 값(타당성 검토·발표자료·연구계획서가 읽는 입구)
    ctx = app.state.api_context
    owner = ctx.runs.find_owner(rid)
    values = (await ProposalValues(ctx.runs, ctx.forms["bylaw_annex02"])(owner, rid)).values
    assert values["budget_amount"] == f"{NET:,}" and values["budget_account"] == "연구개발비"
    # 양식 칸만 바뀌었다 — 섹션을 다시 쓴 버전은 없다
    versions = await ctx.runs.versions(owner, rid)
    assert versions and all(v.origin != "regenerate" for v in versions)
    # ③ 마무리한 한글 파일의 소요예산 칸
    for _ in range(3000):
        r = await client.post(f"/v1/runs/{rid}/final-review", json={}, headers=h)
        if r.status_code != 409:
            break
        await asyncio.sleep(0.01)
    assert r.status_code == 202, r.text
    for _ in range(3000):
        if (await client.get(f"/v1/runs/{rid}", headers=h)).json()["status"] == "final_reviewed":
            break
        await asyncio.sleep(0.01)
    r = await client.post(
        f"/v1/runs/{rid}/finalize",
        json={"task_type": "applied", "utilization": ["software"]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    xml = zipfile.ZipFile(io.BytesIO(r.content)).read("Contents/section0.xml").decode("utf-8")
    text = "\n".join(re.findall(r"<hp:t>([^<]*)</hp:t>", xml))
    body, _, appendix = text.partition("별첨  연구개발비 산출내역(안)")
    assert f"{NET:,}" in body and "연구개발비" in body
    assert f"{GROSS:,}" not in body  # 고르지 않은 금액은 본문에 없다 — 별첨 총괄표에는 둘 다 있다
    assert f"{NET:,}" in appendix and f"{GROSS:,}" in appendix
    assert "지어낸이름" not in text

    # 마무리한 뒤 기준을 총계로 바꾸면 — 요청에는 들어가고, 한글 파일은 다시 마무리해야
    # 바뀐다고 알린다
    r = await save(client, h, did, 2, account="연구개발비", body_basis="gross")
    assert r.status_code == 200, r.text
    sync = r.json()["body_sync"]
    assert sync["applied"] is True and "[최종 마무리]를 다시" in sync["note"]
    assert f"{NET:,}천원에서 {GROSS:,}천원으로 바꿨습니다" in sync["message"]
    assert (await run_budget(client, h, rid))["amount_thousand_krw"] == GROSS
    assert (await client.get(f"/v1/runs/{rid}", headers=h)).json()["status"] == "finalized"


async def test_body_basis_none_leaves_the_amount_and_only_fills_a_given_account(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    did = (await open_budget(client, h, rid))["doc_id"]
    r = await save(client, h, did, 1, body_basis="none")
    assert r.status_code == 200 and r.json()["body_sync"]["changed"] is False
    assert await run_budget(client, h, rid) is None  # 요청을 건드리지 않았다
    r = await save(client, h, did, 2, body_basis="none", account="연구개발비")
    assert r.json()["body_sync"]["changed"] is True
    assert await run_budget(client, h, rid) == {
        "account": "연구개발비",
        "amount_thousand_krw": None,
    }
    # 빈 예산과목으로 저장해도 제안서의 예산과목을 지우지 않는다
    r = await save(client, h, did, 3, body_basis="net", account="")
    assert r.status_code == 200, r.text
    assert await run_budget(client, h, rid) == {"account": "연구개발비", "amount_thousand_krw": NET}


async def test_the_amount_goes_in_whatever_the_proposal_state_is(app, client):
    """상태 표(ADR 0117) — 임시 편집·쓰다 멈춘 것·실패한 것·초안 전에도 들어간다. 제안서의
    작성 상태·버전·임시 편집은 그대로다."""
    h = await staff(client)
    rid = await new_run(client, h)
    did = (await open_budget(client, h, rid))["doc_id"]
    # 저장하지 않은 임시 편집이 있다
    draft = (await client.get(f"/v1/runs/{rid}/draft", headers=h)).json()
    section = next(s for s in draft["sections"] if s["sentences"])
    edited = [{"key": section["key"], "sentences": [{"text": "임시로 고친 문장입니다."}]}]
    r = await client.put(f"/v1/runs/{rid}/draft/working", headers=h, json={"sections": edited})
    assert r.status_code == 200 and r.json()["saved"] is True, r.text
    before = (await client.get(f"/v1/runs/{rid}", headers=h)).json()
    r = await save(client, h, did, 1)
    sync = r.json()["body_sync"]
    assert (sync["applied"], sync["changed"], sync["note"]) == (True, True, "")
    assert sync["message"] == f"본문 소요예산에 {NET:,}천원을 넣었습니다."
    assert r.json()["budget"]["body"]["state"] == "matched"
    assert (await run_budget(client, h, rid))["amount_thousand_krw"] == NET
    after = (await client.get(f"/v1/runs/{rid}", headers=h)).json()
    assert (after["status"], after["draft_version"]) == (before["status"], before["draft_version"])
    working = (await client.get(f"/v1/runs/{rid}/draft/working", headers=h)).json()
    assert "임시로 고친 문장입니다." in json.dumps(working, ensure_ascii=False)

    for status, version in (("running", 1), ("failed", 1), ("interrupted", 0)):
        other = await new_run(client, h)
        other_doc = (await open_budget(client, h, other))["doc_id"]
        runs = app.state.api_context.runs
        state = runs.store.load_state(runs.find_owner(other), other)
        state.status, state.draft_version = status, version
        runs.store.save_state(state)
        r = await save(client, h, other_doc, 1)
        assert r.json()["body_sync"]["applied"] is True, status
        assert (await run_budget(client, h, other))["amount_thousand_krw"] == NET, status


async def test_only_a_proposal_being_written_or_reviewed_refuses_the_amount(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    did = (await open_budget(client, h, rid))["doc_id"]
    runs = app.state.api_context.runs
    claim = runs.store.claim(runs.find_owner(rid), rid)  # 쓰기·검토가 잡는 것과 같은 락
    try:
        r = await save(client, h, did, 1)
    finally:
        claim.release()
    assert r.status_code == 200 and r.json()["saved"] is True  # 산출내역은 저장된다
    sync = r.json()["body_sync"]
    assert sync["applied"] is False and sync["changed"] is False
    assert sync["message"] == (
        "본문 금액은 아직 넣지 못했습니다 — 제안서를 쓰거나 검토하는 중입니다. 끝난 뒤 다시 저장해 "
        "주십시오."
    )
    assert await run_budget(client, h, rid) is None
    assert r.json()["budget"]["body"]["state"] == "differs"
    r = await save(client, h, did, 2)  # 끝난 뒤 다시 저장 — 내용이 같아 버전은 그대로
    assert r.json()["saved"] is False and r.json()["body_sync"]["applied"] is True
    assert (await run_budget(client, h, rid))["amount_thousand_krw"] == NET


async def test_opening_at_the_same_time_makes_one_document(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    out = await asyncio.gather(
        *(client.post("/v1/budget", headers=h, json={"run_id": rid}) for _ in range(5))
    )
    assert sorted(r.status_code for r in out) == [200, 200, 200, 200, 201]
    assert len({r.json()["budget"]["doc_id"] for r in out}) == 1
    pid = out[0].json()["budget"]["project_id"]
    project = (await client.get(f"/v1/projects/{pid}", headers=h)).json()["project"]
    assert [d["kind"] for d in project["documents"]].count("budget_estimate") == 1


async def test_get_tells_when_the_proposal_amount_was_edited_by_hand_afterwards(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    did = (await open_budget(client, h, rid))["doc_id"]
    assert (await save(client, h, did, 1)).json()["budget"]["body"]["state"] == "matched"
    runs = app.state.api_context.runs
    owner = runs.find_owner(rid)
    req = runs.store.load_request(owner, rid)
    by_hand = Budget(account="", amount_thousand_krw=40_000)  # ①에서 손으로 다시 고쳤다
    runs.store.save_request(owner, rid, req.model_copy(update={"budget": by_hand}))
    for url in (f"/v1/budget/{did}", f"/v1/budget/runs/{rid}"):
        body = (await client.get(url, headers=h)).json()["budget"]["body"]
        assert body["state"] == "differs"
        assert (
            "본문 금액이 산출내역과 다릅니다" in body["message"] and "40,000천원" in body["message"]
        )
        assert body["current"] == 40_000 and body["wanted"] == NET


async def test_run_summary_is_null_without_a_document(client):
    h = await staff(client)
    rid = await new_run(client, h)
    r = await client.get(f"/v1/budget/runs/{rid}", headers=h)
    assert r.status_code == 200 and r.json() == {"budget": None}
    did = (await open_budget(client, h, rid))["doc_id"]
    await save(client, h, did, 1)
    brief = (await client.get(f"/v1/budget/runs/{rid}", headers=h)).json()["budget"]
    assert brief["doc_id"] == did and brief["net"]["amount"] == NET
    assert brief["gross"]["amount"] == GROSS and brief["attach"] is True
    assert "input" not in brief  # 요약에는 표가 없다


# ── 권한 ─────────────────────────────────────────────────
async def test_only_the_owner_reaches_the_document(app):
    async with client_for(app) as a, client_for(app) as b, client_for(app) as g:
        ha = await staff(a, "E2E-0001")
        hb = await staff(b, "E2E-0002")
        hg = await guest(g)
        rid = await new_run(a, ha)
        did = (await open_budget(a, ha, rid))["doc_id"]
        for c, h in ((b, hb), (g, hg)):
            assert (await c.post("/v1/budget", headers=h, json={"run_id": rid})).status_code == 404
            assert (await c.get(f"/v1/budget/runs/{rid}", headers=h)).status_code == 404
            assert (await c.get(f"/v1/budget/{did}", headers=h)).status_code == 404
            assert (await save(c, h, did, 1)).status_code == 404
            r = await c.post(f"/v1/budget/{did}/compute", headers=h, json={"budget": {}})
            assert r.status_code == 404
        # 공용 계정도 자기 제안서의 산출내역은 쓴다
        own = await new_run(g, hg)
        mine = (await open_budget(g, hg, own))["doc_id"]
        r = await save(g, hg, mine, 1)
        assert r.status_code == 200 and r.json()["body_sync"]["applied"] is True
        assert (await a.get(f"/v1/budget/{mine}", headers=ha)).status_code == 404
        # 관리자는 소유자의 것으로 연다
        assert (await a.get(f"/v1/budget/{did}", headers=AUTH)).status_code == 200
        # 없는 것·다른 종류의 문서
        assert (await a.get("/v1/budget/d-000000000000", headers=ha)).status_code == 404
        assert (
            await a.post("/v1/budget", headers=ha, json={"run_id": "no-such"})
        ).status_code == 404
        pid = (await a.get(f"/v1/runs/{rid}/project", headers=ha)).json()["project"]["id"]
        other = await a.post(
            f"/v1/projects/{pid}/docs", headers=ha, json={"kind": "report", "title": "보고서"}
        )
        assert other.status_code == 201, other.text
        other_id = other.json()["doc"]["id"]
        assert (await a.get(f"/v1/budget/{other_id}", headers=ha)).status_code == 404
        assert (await save(a, ha, other_id, 1)).status_code == 404


async def test_writes_need_the_csrf_header(client):
    h = await staff(client)
    rid = await new_run(client, h)
    did = (await open_budget(client, h, rid))["doc_id"]
    assert (await client.post("/v1/budget", json={"run_id": rid})).status_code == 403
    r = await client.put(f"/v1/budget/{did}", json={"base_version": 1})
    assert r.status_code == 403


# ── 공용 문서 경로의 저장 규칙 ───────────────────────────
async def test_shared_doc_paths_go_through_the_same_rules(client):
    h = await staff(client)
    rid = await new_run(client, h)
    pid = (await client.get(f"/v1/runs/{rid}/project", headers=h)).json()["project"]["id"]
    made = await client.post(
        f"/v1/projects/{pid}/docs",
        headers=h,
        json={"kind": "budget_estimate", "title": "직접", "content": {"budget": BUDGET}},
    )
    assert made.status_code == 422 and "산출내역 쓰기" in made.json()["detail"]
    did = (await open_budget(client, h, rid))["doc_id"]
    forged = {
        "budget": BUDGET,
        "budget_result": {"net_total": {"key": "net_total", "title": "x", "amount": 1}},
        "body_basis": "gross",
        "account": "연구개발비",
    }
    r = await client.put(f"/v1/docs/{did}", headers=h, json={"base_version": 1, "content": forged})
    assert r.status_code == 200, r.text
    content = r.json()["doc"]["content"]
    assert content["budget_result"]["net_total"]["amount"] == NET  # 서버가 다시 계산했다
    assert content["budget"]["internal"][0]["name"] == "" and "지어낸이름" not in r.text
    assert content["body_basis"] == "gross"
    # 이 경로는 제안서를 건드리지 않는다 — 산출내역 화면이 "다르다"고 알린다
    assert await run_budget(client, h, rid) is None
    body = (await client.get(f"/v1/budget/{did}", headers=h)).json()["budget"]["body"]
    assert body["state"] == "differs" and body["wanted"] == GROSS
    for content in (
        {"budget": {"research_allowance": [{"amount": "1"}]}},
        {"budget": {"activity": {"overseas_travel": {"amount": "1"}}}},
        {"body_basis": "both"},
        {"attach": "yes"},
    ):
        r = await client.put(
            f"/v1/docs/{did}", headers=h, json={"base_version": 2, "content": content}
        )
        assert r.status_code == 422, content
    r = await client.get(f"/v1/docs/{did}/hwpx", headers=h)
    assert r.status_code == 409  # 서식이 없는 문서 — 별첨은 제안서 한글 파일에 붙는다(다른 PR)


# ── 공유받은 사람 ────────────────────────────────────────
async def test_shared_reader_sees_the_estimate_but_not_the_owners_proposal(app):
    """공유(ADR 0103)로 열린 산출내역 — 지금 버전의 표와 합계만. 주인의 제안서 번호·과제·본문 금액
    상태는 주지 않고, 고치기·계산 경로는 열리지 않는다."""
    from rra.adapters.fake.auth import FAKE_STAFF

    owner_no, other_no = FAKE_STAFF
    async with client_for(app) as a, client_for(app) as b:
        ha = await staff(a, owner_no)
        hb = await staff(b, other_no)
        rid = await new_run(a, ha)
        did = (await open_budget(a, ha, rid))["doc_id"]
        assert (await save(a, ha, did, 1, account="연구개발비")).status_code == 200
        r = await a.post(
            "/v1/shares", headers=ha, json={"doc_id": did, "staff_no": other_no, "level": "view"}
        )
        assert r.status_code == 201, r.text
        r = await b.get(f"/v1/budget/{did}", headers=hb)
        assert r.status_code == 200, r.text
        view = r.json()["budget"]
        assert view["shared"] is True and view["editable"] is False
        assert view["summary"]["net"]["amount"] == NET
        assert view["run_id"] is None and view["project_id"] is None and view["body"] is None
        assert view["body_basis"] == "" and view["account"] == ""
        assert rid not in r.text and "연구개발비" not in json.dumps(
            {k: v for k, v in view.items() if k not in ("title", "appendix_name")},
            ensure_ascii=False,
        )
        assert (await save(b, hb, did, 2)).status_code == 404
        r = await b.post(f"/v1/budget/{did}/compute", headers=hb, json={"budget": {}})
        assert r.status_code == 404
        assert (await b.get(f"/v1/budget/runs/{rid}", headers=hb)).status_code == 404
