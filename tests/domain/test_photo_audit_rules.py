"""주간 사진 점검 규칙 (ADR 0144) — 사진 하나의 판정, 때, 문구."""

from datetime import date, datetime

import pytest
from pydantic import ValidationError

from rra.domain.models.notification import MAX_TITLE
from rra.domain.rules import photo_audit as rules
from rra.domain.rules.backup_archive import PhotoRecord
from rra.domain.rules.photo_audit import UNREADABLE, PhotoAuditSettings, PhotoAuditState, Side

GOOD, BAD = PhotoRecord(6, "a" * 64), PhotoRecord(6, "b" * 64)
OK, NONE = Side(GOOD, GOOD, True), Side()
HURT, LOST = Side(BAD, GOOD, True), Side(None, GOOD, True)
NO_CARD, TORN_CARD = Side(GOOD), Side(GOOD, None, True)
CASES = {  # 원본, 백업, 목록에 있음 → 판정
    "same": (OK, OK, True, "ok"),
    "new_photo_before_its_first_backup": (OK, NONE, False, "ok"),
    "proposal_was_deleted": (NONE, OK, True, "ok"),
    "deleted_from_both": (NONE, NONE, False, "ok"),
    "source_changed": (HURT, OK, True, "source"),
    "source_unreadable": (Side(UNREADABLE, GOOD, True), OK, True, "source"),
    "source_lost_beside_its_record": (LOST, OK, True, "source"),
    "source_record_broken": (TORN_CARD, OK, True, "source"),
    "source_record_lost": (NO_CARD, OK, True, "source"),
    "source_changed_never_backed_up": (HURT, NONE, False, "source"),
    "backup_changed": (OK, HURT, True, "backup"),
    "backup_changed_after_delete": (NONE, HURT, True, "backup"),
    "backup_record_broken": (OK, TORN_CARD, True, "backup"),
    "backup_record_not_copied_yet": (OK, NO_CARD, True, "ok"),
    "backup_changed_no_record_of_its_own": (OK, Side(BAD), True, "backup"),
    "both_changed": (HURT, HURT, True, "both"),
    "source_changed_backup_gone": (HURT, NONE, True, "both"),
    "backup_gone": (OK, NONE, True, "missing"),
    "backup_gone_after_delete": (NONE, NONE, True, "missing"),
    "no_record_anywhere": (NO_CARD, NO_CARD, True, "no_record"),
    "records_broken_on_both": (TORN_CARD, TORN_CARD, True, "no_record"),
}


@pytest.mark.parametrize("case", CASES)
def test_which_side_is_damaged(case):
    source, backup, listed, verdict = CASES[case]
    assert rules.judge(source, backup, listed=listed) == verdict


@pytest.mark.parametrize(
    "source, backup, verdict",
    [
        (NONE, OK, "lost"),
        (NONE, NONE, "both"),
        (NONE, HURT, "both"),
        (NONE, TORN_CARD, "both"),
        (OK, OK, "ok"),
        (LOST, OK, "source"),
    ],
)
def test_source_of_a_living_proposal_must_exist(source, backup, verdict):
    assert rules.judge(source, backup, listed=False, used=True) == verdict


@pytest.mark.parametrize(
    "source, used, verdict",
    [
        (OK, True, "ok"),
        (HURT, True, "source"),
        (LOST, True, "source"),
        (TORN_CARD, True, "no_record"),
        (NONE, True, "lost"),
        (NONE, False, "ok"),
    ],
)
def test_without_the_backup_side_only_the_source_is_judged(source, used, verdict):
    assert rules.judge(source, NONE, listed=False, used=used, backed_up=False) == verdict


def test_status_line_hides_old_backup_findings_when_the_backup_is_not_looked_at():
    found = {"source": 1, "backup": 2, "missing": 3, "no_store": 1, "lists": 1}
    state = PhotoAuditState(done_at=datetime(2027, 1, 3, 5), photos=5, found=found)
    assert "백업" in rules.status_text(state)
    line = rules.status_text(state, backed_up=False)
    assert "백업" not in line and "원본의 사진이나 기록이 상한 것 1장" in line


def test_without_automatic_backup_an_empty_store_is_not_a_loss():
    state = PhotoAuditState(photos=3, stored=3)
    sizes = {"photos": 3, "stored": 0, "has_source": False, "broken_lists": 0}
    assert rules.whole_loss(state, **sizes) == {"no_source": 1, "no_store": 1}
    assert rules.whole_loss(state, **sizes, backed_up=False) == {"no_source": 1}


def test_whole_loss():
    def loss(photos=3, stored=3, has_source=True, broken_lists=0):
        return rules.whole_loss(
            PhotoAuditState(),
            photos=photos,
            stored=stored,
            has_source=has_source,
            broken_lists=broken_lists,
        )

    nothing_yet = {"photos": 0, "stored": 0, "has_source": False}
    assert loss() == loss(**nothing_yet) == {}
    assert loss(stored=0) == {}  # 첫 백업 전
    assert loss(has_source=False) == {"no_source": 1}
    assert rules.whole_loss(
        PhotoAuditState(photos=3, stored=3), photos=3, stored=0, has_source=True, broken_lists=2
    ) == {"lists": 2, "no_store": 1}
    assert rules.whole_loss(
        PhotoAuditState(photos=5, stored=3), photos=0, stored=0, has_source=True, broken_lists=0
    ) == {"all_gone": 5}


