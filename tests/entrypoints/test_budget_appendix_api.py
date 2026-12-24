"""산출내역 별첨과 연구계획서로 넘기기의 전체 흐름 (ADR 0117) — 가짜 모드 앱(build_api)으로 끝까지.

- 산출내역 저장 → 마무리 → 내려받은 HWPX 를 다시 열어 별첨 표의 글과 본문 소요예산 칸을 본다
  (생성 모드 + 시험용 양식 채움 모드, 그림·사진이 있는 제안서).
- 빼기·문서 없음·잠김·빈 산출내역이면 별첨이 없다. 다시 올린 제안서 읽기가 별첨을 본문으로 읽지
  않는다.
- 연구계획서로 이어 쓰면 값이 그대로 넘어가고, 넘기지 못해도 이어 쓰기는 된다. 넘어간 값은 직전
  운영 버전의 모델로 읽힌다.
자료·숫자는 모두 지어낸 것이다.
"""

from __future__ import annotations

import io
import json
import logging
import re
import shutil
import zipfile

import pytest
import yaml

from rra.adapters.llm.daily_budget import FileDailyBudget
from rra.adapters.rendering.hwpx import verify_hwpx
from rra.domain.models.plans import BudgetInput
from rra.domain.rules import budget_carry
from tests.entrypoints.test_appendix_api import (
    FINALIZE,
    FORM_LIKE,
    appendix_tables,
    cell_texts,
    section,
    to_final_reviewed,
)
from tests.entrypoints.test_budget_rollback import (
    OLD_EQUIPMENT_KEYS,
    OLD_INPUT_KEYS,
    OldBudgetResult,
)
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_settings,
    new_run,
    staff,
)

TITLE = "연구개발비 산출내역(안)"
MARK = f"별첨  {TITLE}"
OCTET = {"content-type": "application/octet-stream"}
END = {**FINALIZE, "proposed_on": "2026-12-24", "department": "시험연구처"}
# 내부 5,000×12×30% = 18,000 · 외부 3,000×12×50% = 18,000 · 장비 3×1,250 = 3,750 · 여비 1,500 ·
# 위탁 해당 없음 · 과학문화 1,800(상한 1,800)
# 실제 소요예산 = 18,000 + 5,250 + 0 + 1,800 = 25,050 · 총계 = 43,050
BUDGET = {
    "months": "12",
    "internal": [{"kind": "책임연구원", "name": "지어낸이름", "base": "5,000", "rate": "30"}],
    "external": [{"kind": "공동연구원", "base": "3000", "rate": "50"}],
    "equipment": [{"item": "진동 <센서> & 묶음", "unit": "개", "quantity": "3", "price": "1250"}],
    "activity": {"domestic_travel": {"basis": "현장 조사 4회", "amount": "1500"}},
    "none": ["commissioned"],
    "indirect": [{"item": "성과 홍보물", "basis": "소책자", "amount": "1800"}],
}
NET, GROSS = 25_050, 43_050


def app_with(tmp_path, *, template: bool = False, budget_on: bool = True):
    settings = make_settings(tmp_path)
    if template:  # 양식 채움 모드 — 시험용 양식(실제 양식이 아니다)
        shutil.copyfile(FORM_LIKE, settings.config_dir / "templates" / "proposal_korail.hwpx")
    if not budget_on:
        (settings.config_dir / "budget.yaml").write_text("enabled: false\n", encoding="utf-8")
    from rra.composition import build_api

    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def app(tmp_path):
    return app_with(tmp_path)


@pytest.fixture
async def client(app):
    async with client_for(app) as c:
        yield c


async def write_budget(c, h, rid, budget=None, **body) -> dict:
    r = await c.post("/v1/budget", headers=h, json={"run_id": rid})
    assert r.status_code in (200, 201), r.text
    view = r.json()["budget"]
    payload = {
        "base_version": view["version"],
        "budget": BUDGET if budget is None else budget,
        "body_basis": "net",
        "account": "연구개발비",
        **body,
    }
    r = await c.put(f"/v1/budget/{view['doc_id']}", headers=h, json=payload)
    assert r.status_code == 200, r.text
    return r.json()["budget"]


