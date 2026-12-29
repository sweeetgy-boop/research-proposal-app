"""서버의 시계·임의 번호 (ADR 0139) — 꼴은 저장된 기록·파일 이름·번호 검사가 기대는 것이다."""

import re
import time
from datetime import UTC, date, datetime, timedelta

from rra.adapters import system
from rra.application.ports.clock import Clock, NewToken, Stamp, Today, UnixTime

SOON = timedelta(seconds=5)


def test_times_are_now():
    assert isinstance(system.utc_now, Clock) and isinstance(system.today, Today)
    assert isinstance(system.utc_stamp, Stamp) and isinstance(system.unix_time, UnixTime)
    now = datetime.now(UTC)
    assert system.utc_now().tzinfo is UTC and abs(system.utc_now() - now) < SOON
    assert system.local_now().tzinfo is None and abs(system.local_now() - datetime.now()) < SOON
    zoned = system.local_now_with_zone()
    assert zoned.utcoffset() == datetime.now().astimezone().utcoffset() and abs(zoned - now) < SOON
    assert system.today() in (date.today(), date.today() - timedelta(days=1))
    assert abs(system.unix_time() - time.time()) < 5


def test_stamps():
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", system.utc_stamp())
    assert re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{6})?\+00:00", system.utc_stamp_exact()
    )
    assert any("." in system.utc_stamp_exact() for _ in range(5))
    for stamp in (system.utc_stamp, system.utc_stamp_exact):
        assert abs(datetime.fromisoformat(stamp()) - datetime.now(UTC)) < SOON


def test_tokens_are_hex_and_never_repeat():
    assert isinstance(system.new_token, NewToken)
    assert re.fullmatch(r"[0-9a-f]{12}", system.new_token(6))
    assert len({system.new_token(6) for _ in range(500)}) == 500
