"""정기 보고서 보관함·예약 기록의 계약 — 파일과 메모리가 같은 시험을 지난다 (ADR 0147)."""

from __future__ import annotations

import json
import os
import stat

import pytest

from rra.adapters.periodicals.file_store import (
    FilePeriodicalSchedule,
    FilePeriodicalStore,
    active_issues,
)
from rra.adapters.periodicals.memory_store import MemoryPeriodicalSchedule, MemoryPeriodicalStore
from rra.application.ports.periodical_schedule import PeriodicalSchedulePort
from rra.application.ports.periodical_store import (
    PeriodicalConflict,
    PeriodicalNotFound,
    PeriodicalReadOnly,
    PeriodicalStorePort,
    PeriodicalUnreadable,
)
from rra.domain.models.periodical import FORMAT, NotAName, PeriodicalJob, ScheduledTry
from rra.domain.models.periodical_content import Lowered
from tests import periodical_full_month as full
from tests import periodical_models_92754e6f as old
from tests.periodicals import issue, news

W1, W2 = "weekly-20270104", "weekly-20270111"


def week(day: int = 5, **update):
    from datetime import date

    return issue(day=date(2027, 1, day), **update)


@pytest.fixture(params=["file", "memory"])
def store(request, tmp_path):
    found = FilePeriodicalStore(tmp_path / "p") if request.param == "file" else (
        MemoryPeriodicalStore()
    )  # fmt: skip
    assert isinstance(found, PeriodicalStorePort)
    return found


def fixed(store, i, pdf=b"%PDF 1"):
    number = store.reserve_number(i.id, i.kind)
    return store.fix(i.model_copy(update={"number": number}), pdf, base_version=i.version)


def test_one_issue_per_period(store):
    first, new = store.create(week(created_by="a"))
    again, twice = store.create(week(created_by="b"))
    assert new and not twice and again == first and store.ids() == [W1]
    for bad in ("weekly-20270118", "../x"):
        with pytest.raises(PeriodicalNotFound):
            store.get(bad)


def test_a_save_on_an_old_version_is_refused(store):
    i, _ = store.create(week())
    saved = store.save(i.model_copy(update={"items": [news(1)]}), base_version=1)
    assert saved.version == 2 and store.get(W1) == saved
    with pytest.raises(PeriodicalConflict):
        store.save(i, base_version=1)
    assert store.get(W1) == saved


def test_numbers_follow_each_other_and_stay_with_their_issue(store):
    a, b = store.create(week())[0], store.create(week(12))[0]
    assert store.reserve_number(b.id, "weekly") == 1  # 먼저 확정한 쪽이 1호
    assert store.reserve_number(a.id, "weekly") == 2
    assert store.reserve_number(b.id, "weekly") == 1
    monthly = store.create(issue("monthly"))[0]
    assert store.reserve_number(monthly.id, "monthly") == 1


def test_editions_remain_as_they_were_fixed(store):
    done = fixed(store, store.create(week())[0])
    assert (done.status, done.published, done.number) == ("fixed", 1, 1)
    again = store.save(
        done.model_copy(update={"status": "draft", "edition": 2, "items": [news(1)]}),
        base_version=done.version,
    )
    assert store.edition(W1, 1).items == [] and store.pdf(W1, 1) == b"%PDF 1"
    with pytest.raises(PeriodicalNotFound):
        store.edition(W1, 2)
    second = fixed(store, again, b"%PDF 2")
    assert (second.number, second.published) == (1, 2)
    assert (store.pdf(W1, 1), store.pdf(W1, 2)) == (b"%PDF 1", b"%PDF 2")


def test_fixing_needs_the_reserved_number_and_the_next_edition(store):
    i, _ = store.create(week())
    with pytest.raises(PeriodicalConflict):
        store.fix(i.model_copy(update={"number": 7}), b"x", base_version=1)
    number = store.reserve_number(W1, "weekly")
    with pytest.raises(PeriodicalConflict):
        store.fix(i.model_copy(update={"number": number, "edition": 2}), b"x", base_version=1)
    assert store.get(W1).published == 0


def test_pictures_and_jobs(store):
    store.create(week())
    sha = store.put_image(W1, b"picture")
    assert store.put_image(W1, b"picture") == sha and store.image(W1, sha) == b"picture"
    for bad in ("0" * 64, "../../x"):
        with pytest.raises(PeriodicalNotFound):
            store.image(W1, bad)
    assert store.job(W1) is None
    store.save_job(W1, PeriodicalJob(id="j", kind="find"))
    assert store.job(W1).kind == "find"