async def finalize(c, h, rid, body=END) -> tuple[bytes, dict]:
    r = await c.post(f"/v1/runs/{rid}/finalize", headers=h, json=body)
    assert r.status_code == 200, r.text
    verify_hwpx(r.content)
    return r.content, json.loads(r.headers["x-rra-check"])


async def planned(c, h, rid) -> list[str]:
    r = await c.get(f"/v1/runs/{rid}/render-check", headers=h)
    assert r.status_code == 200, r.text
    return r.json().get("appendices", [])


def words(xml: str) -> str:
    return "\n".join(re.findall(r"<hp:t>([^<]*)</hp:t>", xml))


def parts_of(data: bytes) -> dict[str, bytes]:
    """파일 속 항목들. 그림의 단락·항목 번호와 만든 시각은 렌더할 때마다 다르다 — 그것만 가린다."""
    ids = rb'(?:id|instid|binaryItemIDRef|idref|href)="[^"]*"|\d{4}-\d\d-\d\dT[\d:.]+Z?'
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        out = {name: zf.read(name) for name in zf.namelist()}
    return {n: re.sub(ids, b"", d) if n.endswith((".xml", ".hpf")) else d for n, d in out.items()}


# ── HWPX 끝까지 ──────────────────────────────────────────
@pytest.mark.parametrize("template", [False, True], ids=["generate", "template"])
async def test_the_estimate_ends_up_at_the_end_of_the_downloaded_file(tmp_path, template):
    async with client_for(app_with(tmp_path, template=template)) as c:
        rid = await to_final_reviewed(c, photos=True)  # 그림과 사진이 있는 제안서
        assert await planned(c, AUTH, rid) == []
        saved = await write_budget(c, AUTH, rid)
        assert await planned(c, AUTH, rid) == [TITLE]
        data, check = await finalize(c, AUTH, rid)
        assert check["appendices"] == [TITLE] and check["appendix_failed"] == []
        xml = section(data)
        assert xml.rindex("<hp:pic") < xml.index(MARK)  # 그림·사진 뒤
        total, internal, external, equipment, activity, commissioned, indirect = (
            cell_texts(t) for t in appendix_tables(xml)
        )
        # 덮인 칸은 없다(병합) — 서식의 총괄표와 같은 짜임
        assert total == [
            ["구분", "금액", "비고"],
            ["인건비", "내부인건비", "18,000", "미지급"],
            ["외부인건비", "18,000", ""],
            ["소계", "36,000", ""],
            ["직접비", "연구시설·장비·재료비", "3,750", ""],
            ["연구활동비", "1,500", ""],
            ["소계", "5,250", ""],
            ["위탁연구비", "0", "해당 없음"],
            ["간접비", "과학문화활동비", "1,800", ""],
            ["총계(내부인건비 포함)", "43,050", ""],
            ["실제 소요예산(내부인건비 제외)", "25,050", ""],
        ]
        assert internal[1] == ["책임연구원", "", "", "", "5,000", "30", "18,000", ""]
        assert external[1] == ["공동연구원", "", "", "", "3,000", "50", "18,000", ""]
        assert equipment[1:] == [
            ["", "진동 <센서> & 묶음", "", "개", "3", "1,250", "3,750", ""],
            ["합계", "3,750", ""],
        ]
        assert activity[1] == ["국내여비", "현장 조사 4회", "1,500", ""]
        assert commissioned[-1] == ["합계", "0", "해당 없음"]
        assert indirect[1:] == [["성과 홍보물", "소책자", "1,800", ""], ["합계", "1,800", ""]]
        text = words(xml)
        assert "지어낸이름" not in text
        body, _, tail = text.partition(MARK)
        assert "25,050" in body and "연구개발비" in body and "43,050" not in body
        assert "(금액단위 : 천원) · 연구기간 : 12개월" in tail and "상한 1,800천원." in tail

        # 마무리 뒤 산출내역을 고치고 다시 마무리하면 새 값
        changed = {**BUDGET, "activity": {"domestic_travel": {"amount": "2000"}}}
        r = await c.put(
            f"/v1/budget/{saved['doc_id']}",
            headers=AUTH,
            json={"base_version": saved["version"], "budget": changed, "body_basis": "gross"},
        )
        assert r.status_code == 200 and "[최종 마무리]를 다시" in r.json()["body_sync"]["note"]
        again = section((await finalize(c, AUTH, rid))[0])
        assert cell_texts(appendix_tables(again)[0])[-2:] == [
            ["총계(내부인건비 포함)", "43,550", ""],
            ["실제 소요예산(내부인건비 제외)", "25,550", ""],
        ]
        body, _, _tail = words(again).partition(MARK)
        assert "43,550" in body and "25,050" not in body  # 총계로 바꿔 골랐다


