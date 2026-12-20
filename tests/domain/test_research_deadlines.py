"""연구과제 기한 계산 (ADR 0096) — 순수 함수. 기대값은 모두 손으로 셈한 날짜다
(구현을 베끼지 않는다).

손 계산 메모(달의 날 수: 1월 31·2월 28(윤년 29)·3월 31·4월 30·5월 31·6월 30·7월 31·8월 31 …):
- 2027-01-01 ~ 2027-12-31: 날 수 차 364 → 절반 182일 뒤 = 2027-07-02 (1/1+181 = 7/1).
- 2027-03-01 ~ 2027-08-31: 차 183 → 91일 뒤 = 2027-05-31 (3/1+61 = 5/1, +30 = 5/31).
- 2027-03-01 ~ 2027-09-01: 차 184 → 92일 뒤 = 2027-06-01.
- 2027-01-31 + 30일 = 2027-03-02 (1/31+28 = 2/28, +29 = 3/1). 윤년 2028-01-31 + 30일 = 2028-03-01.
- 2027-12-15 + 30일 = 2028-01-14 (12/15+17 = 1/1).
"""

from __future__ import annotations

from datetime import date

import pytest

from rra.domain.models.research_deadline import DeadlineSettings, ResearchDeadline
from rra.domain.rules import research_deadlines as r

D = date


def table(started, due) -> dict[str, date]:
    return {d.key: d.date for d in r.research_deadlines(started, due)}


def by_key(started, due) -> dict[str, ResearchDeadline]:
    return {d.key: d for d in r.research_deadlines(started, due)}


# ── 다섯 기한의 날짜 (여러 착수일·기간) ─────────────────────
@pytest.mark.parametrize(
    ("started", "due", "expected"),
    [
        (  # 1년 과제 — 진도보고 3번(4분기 보고 2028-01-05 는 완료예정일 뒤라 없음)
            D(2027, 1, 1),
            D(2027, 12, 31),
            {
                "kickoff": D(2027, 1, 31),
                "progress_2027q1": D(2027, 4, 5),
                "progress_2027q2": D(2027, 7, 5),
                "progress_2027q3": D(2027, 10, 5),
                "midterm": D(2027, 8, 1),
                "final_briefing": D(2027, 12, 16),
                "completion_report": D(2027, 12, 26),
            },
        ),
        (  # 꼭 6개월 과제
            D(2027, 3, 1),
            D(2027, 8, 31),
            {
                "kickoff": D(2027, 3, 31),
                "progress_2027q1": D(2027, 4, 5),
                "progress_2027q2": D(2027, 7, 5),
                "midterm": D(2027, 6, 30),
                "final_briefing": D(2027, 8, 16),
                "completion_report": D(2027, 8, 26),
            },
        ),
        (  # 6개월 + 1일
            D(2027, 3, 1),
            D(2027, 9, 1),
            {
                "kickoff": D(2027, 3, 31),
                "progress_2027q1": D(2027, 4, 5),
                "progress_2027q2": D(2027, 7, 5),
                "midterm": D(2027, 7, 1),
                "final_briefing": D(2027, 8, 17),
                "completion_report": D(2027, 8, 27),
            },
        ),
        (  # 해를 넘기는 과제 — 4분기 진도보고는 다음 해 1월 5일
            D(2027, 10, 1),
            D(2028, 3, 31),
            {
                "kickoff": D(2027, 10, 31),
                "progress_2027q4": D(2028, 1, 5),
                # 10월 31 + 11월 30 + 12월 31 + 1월 31 + 2월 29(윤년) + 3월 30 = 차 182 → 91일 뒤
                # = 2027-12-31 (10/1+61 = 12/1, +30 = 12/31), +30일 = 2028-01-30
                "midterm": D(2028, 1, 30),
                "final_briefing": D(2028, 3, 16),
                "completion_report": D(2028, 3, 26),
            },
        ),
    ],
)
def test_five_deadlines_for_various_periods(started, due, expected):
    assert table(started, due) == expected


