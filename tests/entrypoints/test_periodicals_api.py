"""주간·월간 정기 보고서 REST (ADR 0147) — 가짜 모드 앱. 소식과 글은 지어낸 것이다."""

from __future__ import annotations

import asyncio
import io
import json
import re
import zipfile
from datetime import datetime

import pytest

from rra.composition import build_api
from rra.config_loader import feature_config
from rra.domain.models.periodical import Fit
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules.periodical_schedule import KST, due
from tests.application.test_periodical_put import ready_file, stored
from tests.entrypoints.test_api import AUTH, TOKEN
from tests.entrypoints.test_projects_api import (
    TODAY,
    client_for,
    guest,
    make_app,
    make_settings,
    staff,
)

BASE = "/v1/periodicals"
ENTRY = {
    "url": "https://example.org/a",
    "title": "지어낸 신문의 기사",
    "outlet": "가상 신문",
    "published": "2026-12-08",
    "lane": "news",
}


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path, turn_on=("periodicals", "periodicals.monthly"))


def app_with(tmp_path, *changes: tuple[str, str], turn_on=("periodicals", "periodicals.monthly")):
    """설정의 줄을 바꾼 앱 — (정규식, 바꿀 글)."""
    made = make_settings(tmp_path, turn_on=turn_on)
    path = tmp_path / "config" / "periodicals.yaml"
    text = path.read_text("utf-8")
    for old, new in changes:
        text, count = re.subn(old, new, text)
        assert count == 1, old
    path.write_text(text, "utf-8")
    return build_api(made, sse_poll_sec=0.01, today=lambda: TODAY)


def in_shape(new: bool) -> tuple[str, str]:
    """새 호의 모양 — 저장소의 스위치와 관계없이 시험이 정한다."""
    return r"(?m)^  research: \w+", f"  research: {str(new).lower()}"


SHAPES = pytest.mark.parametrize("new", [False, True], ids=["종전 모양", "새 모양"])


async def admin(c) -> dict:
    """관리자로 로그인 — 화면과 같은 길(쿠키와 CSRF 헤더)."""
    r = await c.post("/v1/session", json={"token": TOKEN})
    assert r.status_code == 200, r.text
    return {"X-RRA-CSRF": r.json()["csrf"]}


def ok(r, status=200) -> dict:
    assert r.status_code == status, r.text
    return r.json()


async def waited(c, h, issue_id: str) -> dict:
    for _ in range(1000):
        job = ok(await c.get(f"{BASE}/{issue_id}/progress", headers=h))["job"]
        if job["status"] not in ("queued", "running", "stopping"):
            assert job["status"] == "done", job
            return ok(await c.get(f"{BASE}/{issue_id}", headers=h))
        await asyncio.sleep(0.01)
    raise AssertionError("끝나지 않습니다")


async def opened(c, h, kind="weekly") -> dict:
    period = ok(await c.get(f"{BASE}/periods?kind={kind}", headers=h))["periods"][0]
    return ok(await c.post(BASE, headers=h, json={"kind": kind, "day": period["start"]}), 201)


async def made(c, h, kind="weekly", *, studies=True) -> dict:
    """그 종류의 가장 새 기간을 확정하기 직전까지. 새 모양이면 연구 칸과 시사점도 — `studies` 가
    거짓이면 그 단계는 시험이 스스로 밟는다."""
    one = await opened(c, h, kind)
    url = f"{BASE}/{one['id']}"

    async def ran(step: str, body: dict | None = None) -> dict:
        ok(await c.post(f"{url}/ai/{step}", headers=h, json=body or {}), 202)
        return await waited(c, h, one["id"])

    async def put(what: str, now: dict, **body) -> dict:
        body = {"base_version": now["version"], **body}
        return ok(await c.put(f"{url}/{what}", headers=h, json=body))

    if kind == "monthly":
        weeks = [{"start": w["start"], "choice": "find"} for w in one["weeks"] if not w["issue"]]
        one = await put("weeks", one, weeks=weeks)
    one = await ran("find")
    assert one["items"] and one["picks"]
    if kind == "monthly":
        plan = (one := await ran("plan"))["plan"]
        one = await put("plan", one, picks=plan["picks"], topic=plan["topics"][0]["id"])
    await ran("write")
    one = await ran("topics")
    if studies and one["layout"] == "research6":
        await ran("studies")
        for s in ok(await c.get(f"{url}/studies", headers=h))["seats"]:
            two = [x["id"] for x in s["candidates"] if x["usable"]][:2]
            ok(await c.put(f"{url}/studies", headers=h, json={"slot": s["slot"], "picks": two}))
        one = await ran("study-text")
        if kind == "monthly":
            one = await ran("implied")
            rows = ok(await c.get(f"{url}/studies", headers=h))["implied"]["rows"]
            one = await put("implied", one, picks=[r["id"] for r in rows if r["usable"]][:3])
    one = await put("cover", one, topic=one["cover_work"]["topics"][0]["id"])
    one = await ran("cover")
    assert one["pictures_left"] == 4 and one["cost"]["pictures"] == 2
    one = await put("cover", one, image=one["cover_work"]["images"][0]["sha"])
    for p in [p for p in one["problems"] if p["code"] == "unchecked"]:
        one = await put("proposals", one, slot=p["slot"], checked=True)
    return one


