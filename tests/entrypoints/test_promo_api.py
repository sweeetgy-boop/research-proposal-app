"""연구과제 홍보문 REST — 종료(공시 요약문) 갈래 (ADR 0106) — 가짜 모드 앱(build_api). 실제
포트·외부 호출 없음.

로그인 필요, POST 분류(`/ai/`), 고르기 목록 = 완료 과제의 공시용 요약문만(일반 요약문
internal·진행 중·만료는 없고 id 로 직접 보내도 422), 세 갈래 초안, 응답·한글 파일에 저장소 문서
번호 없음, 문의처 빈칸, 사람 편집(요약문에 없는 수치 422), 공용 경로 저장 규칙, 남의 문서 404,
스위치 off 404, 공용 계정. 자료는 모두 가짜 모드의 지어낸 공시 요약문이다
(`adapters/fake/promo.FAKE_SUMMARIES`).
"""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from defusedxml import ElementTree

from rra.domain.rules import guest_cap
from rra.domain.rules.doc_refs import DOC_ID
from tests.entrypoints.test_projects_api import AUTH, TODAY, client_for, guest, make_settings, staff

OK_TITLE = "선로 배수 상태 영상 판독 연구 (가짜)"
OK_REF = {"doc_id": "alio:promo-fake-1"}
CLOSED = ("alio:promo-fake-2", "alio:promo-fake-3", "alio:promo-fake-4")  # 일반 요약·진행 중·만료
ALL = ["press", "news", "video"]


def build(tmp_path, *, promo_yaml: str | None = None):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    if promo_yaml is not None:
        (settings.config_dir / "promo.yaml").write_text(promo_yaml, encoding="utf-8")
    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def client(tmp_path):
    async with client_for(build(tmp_path)) as c:
        yield c


def hwpx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        assert names[0] == "mimetype"
        return "".join(
            "".join(ElementTree.fromstring(z.read(n)).itertext())
            for n in names
            if n.endswith(".xml") and "section" in n
        )


async def make_draft(c, headers, kinds=ALL, **body) -> dict:
    r = await c.post(
        "/v1/promo/ai/draft", json={"source_ref": OK_REF, "kinds": kinds, **body}, headers=headers
    )
    assert r.status_code == 201, r.text
    return r.json()["promo"]


# ── 경로·분류 ────────────────────────────────────────────
def test_paths_and_post_classification(tmp_path):
    app = build(tmp_path)
    found = {
        (m, route.path)
        for route in app.routes
        for m in (getattr(route, "methods", None) or set())
        if getattr(route, "include_in_schema", False) and route.path.startswith("/v1/promo")
    }
    assert found == {
        ("GET", "/v1/promo"),
        ("GET", "/v1/promo/sources"),
        ("POST", "/v1/promo/ai/draft"),
        ("GET", "/v1/promo/{doc_id}"),
        ("PUT", "/v1/promo/{doc_id}"),
        ("POST", "/v1/promo/{doc_id}/ai/redraft"),
        ("GET", "/v1/promo/{doc_id}/hwpx"),
        ("GET", "/v1/promo/stages"),
        ("POST", "/v1/promo/{doc_id}/confirm"),
        ("GET", "/v1/promo/admin/disclosure"),
        ("POST", "/v1/promo/admin/disclosure"),
        ("POST", "/v1/promo/admin/disclosure/fill"),  # ADR 0107 — 알리오 자료로 채우기
        ("POST", "/v1/promo/admin/disclosure/reset"),  # ADR 0112 — 처음 상태로 되돌리기
    }
    assert not guest_cap.is_ai_call("POST", "/v1/promo/admin/disclosure")
    assert not guest_cap.is_ai_call("POST", "/v1/promo/admin/disclosure/fill")
    assert not guest_cap.is_ai_call("POST", "/v1/promo/d-aaaaaaaaaaaa/confirm")
    for path in ("/v1/promo/ai/draft", "/v1/promo/d-aaaaaaaaaaaa/ai/redraft"):
        assert guest_cap.is_ai_call("POST", path)
    assert "promo" not in app.state.api_context.daily_job_fns  # 자동으로 모으지 않는다


