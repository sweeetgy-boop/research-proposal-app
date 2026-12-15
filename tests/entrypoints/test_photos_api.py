"""현황 사진 REST (ADR 0086, 계약 5절) — 가짜 모드 앱 + 실제 격리 다시 인코딩.

경로 목록·공용 계정 상한 표, 올리기(형식 판별·크기 상한·EXIF 제거), 보관함 확인·내려받기·지우기,
소유자 격리(남의 것·없는 것 404, 로그인 없음 401, CSRF), 제안서 만들기의 사진 확인(422 code),
제안서 묶음 조회·추가·바꾸기·순서·표시·삭제(새 버전), 초안·버전 응답의 photos, 마무리 HWPX.
시험 사진은 코드로 만든 무늬 그림이다."""

from __future__ import annotations

import asyncio
import io
import shutil
from pathlib import Path

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr

from rra.domain.rules import guest_cap
from rra.settings import Settings
from tests.entrypoints.test_api import AUTH, TOKEN

ROOT = Path(__file__).parents[2]
RUN = "/v1/runs/{run_id}/photos"
CONTRACT = {
    ("POST", "/v1/photos"),
    ("GET", "/v1/photos/config"),
    ("GET", "/v1/photos"),
    ("GET", "/v1/photos/{photo_id}/image"),
    ("DELETE", "/v1/photos/{photo_id}"),
    ("GET", RUN),
    ("POST", RUN),
    ("POST", f"{RUN}/order"),
    ("PUT", f"{RUN}/{{group_id}}"),
    ("DELETE", f"{RUN}/{{group_id}}"),
    ("POST", f"{RUN}/{{group_id}}/ref"),
    ("GET", f"{RUN}/{{photo_id}}/image"),
}
IDEA = {
    "current_state": "선로 배수 불량으로 노반 침하가 반복됨",
    "root_cause": "배수로 막힘",
    "limitation": "점검 주기가 길다",
    "goal": "배수 개선",
    "acknowledged": True,
}
UPLOAD = {**AUTH, "content-type": "application/octet-stream"}


def stripes(w: int = 640, h: int = 480, *, exif: bool = False) -> bytes:
    """세로 줄무늬 무늬 그림 (JPG). exif=True 면 회전 6·GPS 를 넣는다."""
    im = Image.new("RGB", (w, h), (255, 255, 255))
    for x in range(0, w, 40):
        im.paste(Image.new("RGB", (20, h), (0, 0, 200)), (x, 0))
    buf = io.BytesIO()
    kw = {}
    if exif:
        data = Image.Exif()
        data[0x0112] = 6
        gps = data.get_ifd(0x8825)
        gps[1], gps[2] = "N", (37.0, 33.0, 0.0)
        kw["exif"] = data
    im.save(buf, "JPEG", **kw)
    return buf.getvalue()


@pytest.fixture
async def app(tmp_path):
    from rra.composition import build_api

    config = tmp_path / "config"
    shutil.copytree(ROOT / "config", config, ignore=shutil.ignore_patterns("proposal_korail.hwpx"))
    pipeline = config / "pipeline.yaml"  # 재순위 모델 폴더가 있는 기계에서도 모델 없이 돈다
    pipeline.write_text(pipeline.read_text().replace("reranker: true", "reranker: false"))
    settings = Settings(
        _env_file=None,
        fake_llm=True,
        api_token=SecretStr(TOKEN),
        config_dir=config,
        runs_dir=tmp_path / "runs",
        db_path=tmp_path / "never.sqlite",
        data_dir=tmp_path / "data",
        static_dir=tmp_path / "no-dist",
    )
    return build_api(settings, sse_poll_sec=0.01)


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def upload(c, data: bytes, headers=UPLOAD):
    return await c.post("/v1/photos", content=data, headers=headers)


async def _wait(c, rid, want):
    status = None
    for _ in range(3000):
        status = (await c.get(f"/v1/runs/{rid}", headers=AUTH)).json()["status"]
        if status in want:
            return status
        await asyncio.sleep(0.01)
    return status


async def staff(c, number: str) -> tuple[dict, dict]:
    r = await c.post("/v1/session", json={"kind": "staff", "staff_no": number})
    assert r.status_code == 200
    return {"rra_session": r.cookies["rra_session"]}, {"X-RRA-CSRF": r.json()["csrf"]}


def test_paths_match_the_contract_and_posts_are_plain(app):
    from rra.entrypoints.api.photo_routes import register

    assert register  # 앱에 붙어 있다
    found = {
        (route.methods and m, route.path)
        for route in app.routes
        for m in getattr(route, "methods", set()) or set()
        if "photos" in getattr(route, "path", "")
    }
    assert {(m, p) for m, p in found} == CONTRACT
    rid = "20261215090000-abcd1234"
    for method, path in CONTRACT:
        if method == "POST":
            real = path.replace("{run_id}", rid).replace("{group_id}", "pgabc123")
            assert guest_cap.is_plain_post(real) and not guest_cap.is_ai_call("POST", real)