async def test_without_an_attached_estimate_the_file_is_the_same_as_before(app, client):
    """문서 없음·빈 산출내역·빼기·잠김 — 모두 별첨이 없는 마무리와 같은 파일이다."""
    c, h = client, AUTH
    rid = await to_final_reviewed(c)
    plain, check = await finalize(c, h, rid)
    assert "appendices" not in check and MARK not in section(plain)

    async def same_as_plain() -> None:
        assert await planned(c, h, rid) == []
        data, check = await finalize(c, h, rid)
        assert "appendices" not in check and "appendix_failed" not in check
        assert parts_of(data) == parts_of(plain)

    view = (await c.post("/v1/budget", headers=h, json={"run_id": rid})).json()["budget"]
    did = view["doc_id"]
    await same_as_plain()  # 막 만든 빈 산출내역
    brief = (await c.get(f"/v1/budget/runs/{rid}", headers=h)).json()["budget"]
    assert brief["appendix"] == {
        "will_attach": False,
        "state": "empty",
        "message": "채운 내용이 없어 붙지 않습니다.",
    }

    async def set_budget(version: int, **body):
        # 본문 칸은 그대로 두고(넣지 않음) 별첨만 본다
        payload = {"base_version": version, "budget": BUDGET, "body_basis": "none", **body}
        return await c.put(f"/v1/budget/{did}", headers=h, json=payload)

    assert (await set_budget(1, attach=False)).status_code == 200
    await same_as_plain()  # 빼기
    r = await c.put(f"/v1/budget/{did}/attach", headers=h, json={"base_version": 2, "attach": True})
    assert r.status_code == 200, r.text
    assert await planned(c, h, rid) == [TITLE]
    assert MARK in section((await finalize(c, h, rid))[0])
    # 이 규칙을 모르는 표식이 달려 잠긴 문서 — 없는 것으로 본다
    ctx = app.state.api_context
    owner = ctx.runs.find_owner(rid)
    store = ctx.projects.store
    doc = store.load_doc(owner, did)
    locked = doc.model_copy(update={"meta": {**doc.meta, "needs": ["budget.some_newer_rule"]}})
    store.save_doc(locked)
    await same_as_plain()


# ── 넣기·빼기 ────────────────────────────────────────────
async def test_attach_toggle_only_changes_the_flag(app):
    async with client_for(app) as c, client_for(app) as other:
        h = await staff(c, "E2E-0001")
        rid = await new_run(c, h)
        saved = await write_budget(c, h, rid)
        url = f"/v1/budget/{saved['doc_id']}/attach"
        before = (await c.get(f"/v1/docs/{saved['doc_id']}", headers=h)).json()["doc"]["content"]
        r = await c.put(url, headers=h, json={"base_version": saved["version"], "attach": False})
        assert r.status_code == 200, r.text
        brief = r.json()["budget"]
        assert brief["attach"] is False and brief["version"] == saved["version"] + 1
        assert brief["appendix"]["state"] == "off" and brief["net"]["amount"] == NET
        assert brief["body"]["state"] == "matched"
        after = (await c.get(f"/v1/docs/{saved['doc_id']}", headers=h)).json()["doc"]["content"]
        assert after == {**before, "attach": False}
        stale = await c.put(url, headers=h, json={"base_version": saved["version"], "attach": True})
        assert stale.status_code == 409
        for bad in ({"base_version": 3}, {"base_version": 3, "attach": True, "budget": {}}):
            assert (await c.put(url, headers=h, json=bad)).status_code == 422
        pid = saved["project_id"]
        body = {"kind": "report", "title": "보고서"}
        r = await c.post(f"/v1/projects/{pid}/docs", headers=h, json=body)
        other_kind = r.json()["doc"]["id"]
        r = await c.put(
            f"/v1/budget/{other_kind}/attach", headers=h, json={"base_version": 1, "attach": True}
        )
        assert r.status_code == 404  # 다른 종류의 문서
        hb = await staff(other, "E2E-0002")
        r = await other.put(url, headers=hb, json={"base_version": 3, "attach": True})
        assert r.status_code == 404
        r = await c.put(url, json={"base_version": 3, "attach": True})  # CSRF 머리 없음
        assert r.status_code == 403


