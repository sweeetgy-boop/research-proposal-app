"""오류·건의 규칙 (ADR 0098) — 순수 함수 경계값. 글·경로는 모두 지어낸 것."""

from __future__ import annotations

import inspect
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from rra.domain.models.feedback import MAX_TEXT, FeedbackReport, FeedbackView
from rra.domain.models.notification import MAX_MAIL_LINE, MAX_MAIL_LINES
from rra.domain.rules import feedback as rules
from rra.domain.rules import notify as notify_rules
from tests.ids import new_feedback_id

NOW = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)  # 한국 12:00
SET = rules.FeedbackSettings(min_interval_seconds=10, per_day=3)


def view(**over) -> FeedbackView:
    base = dict(
        id="f-0123456789abcdef",
        kind="bug",
        text="저장 단추를 눌러도 반응이 없습니다.",
        screen="③ 초안 보기",
        path="/runs/:id/draft",
        account_kind="staff",
        created_at=NOW.isoformat(),
        app_version="abc1234",
    )
    return FeedbackView(**{**base, **over})


# ── mask_path ──────────────────────────────────────────────
@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        ("/", "/"),
        ("/new", "/new"),
        ("/new/precheck", "/new/precheck"),
        ("/runs/20261219103000-ab12cd34/draft", "/runs/:id/draft"),
        ("/runs/20261219103000-ab12cd34/final-review", "/runs/:id/final-review"),
        ("/runs/20261219103000-ab12cd34", "/runs/:id"),
        ("/projects/p-0123456789ab", "/projects/:id"),
        ("/projects/p-abcdefghijkl", "/projects/:id"),  # 글자만으로 된 번호도
        ("/feasibility/d-0123456789ab", "/feasibility/:id"),
        ("/admin?tab=feedback", "/admin"),  # 물음표 뒤는 버린다
        ("/search?q=지어낸+검색어#top", "/search"),
        ("/trends/Report_01", "/trends/:id"),  # 대문자·밑줄·숫자
        ("/docs/%EC%A0%9C%EB%AA%A9", "/docs/:id"),
        ("/docs/지어낸제목", "/docs/:id"),  # 한글 조각
        (
            "//runs//x1//",
            "",
        ),  # 바깥 주소 꼴
        ("/runs/a/b/c/d/e/f/g/h/i/j", "/runs/a/b/c/d/e/f/g"),  # 조각 8개까지
    ],
)
def test_mask_path_hides_every_number_like_segment(raw, masked):
    assert rules.mask_path(raw) == masked


@pytest.mark.parametrize(
    "raw",
    [
        None,
        3,
        "",
        "runs/x",
        "https://example.com/runs",
        "//example.com/x",
        "/a\\b",
        "/a\nb",
        "/" * 2001,
    ],
)
def test_mask_path_refuses_what_is_not_an_in_app_path(raw):
    assert rules.mask_path(raw) == ""


def test_screen_name_is_one_line_without_ids_and_falls_back():
    assert rules.screen_name("  ③ 초안\n보기\t") == "③ 초안 보기"
    assert rules.screen_name("제안서 20261219103000-ab12cd34 화면") == "제안서 화면"
    assert rules.screen_name("과제 p-0123456789ab 폴더") == "과제 폴더"
    assert rules.screen_name("", "/runs/:id/draft") == "/runs/:id/draft"
    assert rules.screen_name(None) == rules.UNKNOWN_SCREEN
    assert len(rules.screen_name("가" * 500)) == 60


# ── clean_text ─────────────────────────────────────────────
def test_clean_text_trims_controls_spaces_and_blank_lines():
    raw = "\n\n  첫 줄   입니다 \u0007\r\n\r\n\r\n둘째\t줄\u200b  \n\n"
    assert rules.clean_text(raw) == "첫 줄 입니다\n\n둘째 줄"


@pytest.mark.parametrize("raw", ["", "   ", "\n\n\t", "\u0000\u0007", None, 12, ["글"]])
def test_clean_text_refuses_empty(raw):
    with pytest.raises(rules.FeedbackRejected) as caught:
        rules.clean_text(raw)
    assert caught.value.reason == "empty" and caught.value.message


def test_clean_text_limit_is_inclusive():
    assert rules.clean_text("가" * MAX_TEXT) == "가" * MAX_TEXT
    with pytest.raises(rules.FeedbackRejected) as caught:
        rules.clean_text("가" * (MAX_TEXT + 1))
    assert caught.value.reason == "too_long"
    assert rules.clean_text("가" * 10, max_chars=10) == "가" * 10
    with pytest.raises(rules.FeedbackRejected):
        rules.clean_text("가" * 11, max_chars=10)
    with pytest.raises(rules.FeedbackRejected):  # 설정이 더 커도 모델 상한을 넘지 않는다
        rules.clean_text("가" * (MAX_TEXT + 1), max_chars=10**6)