async def test_config(client):
    body = (await client.get("/v1/photos/config", headers=AUTH)).json()
    assert body["enabled"] is True and body["formats"] == ["JPG", "PNG", "HEIC"]
    assert body["accept"] == "image/jpeg,image/png,image/heic,image/heif"
    assert body["max_total"] == 8 and body["max_side"] == 4 and body["max_sequence"] == 6
    assert body["sections"][0] == {"key": "tech_importance", "title": "2-가-(2) 기술적 중요도"}
    assert body["privacy_notice"].startswith("얼굴·차량번호")


async def test_upload_reencodes_and_strips_exif(client):
    r = await upload(client, stripes(exif=True))
    assert r.status_code == 201, r.text
    photo = r.json()["photo"]
    assert len(photo["id"]) == 32 and photo["format"] == "jpeg" and photo["source_format"] == "jpeg"
    assert (photo["width"], photo["height"]) == (480, 640)  # 회전 반영
    assert photo["url"] == f"/v1/photos/{photo['id']}/image" and photo["expires_at"]
    img = await client.get(photo["url"], headers=AUTH)
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert "private" in img.headers["cache-control"]  # 보안 헤더가 no-store 를 더한다 (그림과 같음)
    stored = Image.open(io.BytesIO(img.content))
    assert len(stored.getexif()) == 0 and stored.size == (480, 640)
    listed = (await client.get(f"/v1/photos?ids={photo['id']},{'a' * 32}", headers=AUTH)).json()
    assert [p["id"] for p in listed["photos"]] == [photo["id"]] and listed["missing"] == ["a" * 32]
    assert (await client.delete(f"/v1/photos/{photo['id']}", headers=AUTH)).status_code == 204
    assert (await client.get(photo["url"], headers=AUTH)).status_code == 404
    assert (await client.delete(f"/v1/photos/{photo['id']}", headers=AUTH)).status_code == 204


async def test_upload_refusals_carry_codes(client):
    text = await upload(client, "이것은 사진이 아닙니다".encode() * 10)  # 이름만 .jpg 인 글자 파일
    assert text.status_code == 415 and text.json()["code"] == "photo_type"
    assert text.headers["content-type"].startswith("application/problem+json")
    big = await upload(client, b"\xff\xd8\xff" + b"0" * (10 * 1024 * 1024 + 8192))
    assert big.status_code == 413 and big.json()["code"] == "photo_too_large"
    broken = await upload(client, stripes()[:300])
    assert broken.status_code == 422 and broken.json()["code"] == "photo_unreadable"
    gif = await upload(client, b"GIF89a" + b"\0" * 100)
    assert gif.status_code == 415
    # 다른 경로의 몸통 상한은 그대로 (64KB)
    r = await client.post("/v1/precheck", content=b"{" + b" " * 70_000 + b"}", headers=UPLOAD)
    assert r.status_code == 413 and "code" not in r.json()


async def test_login_owner_isolation_and_csrf(client):
    assert (await upload(client, stripes(), headers={})).status_code == 401
    jar_a, csrf_a = await staff(client, "E2E-0001")
    client.cookies.clear()
    no_csrf = await client.post("/v1/photos", content=stripes(), cookies=jar_a)
    assert no_csrf.status_code == 403
    r = await client.post("/v1/photos", content=stripes(), cookies=jar_a, headers=csrf_a)
    assert r.status_code == 201, r.text
    pid = r.json()["photo"]["id"]
    assert (await client.get(f"/v1/photos/{pid}/image", cookies=jar_a)).status_code == 200
    client.cookies.clear()
    jar_b, _csrf_b = await staff(client, "E2E-0002")
    client.cookies.clear()
    other = await client.get(f"/v1/photos/{pid}/image", cookies=jar_b)
    assert other.status_code == 404  # 남의 것 = 없는 것
    assert (await client.get(f"/v1/photos?ids={pid}", cookies=jar_b)).json()["missing"] == [pid]
    assert (await client.get("/v1/photos/../etc/image", cookies=jar_b)).status_code == 404


