"""한국의 오늘 — 서버의 시간대와 관계없다 (ADR 0147)."""

from datetime import UTC, date, datetime

from rra.adapters import system


def test_korea_is_already_on_the_next_day(monkeypatch):
    at = datetime(2027, 1, 31, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(system, "utc_now", lambda: at)
    assert system.korea_today() == date(2027, 2, 1)
    monkeypatch.setattr(system, "utc_now", lambda: at.replace(hour=14, minute=59))
    assert system.korea_today() == date(2027, 1, 31)
