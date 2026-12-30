"""사용 실적 집계 규칙 (ADR 0101) — 순수 함수. 소유자 키·시각은 지어낸 것."""

from __future__ import annotations

from datetime import date

import pytest

from rra.domain.models.project import DOC_KIND_LABEL, DocKind
from rra.domain.models.usage_stats import Period, UsageMark, UsageSettings
from rra.domain.rules import usage_stats as rules

STAFF_A = "staff-aaaaaaaaaaaa"
STAFF_B = "staff-bbbbbbbbbbbb"
STAFF_T = "staff-tttttttttttt"  # 시험 계정으로 칠 키
GUEST = "guest-e2e"
TODAY = date(2026, 12, 19)


# ── 한국 날짜 ────────────────────────────────────────────
@pytest.mark.parametrize(
    ("stamp", "day"),
    [
        ("2026-12-18T14:59:59+00:00", date(2026, 12, 18)),  # 한국 23:59:59
        ("2026-12-18T15:00:00+00:00", date(2026, 12, 19)),  # 한국 자정
        ("2026-12-18T15:00:00", date(2026, 12, 19)),  # 시간대 없음 = UTC
        ("2026-12-19T00:30:00+09:00", date(2026, 12, 19)),
        ("2026-12-31T23:00:00Z", date(2027, 1, 1)),
    ],
)
def test_kst_day_turns_at_korean_midnight(stamp, day):
    assert rules.kst_day(stamp) == day


@pytest.mark.parametrize("bad", [None, "", "   ", "어제", 20261219, "2026-13-01T00:00:00"])
def test_kst_day_unreadable_is_none(bad):
    assert rules.kst_day(bad) is None


# ── 기간 ────────────────────────────────────────────────
def test_period_defaults_to_last_30_days_including_today():
    p = rules.check_period(None, None, today=TODAY)
    assert (p.since, p.until, p.days) == (date(2026, 11, 20), TODAY, 30)


def test_period_one_end_is_filled_with_the_default_length():
    p = rules.check_period(date(2026, 12, 1), None, today=TODAY, default_days=7)
    assert (p.since, p.until) == (date(2026, 12, 1), date(2026, 12, 7))
    p = rules.check_period(None, date(2026, 12, 7), today=TODAY, default_days=7)
    assert (p.since, p.until) == (date(2026, 12, 1), date(2026, 12, 7))


def test_period_both_ends_inclusive_and_single_day():
    p = rules.check_period(TODAY, TODAY, today=TODAY)
    assert p.days == 1 and p.holds(TODAY)
    assert not p.holds(date(2026, 12, 18)) and not p.holds(date(2026, 12, 20))


def test_period_rejects_reversed_and_too_long():
    with pytest.raises(rules.PeriodRejected, match="시작일이 끝일보다 늦습니다"):
        rules.check_period(date(2026, 12, 2), date(2026, 12, 1), today=TODAY)
    ok = rules.check_period(date(2026, 1, 1), date(2027, 1, 1), today=TODAY, max_days=366)
    assert ok.days == 366
    with pytest.raises(rules.PeriodRejected, match="366일까지"):
        rules.check_period(date(2026, 1, 1), date(2027, 1, 2), today=TODAY, max_days=366)


def test_group_values():
    assert rules.check_group(None) == "day"
    assert rules.check_group("", "week") == "week"
    assert rules.check_group("month") == "month"
    with pytest.raises(rules.PeriodRejected):
        rules.check_group("year")


def test_settings_cannot_exceed_366_days():
    with pytest.raises(ValueError):
        UsageSettings(max_days=367)
    with pytest.raises(ValueError):
        UsageSettings(typo=1)  # 모르는 키


# ── 묶음 ────────────────────────────────────────────────
def test_weeks_start_on_monday_and_are_clipped():
    # 2026-12-02 = 수요일, 2026-12-20 = 일요일
    period = Period(date(2026, 12, 2), date(2026, 12, 20))
    assert rules.buckets(period, "week") == [
        (date(2026, 12, 2), date(2026, 12, 6)),
        (date(2026, 12, 7), date(2026, 12, 13)),
        (date(2026, 12, 14), date(2026, 12, 20)),
    ]