async def fixed(c, h, kind="weekly") -> dict:
    one = await made(c, h, kind)
    url = f"{BASE}/{one['id']}"
    assert ok(await c.post(f"{url}/check", headers=h))["problems"] == []
    return ok(await c.post(f"{url}/fix", headers=h, json={"base_version": one["version"]}))


async def test_the_app_runs_and_mails_nothing_by_itself(tmp_path, monkeypatch):
    """예약은 켜져 있어도(소유자 결정 2026-12-31) 앱은 만들지 않는다 — 만드는 것은 launchd 가 부르는
    명령뿐이다. 앱을 차례의 시각에 띄워도 그대로다. 직원에게 가는 알림은 꺼져 있다."""
    night = datetime(2027, 1, 11, 1, 0, 5, tzinfo=KST)
    monkeypatch.setattr("rra.adapters.system.utc_now", lambda: night)
    made = make_settings(tmp_path)
    cfg = feature_config(made, "periodicals", PeriodicalSettings)
    assert cfg.schedule.weekly.enabled and cfg.schedule.monthly.enabled
    assert not cfg.schedule.staff_notices and due(cfg, night, [])
    app = build_api(made, sse_poll_sec=0.01, today=lambda: night.date())
    async with app.router.lifespan_context(app), client_for(app) as c:
        await asyncio.sleep(0.2)
        assert ok(await c.get(BASE, headers=await admin(c)))["issues"] == []
        services = app.state.api_context.services
        assert services["periodical_schedule"].book.tries() == []


async def test_switched_off_the_pages_are_gone(tmp_path):
    async with client_for(make_app(tmp_path, turn_off=("periodicals",))) as c:
        assert (await c.get("/healthz")).json()["features"]["periodicals"] is False
        assert (await c.get(BASE, headers=await admin(c))).status_code == 404


async def test_the_shape_of_a_new_issue_is_the_one_in_the_settings(app):
    """저장소의 설정 그대로 만든 호는 새 모양이다 — 아래의 시험들이 밟는 길이 운영의 길이다."""
    async with client_for(app) as c:
        h = await admin(c)
        for kind in ("weekly", "monthly"):
            assert (await opened(c, h, kind))["layout"] == "research6"


@SHAPES
@pytest.mark.parametrize("kind", ["weekly", "monthly"])
async def test_an_issue_from_finding_to_publishing(tmp_path, kind, new):
    app = app_with(tmp_path, in_shape(new))
    async with client_for(app) as c, client_for(app) as reader:
        h = await admin(c)
        assert (await c.get("/healthz")).json()["features"]["periodicals"] is True
        done = await fixed(c, h, kind)
        assert (done["status"], done["number"], done["editable"]) == ("fixed", 1, False)
        assert done["layout"] == ("research6" if new else "")
        # 공용 계정 — 확정본만, 종이에 찍힌 글만
        g = await guest(reader)
        (row,) = ok(await reader.get(BASE, headers=g))["issues"]
        assert "working" not in row
        url = f"{BASE}/{done['id']}"
        seen = ok(await reader.get(url, headers=g))
        hidden = {"items", "cost", "job", "cover_work", "picks", "lanes", "problems", "version"}
        assert not set(seen) & hidden and seen["sheet"]["sources"]
        for tail, head in (("pdf", b"%PDF"), ("hwpx", b"PK"), ("pages", b"<!DOCTYPE")):
            r = await reader.get(f"{url}/{tail}", headers=g)
            assert r.status_code == 200 and r.content.startswith(head), tail
            assert "no-store" in r.headers["cache-control"]
        # 쪽 보기만 우리 화면의 iframe 에 뜬다. 스크립트는 어디서도 돌지 않는다
        csp = r.headers["content-security-policy"]
        assert "default-src 'none'" in csp and "frame-ancestors 'self'" in csp
        assert "sandbox " in csp and "script" not in csp
        assert r.headers["x-frame-options"] == "SAMEORIGIN"
        for other in (url, f"{url}/pdf", f"{BASE}/weekly-20200106/pages"):
            r = await reader.get(other, headers=g)
            assert r.headers["x-frame-options"] == "DENY", other
            assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
        assert (await reader.get(seen["cover"], headers=g)).content.startswith(b"\xff\xd8")
        images = [i["url"] for i in done["cover_work"]["images"]]
        other = next(u for u in images if u != done["cover"])
        assert (await reader.get(other, headers=g)).status_code == 404  # 고르지 않은 그림


WORKING = {
    *("items", "cost", "job", "cover_work", "picks", "lanes", "problems", "version", "plan"),
    *("advice", "steps", "compare", "content", "weeks", "made_from", "lowered", "not_names"),
}