def test_basis_and_labels_of_each_deadline():
    found = by_key(D(2027, 1, 1), D(2027, 12, 31))
    assert found["kickoff"].basis == "세칙 제27조①" and found["kickoff"].label == "착수보고회"
    assert found["progress_2027q2"].basis == "수행기준 제20조①"
    assert found["progress_2027q2"].label == "분기 진도보고 (2027년 2분기)"
    assert found["midterm"].basis == "세칙 제29조①" and found["midterm"].label == "중간보고회"
    assert found["final_briefing"].basis == "세칙 제30조①"
    assert found["final_briefing"].label == "최종보고회"
    assert found["completion_report"].basis == "세칙 제31조①"
    assert found["completion_report"].label == "연구완료보고서 제출"
    assert "별지 제6호서식" in found["completion_report"].note
    # 진도보고 덧붙임: 성과점검회의·중간보고회를 연 분기는 생략 가능
    assert "성과점검회의·중간보고회를 연 분기는 제출 생략 가능" in found["progress_2027q1"].note
    # 중간보고회 덧붙임: 규정은 앞뒤를 정하지 않았고 앱은 뒤 30일째 날로 본다
    assert "앞뒤를 못 박지 않았음" in found["midterm"].note
    assert "앱의 해석" in found["midterm"].note
    # 기준일은 날짜 값으로 따로 준다(글자 꼴은 화면이 정한다) — 덧붙임에 ISO 날짜를 넣지 않는다
    assert (found["midterm"].reference_label, found["midterm"].reference_date) == (
        "50% 경과 시점",
        D(2027, 7, 2),
    )
    assert "2027-07-02" not in found["midterm"].note
    assert found["kickoff"].reference_date is None and found["kickoff"].reference_label == ""


def test_result_is_sorted_by_date():
    items = r.research_deadlines(D(2027, 1, 1), D(2027, 12, 31))
    assert [d.date for d in items] == sorted(d.date for d in items)
    assert [d.key for d in items] == [
        "kickoff",
        "progress_2027q1",
        "progress_2027q2",
        "midterm",  # 8/1
        "progress_2027q3",  # 10/5
        "final_briefing",
        "completion_report",
    ]


# ── 윤년·월말·연말 넘김 ───────────────────────────────────
@pytest.mark.parametrize(
    ("started", "kickoff"),
    [
        (D(2027, 1, 31), D(2027, 3, 2)),  # 평년 2월
        (D(2028, 1, 31), D(2028, 3, 1)),  # 윤년 2월 29일
        (D(2027, 12, 15), D(2028, 1, 14)),  # 해 넘김
        (D(2027, 2, 28), D(2027, 3, 30)),
        (D(2028, 2, 29), D(2028, 3, 30)),
    ],
)
def test_kickoff_across_month_ends_leap_years_and_new_year(started, kickoff):
    assert table(started, None)["kickoff"] == kickoff


def test_final_briefing_and_completion_report_across_month_start():
    # 완료예정일이 달 초면 앞 달로 넘어간다
    assert table(None, D(2027, 3, 10)) == {
        "final_briefing": D(2027, 2, 23),  # 3/10 − 15 = 2/23 (평년)
        "completion_report": D(2027, 3, 5),
    }
    assert table(None, D(2028, 3, 10))["final_briefing"] == D(2028, 2, 24)  # 윤년
    assert table(None, D(2028, 1, 3)) == {
        "final_briefing": D(2027, 12, 19),
        "completion_report": D(2027, 12, 29),
    }


# ── 분기 경계 ─────────────────────────────────────────────
@pytest.mark.parametrize(
    ("started", "first_key", "first_date"),
    [
        (D(2027, 3, 31), "progress_2027q1", D(2027, 4, 5)),  # 1분기 마지막 날 착수 → 1분기 보고
        (D(2027, 4, 1), "progress_2027q2", D(2027, 7, 5)),  # 2분기 첫날 착수 → 2분기부터
        (D(2027, 6, 30), "progress_2027q2", D(2027, 7, 5)),
        (D(2027, 7, 1), "progress_2027q3", D(2027, 10, 5)),
        (D(2027, 12, 31), "progress_2027q4", D(2028, 1, 5)),
    ],
)
def test_progress_reports_start_with_the_quarter_of_the_start_date(started, first_key, first_date):
    items = [d for d in r.research_deadlines(started, D(2028, 12, 31)) if d.kind == "progress"]
    assert (items[0].key, items[0].date) == (first_key, first_date)