def test_weeks_cross_the_year():
    period = Period(date(2026, 12, 28), date(2027, 1, 5))
    assert rules.buckets(period, "week") == [
        (date(2026, 12, 28), date(2027, 1, 3)),
        (date(2027, 1, 4), date(2027, 1, 5)),
    ]


def test_months_follow_the_calendar_and_are_clipped():
    period = Period(date(2026, 1, 15), date(2026, 3, 3))
    assert rules.buckets(period, "month") == [
        (date(2026, 1, 15), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 3, 3)),
    ]
    leap = Period(date(2028, 2, 1), date(2028, 2, 29))
    assert rules.buckets(leap, "month") == [(date(2028, 2, 1), date(2028, 2, 29))]


def test_days_one_bucket_each_and_366_at_most():
    period = Period(date(2026, 1, 1), date(2027, 1, 1))
    cells = rules.buckets(period, "day")
    assert len(cells) == 366 and cells[0] == (date(2026, 1, 1), date(2026, 1, 1))


# ── 종류 → 기능 표 ───────────────────────────────────────
def test_every_work_doc_kind_has_one_feature_and_labels_are_unique():
    work_kinds = {k.value for k in DocKind} - {DocKind.PROPOSAL.value}
    assert set(rules.DOC_FEATURE) == work_kinds
    feature_ids = [f for f, _, _, _ in rules.FEATURES]
    assert len(feature_ids) == len(set(feature_ids))
    assert set(rules.DOC_FEATURE.values()) <= set(feature_ids)
    assert rules.feature_of(DocKind.PROPOSAL.value) is None  # 제안서는 run 에서 센다
    assert rules.feature_of("research_plan") == rules.feature_of("plan_self_eval") == "plans"
    assert {rules.feature_of(k) for k in ("prior_art", "invention_disclosure", "patent_spec")} == {
        "patents"
    }
    labels = [label for _, label, _, _ in rules.FEATURES]
    assert len(labels) == len(set(labels))


def test_account_kind_from_owner_key():
    assert rules.account_of(STAFF_A) == "staff"
    assert rules.account_of(GUEST) == "guest"
    assert rules.account_of("local") == "admin"
    assert rules.account_of("someone") == "other"


# ── 선택 기록 ────────────────────────────────────────────
def _choice(at, idea="h1", event="apply", **extra):
    return {"at": at, "event": event, "idea": idea, "doc_id": "x", "choice": "similar", **extra}


def test_choice_lines_of_one_action_count_once_and_card_edits_are_skipped():
    at = "2026-12-18T01:00:00+00:00"
    rows = [
        _choice(at, doc_id="a"),
        _choice(at, doc_id="b"),  # 같은 [선택 적용]의 다른 행
        _choice(at, event="generate"),  # 같은 시각이라도 생성 요청은 따로
        _choice("2026-12-18T02:00:00+00:00"),  # 다른 시각
        {"at": at, "idea": "old"},  # event 없는 옛 줄 = 생성 요청
        _choice(at, event="card_edit"),  # 문제 정의 카드 수정 — 세지 않는다
        _choice(at, event="weird"),  # 모르는 시점
        _choice(None),  # 시각 없음
        _choice("2026-12-18T03:00:00+00:00", test=True),  # 시험 계정 줄
    ]
    marks = rules.choice_marks(rows)
    assert len(marks) == 4 and {m.kind for m in marks} == {"similar"}
    assert all(m.owner is None for m in marks)
    assert len(rules.choice_marks(rows, include_test=True)) == 5


# ── 시험 계정 제외 ───────────────────────────────────────
def test_test_owner_marks_are_dropped_unless_included():
    marks = [
        *rules.run_marks(STAFF_A, created_at="2026-12-18T01:00:00+00:00"),
        *rules.run_marks(STAFF_T, created_at="2026-12-18T01:00:00+00:00"),
        UsageMark(day=date(2026, 12, 18), kind="similar"),
    ]
    asked: list[str] = []

    def is_test(owner: str) -> bool:
        asked.append(owner)
        return owner == STAFF_T

    kept = rules.drop_test_owners(marks, is_test)
    assert [m.owner for m in kept] == [STAFF_A, None]
    assert sorted(asked) == [STAFF_A, STAFF_T]  # 사람마다 한 번만 묻는다
    assert rules.drop_test_owners(marks, is_test, include_test=True) == marks


