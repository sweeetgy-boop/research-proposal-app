"""연구계획서 이어 쓰기 + 평가 기준 자가 점검 REST (ADR 0095) — 가짜 모드 앱(build_api).
실제 포트는 열지 않는다. 로그인한 누구나(사번·공용 계정) 자기 것만, 남의 제안서·문서 404,
초안 전 409, 스위치 off, 공용 문서 경로의 저장 규칙(만들기 422, 서명 칸 빈칸, 계산 칸 다시 계산),
한글 파일(정리본 + 시험용 가짜 원본). 자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import pytest

from rra.domain.rules import guest_cap
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_settings,
    new_run,
    staff,
)
from tests.form_helpers import body_paragraphs, tables

ROUTES = {
    ("POST", "/v1/plans/ai/from-proposal"),
    ("POST", "/v1/plans/{doc_id}/budget"),
    ("POST", "/v1/plans/{doc_id}/ai/self-eval"),
    ("GET", "/v1/plans"),
}
BUDGET = {
    "months": "",
    "internal": [
        {"kind": "책임연구원", "base": "5,000", "rate": "50"},
        {"kind": "참여연구원", "base": "4321", "rate": "33.3"},
    ],
    "none": ["external", "commissioned"],
    "equipment": [{"item": "시험용 계측기", "amount": "5,000"}],
    "activity": {"domestic_travel": {"basis": "현장 조사", "amount": "1,500"}},
    "indirect": [{"item": "성과 홍보물", "amount": "2,400"}],
}


def eval_form() -> bytes:
    """평가서와 같은 짜임의 가짜 양식 — 머리 표(칸 이름 | 값) + 평가 표(머리 1행·자료 10행·
    아래 5행). 칸 이름은 등록 정보의 것이고 글은 지어낸 것이다."""
    from hwpx.document import HwpxDocument

    doc = HwpxDocument.new()
    doc.add_paragraph("[가짜 평가서]")
    head = doc.add_table(7, 2)
    for r, label in enumerate(
        ("과제명", "연구기간", "연구비", "수행부서", "연구책임자", "활용부서", "제안부서")
    ):
        head.set_cell_text(r, 0, label)
    table = doc.add_table(16, 6)
    for c, text in enumerate(("평가항목", "평가내용", "가", "나", "점수", "검토의견")):
        table.set_cell_text(0, c, text)
    for r in range(1, 11):
        table.set_cell_text(r, 0, f"예시 항목 {r}")
    for r, text in enumerate(("종합 판정", "점수", "판정", "보안등급", "위원"), start=11):
        table.set_cell_text(r, 0, text)
    return doc.to_bytes()


def app_with(tmp_path, *, plans_yaml: str | None = None, original: bool = False):
    settings = make_settings(tmp_path)
    if plans_yaml is not None:
        (settings.config_dir / "plans.yaml").write_text(plans_yaml, encoding="utf-8")
    if original:
        templates = settings.data_dir / "templates"
        templates.mkdir(parents=True, exist_ok=True)
        (templates / "standard_annex04_original.hwpx").write_bytes(eval_form())
    from rra.composition import build_api

    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def client(tmp_path):
    async with client_for(app_with(tmp_path)) as c:
        yield c


async def project_of(c, headers, rid) -> str:
    r = await c.get(f"/v1/runs/{rid}/project", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["project"]["id"]


async def make_plan(c, headers, *, dates=("2027-01-01", "2027-12-31")) -> tuple[str, dict]:
    rid = await new_run(c, headers)
    pid = await project_of(c, headers, rid)
    if dates:
        r = await c.patch(
            f"/v1/projects/{pid}",
            headers=headers,
            json={"started_on": dates[0], "due_on": dates[1]},
        )
        assert r.status_code == 200, r.text
    r = await c.post("/v1/plans/ai/from-proposal", headers=headers, json={"run_id": rid})
    assert r.status_code == 201, r.text
    return rid, r.json()


async def get_doc(c, headers, doc_id) -> dict:
    r = await c.get(f"/v1/docs/{doc_id}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["doc"]


# ── 경로·분류·스위치 ─────────────────────────────────────
async def test_routes_and_post_classification(tmp_path):
    app = app_with(tmp_path)
    found = {
        (m, r.path)
        for r in app.routes
        for m in (getattr(r, "methods", None) or set())
        if getattr(r, "include_in_schema", False) and r.path.startswith("/v1/plans")
    }
    assert found == ROUTES
    assert guest_cap.is_ai_call("POST", "/v1/plans/ai/from-proposal")
    assert guest_cap.is_ai_call("POST", "/v1/plans/d-abc/ai/self-eval")
    assert guest_cap.is_plain_post("/v1/plans/d-abc/budget")
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["features"]["plans"] is True


async def test_switch_off_is_404_and_shared_paths_refuse_the_kinds(tmp_path):
    app = app_with(tmp_path, plans_yaml="enabled: false\n")
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["plans"] is False
        for method, path in ROUTES:
            r = await c.request(method, path.replace("{doc_id}", "d-abc"), headers=h, json={})
            assert r.status_code == 404, path
        rid = await new_run(c, h)
        pid = await project_of(c, h, rid)
        for kind, form in (("research_plan", "bylaw_annex03"), ("plan_self_eval", None)):
            body = {"kind": kind, "title": "직접 만든 문서", **({"form_id": form} if form else {})}
            r = await c.post(f"/v1/projects/{pid}/docs", headers=h, json=body)
            assert r.status_code == 422, kind


# ── 이어 쓰기 ─────────────────────────────────────────────
async def test_from_proposal_fills_the_plan(client):
    h = await staff(client)
    _, out = await make_plan(client, h)
    assert out["doc"]["kind"] == "research_plan" and out["doc"]["project"] is not None
    assert out["doc"]["title"].startswith("연구계획서 — ")
    doc = await get_doc(client, h, out["doc"]["doc_id"])
    assert doc["form_id"] == "bylaw_annex03"
    v = doc["content"]["values"]
    assert v["project_title"] and not v["project_title"].endswith("연구")  # "연구 연구" 방지
    for key in ("submitter_affiliation", "submitter_name", "seal"):
        assert v[key] == ""
    assert v["overlap_status"] == []  # 서명하는 칸
    assert v["final_goal"]  # 제안서 연구목적에서 옮김
    # 연도별 목표 — 1행(한 해 과제), 정량 수치가 없으면 목표 칸은 빈칸 + 안내
    assert [r["year"] for r in v["yearly_goals"]] == ["1차년도"]
    plan = doc["content"]["plan"]
    for row, hint in zip(
        v["yearly_goals"], plan["goal_hints"] or [{}] * len(v["yearly_goals"]), strict=False
    ):
        assert ("goal" in row) != bool(hint.get("hint"))
    # 연구기간 2027-01-01 ~ 2027-12-31 → 12개월 기본값, 사람이 넣기 전 총괄표는 빈칸
    result = doc["content"]["budget_result"]
    assert result["months"] == 12 and result["months_source"] == "project"
    assert all(line["amount"] is None for line in result["lines"])
    assert all(not row for row in v["budget_total"])
    assert plan["overlap_status"] in ("checked", "failed")
    assert "서명" in " ".join(plan["notices"])
    # 6. 연구추진계획 — 연구기간: 과제 날짜에서 앱이 채운 칸
    assert v["period"] == "2027.01.01 ~ 2027.12.31" and plan["from_project"] == ["period"]


async def test_app_filled_mark_is_dropped_once_the_period_differs(client):
    """사람이 연구기간을 고치면(또는 과제 날짜가 바뀌면) '앱이 채운 칸' 표시를 지운다. 표시는
    사람이 되살릴 수 없다(plan 은 지금 값)."""
    h = await staff(client)
    _, out = await make_plan(client, h)
    doc = await get_doc(client, h, out["doc"]["doc_id"])

    async def put(doc, values=None, plan=None):
        content = {**doc["content"], "values": {**doc["content"]["values"], **(values or {})}}
        if plan is not None:
            content["plan"] = plan
        r = await client.put(
            f"/v1/docs/{doc['id']}",
            headers=h,
            json={"base_version": doc["version"], "content": content},
        )
        assert r.status_code == 200, r.text
        return r.json()["doc"]

    same = await put(doc, {"importance_other": ["사람이 고친 문장"]})  # 연구기간은 그대로
    assert same["content"]["plan"]["from_project"] == ["period"]
    edited = await put(same, {"period": "2027.03.01 ~ 2027.12.31"})
    assert edited["content"]["values"]["period"] == "2027.03.01 ~ 2027.12.31"
    assert edited["content"]["plan"]["from_project"] == []
    forged = await put(
        edited,
        {"period": "2027.01.01 ~ 2027.12.31"},
        plan={**edited["content"]["plan"], "from_project": ["period"]},
    )
    assert forged["content"]["plan"]["from_project"] == []  # 되살리지 못한다

    # 과제 날짜가 바뀌어 칸 값과 다르게 되면 다음 저장 때 표시가 없어진다
    _, out2 = await make_plan(client, h)
    doc2 = await get_doc(client, h, out2["doc"]["doc_id"])
    assert doc2["content"]["plan"]["from_project"] == ["period"]
    pid = doc2["project_id"] if "project_id" in doc2 else doc2["project"]["id"]
    r = await client.patch(f"/v1/projects/{pid}", headers=h, json={"due_on": "2028-06-30"})
    assert r.status_code == 200, r.text
    later = await put(doc2, {"importance_other": ["사람이 고친 문장"]})
    assert later["content"]["plan"]["from_project"] == []


async def test_period_is_blank_without_dates_and_a_human_edit_is_kept(client):
    h = await staff(client)
    _, out = await make_plan(client, h, dates=None)
    doc = await get_doc(client, h, out["doc"]["doc_id"])
    assert doc["content"]["values"]["period"] == ""
    assert doc["content"]["plan"]["from_project"] == []
    values = {**doc["content"]["values"], "period": "2027.03.01 ~ 2027.12.31"}
    body = {"base_version": doc["version"], "content": {**doc["content"], "values": values}}
    r = await client.put(f"/v1/docs/{doc['id']}", headers=h, json=body)
    assert r.status_code == 200, r.text
    assert r.json()["doc"]["content"]["values"]["period"] == "2027.03.01 ~ 2027.12.31"


async def test_guest_can_continue_their_own_proposal(client):
    h = await guest(client)
    _, out = await make_plan(client, h, dates=None)
    assert out["doc"]["kind"] == "research_plan"
    r = await client.get("/v1/plans", headers=h)
    assert [d["doc_id"] for d in r.json()["docs"]] == [out["doc"]["doc_id"]]


async def test_other_peoples_proposals_projects_and_docs_are_404(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, "E2E-0001"), await staff(b, "E2E-0002")
        rid, out = await make_plan(a, ha)
        doc_id = out["doc"]["doc_id"]
        pid = out["doc"]["project"]["id"]
        r = await b.post("/v1/plans/ai/from-proposal", headers=hb, json={"run_id": rid})
        assert r.status_code == 404
        own = await new_run(b, hb)
        r = await b.post(
            "/v1/plans/ai/from-proposal", headers=hb, json={"run_id": own, "project_id": pid}
        )
        assert r.status_code == 404
        r = await b.post(f"/v1/plans/{doc_id}/budget", headers=hb, json={"budget": BUDGET})
        assert r.status_code == 404
        assert (await b.post(f"/v1/plans/{doc_id}/ai/self-eval", headers=hb)).status_code == 404
        assert (await b.get(f"/v1/docs/{doc_id}", headers=hb)).status_code == 404
        assert (await b.get("/v1/plans", headers=hb)).json()["docs"] == []
        r = await a.post("/v1/plans/ai/from-proposal", headers=AUTH, json={"run_id": rid})
        assert r.status_code == 201  # 관리자는 소유자를 찾아 연다


async def test_proposal_without_a_draft_is_409(tmp_path):
    from rra.application.usecases.proposal_values import ProposalNotReady

    app = app_with(tmp_path)

    class NotReady:
        async def __call__(self, user, run_id):
            raise ProposalNotReady(run_id)

        async def request(self, user, run_id):
            raise ProposalNotReady(run_id)

    async with client_for(app) as c:
        h = await staff(c)
        rid = await new_run(c, h)
        app.state.api_context.services["plans"].proposal_values = NotReady()
        r = await c.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid})
        assert r.status_code == 409 and "초안" in r.json()["detail"]
        r = await c.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": "nope"})
        assert r.status_code == 404


# ── 연구개발비 ────────────────────────────────────────────
async def test_budget_is_computed_and_warns_over_five_percent(client):
    h = await staff(client)
    _, out = await make_plan(client, h)
    doc_id = out["doc"]["doc_id"]
    r = await client.post(f"/v1/plans/{doc_id}/budget", headers=h, json={"budget": BUDGET})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    lines = {ln["key"]: ln["amount"] for ln in result["lines"]}
    # 손 계산: 5,000×12×50% = 30,000 / 4,321×12×33.3% = 17,266.716 → 17,266 / 소계 47,266
    assert result["internal_amounts"] == [30_000, 17_266]
    assert lines["labor_subtotal"] == 47_266 and lines["direct_subtotal"] == 6_500
    assert lines["total"] == 47_266 + 6_500 + 2_400
    assert result["indirect_cap"] == 2_363 and result["indirect_over"] is True
    assert any("5%" in w for w in result["warnings"])
    # 계산만 — 저장하지 않는다
    assert (await get_doc(client, h, doc_id))["version"] == 1
    r = await client.post(
        f"/v1/plans/{doc_id}/budget", headers=h, json={"budget": {"internal": "x"}}
    )
    assert r.status_code == 422


async def test_shared_put_blanks_signatures_and_recomputes_budget(client):
    h = await staff(client)
    _, out = await make_plan(client, h)
    doc = await get_doc(client, h, out["doc"]["doc_id"])
    content = doc["content"]
    values = dict(content["values"])
    prior = values["prior_research"]
    values |= {
        "submitter_name": "직접 쓴 이름",
        "seal": "인",
        "overlap_status": ["none"],
        "prior_research": [{"content": "바꾼 선행연구"}],
        "budget_total": [{"year1": "1"}],
        "importance_other": ["사람이 고친 문장"],
    }
    body = {
        "base_version": doc["version"],
        "content": {**content, "values": values, "budget": BUDGET},
    }
    r = await client.put(f"/v1/docs/{doc['id']}", headers=h, json=body)
    assert r.status_code == 200, r.text
    saved = r.json()["doc"]["content"]
    v = saved["values"]
    assert v["submitter_name"] == "" and v["seal"] == "" and v["overlap_status"] == []
    assert v["prior_research"] == prior  # 앱이 정한 칸은 지금 값
    assert v["importance_other"] == ["사람이 고친 문장"]
    assert v["budget_total"][0]["year1"] == "47,266"  # 다시 계산
    assert v["budget_total"][0].get("sum") == "47,266"  # 한 해 과제 → 계 열
    assert v["cost_labor_internal"][1]["amount"] == "17,266"
    assert saved["budget_result"]["indirect_over"] is True  # 경고만 — 저장은 됐다
    # 계산 칸만 조작 → 다시 계산된 값
    tampered = {**saved, "values": {**v, "budget_year": [{"amount": "999"}]}}
    r = await client.put(
        f"/v1/docs/{doc['id']}",
        headers=h,
        json={"base_version": r.json()["doc"]["version"], "content": tampered},
    )
    assert r.json()["doc"]["content"]["values"]["budget_year"][0]["amount"] == "47,266"


async def test_shared_create_is_refused(client):
    h = await staff(client)
    _, out = await make_plan(client, h)
    pid = out["doc"]["project"]["id"]
    for kind, form in (("research_plan", "bylaw_annex03"), ("plan_self_eval", "standard_annex04")):
        r = await client.post(
            f"/v1/projects/{pid}/docs",
            headers=h,
            json={"kind": kind, "title": "직접", "form_id": form},
        )
        assert r.status_code == 422, kind


# ── 자가 점검 ─────────────────────────────────────────────
async def self_eval(c, h, doc_id) -> dict:
    r = await c.post(f"/v1/plans/{doc_id}/ai/self-eval", headers=h)
    assert r.status_code == 201, r.text
    return r.json()


async def test_self_eval_ten_items_reference_scores_and_blank_decision_cells(client):
    h = await staff(client)
    _, out = await make_plan(client, h)
    plan_id = out["doc"]["doc_id"]
    ev = await self_eval(client, h, plan_id)
    assert ev["doc"]["kind"] == "plan_self_eval"
    rows = ev["eval"]["rows"]
    assert len(rows) == 10
    for row in rows:
        assert row["score"] is None or 1 <= row["score"] <= row["points"]
        if row["score"] is not None:
            assert row["basis"]
    by = {r["key"]: r for r in rows}
    assert by["budget"]["score"] is None and by["budget"]["empty"]  # 연구개발비를 넣기 전
    assert ev["eval"]["reference_total"] is None  # 10개가 모두 있을 때만
    assert "참고" in ev["eval"]["selection_note"]
    doc = await get_doc(client, h, ev["doc"]["doc_id"])
    v = doc["content"]["values"]
    for key in ("security_grade", "total_score", "verdict", "signature"):
        assert v[key] == ""
    scored = [r for r in v["evaluation"] if r.get("score")]
    assert scored and all(r["score"].startswith("참고 ") for r in scored)
    # 공용 PUT 으로 확정 칸·점수를 넣어도 빈칸·지금 값
    forged = {
        **doc["content"],
        "values": {**v, "total_score": "95", "verdict": "선정", "signature": "서명"},
    }
    forged["values"]["evaluation"] = [{"score": "10"}]
    r = await client.put(
        f"/v1/docs/{doc['id']}",
        headers=h,
        json={"base_version": doc["version"], "content": forged},
    )
    saved = r.json()["doc"]["content"]["values"]
    assert saved["total_score"] == "" and saved["verdict"] == "" and saved["signature"] == ""
    assert saved["evaluation"] == v["evaluation"]
    # 연구계획서가 아닌 문서로는 점검하지 않는다
    r = await client.post(f"/v1/plans/{ev['doc']['doc_id']}/ai/self-eval", headers=h)
    assert r.status_code == 409


async def test_self_eval_after_budget_scores_the_budget_item(client):
    h = await staff(client)
    _, out = await make_plan(client, h)
    doc = await get_doc(client, h, out["doc"]["doc_id"])
    r = await client.put(
        f"/v1/docs/{doc['id']}",
        headers=h,
        json={"base_version": doc["version"], "content": {**doc["content"], "budget": BUDGET}},
    )
    assert r.status_code == 200
    ev = await self_eval(client, h, doc["id"])
    by = {r["key"]: r for r in ev["eval"]["rows"]}
    assert by["budget"]["score"] is not None and not by["budget"]["empty"]
    v = (await get_doc(client, h, ev["doc"]["doc_id"]))["content"]["values"]
    assert v["cost"] == f"{47_266 + 6_500 + 2_400:,}천원"


# ── 한글 파일 ─────────────────────────────────────────────
async def test_hwpx_outline_mode_for_plan_and_original_mode_for_self_eval(tmp_path):
    async with client_for(app_with(tmp_path, original=True)) as c:
        h = await staff(c)
        _, out = await make_plan(c, h)
        plan_id = out["doc"]["doc_id"]
        r = await c.get(f"/v1/docs/{plan_id}/hwpx", headers=h)
        assert r.status_code == 200 and r.content[:2] == b"PK"
        text = "\n".join(body_paragraphs(r.content))
        assert "양식 원본 없음" in text  # CI 에는 원본이 없다 — 정리본
        ev = await self_eval(c, h, plan_id)
        r = await c.get(f"/v1/docs/{ev['doc']['doc_id']}/hwpx", headers=h)
        assert r.status_code == 200, r.text
        found = tables(r.content)
        evaluation = next(t for t in found if t and t[0] and t[0][0] == "평가항목")
        scores = [row[4] for row in evaluation[1:11]]
        assert any(s.startswith("참고 ") for s in scores)
        assert all(not row[4] for row in evaluation[11:])  # 종합 판정·보안등급 줄은 빈칸
        assert "선정" not in "\n".join(cell for row in evaluation for cell in row)


# ── 검토 #229 후속 ────────────────────────────────────────
async def test_project_must_be_the_proposals_project(client):
    h = await staff(client)
    rid = await new_run(client, h)
    other = await client.post("/v1/projects", headers=h, json={"title": "다른 시험 과제"})
    assert other.status_code in (200, 201), other.text
    r = await client.post(
        "/v1/plans/ai/from-proposal",
        headers=h,
        json={"run_id": rid, "project_id": other.json()["project"]["id"]},
    )
    assert r.status_code == 422 and "과제" in r.json()["detail"]
    pid = await project_of(client, h, rid)
    r = await client.post(
        "/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid, "project_id": pid}
    )
    assert r.status_code == 201


async def test_two_year_project_budget_is_first_year_based(client):
    h = await staff(client)
    _, out = await make_plan(client, h, dates=("2027-01-01", "2028-12-31"))
    doc = await get_doc(client, h, out["doc"]["doc_id"])
    assert doc["content"]["budget_result"]["months"] == 12
    assert doc["content"]["budget_result"]["year_note"] == "1차년도(2027년) 기준"
    budget = {"internal": [{"base": "5000", "rate": "50"}], "none": ["external"]}
    r = await client.put(
        f"/v1/docs/{doc['id']}",
        headers=h,
        json={"base_version": doc["version"], "content": {**doc["content"], "budget": budget}},
    )
    v = r.json()["doc"]["content"]["values"]
    # 손 계산: 5,000 × 12(1차년도) × 50% = 30,000 — 전체 24개월의 60,000 이 아니다. '계' 열은 비움
    assert v["budget_total"][0] == {"year1": "30,000"}
    assert v["budget_year"][0] == {"amount": "30,000"}
    assert any("협조 기관·전문가" in n for n in doc["content"]["plan"]["notices"])
    assert doc["content"]["values"]["cooperation"] == []


async def test_row_cap_is_the_same_on_both_paths(client):
    h = await staff(client)
    _, out = await make_plan(client, h)
    doc = await get_doc(client, h, out["doc"]["doc_id"])
    many = {"equipment": [{"item": "부품", "amount": "1"}] * 31}
    ok = {"equipment": [{"item": "부품", "amount": "1"}] * 30}
    path = f"/v1/plans/{doc['id']}/budget"
    assert (await client.post(path, headers=h, json={"budget": ok})).status_code == 200
    assert (await client.post(path, headers=h, json={"budget": many})).status_code == 422
    r = await client.put(
        f"/v1/docs/{doc['id']}",
        headers=h,
        json={"base_version": doc["version"], "content": {**doc["content"], "budget": many}},
    )
    assert r.status_code == 422


async def test_self_eval_form_makes_only_self_eval_docs(client):
    """서식 짝 규칙(`check_form_kind`) — 평가서 서식(standard_annex04)으로는 자가 점검 문서만."""
    from rra.domain.rules.project_docs import DocRejected, check_form_kind

    check_form_kind("plan_self_eval", "plan_self_eval", "form_fill")
    with pytest.raises(DocRejected):
        check_form_kind("report", "plan_self_eval", "form_fill")
    h = await staff(client)
    _, out = await make_plan(client, h)
    pid = out["doc"]["project"]["id"]
    r = await client.post(
        f"/v1/projects/{pid}/docs",
        headers=h,
        json={"kind": "report", "title": "다른 종류", "form_id": "standard_annex04"},
    )
    assert r.status_code == 422 and "만들 수 있습니다" in r.json()["detail"]
    forms = (await client.get("/v1/forms", headers=h)).json()["forms"]
    assert next(f for f in forms if f["id"] == "standard_annex04")["doc_kind"] == "plan_self_eval"