def test_check_kind_and_labels():
    assert rules.check_kind("bug") == "bug" and rules.check_kind("idea") == "idea"
    for bad in ("BUG", "", None, "other"):
        with pytest.raises(rules.FeedbackRejected) as caught:
            rules.check_kind(bad)
        assert caught.value.reason == "kind"
    assert rules.account_label("staff") == "직원"
    assert rules.account_label("guest") == "공용 계정"
    assert rules.account_label("admin") == "관리자"
    assert rules.account_kind("staff") == "staff"
    assert rules.account_kind("admin") == "admin"
    assert rules.account_kind("guest") == "guest"
    assert rules.account_kind("뭔지 모름") == "guest"  # 모르는 값은 가장 낮은 쪽


# ── mail_note ──────────────────────────────────────────────
def test_mail_subject_and_lines():
    note = rules.mail_note(view())
    assert note.subject == "[Research Studio] 오류 또는 건의 — ③ 초안 보기"
    assert note.lines[:6] == [
        "종류: 오류",
        "화면: ③ 초안 보기",
        "위치: /runs/:id/draft",
        "계정: 직원",
        "시각: 2026-12-20 12:00 (한국 시각)",
        "앱 버전: abc1234",
    ]
    assert "저장 단추를 눌러도 반응이 없습니다." in note.lines
    assert note.lines[-1] == rules.MAIL_FOOT
    assert rules.mail_note(view(account_kind="guest", kind="idea")).lines[:4:3] == [
        "종류: 건의",
        "계정: 공용 계정",
    ]


def test_mail_note_takes_only_the_view_without_owner():
    """메일 문구 함수는 소유자 키가 없는 값만 받는다 — 사번·소유자 키를 넘길 인자가 없다."""
    params = inspect.signature(rules.mail_note).parameters
    assert list(params) == ["view"]
    assert "owner" not in FeedbackView.model_fields
    with pytest.raises(ValidationError):
        FeedbackView(**{**view().model_dump(), "owner": "staff-0123456789ab"})
    with pytest.raises(ValidationError):
        FeedbackView(**{**view().model_dump(), "intake": "guest-e2e#0123"})
    report = FeedbackReport(
        **{"id": new_feedback_id(), **view().model_dump(), "owner": "staff-0123456789ab"}
    )
    body = "\n".join([*(n := rules.mail_note(report.view())).lines, n.subject])
    assert "staff-0123456789ab" not in body and "0123456789ab" not in body


def test_mail_note_strips_header_injection():
    bad = view(screen="초안\r\nBcc: someone@example.com", app_version="v1\r\nX: y")
    note = rules.mail_note(bad)
    assert "\r" not in note.subject and "\n" not in note.subject
    assert all("\n" not in line and "\r" not in line for line in note.lines)
    subject, body = notify_rules.admin_mail(note)
    assert "\n" not in subject and subject.startswith("[Research Studio] 오류 또는 건의 — ")


def test_mail_note_long_text_is_wrapped_and_cut_within_mail_limits():
    long_text = "\n".join(f"{i}번째 줄 " + "가" * 600 for i in range(40))
    note = rules.mail_note(view(text=long_text[:MAX_TEXT]))
    assert len(note.lines) <= MAX_MAIL_LINES
    assert all(len(line) <= MAX_MAIL_LINE for line in note.lines)
    many = "\n".join(f"줄 {i}" for i in range(60))
    lines = rules.mail_note(view(text=many)).lines
    assert rules.MAIL_MORE in lines and len(lines) <= MAX_MAIL_LINES


def test_inbox_title_has_no_text():
    title = rules.inbox_title(view(text="비밀스러운 지어낸 내용"))
    assert title == "오류 접수 — ③ 초안 보기" and "비밀" not in title


# ── 접수 간격 ──────────────────────────────────────────────
def ago(seconds: float) -> str:
    return (NOW - timedelta(seconds=seconds)).isoformat()


def test_intake_interval_boundary():
    assert rules.intake_block([], NOW, SET) is None
    assert rules.intake_block([ago(9.9)], NOW, SET) == "too_soon"
    assert rules.intake_block([ago(10)], NOW, SET) is None  # 딱 그 시각이면 받는다
    assert rules.intake_block([ago(3600), ago(5)], NOW, SET) == "too_soon"