async def test_a_switch_lets_staff_read_a_draft_without_the_working_material(tmp_path):
    app = app_with(tmp_path, ("staff_sees_draft: false", "staff_sees_draft: true"))
    async with client_for(app) as c, client_for(app) as reader, client_for(app) as guests:
        empty = await opened(c, h := await admin(c), "monthly")
        one = await made(c, h)
        await staff(reader)
        url = f"{BASE}/{one['id']}"
        (row,) = ok(await reader.get(BASE))["issues"]  # 글이 없는 호는 읽을 것이 없다
        assert row["id"] == one["id"] and row["status"] == "draft"
        assert not {"working", "scheduled"} & set(row)
        assert (await reader.get(f"{BASE}/{empty['id']}")).status_code == 404
        seen = ok(await reader.get(url))
        assert not set(seen) & WORKING and seen["editable"] is False and seen["status"] == "draft"
        for tail in ("pages", "pdf", "hwpx"):
            assert (await reader.get(f"{url}/{tail}")).status_code == 200, tail
        images = [i["url"] for i in one["cover_work"]["images"]]
        shown = [(await reader.get(u)).status_code for u in images]
        assert sorted(shown) == [200, 404] and shown[images.index(one["cover"])] == 200
        for path in (f"{url}/progress", f"{BASE}/periods", f"{BASE}/schedule"):
            assert (await reader.get(path)).status_code == 403, path
        assert ok(await reader.get(f"{BASE}/about")) == {"can_make": False}
        # 공용 계정에게는 없는 호
        g = await guest(guests)
        assert ok(await guests.get(BASE, headers=g))["issues"] == []
        for path in (url, f"{url}/pdf", f"{url}/pages", f"{url}/hwpx", one["cover"]):
            assert (await guests.get(path, headers=g)).status_code == 404, path


async def test_staff_read_the_published_one_while_it_is_open_again(app):
    """다시 고치는 동안에도 전의 확정본이 그대로 보이고, 고치는 글은 어디에도 나가지 않는다."""
    async with client_for(app) as c, client_for(app) as reader:
        h = await admin(c)
        done = await fixed(c, h)
        await staff(reader)
        url, at = f"{BASE}/{done['id']}", {"base_version": done["version"]}
        before = ok(await reader.get(url))
        assert not set(before) & WORKING
        again = ok(await c.post(f"{url}/reopen", headers=h, json=at))
        content = again["content"]
        content["lead"]["title"]["text"] = "고치는 중인 제목"
        body = {"base_version": again["version"], "content": content}
        again = ok(await c.put(f"{url}/content", headers=h, json=body))
        change = {"base_version": again["version"], "title": "새 표지", "image": "default"}
        ok(await c.put(f"{url}/cover", headers=h, json=change))
        assert ok(await reader.get(url)) == before
        (row,) = ok(await reader.get(BASE))["issues"]
        assert (row["status"], row["title"], row["cover"]) == (
            "fixed",
            done["title"],
            done["cover"],
        )
        assert "working" not in row
        page = (await reader.get(f"{url}/pages")).text
        file = await reader.get(f"{url}/hwpx")
        with zipfile.ZipFile(io.BytesIO(file.content)) as z:
            words = "".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist())
        for text in (page, words):
            assert "고치는 중인 제목" not in text and "새 표지" not in text
        assert (await reader.get(f"{url}/pdf")).status_code == 200
        assert (await reader.get(f"{url}?edition=2")).status_code == 404


async def test_staff_read_nothing_before_it_is_published(app):
    async with client_for(app) as c, client_for(app) as reader:
        one = await made(c, await admin(c))
        await staff(reader)
        assert ok(await reader.get(BASE))["issues"] == []
        url = f"{BASE}/{one['id']}"
        images = [i["url"] for i in one["cover_work"]["images"]]
        pages = [url, f"{url}/pdf", f"{url}/pages", f"{url}/hwpx", f"{url}?edition=1"]
        for path in (*pages, *images, f"{url}/images/default"):
            assert (await reader.get(path)).status_code == 404, path
        # 초안이 있다는 것도 알리지 않는다 — 아예 없는 호와 같은 답
        assert (await reader.get(url)).json() == (
            await reader.get(f"{BASE}/weekly-20200106")
        ).json()


async def test_the_numbers_of_the_source_never_leave_the_server(app):
    """자료의 수는 서버가 글과 견줄 때만 쓴다 — 응답·쪽·한글 파일 어디에도 목록이 없다."""
    async with client_for(app) as c, client_for(app) as reader:
        h = await admin(c)
        one = await made(c, h)
        await staff(reader)
        url, desk = f"{BASE}/{one['id']}", app.state.api_context.services["periodicals"]
        assert any(i.facts for i in desk.get(one["id"]).items)  # 저장된 것은 그대로다
        content = json.loads(json.dumps(one["content"]))
        content["highlights"][0]["body"][0]["text"] = "98765건이 늘었다."
        body = {"base_version": one["version"], "content": content}
        bad = await c.put(f"{url}/content", headers=h, json=body)
        assert bad.status_code == 422
        assert bad.json()["problems"][0]["text"] == "원문에서 확인되지 않는 숫자: 98765건"
        found = [bad, await c.post(f"{url}/check", headers=h)]
        ok(await c.post(f"{url}/fix", headers=h, json={"base_version": one["version"]}))
        for who in (c, reader):
            found += [await who.get(p) for p in (url, BASE, f"{BASE}/about", f"{url}/pages")]
        r = await reader.get(f"{url}/hwpx")
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            texts = [z.read(n).decode("utf-8", "ignore") for n in z.namelist()]
        for text in (*(r.text for r in found), *texts):
            assert '"facts"' not in text and "쓸 수 있는 수" not in text