# ── 요약 ────────────────────────────────────────────────
def _sample() -> list[UsageMark]:
    """지어낸 사건 — 기간 2026-12-14(월)~12-20(일)."""
    return [
        # 직원 A: 제안서 2건(하나는 마무리), 연구계획서 1건
        *rules.run_marks(
            STAFF_A,
            created_at="2026-12-14T00:00:00+00:00",
            finalized_at="2026-12-15T01:00:00+00:00",
        ),
        *rules.run_marks(STAFF_A, created_at="2026-12-16T00:00:00+00:00"),
        *rules.doc_marks(STAFF_A, "research_plan", created_at="2026-12-16T02:00:00+00:00"),
        # 직원 B: 기간 전에 만든 문서를 기간 안에 고침 → 사람 수에만
        *rules.doc_marks(
            STAFF_B,
            "trend_report",
            created_at="2026-12-01T00:00:00+00:00",
            saved_at=["2026-12-01T00:00:00+00:00", "2026-12-20T14:00:00+00:00"],  # 한국 12-20 23:00
        ),
        # 공용 계정: 타당성 검토서 1건 + 특허 문서 2종
        *rules.doc_marks(GUEST, "feasibility_review", created_at="2026-12-17T00:00:00+00:00"),
        *rules.doc_marks(GUEST, "prior_art", created_at="2026-12-17T01:00:00+00:00"),
        *rules.doc_marks(GUEST, "patent_spec", created_at="2026-12-17T02:00:00+00:00"),
        # 기간 밖(한국 12-21 00:00) — 세지 않는다
        *rules.run_marks(GUEST, created_at="2026-12-20T15:00:00+00:00"),
        # 기한을 정한 과제·② 확인
        *rules.project_marks(
            STAFF_A, has_dates=True, created_at="2026-12-14T00:00:00+00:00", updated_at=None
        ),
        *rules.project_marks(STAFF_B, has_dates=False, created_at="2026-12-14T00:00:00+00:00"),
        UsageMark(day=date(2026, 12, 14), kind="similar"),
        UsageMark(day=date(2026, 12, 18), kind="similar"),
    ]


def test_summary_counts_match_hand_counted_values():
    period = Period(date(2026, 12, 14), date(2026, 12, 20))
    s = rules.summarize(_sample(), period, "day")
    assert s.users.model_dump() == {"total": 3, "staff": 2, "guest": 1, "admin": 0}
    assert s.proposals.model_dump() == {"created": 2, "finalized": 1}
    docs = {d.kind: d.count for d in s.documents}
    assert docs["proposal"] == 2 and docs["research_plan"] == 1
    assert docs["feasibility_review"] == 1 and docs["prior_art"] == 1 and docs["patent_spec"] == 1
    assert docs["trend_report"] == 0  # 기간 전에 만들었다
    assert [d.kind for d in s.documents] == list(DOC_KIND_LABEL)  # 정해진 순서, 0건도 보인다
    feats = {f.feature: f.count for f in s.features}
    assert feats["proposal"] == 2 and feats["finalize"] == 1 and feats["similar"] == 2
    assert feats["deadlines"] == 1 and feats["plans"] == 1 and feats["patents"] == 2
    assert feats["trends"] == 0
    assert len(s.series) == 7
    by_day = {r.start: r for r in s.series}
    assert (by_day[date(2026, 12, 14)].users, by_day[date(2026, 12, 14)].proposals) == (1, 1)
    assert by_day[date(2026, 12, 15)].users == 1  # 마무리한 날
    assert by_day[date(2026, 12, 16)].proposals == 1 and by_day[date(2026, 12, 16)].documents == 1
    assert by_day[date(2026, 12, 17)].users == 1 and by_day[date(2026, 12, 17)].documents == 3
    assert by_day[date(2026, 12, 20)].users == 1 and by_day[date(2026, 12, 20)].documents == 0


def test_summary_by_week_and_distinct_users():
    period = Period(date(2026, 12, 14), date(2026, 12, 20))
    s = rules.summarize(_sample(), period, "week")
    [row] = s.series
    assert (row.users, row.proposals, row.documents) == (3, 2, 4)