def test_progress_reports_stop_before_the_due_date():
    # 완료예정일이 보고일과 같은 날이면 넣고, 하루 앞이면 뺀다
    keep = [
        d.key for d in r.research_deadlines(D(2027, 1, 1), D(2027, 7, 5)) if d.kind == "progress"
    ]
    assert keep == ["progress_2027q1", "progress_2027q2"]
    drop = [
        d.key for d in r.research_deadlines(D(2027, 1, 1), D(2027, 7, 4)) if d.kind == "progress"
    ]
    assert drop == ["progress_2027q1"]
    # 4분기 보고 = 다음 해 1월 5일
    q4 = [d for d in r.research_deadlines(D(2027, 11, 1), D(2028, 1, 5)) if d.kind == "progress"]
    assert [(d.key, d.date, d.label) for d in q4] == [
        ("progress_2027q4", D(2028, 1, 5), "분기 진도보고 (2027년 4분기)")
    ]


def test_progress_report_date_table():
    assert [r.progress_report_date(2027, q) for q in (1, 2, 3, 4)] == [
        D(2027, 4, 5),
        D(2027, 7, 5),
        D(2027, 10, 5),
        D(2028, 1, 5),
    ]
    with pytest.raises(ValueError):
        r.progress_report_date(2027, 5)


# ── 6개월 경계 (달력 달, 말일 처리) ─────────────────────────
@pytest.mark.parametrize(
    ("started", "due", "short"),
    [
        (D(2027, 1, 1), D(2027, 6, 30), True),  # 꼭 6개월 = 이내
        (D(2027, 1, 1), D(2027, 7, 1), False),  # 6개월 + 1일
        (D(2027, 3, 1), D(2027, 8, 31), True),
        (D(2027, 3, 1), D(2027, 9, 1), False),
        (D(2027, 1, 15), D(2027, 7, 14), True),
        (D(2027, 1, 15), D(2027, 7, 15), False),
        (D(2027, 1, 31), D(2027, 7, 30), True),  # 1월 31일 착수 → 7월 30일까지
        (D(2027, 1, 31), D(2027, 7, 31), False),
        (D(2026, 8, 31), D(2027, 2, 28), True),  # 2월에 31일이 없다 → 2월 말일까지
        (D(2026, 8, 31), D(2027, 3, 1), False),
        (D(2027, 8, 31), D(2028, 2, 29), True),  # 윤년 2월 말일
        (D(2027, 8, 31), D(2028, 3, 1), False),
        (D(2027, 1, 1), D(2027, 12, 31), False),  # 1년
        (D(2027, 1, 1), D(2027, 1, 1), True),  # 하루짜리
    ],
)
def test_six_month_boundary(started, due, short):
    assert r.within_months(started, due) is short
    assert by_key(started, due)["midterm"].optional is short
    note = by_key(started, due)["midterm"].note
    assert ("생략할 수 있음" in note) is short


@pytest.mark.parametrize(
    ("started", "months", "end"),
    [
        (D(2027, 1, 1), 6, D(2027, 6, 30)),
        (D(2027, 1, 31), 1, D(2027, 2, 28)),  # 2월에 31일이 없다 → 말일
        (D(2028, 1, 31), 1, D(2028, 2, 29)),
        (D(2027, 1, 30), 1, D(2027, 2, 28)),
        (D(2027, 1, 28), 1, D(2027, 2, 27)),
        (D(2027, 7, 15), 6, D(2028, 1, 14)),  # 해 넘김
        (D(2027, 1, 1), 12, D(2027, 12, 31)),
    ],
)
def test_period_end_by_calendar_months(started, months, end):
    assert r.period_end(started, months) == end


def test_period_end_needs_at_least_one_month():
    with pytest.raises(ValueError):
        r.period_end(D(2027, 1, 1), 0)


def test_final_briefing_note_for_short_projects():
    assert "수행기준 제22조①" in by_key(D(2027, 1, 1), D(2027, 6, 30))["final_briefing"].note
    assert by_key(D(2027, 1, 1), D(2027, 6, 30))["final_briefing"].optional is False
    assert by_key(D(2027, 1, 1), D(2027, 12, 31))["final_briefing"].note == ""
    # 착수일을 모르면 기간을 모르니 조건부로 알린다
    assert "6개월 이하이면" in by_key(None, D(2027, 6, 30))["final_briefing"].note


