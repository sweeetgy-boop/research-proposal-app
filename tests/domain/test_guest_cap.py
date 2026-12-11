"""공용 계정 하루 AI 호출 상한 — 무엇을 세는가 (ADR 0069)."""

import pytest

from rra.domain.rules import guest_cap


@pytest.mark.parametrize(
    "path",
    [
        "/v1/precheck",
        "/v1/precheck/judgment",
        "/v1/precheck/recommendations",
        "/v1/precheck/recommendations/more",
        "/v1/precheck/recommendations/stream",
        "/v1/ideas/diagnose",
        "/v1/runs",
        "/v1/runs/abc-123/final-review",
        "/v1/runs/abc-123/regenerate",
        "/v1/runs/abc-123/figures",
        "/v1/runs/abc-123/figures/f1",
        "/v1/runs/abc-123/sections/objective/rewrite",
        "/v1/runs/abc-123/local-review/s1/retry",
    ],
)
def test_ai_calls_are_counted_for_guest_only(path):
    assert guest_cap.is_ai_call("POST", path) and not guest_cap.is_plain_post(path)
    assert guest_cap.counts("guest", "POST", path)
    assert not guest_cap.counts("staff", "POST", path)
    assert not guest_cap.counts("admin", "POST", path)
    assert not guest_cap.counts(None, "POST", path)
    assert not guest_cap.counts("guest", "GET", path)  # 읽기는 세지 않는다


@pytest.mark.parametrize(
    "path",
    [
        "/v1/session",
        "/v1/search",
        "/v1/precheck/choices",
        "/v1/precheck/recommendations/r1/apply",
        "/v1/runs/abc-123/edits",
        "/v1/runs/abc-123/versions",
        "/v1/runs/abc-123/finalize",
        "/v1/runs/abc-123/final-review/cancel",
        "/v1/runs/abc-123/sections/objective/rewrite/apply",
        "/v1/runs/abc-123/local-review/s1/apply",
    ],
)
def test_saving_and_reading_requests_are_not_counted(path):
    assert guest_cap.is_plain_post(path) and not guest_cap.is_ai_call("POST", path)
    assert not guest_cap.counts("guest", "POST", path)


def test_message_and_log_line_carry_no_identity():
    assert "사번" in guest_cap.CAP_MESSAGE and "한도" in guest_cap.CAP_MESSAGE
    assert guest_cap.cap_log_line(100) == "api.guest.ai_cap reached limit=100"