def test_summary_without_project_folder_leaves_work_doc_cells_blank():
    period = Period(date(2026, 12, 14), date(2026, 12, 20))
    s = rules.summarize(_sample(), period, "day", work_docs=False, choices_found=False)
    docs = {d.kind: d.count for d in s.documents}
    assert docs["proposal"] == 2
    assert all(count is None for kind, count in docs.items() if kind != "proposal")
    feats = {f.feature: f.count for f in s.features}
    assert feats["proposal"] == 2 and feats["finalize"] == 1
    assert feats["similar"] is None and feats["deadlines"] is None and feats["plans"] is None
    assert all(r.documents is None for r in s.series)
    assert s.work_docs is False


def test_unknown_doc_kind_goes_to_other_row_only_when_present():
    period = Period(date(2026, 12, 14), date(2026, 12, 20))
    marks = rules.doc_marks(STAFF_A, "future_kind", created_at="2026-12-14T00:00:00+00:00")
    s = rules.summarize(marks, period, "day")
    assert s.documents[-1].kind == rules.OTHER_KIND and s.documents[-1].count == 1
    s = rules.summarize([], period, "day")
    assert rules.OTHER_KIND not in {d.kind for d in s.documents}


def test_summary_carries_no_owner_key():
    period = Period(date(2026, 12, 14), date(2026, 12, 20))
    text = rules.summarize(_sample(), period, "day").model_dump_json()
    for owner in (STAFF_A, STAFF_B, GUEST, "aaaaaaaaaaaa"):
        assert owner not in text
    assert STAFF_A not in repr(_sample()[0])


def test_last_saved_time_of_a_proposal_is_not_used():
    """앱이 멈춘 생성을 '중단'으로 바꾸며 지금 시각을 쓰는 경우 — 그 시각으로 사람을 세지 않는다."""
    assert "updated_at" not in rules.run_marks.__code__.co_varnames
    marks = rules.run_marks(STAFF_A, created_at="2026-11-01T00:00:00+00:00")
    s = rules.summarize(marks, Period(date(2026, 12, 14), date(2026, 12, 20)), "day")
    assert s.users.total == 0


def test_doc_version_saves_count_once_per_day():
    marks = rules.doc_marks(
        STAFF_A,
        "report",
        created_at="2026-12-01T00:00:00+00:00",
        saved_at=[
            "2026-12-15T01:00:00+00:00",
            "2026-12-15T02:00:00+00:00",
            "읽을 수 없음",
            "2026-12-16T01:00:00+00:00",
        ],
    )
    assert [(m.kind, m.day.day) for m in marks] == [
        ("created", 1),
        ("touched", 15),
        ("touched", 16),
    ]


def test_switched_off_or_missing_features_are_blank_not_zero():
    period = Period(date(2026, 12, 14), date(2026, 12, 20))
    switches = {"feasibility": True, "deadlines": False}  # plans·trends… 는 아직 없다
    s = rules.summarize(_sample(), period, "day", switches=switches)
    feats = {f.feature: f.count for f in s.features}
    assert feats["feasibility"] == 1 and feats["self_check"] == 0  # 같은 스위치
    assert feats["deadlines"] is None and feats["plans"] is None and feats["patents"] is None
    assert feats["proposal"] == 2 and feats["similar"] == 2 and feats["report"] == 0  # 늘 켜짐
    docs = {d.kind: d.count for d in s.documents}
    assert docs["research_plan"] == 1  # 문서 종류별은 저장된 문서를 그대로 센다
    switch_names = {sw for _, _, _, sw in rules.FEATURES if sw}
    assert switch_names <= {
        "deadlines",
        "feasibility",
        "plans",
        "outcomes",
        "refine",
        "trends",
        "patents",
        "slides",
        "promo",
        "final_report",
    }


@pytest.mark.parametrize("text", ["어제", "2026-12", "2026-13-01", "20261201", "2026-12-01T00"])
def test_parse_day_rejects_in_korean(text):
    with pytest.raises(rules.PeriodRejected, match="2026-12-01 꼴로"):
        rules.parse_day(text)


def test_parse_day_and_flag():
    assert rules.parse_day(None) is None and rules.parse_day(" ") is None
    assert rules.parse_day("2026-12-01") == date(2026, 12, 1)
    assert rules.parse_flag(None) is False and rules.parse_flag("TRUE") is True
    assert rules.parse_flag("0") is False
    with pytest.raises(rules.PeriodRejected, match="시험 계정"):
        rules.parse_flag("maybe")