async def test_a_draft_turns_to_field_pages_and_back(tmp_path):
    app = app_with(tmp_path, in_shape(False))
    async with client_for(app) as c:
        h = await admin(c)
        one = await made(c, h)
        url = f"{BASE}/{one['id']}"
        assert one["layout"] == "" and one["can_convert"]

        async def put(what: str, now: dict, status: int = 200, **body) -> dict:
            sent = {"base_version": now["version"]} | body
            return ok(await c.put(f"{url}/{what}", headers=h, json=sent), status)

        new = await put("layout", one, layout="fields6")
        fields = [p["field"] for p in new["content"]["field_pages"]]
        assert fields == ["policy", "vehicle", "track", "signal", "safety", "operation"]
        assert (await c.get(f"{url}/pdf", headers=h)).status_code == 200
        r = await c.post(f"{url}/ai/write", headers=h, json={"replace": True})
        assert r.status_code == 422  # 분야 쪽은 아직 AI 가 쓰지 않는다
        await put("layout", one, 409, layout="")  # 앞 화면의 버전
        item = new["picks"][0]
        moved = await put(f"items/{item}/field", new, field="signal", tags=["ai_data"])
        assert next(i for i in moved["items"] if i["id"] == item)["field"] == "signal"
        await put(f"items/{item}/field", moved, 422, field="ai_data")
        back = await put("layout", moved, layout="")
        assert back["content"] == one["content"] and back["layout"] == ""


def writes(app) -> list[tuple[str, str]]:
    paths = app.openapi()["paths"]
    return [
        (method.upper(), path)
        for path, methods in paths.items()
        if path.startswith(BASE)
        for method in methods
        if method != "get"
    ]


def body_for(tail: str) -> dict:
    """받는 꼴에 맞는 본문 — 꼴이 틀려 거절된 것을 권한 거절로 잘못 보지 않게."""
    bodies = {
        "": {"kind": "weekly", "day": "2026-12-07"},
        "/ai/items": ENTRY,
        "/items/n1": {"title": "새 제목"},
        "/picks": {"picks": []},
        "/weeks": {"weeks": []},
        "/as-of": {"on": True},
        "/weeks/kept": {"issues": ["weekly-20261207"]},
        "/layout": {"layout": "fields6"},
        "/items/n1/field": {"field": "track"},
        "/lowered": {"piece": "l1"},
        "/names": {"key": "a" * 16, "checked": True},
        "/plan": {"picks": []},
        "/content": {"content": {"kind": "weekly"}},
        "/proposals": {"slot": "lead.meaning", "checked": True},
        "/notify": {"on": True},
        "/compared": {"keys": ["0" * 16], "checked": True},
        "/implied": {"picks": ["i1", "i2"]},
        "/studies": {"slot": "lead.research", "picks": []},
    }
    plain = ("", "/ai/find", "/ai/plan", "/ai/write", "/ai/topics", "/ai/cover", "/ai/compare")
    plain = (
        *plain,
        "/stop",
        "/check",
        "/notify",
        "/studies",
        "/ai/studies",
        "/ai/study-text",
        "/ai/implied",
    )
    return ({} if tail in plain else {"base_version": 1}) | bodies.get(tail, {})


@pytest.mark.parametrize("login", [guest, staff])
async def test_every_write_is_refused_to_everyone_but_the_admin(app, login):
    async with client_for(app) as c, client_for(app) as anon:
        g = await login(c)
        found = writes(app)
        assert len(found) == 33
        for method, path in found:
            tail = path.removeprefix(BASE).removeprefix("/{issue_id}").replace("{item}", "n1")
            url = path.replace("{issue_id}", "weekly-20261207").replace("{item}", "n1")
            more = {"json": body_for(tail), "params": {"base_version": 1}}
            r = await c.request(method, url, headers=g, **more)
            assert r.status_code == 403, (method, path, r.text)
            for wrong in ({"json": {"no": 1}}, {"content": b"{"}):  # 값이 틀려도 거절이 먼저다
                r = await c.request(method, url, headers=g, **wrong)
                assert r.status_code == 403, (method, path, r.text)
            assert (await anon.request(method, url, **more)).status_code in (401, 403), path
        for path in (BASE, f"{BASE}/about", f"{BASE}/weekly-20261207"):
            assert (await anon.get(path)).status_code == 401


def test_calls_that_ask_ai_are_under_ai(app):
    from rra.domain.rules.guest_cap import FEATURE_PREFIXES

    assert "periodicals" in FEATURE_PREFIXES
    under = {p.rsplit("/ai/")[1] for _, p in writes(app) if "/ai/" in p}
    assert under == {
        *("find", "plan", "write", "topics", "cover", "items", "compare"),
        *("studies", "study-text", "implied"),
    }