def test_late_says_why():
    def why(failed_on):
        return rules.late_text(PhotoAuditState(failed_on=failed_on), at(25, 6), CFG)

    assert "읽지 못하고" in why(date(2027, 1, 25)) and "읽지 못하고" in why(date(2027, 1, 24))
    assert "앱이 꺼져" in why(None) and "앱이 꺼져" in why(date(2027, 1, 10))


RUN, PID = "20261230010203-0a1b2c3d", "0" * 32


def test_only_whole_photo_names_are_looked_at():
    key = f"staff-a/runs/{RUN}/{PID}"
    assert [rules.photo_key(key + ext) for ext in (".jpg", ".png", ".json")] == [key] * 3
    for rel in (
        f"staff-a/staging/{PID}.jpg",
        f"staff-a/runs/{RUN}/.{PID}.jpg.abcd1234.copying",
        f"staff-a/runs/{RUN}/.{PID}.jpg.ab.tmp",
        f"staff-a/runs/{RUN}/{PID}.txt",
        f"staff-a/runs/x/{PID}.jpg",
        f"../runs/{RUN}/{PID}.jpg",
        f"{PID}.jpg",
    ):
        assert rules.photo_key(rel) is None


CFG = PhotoAuditSettings(enabled=True)


def at(day, hour, minute=0):
    return datetime(2027, 1, day, hour, minute)  # 2027-01-03·10·17 이 일요일


def due(done, now, **kw):
    return rules.is_due(PhotoAuditState(since=at(1, 9), done_at=done, **kw), now, CFG)


def test_once_a_week_at_dawn():
    done = at(3, 4, 40)
    times = [at(3, 5), at(4, 5), at(9, 5), at(10, 4, 29), at(10, 4, 30), at(10, 6, 59), at(10, 7)]
    assert [due(done, t) for t in times] == [False] * 4 + [True, True, False]


def test_missed_dawn_is_made_up_at_the_next_dawn_then_by_day_after_ten_days():
    done = at(3, 4, 40)
    assert not due(done, at(10, 12)) and due(done, at(11, 5)) and not due(done, at(11, 12))
    assert not due(done, at(13, 4, 20)) and due(done, at(13, 12))
    assert not any(due(done, at(20, h, m)) for h, m in ((2, 30), (3, 30), (4, 0)))  # 백업 시간


def test_never_checked_counts_from_the_first_look():
    assert not due(None, at(1, 12)) and due(None, at(2, 5)) and due(None, at(12, 12))


def test_failed_day_is_left_alone_and_future_stamps_are_not_believed():
    assert not due(at(3, 5), at(17, 5), failed_on=date(2027, 1, 17))
    assert due(at(3, 5), at(18, 12), failed_on=date(2027, 1, 17))
    assert due(at(30, 5), at(10, 5))
    assert PhotoAuditState(done_at="2027-01-03T05:00:00+09:00").done_at is None


def test_late_is_told_once():
    late = [
        rules.is_late(PhotoAuditState(done_at=at(3, 5), told_late=told), at(day, 6), CFG)
        for day, told in ((24, False), (25, False), (25, True))
    ]
    assert late == [True, True, False]
    assert not rules.is_late(PhotoAuditState(done_at=at(3, 5)), at(24, 4), CFG)


@pytest.mark.parametrize(
    "bad",
    [
        {"run_from": "03:50"},
        {"run_from": "02:00", "run_until": "05:00"},
        {"run_from": "07:00"},
        {"quiet_to": "01:00"},
        {"weekday": "일"},
        {"unknown": 1},
        {"run_from": "25:00"},
    ],
)
def test_settings_refuse_the_backup_hours_and_typos(bad):
    with pytest.raises(ValidationError):
        PhotoAuditSettings(**bad)


def test_texts_say_counts_and_sides_only():
    found = rules.count(["ok", "source", "source", "backup"])
    assert found == {"source": 2, "backup": 1}
    assert rules.found_text(found) == (
        "주간 사진 점검: 원본의 사진이나 기록이 상한 것 2장, 백업의 사진이나 기록이 "
        "상한 것 1장. 고치지는 않았습니다."
    )
    everything = [
        rules.found_text(dict.fromkeys(kinds, 9_999))
        for kinds in ([k for k in rules.FOUND if k != "all_gone"], ["lists", "all_gone"])
    ]  # 사진이 하나도 없으면 사진마다의 판정도 없다
    late = rules.late_text(PhotoAuditState(), at(3, 5), CFG)
    texts = (*everything, rules.FAILED, late, rules.doubtful_text(99_999))
    assert max(map(len, texts)) <= MAX_TITLE
    state = PhotoAuditState(done_at=at(3, 4, 31), photos=12)
    assert rules.status_text(state) == "2027년 1월 3일 04:31 · 사진 12장 · 이상 없음"
    assert "원본의 사진이나 기록이 상한 것 2장" in rules.status_text(
        state.model_copy(update={"found": found})
    )
    assert rules.status_text(PhotoAuditState()) == "아직 점검하지 않았습니다."


def test_folder_problems_are_not_photo_counts():
    assert rules.is_more(1, PhotoAuditState(found={"lists": 5, "all_gone": 9}))


def test_daily_count_is_news_only_when_it_grows_past_what_was_told():
    state = PhotoAuditState(told_doubtful=1, found={"both": 2})
    assert [rules.is_more(n, state) for n in (0, 1, 2, 3)] == [False, False, False, True]
