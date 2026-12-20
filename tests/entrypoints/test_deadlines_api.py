"""기한 관리 REST (ADR 0096) — 가짜 모드 앱(build_api). 실제 포트는 열지 않는다.
자료는 모두 지어낸 것이다.

오늘 = 2026-12-19 (`make_app` 의 today). 시험 과제: 착수 2026-12-01, 완료예정 2027-05-31(꼭 6개월).
손 계산: 착수보고회 12/1+30 = 12/31(12일 남음)
· 진도보고 4분기 2027-01-05, 1분기 2027-04-05(2분기 7/5 는 완료예정일 뒤)
· 차 181일(12월 31 + 1월 31 + 2월 28 + 3월 31 + 4월 30 + 5월 30) → 90일 뒤 = 2027-03-01,
  중간보고회 = 2027-03-31(생략 가능) · 최종보고회 5/31−15 = 05-16 · 연구완료보고서 5/31−5 = 05-26.
"""

from __future__ import annotations

from datetime import date, datetime

from rra.composition import build_api
from tests.entrypoints.test_projects_api import AUTH, TODAY, client_for, guest, make_settings, staff

START, DUE = "2026-12-01", "2027-05-31"
EXPECTED = [
    ("kickoff", "착수보고회", "2026-12-31", "세칙 제27조①", 12, False),
    (
        "progress_2026q4",
        "분기 진도보고 (2026년 4분기)",
        "2027-01-05",
        "수행기준 제20조①",
        17,
        False,
    ),
    ("midterm", "중간보고회", "2027-03-31", "세칙 제29조①", 102, True),
    (
        "progress_2027q1",
        "분기 진도보고 (2027년 1분기)",
        "2027-04-05",
        "수행기준 제20조①",
        107,
        False,
    ),
    ("final_briefing", "최종보고회", "2027-05-16", "세칙 제30조①", 148, False),
    ("completion_report", "연구완료보고서 제출", "2027-05-26", "세칙 제31조①", 158, False),
]
PATHS = {
    ("GET", "/v1/deadlines"),
    ("GET", "/v1/deadlines/rules"),
    ("GET", "/v1/deadlines/projects/{project_id}"),
}


def deadline_app(tmp_path, *, enabled: bool = True):
    """기한 기능을 이 시험에서 분명히 켜거나 끈다(공용 설정 복사본의 값에 기대지 않는다)."""
    settings = make_settings(tmp_path)
    (settings.config_dir / "deadlines.yaml").write_text(
        f"enabled: {'true' if enabled else 'false'}\nnotice_days_before: [14, 7, 1, 0]\n",
        encoding="utf-8",
    )
    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


async def new_project(c, headers, title="지어낸 기한 시험 과제", **dates) -> str:
    r = await c.post("/v1/projects", headers=headers, json={"title": title, **dates})
    assert r.status_code == 201, r.text
    return r.json()["project"]["id"]


def rows_of(body) -> list[tuple]:
    return [
        (d["key"], d["label"], d["date"], d["basis"], d["days_left"], d["optional"]) for d in body
    ]


def test_paths_are_get_only(tmp_path):
    app = deadline_app(tmp_path)
    found = {
        (m, route.path)
        for route in app.routes
        for m in (getattr(route, "methods", None) or set())
        if getattr(route, "include_in_schema", False) and route.path.startswith("/v1/deadlines")
    }
    assert found == PATHS


