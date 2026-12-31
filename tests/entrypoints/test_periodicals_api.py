"""주간·월간 정기 보고서 REST (ADR 0147) — 가짜 모드 앱. 소식과 글은 지어낸 것이다."""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from rra.config_loader import feature_config
from rra.domain.models.periodical_settings import PeriodicalSettings
from tests.entrypoints.test_api import AUTH
from tests.entrypoints.test_projects_api import client_for, guest, make_app, make_settings, staff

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


async def made(c, h, kind="weekly") -> dict:
    """그 종류의 가장 새 기간을 확정하기 직전까지."""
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


async def test_nothing_runs_or_mails_by_itself(tmp_path):
    """보고서는 켜도 예약 실행은 소유자가 따로 켤 때까지 꺼 둔다."""
    cfg = feature_config(make_settings(tmp_path), "periodicals", PeriodicalSettings)
    assert not cfg.schedule.weekly.enabled and not cfg.schedule.monthly.enabled


async def test_switched_off_the_pages_are_gone(tmp_path):
    async with client_for(make_app(tmp_path, turn_off=("periodicals",))) as c:
        assert (await c.get("/healthz")).json()["features"]["periodicals"] is False
        assert (await c.get(BASE, headers=await staff(c))).status_code == 404


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
async def test_an_issue_from_finding_to_publishing(app, kind):
    async with client_for(app) as c, client_for(app) as reader:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["periodicals"] is True
        done = await fixed(c, h, kind)
        assert (done["status"], done["number"], done["editable"]) == ("fixed", 1, False)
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


async def test_drafts_are_for_staff_only(app):
    async with client_for(app) as c, client_for(app) as reader, client_for(app) as colleague:
        one = await made(c, await staff(c))
        g = await guest(reader)
        assert ok(await reader.get(BASE, headers=g))["issues"] == []
        url = f"{BASE}/{one['id']}"
        for path in (url, f"{url}/pdf", f"{url}/pages", f"{url}/hwpx", one["cover"]):
            assert (await reader.get(path, headers=g)).status_code == 404, path
        assert (await reader.get(f"{url}/progress", headers=g)).status_code == 403
        await staff(colleague, "E2E-0002")  # 다른 직원은 이어서 고칠 수 있다
        assert ok(await colleague.get(url))["editable"] is True


async def test_a_draft_turns_to_field_pages_and_back(app):
    async with client_for(app) as c:
        h = await staff(c)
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
    }
    plain = ("", "/ai/find", "/ai/plan", "/ai/write", "/ai/topics", "/ai/cover", "/ai/compare")
    plain = (*plain, "/stop", "/check", "/notify")
    return ({} if tail in plain else {"base_version": 1}) | bodies.get(tail, {})


async def test_every_write_is_refused_to_guests_and_strangers(app):
    async with client_for(app) as c, client_for(app) as anon:
        g = await guest(c)
        found = writes(app)
        assert len(found) == 28
        for method, path in found:
            tail = path.removeprefix(BASE).removeprefix("/{issue_id}").replace("{item}", "n1")
            url = path.replace("{issue_id}", "weekly-20261207").replace("{item}", "n1")
            more = {"json": body_for(tail), "params": {"base_version": 1}}
            r = await c.request(method, url, headers=g, **more)
            assert r.status_code == 403, (method, path, r.text)
            assert (await anon.request(method, url, **more)).status_code in (401, 403), path
        for path in (BASE, f"{BASE}/about", f"{BASE}/weekly-20261207"):
            assert (await anon.get(path)).status_code == 401


def test_calls_that_ask_ai_are_under_ai(app):
    from rra.domain.rules.guest_cap import FEATURE_PREFIXES

    assert "periodicals" in FEATURE_PREFIXES
    under = {p.rsplit("/ai/")[1] for _, p in writes(app) if "/ai/" in p}
    assert under == {"find", "plan", "write", "topics", "cover", "items", "compare"}


async def test_a_changed_meaning_is_shown_and_confirmed(tmp_path):
    app = make_app(tmp_path, turn_on=("periodicals", "periodicals.compare"))
    async with client_for(app) as c:
        h = await staff(c)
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
        content["news"][0]["title"]["text"] = "모르는 지침"
        body = {"base_version": now["version"], "content": content}
        now = ok(await c.put(f"{url}/content", headers=h, json=body))
        assert now["compare"]["needed"] == 2
        assert "compare_needed" in {p["code"] for p in now["problems"]}
        now = await compared()
        rows = {r["slot"]: r for r in now["compare"]["rows"]}
        assert {k: r["state"] for k, r in rows.items()} == {
            "lead.title": "different",
            "news.r1": "unknown",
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
        h = await staff(c)
        one = await made(c, h)
        assert one["compare"] == {"enabled": False, "needed": 0, "rows": []}
        r = await c.post(f"{BASE}/{one['id']}/ai/compare", headers=h, json={})
        assert (r.status_code, r.json()["code"]) == (422, "compare_off")


async def test_no_answer_names_a_person(app):
    async with client_for(app) as c:
        h = await staff(c)
        done = await fixed(c, h)
        url = f"{BASE}/{done['id']}"
        for path in (BASE, url, f"{url}?edition=1", f"{url}/progress", f"{BASE}/about"):
            text = (await c.get(path, headers=h)).text
            assert not re.search(r"staff[:_]|created_by|updated_by|owner|E2E-", text), path


async def test_conflicts_and_refusals_are_told_apart(app):
    async with client_for(app) as c:
        h = await staff(c)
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
        h = await staff(c)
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
        h = await staff(c)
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


async def test_admin_token_only_looks(app):
    async with client_for(app) as c, client_for(app) as admin:
        one = await made(c, await staff(c))
        assert ok(await admin.get(f"{BASE}/about", headers=AUTH))["can_make"] is False
        url = f"{BASE}/{one['id']}"
        seen = ok(await admin.get(url, headers=AUTH))
        assert seen["editable"] is False and seen["content"]
        for path in (f"{url}/progress", f"{url}/pages", f"{BASE}/periods"):
            assert (await admin.get(path, headers=AUTH)).status_code == 200, path
        assert ok(await admin.post(f"{url}/check", headers=AUTH))["problems"] == []
        at = {"base_version": one["version"]}
        for method, path in writes(app):
            if path.endswith("/check"):
                continue
            path = path.replace("{issue_id}", one["id"]).replace("{item}", "n1")
            tail = path.removeprefix(url).removeprefix(BASE)
            more = {"json": body_for(tail), "params": at}
            r = await admin.request(method, path, headers=AUTH, **more)
            assert r.status_code == 403, (method, path, r.text)
        assert ok(await admin.get(url, headers=AUTH))["version"] == one["version"]


async def test_a_doubtful_name_stops_the_fixing_on_the_server(app):
    async with client_for(app) as c:
        h = await staff(c)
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
        h = await staff(c)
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
        h = await staff(c)
        starts = [w["start"] for w in (await opened(c, h, "monthly"))["weeks"]]
        ok(await c.post(BASE, headers=h, json={"kind": "weekly", "day": starts[1]}), 201)
        again = await c.post(BASE, headers=h, json={"kind": "monthly", "day": starts[1]})
        weeks = ok(again)["weeks"]
        assert [w["state"] for w in weeks[:3]] == ["none", "draft", "none"]
        assert not any(w["issue"] or w["edition"] for w in weeks)
