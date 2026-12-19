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


def test_usage_log_is_due_every_fifty_calls_and_carries_no_identity():
    """상한 없이 세기만 할 때(ADR 0070): 50 의 배수마다 한 줄, 숫자만."""
    assert [n for n in range(0, 151) if guest_cap.usage_log_due(n)] == [50, 100, 150]
    assert not guest_cap.usage_log_due(50, every=0)
    assert guest_cap.usage_log_line(100) == "api.guest.ai_usage count=100"


# ── 새 기능 경로의 규약 (ADR 0092) — 표를 고치지 않고 경로의 `ai` 구간으로 나눈다 ──
@pytest.mark.parametrize(
    "path",
    [
        "/v1/trends/ai/report",
        "/v1/docs/d-aaaaaaaaaaaa/ai/draft",
        "/v1/feasibility/ai",
        "/v1/projects/p-aaaaaaaaaaaa/ai/summary/",
        "/v1/patents/prior-art/ai/search",
    ],
)
def test_feature_posts_with_an_ai_segment_are_counted(path):
    assert guest_cap.feature_post(path) == "ai"
    assert guest_cap.is_ai_call("POST", path) and not guest_cap.is_plain_post(path)
    assert guest_cap.counts("guest", "POST", path) and not guest_cap.counts("staff", "POST", path)
    assert not guest_cap.is_ai_call("GET", path)


@pytest.mark.parametrize(
    "path",
    [
        "/v1/projects",
        "/v1/projects/p-aaaaaaaaaaaa/docs",
        "/v1/docs/d-aaaaaaaaaaaa",
        "/v1/notifications/n1/read",
        "/v1/feedback",
        "/v1/shares/s1/comments",
        "/v1/trends/aid",  # `ai` 로 시작할 뿐인 구간은 AI 구간이 아니다
        "/v1/promo/kai/x",
        "/v1/admin/overview/",
    ],
)
def test_feature_posts_without_an_ai_segment_are_plain(path):
    assert guest_cap.feature_post(path) == "plain"
    assert guest_cap.is_plain_post(path) and not guest_cap.is_ai_call("POST", path)
    assert not guest_cap.counts("guest", "POST", path)


@pytest.mark.parametrize(
    "path",
    ["/v1/nope", "/v1/nope/ai/x", "/v2/projects", "/v1/projectsx", "/x/v1/trends/ai", "/v1"],
)
def test_paths_outside_the_feature_prefixes_are_not_classified_by_the_rule(path):
    assert guest_cap.feature_post(path) is None
    assert not guest_cap.is_ai_call("POST", path) and not guest_cap.is_plain_post(path)


def test_the_rule_does_not_change_existing_classifications():
    """종전 표의 경로는 규약 밖이다 — `/v1/runs/{id}/feedback` 은 `/v1/feedback` 이 아니다."""
    assert guest_cap.feature_post("/v1/runs/abc-123/feedback") is None
    assert guest_cap.is_plain_post("/v1/runs/abc-123/feedback")
    assert guest_cap.feature_post("/v1/precheck") is None and guest_cap.is_ai_call(
        "POST", "/v1/precheck"
    )
    assert set(guest_cap.FEATURE_PREFIXES) >= {"projects", "docs", "forms", "trends", "patents"}
    assert not {"runs", "precheck", "ideas", "session", "search", "photos"} & set(
        guest_cap.FEATURE_PREFIXES
    )