# ── 50% 경과 시점 ─────────────────────────────────────────
@pytest.mark.parametrize(
    ("started", "due", "middle", "midterm"),
    [
        # 31일(홀수) 과제: 가운데 날 = 16일째 = 1/16
        (D(2027, 1, 1), D(2027, 1, 31), D(2027, 1, 16), D(2027, 2, 15)),
        # 30일(짝수) 과제: 15일째와 16일째 사이 → 앞의 날 1/15
        (D(2027, 1, 1), D(2027, 1, 30), D(2027, 1, 15), D(2027, 2, 14)),
        # 365일(홀수) 과제
        (D(2027, 1, 1), D(2027, 12, 31), D(2027, 7, 2), D(2027, 8, 1)),
        # 366일(짝수, 윤년) 과제: 183일째와 184일째 사이 → 앞의 날 7/1
        (D(2028, 1, 1), D(2028, 12, 31), D(2028, 7, 1), D(2028, 7, 31)),
        # 하루짜리
        (D(2027, 5, 10), D(2027, 5, 10), D(2027, 5, 10), D(2027, 6, 9)),
    ],
)
def test_halfway_point_and_midterm(started, due, middle, midterm):
    assert r.halfway(started, due) == middle
    assert table(started, due)["midterm"] == midterm


def test_deadline_outside_the_period_is_kept_and_noted():
    # 20일짜리 과제: 착수보고회(착수+30)와 중간보고회가 완료예정일 뒤 — 날짜는 그대로 두고 알린다
    found = by_key(D(2027, 1, 1), D(2027, 1, 20))
    assert found["kickoff"].date == D(2027, 1, 31)
    assert "연구기간 밖" in found["kickoff"].note and "연구기간 밖" in found["midterm"].note
    assert "연구기간 밖" not in by_key(D(2027, 1, 1), D(2027, 1, 31))["kickoff"].note


# ── 날짜 없음·순서 뒤바뀜 ─────────────────────────────────
def test_no_dates_no_deadlines_and_a_hint():
    assert r.research_deadlines(None, None) == []
    assert r.hint(None, None) == "착수일·완료예정일을 넣으면 기한을 계산합니다."


def test_only_the_start_date_gives_only_the_kickoff():
    assert table(D(2027, 1, 1), None) == {"kickoff": D(2027, 1, 31)}
    assert "완료예정일을 넣으면" in r.hint(D(2027, 1, 1), None)


def test_only_the_due_date_gives_only_the_due_based_deadlines():
    assert table(None, D(2027, 12, 31)) == {
        "final_briefing": D(2027, 12, 16),
        "completion_report": D(2027, 12, 26),
    }
    assert "착수일을 넣으면" in r.hint(None, D(2027, 12, 31))


def test_due_before_start_gives_nothing():
    assert r.research_deadlines(D(2027, 6, 1), D(2027, 5, 31)) == []
    assert "앞입니다" in r.hint(D(2027, 6, 1), D(2027, 5, 31))
    assert r.hint(D(2027, 1, 1), D(2027, 12, 31)) == ""


def test_keys_never_clash_with_the_project_due_date_key():
    from rra.domain.rules.project_deadlines import DUE_KEY

    keys = [d.key for d in r.research_deadlines(D(2027, 1, 1), D(2029, 12, 31))]
    assert DUE_KEY not in keys and len(keys) == len(set(keys))
    # 3년 과제: 진도보고 11번(2029년 4분기 보고 2030-01-05 는 뒤)
    assert sum(k.startswith("progress_") for k in keys) == 11


def test_conversion_to_the_project_deadline_marks_optional():
    mid = by_key(D(2027, 1, 1), D(2027, 6, 30))["midterm"]
    shown = mid.to_project_deadline()
    assert shown.key == "midterm" and shown.label == "중간보고회 (생략 가능)"
    assert shown.basis == "세칙 제29조①" and shown.date == mid.date
    plain = by_key(D(2027, 1, 1), D(2027, 12, 31))["midterm"].to_project_deadline()
    assert plain.label == "중간보고회"


# ── 알림 시점 ─────────────────────────────────────────────
def _due(day: date) -> ResearchDeadline:
    return ResearchDeadline(
        key="final_briefing",
        kind="final_briefing",
        label="최종보고회",
        date=day,
        basis="세칙 제30조①",
    )


@pytest.mark.parametrize(
    ("today", "left"),
    [
        (D(2027, 3, 16), None),  # 15일 전
        (D(2027, 3, 17), 14),
        (D(2027, 3, 18), None),  # 13일 전
        (D(2027, 3, 24), 7),
        (D(2027, 3, 29), None),  # 2일 전
        (D(2027, 3, 30), 1),
        (D(2027, 3, 31), 0),  # 당일
        (D(2027, 4, 1), None),  # 지난 기한은 다시 알리지 않는다
        (D(2027, 4, 14), None),
    ],
)
def test_notice_points_default_days(today, left):
    assert r.notice_points(_due(D(2027, 3, 31)), today) == left