@SHAPES
async def test_a_changed_meaning_is_shown_and_confirmed(tmp_path, new):
    app = app_with(tmp_path, in_shape(new), turn_on=("periodicals", "periodicals.compare"))
    async with client_for(app) as c:
        h = await admin(c)
        one = await made(c, h)
        url = f"{BASE}/{one['id']}"
        assert one["compare"]["enabled"] and one["compare"]["needed"] == 1  # 표지 글

        async def compared() -> dict:
            ok(await c.post(f"{url}/ai/compare", headers=h, json={}), 202)
            return await waited(c, h, one["id"])

        now = await compared()
        assert now["compare"] == {"enabled": True, "needed": 0, "rows": []}
        content = now["content"]
        content["lead"]["title"]["text"] = "점검 방식이 거꾸로 되었다"
        page = next(p for p in content["field_pages"] if p["title"]["text"]) if new else None
        (page or content["news"][0])["title"]["text"] = "모르는 지침"
        slot = f"fields.{page['field']}.main" if page else "news.r1"
        body = {"base_version": now["version"], "content": content}
        now = ok(await c.put(f"{url}/content", headers=h, json=body))
        assert now["compare"]["needed"] == 2
        assert "compare_needed" in {p["code"] for p in now["problems"]}
        now = await compared()
        rows = {r["slot"]: r for r in now["compare"]["rows"]}
        assert {k: r["state"] for k, r in rows.items()} == {
            "lead.title": "different",
            slot: "unknown",
        }
        row = rows["lead.title"]
        assert row["by"] == "person" and row["label"] == "핵심 기사 제목" and not row["confirmed"]
        assert set(row["found"][0]) == {"kind", "text", "mine", "theirs"}
        assert set(row["sources"]) <= {i["id"] for i in now["items"]} and row["sources"]
        problem = next(p for p in now["problems"] if p["code"] == "compare_different")
        assert problem["key"] == row["key"]
        version = {"base_version": now["version"]}
        r = await c.post(f"{url}/fix", headers=h, json=version)
        assert r.status_code == 409 and r.json()["code"] == "cannot_fix"
        r = await c.put(f"{url}/compared", headers=h,
                        json={**version, "keys": ["0" * 16], "checked": True})  # fmt: skip
        assert (r.status_code, r.json()["code"]) == (422, "unknown_item")
        body = {**version, "keys": [r["key"] for r in rows.values()], "checked": True}
        now = ok(await c.put(f"{url}/compared", headers=h, json=body))
        assert now["problems"] == [] and all(r["confirmed"] for r in now["compare"]["rows"])
        ok(await c.post(f"{url}/fix", headers=h, json={"base_version": now["version"]}))
        read = ok(await c.get(f"{url}?edition=1", headers=h))
        assert "compare" not in read  # 읽는 사람에게는 견준 기록이 없다


async def test_about_tells_how_many_pictures_and_how_much(app):
    async with client_for(app) as c:
        limits = ok(await c.get(f"{BASE}/about", headers=AUTH))["limits"]
        assert (limits["pictures_per_round"], limits["picture_usd"]) == (2, 0.05)
        app.state.api_context.services["periodicals"]._painter = None
        limits = ok(await c.get(f"{BASE}/about", headers=AUTH))["limits"]
        assert "picture_usd" not in limits


async def test_comparing_is_refused_while_it_is_off(app):
    async with client_for(app) as c:
        h = await admin(c)
        one = await made(c, h)
        assert one["compare"] == {"enabled": False, "needed": 0, "rows": []}
        r = await c.post(f"{BASE}/{one['id']}/ai/compare", headers=h, json={})
        assert (r.status_code, r.json()["code"]) == (422, "compare_off")


async def test_no_answer_names_a_person(app):
    async with client_for(app) as c:
        h = await admin(c)
        done = await fixed(c, h)
        url = f"{BASE}/{done['id']}"
        for path in (BASE, url, f"{url}?edition=1", f"{url}/progress", f"{BASE}/about"):
            text = (await c.get(path, headers=h)).text
            assert not re.search(r"staff[:_]|created_by|updated_by|owner|E2E-", text), path


async def test_conflicts_and_refusals_are_told_apart(app):
    async with client_for(app) as c:
        h = await admin(c)
        one = await made(c, h)
        url, now = f"{BASE}/{one['id']}", one["version"]

        async def told(what: str, status: int, method="PUT", **body) -> dict:
            return ok(await c.request(method, f"{url}/{what}", headers=h, json=body), status)

        old = await told("picks", 409, base_version=1, picks=one["picks"])
        assert old["code"] == "version_conflict"
        content = json.loads(json.dumps(one["content"]))
        first = content["highlights"][0]
        first["body"] = [{"text": "98765건이 늘었다.", "sources": first["title"]["sources"]}]
        bad = await told("content", 422, base_version=now, content=content)
        assert bad["code"] == "text_rejected"
        assert "98765건" in bad["problems"][0]["text"] and bad["problems"][0]["slot"]
        none = await told("picks", 200, base_version=now, picks=[])
        no = await told("fix", 409, "POST", base_version=none["version"])
        assert no["code"] == "cannot_fix"
        assert "no_picks" in {p["code"] for p in no["problems"]}
        for bad_id in ("weekly-20260105", "x", "..%2Fx"):
            assert (await c.get(f"{BASE}/{bad_id}", headers=h)).status_code in (404, 422)