def test_one_worker_per_issue(store):
    store.create(week())
    claim = store.claim(W1)
    assert claim and store.alive(W1) and store.claim(W1) is None
    assert not store.alive(W2)
    claim.release()
    claim.release()
    assert not store.alive(W1) and store.claim(W1)


@pytest.fixture(params=["file", "memory"])
def schedule(request, tmp_path):
    found = (
        FilePeriodicalSchedule(tmp_path / "p")
        if request.param == "file"
        else MemoryPeriodicalSchedule()
    )
    assert isinstance(found, PeriodicalSchedulePort)
    return found


def test_a_turn_is_tried_once(schedule):
    assert schedule.tries() == []
    assert schedule.begin(ScheduledTry(issue=W1, at="1"))
    assert not schedule.begin(ScheduledTry(issue=W1, at="2"))
    schedule.finish(ScheduledTry(issue=W1, at="1", result="failed"))
    assert not schedule.begin(ScheduledTry(issue=W1, at="3"))
    assert [(t.issue, t.result) for t in schedule.tries()] == [(W1, "failed")]


def test_why_a_turn_failed_is_kept_beside_the_record(schedule):
    assert schedule.whys() == {}
    schedule.explain(W1, "time")
    schedule.explain(W1, "ai")
    assert schedule.whys() == {W1: "ai"} and schedule.tries() == []


def test_the_reasons_live_in_their_own_file(tmp_path):
    """앞 버전은 차례의 기록에서 모르는 칸을 거절한다 — 기록 파일의 꼴을 바꾸지 않는다."""
    book = FilePeriodicalSchedule(tmp_path)
    book.begin(ScheduledTry(issue=W1, at="1"))
    book.finish(ScheduledTry(issue=W1, at="1", result="failed"))
    before = (tmp_path / "schedule.json").read_bytes()
    book.explain(W1, "time")
    assert (tmp_path / "schedule.json").read_bytes() == before
    row = json.loads(before)["tries"][W1]
    assert set(row) == {"issue", "at", "result", "cost_usd", "told", "notices"}
    for broken in ("{", "null", '{"whys": 3}'):
        (tmp_path / "schedule_whys.json").write_text(broken, encoding="utf-8")
        assert book.whys() == {} and len(book.tries()) == 1


def test_watchers_turn_on_and_off(schedule):
    schedule.watch("b", True)
    schedule.watch("a", True)
    schedule.watch("a", True)
    assert schedule.watchers() == ["a", "b"]
    schedule.watch("a", False)
    schedule.watch("zz", False)
    assert schedule.watchers() == ["b"]


def test_the_day_the_admin_was_told_is_kept(schedule):
    assert schedule.warned_on() == ""
    schedule.warned("2027-02-01")
    assert schedule.warned_on() == "2027-02-01"


@pytest.mark.parametrize("broken", ["{", "null"])
def test_a_broken_mark_counts_as_not_told(tmp_path, broken):
    book = FilePeriodicalSchedule(tmp_path)
    for name in ("schedule_warned.json", "schedule.json", "watchers.json"):
        (tmp_path / name).write_text(broken, encoding="utf-8")
    assert book.warned_on() == ""
    book.warned("2027-02-01")
    assert book.warned_on() == "2027-02-01"
    for read in (book.tries, book.watchers):
        with pytest.raises(PeriodicalUnreadable):
            read()


# ── 파일만의 약속 ────────────────────────────────────────
@pytest.fixture
def files(tmp_path):
    return FilePeriodicalStore(tmp_path / "p")


def test_only_the_owner_can_read_the_files(files):
    fixed(files, files.create(week())[0])
    files.put_image(W1, b"x")
    files.save_job(W1, PeriodicalJob(id="j", kind="find"))
    FilePeriodicalSchedule(files.root).watch("a", True)
    for path in (files.root, *files.root.rglob("*")):
        mode = stat.S_IMODE(path.stat().st_mode)
        assert mode == (0o700 if path.is_dir() else 0o600), path.name


def test_a_broken_issue_is_never_overwritten(files):
    files.create(week())
    path = files.root / W1 / "issue.json"
    path.write_text("{", encoding="utf-8")
    for act in (
        lambda: files.get(W1),
        lambda: files.create(week()),
        lambda: files.save(week(), base_version=1),
    ):
        with pytest.raises(PeriodicalUnreadable):
            act()
    assert path.read_text() == "{" and files.ids() == [W1]


def test_a_newer_shape_can_be_read_but_not_saved(files):
    files.create(week(items=[news(1)]))
    path = files.root / W1 / "issue.json"
    data = json.loads(path.read_text())
    data |= {"format": FORMAT + 1, "later": 1}
    data["items"][0]["later"] = {"x": 1}
    path.write_text(json.dumps(data), encoding="utf-8")
    seen = files.get(W1)
    assert seen.items[0].id == "n1"
    with pytest.raises(PeriodicalReadOnly):
        files.save(seen, base_version=1)
    assert json.loads(path.read_text()) == data


