"""특허 문서 3종 REST (ADR 0104) — 가짜 모드 앱(build_api). 실제 포트·외부 호출 없음.

경로·분류(`/ai/`), 로그인 필요, 스위치 off 404·features false·공용 경로 422, 남의 문서 404, 제안서 →
조사서 → 신고서(발명자 빈칸) → 명세서(자동 점검) → 점검(저장 전 글) → 한글 파일(세 문서 모두 첫 줄
"변리사 검토용 초안"), 공용 경로 저장 규칙(만들기 422·앱 칸 유지·발명자 빈칸·명세서 다시 점검), 공용
계정, 응답에 내부 번호 없음. 자료는 모두 가짜 모드의 지어낸 시드 문서다.
"""

from __future__ import annotations

import io
import json
import re
import zipfile

import pytest

from rra.domain.models.patents import REVIEW_BANNER
from rra.domain.rules import guest_cap
from rra.domain.rules.doc_refs import DOC_ID
from tests.entrypoints.test_projects_api import (
    TODAY,
    client_for,
    guest,
    make_settings,
    new_run,
    staff,
)

ROUTES = {
    ("POST", "/v1/patents/ai/prior-art"),
    ("POST", "/v1/patents/{doc_id}/ai/disclosure"),
    ("POST", "/v1/patents/{doc_id}/ai/spec"),
    ("POST", "/v1/patents/{doc_id}/check"),
    ("GET", "/v1/patents"),
    ("GET", "/v1/patents/{doc_id}"),
    ("GET", "/v1/patents/{doc_id}/hwpx"),
    ("GET", "/v1/patents/projects/{project_id}/filing"),  # [특허 출원 완료] 표시 (E1)
    ("PUT", "/v1/patents/projects/{project_id}/filing"),
}


def build(tmp_path, *, patents_yaml: str | None = None):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    if patents_yaml is not None:
        (settings.config_dir / "patents.yaml").write_text(patents_yaml, encoding="utf-8")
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


def hwpx_texts(data: bytes) -> list[str]:
    z = zipfile.ZipFile(io.BytesIO(data))
    names = sorted(n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n))
    return [t for n in names for t in re.findall(r"<hp:t>([^<]*)</hp:t>", z.read(n).decode())]


async def chain(c, h) -> tuple[str, dict, dict, dict]:
    rid = await new_run(c, h)
    r = await c.post("/v1/patents/ai/prior-art", json={"run_id": rid}, headers=h)
    assert r.status_code == 201, r.text
    prior = r.json()["patent"]
    r = await c.post(f"/v1/patents/{prior['doc_id']}/ai/disclosure", headers=h)
    assert r.status_code == 201, r.text
    disc = r.json()["patent"]
    r = await c.post(f"/v1/patents/{disc['doc_id']}/ai/spec", headers=h)
    assert r.status_code == 201, r.text
    return rid, prior, disc, r.json()["patent"]


# ── 경로·분류·스위치 ─────────────────────────────────────
async def test_routes_and_post_classification(app):
    found = {
        (m, r.path)
        for r in app.routes
        for m in (getattr(r, "methods", None) or set())
        if getattr(r, "include_in_schema", False) and r.path.startswith("/v1/patents")
    }
    assert found == ROUTES
    for path in (
        "/v1/patents/ai/prior-art",
        "/v1/patents/d-abc/ai/disclosure",
        "/v1/patents/d-abc/ai/spec",
    ):
        assert guest_cap.is_ai_call("POST", path)
    assert guest_cap.is_plain_post("/v1/patents/d-abc/check")  # 점검은 AI 없음
    assert "patents" not in app.state.api_context.daily_job_fns  # 예약·하루 일 없음
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["features"]["patents"] is True


async def test_login_required(client):
    assert (await client.get("/v1/patents")).status_code == 401
    r = await client.post("/v1/patents/ai/prior-art", json={"run_id": "r-x"})
    assert r.status_code in (401, 403)