async def test_an_article_pasted_by_hand(app):
    text = "가상 노선의 점검이 최대 90분 걸린다. 비밀스러운 뒷이야기도 있다."
    async with client_for(app) as c:
        h = await admin(c)
        one = await opened(c, h)
        url = f"{BASE}/{one['id']}"
        entry = {**ENTRY, "text": text, "base_version": one["version"]}
        got = ok(await c.post(f"{url}/ai/items", headers=h, json=entry), 201)
        (item,) = got["items"]
        assert item["origin"] == "entered" and got["entered"] == item["id"]
        assert text not in (await c.get(url, headers=h)).text
        assert "terms" not in item
        entry["base_version"] = got["version"]
        twice = ok(await c.post(f"{url}/ai/items", headers=h, json=entry), 422)
        assert twice["code"] == "same_entry"
        entry |= {"replace": True, "title": "홍길동 가상공사 사장, 새 노선 발표"}
        got = ok(await c.post(f"{url}/ai/items", headers=h, json=entry), 201)
        assert [i["id"] for i in got["items"]] == [item["id"]]
        assert "item_title" in {p["code"] for p in got["problems"]}
        better = {"base_version": got["version"], "title": "가상공사, 새 노선 발표"}
        got = ok(await c.put(f"{url}/items/{item['id']}", headers=h, json=better))
        assert got["items"][0]["title"] == better["title"]
        assert "item_title" not in {p["code"] for p in got["problems"]}
        entry |= {"url": "javascript:x", "base_version": got["version"]}
        bad = ok(await c.post(f"{url}/ai/items", headers=h, json=entry), 422)
        assert bad["code"] == "entry_rejected"
        at = {"base_version": got["version"]}
        gone = await c.delete(f"{url}/items/{item['id']}", headers=h, params=at)
        assert ok(gone)["items"] == []


async def test_a_new_edition_does_not_hide_the_published_one(app):
    async with client_for(app) as c, client_for(app) as reader:
        h = await admin(c)
        done = await fixed(c, h)
        url = f"{BASE}/{done['id']}"
        at = {"base_version": done["version"]}
        again = ok(await c.post(f"{url}/reopen", headers=h, json=at))
        change = {"base_version": again["version"], "title": "새 제목"}
        ok(await c.put(f"{url}/cover", headers=h, json=change))
        (row,) = ok(await c.get(BASE, headers=h))["issues"]
        assert row["working"] is True and row["title"] == done["title"]
        g = await guest(reader)
        for path in (url, f"{url}/pages", BASE):
            assert "새로 고치는" not in (await reader.get(path, headers=g)).text
        assert (await reader.get(f"{url}?edition=2", headers=g)).status_code == 404
        assert (await reader.get(f"{url}?edition=1", headers=g)).status_code == 200


async def test_the_admin_goes_on_with_an_issue_staff_had_started(app):
    """전에 직원이 만든 호 — 만든 사람의 값은 권한과 무관하다."""
    from datetime import date

    desk = app.state.api_context.services["periodicals"]
    async with client_for(app) as c:
        h = await admin(c)
        last = ok(await c.get(f"{BASE}/periods"))["periods"][0]["start"]
        old, new = desk.open("staff-0123456789ab", "weekly", date.fromisoformat(last))
        assert new
        # 여는 것도 있는 호를 준다
        again = await c.post(BASE, headers=h, json={"kind": "weekly", "day": last})
        assert again.status_code == 200
        url = f"{BASE}/{old.id}"
        body = {**ENTRY, "text": "가상 노선 점검이 90분 걸린다.", "base_version": old.version}
        got = ok(await c.post(f"{url}/ai/items", headers=h, json=body), 201)
        at = {"base_version": got["version"]}
        got = ok(await c.delete(f"{url}/items/{got['entered']}", headers=h, params=at))
        assert got["items"] == [] and got["editable"] is True
        assert desk.get(old.id).created_by == "staff-0123456789ab"


async def test_a_doubtful_name_stops_the_fixing_on_the_server(app):
    async with client_for(app) as c:
        h = await admin(c)
        one = await made(c, h)
        url = f"{BASE}/{one['id']}"
        page = one["content"]
        page["highlights"][0]["body"][0]["text"] += " 우정호 대표 이야기다."
        body = {"base_version": one["version"], "content": page}
        got = ok(await c.put(f"{url}/content", headers=h, json=body))
        (told,) = [p for p in got["problems"] if p["code"] == "name"]
        assert told["label"] == "2쪽 한눈에 1번째 소식"
        (seen,) = told["names"]
        assert seen["word"] == "우정호" and seen["near"].endswith("우정호 대표 이야기다.")
        # 화면을 거치지 않고 확정을 불러도 막힌다
        at = {"base_version": got["version"]}
        no = ok(await c.post(f"{url}/fix", headers=h, json=at), 409)
        assert no["code"] == "cannot_fix" and [p["code"] for p in no["problems"]] == ["name"]
        body = at | {"key": "0" * 16, "checked": True}
        bad = ok(await c.put(f"{url}/names", headers=h, json=body), 422)
        assert bad["code"] == "unknown_item"
        body = at | {"key": seen["key"], "checked": True}
        got = ok(await c.put(f"{url}/names", headers=h, json=body))
        assert got["problems"] == [] and "staff:" not in str(got)
        assert [(n["word"], n["label"]) for n in got["not_names"]] == [("우정호", told["label"])]
        at = {"base_version": got["version"]}
        assert ok(await c.post(f"{url}/fix", headers=h, json=at))["status"] == "fixed"


async def test_one_broken_edition_does_not_hide_the_others(app):
    from rra.application.ports.periodical_store import PeriodicalUnreadable

    async with client_for(app) as c, client_for(app) as reader:
        h = await admin(c)
        done = await fixed(c, h)
        at = {"base_version": done["version"]}
        ok(await c.post(f"{BASE}/{done['id']}/reopen", headers=h, json=at))
        other = ok(await c.post(BASE, headers=h, json={"kind": "weekly", "day": "2026-11-03"}), 201)
        desk = app.state.api_context.services["periodicals"]
        real = desk.store.edition

        def broken(issue_id, edition):
            if issue_id == done["id"]:
                raise PeriodicalUnreadable("보고서 파일을 읽지 못했습니다.")
            return real(issue_id, edition)

        desk.store.edition = broken
        rows = ok(await c.get(BASE, headers=h))["issues"]
        assert {r["id"]: r.get("unreadable", False) for r in rows} == {
            done["id"]: True, other["id"]: False,
        }  # fmt: skip
        assert ok(await reader.get(BASE, headers=await guest(reader)))["issues"] == []