def test_every_save_writes_todays_shape(store):
    """옛 판의 호를 고쳐 저장하면 새 칸이 들어가므로 판 번호도 지금 것이어야 한다."""
    i, _ = store.create(week().model_copy(update={"format": 1}))
    assert i.format == FORMAT
    i = store.save(i.model_copy(update={"format": 1}), base_version=i.version)
    assert (i.format, store.get(i.id).format) == (FORMAT, FORMAT)
    assert fixed(store, i.model_copy(update={"format": 1})).format == FORMAT


def test_the_version_before_cannot_open_our_month(files):
    full_month = full.issue()
    page = full_month.content.model_copy(deep=True)
    page.insights_checked, page.deep.about = True, "가상 주제"
    page.flow.weeks[0].lines[0].happened = True
    down = Lowered(id="l1", slot="insights", sentence=page.insights[0])
    words = [
        NotAName(
            key="a" * 16,
            word="가상말",
            near="가상말 대표",
            slot="insights",
            by="staff:x",
            at="2031",
        )
    ]
    full_month = full_month.model_copy(
        update={"content": page, "lowered": [down], "not_names": words}
    )
    files.create(full_month)
    data = json.loads((files.root / full_month.id / "issue.json").read_text())
    with pytest.raises(ValueError):  # 옛 코드의 달은 목요일로 묶은 주다
        old.old_read(data)
    data["period"] = {"kind": "monthly", "start": "2030-12-30", "end": "2031-02-02"}
    seen, may_save = old.old_read(data)  # 나머지 칸은 아는 것만 읽고 저장은 막는다
    assert not may_save
    assert (seen.id, len(seen.items)) == (full_month.id, len(full_month.items))
    assert [h.title.text for h in seen.content.highlights] == [
        h.title.text for h in full_month.content.highlights
    ]
    assert len(seen.content.deep.diagrams) == len(full_month.content.deep.diagrams)
    # 판 번호가 옛것이면 옛 코드는 통째로 열지 못한다
    with pytest.raises(ValueError):
        old.old_read(data | {"format": 1})


def test_an_older_app_only_reads_an_issue_with_field_pages(files):
    """분야마다 한 쪽인 호 (ADR 0149) — 되돌린 앱은 읽기만 하고 파일을 고치지 않는다."""
    from tests.periodical_sample import field_sheet

    made = field_sheet().content
    one = week(layout="fields6", items=[news(1), news(2)], picks=["n1"], content=made)
    rows = made.model_copy(update={"field_pages": []})
    files.create(one.model_copy(update={"shelves": {"": rows}}))
    data = json.loads((files.root / W1 / "issue.json").read_text())
    seen, may_save = old.old_read(data)
    assert not may_save and seen.id == W1 and [i.id for i in seen.items] == ["n1", "n2"]
    assert len(seen.content.highlights) == len(made.highlights)
    with pytest.raises(ValueError):  # 판 번호를 올리지 않았다면 통째로 열지 못한다
        old.old_read(data | {"format": 1})


def test_an_unknown_part_in_todays_shape_is_a_broken_file(files):
    files.create(week())
    path = files.root / W1 / "issue.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"later": 1}))
    with pytest.raises(PeriodicalUnreadable) as told:
        files.get(W1)
    assert "later" not in str(told.value) and str(files.root) not in str(told.value)


def test_a_disk_error_leaves_no_path_behind(files):
    """화면의 글에도, 로그가 따라가는 원인에도 폴더 이름이 없다."""
    files.create(week())
    path = files.root / W1 / "issue.json"
    path.unlink()
    path.mkdir()
    with pytest.raises(PeriodicalUnreadable) as told:
        files.get(W1)
    assert told.value.__cause__ is None and told.value.__suppress_context__
    assert str(files.root) not in str(told.value)


def test_numbers_are_not_given_twice_when_the_ledger_is_lost(files):
    fixed(files, files.create(week())[0])
    files.create(week(12))
    ledger = files.root / "numbers.json"
    ledger.unlink()
    assert files.reserve_number(W2, "weekly") == 2
    ledger.unlink()
    (files.root / W1 / "issue.json").write_text("{")
    with pytest.raises(PeriodicalUnreadable):  # 1호가 누구 것인지 알 수 없다
        files.reserve_number(W2, "weekly")
    ledger.write_text("[")
    with pytest.raises(PeriodicalUnreadable):
        files.reserve_number(W2, "weekly")