async def test_a_table_that_cannot_be_made_is_told_before_saving_and_at_the_end(client):
    h = AUTH
    rid = await to_final_reviewed(client)
    lines = "\n".join(str(n) for n in range(11))
    bad = {**BUDGET, "activity": {"printing": {"basis": lines, "amount": "1"}}}
    view = await write_budget(client, h, rid, bad)
    assert "'인쇄비 산출근거' 칸을" in view["appendix_problem"]
    url = f"/v1/budget/{view['doc_id']}/compute"
    r = await client.post(url, headers=h, json={"budget": bad})
    assert r.json()["appendix_problem"] == view["appendix_problem"]
    r = await client.post(url, headers=h, json={"budget": BUDGET})
    assert r.json()["appendix_problem"] == ""
    brief = (await client.get(f"/v1/budget/runs/{rid}", headers=h)).json()["budget"]
    assert brief["appendix"]["state"] == "refused"
    # 제안서는 별첨 없이 나가고, 붙이지 못했다고 알린다
    data, check = await finalize(client, h, rid)
    assert check["appendices"] == [] and check["appendix_failed"] == [TITLE]
    assert MARK not in section(data)


async def test_guest_saves_are_not_counted_as_ai_calls(tmp_path, monkeypatch):
    from rra import composition

    counter = FileDailyBudget(tmp_path / "guest_ai_calls.json", 0, count_only=True)
    monkeypatch.setattr(composition, "build_guest_ai_budget", lambda settings=None: counter)
    async with client_for(app_with(tmp_path)) as c:
        h = await guest(c)
        rid = await new_run(c, h)
        used = counter.used()
        assert used > 0  # 제안서 만들기는 센다 — 카운터가 걸려 있다
        saved = await write_budget(c, h, rid)
        assert saved["body"]["state"] == "matched"  # 본문 금액도 들어갔다
        body = {"base_version": saved["version"], "attach": False}
        r = await c.put(f"/v1/budget/{saved['doc_id']}/attach", headers=h, json=body)
        assert r.status_code == 200 and counter.used() == used


# ── 다시 올린 제안서 읽기 ────────────────────────────────
@pytest.mark.parametrize("template", [False, True], ids=["generate", "template"])
async def test_reuploaded_proposal_does_not_read_the_appendix_as_the_body(tmp_path, template):
    async with client_for(app_with(tmp_path, template=template)) as c:
        rid = await to_final_reviewed(c)
        saved = await write_budget(c, AUTH, rid)
        with_appendix, _ = await finalize(c, AUTH, rid)
        r = await c.put(
            f"/v1/budget/{saved['doc_id']}/attach",
            headers=AUTH,
            json={"base_version": saved["version"], "attach": False},
        )
        assert r.status_code == 200
        without, _ = await finalize(c, AUTH, rid)
        assert MARK in section(with_appendix) and MARK not in section(without)
        for path in ("/v1/refine/files", "/v1/feasibility/files"):
            seen = []
            for data in (with_appendix, without):
                r = await c.post(path, headers={**AUTH, **OCTET}, content=data)
                assert r.status_code == 201, r.text
                doc = r.json()["doc"]
                did = doc.get("doc_id") or doc["id"]
                stored = (await c.get(f"/v1/docs/{did}", headers=AUTH)).json()["doc"]["content"]
                text = json.dumps(stored, ensure_ascii=False, sort_keys=True)
                seen.append(re.sub(r'"line_count": \d+', "", text))  # 파일의 줄 수만 다르다
            assert seen[0] == seen[1], path
            assert "25,050" in seen[0] and "43,050" not in seen[0], path  # 본문 금액만
            assert "미지급" not in seen[0] and "진동" not in seen[0], path


# ── 연구계획서로 넘기기 ──────────────────────────────────
async def make_plan(c, h, rid, *, dates=None) -> dict:
    if dates:
        pid = (await c.get(f"/v1/runs/{rid}/project", headers=h)).json()["project"]["id"]
        body = {"started_on": dates[0], "due_on": dates[1]}
        assert (await c.patch(f"/v1/projects/{pid}", headers=h, json=body)).status_code == 200
    r = await c.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid})
    assert r.status_code == 201, r.text
    did = r.json()["doc"]["doc_id"]
    return (await c.get(f"/v1/docs/{did}", headers=h)).json()["doc"]


