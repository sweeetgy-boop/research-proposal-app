"""지금 시각·오늘 날짜·임의 번호 (ADR 0139) — 안쪽 층은 만들지 않고 조립이 넣어 준 것을 부른다.

구현은 `adapters/system`. 시험은 정해진 값을 내는 함수를 넣는다. 걸린 시간을 재는
`time.monotonic`·`time.perf_counter` 는 시각이 아니므로(날짜를 알 수 없고 견주기만 한다) 여기 없다.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Protocol, runtime_checkable


@runtime_checkable
class Clock(Protocol):
    """지금 시각. 시간대가 있는지(UTC)·없는지(서버의 벽시계)는 받는 쪽의 인자 설명에 적는다."""

    def __call__(self) -> datetime: ...


@runtime_checkable
class Today(Protocol):
    """서버의 오늘 날짜."""

    def __call__(self) -> date: ...


@runtime_checkable
class Stamp(Protocol):
    """기록에 적는 지금 시각 — UTC ISO 문자열 `2026-12-30T01:02:03+00:00`."""

    def __call__(self) -> str: ...


@runtime_checkable
class UnixTime(Protocol):
    """지금 시각 — 1970년부터의 초."""

    def __call__(self) -> float: ...


@runtime_checkable
class NewToken(Protocol):
    """추측할 수 없는 임의 글자 — 소문자 16진수 `2 × size` 자."""

    def __call__(self, size: int) -> str: ...