async def test_the_desk_is_closed_with_the_app(app):
    closed = []

    async def aclose():
        closed.append(1)

    app.state.api_context.services["periodicals"].aclose = aclose
    async with app.router.lifespan_context(app):
        assert closed == []
    assert closed == [1]


def test_running_issues_are_counted_before_a_deploy(tmp_path):
    from rra.adapters.periodicals.file_store import FilePeriodicalStore
    from rra.composition import active_periodical_jobs
    from rra.settings import Settings
    from tests.periodicals import CONFIG, issue

    folder = tmp_path / "config"
    folder.mkdir()
    text = (CONFIG / "periodicals.yaml").read_text(encoding="utf-8")
    on = re.sub(r"(?m)^enabled: \w+", "enabled: true", text)
    off = re.sub(r"(?m)^enabled: \w+", "enabled: false", text)
    assert on != off
    (folder / "periodicals.yaml").write_text(on, encoding="utf-8")
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", config_dir=folder)
    assert active_periodical_jobs(settings) == 0  # 폴더가 아직 없다
    store = FilePeriodicalStore(tmp_path / "data" / "periodicals")
    claim = store.claim(store.create(issue())[0].id)
    assert active_periodical_jobs(settings) == 1
    (folder / "periodicals.yaml").write_text(off, encoding="utf-8")
    assert active_periodical_jobs(settings) == 0  # 기능이 꺼졌다
    (folder / "periodicals.yaml").write_text(on, encoding="utf-8")
    claim.release()
    assert active_periodical_jobs(settings) == 0


async def test_a_month_tells_fixed_weeks_from_open_drafts(app):
    async with client_for(app) as c:
        h = await admin(c)
        starts = [w["start"] for w in (await opened(c, h, "monthly"))["weeks"]]
        ok(await c.post(BASE, headers=h, json={"kind": "weekly", "day": starts[1]}), 201)
        again = await c.post(BASE, headers=h, json={"kind": "monthly", "day": starts[1]})
        weeks = ok(again)["weeks"]
        assert [w["state"] for w in weeks[:3]] == ["none", "draft", "none"]
        assert not any(w["issue"] or w["edition"] for w in weeks)


async def test_studies_and_implications_follow_the_same_rule(tmp_path):
    """연구 칸·시사점도 직원은 확정본만 — 고를 때 적은 것과 자료의 수는
    아무에게도 가지 않는다 (ADR 0150)."""
    app = app_with(tmp_path, in_shape(True))
    desk = app.state.api_context.services["periodicals"]
    file = ready_file()
    fit = Fit(same=True, why="고른 까닭", pro="장점", con="단점")
    file.studies[0].study.fit = fit
    was = stored(desk)
    one, _ = await desk.put("server", file, base_version=was.version)
    url, working = (
        f"{BASE}/{one.id}",
        ("고른 까닭", "장점", "단점", '"fit"', '"results"'),
    )
    async with client_for(app) as c, client_for(app) as reader:
        h = await admin(c)
        hs = await staff(reader)
        for tail in ("", "/pdf", "/hwpx", "/pages"):
            assert (await reader.get(url + tail)).status_code == 404
        seen = await c.get(url, headers=h)
        content = ok(seen)["content"]
        page = next(p for p in content["field_pages"] if p["field"] == "track")
        assert page["research"]["entries"] and content["implications"]["rows"]
        told = seen.json()["studies"]  # 출처를 고르는 데 쓴다 — 고를 때의 기록은 없다
        assert {e["item"] for e in page["research"]["entries"]} <= {s["id"] for s in told}
        assert not any({"study", "facts", "terms"} & s.keys() for s in told)
        assert not [w for w in working if w in seen.text]
        # 시사점의 "facts" 는 찍는 글이다. 자료의 수는 소식에만 있고 소식에는 그 칸이 없다
        assert seen.json()["items"] and not [i for i in seen.json()["items"] if "facts" in i]
        body = {"base_version": one.version, "content": content}
        assert (await reader.put(f"{url}/content", headers=hs, json=body)).status_code == 403
        ok(await c.put(f"{url}/content", headers=h, json=body))

        now = desk.get(one.id)
        number = desk.store.reserve_number(now.id, now.kind)
        now = now.model_copy(update={"number": number})
        desk.store.fix(now, b"%PDF", base_version=now.version)
        seen = await reader.get(url)
        sheet = ok(seen)["sheet"]
        assert len(sheet["studies"]) == 2 and sheet["feet"] and sheet["content"]["implications"]
        assert not [w for w in working if w in seen.text] and "problems" not in seen.json()