async def test_login_required(client):
    assert (await client.get("/v1/promo/sources?q=선로")).status_code == 401
    r = await client.post("/v1/promo/ai/draft", json={"source_ref": OK_REF, "kinds": ALL})
    assert r.status_code in (401, 403)
    assert (await client.get("/healthz")).json()["features"]["promo"] is True


# ── 고르기 ───────────────────────────────────────────────
@pytest.mark.parametrize("login", [staff, guest])
async def test_sources_are_completed_public_summaries_only(client, login):
    h = await login(client)
    rows = (await client.get("/v1/promo/sources", params={"q": "선로 배수"}, headers=h)).json()[
        "sources"
    ]
    assert [r["title"] for r in rows] == [OK_TITLE]
    row = rows[0]
    assert row["year"] == 2024 and row["department"] == "기술연구처"
    assert row["ref"]["doc_id"] == OK_REF["doc_id"] and row["ref"]["source_label"]
    empty = await client.get("/v1/promo/sources", params={"q": ""}, headers=h)
    assert empty.json()["sources"] == []


@pytest.mark.parametrize("login", [staff, guest])
@pytest.mark.parametrize("ref", [*CLOSED, "alio:fake-1", "openalex:fake-1", "alio:none"])
async def test_closed_ids_sent_directly_are_422(client, login, ref):
    h = await login(client)
    r = await client.post(
        "/v1/promo/ai/draft", json={"source_ref": {"doc_id": ref}, "kinds": ALL}, headers=h
    )
    assert r.status_code == 422
    assert "공시 요약문만" in r.json()["detail"]
    assert (await client.get("/v1/promo", headers=h)).json()["promos"] == []


async def test_bad_kinds_are_422(client):
    h = await staff(client)
    for kinds in ([], ["poster"]):
        r = await client.post(
            "/v1/promo/ai/draft", json={"source_ref": OK_REF, "kinds": kinds}, headers=h
        )
        assert r.status_code == 422