def test_dying_while_fixing_leaves_it_unfixed(files, monkeypatch):
    i = files.create(week())[0]
    write = files._write

    def dies(path, data):
        if path.name == "issue.json":
            raise PeriodicalUnreadable("꺼짐")
        write(path, data)

    monkeypatch.setattr(files, "_write", dies)
    with pytest.raises(PeriodicalUnreadable):
        fixed(files, i)
    monkeypatch.undo()
    assert files.get(W1).status == "draft"
    with pytest.raises(PeriodicalNotFound):
        files.pdf(W1, 1)
    assert fixed(files, files.get(W1), b"%PDF again").number == 1
    assert files.pdf(W1, 1) == b"%PDF again"


def test_links_are_not_followed(files, tmp_path):
    files.create(week())
    secret = tmp_path / "secret"
    secret.write_text("{}")
    path = files.root / W1 / "issue.json"
    path.unlink()
    os.symlink(secret, path)
    with pytest.raises(PeriodicalUnreadable):
        files.get(W1)


def test_running_issues_are_counted_for_the_deploy(files):
    assert active_issues(files.root) == []
    files.create(week())
    claim = files.claim(W1)
    assert active_issues(files.root) == [W1]
    claim.release()
    assert active_issues(files.root) == []


def test_only_an_empty_issue_can_be_thrown_away(store):
    i, _ = store.create(week())
    store.save_job(W1, PeriodicalJob(id="j", kind="find"))
    with pytest.raises(PeriodicalConflict):
        store.discard(W1, base_version=7)
    store.discard(W1, base_version=1)
    assert store.ids() == [] and store.job(W1) is None
    with pytest.raises(PeriodicalNotFound):
        store.discard(W1, base_version=1)
    again, new = store.create(week())  # 사람이 다시 만들 수 있다
    assert new and again.version == 1
    store.save(i.model_copy(update={"items": [news(1)]}), base_version=1)
    with pytest.raises(PeriodicalConflict):
        store.discard(W1, base_version=2)
    b, _ = store.create(week(12))
    store.put_image(W2, b"picture")
    with pytest.raises(PeriodicalConflict):
        store.discard(W2, base_version=b.version)
    assert set(store.ids()) == {W1, W2}


def test_one_scheduled_run_at_a_time(schedule):
    assert not schedule.held()
    claim = schedule.hold()
    assert claim and schedule.held() and schedule.hold() is None
    assert schedule.begin(ScheduledTry(issue=W1, at="1"))  # 잠근 채로 적는다
    claim.release()
    assert not schedule.held()


def test_a_scheduled_run_counts_as_work_between_its_steps(tmp_path):
    root = tmp_path / "p"
    claim = FilePeriodicalSchedule(root).hold()
    assert active_issues(root) == ["schedule"]
    claim.release()
    assert active_issues(root) == []


def test_a_draft_is_kept_aside_before_it_is_replaced(store):
    first, _ = store.create(week(lead="n1"))
    store.keep_draft(W1, base_version=first.version)
    second = store.save(first.model_copy(update={"lead": "n2"}), base_version=first.version)
    assert store.draft(W1, first.version) == first and store.get(W1) == second
    with pytest.raises(PeriodicalConflict):
        store.keep_draft(W1, base_version=first.version)
    with pytest.raises(PeriodicalNotFound):
        store.draft(W1, second.version)
    assert store.ids() == [W1]


def test_the_work_beside_an_issue_is_kept_apart(store):
    from rra.domain.models.periodical_studies import Seat, StudyWork

    with pytest.raises(PeriodicalNotFound):
        store.work(W1)
    i, _ = store.create(week())
    assert store.work(W1) == StudyWork()
    work = StudyWork(next_candidate=3, seats=[Seat(slot="lead.research", found=2)])
    store.save_work(W1, work)
    assert store.work(W1) == work and store.get(W1) == i  # 호는 그대로다


def test_a_job_the_older_app_does_not_know_never_hides_the_issue(store, tmp_path):
    store.create(week())
    store.save_job(W1, PeriodicalJob(id="a" * 16, kind="find", status="done"))
    store.save_job(W1, PeriodicalJob(id="b" * 16, kind="studies", status="done"))
    assert store.job(W1).kind == "studies"
    kept = tmp_path / "p" / W1 / "job.json"
    if kept.exists():  # 앞 버전의 앱은 이 파일만 읽는다
        assert json.loads(kept.read_text("utf-8"))["kind"] == "find"
    store.save_job(W1, PeriodicalJob(id="c" * 16, kind="write", status="done"))
    assert store.job(W1).kind == "write"
