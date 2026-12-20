"""기한 관리 흐름 (ADR 0096) — 가짜 과제 목록·가짜 알림·메모리 보낸 기록.
과제·제목은 지어낸 것이다."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from types import SimpleNamespace

import pytest

from rra.adapters.fake.deadlines import MemoryDeadlineNoticeLog
from rra.application.usecases.deadlines import Deadlines
from rra.domain.models.project import Deadline, Project
from rra.domain.models.research_deadline import DeadlineSettings

TODAY = date(2027, 1, 24)  # 착수 2027-01-01 과제의 착수보고회(1/31) 7일 전


def project(pid: str, user: str = "staff-aaaaaaaaaaaa", **kw) -> Project:
    base = dict(
        id=pid,
        user=user,
        title="지어낸 시험 과제",
        started_on=date(2027, 1, 1),
        due_on=date(2027, 12, 31),
    )
    return Project(**{**base, **kw})


@dataclass
class Catalog:
    by_owner: dict[str, list] = field(default_factory=dict)
    broken_owner: str | None = None

    def owners(self) -> list[str]:
        return list(self.by_owner)

    def list_projects(self, user: str, *, adopt: bool = True) -> list:
        assert adopt is False  # 훑는 쪽은 제안서를 과제로 옮기지 않는다(읽기만)
        if user == self.broken_owner:
            raise OSError("읽지 못함")
        return list(self.by_owner.get(user, []))


@dataclass
class Notifier:
    sent: list = field(default_factory=list)
    fail_for: set[str] = field(default_factory=set)  # 이 경로(link)는 예외
    refuse_for: set[str] = field(default_factory=set)  # 이 경로는 어느 갈래로도 못 나감

    async def notify(self, n):
        if n.link in self.fail_for:
            raise RuntimeError("알림 실패")
        if n.link in self.refuse_for:
            return [SimpleNamespace(channel="inapp", status="failed", reason="store")]
        self.sent.append(n)
        return [SimpleNamespace(channel="inapp", status="sent", reason="")]


def make(catalog, notifier=None, log=None, **settings):
    return Deadlines(
        catalog,
        notifier or Notifier(),
        log or MemoryDeadlineNoticeLog(),
        DeadlineSettings(**settings),
    )


async def test_only_deadlines_at_a_notice_point_are_sent_to_the_project_owner():
    p = project("p-aaaaaaaaaaa1")
    notifier = Notifier()
    svc = make(Catalog({"staff-aaaaaaaaaaaa": [p]}), notifier)
    report = await svc.send_notices(TODAY)
    assert [(n.audience, n.user, n.kind, n.link, n.title) for n in notifier.sent] == [
        (
            "user",
            "staff-aaaaaaaaaaaa",
            "deadline",
            "/projects/p-aaaaaaaaaaa1",
            "착수보고회 7일 전입니다 — 지어낸 시험 과제",
        )
    ]
    assert (report.projects, report.sent, report.already, report.failed, report.errors) == (
        1,
        1,
        0,
        0,
        0,
    )
    # 시점이 아닌 날은 아무것도 보내지 않는다
    notifier.sent.clear()
    assert (await svc.send_notices(date(2027, 1, 25))).sent == 0 and notifier.sent == []


async def test_same_day_twice_sends_once():
    notifier = Notifier()
    log = MemoryDeadlineNoticeLog()
    catalog = Catalog({"staff-aaaaaaaaaaaa": [project("p-aaaaaaaaaaa1")]})
    first = await make(catalog, notifier, log).send_notices(TODAY)
    again = await make(catalog, notifier, log).send_notices(TODAY)  # 새로 조립해도 기록이 막는다
    assert (first.sent, again.sent, again.already) == (1, 0, 1)
    assert len(notifier.sent) == 1
    # 다음 시점(1일 전)에는 다시 알린다
    assert (await make(catalog, notifier, log).send_notices(date(2027, 1, 30))).sent == 1


async def test_finished_and_archived_projects_are_skipped():
    done = project("p-aaaaaaaaaaa2", started_on=date(2026, 1, 1), due_on=date(2026, 12, 31))
    archived = project("p-aaaaaaaaaaa3", archived=True)
    live = project("p-aaaaaaaaaaa4")
    notifier = Notifier()
    report = await make(Catalog({"u1": [done, archived, live]}), notifier).send_notices(TODAY)
    assert [n.link for n in notifier.sent] == ["/projects/p-aaaaaaaaaaa4"]
    assert report.projects == 1


async def test_one_broken_project_or_owner_does_not_stop_the_rest():
    broken = SimpleNamespace(id="p-aaaaaaaaaaa5")  # 과제가 아닌 값 — 살펴보다 오류
    good = project("p-aaaaaaaaaaa6", user="u2")
    notifier = Notifier()
    catalog = Catalog({"u0": [project("p-aaaaaaaaaaa7")], "u1": [broken, good]}, broken_owner="u0")
    report = await make(catalog, notifier).send_notices(TODAY)
    assert [n.link for n in notifier.sent] == ["/projects/p-aaaaaaaaaaa6"]
    assert report.errors == 2 and report.sent == 1


async def test_notify_failure_does_not_fail_the_job_and_is_retried_next_time():
    p1, p2, p3 = (project(f"p-aaaaaaaaaab{i}") for i in (1, 2, 3))
    notifier = Notifier(
        fail_for={"/projects/p-aaaaaaaaaab1"}, refuse_for={"/projects/p-aaaaaaaaaab2"}
    )
    log = MemoryDeadlineNoticeLog()
    svc = make(Catalog({"u": [p1, p2, p3]}), notifier, log)
    report = await svc.send_notices(TODAY)  # 예외를 밖으로 내지 않는다
    assert (report.sent, report.failed) == (1, 2)
    assert [n.link for n in notifier.sent] == ["/projects/p-aaaaaaaaaab3"]
    # 못 보낸 것은 기록하지 않았다 — 다시 돌리면 그것만 다시 보낸다
    notifier.fail_for.clear()
    notifier.refuse_for.clear()
    again = await svc.send_notices(TODAY)
    assert (again.sent, again.already) == (2, 1)


async def test_unreadable_log_still_sends():
    class BrokenLog:
        def sent(self, *a):
            raise OSError("읽지 못함")

        def record(self, *a):
            raise OSError("쓰지 못함")

    notifier = Notifier()
    report = await make(
        Catalog({"u": [project("p-aaaaaaaaaac1")]}), notifier, BrokenLog()
    ).send_notices(TODAY)
    assert report.sent == 1 and len(notifier.sent) == 1


async def test_notice_days_come_from_settings():
    notifier = Notifier()
    catalog = Catalog({"u": [project("p-aaaaaaaaaac2")]})
    assert (await make(catalog, notifier, notice_days_before=[3]).send_notices(TODAY)).sent == 0
    assert (
        await make(catalog, notifier, notice_days_before=[3]).send_notices(date(2027, 1, 28))
    ).sent == 1
    assert notifier.sent[-1].title.startswith("착수보고회 3일 전입니다")


def test_board_lists_upcoming_deadlines_of_live_projects_by_date():
    a = project(
        "p-aaaaaaaaaad1", title="가 과제", started_on=date(2027, 1, 10), due_on=date(2027, 6, 30)
    )
    b = project("p-aaaaaaaaaad2", title="나 과제")
    undated = project("p-aaaaaaaaaad3", title="날짜 없는 과제", started_on=None, due_on=None)
    archived = project("p-aaaaaaaaaad4", archived=True)
    svc = make(Catalog({"u": [a, b, undated, archived], "other": [project("p-aaaaaaaaaad5")]}))
    board = svc.board(["u"], TODAY)
    rows = [(row.project.id, row.deadline.key, row.days_left) for row in board.rows]
    assert rows[:3] == [
        ("p-aaaaaaaaaad2", "kickoff", 7),  # 2027-01-31
        ("p-aaaaaaaaaad1", "kickoff", 16),  # 2027-02-09
        ("p-aaaaaaaaaad1", "progress_2027q1", 71),  # 2027-04-05 (같은 날은 과제 id 순)
    ]
    assert [row.deadline.date for row in board.rows] == sorted(
        row.deadline.date for row in board.rows
    )
    assert {row.project.id for row in board.rows} == {
        "p-aaaaaaaaaad1",
        "p-aaaaaaaaaad2",
    }  # 남의 과제·보관 과제 없음
    assert [p.id for p in board.undated] == ["p-aaaaaaaaaad3"]
    assert board.truncated is False
    assert (
        len(svc.board(["u"], TODAY, limit=2).rows) == 2
        and svc.board(["u"], TODAY, limit=2).truncated
    )


def test_source_converts_to_project_deadlines_and_table_has_hint():
    svc = make(Catalog())
    out = svc.source(
        project("p-aaaaaaaaaae1", started_on=date(2027, 1, 1), due_on=date(2027, 6, 30)), TODAY
    )
    assert all(isinstance(d, Deadline) for d in out)
    assert "중간보고회 (생략 가능)" in [d.label for d in out]
    assert svc.table(project("p-aaaaaaaaaae2", started_on=None)).hint.startswith("착수일을 넣으면")
    assert svc.table(project("p-aaaaaaaaaae3")).hint == ""


@pytest.mark.parametrize(
    "damage",
    [b'{"user":"\xff\xfe","project":"p-aaaaaaaaaaa1"}\n', b'{"user":"staff-aaaa'],
    ids=["utf8", "truncated"],
)
async def test_damaged_log_file_still_sends_once_per_day_across_forced_reruns(tmp_path, damage):
    """보낸 기록 파일이 깨져 있어도(UTF-8 이 아닌 바이트·잘린 줄) 같은 날 여러 번 돌리면
    알림은 한 번."""
    from rra.adapters.deadlines import FileDeadlineNoticeLog

    sent_dir = tmp_path / "sent"
    sent_dir.mkdir()
    (sent_dir / f"{TODAY.isoformat()}.jsonl").write_bytes(damage)
    notifier = Notifier()
    catalog = Catalog({"staff-aaaaaaaaaaaa": [project("p-aaaaaaaaaaa1")]})
    reports = [
        await make(catalog, notifier, FileDeadlineNoticeLog(tmp_path)).send_notices(TODAY)
        for _ in range(3)  # 하루 일 + --force 두 번
    ]
    assert len(notifier.sent) == 1
    assert [(r.sent, r.already) for r in reports] == [(1, 0), (0, 1), (0, 1)]
