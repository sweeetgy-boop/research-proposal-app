"""연구동향보고서 REST (ADR 0100) — 가짜 모드 앱(build_api). 실제 포트·외부 호출 없음.

로그인 필요, 남의 문서·다른 종류의 문서 404, 스위치 off 404·features false, POST 분류(`/ai/`),
한글 파일이 열리고 구획 6개와 출처 표가 있음, 응답 글·한글 파일에 내부 번호 없음, 출처 없는 편집
422, 다시 만들기 새 버전, AI 실패 화면, 공용 계정에 internal 자료 없음, 하루 한 번 할 일에
이 기능이 없음.
자료는 모두 가짜 모드의 지어낸 시드 문서다.
"""

from __future__ import annotations

import io
import json
import re
import zipfile

import pytest
from defusedxml import ElementTree

from rra.domain.rules import guest_cap
from rra.domain.rules import trend_report as rules
from rra.domain.rules.doc_refs import DOC_ID
from tests.entrypoints.test_projects_api import AUTH, TODAY, client_for, guest, make_settings, staff

TOPIC = "궤도 틀림 자동 감지"
PARTS = [
    "1. 요약",
    "2. 국내외 연구 동향",
    "3. 주요 특허",
    "4. 사내 관련 과제",
    "5. 시사점",
    "6. 출처 목록",
]
INTERNAL_TITLE = "궤도 상태 자동 감지 연구 (가짜)"  # 가짜 모드 시드의 internal 사내 자료


def build(tmp_path, *, trends_yaml: str | None = None):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    if trends_yaml is not None:
        (settings.config_dir / "trends.yaml").write_text(trends_yaml, encoding="utf-8")
    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def client(tmp_path):
    async with client_for(build(tmp_path)) as c:
        yield c


def no_internal_ids(text: str) -> None:
    assert not DOC_ID.search(text), DOC_ID.search(text)
    assert not re.search(r"\bD\d{1,3}\b", text)  # 프롬프트 표식도 나가지 않는다


def hwpx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        assert names[0] == "mimetype"
        return "".join(
            "".join(ElementTree.fromstring(z.read(n)).itertext())
            for n in names
            if n.endswith(".xml") and "section" in n
        )