async def test_run_with_photos_end_to_end(client):
    ids = []
    for _ in range(3):
        r = await upload(client, stripes())
        assert r.status_code == 201
        ids.append(r.json()["photo"]["id"])
    group = {
        "id": "pgside01",
        "caption": "노반 침하 현황",
        "photos": [{"id": ids[0]}, {"id": ids[1]}],
    }
    # 설명이 비면 판정 전에 422 (code)
    bad = {**IDEA, "photos": [{**group, "caption": ""}]}
    r = await client.post("/v1/runs", json=bad, headers=AUTH)
    assert r.status_code == 422 and r.json()["code"] == "photo_caption"
    gone = {**IDEA, "photos": [{**group, "photos": [{"id": "b" * 32}]}]}
    r = await client.post("/v1/runs", json=gone, headers=AUTH)
    assert r.status_code == 422 and r.json()["code"] == "photo_missing"
    r = await client.post("/v1/runs", json={**IDEA, "photos": [group]}, headers=AUTH)
    assert r.status_code == 202, r.text
    rid = r.json()["run_id"]
    assert await _wait(client, rid, ("drafted",)) == "drafted"
    got = (await client.get(f"/v1/runs/{rid}/photos", headers=AUTH)).json()
    assert got["total"] == 2 and got["editable"] is True
    g = got["groups"][0]
    assert (
        g["number"] == 1
        and g["section"] == "tech_importance"
        and g["caption_line"].startswith("사진 1. ")
    )
    assert g["grid"]["columns"][1][0] == "gap" and g["photos"][0]["label_text"] == "(가)"
    assert g["photos"][0]["width"] == 640
    img = await client.get(g["photos"][0]["url"], headers=AUTH)
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    draft = (await client.get(f"/v1/runs/{rid}/draft", headers=AUTH)).json()
    assert [p["id"] for p in draft["photos"]] == ["pgside01"]
    version = got["version"]
    # 묶음 추가 (+ 표시 넣기)
    add = {
        "base_version": version,
        "group": {
            "kind": "sequence",
            "caption": "점검 절차",
            "section": "method",
            "photos": [{"id": ids[2], "label": "진입", "note": "2명"}],
        },
        "insert_ref": True,
    }
    r = await client.post(f"/v1/runs/{rid}/photos", json=add, headers=AUTH)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["created"] is True and out["version"] == version + 1
    assert out["ref"]["number"] == 2 and out["ref"]["inserted"] is True
    new_id = out["photos"]["groups"][1]["id"]
    assert out["photos"]["groups"][1]["photos"][0]["label_text"] == "① 진입 · 2명"
    # 기준 버전이 낡으면 409
    stale = await client.delete(
        f"/v1/runs/{rid}/photos/{new_id}?base_version={version}", headers=AUTH
    )
    assert stale.status_code == 409
    # 바꾸기 — 같은 내용이면 새 버전 없음
    same = {
        "base_version": out["version"],
        "group": {**group, "photos": [{"id": ids[0]}, {"id": ids[1]}]},
    }
    r = await client.put(f"/v1/runs/{rid}/photos/pgside01", json=same, headers=AUTH)
    assert r.status_code == 200 and r.json()["created"] is False
    # 없는 묶음·남의 run 404
    nameless = {**same, "group": {k: v for k, v in same["group"].items() if k != "id"}}
    r = await client.put(f"/v1/runs/{rid}/photos/pgnope99", json=nameless, headers=AUTH)
    assert r.status_code == 404
    r = await client.put(f"/v1/runs/{rid}/photos/pgnope99", json=same, headers=AUTH)
    assert r.status_code == 422  # 몸통의 묶음 id 가 경로와 다르다
    jar_b, _csrf_b = await staff(client, "E2E-0002")
    client.cookies.clear()
    assert (await client.get(f"/v1/runs/{rid}/photos", cookies=jar_b)).status_code == 404
    r = await client.get(f"/v1/runs/{rid}/photos/{ids[0]}/image", cookies=jar_b)
    assert r.status_code == 404
    # 순서
    r = await client.post(
        f"/v1/runs/{rid}/photos/order",
        json={"base_version": out["version"], "order": ["pgside01"]},
        headers=AUTH,
    )
    assert r.status_code == 422 and r.json()["code"] == "photo_order"
    # 삭제 → 표시 정리
    r = await client.delete(
        f"/v1/runs/{rid}/photos/pgside01?base_version={out['version']}", headers=AUTH
    )
    assert r.status_code == 200 and r.json()["photos"]["total"] == 1
    v = r.json()["version"]
    versions = (await client.get(f"/v1/runs/{rid}/versions", headers=AUTH)).json()["versions"]
    assert versions[-1]["photos"] == 1
    diff = await client.get(f"/v1/runs/{rid}/versions/diff?from={v - 1}&to={v}", headers=AUTH)
    assert diff.status_code == 200
    changes = diff.json()["photos_changed"]
    assert any(row["change"] == "removed" and row["change_label"] == "삭제" for row in changes)


def test_skeleton_constant_gone():
    import rra.entrypoints.api.photo_routes as routes

    assert not hasattr(routes, "NOT_READY")
