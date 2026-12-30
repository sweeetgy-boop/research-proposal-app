"""서버의 시계와 임의 번호 (ADR 0139) — `ports/clock` 의 구현. 조립이 유스케이스·서비스에 넣는다."""

from __future__ import annotations

import secrets
import time
from datetime import UTC, date, datetime, timedelta, timezone

__all__ = [
    "korea_today",
    "local_now",
    "local_now_with_zone",
    "new_token",
    "today",
    "unix_time",
    "utc_now",
    "utc_stamp",
    "utc_stamp_exact",
]


def utc_now() -> datetime:
    return datetime.now(UTC)


def local_now() -> datetime:
    """서버의 벽시계 — 시간대 표시가 없다(백업 사본 이름처럼 사람이 읽는 시각)."""
    return datetime.now()


def local_now_with_zone() -> datetime:
    return datetime.now().astimezone()


def today() -> date:
    return datetime.now().date()


def korea_today() -> date:
    """한국의 오늘 — 서버의 시간대와 관계없다(정기 보고서의 기간)."""
    return utc_now().astimezone(timezone(timedelta(hours=9))).date()


def utc_stamp() -> str:
    """`2026-12-30T01:02:03+00:00` — 초까지."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def utc_stamp_exact() -> str:
    """마이크로초까지 — 알림의 읽은 시각."""
    return datetime.now(UTC).isoformat()


def unix_time() -> float:
    return time.time()


def new_token(size: int) -> str:
    return secrets.token_hex(size)