async def make_report(c, headers, **body) -> dict:
    r = await c.post("/v1/trends/ai/report", json={"topic": TOPIC, **body}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["report"]


# ── 경로·분류 ────────────────────────────────────────────
def test_posts_are_ai_calls_and_paths_are_registered(tmp_path):
    app = build(tmp_path)
    found = {
        (m, route.path)
        for route in app.routes
        for m in (getattr(route, "methods", None) or set())
        if getattr(route, "include_in_schema", False) and route.path.startswith("/v1/trends")
    }
    assert found == {
        ("GET", "/v1/trends"),
        ("POST", "/v1/trends/ai/report"),
        ("GET", "/v1/trends/{doc_id}"),
        ("PUT", "/v1/trends/{doc_id}"),
        ("POST", "/v1/trends/{doc_id}/ai/refresh"),
        ("GET", "/v1/trends/{doc_id}/hwpx"),
    }
    for path in ("/v1/trends/ai/report", "/v1/trends/d-aaaaaaaaaaaa/ai/refresh"):
        assert guest_cap.is_ai_call("POST", path)
    # 미리 쌓거나 자동으로 수집하지 않는다 — 하루 한 번 할 일에 이 기능이 없다
    ctx = app.state.api_context
    assert "trends" not in ctx.daily_job_fns
    if ctx.daily_jobs is not None:
        assert all("trend" not in name for name in getattr(ctx.daily_jobs, "jobs", {}) or {})


async def test_login_required(client):
    assert (await client.get("/v1/trends")).status_code == 401
    r = await client.post("/v1/trends/ai/report", json={"topic": TOPIC})
    assert r.status_code in (401, 403)
    assert (await client.get("/healthz")).json()["features"]["trends"] is True


# ── 전 과정 ──────────────────────────────────────────────
async def test_report_has_six_parts_sourced_sentences_and_no_internal_ids(client):
    h = await staff(client)
    report = await make_report(client, h, keywords=["궤도"])
    assert [p["title"] for p in report["parts"]] == PARTS
    assert report["notice"].startswith("요청한 시점(") and report["notice"].endswith(
        "찾은 자료로 만든 초안입니다."
    )
    assert report["dropped"] == 3 and report["dropped_notice"] == "근거를 확인하지 못해 뺀 문장 3개"
    by_key = {s["key"]: s for s in report["sections"]}
    numbers = {s["n"] for s in report["sources"]}
    assert numbers == set(range(1, len(numbers) + 1)) and numbers
    for section in report["sections"]:
        for sentence in section["sentences"]:
            assert (
                sentence["sources"] and set(sentence["sources"]) <= numbers
            )  # 출처 없는 문장 없음
    cited = {n for s in report["sections"] for x in s["sentences"] for n in x["sources"]}
    assert cited == numbers  # 출처 목록 = 인용된 자료만
    assert by_key["patents"]["status_label"] == "확인된 자료 없음"
    assert by_key["foreign"]["sentences"] and by_key["own"]["sentences"]
    assert any(
        s["title"] == INTERNAL_TITLE for s in report["sources"]
    )  # 사번 계정은 사내 자료를 본다
    assert report["search"]["queries"][:2] == [TOPIC, "궤도"]
    no_internal_ids(json.dumps(report, ensure_ascii=False).replace(report["doc_id"], ""))

    did = report["doc_id"]
    got = (await client.get(f"/v1/trends/{did}", headers=h)).json()["report"]
    assert got["sections"] == report["sections"] and got["version"] == 1
    listed = (await client.get("/v1/trends", headers=h)).json()["reports"]
    assert [r["doc_id"] for r in listed] == [did] and listed[0]["topic"] == TOPIC

    r = await client.get(f"/v1/trends/{did}/hwpx", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/hwp+zip"
    assert "trend-report-" in r.headers["content-disposition"]
    text = hwpx_text(r.content)
    for part in PARTS:
        assert part in text
    for source in report["sources"]:
        assert source["title"] in text
    assert (
        "[1]" in text and "확인된 자료 없음" in text and "근거를 확인하지 못해 뺀 문장 3개" in text
    )
    no_internal_ids(text)


async def test_report_attached_to_my_project_and_not_to_others(client):
    h = await staff(client)
    pid = (await client.post("/v1/projects", json={"title": "궤도 과제"}, headers=h)).json()[
        "project"
    ]["id"]
    report = await make_report(client, h, project_id=pid)
    assert report["project_id"] == pid
    folder = (await client.get(f"/v1/projects/{pid}", headers=h)).json()["project"]
    assert [d["kind"] for d in folder["documents"]] == ["trend_report"]
    h2 = await staff(client, "E2E-0002")
    r = await client.post(
        "/v1/trends/ai/report", json={"topic": TOPIC, "project_id": pid}, headers=h2
    )
    assert r.status_code == 404


async def test_other_peoples_reports_and_other_doc_kinds_are_404(client):
    h = await staff(client)
    did = (await make_report(client, h))["doc_id"]
    pid = (await client.post("/v1/projects", json={"title": "과제"}, headers=h)).json()["project"][
        "id"
    ]
    r = await client.post(
        f"/v1/projects/{pid}/docs", json={"kind": "report", "title": "보고서"}, headers=h
    )
    other_kind = r.json()["doc"]["id"]
    assert (await client.get(f"/v1/trends/{other_kind}", headers=h)).status_code == 404

    h2 = await staff(client, "E2E-0002")
    assert (await client.get(f"/v1/trends/{did}", headers=h2)).status_code == 404
    assert (await client.get(f"/v1/trends/{did}/hwpx", headers=h2)).status_code == 404
    body = {"base_version": 1, "sections": []}
    assert (await client.put(f"/v1/trends/{did}", json=body, headers=h2)).status_code == 404
    r = await client.post(f"/v1/trends/{did}/ai/refresh", json={"base_version": 1}, headers=h2)
    assert r.status_code == 404
    assert (await client.get("/v1/trends", headers=h2)).json()["reports"] == []
    assert (await client.get("/v1/trends/not-an-id", headers=h)).status_code == 404
    # 관리자는 소유자를 찾아 연다
    assert (await client.get(f"/v1/trends/{did}", headers=AUTH)).status_code == 200


# ── 편집·다시 만들기 ──────────────────────────────────────
async def test_edits_need_sources_and_refresh_is_a_new_version(client):
    h = await staff(client)
    report = await make_report(client, h)
    did = report["doc_id"]
    unsourced = {
        "base_version": 1,
        "sections": [{"key": "own", "sentences": [{"text": "고친 문장.", "sources": []}]}],
    }
    r = await client.put(f"/v1/trends/{did}", json=unsourced, headers=h)
    assert r.status_code == 422 and "출처 번호가 없는 문장" in r.json()["detail"]
    bad_number = {
        "base_version": 1,
        "sections": [{"key": "own", "sentences": [{"text": "a.", "sources": [99]}]}],
    }
    assert (await client.put(f"/v1/trends/{did}", json=bad_number, headers=h)).status_code == 422
    unknown = {"base_version": 1, "sections": [{"key": "nope", "sentences": []}]}
    assert (await client.put(f"/v1/trends/{did}", json=unknown, headers=h)).status_code == 422

    own_n = next(s for s in report["sections"] if s["key"] == "own")["sentences"][0]["sources"]
    edit = {
        "base_version": 1,
        "sections": [{"key": "own", "sentences": [{"text": "고친 사내 문장.", "sources": own_n}]}],
    }
    r = await client.put(f"/v1/trends/{did}", json=edit, headers=h)
    assert r.status_code == 200 and r.json()["saved"] is True
    saved = r.json()["report"]
    assert saved["version"] == 2 and saved["edited"]
    assert (
        next(s for s in saved["sections"] if s["key"] == "own")["sentences"][0]["text"]
        == "고친 사내 문장."
    )
    assert (
        await client.put(f"/v1/trends/{did}", json=edit, headers=h)
    ).status_code == 409  # 옛 버전

    r = await client.post(f"/v1/trends/{did}/ai/refresh", json={"base_version": 1}, headers=h)
    assert r.status_code == 409
    r = await client.post(f"/v1/trends/{did}/ai/refresh", json={"base_version": 2}, headers=h)
    assert r.status_code == 200 and r.json()["report"]["version"] == 3
    assert not r.json()["report"]["edited"]  # 다시 만든 것은 AI 초안


# ── 입력·실패·공용 계정 ─────────────────────────────────
async def test_input_rules(client):
    h = await staff(client)
    for body in (
        {"topic": " "},
        {"topic": "가" * 81},
        {"topic": TOPIC, "keywords": [f"k{i}" for i in range(6)]},
    ):
        r = await client.post("/v1/trends/ai/report", json=body, headers=h)
        assert r.status_code == 422, body
    r = await client.post("/v1/trends/ai/report", json={"topic": TOPIC, "nope": 1}, headers=h)
    assert r.status_code == 422


async def test_ai_failure_shows_materials_and_reason_not_an_empty_success(client):
    h = await staff(client)
    report = await make_report(client, h, topic=f"{TOPIC} AI 실패 시험")
    assert report["ai"]["ok"] is False and "AI 서술을 만들지 못했습니다" in report["ai"]["notice"]
    assert report["sources"] == []
    assert all(not s["sentences"] for s in report["sections"])
    assert any(s["materials"] for s in report["sections"])
    no_internal_ids(json.dumps(report, ensure_ascii=False).replace(report["doc_id"], ""))


async def test_guest_report_has_no_internal_material(client):
    h = await guest(client)
    report = await make_report(client, h)
    assert all(s["title"] != INTERNAL_TITLE for s in report["sources"])
    assert {s["key"]: s["status"] for s in report["sections"]}["own"] == "no_material"
    text = json.dumps(report, ensure_ascii=False)
    assert INTERNAL_TITLE not in text


async def test_switch_off_hides_every_path(tmp_path):
    async with client_for(build(tmp_path, trends_yaml="enabled: false\n")) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["trends"] is False
        assert (await c.get("/v1/trends", headers=h)).status_code == 404
        r = await c.post("/v1/trends/ai/report", json={"topic": TOPIC}, headers=h)
        assert r.status_code == 404
        assert (await c.get("/v1/trends/d-aaaaaaaaaaaa/hwpx", headers=h)).status_code == 404


def test_unknown_config_key_stops_the_app(tmp_path):
    with pytest.raises(ValueError, match="모르는 키"):
        build(tmp_path, trends_yaml="enabled: true\nsubscribe: true\n")


# ── 검토 반영 ────────────────────────────────────────────
async def test_admin_refresh_of_a_guest_report_keeps_internal_out(client):
    hg = await guest(client)
    did = (await make_report(client, hg))["doc_id"]
    r = await client.post(f"/v1/trends/{did}/ai/refresh", json={"base_version": 1}, headers=AUTH)
    assert r.status_code == 200, r.text
    report = r.json()["report"]
    assert INTERNAL_TITLE not in json.dumps(report, ensure_ascii=False)
    assert {s["key"]: s["status"] for s in report["sections"]}["own"] == "no_material"


async def test_admin_report_in_a_guest_project_keeps_internal_out(client):
    hg = await guest(client)
    pid = (await client.post("/v1/projects", json={"title": "공용 과제"}, headers=hg)).json()[
        "project"
    ]["id"]
    r = await client.post(
        "/v1/trends/ai/report", json={"topic": TOPIC, "project_id": pid}, headers=AUTH
    )
    assert r.status_code == 201, r.text
    report = r.json()["report"]
    assert INTERNAL_TITLE not in json.dumps(report, ensure_ascii=False)
    # 문서는 과제 소유자(공용 계정)의 것이다
    listed = (await client.get("/v1/trends", headers=hg)).json()["reports"]
    assert [x["doc_id"] for x in listed] == [report["doc_id"]]


async def test_edit_input_cannot_carry_a_sources_list(client):
    h = await staff(client)
    did = (await make_report(client, h))["doc_id"]
    body = {"base_version": 1, "sections": [], "sources": [{"n": 1, "title": "x"}]}
    assert (await client.put(f"/v1/trends/{did}", json=body, headers=h)).status_code == 422


# ── 공용 문서 경로의 저장 규칙 (메인 #227 `add_doc_guard`) ─────────
async def _doc(client, h, did):
    return (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]


async def test_common_create_of_this_kind_is_rejected(client):
    h = await staff(client)
    pid = (await client.post("/v1/projects", json={"title": "과제"}, headers=h)).json()["project"][
        "id"
    ]
    body = {
        "kind": "trend_report",
        "title": "직접 만든 보고서",
        "content": {"topic": "x", "sections": []},
    }
    r = await client.post(f"/v1/projects/{pid}/docs", json=body, headers=h)
    assert r.status_code == 422 and "연구동향보고서 화면" in r.json()["detail"]


async def test_common_put_rejects_unsourced_and_invented_sources(client):
    h = await staff(client)
    did = (await make_report(client, h))["doc_id"]
    doc = await _doc(client, h, did)
    for planted in (
        {"text": "출처 없이 끼운 문장.", "sources": []},
        {"text": "지어낸 출처를 단 문장.", "sources": [9]},
    ):
        content = json.loads(json.dumps(doc["content"]))
        content["sections"][4]["sentences"].append(planted)
        r = await client.put(
            f"/v1/docs/{did}", json={"base_version": 1, "content": content}, headers=h
        )
        assert r.status_code == 422, planted
    assert (await _doc(client, h, did))["version"] == 1


async def test_common_put_keeps_app_owned_fields_and_takes_sentence_edits(client):
    h = await staff(client)
    did = (await make_report(client, h))["doc_id"]
    doc = await _doc(client, h, did)
    before = doc["content"]
    content = json.loads(json.dumps(before))
    content["sources"].append(
        {"n": 9, "ref": "fake", "title": "지어낸 출처 제목", "url": "https://x.example"}
    )
    content["sources"][0]["title"] = "바꿔 친 제목"
    content["sections"][3]["materials"] = [{"n": 1, "ref": "fake", "title": "자료 목록에 끼운 글"}]
    content["dropped"] = {"no_source": 0}
    content["ai"] = {"ok": False, "called": True}
    content["topic"] = "바꾼 주제"
    own = content["sections"][4]["sentences"][0]
    own["text"] = "공용 경로로 고친 사내 문장 [7]."
    r = await client.put(f"/v1/docs/{did}", json={"base_version": 1, "content": content}, headers=h)
    assert r.status_code == 200, r.text
    stored = (await _doc(client, h, did))["content"]
    text = json.dumps(stored, ensure_ascii=False)
    for planted in ("지어낸 출처", "바꿔 친 제목", "자료 목록에 끼운 글", "x.example", "바꾼 주제"):
        assert planted not in text  # 앱이 정한 칸은 지금 문서의 값 그대로
    assert stored["sources"] == before["sources"] and stored["ai"] == before["ai"]
    assert stored["dropped"] == before["dropped"] and stored["topic"] == before["topic"]
    assert stored["sections"][4]["sentences"][0] == {
        "text": "공용 경로로 고친 사내 문장.",
        "sources": own["sources"],
    }
    assert stored["edited"] is True
    report = (await client.get(f"/v1/trends/{did}", headers=h)).json()["report"]
    assert "공용 경로로 고친 사내 문장." in json.dumps(report, ensure_ascii=False)
    # 제목·상태만 바꾸는 저장은 규칙과 무관하게 된다
    r = await client.put(f"/v1/docs/{did}", json={"base_version": 2, "title": "새 제목"}, headers=h)
    assert r.status_code == 200


async def test_common_put_with_unchanged_sentences_keeps_the_report_as_is(client):
    h = await staff(client)
    did = (await make_report(client, h))["doc_id"]
    doc = await _doc(client, h, did)
    r = await client.put(
        f"/v1/docs/{did}", json={"base_version": 1, "content": doc["content"]}, headers=h
    )
    assert r.status_code == 200 and r.json()["saved"] is False


async def test_a_broken_rule_gives_the_general_message(client, monkeypatch):
    h = await staff(client)
    did = (await make_report(client, h))["doc_id"]
    doc = await _doc(client, h, did)

    def broken(*a, **kw):
        raise ValueError("내부 문구 secret-xyz")

    monkeypatch.setattr(rules, "apply_full_content", broken)
    r = await client.put(
        f"/v1/docs/{did}", json={"base_version": 1, "content": doc["content"]}, headers=h
    )
    assert r.status_code == 422 and "secret" not in r.text


async def test_switched_off_feature_blocks_the_common_path(tmp_path):
    app = build(tmp_path, trends_yaml="enabled: false\n")
    ctx = app.state.api_context
    async with client_for(app) as c:
        h = await staff(c)
        pid = (await c.post("/v1/projects", json={"title": "과제"}, headers=h)).json()["project"][
            "id"
        ]
        r = await c.post(
            f"/v1/projects/{pid}/docs", json={"kind": "trend_report", "title": "x"}, headers=h
        )
        assert r.status_code == 422
        owner = ctx.projects.find_project_owner(pid)
        doc = ctx.projects.create_doc(
            owner, kind="trend_report", title="예전 보고서", content={"topic": "x"}
        )
        r = await c.put(
            f"/v1/docs/{doc.id}", json={"base_version": 1, "content": {"topic": "y"}}, headers=h
        )
        assert r.status_code == 422
        assert (await c.get(f"/v1/docs/{doc.id}", headers=h)).status_code == 200  # 읽기는 그대로
