"""정기 보고서의 예약 REST 와 `rra periodicals run-due` (ADR 0147) — 가짜 모드."""

from __future__ import annotations

import asyncio
import re
from datetime import date

import pytest

from rra.adapters.periodicals.file_store import FilePeriodicalSchedule
from rra.composition import build_auth_store, build_scheduled_drafts
from rra.domain.models.periodical import ScheduledTry
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules.auth_policy import run_user, staff_principal
from rra.entrypoints import cli, cli_periodicals
from tests.entrypoints.test_api import AUTH
from tests.entrypoints.test_periodicals_api import app_with
from tests.entrypoints.test_projects_api import client_for, guest, make_app, make_settings, staff
from tests.periodicals import desk, settings

BASE = "/v1/periodicals"


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path, turn_on=("periodicals", "periodicals.monthly"))


def ok(r, status=200) -> dict:
    assert r.status_code == status, r.text
    return r.json()


async def test_staff_cannot_ask_for_notices_while_it_is_off(app):
    async with client_for(app) as c:
        h = await staff(c)
        assert ok(await c.get(f"{BASE}/about")) == {"can_make": False}
        refused = await c.put(f"{BASE}/notify", headers=h, json={"on": True})
        assert refused.status_code == 403 and "관리자에게만" in refused.text


async def test_staff_turns_only_their_own_notice_on_and_off(tmp_path):
    app = app_with(tmp_path, ("staff_notices: false", "staff_notices: true"))
    async with client_for(app) as c:
        h = await staff(c)
        assert ok(await c.get(f"{BASE}/about", headers=h))["notify"] is False
        assert ok(await c.put(f"{BASE}/notify", headers=h, json={"on": True})) == {"on": True}
        assert ok(await c.get(f"{BASE}/about", headers=h))["notify"] is True
        assert (await c.get(f"{BASE}/schedule", headers=h)).status_code == 403
        board = app.state.api_context.services["periodical_schedule"]
        assert len(board.book.watchers()) == 1
        for extra in ({"on": True, "owner": "staff-other"}, {}):
            bad = await c.put(f"{BASE}/notify", headers=h, json=extra)
            assert bad.status_code == 422
        # 관리자 토큰에는 받을 사람이 없다. 남이 받는지도 보이지 않는다
        assert (await c.put(f"{BASE}/notify", headers=AUTH, json={"on": True})).status_code == 403
        admin = await c.get(f"{BASE}/schedule", headers=AUTH)
        assert set(ok(admin)) == {"kinds"} and "staff-" not in admin.text
        assert "notify" not in ok(await c.get(f"{BASE}/about", headers=AUTH))
        assert ok(await c.put(f"{BASE}/notify", headers=h, json={"on": False})) == {"on": False}
        assert board.book.watchers() == []


async def test_guests_see_neither(app):
    async with client_for(app) as c:
        assert (await c.get(f"{BASE}/schedule")).status_code == 401
        h = await guest(c)
        assert (await c.get(f"{BASE}/schedule", headers=h)).status_code == 403
        assert (await c.put(f"{BASE}/notify", headers=h, json={"on": True})).status_code == 403
        assert "notify" not in ok(await c.get(f"{BASE}/about", headers=h))


async def test_the_schedule_shows_the_last_result_in_words(app):
    board = app.state.api_context.services["periodical_schedule"]
    board.book.begin(ScheduledTry(issue="weekly-20270104", at="2027-01-10T20:30:00+00:00"))
    board.book.finish(ScheduledTry(issue="weekly-20270104", result="cost_cap", cost_usd=1.0))
    async with client_for(app) as c:
        week, month = ok(await c.get(f"{BASE}/schedule", headers=AUTH))["kinds"]
    assert (week["enabled"], week["next_at"]) == (False, None)  # 설정의 예약은 꺼져 있다
    assert week["last"]["result"] == "cost_cap" and "비용" in week["last"]["result_label"]
    assert week["last"]["label"] and month["last"] is None


async def test_a_draft_made_by_the_schedule_is_marked_until_it_is_published(app):
    desk = app.state.api_context.services["periodicals"]
    issue, _ = desk.open(flow.SCHEDULE_OWNER, "weekly", date(2026, 11, 30))
    async with client_for(app) as c:
        h = AUTH
        mine = ok(await c.post(BASE, headers=h, json={"kind": "weekly", "day": "2026-12-07"}), 201)
        assert mine["scheduled"] is False
        assert ok(await c.get(f"{BASE}/{issue.id}", headers=h))["scheduled"] is True
        r = await c.get(BASE, headers=h)
        marks = {row["id"]: row["scheduled"] for row in ok(r)["issues"]}
        assert marks == {issue.id: True, mine["id"]: False} and flow.SCHEDULE_OWNER not in {
            v for row in r.json()["issues"] for v in row.values()
        }
    assert not flow.scheduled(issue.model_copy(update={"published": 1}))


async def test_switched_off_the_addresses_are_gone(tmp_path):
    app = make_app(tmp_path, turn_off=("periodicals",))
    async with client_for(app) as c:
        assert (await c.get(f"{BASE}/schedule", headers=AUTH)).status_code == 404
        put = await c.put(f"{BASE}/notify", headers=AUTH, json={"on": True})
        assert put.status_code == 404