def test_intake_daily_cap_counts_last_24_hours():
    three = [ago(100), ago(200), ago(300)]
    assert rules.intake_block(three, NOW, SET) == "daily_cap"
    assert rules.intake_block([ago(100), ago(200)], NOW, SET) is None
    older = [ago(100), ago(200), ago(24 * 3600)]  # 딱 24시간 전은 세지 않는다
    assert rules.intake_block(older, NOW, SET) is None


def test_intake_ignores_unreadable_and_future_times_for_spacing():
    assert rules.intake_block(["모름", ""], NOW, SET) is None
    future = (NOW + timedelta(seconds=5)).isoformat()
    assert rules.intake_block([future], NOW, SET) is None  # 시계가 뒤로 가도 막히지 않는다
    assert rules.intake_block([future, future, future], NOW, SET) == "daily_cap"
    assert (
        rules.intake_block([ago(1)], NOW, SET.model_copy(update={"min_interval_seconds": 0}))
        is None
    )


def test_guest_block_and_intake_key():
    cap = SET.model_copy(update={"guest_per_day": 2})
    assert rules.guest_block([ago(10)], NOW, cap) is None
    assert rules.guest_block([ago(10), ago(20)], NOW, cap) == "guest_cap"
    assert rules.guest_block([ago(10), ago(24 * 3600)], NOW, cap) is None
    assert rules.retry_after("guest_cap", cap) == 3600
    assert rules.intake_key("staff-0123456789ab", "staff", "s1") == "staff-0123456789ab"
    assert rules.intake_key("local", "admin", "s1") == "local"
    assert rules.intake_key("guest-e2e", "guest", None) == "guest-e2e"
    key = rules.intake_key("guest-e2e", "guest", "secret-session-value")
    assert key.startswith("guest-e2e#") and len(key) == len("guest-e2e#") + 16
    assert "secret" not in key and key != rules.intake_key("guest-e2e", "guest", "other")


def test_block_messages_match_the_rule():
    """하루 상한은 지난 24시간으로 센다 — '내일' 이 아니라 한 시간 뒤(Retry-After 3600)."""
    for reason in ("daily_cap", "guest_cap"):
        assert (
            "내일" not in rules.BLOCK_MESSAGES[reason]
            and "한 시간쯤" in rules.BLOCK_MESSAGES[reason]
        )
        assert rules.retry_after(reason, SET) == 3600


def test_retry_after():
    assert rules.retry_after("too_soon", SET) == 10
    assert rules.retry_after("too_soon", SET.model_copy(update={"min_interval_seconds": 0})) == 1
    assert rules.retry_after("daily_cap", SET) == 3600


def test_settings_reject_unknown_keys_and_bounds():
    with pytest.raises(ValidationError):
        rules.FeedbackSettings(typo=1)
    with pytest.raises(ValidationError):
        rules.FeedbackSettings(max_chars=MAX_TEXT + 1)


# ── 목록·건수 ──────────────────────────────────────────────
def report(at: str, kind="bug", **over) -> FeedbackReport:
    return FeedbackReport(
        **{
            "id": new_feedback_id(),
            **view(kind=kind, created_at=at).model_dump(),
            "owner": "x",
            **over,
        }
    )


def test_count_by_kind_uses_korean_dates_inclusive():
    rows = [
        report("2026-12-18T14:59:00+00:00"),  # 한국 12-18 23:59
        report("2026-12-18T15:00:00+00:00", kind="idea"),  # 한국 12-19 00:00
        report("2026-12-20T14:59:59+00:00"),  # 한국 12-20 23:59
        report("모름"),
    ]
    assert rules.count_by_kind(rows) == {"bug": 2, "idea": 1}
    assert rules.count_by_kind(rows, date(2026, 12, 19), date(2026, 12, 20)) == {
        "bug": 1,
        "idea": 1,
    }
    assert rules.count_by_kind(rows, until=date(2026, 12, 18)) == {"bug": 1, "idea": 0}
    assert rules.count_by_kind([], date(2026, 1, 1)) == {"bug": 0, "idea": 0}


def test_newest_first_and_ids():
    a, b, c = report("2026-12-19T00:00:00+00:00"), report("2026-12-20T00:00:00+00:00"), None
    c = report("2026-12-20T00:00:00+00:00", id="f-ffffffffffffffff")
    assert [r.id for r in rules.newest_first([a, b, c])] == [c.id, b.id, a.id]
    assert rules.is_feedback_id(new_feedback_id())
    assert not rules.is_feedback_id("f-xyz") and not rules.is_feedback_id(None)
    assert rules.trim([1, 2, 3], 2) == [2, 3] and rules.trim([1], 0) == []


def test_version_text():
    assert rules.version_text("abc1234") == "abc1234"
    assert rules.version_text("a\nb") == "a b"
    assert rules.version_text(None) == "" and len(rules.version_text("x" * 99)) == 40