# ── 전 과정 ──────────────────────────────────────────────
async def test_three_kinds_draft_view_list_and_hwpx(client):
    h = await staff(client)
    promo = await make_draft(client, h)
    assert promo["notice"] == "초안 — 홍보 담당 확인 전 배포하지 마십시오"
    assert promo["source"]["line"] == f"근거: 「{OK_TITLE}」 공시 요약문 (2024, 기술연구처)"
    assert [k["label"] for k in promo["kinds"]] == ["보도자료", "사내 소식", "영상 대본"]
    assert promo["press"]["contact"] == "" and promo["press"]["body"]
    assert promo["news"]["body"] and promo["video"]["scenes"]
    assert promo["dropped"] == 6 and "뺀 문장·칸 6개" in promo["dropped_notice"]
    text = json.dumps(promo, ensure_ascii=False)
    for invented in ("99%", "가상철도기술원", "특허", "세 배", "홍길동", "말했다"):
        assert invented not in text  # 지어낸 수치·기관·성과·이름·인용은 남지 않는다
    assert not DOC_ID.search(text.replace(promo["doc_id"], ""))  # 저장소 문서 번호 없음

    did = promo["doc_id"]
    got = (await client.get(f"/v1/promo/{did}", headers=h)).json()["promo"]
    assert got["press"] == promo["press"] and got["version"] == 1
    listed = (await client.get("/v1/promo", headers=h)).json()["promos"]
    assert [p["doc_id"] for p in listed] == [did] and listed[0]["source_title"] == OK_TITLE

    r = await client.get(f"/v1/promo/{did}/hwpx", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/hwp+zip"
    body = hwpx_text(r.content)
    for must in (
        "초안 — 홍보 담당 확인 전 배포하지 마십시오",
        "보도자료",
        "사내 소식",
        "영상 대본",
    ):
        assert must in body
    for col in ("화면", "자막", "내레이션", "문의처"):
        assert col in body
    assert promo["press"]["body"][0] in body
    assert not DOC_ID.search(body) and "홍길동" not in body


async def test_one_kind_only(client):
    h = await staff(client)
    promo = await make_draft(client, h, kinds=["video"])
    assert promo["press"] is None and promo["news"] is None and promo["video"]["scenes"]
    body = hwpx_text((await client.get(f"/v1/promo/{promo['doc_id']}/hwpx", headers=h)).content)
    assert "영상 대본" in body and "보도자료" not in body


async def test_guest_makes_a_draft_from_a_public_summary(client):
    hg = await guest(client)
    promo = await make_draft(client, hg, kinds=["news"])
    assert promo["news"]["body"]


# ── 고치기 ───────────────────────────────────────────────
async def test_edit_saves_text_and_rejects_new_numbers(client):
    h = await staff(client)
    promo = await make_draft(client, h)
    did = promo["doc_id"]
    press = {**promo["press"], "title": "고친 제목", "body": ["시험 구간 12곳에서 견주었다."]}
    press.pop("contact")
    r = await client.put(f"/v1/promo/{did}", json={"base_version": 1, "press": press}, headers=h)
    assert r.status_code == 200, r.text
    saved = r.json()["promo"]
    assert saved["version"] == 2 and saved["edited"] and saved["press"]["title"] == "고친 제목"
    assert saved["news"] == promo["news"]  # 보내지 않은 갈래는 그대로
    for bad in ("시험 구간 13곳에서 견주었다.", "판독이 두 배 빨라졌다."):
        r = await client.put(
            f"/v1/promo/{did}", json={"base_version": 2, "press": {"body": [bad]}}, headers=h
        )
        assert r.status_code == 422 and "요약문에 없는 수치" in r.json()["detail"]
    r = await client.put(
        f"/v1/promo/{did}", json={"base_version": 2, "press": {"contact": "02-000-0000"}}, headers=h
    )
    assert r.status_code == 422
    r = await client.put(f"/v1/promo/{did}", json={"base_version": 1, "press": press}, headers=h)
    assert r.status_code == 409


async def test_redraft_checks_version(client):
    h = await staff(client)
    promo = await make_draft(client, h)
    r = await client.post(
        f"/v1/promo/{promo['doc_id']}/ai/redraft", json={"base_version": 1}, headers=h
    )
    # 가짜 AI 는 같은 글을 돌려준다 — 같은 내용이면 새 버전이 없다(저장 규칙)
    assert r.status_code == 200 and r.json()["saved"] is False
    assert r.json()["promo"]["version"] == 1
    r = await client.post(
        f"/v1/promo/{promo['doc_id']}/ai/redraft", json={"base_version": 2}, headers=h
    )
    assert r.status_code == 409


async def test_other_peoples_drafts_are_404(client):
    h = await staff(client)
    did = (await make_draft(client, h))["doc_id"]
    h2 = await staff(client, "E2E-0002")
    assert (await client.get(f"/v1/promo/{did}", headers=h2)).status_code == 404
    assert (await client.get(f"/v1/promo/{did}/hwpx", headers=h2)).status_code == 404
    r = await client.put(f"/v1/promo/{did}", json={"base_version": 1, "news": {}}, headers=h2)
    assert r.status_code == 404
    assert (await client.get(f"/v1/promo/{did}", headers=AUTH)).status_code == 200  # 관리자


# ── 공용 문서 경로의 저장 규칙 ─────────────────────────────
async def test_common_create_is_rejected(client):
    h = await staff(client)
    pid = (await client.post("/v1/projects", json={"title": "과제"}, headers=h)).json()["project"][
        "id"
    ]
    body = {"kind": "promo", "title": "직접", "content": {"kinds": ["press"]}}
    r = await client.post(f"/v1/projects/{pid}/docs", json=body, headers=h)
    assert r.status_code == 422 and "연구과제 홍보문 화면" in r.json()["detail"]


async def test_common_put_keeps_app_fields_and_rejects_new_numbers(client):
    h = await staff(client)
    did = (await make_draft(client, h, kinds=["press"]))["doc_id"]
    doc = (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
    content = json.loads(json.dumps(doc["content"]))
    content["press"]["body"].append("정확도가 99%까지 올랐다.")
    r = await client.put(f"/v1/docs/{did}", json={"base_version": 1, "content": content}, headers=h)
    assert r.status_code == 422
    content = json.loads(json.dumps(doc["content"]))
    content["kinds"] = ALL
    content["news"] = {"title": "몰래 더한 갈래", "body": []}
    content["ai"] = {"ok": False}
    content["press"]["title"] = "공용 경로로 고친 제목"
    r = await client.put(f"/v1/docs/{did}", json={"base_version": 1, "content": content}, headers=h)
    assert r.status_code == 200, r.text
    stored = (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]["content"]
    assert stored["kinds"] == ["press"] and stored["news"] is None and stored["ai"]["ok"]
    assert stored["press"]["title"] == "공용 경로로 고친 제목"


# ── 스위치 ───────────────────────────────────────────────
async def test_switch_off_hides_every_path(tmp_path):
    async with client_for(build(tmp_path, promo_yaml="enabled: false\n")) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["promo"] is False
        assert (await c.get("/v1/promo", headers=h)).status_code == 404
        assert (await c.get("/v1/promo/sources?q=선로", headers=h)).status_code == 404
        r = await c.post("/v1/promo/ai/draft", json={"source_ref": OK_REF, "kinds": ALL}, headers=h)
        assert r.status_code == 404


def test_unknown_config_key_stops_the_app(tmp_path):
    with pytest.raises(ValueError, match="모르는 키"):
        build(tmp_path, promo_yaml="enabled: true\nsubscribe: true\n")


# ── C4 검토 반영 ─────────────────────────────────────────
async def test_common_doc_view_has_no_allowed_text_or_names(client):
    h = await staff(client)
    did = (await make_draft(client, h, kinds=["press"]))["doc_id"]
    body = (await client.get(f"/v1/docs/{did}", headers=h)).text
    assert "홍길동" not in body and "names" not in body
    assert "선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.\\n" not in body


async def test_redraft_failure_keeps_the_edited_text(tmp_path):
    from rra.application.usecases.argon_first import ArgonFirst
    from tests.fakes import FakeLLM

    app = build(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        promo = await make_draft(c, h, kinds=["press"])
        did = promo["doc_id"]
        press = {"title": "고친 제목", "subtitle": "", "body": ["시험 구간 12곳에서 견주었다."]}
        r = await c.put(f"/v1/promo/{did}", json={"base_version": 1, "press": press}, headers=h)
        assert r.status_code == 200
        app.state.api_context.services["promo"].ask = ArgonFirst(None, FakeLLM(fail_at={0, 1, 2}))
        r = await c.post(f"/v1/promo/{did}/ai/redraft", json={"base_version": 2}, headers=h)
        assert r.status_code == 503 and "지금 글은 그대로" in r.json()["detail"]
        got = (await c.get(f"/v1/promo/{did}", headers=h)).json()["promo"]
        assert got["version"] == 2 and got["press"]["title"] == "고친 제목"


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ("연간 수억 원을 아꼈다.", "요약문에 없는 수치"),
        ("문의: 기술연구처", "연락처"),
        ("자세한 내용은 kim@example.com 으로 묻는다.", "연락처"),
        ("홍길동 연구팀이 개발했다.", "사람 이름"),
        ("현장 적용을 넓히겠다고 했다.", "인용"),
    ],
)
async def test_edit_rejects_contacts_names_quotes_and_approximate_numbers(client, bad, message):
    h = await staff(client)
    did = (await make_draft(client, h, kinds=["press"]))["doc_id"]
    r = await client.put(
        f"/v1/promo/{did}", json={"base_version": 1, "press": {"body": [bad]}}, headers=h
    )
    assert r.status_code == 422 and message in r.json()["detail"]
