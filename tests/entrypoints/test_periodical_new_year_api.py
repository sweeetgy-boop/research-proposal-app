"""해를 넘기는 주간호(2026-12-28 ~ 2027-01-03) — 저장소의 설정 그대로, 1월 4일에 끝까지."""

from __future__ import annotations

from datetime import date

from rra.compose_ext import periodicals
from rra.composition import build_api
from rra.domain.rules import periodical_research as research
from tests.entrypoints.test_periodicals_api import BASE, admin, client_for, ok, waited
from tests.entrypoints.test_projects_api import make_settings

W = "weekly-20261228"
START, END = date(2026, 12, 28), date(2027, 1, 3)


async def test_the_week_over_the_new_year_from_finding_to_publishing(tmp_path, monkeypatch):
    from rra.adapters.periodicals.file_store import FilePeriodicalStore

    store = FilePeriodicalStore(tmp_path / "data" / "periodicals")
    monkeypatch.setattr(periodicals, "_store", lambda parts: store)
    settings = make_settings(tmp_path, turn_on=("periodicals",))
    app = build_api(settings, sse_poll_sec=0.01)
    app.state.api_context.services["periodicals"].today = lambda: date(2027, 1, 4)
    async with client_for(app) as c:
        h = await admin(c)
        rows = ok(await c.get(f"{BASE}/periods?kind=weekly", headers=h))["periods"]
        assert (rows[0]["start"], rows[0]["end"]) == (START.isoformat(), END.isoformat())
        body = {"kind": "weekly", "day": "2027-01-01"}  # 어느 해의 날로 골라도 같은 주다
        one = ok(await c.post(BASE, headers=h, json=body), 201)
        assert one["id"] == W and one["layout"] == "research6"
        url = f"{BASE}/{W}"

        async def ran(step: str) -> dict:
            ok(await c.post(f"{url}/ai/{step}", headers=h, json={}), 202)
            return await waited(c, h, W)

        await ran("find")
        await ran("write")
        await ran("topics")
        await ran("studies")
        for s in ok(await c.get(f"{url}/studies", headers=h))["seats"]:
            two = [x["id"] for x in s["candidates"] if x["usable"]][:2]
            assert two, s["slot"]
            ok(await c.put(f"{url}/studies", headers=h, json={"slot": s["slot"], "picks": two}))
        one = await ran("study-text")
        cover = {"topic": one["cover_work"]["topics"][0]["id"], "image": "default"}
        cover["base_version"] = one["version"]
        one = ok(await c.put(f"{url}/cover", headers=h, json=cover))
        assert ok(await c.post(f"{url}/check", headers=h))["problems"] == []
        ok(await c.post(f"{url}/fix", headers=h, json={"base_version": one["version"]}))
        page = (await c.get(f"{url}/pages", headers=h)).text
    issue = store.get(W)
    assert (issue.period.start, issue.period.end) == (START, END)
    assert (issue.status, issue.number, issue.edition) == ("fixed", 1, 1)
    assert "2026년 12월 5주" in page
    found = [i.published.value for i in issue.items if i.id in issue.picks]
    assert found and all(START <= d <= END for d in found)
    assert issue.studies and {i.published.value.year for i in issue.studies} <= {2026, 2027}
    assert not any(research.too_old(i.study, i.published, issue.period) for i in issue.studies)