ONE_YEAR = ("2027-01-01", "2027-12-31")


async def test_the_estimate_moves_into_the_plan_as_it_is(client):
    h = await staff(client)
    rid = await new_run(client, h)
    # 산식으로 낸 금액(수량 × 단가·외부인건비)과 직접 넣은 금액이 함께 있다
    budget = {
        **BUDGET,
        "external": [*BUDGET["external"], {"kind": "사무원", "amount": "2,000", "note": "보조"}],
        "commissioned": [{"task": "현장 시험", "type": "용역", "months": "6", "total": "20000"}],
        "none": [],
    }
    saved = await write_budget(client, h, rid, budget)
    plan = (await make_plan(client, h, rid, dates=ONE_YEAR))["content"]
    given, moved = saved["input"], plan["budget"]
    assert moved["months"] == given["months"] == "12"
    for name in ("internal", "activity", "commissioned", "indirect", "none"):
        assert moved[name] == given[name], name
    # 산식으로 낸 줄은 금액 칸에 그 금액이 적혀 넘어간다 — 다른 칸은 그대로
    assert [r["amount"] for r in moved["external"]] == ["18000", "2,000"]
    assert [r["amount"] for r in moved["equipment"]] == ["3750"]
    for name in ("external", "equipment"):
        bare = [{k: v for k, v in r.items() if k != "amount"} for r in moved[name]]
        assert bare == [{k: v for k, v in r.items() if k != "amount"} for r in given[name]]
    assert moved["internal"][0]["name"] == "" and "지어낸이름" not in json.dumps(
        plan, ensure_ascii=False
    )
    # 계획서 엔진이 낸 아홉 줄 = 산출내역의 같은 줄
    mine = {ln["key"]: ln["amount"] for ln in saved["result"]["lines"]}
    theirs = {ln["key"]: ln["amount"] for ln in plan["budget_result"]["lines"]}
    assert len(theirs) == 9 and theirs == mine and None not in theirs.values()
    assert theirs["total"] == 65_050
    assert plan["budget_result"]["indirect_cap"] == saved["result"]["indirect_cap"]
    # 서식 칸에도 들어가 있다
    assert plan["values"]["cost_period"] == "12"
    assert plan["values"]["cost_equipment"][0]["amount"] == "3,750"
    notices = plan["plan"]["notices"]
    assert budget_carry.CARRIED in notices
    assert not any("당해연도 기준으로 고쳐" in n for n in notices)
    # 직전 운영 버전의 모델로 읽힌다 — 새 칸이 없다
    old = OldBudgetResult.model_validate(plan["budget_result"])
    assert old.months == 12 and {ln.key: ln.amount for ln in old.lines} == mine
    assert set(moved) == OLD_INPUT_KEYS
    assert all(set(r) == OLD_EQUIPMENT_KEYS for r in moved["equipment"])
    assert all(isinstance(n, str) for n in notices)


async def test_multi_year_estimate_is_moved_and_flagged(client):
    h = await staff(client)
    rid = await new_run(client, h)
    await write_budget(client, h, rid, {**BUDGET, "months": "24"})
    plan = (await make_plan(client, h, rid, dates=("2027-01-01", "2028-12-31")))["content"]
    assert plan["budget"]["months"] == "24" and plan["budget_result"]["months"] == 24
    assert (
        "제안서 산출내역(연구기간 24개월 기준)을 그대로 옮겼습니다 — 당해연도 기준으로 고쳐 "
        "주십시오." in plan["plan"]["notices"]
    )


async def test_blank_period_is_filled_by_the_plan_and_said_so(client):
    """산출내역에 연구기간이 없으면 연구계획서가 1차년도 달 수로 계산한다 — "그대로"가 아니다."""
    h = await staff(client)
    rid = await new_run(client, h)
    await write_budget(client, h, rid, {**BUDGET, "months": ""})
    plan = (await make_plan(client, h, rid, dates=("2027-07-01", "2028-06-30")))["content"]
    assert plan["budget"]["months"] == "" and plan["budget_result"]["months"] == 6
    assert plan["budget_result"]["internal_amounts"] == [9_000]  # 5,000 × 6 × 30%
    notices = plan["plan"]["notices"]
    assert any("비어 있어 과제의 1차년도 6개월로 계산했습니다" in n for n in notices)
    assert not any("그대로 옮겼습니다" in n for n in notices)


