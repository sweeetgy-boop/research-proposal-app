"""고른 예상 성과(안) → 실용화 계획 체크·본문에 넣기 REST (ADR 0123) — 가짜 모드 앱, 시험용 양식.

제안서·연구계획서를 각각 끝까지: 받기 → 고르기 → 체크 제안 → 고른 것만 체크 → 본문에 넣기 → 마무리한
한글 파일의 체크 칸. 마무리는 AI 제안을 체크하지 않는다. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import asyncio
import io
import re
import shutil
import zipfile

import pytest

from rra.domain.models.selection import UTILIZATION
from tests.entrypoints.test_form_fill_flow_api import FORM_LIKE
from tests.entrypoints.test_outcomes_api import IDEA, project_of, suggest
from tests.entrypoints.test_outcomes_kinds_api import choose
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_settings,
    new_run,
    staff,
)

LABELS = {
    "software": "컴퓨터 프로그램의 개발 및 제공",
    "manual": "매뉴얼 작성 및 배포",
    "facility_method": "운영방법 개선",
    "rolling_stock": "개량 또는 대체",
    "commercialization": "실용화계획 있음",
}


@pytest.fixture
async def app(tmp_path):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    shutil.copyfile(FORM_LIKE, settings.config_dir / "templates" / "proposal_korail.hwpx")
    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def client(app):
    async with client_for(app) as c:
        yield c


async def chosen(c, h, rid, ids=("manual-1", "patent-1")) -> dict:
    view = await suggest(c, h, run_id=rid)
    r = await choose(c, h, view, list(ids))
    assert r.status_code == 200, r.text
    return r.json()["outcomes"]


async def checks_of(c, h, view, **target) -> dict:
    r = await c.get(f"/v1/outcomes/{view['doc_id']}/checks", params=target, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["checks"]


async def check(c, h, view, keys, **target):
    body = {**target, "keys": keys}
    return await c.post(f"/v1/outcomes/{view['doc_id']}/checks", headers=h, json=body)


async def put_in(c, h, view, rid, version):
    return await c.post(
        f"/v1/outcomes/{view['doc_id']}/apply-proposal",
        headers=h,
        json={"run_id": rid, "base_version": version},
    )


async def status(c, h, rid) -> dict:
    return (await c.get(f"/v1/runs/{rid}", headers=h)).json()


async def figures_done(c, h, rid):
    """그림을 그리는 동안에는 편집·검토가 막힌다."""
    for _ in range(3000):
        r = await c.get(f"/v1/runs/{rid}/draft", headers=h)
        fig = (await status(c, h, rid)).get("figures_job") or {}
        if r.status_code == 200 and fig.get("status") not in ("queued", "running"):
            return
        await asyncio.sleep(0.01)


async def finalize(c, h, rid, body=None):
    for _ in range(3000):
        r = await c.post(f"/v1/runs/{rid}/final-review", json={}, headers=h)
        if r.status_code != 409:
            break
        await asyncio.sleep(0.01)
    assert r.status_code == 202, r.text
    for _ in range(3000):
        if (await status(c, h, rid))["status"] == "final_reviewed":
            break
        await asyncio.sleep(0.01)
    return await c.post(f"/v1/runs/{rid}/finalize", json=body or {}, headers=h)


def text_of(data: bytes) -> str:
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in zf.namelist() if n.startswith("Contents/section")]
    xml = "\n".join(zf.read(n).decode("utf-8") for n in sorted(names))
    return "\n".join("".join(re.findall(r"<hp:t>([^<]*)</hp:t>", p)) for p in xml.split("</hp:p>"))


def marked(data: bytes) -> set[str]:
    """한글 파일에서 체크(○)된 실용화 계획 항목."""
    lines = text_of(data).split("\n")
    out = set()
    for key, label in LABELS.items():
        (line,) = [ln for ln in lines if label in ln and "(" in ln]
        if "○" in line:
            out.add(key)
    return out


async def test_finalized_file_has_no_checks_unless_the_user_checked(client):
    h = await staff(client)
    rid = await new_run(client, h)
    draft = (await client.get(f"/v1/runs/{rid}/draft", headers=h)).json()
    row = next(s for s in draft["sections"] if s["key"] == "utilization")["choices"]
    assert row["proposed"] and row["confirmed"] is None  # AI 제안은 있다
    r = await finalize(client, h, rid)
    assert r.status_code == 200, r.text
    assert marked(r.content) == set()
    rc = (await client.get(f"/v1/runs/{rid}/render-check", headers=h)).json()
    assert rc["unchecked"] and rc["notes"].count(rc["unchecked"]) == 1


async def test_proposal_from_choice_to_the_finished_file(client):
    h = await staff(client)
    rid = await new_run(client, h)
    view = await chosen(client, h, rid)
    # 사용자가 "차"를 먼저 체크해 두었다
    r = await client.post(
        f"/v1/runs/{rid}/confirm", json={"utilization": ["commercialization"]}, headers=h
    )
    assert r.status_code == 200, r.text
    before = await checks_of(client, h, view, run_id=rid)
    assert [r["key"] for r in before["rows"]] == ["manual", "other"]
    assert before["rows"][0]["because"][0].startswith("매뉴얼·지침 「")
    assert not any(r["checked"] for r in before["rows"]) and before["blocked"] is None
    # 보기만으로는 아무것도 저장되지 않는다
    assert (await status(client, h, rid))["draft_version"] == before["version"]

    r = await check(client, h, view, ["manual"], run_id=rid)
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 1 and r.json()["checks"]["rows"][0]["checked"]
    draft = (await client.get(f"/v1/runs/{rid}/draft", headers=h)).json()
    row = next(s for s in draft["sections"] if s["key"] == "utilization")["choices"]
    assert [x["id"] for x in row["confirmed"]] == ["manual", "commercialization"]
    # 같은 것을 다시 눌러도 그대로, 문서도 늘지 않는다
    v = r.json()["outcomes"]["version"]
    again = await check(client, h, view, ["manual"], run_id=rid)
    assert again.json()["added"] == 0 and again.json()["outcomes"]["version"] == v

    # 본문에 넣기 — 새 버전, 두 번 눌러도 한 번만
    await figures_done(client, h, rid)
    now = await checks_of(client, h, view, run_id=rid)
    assert now["to_add"] == 4 and now["body_blocked"] is None
    stale = await put_in(client, h, view, rid, now["version"] + 1)
    assert stale.status_code == 409
    r = await put_in(client, h, view, rid, now["version"])
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 4 and r.json()["version"] == now["version"] + 1
    r2 = await put_in(client, h, view, rid, r.json()["version"])
    assert r2.json()["added"] == 0 and r2.json()["version"] == r.json()["version"]
    draft = (await client.get(f"/v1/runs/{rid}/draft", headers=h)).json()
    texts = {s["key"]: [x["text"] for x in s["sentences"]] for s in draft["sections"]}
    for key in ("expected_technology", "utilization"):
        planned = [t for t in texts[key] if t.startswith("예상 성과(안): ")]
        assert len(planned) == 2 and texts[key][-2:] == planned and len(texts[key]) > 2
    # 넣은 줄은 다음 추천의 근거가 아니다 / 지어낸 수치·문체 알림이 늘지 않는다
    rc = (await client.get(f"/v1/runs/{rid}/render-check", headers=h)).json()
    assert not any("예상 성과(안)" in str(p) for p in rc["unresolved"])

    r = await finalize(client, h, rid)
    assert r.status_code == 200, r.text
    assert marked(r.content) == {"manual", "commercialization"}  # AI 제안(사·마)은 없다
    assert text_of(r.content).count("예상 성과(안): ") == 4
    # 마무리한 제안서에는 더 체크하거나 넣지 못한다
    done = await checks_of(client, h, view, run_id=rid)
    assert "마무리한 제안서" in done["blocked"]
    r = await check(client, h, view, ["other"], run_id=rid)
    assert r.status_code == 409 and "다시 열기" in r.json()["detail"]
    assert (await put_in(client, h, view, rid, done["version"])).status_code == 409


async def test_unpicked_outcome_leaves_the_check_and_tells(client):
    h = await staff(client)
    rid = await new_run(client, h)
    view = await chosen(client, h, rid)
    r = await check(client, h, view, ["manual"], run_id=rid)
    view = r.json()["outcomes"]
    view = (await choose(client, h, view, ["patent-1"])).json()["outcomes"]
    now = await checks_of(client, h, view, run_id=rid)
    assert [r["key"] for r in now["rows"]] == ["other"]
    assert UTILIZATION["manual"] in now["left_notice"] and "그대로" in now["left_notice"]
    draft = (await client.get(f"/v1/runs/{rid}/draft", headers=h)).json()
    row = next(s for s in draft["sections"] if s["key"] == "utilization")["choices"]
    assert [x["id"] for x in row["confirmed"]] == ["manual"]


async def test_only_suggested_items_and_one_target(client):
    h = await staff(client)
    rid = await new_run(client, h)
    view = await chosen(client, h, rid)
    for keys in (["commercialization"], ["software"], ["없는 값"]):
        r = await check(client, h, view, keys, run_id=rid)
        assert r.status_code == 422, keys
    assert (await check(client, h, view, ["manual"])).status_code == 422
    both = await check(client, h, view, ["manual"], run_id=rid, plan_doc_id="d-000000000000")
    assert both.status_code == 422
    r = await client.get(f"/v1/outcomes/{view['doc_id']}/checks", headers=h)
    assert r.status_code == 422
    # 고른 것이 없으면 본문에 넣지 않는다
    view = (await choose(client, h, view, [])).json()["outcomes"]
    r = await put_in(client, h, view, rid, 1)
    assert r.status_code == 422


async def test_unsaved_edits_block_the_body_only(client):
    h = await staff(client)
    rid = await new_run(client, h)
    view = await chosen(client, h, rid)
    await figures_done(client, h, rid)
    version = (await status(client, h, rid))["draft_version"]
    r = await client.put(
        f"/v1/runs/{rid}/draft/working",
        headers=h,
        json={
            "sections": [{"section": "objective", "texts": ["임시로 고친 목적."]}],
            "base_version": version,
        },
    )
    assert r.status_code == 200, r.text
    now = await checks_of(client, h, view, run_id=rid)
    assert now["blocked"] is None and "임시 편집" in now["body_blocked"]
    r = await put_in(client, h, view, rid, version)
    assert r.status_code == 409 and "임시 편집" in r.json()["detail"]
    assert (await status(client, h, rid))["flow"]["has_working"] is True  # 사라지지 않았다
    assert (await check(client, h, view, ["manual"], run_id=rid)).status_code == 200


async def test_plan_checks_merge_and_the_plan_file(client):
    h = await staff(client)
    rid = await new_run(client, h)
    await client.post(
        f"/v1/runs/{rid}/confirm", json={"utilization": ["commercialization"]}, headers=h
    )
    view = await chosen(client, h, rid)
    r = await client.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid})
    plan = r.json()["doc"]
    pid, ver = plan["doc_id"], plan["version"]
    now = await checks_of(client, h, view, plan_doc_id=pid)
    assert now["target"] == "plan" and [r["key"] for r in now["rows"]] == ["manual", "other"]
    assert (await check(client, h, view, ["manual"], plan_doc_id=pid)).status_code == 422  # 버전
    r = await check(client, h, view, ["manual"], plan_doc_id=pid, base_version=ver + 5)
    assert r.status_code == 409
    r = await check(client, h, view, ["manual"], plan_doc_id=pid, base_version=ver)
    assert r.status_code == 200, r.text
    doc = (await client.get(f"/v1/docs/{pid}", headers=h)).json()["doc"]
    assert doc["content"]["values"]["utilization_methods"] == ["manual", "commercialization"]
    assert doc["version"] == ver + 1 and "가짜" not in str(doc["content"]["values"].get("seal"))
    # 화면의 체크 칸(공용 저장 경로)으로 "차"를 풀 수 있다
    content = doc["content"]
    content["values"]["utilization_methods"] = ["manual"]
    r = await client.put(
        f"/v1/docs/{pid}", headers=h, json={"base_version": ver + 1, "content": content}
    )
    assert r.status_code == 200, r.text
    assert r.json()["doc"]["content"]["values"]["utilization_methods"] == ["manual"]
    r = await client.get(f"/v1/docs/{pid}/hwpx", headers=h)
    assert r.status_code == 200
    text = text_of(r.content)
    assert "아. 매뉴얼 작성 및 배포" in text


async def test_plan_carries_only_what_the_user_checked(client):
    h = await staff(client)
    rid = await new_run(client, h)  # AI 제안은 있지만 체크하지 않았다
    r = await client.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid})
    doc = (await client.get(f"/v1/docs/{r.json()['doc']['doc_id']}", headers=h)).json()["doc"]
    assert not doc["content"]["values"].get("utilization_methods")


async def test_others_documents_guest_and_admin(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    view = await chosen(client, h, rid)
    other_run = await new_run(client, h)
    # 다른 과제의 제안서에는 넣지 않는다
    assert await project_of(client, h, other_run) != view["project_id"]
    assert (await check(client, h, view, ["manual"], run_id=other_run)).status_code == 422
    async with client_for(app) as c2:
        g = await guest(c2)
        r = await c2.get(f"/v1/outcomes/{view['doc_id']}/checks", params={"run_id": rid}, headers=g)
        assert r.status_code == 404
        assert (await check(c2, g, view, ["manual"], run_id=rid)).status_code == 404
        # 공용 계정도 자기 것은 된다
        mine = await new_run(c2, g)
        own = await chosen(c2, g, mine)
        assert (await check(c2, g, own, ["manual"], run_id=mine)).status_code == 200
        # 자기 예상 성과를 남의 제안서에 — 없는 것과 같다
        assert (await check(c2, g, own, ["manual"], run_id=rid)).status_code == 404
        async with client_for(app) as c3:  # 관리자도 두 사람의 문서를 섞지 못한다
            r = await check(c3, AUTH, own, ["manual"], run_id=rid)
            assert r.status_code == 422


async def test_idea_outcomes_can_be_used_in_a_proposal(client):
    h = await staff(client)
    view = await suggest(client, h, idea=IDEA)
    assert view["project_id"] is None
    view = (await choose(client, h, view, ["manual-1"])).json()["outcomes"]
    rid = await new_run(client, h)
    assert (await check(client, h, view, ["manual"], run_id=rid)).status_code == 200


async def test_shared_body_shows_only_chosen_outcomes(app, client):
    h = await staff(client)
    view = await suggest(client, h, idea=IDEA)
    everything = {c["id"]: c["title"] for b in view["branches"] for c in b["candidates"]}
    body = {"doc_id": view["doc_id"], "staff_no": "E2E-0002", "level": "comment"}
    r = await client.post("/v1/shares", headers=h, json=body)
    assert r.status_code == 201, r.text
    async with client_for(app) as other:
        ho = await staff(other, "E2E-0002")
        url = f"/v1/shares/docs/{view['doc_id']}"
        r = await other.get(url, headers=ho)
        assert r.json()["items"][0]["text"] == "고른 성과 없음"
        assert not any(t in r.text for t in everything.values())
        assert (await choose(client, h, view, ["patent-1", "manual-1"])).status_code == 200
        r = await other.get(url, headers=ho)
        assert [i["key"] for i in r.json()["items"]] == ["patent", "manual", "whole"]
        assert r.json()["items"][-1]["text"] == ""
        text = r.text
        hidden = {t for i, t in everything.items() if i not in ("patent-1", "manual-1")}
        assert everything["patent-1"] in text and everything["manual-1"] in text
        assert hidden and not any(t in text for t in hidden)
        # 종류에 단 의견은 고른 것이 바뀌어도 읽힌다
        add = {"item_key": "manual", "body": "이름을 더 짧게."}
        assert (await other.post(f"{url}/comments", headers=ho, json=add)).status_code == 201


# ── 공유받은 사람에게는 문서를 여는 길마다 고른 것만 ──────────
async def test_every_shared_read_gives_only_what_was_chosen(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    view = await suggest(client, h, run_id=rid)
    everything = {c["id"]: c["title"] for b in view["branches"] for c in b["candidates"]}
    did = view["doc_id"]
    body = {"doc_id": did, "staff_no": "E2E-0002", "level": "view"}
    assert (await client.post("/v1/shares", headers=h, json=body)).status_code == 201
    paths = (f"/v1/outcomes/{did}", f"/v1/docs/{did}")
    async with client_for(app) as other:
        ho = await staff(other, "E2E-0002")
        for path in paths:  # 아직 고르지 않았다
            r = await other.get(path, headers=ho)
            assert r.status_code == 200, r.text
            assert not any(t in r.text for t in everything.values()), path
        await choose(client, h, view, ["patent-1", "manual-1"])
        await client.post(
            f"/v1/outcomes/{did}/checks", headers=h, json={"run_id": rid, "keys": ["manual"]}
        )
        hidden = [t for i, t in everything.items() if i not in ("patent-1", "manual-1")]
        for path in paths:
            r = await other.get(path, headers=ho)
            assert everything["patent-1"] in r.text and everything["manual-1"] in r.text, path
            assert hidden and not any(t in r.text for t in hidden), path
            assert rid not in r.text and view["project_id"] not in r.text, path
        doc = r.json()["doc"]
        assert set(doc["content"]) == {"source", "candidates", "chosen", "more", "more_chosen"}
        assert doc["meta"] == {} and doc["shared"] is True and doc["project"] is None
        got = (await other.get(paths[0], headers=ho)).json()["outcomes"]
        assert [b["key"] for b in got["branches"]] == ["patent", "manual"]
        assert "주인이 고른 것만" in got["notice"] and got["search"]["found"] == []
        assert got["search"]["keywords"] == [] and got["search"]["live"] == []
        assert got["branches"][0]["candidates"][0]["basis"]  # 나온 항목 이름은 남는다
        assert got["dropped"] == 0 and got["applied"] == [] and got["ai"]["notice"] is None
        # 옛 버전은 받은 사람에게 열리지 않는다
        old = await other.get(f"/v1/docs/{did}", params={"version": 1}, headers=ho)
        assert old.status_code == 404
    # 주인과 관리자는 종전 그대로
    async with client_for(app) as admin:
        for c, head in ((client, h), (admin, AUTH)):
            full = (await c.get(paths[1], headers=head)).json()["doc"]["content"]
            assert full["basis"] and full["search"]["queries"] and full["checked"]
            seen = (await c.get(paths[0], headers=head)).json()["outcomes"]
            shown = {x["id"] for b in seen["branches"] for x in b["candidates"]}
            assert shown == set(everything) and seen["search"]["found"]


async def test_other_kinds_are_shared_as_before(app, client):
    """규칙은 예상 성과(안)에만 걸린다 — 다른 종류의 내용은 주인이 보는 것과 같다."""
    h = await staff(client)
    rid = await new_run(client, h)
    r = await client.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid})
    did = r.json()["doc"]["doc_id"]
    body = {"doc_id": did, "staff_no": "E2E-0002", "level": "view"}
    assert (await client.post("/v1/shares", headers=h, json=body)).status_code == 201
    mine = (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
    async with client_for(app) as other:
        ho = await staff(other, "E2E-0002")
        got = (await other.get(f"/v1/docs/{did}", headers=ho)).json()["doc"]
    assert got["shared"] is True and got["content"] == mine["content"]
    assert list(app.state.api_context.shared_contents) == ["expected_outcomes"]


async def test_a_broken_shared_rule_shows_nothing_instead_of_everything(app, client):
    h = await staff(client)
    view = await suggest(client, h, idea=IDEA)
    body = {"doc_id": view["doc_id"], "staff_no": "E2E-0002", "level": "view"}
    await client.post("/v1/shares", headers=h, json=body)

    def broken(_content):
        raise RuntimeError("비밀")

    app.state.api_context.shared_contents["expected_outcomes"] = broken
    async with client_for(app) as other:
        ho = await staff(other, "E2E-0002")
        r = await other.get(f"/v1/docs/{view['doc_id']}", headers=ho)
        assert r.status_code == 200 and r.json()["doc"]["content"] == {}


def test_shared_rule_hook_refuses_bad_registrations(app):
    ctx = app.state.api_context
    for name, kind in (("x", "expected_outcomes"), ("x", "없는 종류"), ("Bad Name", "report")):
        with pytest.raises(ValueError):
            ctx.add_shared_content(name, kind, dict)


# ── 전에 넣은 줄을 고친 뒤 · 빈 목록 ─────────────────────────
async def test_edited_line_is_told_and_a_revert_can_be_filled_again(client):
    h = await staff(client)
    rid = await new_run(client, h)
    view = await chosen(client, h, rid, ids=("manual-1",))
    await figures_done(client, h, rid)
    first = (await checks_of(client, h, view, run_id=rid))["version"]
    put = await put_in(client, h, view, rid, first)
    assert put.json()["added"] == 2 and put.json()["held_notice"] is None
    r = await client.post(f"/v1/runs/{rid}/revert", headers=h, json={"to": first})
    assert r.status_code == 200, r.text
    now = await checks_of(client, h, view, run_id=rid)
    assert now["to_add"] == 0 and "두 번 들어갑니다" in now["held_notice"]
    assert "매뉴얼·지침 「" in now["held_notice"] and rid not in str(now)
    quiet = await put_in(client, h, view, rid, now["version"])
    assert quiet.json()["added"] == 0 and quiet.json()["version"] == now["version"]
    assert quiet.json()["held_notice"] == now["held_notice"]
    r = await client.post(
        f"/v1/outcomes/{view['doc_id']}/apply-proposal",
        headers=h,
        json={"run_id": rid, "base_version": now["version"], "again": True},
    )
    assert r.status_code == 200 and r.json()["added"] == 2


async def test_plan_insert_tells_about_edited_lines(client):
    h = await staff(client)
    rid = await new_run(client, h)
    view = await chosen(client, h, rid, ids=("manual-1",))
    r = await client.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid})
    pid = r.json()["doc"]["doc_id"]
    url = f"/v1/outcomes/{view['doc_id']}/apply"

    async def apply(version, **kw):
        body = {"plan_doc_id": pid, "base_version": version, **kw}
        r = await client.post(url, headers=h, json=body)
        assert r.status_code == 200, r.text
        return r.json()

    out = await apply(r.json()["doc"]["version"])
    assert out["added"] == 2 and out["held_notice"] is None
    doc = (await client.get(f"/v1/docs/{pid}", headers=h)).json()["doc"]
    values = doc["content"]["values"]
    values["effect_technical"] = [*values["effect_technical"][:-1], "점검 책을 만든다."]
    r = await client.put(
        f"/v1/docs/{pid}",
        headers=h,
        json={"base_version": doc["version"], "content": doc["content"]},
    )
    assert r.status_code == 200, r.text
    version = r.json()["doc"]["version"]
    held = await apply(version)
    assert held["added"] == 0 and held["plan"]["version"] == version
    assert "매뉴얼·지침 「" in held["held_notice"]
    assert (await apply(version, again=True))["added"] == 1


async def test_plan_tells_about_lines_edited_in_the_proposal_it_came_from(client):
    """제안서에 넣고 → 제안서에서 줄을 고친 뒤 이어 쓴 계획서도 [넣기] 전에 안다."""
    h = await staff(client)
    rid = await new_run(client, h)
    view = await chosen(client, h, rid, ids=("manual-1",))
    await figures_done(client, h, rid)
    v = (await checks_of(client, h, view, run_id=rid))["version"]
    v = (await put_in(client, h, view, rid, v)).json()["version"]
    plan_url = "/v1/plans/ai/from-proposal"
    same = (await client.post(plan_url, headers=h, json={"run_id": rid})).json()["doc"]["doc_id"]
    kept = await checks_of(client, h, view, plan_doc_id=same)
    assert kept["to_add"] == 0 and kept["held_notice"] is None  # 고치지 않은 줄은 그대로 옮겨 왔다

    edit = {"section": "expected_technology", "texts": ["점검 책을 만들어 쓴다."]}
    r = await client.post(
        f"/v1/runs/{rid}/edits", headers=h, json={"base_version": v, "sections": [edit]}
    )
    assert r.status_code == 200, r.text
    r = await client.post(plan_url, headers=h, json={"run_id": rid})
    pid = r.json()["doc"]["doc_id"]
    # 계획서를 한 번 저장해도 이어받은 제안서를 잊지 않는다
    doc = (await client.get(f"/v1/docs/{pid}", headers=h)).json()["doc"]
    r = await client.put(
        f"/v1/docs/{pid}",
        headers=h,
        json={"base_version": doc["version"], "content": {"values": doc["content"]["values"]}},
    )
    assert r.status_code == 200, r.text
    now = await checks_of(client, h, view, plan_doc_id=pid)
    assert now["to_add"] == 0 and "이어받은 제안서" in now["held_notice"]
    body = {"plan_doc_id": pid, "base_version": now["version"]}
    url = f"/v1/outcomes/{view['doc_id']}/apply"
    quiet = (await client.post(url, headers=h, json=body)).json()
    assert quiet["added"] == 0 and quiet["plan"]["version"] == now["version"]
    assert quiet["held_notice"] == now["held_notice"] and rid not in quiet["held_notice"]
    again = (await client.post(url, headers=h, json={**body, "again": True})).json()
    assert again["added"] == 1 and again["held_notice"] is None


async def test_rest_empty_list_clears_and_a_missing_one_keeps(client):
    h = await staff(client)
    rid = await new_run(client, h)
    url = f"/v1/runs/{rid}/confirm"
    r = await client.post(url, headers=h, json={"task_type": "basic", "utilization": ["manual"]})
    assert r.json()["confirmed"]["utilization"] == ["manual"]
    r = await client.post(url, headers=h, json={"task_type": "applied"})  # 보내지 않음 = 그대로
    assert r.json()["confirmed"]["utilization"] == ["manual"]
    r = await client.post(url, headers=h, json={"utilization": []})
    assert r.status_code == 200 and "utilization" not in r.json()["confirmed"]
    await client.post(url, headers=h, json={"utilization": ["manual"]})
    r = await finalize(client, h, rid)
    assert marked(r.content) == {"manual"}
    r = await client.post(f"/v1/runs/{rid}/finalize", headers=h, json={"utilization": []})
    assert r.status_code == 200 and marked(r.content) == set()


async def test_the_shared_rule_stays_when_the_feature_is_off(tmp_path):
    """예상 성과 기능을 꺼도 저장된 문서의 공유는 남는다 — 규칙은 공유 기능이 건다."""
    from tests.entrypoints.test_outcomes_api import build

    app = build(tmp_path, outcomes_yaml="enabled: false\n")
    ctx = app.state.api_context
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a), await staff(b, "E2E-0002")
        owner = ctx.projects.find_doc_owner
        rid = await new_run(a, ha)
        plan = await a.post("/v1/plans/ai/from-proposal", headers=ha, json={"run_id": rid})
        user = owner(plan.json()["doc"]["doc_id"])
        pairs = (("a", "고름"), ("b", "숨김"))
        rows = [{"id": i, "branch": "patent", "title": t} for i, t in pairs]
        content = {"candidates": rows, "chosen": ["a"], "basis": []}
        doc = ctx.projects.create_doc(user, kind="expected_outcomes", title="성과", content=content)
        body = {"doc_id": doc.id, "staff_no": "E2E-0002", "level": "view"}
        assert (await a.post("/v1/shares", headers=ha, json=body)).status_code == 201
        r = await b.get(f"/v1/docs/{doc.id}", headers=hb)
        assert r.status_code == 200 and "고름" in r.text and "숨김" not in r.text