def test_notice_points_across_a_month_and_year_end():
    assert r.notice_points(_due(D(2028, 1, 5)), D(2027, 12, 22)) == 14
    assert r.notice_points(_due(D(2028, 1, 5)), D(2027, 12, 29)) == 7
    assert r.notice_points(_due(D(2027, 3, 1)), D(2027, 2, 28)) == 1


def test_notice_points_with_custom_days():
    assert r.notice_points(_due(D(2027, 3, 31)), D(2027, 3, 28), days_before=(3,)) == 3
    assert r.notice_points(_due(D(2027, 3, 31)), D(2027, 3, 31), days_before=(3,)) is None
    assert r.notice_points(_due(D(2027, 3, 31)), D(2027, 3, 31), days_before=()) is None


def test_notices_due_lists_only_deadlines_at_a_notice_point():
    items = r.research_deadlines(D(2027, 1, 1), D(2027, 12, 31))
    # 2027-01-24: 착수보고회(1/31) 7일 전. 다른 기한은 시점이 아니다
    assert [(d.key, n) for d, n in r.notices_due(items, D(2027, 1, 24))] == [("kickoff", 7)]
    # 2027-12-16: 최종보고회 당일 + 연구완료보고서(12/26) 10일 전 → 최종보고회만
    assert [(d.key, n) for d, n in r.notices_due(items, D(2027, 12, 16))] == [("final_briefing", 0)]
    # 2027-12-12: 최종보고회 4일 전, 연구완료보고서 14일 전
    assert [(d.key, n) for d, n in r.notices_due(items, D(2027, 12, 12))] == [
        ("completion_report", 14)
    ]
    assert r.notices_due(items, D(2028, 1, 1)) == []


def test_notice_title_and_days_left():
    d = _due(D(2027, 3, 31))
    assert r.notice_title(d, 7) == "최종보고회 7일 전입니다"
    assert r.notice_title(d, 0) == "최종보고회 오늘입니다"
    assert (
        r.notice_title(d, 1, "  지어낸   시험 과제 ")
        == "최종보고회 1일 전입니다 — 지어낸 시험 과제"
    )
    opt = d.model_copy(update={"optional": True, "label": "중간보고회"})
    # 과제 폴더 기한 줄과 같은 꼴 — "이름 (생략 가능)"
    assert r.notice_title(opt, 14) == "중간보고회 (생략 가능) 14일 전입니다"
    assert opt.to_project_deadline().label == "중간보고회 (생략 가능)"
    assert len(r.notice_title(d, 7, "가" * 500)) <= 200
    assert r.days_left(d, D(2027, 3, 1)) == 30 and r.days_left(d, D(2027, 4, 2)) == -2


def test_upcoming_keeps_today_and_later():
    items = r.research_deadlines(D(2027, 1, 1), D(2027, 12, 31))
    assert [d.key for d in r.upcoming(items, D(2027, 12, 16))] == [
        "final_briefing",
        "completion_report",
    ]
    assert r.upcoming(items, D(2027, 12, 27)) == []


# ── 규칙 표·설정 ──────────────────────────────────────────
def test_rule_table_lists_the_five_deadlines_with_basis():
    assert (
        "세칙 제30조②" in r.RULES[-1].app_reading
    )  # 종료 후 통보는 기한으로 넣지 않는다(앱의 해석)
    assert [(x.label, x.basis) for x in r.RULES] == [
        ("착수보고회", "세칙 제27조①"),
        ("분기 진도보고", "수행기준 제20조①"),
        ("중간보고회", "세칙 제29조①"),
        ("최종보고회", "세칙 제30조①"),
        ("연구완료보고서 제출", "세칙 제31조①"),
    ]
    assert any("주말·공휴일 보정 없음" in n for n in r.GENERAL_NOTES)
    assert any("협약일" in n for n in r.GENERAL_NOTES)


def test_settings_validate_notice_days():
    assert DeadlineSettings().notice_days_before == (14, 7, 1, 0)
    assert DeadlineSettings(notice_days_before=[0, 7, 7, 14]).notice_days_before == (14, 7, 0)
    for bad in ([-1], [91], list(range(9))):
        with pytest.raises(ValueError):
            DeadlineSettings(notice_days_before=bad)
    with pytest.raises(ValueError):
        DeadlineSettings(enabled=True, unknown=1)