async def test_blank_cells_and_missing_estimates_stay_blank_in_the_plan(client):
    h = await staff(client)
    rid = await new_run(client, h)
    empty = (await make_plan(client, h, rid))["content"]  # 산출내역이 없다
    blank = BudgetInput().model_dump(mode="json")
    assert empty["budget"] == blank
    assert not any("산출내역" in n for n in empty["plan"]["notices"])
    assert (await client.post("/v1/budget", headers=h, json={"run_id": rid})).status_code == 201
    assert (await make_plan(client, h, rid))["content"]["budget"] == blank  # 만들기만 했다
    await write_budget(client, h, rid, {"equipment": [{"item": "센서", "quantity": "3"}]})
    part = (await make_plan(client, h, rid))["content"]
    assert part["budget"]["equipment"][0]["amount"] == ""
    assert part["budget"]["none"] == []
    assert all(ln["amount"] is None for ln in part["budget_result"]["lines"])


async def test_making_a_plan_again_never_touches_the_one_edited_by_hand(client):
    h = await staff(client)
    rid = await new_run(client, h)
    await write_budget(client, h, rid)
    first = await make_plan(client, h, rid)
    by_hand = {**first["content"]["budget"], "months": "10"}
    r = await client.put(
        f"/v1/docs/{first['id']}",
        headers=h,
        json={"base_version": 1, "content": {**first["content"], "budget": by_hand}},
    )
    assert r.status_code == 200, r.text
    second = await make_plan(client, h, rid)  # 이어 쓰기는 늘 새 문서다(종전 그대로)
    assert second["id"] != first["id"] and second["content"]["budget"]["months"] == "12"
    kept = (await client.get(f"/v1/docs/{first['id']}", headers=h)).json()["doc"]
    assert kept["content"]["budget"]["months"] == "10"


async def test_the_plan_is_made_even_when_the_estimate_cannot_be_moved(app, client, caplog):
    h = await staff(client)
    rid = await new_run(client, h)
    await write_budget(client, h, rid)
    desk = app.state.api_context.services["plans"]
    source = desk.proposal_budget
    blank = BudgetInput().model_dump(mode="json")

    class Broken:
        def budget_for_plan(self, owner, run_id):
            raise RuntimeError("지어낸 읽기 오류")

    class TooManyRows:
        def budget_for_plan(self, owner, run_id):
            return {"months": "12", "equipment": [{"item": "센서", "amount": "1"}] * 31}

    for one in (Broken(), TooManyRows()):
        desk.proposal_budget = one
        with caplog.at_level(logging.WARNING, logger="rra.plans"):
            plan = (await make_plan(client, h, rid))["content"]
        assert plan["budget"] == blank and budget_carry.FAILED in plan["plan"]["notices"]
    assert "지어낸 읽기 오류" not in caplog.text
    desk.proposal_budget = source
    assert (await make_plan(client, h, rid))["content"]["budget"]["months"] == "12"


async def test_switched_off_feature_moves_nothing_and_attaches_nothing(tmp_path):
    async with client_for(app_with(tmp_path, budget_on=False)) as c:
        rid = await to_final_reviewed(c)
        plan = (await make_plan(c, AUTH, rid))["content"]
        assert plan["budget"] == BudgetInput().model_dump(mode="json")
        assert not any("산출내역" in n for n in plan["plan"]["notices"])
        assert await planned(c, AUTH, rid) == []
        assert MARK not in section((await finalize(c, AUTH, rid))[0])


def test_the_row_limits_of_the_two_features_match():
    """산출내역에 넣을 수 있는 줄은 연구계획서에도 들어간다 — 두 설정의 줄 수 상한이 같다."""
    from tests.entrypoints.test_projects_api import ROOT

    read = lambda name: yaml.safe_load((ROOT / "config" / name).read_text("utf-8"))  # noqa: E731
    assert read("budget.yaml")["max_rows"] <= read("plans.yaml").get("max_budget_rows", 30)