# ── 명령 ───────────────────────────────────────────────
def switched_on(tmp_path):
    made = make_settings(tmp_path, turn_on=("periodicals",))
    path = tmp_path / "config" / "periodicals.yaml"
    text = path.read_text(encoding="utf-8")
    text, n = re.subn(r"(?m)^(  weekly: \{enabled:) false", r"\1 true", text)
    assert n == 1
    text = re.sub(r"(?m)^  starts_on: \S+", "  starts_on: 2020-01-01", text)
    # 가짜 자료원 하나는 늘 연결되지 않는다 — 다시 묻기 전에 기다리지 않게
    path.write_text(re.sub(r"(?m)^  retry_minutes: \d+", "  retry_minutes: 0", text), "utf-8")
    return made


def test_run_due_does_nothing_while_switched_off(tmp_path, monkeypatch, capsys):
    made = make_settings(tmp_path).model_copy(update={"fake_llm": False})
    monkeypatch.setattr("rra.composition.load_settings", lambda: made)
    assert cli.main(["periodicals", "run-due"]) == cli.EXIT_OK
    assert "꺼져 있습니다" in capsys.readouterr().out
    assert not (tmp_path / "data" / "periodicals").exists()


def test_run_due_prints_the_issue_and_the_result_only(tmp_path, monkeypatch, capsys):
    made = switched_on(tmp_path)
    monkeypatch.setattr("rra.composition.load_settings", lambda: made)
    assert cli.main(["periodicals", "run-due"]) == cli.EXIT_OK
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    assert re.fullmatch(r"\[periodicals run-due\] weekly-\d{8}: 초안을 만들었습니다", lines[0])


def test_run_due_starts_over_after_a_deploy(tmp_path, monkeypatch, capsys):
    """기다리는 사이에 배포가 끝났으면 옛 코드로 만들지 않는다."""

    class Waited:
        async def wait(self):
            return True

        async def run(self):
            raise AssertionError("다시 띄워야 한다")

    class Restarted(Exception):
        pass

    def restart():
        raise Restarted

    monkeypatch.setattr("rra.composition.load_settings", lambda: None)
    monkeypatch.setattr("rra.composition.build_scheduled_drafts", lambda settings: Waited())
    monkeypatch.setattr(cli_periodicals, "restart", restart)
    with pytest.raises(Restarted):
        cli.main(["periodicals", "run-due"])


def test_a_turn_already_tried_is_not_repeated_by_the_command(tmp_path, monkeypatch, capsys):
    made = switched_on(tmp_path)
    book = FilePeriodicalSchedule(tmp_path / "data" / "periodicals")
    monkeypatch.setattr("rra.composition.load_settings", lambda: made)
    monkeypatch.setattr("rra.compose_ext._periodical_schedule.schedule_book", lambda settings: book)
    cli.main(["periodicals", "run-due"])
    capsys.readouterr()
    assert cli.main(["periodicals", "run-due"]) == cli.EXIT_OK
    assert "차례가 없습니다" in capsys.readouterr().out
    assert len(book.tries()) == 1


def test_a_second_run_says_one_is_already_going(tmp_path, monkeypatch, capsys):
    made = switched_on(tmp_path)
    book = FilePeriodicalSchedule(tmp_path / "data" / "periodicals")
    monkeypatch.setattr("rra.composition.load_settings", lambda: made)
    monkeypatch.setattr("rra.compose_ext._periodical_schedule.schedule_book", lambda settings: book)
    monkeypatch.setattr("rra.application.services.scheduled_drafts.GRABS", 1)
    claim = book.hold()
    assert cli.main(["periodicals", "run-due"]) == cli.EXIT_OK
    claim.release()
    assert "이미 도는 중" in capsys.readouterr().out and book.tries() == []


def test_a_broken_record_fails_the_command_without_a_trace(tmp_path, monkeypatch, capsys):
    made = switched_on(tmp_path)
    folder = tmp_path / "data" / "periodicals"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "schedule.json").write_text("{", encoding="utf-8")
    book = FilePeriodicalSchedule(folder)
    monkeypatch.setattr("rra.composition.load_settings", lambda: made)
    monkeypatch.setattr("rra.compose_ext._periodical_schedule.schedule_book", lambda settings: book)
    assert cli.main(["periodicals", "run-due"]) == 1
    assert "예약 기록을 읽거나 쓰지 못해" in capsys.readouterr().out
    assert (folder / "schedule.json").read_text("utf-8") == "{" and book.warned_on()


@pytest.mark.parametrize("removed", [True, False])
def test_the_command_checks_receivers_against_the_real_staff_list(tmp_path, monkeypatch, removed):
    """진짜 조립 — 등록 확인이 사번 목록에 이어져 있는가."""
    made = switched_on(tmp_path).model_copy(update={"fake_llm": False})
    auth = build_auth_store(made)
    auth.add_staff("T-9999-0001")
    owner = run_user(staff_principal(auth.verify_staff("T-9999-0001")))
    if removed:
        auth.remove_staff("T-9999-0001")
    sent = []

    class Notes:
        async def notify(self, note):
            sent.append(note.user)
            return []

    monkeypatch.setattr("rra.composition.build_notifier", lambda settings: Notes())
    cfg = settings()
    cfg = settings(schedule=cfg.schedule.model_copy(update={"staff_notices": True}))
    watched = desk(settings=cfg)
    monkeypatch.setattr("rra.compose_ext.periodicals.build", lambda parts: watched)
    drafts = build_scheduled_drafts(made)
    drafts.book.watch(owner, True)
    asyncio.run(drafts._tell(ScheduledTry(issue="weekly-20270125", result="made")))
    assert sent == ([None] if removed else [owner])