async def test_switch_off_is_404_and_shared_paths_refuse_the_kinds(tmp_path):
    app = build(tmp_path, patents_yaml="enabled: false\n")
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["patents"] is False
        for method, path in ROUTES:
            url = path.replace("{doc_id}", "d-abc").replace("{project_id}", "p-aaaaaaaaaaaa")
            r = await c.request(method, url, headers=h, json={})
            assert r.status_code == 404, path
        rid = await new_run(c, h)
        pid = (await c.get(f"/v1/runs/{rid}/project", headers=h)).json()["project"]["id"]
        for kind in ("prior_art", "invention_disclosure", "patent_spec"):
            r = await c.post(
                f"/v1/projects/{pid}/docs",
                headers=h,
                json={"kind": kind, "title": "직접", "content": {}},
            )
            assert r.status_code == 422, kind


# ── 전 과정 ──────────────────────────────────────────────
async def test_run_to_prior_art_disclosure_spec_check_and_hwpx(client):
    h = await staff(client)
    rid, prior, disc, spec = await chain(client, h)
    pid = (await client.get(f"/v1/runs/{rid}/project", headers=h)).json()["project"]["id"]

    # 조사서 — 표는 검색 결과 그대로, 대비 분석, 검색식·조사 시각, 표시
    assert prior["banner"] == REVIEW_BANNER and prior["step"] == 1 and prior["project_id"] == pid
    pa = prior["prior_art"]
    assert pa["source"]["label"] == "제안서" and pa["summary"]
    assert len(pa["patents"]) == 2 and pa["search"]["found"] == 2
    row = pa["patents"][0]
    assert row["number"].startswith("10-") and row["applicant"] == "가상기술 주식회사"
    assert row["gist"] and row["difference"] and not row["no_comparison"]
    assert pa["search"]["searched_at"] and pa["search"]["query_text"]
    assert pa["dropped"] >= 2 and "뺐습니다" in pa["dropped_notice"]
    assert prior["next_kind"] == "invention_disclosure"
    no_internal_ids(prior)

    # 신고서 — 발명자·기여도 빈칸·고칠 수 없음, 양식 원본 없음 안내
    assert disc["step"] == 2 and disc["banner"] == REVIEW_BANNER
    d = disc["disclosure"]
    items = {i["key"]: i for i in d["items"]}
    assert items["inventors"]["value"] == "" and items["contribution"]["value"] == ""
    assert not items["inventors"]["editable"] and items["inventors"]["hint"]
    assert items["prior_art"]["who"] == "app" and items["prior_art"]["value"]
    assert items["disclosure_status"]["editable"] and items["disclosure_status"]["value"] == ""
    assert "양식 원본이 없어" in d["form_note"] and "사내 양식과" in d["form_note"]
    assert d["dropped"] >= 1
    no_internal_ids(disc)

    # 명세서 — 독립항·종속항, 자동 점검(가짜 AI 가 일부러 넣은 문제), 도면 안내
    assert spec["step"] == 3 and spec["next_kind"] is None
    s = spec["spec"]
    assert s["independent"] == 1 and len(s["claims"]) == 2
    assert s["claims"][1]["line"].startswith("【청구항 2】 제1항에 있어서,")
    codes = [i["code"] for i in s["check"]["issues"]]
    # 가짜 AI 가 일부러 넣은 것: 부호표에 "60 임계값"(신고서에 없는 이름 — 그 줄과 그 부호를 쓴
    # 문장을
    # 버림), "판단부(120)"(부호표 이름과 달라 괄호 숫자가 수치로 남아 버림), 쓰이지 않는 130,
    # 청구항의 알림부
    assert codes == ["unused_sign", "claim_term", "claim_unsupported"]
    assert s["check"]["ok"] is False and s["check"]["checked_at"]
    assert [x["sign"] for x in s["reference_signs"]] == ["100", "110", "120", "130"]
    body_text = json.dumps(s["sections"], ensure_ascii=False)
    assert "임계값" not in body_text and "판단부" not in body_text
    assert "신고서·과제 글에 없는 이름의 부호" in s["dropped_notice"]
    assert "도면은 직접 그려 주십시오" in s["drawings_note"]
    assert spec["chain"] == {
        "prior_art": prior["doc_id"],
        "invention_disclosure": disc["doc_id"],
        "patent_spec": spec["doc_id"],
    }
    no_internal_ids(spec)

    # 저장 전 글 점검 — 부호를 고치면 문제가 사라진다(저장하지 않는다)
    fixed = {
        "sections": {x["key"]: x["lines"] for x in s["sections"]}
        | {"embodiment": ["감지부(110)는 대상의 상태를 감지해 신호를 낸다."]},
        "reference_signs": [x for x in s["reference_signs"] if x["sign"] != "130"],
        "claims": [
            {"kind": c["kind"], "refers": c["refers"], "text": c["text"]} for c in s["claims"][:1]
        ],
    }
    r = await client.post(f"/v1/patents/{spec['doc_id']}/check", json=fixed, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["check"]["ok"] is True and r.json()["banner"] == REVIEW_BANNER
    r = await client.post(f"/v1/patents/{spec['doc_id']}/check", headers=h)  # 몸통 없음 — 저장된 글
    assert r.json()["check"]["total"] == 3
    # 사람이 고친 글은 점검만(버리지 않는다) — 같은 부호 다른 이름
    edited = {**fixed, "sections": fixed["sections"] | {"embodiment": ["판단부(120)가 판단한다."]}}
    r = await client.post(f"/v1/patents/{spec['doc_id']}/check", json=edited, headers=h)
    assert [i["code"] for i in r.json()["check"]["issues"]] == ["sign_names"]
    r = await client.post(f"/v1/patents/{prior['doc_id']}/check", headers=h)
    assert r.status_code == 409  # 명세서만 점검한다

    # 목록·과제 필터
    r = await client.get("/v1/patents", headers=h)
    assert {d["kind"] for d in r.json()["docs"]} == {
        "prior_art",
        "invention_disclosure",
        "patent_spec",
    }
    assert r.json()["banner"] == REVIEW_BANNER
    r = await client.get(f"/v1/patents?project_id={pid}", headers=h)
    assert len(r.json()["docs"]) == 3

    # 한글 파일 — 세 문서 모두 첫 줄 표시, 발명자 빈칸
    for doc, name in (
        (prior, "선행기술 조사서"),
        (disc, "직무발명 신고서 초안"),
        (spec, "특허 명세서·청구항 초안"),
    ):
        r = await client.get(f"/v1/patents/{doc['doc_id']}/hwpx", headers=h)
        assert r.status_code == 200 and r.headers["content-type"] == "application/hwp+zip"
        texts = hwpx_texts(r.content)
        assert texts[0] == REVIEW_BANNER and texts[1] == name
        assert not any(DOC_ID.search(t) for t in texts)
    disc_texts = [
        t
        for t in hwpx_texts(
            (await client.get(f"/v1/patents/{disc['doc_id']}/hwpx", headers=h)).content
        )
        if t
    ]
    assert disc_texts[-1] == "【기여도】" and disc_texts[-2] == "【발명자】"


async def test_shared_paths_keep_app_fields_and_blank_inventors(client):
    h = await staff(client)
    _, prior, disc, spec = await chain(client, h)

    async def put(doc, content):
        return await client.put(
            f"/v1/docs/{doc['doc_id']}",
            json={"base_version": doc["version"], "content": content},
            headers=h,
        )

    # 조사서: 요약·대비 분석 글만, 표·검색식은 지금 값
    ref = prior["prior_art"]["patents"][0]["ref"]
    r = await put(
        prior,
        {
            "summary": ["사람이 고친 요약."],
            "comparisons": [{"ref": ref, "common": "", "difference": "사람이 고친 차이."}],
            "patents": [],
            "search": {"queries": ["바꿈"]},
        },
    )
    assert r.status_code == 200, r.text
    got = (await client.get(f"/v1/patents/{prior['doc_id']}", headers=h)).json()["patent"][
        "prior_art"
    ]
    assert got["summary"] == ["사람이 고친 요약."] and len(got["patents"]) == 2
    assert got["patents"][0]["difference"] == "사람이 고친 차이."
    assert got["patents"][1]["no_comparison"] is True
    assert got["search"]["query_text"] == prior["prior_art"]["search"]["query_text"]

    # 신고서: 발명자·기여도는 저장해도 빈칸
    values = {i["key"]: i["value"] for i in disc["disclosure"]["items"]}
    values |= {
        "inventors": "가상 발명자",
        "contribution": "100",
        "disclosure_status": "공개한 적 없음",
    }
    r = await put(disc, {"values": values})
    assert r.status_code == 200, r.text
    items = {
        i["key"]: i
        for i in (await client.get(f"/v1/patents/{disc['doc_id']}", headers=h)).json()["patent"][
            "disclosure"
        ]["items"]
    }
    assert items["inventors"]["value"] == "" and items["contribution"]["value"] == ""
    assert items["disclosure_status"]["value"] == "공개한 적 없음"

    # 명세서: 고친 글을 저장하면 다시 점검한다 / 부호 꼴이 아니면 422
    s = spec["spec"]
    content = {
        "sections": {x["key"]: x["lines"] for x in s["sections"]}
        | {"embodiment": ["감지부(110)는 대상의 상태를 감지해 신호를 낸다."]},
        "reference_signs": [x for x in s["reference_signs"] if x["sign"] != "130"],
        "claims": [{"kind": "independent", "refers": None, "text": s["claims"][0]["text"]}],
    }
    r = await put(spec, content)
    assert r.status_code == 200, r.text
    view = (await client.get(f"/v1/patents/{spec['doc_id']}", headers=h)).json()["patent"]["spec"]
    assert view["check"]["ok"] is True and len(view["claims"]) == 1
    r = await put(
        {**spec, "version": spec["version"] + 1},
        {**content, "reference_signs": [{"sign": "가나", "name": "x"}]},
    )
    assert r.status_code == 422 and "부호는" in r.text


async def test_other_people_and_wrong_kinds_are_404(app):
    async with client_for(app) as c1, client_for(app) as c2:
        h1 = await staff(c1, "E2E-0001")
        h2 = await staff(c2, "E2E-0002")
        _, prior, disc, spec = await chain(c1, h1)
        for doc in (prior, disc, spec):
            assert (await c2.get(f"/v1/patents/{doc['doc_id']}", headers=h2)).status_code == 404
            assert (
                await c2.get(f"/v1/patents/{doc['doc_id']}/hwpx", headers=h2)
            ).status_code == 404
        r = await c2.post(f"/v1/patents/{prior['doc_id']}/ai/disclosure", headers=h2)
        assert r.status_code == 404
        r = await c2.post(f"/v1/patents/{spec['doc_id']}/check", headers=h2)
        assert r.status_code == 404
        rid = await new_run(c1, h1)
        r = await c2.post("/v1/patents/ai/prior-art", json={"run_id": rid}, headers=h2)
        assert r.status_code == 404
        # 순서가 아닌 단계 — 409
        r = await c1.post(f"/v1/patents/{prior['doc_id']}/ai/spec", headers=h1)
        assert r.status_code == 409
        r = await c1.post("/v1/patents/ai/prior-art", json={}, headers=h1)
        assert r.status_code == 422


async def test_guest_can_use_it(client):
    h = await guest(client)
    _, prior, disc, spec = await chain(client, h)
    assert prior["prior_art"]["patents"] and spec["spec"]["claims"]
    no_internal_ids(spec)