async def test_project_folder_table_and_project_response(tmp_path):
    app = deadline_app(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await new_project(c, h, started_on=START, due_on=DUE)
        body = (await c.get(f"/v1/deadlines/projects/{pid}")).json()
        assert rows_of(body["deadlines"]) == EXPECTED
        assert body["hint"] == "" and body["today"] == "2026-12-19"
        assert "생략할 수 있음" in body["deadlines"][2]["note"]
        # 중간보고회 기준일(50% 경과 시점)은 값으로 따로 — 덧붙임에 날짜 글자가 없다
        assert body["deadlines"][2]["reference"] == {"label": "50% 경과 시점", "date": "2027-03-01"}
        assert "2027-03-01" not in body["deadlines"][2]["note"]
        assert any("주말·공휴일 보정 없음" in n for n in body["notes"])
        # 과제 응답의 기한 목록·다음 기한에 합쳐진다(완료예정일 줄은 그대로)
        project = (await c.get(f"/v1/projects/{pid}")).json()["project"]
        assert [d["key"] for d in project["deadlines"]] == [e[0] for e in EXPECTED] + ["due_on"]
        assert project["deadlines"][2]["label"] == "중간보고회 (생략 가능)"
        assert project["next_deadline"] == {
            "key": "kickoff",
            "label": "착수보고회",
            "date": "2026-12-31",
            "basis": "세칙 제27조①",
            "days_left": 12,
        }
        listed = (await c.get("/v1/projects")).json()["projects"]
        assert listed[0]["next_deadline"]["key"] == "kickoff"


async def test_missing_dates_give_no_deadlines_and_a_hint(tmp_path):
    app = deadline_app(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        bare = await new_project(c, h, title="날짜 없는 과제")
        body = (await c.get(f"/v1/deadlines/projects/{bare}")).json()
        assert (
            body["deadlines"] == []
            and body["hint"] == "착수일·완료예정일을 넣으면 기한을 계산합니다."
        )
        assert (await c.get(f"/v1/projects/{bare}")).json()["project"]["deadlines"] == []
        # 착수일만 넣으면 착수보고회만
        await c.patch(f"/v1/projects/{bare}", headers=h, json={"started_on": START})
        body = (await c.get(f"/v1/deadlines/projects/{bare}")).json()
        assert [d["key"] for d in body["deadlines"]] == ["kickoff"]
        assert body["hint"].startswith("완료예정일을 넣으면")
        board = (await c.get("/v1/deadlines")).json()
        assert [u["project_title"] for u in board["undated"]] == ["날짜 없는 과제"]
        assert board["undated"][0]["hint"].startswith("완료예정일을 넣으면")


async def test_my_deadlines_are_by_date_and_only_mine(tmp_path):
    app = deadline_app(tmp_path)
    async with client_for(app) as a, client_for(app) as b, client_for(app) as admin:
        ha = await staff(a, "E2E-0001")
        hb = await staff(b, "E2E-0002")
        mine = await new_project(a, ha, title="가 과제", started_on=START, due_on=DUE)
        await new_project(a, ha, title="나 과제", started_on="2026-12-10", due_on="2027-12-09")
        theirs = await new_project(b, hb, title="남의 과제", started_on=START, due_on=DUE)
        board = (await a.get("/v1/deadlines")).json()
        assert board["today"] == "2026-12-19"
        dates = [row["date"] for row in board["deadlines"]]
        assert dates == sorted(dates)
        assert {row["project_title"] for row in board["deadlines"]} == {"가 과제", "나 과제"}
        first = board["deadlines"][0]
        assert first == {
            "project_id": mine,
            "project_title": "가 과제",
            "key": "kickoff",
            "kind": "kickoff",
            "label": "착수보고회",
            "date": "2026-12-31",
            "days_left": 12,
            "basis": "세칙 제27조①",
            "optional": False,
            "note": first["note"],
            "reference": None,
        }
        assert all(row["days_left"] >= 0 for row in board["deadlines"])  # 다가오는 기한만
        # 남의 과제는 보이지 않고, 그 과제의 기한 표는 404
        assert theirs not in {row["project_id"] for row in board["deadlines"]}
        r = await a.get(f"/v1/deadlines/projects/{theirs}")
        assert r.status_code == 404 and r.json()["detail"] == "과제를 찾을 수 없습니다."
        assert (await a.get("/v1/deadlines/projects/not-an-id")).status_code == 404
        # 관리자 토큰은 모든 과제
        everything = (await admin.get("/v1/deadlines", headers=AUTH)).json()
        assert {row["project_id"] for row in everything["deadlines"]} >= {mine, theirs}
        assert (
            await admin.get(f"/v1/deadlines/projects/{theirs}", headers=AUTH)
        ).status_code == 200


async def test_guest_sees_own_project_deadlines(tmp_path):
    app = deadline_app(tmp_path)
    async with client_for(app) as g, client_for(app) as s:
        hg = await guest(g)
        hs = await staff(s)
        pid = await new_project(g, hg, title="공용 계정 과제", started_on=START, due_on=DUE)
        await new_project(s, hs, title="사번 과제", started_on=START, due_on=DUE)
        board = (await g.get("/v1/deadlines")).json()
        assert {row["project_title"] for row in board["deadlines"]} == {"공용 계정 과제"}
        assert (
            rows_of((await g.get(f"/v1/deadlines/projects/{pid}")).json()["deadlines"]) == EXPECTED
        )
        rules = (await g.get("/v1/deadlines/rules")).json()
        assert [(x["label"], x["basis"]) for x in rules["rules"]] == [
            ("착수보고회", "세칙 제27조①"),
            ("분기 진도보고", "수행기준 제20조①"),
            ("중간보고회", "세칙 제29조①"),
            ("최종보고회", "세칙 제30조①"),
            ("연구완료보고서 제출", "세칙 제31조①"),
        ]
        assert "앞뒤" not in rules["rules"][0]["app_reading"]
        assert "30일째 날" in rules["rules"][2]["app_reading"]


async def test_login_is_required(tmp_path):
    app = deadline_app(tmp_path)
    async with client_for(app) as c:
        for url in (
            "/v1/deadlines",
            "/v1/deadlines/rules",
            "/v1/deadlines/projects/p-aaaaaaaaaaaa",
        ):
            assert (await c.get(url)).status_code == 401, url
        assert (await c.get("/healthz")).json()["features"]["deadlines"] is True


async def test_switch_off_is_404_and_drops_the_deadline_rows(tmp_path):
    app = deadline_app(tmp_path, enabled=False)
    ctx = app.state.api_context
    async with client_for(app) as c:
        h = await staff(c)
        pid = await new_project(c, h, started_on=START, due_on=DUE)
        for url in ("/v1/deadlines", "/v1/deadlines/rules", f"/v1/deadlines/projects/{pid}"):
            r = await c.get(url)
            assert r.status_code == 404, url
            assert r.headers["content-type"].startswith("application/problem+json")
        project = (await c.get(f"/v1/projects/{pid}")).json()["project"]
        assert [d["key"] for d in project["deadlines"]] == ["due_on"]  # 완료예정일만 남는다
        assert project["next_deadline"]["key"] == "due_on"
        assert (await c.get("/healthz")).json()["features"]["deadlines"] is False
    assert "deadlines" not in ctx.daily_jobs.names


async def test_daily_job_sends_each_notice_once_and_skips_finished_projects(tmp_path):
    app = deadline_app(tmp_path)
    ctx = app.state.api_context
    async with client_for(app) as c:
        h = await staff(c)
        pid = await new_project(c, h, started_on=START, due_on=DUE)
        archived = await new_project(c, h, title="보관한 과제", started_on=START, due_on=DUE)
        done = await new_project(
            c, h, title="끝난 과제", started_on="2026-01-01", due_on="2026-12-20"
        )
    owner = ctx.projects.find_project_owner(pid)
    stored = ctx.projects.get_project(owner, archived)
    ctx.projects.store.save_project(stored.model_copy(update={"archived": True}))
    # 2026-12-24 09:00: 착수보고회(12/31) 7일 전 — 끝난 과제(완료예정 12/20 지남)·보관 과제는
    # 건너뛴다
    ran = await ctx.daily_jobs.run_due(datetime(2026, 12, 24, 9, 0))
    assert ran["deadlines"].status == "ok"
    items = ctx.notifier.inbox.items(owner)
    assert [(n.kind, n.title, n.link) for n in items] == [
        ("deadline", "착수보고회 7일 전입니다 — 지어낸 기한 시험 과제", f"/projects/{pid}")
    ]
    assert done not in "".join(n.link for n in items)
    # 같은 날 다시 돌려도(--force) 두 번 가지 않는다
    again = await ctx.daily_jobs.run("deadlines", now=datetime(2026, 12, 24, 10, 0), force=True)
    assert again.ran["deadlines"].status == "ok"
    assert len(ctx.notifier.inbox.items(owner)) == 1
    # 다음 시점(하루 전)에는 다시 알린다
    await ctx.daily_jobs.run_due(datetime(2026, 12, 30, 9, 0))
    titles = [n.title for n in ctx.notifier.inbox.items(owner)]
    assert sorted(titles) == sorted(
        [
            "착수보고회 7일 전입니다 — 지어낸 기한 시험 과제",
            "착수보고회 1일 전입니다 — 지어낸 기한 시험 과제",
        ]
    )
    assert ctx.daily_jobs.status()["deadlines"].date == "2026-12-30"


async def test_daily_job_survives_a_broken_notifier(tmp_path):
    app = deadline_app(tmp_path)
    ctx = app.state.api_context
    async with client_for(app) as c:
        h = await staff(c)
        await new_project(c, h, started_on=START, due_on=DUE)
    svc = ctx.services["deadlines"]

    class Broken:
        async def notify(self, n):
            raise RuntimeError("알림 실패")

    svc.notifier = Broken()
    ran = await ctx.daily_jobs.run_due(datetime(2026, 12, 24, 9, 0))
    assert ran["deadlines"].status == "ok"  # 알림 실패가 하루 일을 실패시키지 않는다


def test_today_is_the_fixture_date():
    assert TODAY == date(2026, 12, 19)