async def test_studies_are_found_picked_and_written(tmp_path):
    app = app_with(tmp_path, in_shape(True))
    async with client_for(app) as c, client_for(app) as reader:
        h = await admin(c)
        hs = await staff(reader)
        one = await made(c, h, studies=False)
        assert one["layout"] == "research6" and one["has_studies"]
        url = f"{BASE}/{one['id']}"
        seats = ok(await c.get(f"{url}/studies", headers=h))["seats"]
        assert seats and not any(s["searched"] or s["candidates"] for s in seats)
        r = await c.post(f"{url}/ai/study-text", headers=h, json={})
        assert (r.status_code, r.json()["code"]) == (422, "no_picks")
        ok(await c.post(f"{url}/ai/studies", headers=h, json={}), 202)
        await waited(c, h, one["id"])
        seats = ok(await c.get(f"{url}/studies", headers=h))["seats"]
        first = seats[0]
        assert first["searched"] and first["failed"][0]["label"] and first["query"]["ko"]
        row = first["candidates"][0]
        assert row["fit"]["why"] and row["usable"] and row["line"] and row["url"]
        r = await c.put(
            f"{url}/studies", headers=h, json={"slot": first["slot"], "picks": ["c999"]}
        )
        assert (r.status_code, r.json()["code"]) == (422, "picks")
        picks = [x["id"] for x in first["candidates"][:2]]
        body = {"slot": first["slot"], "picks": picks}
        now = ok(await c.put(f"{url}/studies", headers=h, json=body))["seats"][0]
        assert now["picks"] == picks and now["chosen"]
        ok(await c.post(f"{url}/ai/study-text", headers=h, json={"slot": first["slot"]}), 202)
        done = await waited(c, h, one["id"])
        assert done["content"]["lead"]["research"]["entries"]
        r = await c.post(f"{url}/ai/studies", headers=h, json={"ko": ["말"]})
        assert (r.status_code, r.json()["code"]) == (422, "no_slot")
        words = {"slot": first["slot"], "ko": ["새 말"], "topic": "새 주제"}
        ok(await c.post(f"{url}/ai/studies", headers=h, json=words), 202)
        await waited(c, h, one["id"])
        for call in (reader.get(f"{url}/studies", headers=hs),
                     reader.put(f"{url}/studies", headers=hs, json=body)):  # fmt: skip
            assert (await call).status_code == 403
        assert (await reader.get(url)).status_code == 404  # 확정 전에는 없는 호와 같다


async def test_implications_are_found_and_picked_but_not_confirmed(tmp_path):
    app = app_with(tmp_path, in_shape(True))
    async with client_for(app) as c:
        one = await made(c, AUTH, "monthly", studies=False)
        url = f"{BASE}/{one['id']}"
        assert ok(await c.get(f"{url}/studies", headers=AUTH))["implied"] is None
        ok(await c.post(f"{url}/ai/implied", headers=AUTH), 202)
        now = await waited(c, AUTH, one["id"])
        found = ok(await c.get(f"{url}/studies", headers=AUTH))["implied"]
        row = found["rows"][0]
        assert len(row["facts"]) == 2 and row["usable"] and not row["picked"]
        picks = [r["id"] for r in found["rows"][:3]]
        body = {"base_version": now["version"], "picks": picks}
        now = ok(await c.put(f"{url}/implied", headers=AUTH, json=body))
        rows = now["content"]["implications"]["rows"]
        assert len(rows) == 3 and not any(r["checked"] for r in rows)
        r = await c.put(f"{url}/implied", headers=AUTH, json=body)  # 앞 화면의 버전
        assert r.status_code == 409
        found = ok(await c.get(f"{url}/studies", headers=AUTH))["implied"]
        assert [r["id"] for r in found["rows"] if r["picked"]] == picks


# ── 비용 (ADR 0153) ──────────────────────────────────────
@SHAPES
async def test_the_admin_sees_what_each_issue_cost_and_this_month(tmp_path, new):
    app = app_with(tmp_path, in_shape(new), (r"notice_cost_usd: [\d.]+", "notice_cost_usd: 0.01"))
    async with client_for(app) as c:
        assert ok(await c.get(f"{BASE}/costs", headers=AUTH))["issues"] == []
        h = await admin(c)
        one = await made(c, h)
        assert one["cost"]["total_usd"] > 0.01
        assert "0.01달러를 넘었습니다" in one["cost"]["notice"]
        told = ok(await c.get(f"{BASE}/{one['id']}/progress", headers=h))
        assert told["cost_notice"] == one["cost"]["notice"]
        got = ok(await c.get(f"{BASE}/costs", headers=h))
        [row] = got["issues"]
        assert (row["issue"], row["usd"], row["high"]) == (
            one["id"],
            one["cost"]["total_usd"],
            True,
        )
        assert row["usd"] == pytest.approx(sum(k["usd"] for k in row["by_kind"]))
        assert (got["before_usd"], got["before_note"], got["unread"]) == (0, "", 0)
        assert got["month_usd"] in (0, row["usd"])  # 앱의 시계는 진짜, 오늘은 시험의 것이다
        assert set(row) == {
            *("issue", "exists", "kind_label", "label", "usd", "before_usd"),
            *("unpriced", "high", "by_kind"),
        }


@pytest.mark.parametrize("login", [staff, guest])
async def test_costs_are_for_the_admin_only(app, login):
    async with client_for(app) as c, client_for(app) as anon:
        await login(c)
        assert (await c.get(f"{BASE}/costs")).status_code == 403
        assert (await anon.get(f"{BASE}/costs")).status_code == 401
