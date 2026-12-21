"""연구과제 홍보문 REST — 시작·중간·종료 (ADR 0106 덧붙임). 가짜 모드 앱(build_api), 외부 호출 없음.

과제 폴더의 기본 단계·후보 문서, 시작 초안(첫 줄 "홍보 단계: 시작"), 공개 확인(없으면 한글 파일 409
→
확인 → 200 → 다시 만들기 → 409, 사람 편집은 유지, 공용 PUT 으로 위조 못 함), 특허 출원 전 주의(다른
기능
상태는 `ctx.services` 의 Protocol 로만 — 가짜 서비스), 남의 것 404, 옛 요청 꼴(stage 없음) 그대로,
기존(단계 없는) 문서 열기·편집·다시 만들기·한글 파일, 원문공개 칸 없는 요약문 빼기.
자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from defusedxml import ElementTree

from rra.domain.rules import promo_stages as S
from rra.domain.rules.doc_refs import DOC_ID
from tests.entrypoints.test_projects_api import TODAY, client_for, make_settings, new_run, staff
from tests.fakes_promo import REPORT_VALUES, FakeOutcomes, FakePatents

OK_REF = {"doc_id": "alio:promo-fake-1"}
UNKNOWN_REF = {"doc_id": "alio:promo-fake-5"}  # 원문공개 칸 없음


def build(tmp_path):
    from rra.composition import build_api

    return build_api(make_settings(tmp_path), sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def app(tmp_path):
    return build(tmp_path)


@pytest.fixture
async def client(app):
    async with client_for(app) as c:
        yield c


def all_lines(data: bytes) -> list[str]:
    """한글 파일 본문의 맨 바깥 단락 글(순서대로)."""
    ns = {"hp": "http://www.hancom.co.kr/hwpml/2011/paragraph"}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = ElementTree.fromstring(z.read("Contents/section0.xml"))
    return ["".join(p.itertext()) for p in root.findall("hp:p", ns)]


def first_lines(data: bytes) -> list[str]:
    return all_lines(data)[:3]


async def project_with_run(c, h) -> str:
    rid = await new_run(c, h)
    r = await c.get(f"/v1/runs/{rid}/project", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["project"]["id"]


async def start_draft(c, h, pid, kinds=("press", "news", "video")) -> dict:
    r = await c.post(
        "/v1/promo/ai/draft",
        json={"stage": "start", "kinds": list(kinds), "project_id": pid},
        headers=h,
    )
    assert r.status_code == 201, r.text
    return r.json()["promo"]


# ── 과제 폴더 [홍보문 만들기] ─────────────────────────────
async def test_stage_options_follow_the_project_stage(client):
    h = await staff(client)
    pid = await project_with_run(client, h)
    r = await client.get("/v1/promo/stages", params={"project_id": pid}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["project_stage"] == "proposal" and body["default_stage"] == "start"
    rows = {row["stage"]: row for row in body["stages"]}
    assert [s["kind_label"] for s in rows["start"]["sources"]] == ["제안서"]
    assert rows["interim"]["sources"] == [] and "중간 보고서로 고른" in rows["interim"]["missing"]
    # 과제 문서로 만들면 세 단계 모두 확인 필요, 종료의 공시 요약문만 확인 없음
    assert all(rows[s]["confirm_needed"] for s in ("start", "interim", "final"))
    assert rows["final"]["summary_confirm_needed"] is False
    assert rows["start"]["summary_confirm_needed"] is None
    assert not rows["start"]["caution"]["on"]  # 특허 문서 기능의 상태 메서드가 아직 없다 → 거짓
    # 수행 단계(보고서가 달림) → 기본 중간
    made = await client.post(
        f"/v1/projects/{pid}/docs",
        headers=h,
        json={
            "kind": "report",
            "title": "2027 중간보고서",
            "form_id": "bylaw_annex06",
            "content": {"values": REPORT_VALUES},
        },
    )
    assert made.status_code == 201, made.text
    body = (await client.get("/v1/promo/stages", params={"project_id": pid}, headers=h)).json()
    assert body["default_stage"] == "interim"
    rows = {row["stage"]: row for row in body["stages"]}
    assert [s["title"] for s in rows["interim"]["sources"]] == ["2027 중간보고서"]


async def test_start_draft_confirm_gate_redraft_and_edit(client):
    h = await staff(client)
    pid = await project_with_run(client, h)
    promo = await start_draft(client, h, pid)
    did = promo["doc_id"]
    assert promo["stage"] == "start" and promo["stage_line"] == "홍보 단계: 시작"
    assert promo["confirm"] == {"needed": True, "confirmed": False, "label": S.CONFIRM_LABEL}
    assert promo["source"]["line"].startswith("근거: 제안서")
    text = json.dumps(promo, ensure_ascii=False)
    assert "완료했다" not in text and "99%" not in text  # 가짜 AI 가 섞은 결과·지어낸 수치는 빠진다
    assert not DOC_ID.search(json.dumps(promo["source"], ensure_ascii=False))
    # 확인 전 — 한글 파일 409
    r = await client.get(f"/v1/promo/{did}/hwpx", headers=h)
    assert r.status_code == 409 and r.json()["detail"] == S.CONFIRM_NEEDED
    ok = await client.post(f"/v1/promo/{did}/confirm", json={"ok": True}, headers=h)
    assert ok.status_code == 200 and ok.json()["promo"]["confirm"]["confirmed"]
    r = await client.get(f"/v1/promo/{did}/hwpx", headers=h)
    assert r.status_code == 200
    assert first_lines(r.content)[:2] == [
        "홍보 단계: 시작",
        "초안 — 홍보 담당 확인 전 배포하지 마십시오",
    ]
    assert "%EC%97%B0%EA%B5%AC%EA%B3%BC%EC%A0%9C" in r.headers["content-disposition"]  # 연구과제
    # 사람 편집은 확인 유지
    view = (await client.get(f"/v1/promo/{did}", headers=h)).json()["promo"]
    saved = await client.put(
        f"/v1/promo/{did}",
        json={"base_version": view["version"], "news": {"title": "고친 소식", "body": []}},
        headers=h,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["promo"]["confirm"]["confirmed"]
    assert (await client.get(f"/v1/promo/{did}/hwpx", headers=h)).status_code == 200
    # 다시 만들기 → 확인을 지운다
    version = saved.json()["promo"]["version"]
    again = await client.post(
        f"/v1/promo/{did}/ai/redraft", json={"base_version": version}, headers=h
    )
    assert again.status_code == 200, again.text
    assert not again.json()["promo"]["confirm"]["confirmed"]
    assert (await client.get(f"/v1/promo/{did}/hwpx", headers=h)).status_code == 409
    # 목록에 단계·확인 표시
    rows = (await client.get("/v1/promo", headers=h)).json()["promos"]
    assert rows[0]["stage_label"] == "시작" and rows[0]["confirmed"] is False


async def test_common_put_cannot_forge_or_clear_the_confirmation(client):
    h = await staff(client)
    pid = await project_with_run(client, h)
    did = (await start_draft(client, h, pid, kinds=("news",)))["doc_id"]
    doc = (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
    forged = {**doc["content"], "promo_confirm": {"at": "x"}, "confirmed": True, "stage": "final"}
    r = await client.put(
        f"/v1/docs/{did}", json={"base_version": doc["version"], "content": forged}, headers=h
    )
    assert r.status_code == 200, r.text
    view = (await client.get(f"/v1/promo/{did}", headers=h)).json()["promo"]
    assert view["stage"] == "start" and not view["confirm"]["confirmed"]
    assert (await client.get(f"/v1/promo/{did}/hwpx", headers=h)).status_code == 409
    r = await client.put(
        f"/v1/docs/{did}",
        json={"base_version": view["version"], "meta": {"promo_confirm": {"at": "x"}}},
        headers=h,
    )
    assert r.status_code == 422  # meta 칸은 공용 경로에 없다
    # 확인한 뒤 공용 PUT 으로 지울 수도 없다
    await client.post(f"/v1/promo/{did}/confirm", json={"ok": True}, headers=h)
    doc = (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
    r = await client.put(
        f"/v1/docs/{did}",
        json={"base_version": doc["version"], "content": {**doc["content"], "news": None}},
        headers=h,
    )
    assert r.status_code == 200
    assert (await client.get(f"/v1/promo/{did}/hwpx", headers=h)).status_code == 200


async def test_other_people_get_404(app):
    async with client_for(app) as a, client_for(app) as b:
        ha = await staff(a)
        hb = await staff(b, "E2E-0002")
        pid = await project_with_run(a, ha)
        did = (await start_draft(a, ha, pid, kinds=("news",)))["doc_id"]
        assert (await b.get(f"/v1/promo/{did}", headers=hb)).status_code == 404
        r = await b.post(f"/v1/promo/{did}/confirm", json={"ok": True}, headers=hb)
        assert r.status_code == 404
        assert (await b.get(f"/v1/promo/{did}/hwpx", headers=hb)).status_code == 404
        r = await b.get("/v1/promo/stages", params={"project_id": pid}, headers=hb)
        assert r.status_code == 404
        r = await b.post(
            "/v1/promo/ai/draft",
            json={"stage": "start", "kinds": ["news"], "project_id": pid},
            headers=hb,
        )
        assert r.status_code == 404


async def test_patent_caution_from_other_feature_services(app):
    services = app.state.api_context.services
    old = services.get("patents"), services.get("outcomes")
    try:
        services["patents"] = FakePatents(has_docs=True)
        async with client_for(app) as c:
            h = await staff(c)
            pid = await project_with_run(c, h)
            row = (await c.get("/v1/promo/stages", params={"project_id": pid}, headers=h)).json()
            caution = {r["stage"]: r["caution"]["on"] for r in row["stages"]}
            assert caution == {"start": True, "interim": True, "final": False}
            promo = await start_draft(c, h, pid, kinds=("news",))
            assert promo["caution"]["on"] and promo["caution"]["title"] == S.CAUTION_TITLE
            did = promo["doc_id"]
            await c.post(f"/v1/promo/{did}/confirm", json={"ok": True}, headers=h)
            data = (await c.get(f"/v1/promo/{did}/hwpx", headers=h)).content
            assert any(S.CAUTION_TITLE in ln for ln in all_lines(data))
            # 출원 완료 표시 → 주의 없음 (지금 상태로 다시 본다)
            services["patents"] = FakePatents(has_docs=True, filed=True)
            view = (await c.get(f"/v1/promo/{did}", headers=h)).json()["promo"]
            assert not view["caution"]["on"] and view["caution"]["patent"] == "filed_notice"
            assert view["caution"]["filed_notice"] == S.FILED_NOTICE
            assert view["caution"]["title"] is None and view["caution"]["method_warning"] is None
            data = (await c.get(f"/v1/promo/{did}/hwpx", headers=h)).content
            assert S.FILED_NOTICE not in "".join(all_lines(data))  # 안내 줄은 화면에만
            # 예상 성과에서 특허를 고름 → 주의
            services["patents"] = None
            services["outcomes"] = FakeOutcomes(chose=True)
            view = (await c.get(f"/v1/promo/{did}", headers=h)).json()["promo"]
            assert view["caution"]["on"]
    finally:
        services["patents"], services["outcomes"] = old


async def test_old_request_shape_and_hidden_summaries(client):
    h = await staff(client)
    r = await client.get("/v1/promo/sources", params={"q": "선로 배수"}, headers=h)
    body = r.json()
    assert [s["ref"]["doc_id"] for s in body["sources"]] == [OK_REF["doc_id"]]
    assert (
        body["hidden"] == 1 and body["hidden_notice"] == "원문공개 여부를 알 수 없어 뺀 요약문 1건"
    )
    r = await client.post(
        "/v1/promo/ai/draft", json={"source_ref": UNKNOWN_REF, "kinds": ["news"]}, headers=h
    )
    assert r.status_code == 422  # id 로 보내도 같은 거절
    r = await client.post(
        "/v1/promo/ai/draft", json={"source_ref": OK_REF, "kinds": ["news"]}, headers=h
    )
    assert r.status_code == 201, r.text
    promo = r.json()["promo"]
    assert promo["stage"] == "final" and promo["stage_line"] == "홍보 단계: 종료"
    assert promo["confirm"]["needed"] is False  # 공시 요약문은 확인 없이 내려받는다
    data = (await client.get(f"/v1/promo/{promo['doc_id']}/hwpx", headers=h)).content
    assert first_lines(data)[0] == "홍보 단계: 종료"
    r = await client.post(f"/v1/promo/{promo['doc_id']}/confirm", json={"ok": True}, headers=h)
    assert r.status_code == 422


async def test_start_and_interim_need_a_project(client):
    h = await staff(client)
    for stage in ("start", "interim"):
        r = await client.post(
            "/v1/promo/ai/draft", json={"stage": stage, "kinds": ["news"]}, headers=h
        )
        assert r.status_code == 422 and "과제 폴더에서" in r.json()["detail"]
    r = await client.post(
        "/v1/promo/ai/draft", json={"stage": "after", "kinds": ["news"]}, headers=h
    )
    assert r.status_code == 422


async def test_legacy_documents_open_as_final(app):
    """지금 main 코드로 만든 꼴(content 에 stage 없음, meta 에 promo_stage 없음)을 그대로 둔다."""
    store = app.state.api_context.projects.store
    async with client_for(app) as c:
        h = await staff(c)
        r = await c.post(
            "/v1/promo/ai/draft", json={"source_ref": OK_REF, "kinds": ["press", "news"]}, headers=h
        )
        did = r.json()["promo"]["doc_id"]
        table = store._pd()["docs"]
        key = next(k for k in table if k[1] == did)
        doc = table[key]
        content = {k: v for k, v in doc.content.items() if k != "stage"}
        meta = {k: v for k, v in doc.meta.items() if k != "promo_stage"}
        legacy = doc.model_copy(
            update={
                "content": content,
                "meta": meta,
                "title": "성과 홍보문 — 선로 배수 상태 영상 판독 연구 (가짜)",
            }
        )
        table[key] = legacy
        store._pd()["versions"][key] = {legacy.version: legacy}
        assert "stage" not in legacy.content and set(legacy.meta) == {"promo_source"}

        view = (await c.get(f"/v1/promo/{did}", headers=h)).json()["promo"]
        assert view["stage"] == "final" and view["stage_label"] == "종료"
        assert view["confirm"]["needed"] is False and view["basis"] == "summary"
        assert view["title"].startswith("성과 홍보문")  # 기존 제목은 고쳐 쓰지 않는다
        assert "stage" not in table[key].content  # 읽기만 했다 — 파일은 고쳐 쓰지 않는다
        rows = (await c.get("/v1/promo", headers=h)).json()["promos"]
        assert rows[0]["stage"] == "final"
        data = (await c.get(f"/v1/promo/{did}/hwpx", headers=h)).content
        assert first_lines(data)[0] == "홍보 단계: 종료"
        saved = await c.put(
            f"/v1/promo/{did}",
            json={"base_version": view["version"], "news": {"title": "고친 소식", "body": []}},
            headers=h,
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["promo"]["news"]["title"] == "고친 소식"
        again = await c.post(
            f"/v1/promo/{did}/ai/redraft",
            json={"base_version": saved.json()["promo"]["version"]},
            headers=h,
        )
        assert again.status_code == 200, again.text
        assert again.json()["promo"]["stage"] == "final"
        # 과제 폴더 문서 카드의 종류 이름
        doc = (await c.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
        assert doc["kind_label"] == "연구과제 홍보문"


# ── 관리자: 원문공개 칸 없는 요약문의 공개 확인 (2026-12-21 소유자 결정) ─────
async def test_admin_disclosure_switch(app):
    from tests.entrypoints.test_projects_api import AUTH, guest

    async with client_for(app) as c:
        url = "/v1/promo/admin/disclosure"
        hs = await staff(c)
        assert (await c.get(url, headers=hs)).status_code == 403
        r = await c.post(url, json={"doc_id": UNKNOWN_REF["doc_id"], "on": True}, headers=hs)
        assert r.status_code == 403
    async with client_for(app) as g:
        hg = await guest(g)
        assert (await g.get(url, headers=hg)).status_code == 403
    async with client_for(app) as a:
        body = (await a.get(url, headers=AUTH)).json()
        assert [r["title"] for r in body["rows"]] == ["선로 배수 원문공개 칸 없는 요약 (가짜)"]
        assert body["count"] == 1 and body["hidden_count"] == 1 and body["on_count"] == 0
        assert body["rows"][0]["on"] is False and body["rows"][0]["department"] == "기술연구처"
        # 비공개·진행 중·internal 요약문은 켤 수 없다(켜도 목록에 나오지 않으므로)
        for ref in ("alio:promo-fake-2", "alio:promo-fake-3", OK_REF["doc_id"], "alio:none"):
            r = await a.post(url, json={"doc_id": ref, "on": True}, headers=AUTH)
            assert r.status_code == 422, ref
        r = await a.post(url, json={"doc_id": UNKNOWN_REF["doc_id"], "on": True}, headers=AUTH)
        assert r.status_code == 200 and r.json()["row"]["on"] is True
        assert r.json()["row"]["on_since"] == TODAY.isoformat()
        body = (await a.get(url, headers=AUTH)).json()
        assert body["on_count"] == 1 and body["hidden_count"] == 0
    async with client_for(app) as c:
        hs = await staff(c)
        rows = (await c.get("/v1/promo/sources", params={"q": "선로 배수"}, headers=hs)).json()
        assert UNKNOWN_REF["doc_id"] in [s["ref"]["doc_id"] for s in rows["sources"]]
        assert rows["hidden"] == 0
        made = await c.post(
            "/v1/promo/ai/draft", json={"source_ref": UNKNOWN_REF, "kinds": ["news"]}, headers=hs
        )
        assert made.status_code == 201, made.text
    async with client_for(app) as a:
        r = await a.post(url, json={"doc_id": UNKNOWN_REF["doc_id"], "on": False}, headers=AUTH)
        assert r.status_code == 200 and r.json()["row"]["on"] is False
    async with client_for(app) as c:
        hs = await staff(c)
        rows = (await c.get("/v1/promo/sources", params={"q": "선로 배수"}, headers=hs)).json()
        assert UNKNOWN_REF["doc_id"] not in [s["ref"]["doc_id"] for s in rows["sources"]]
        again = await c.post(
            "/v1/promo/ai/draft", json={"source_ref": UNKNOWN_REF, "kinds": ["news"]}, headers=hs
        )
        assert again.status_code == 422


async def test_filed_notice_shows_in_every_stage_even_without_patent_docs(app):
    """출원 완료 표시가 켜진 과제 — 특허 문서가 없어도 종료(공시 요약문) 홍보문까지 화면에
    안내 한 줄."""
    services = app.state.api_context.services
    old = services.get("patents")
    try:
        services["patents"] = FakePatents(has_docs=False, filed=True)
        async with client_for(app) as c:
            h = await staff(c)
            pid = (await c.post("/v1/projects", json={"title": "지어낸 과제"}, headers=h)).json()[
                "project"
            ]["id"]
            row = (await c.get("/v1/promo/stages", params={"project_id": pid}, headers=h)).json()
            assert [r["caution"]["patent"] for r in row["stages"]] == ["filed_notice"] * 3
            assert all(r["caution"]["filed_notice"] == S.FILED_NOTICE for r in row["stages"])
            r = await c.post(
                "/v1/promo/ai/draft",
                json={"source_ref": OK_REF, "kinds": ["news"], "project_id": pid},
                headers=h,
            )
            assert r.status_code == 201, r.text
            promo = r.json()["promo"]
            assert promo["stage"] == "final"
            assert promo["caution"]["patent"] == "filed_notice" and not promo["caution"]["on"]
            assert promo["caution"]["filed_notice"] == S.FILED_NOTICE
            data = (await c.get(f"/v1/promo/{promo['doc_id']}/hwpx", headers=h)).content
            assert S.FILED_NOTICE not in "".join(all_lines(data))  # 한글 파일에는 넣지 않는다
            services["patents"] = FakePatents(has_docs=True, filed=False)
            view = (await c.get(f"/v1/promo/{promo['doc_id']}", headers=h)).json()["promo"]
            assert view["caution"]["patent"] == "none"  # 종료는 출원 전 주의 없음
    finally:
        services["patents"] = old


# ── 보고서 중간·완료 고르기 (공용 문서 경로 + 홍보문 화면에서 묻기) ─────────
async def test_report_phase_on_the_common_doc_path_and_asked_in_promo(client):
    h = await staff(client)
    pid = (await client.post("/v1/projects", json={"title": "지어낸 과제"}, headers=h)).json()[
        "project"
    ]["id"]
    base = {"kind": "report", "title": "연구완료 (중간) 보고서", "form_id": "bylaw_annex06"}
    bad = await client.post(
        f"/v1/projects/{pid}/docs",
        json={**base, "content": {"values": REPORT_VALUES, "report_phase": "middle"}},
        headers=h,
    )
    assert bad.status_code == 422 and "중간 보고서" in bad.json()["detail"]
    made = await client.post(
        f"/v1/projects/{pid}/docs",
        json={**base, "content": {"values": REPORT_VALUES, "report_phase": "interim"}},
        headers=h,
    )
    assert made.status_code == 201, made.text
    doc = made.json()["doc"]
    assert doc["content"]["report_phase"] == "interim"
    # 내용을 통째로 다시 보내도(고른 값 없이) 고른 값은 남는다, 보내면 바뀐다
    kept = await client.put(
        f"/v1/docs/{doc['id']}",
        json={"base_version": doc["version"], "content": {"values": REPORT_VALUES}},
        headers=h,
    )
    assert kept.json()["doc"]["content"]["report_phase"] == "interim"
    rows = (await client.get("/v1/promo/stages", params={"project_id": pid}, headers=h)).json()
    by = {r["stage"]: r for r in rows["stages"]}
    assert [s["title"] for s in by["interim"]["sources"]] == ["연구완료 (중간) 보고서"]
    changed = await client.put(
        f"/v1/docs/{doc['id']}",
        json={
            "base_version": kept.json()["doc"]["version"],
            "content": {"values": REPORT_VALUES, "report_phase": "final"},
        },
        headers=h,
    )
    assert changed.json()["doc"]["content"]["report_phase"] == "final"
    # 고른 값 없는 공식 이름 보고서 — 묻는다
    plain = await client.post(
        f"/v1/projects/{pid}/docs", json={**base, "content": {"values": REPORT_VALUES}}, headers=h
    )
    plain_id = plain.json()["doc"]["id"]
    rows = (await client.get("/v1/promo/stages", params={"project_id": pid}, headers=h)).json()
    by = {r["stage"]: r for r in rows["stages"]}
    assert [s["ref"]["doc_id"] for s in by["interim"]["ask"]] == [plain_id]
    assert by["interim"]["ask_notice"] == S.ASK_PHASE and by["start"]["ask"] == []
    r = await client.post(
        "/v1/promo/ai/draft",
        json={
            "stage": "interim",
            "kinds": ["news"],
            "project_id": pid,
            "source_docs": [plain_id],
            "report_phases": {plain_id: "interim"},
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    saved = (await client.get(f"/v1/docs/{plain_id}", headers=h)).json()["doc"]
    assert saved["content"]["report_phase"] == "interim"  # 다음에는 묻지 않는다
    rows = (await client.get("/v1/promo/stages", params={"project_id": pid}, headers=h)).json()
    assert all(r["ask"] == [] for r in rows["stages"])
    r = await client.post(
        "/v1/promo/ai/draft",
        json={
            "stage": "interim",
            "kinds": ["news"],
            "project_id": pid,
            "report_phases": {plain_id: "x"},
        },
        headers=h,
    )
    assert r.status_code == 422


async def test_human_edit_breaking_stage_rules_is_saved_with_a_warning(client):
    h = await staff(client)
    pid = await project_with_run(client, h)
    promo = await start_draft(client, h, pid, kinds=("news",))
    assert promo["stage_warning"] is None
    r = await client.put(
        f"/v1/promo/{promo['doc_id']}",
        json={
            "base_version": promo["version"],
            "news": {"title": "착수", "body": ["판독 기술을 개발했다."]},
        },
        headers=h,
    )
    assert r.status_code == 200, r.text  # 막지 않는다(사람 책임)
    assert r.json()["promo"]["stage_warning"].startswith("시작 단계에 맞지 않는 결과·성과 표현")


async def test_report_field_over_5000_chars_is_422(client):
    h = await staff(client)
    pid = (await client.post("/v1/projects", json={"title": "지어낸 과제"}, headers=h)).json()[
        "project"
    ]["id"]
    body = {"kind": "report", "title": "중간", "form_id": "bylaw_annex06"}
    r = await client.post(
        f"/v1/projects/{pid}/docs",
        json={**body, "content": {"values": {"goal": ["가" * 5001]}, "report_phase": "interim"}},
        headers=h,
    )
    assert r.status_code == 422 and r.json()["detail"] == "보고서 칸 하나는 5,000자까지입니다."
    made = await client.post(
        f"/v1/projects/{pid}/docs",
        json={**body, "content": {"values": {"goal": ["가" * 10]}, "report_phase": "interim"}},
        headers=h,
    )
    doc = made.json()["doc"]
    r = await client.put(
        f"/v1/docs/{doc['id']}",
        json={"base_version": doc["version"], "content": {"values": {"results": ["나" * 5001]}}},
        headers=h,
    )
    assert r.status_code == 422
