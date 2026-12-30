"""자료원 어댑터의 공통 뼈대 — 부르기(간격·robots.txt), 까닭 나누기, 글 읽기의 시간 몫.

자료원마다 `_find`(찾기)와 `_read`(한 건의 글)만 만든다. `find` 는 예외를 내지 않는다: 받은 데까지는
`items` 에, 끝까지 못 받은 까닭은 `failed` 에 함께 준다 — 0건과 연결 실패가 섞이지 않는다.
로그에는 자료원 이름과 까닭만 남긴다(제목·글·주소 없음).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar, Generic, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field

from rra.adapters.sources._base import (
    BlockedURL,
    FetchError,
    GuardedClient,
    RateLimited,
    RequestBudgetExceeded,
    Resolver,
    UnreachableHost,
    resolves_private,
)
from rra.adapters.sources.periodical._robots import Robots
from rra.adapters.sources.periodical._text import is_about
from rra.domain.models.periodical import FailReason, FoundItem, NewsItem, Period, SourceFind
from rra.domain.models.periodical_settings import FieldSpec, SourceSpec

logger = logging.getLogger("rra.sources.periodical")

# 앱·기관·과제를 알리지 않는 일반 이름
USER_AGENT = "periodical-digest/1.0"
ACCEPT = "text/html,application/xhtml+xml,application/xml,application/json;q=0.9,*/*;q=0.8"
ROBOTS_KEEP_SEC = 3600.0
_REFUSED = frozenset({401, 403, 407, 451})


class SourceOptions(BaseModel):
    """`sources[].options` 가운데 모든 어댑터가 읽는 것. 모르는 칸은 거절한다."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    interval_sec: float = Field(default=1.0, ge=0.1, le=60)  # 요청 사이 간격
    timeout_sec: float = Field(default=20, gt=0, le=120)  # 답 하나를 기다리는 시간
    max_items: int = Field(default=60, ge=1, le=1000)
    text_seconds: float = Field(default=40, ge=0, le=600)  # 글 읽기에 쓰는 시간의 몫
    text_chars: int = Field(default=8000, ge=200, le=50_000)
    # 낱말로 찾은 답은 제목·요약이 이 말을 뚜렷이 할 때만 싣는다(`_text.is_about`). 비면 안 거른다
    rail_words: tuple[str, ...] = ()
    lookalikes: tuple[str, ...] = ()  # 글자만 같은 다른 말
    skip_words: tuple[str, ...] = ()  # 제목에 있으면 뺀다


class Trouble(Exception):
    """이 자료원에서 더 받을 수 없다."""

    def __init__(self, reason: FailReason):
        super().__init__(reason)
        self.reason: FailReason = reason


def bad_answer() -> Trouble:
    """답은 왔으나 아는 모양이 아니다 — 쪽의 모양이 바뀌었거나 막는 안내가 왔다."""
    return Trouble("bad_answer")


def reason_of(exc: Exception) -> FailReason:
    if isinstance(exc, Trouble):
        return exc.reason
    if isinstance(exc, (RateLimited, RequestBudgetExceeded)):
        return "quota"
    if isinstance(exc, UnreachableHost):
        return "connection"
    if isinstance(exc, BlockedURL):  # 허용하지 않은 곳으로 넘겼다 — 자동 접근을 막는 안내가 많다
        return "refused"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, FetchError):
        if exc.transport:
            return "timeout" if exc.transport == "timeout" else "connection"
        if exc.status in _REFUSED:
            return "refused"
        if exc.status == 429:
            return "quota"
        return "connection" if (exc.status or 0) >= 500 else "bad_answer"
    return "bad_answer"


@dataclass
class Got:
    """찾는 동안 쌓이는 것 — 도중에 끊겨도 받은 데까지는 남는다."""

    items: list[FoundItem] = field(default_factory=list)
    capped: bool = False


Params = dict[str, Any] | list[tuple[str, str]] | None
O = TypeVar("O", bound=SourceOptions)  # noqa: E741 — 옵션 모델


class PeriodicalSource(Generic[O]):  # noqa: UP046 — 다른 모듈과 같은 TypeVar 표기
    Options: ClassVar[type[SourceOptions]] = SourceOptions
    hosts: ClassVar[tuple[str, ...]] = ()
    # 누리집은 robots.txt 를 먼저 본다. 이용 신청으로 쓰는 API 전용 주소는 보지 않는다
    check_robots: ClassVar[bool] = True

    def __init__(
        self,
        spec: SourceSpec,
        *,
        allowed: Iterable[str],
        seconds: float = 90,  # 한 번 찾는 데 쓰는 시간 — 설정 `find.seconds_per_source`
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = resolves_private,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.id = spec.id
        self.label = spec.label
        self.lanes = tuple(spec.lanes)
        self.options: O = self.Options.model_validate(spec.options)  # type: ignore[assignment]
        self.seconds = seconds
        self._clock = clock
        # 허용 도메인(config/security.yaml) 가운데 이 자료원의 것만 — 넘겨받는 주소도 여기서 걸린다
        self.client = GuardedClient(
            set(allowed) & set(self.hosts),
            timeout=self.options.timeout_sec,
            max_response_bytes=self._max_response_bytes(),
            rate_limit=1.0 / self.options.interval_sec,
            retries=1,
            backoff_sec=2.0,
            max_backoff_sec=10.0,
            transport=transport,
            resolver=resolver,
            sleep=sleep,
            clock=clock,
            user_agent=USER_AGENT,
            accept=ACCEPT,
            check_hop=self._hop,
        )
        self._asking: tuple[str, Robots] | None = None  # 지금 묻는 곳과 그 robots.txt
        self._turn = asyncio.Lock()  # 한 자료원에는 한 번에 하나씩만 묻는다
        self._robots: dict[str, tuple[float, Robots]] = {}

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.id})"

    def _max_response_bytes(self) -> int:
        return 20 * 1024 * 1024

    async def aclose(self) -> None:
        await self.client.aclose()

    # ── 포트 ──
    async def find(self, lane: str, period: Period, fields: Sequence[FieldSpec]) -> SourceFind:
        if lane not in self.lanes:
            return SourceFind()
        got, reason = Got(), None
        try:
            # 바깥에서 끊으면 받은 목록까지 사라진다 — 여기서 끊고 `got` 에 쌓인 것을 돌려준다
            async with asyncio.timeout(self.seconds):
                await self._find(lane, period, fields, got)
        except Exception as exc:  # 까닭을 나눠 알린다. 취소(CancelledError)는 그대로 올라간다
            reason = reason_of(exc)
            logger.warning(
                "periodical.find_failed source=%s why=%s err=%s",
                self.id,
                reason,
                type(exc).__name__,
            )
        rows = got.items[: self.options.max_items]
        return SourceFind(
            items=rows,
            asked=[self.id],
            failed=[{"source": self.id, "reason": reason}] if reason else [],
            capped=[self.id] if got.capped or len(got.items) > len(rows) else [],
        )

    async def read(self, item: NewsItem) -> str:
        if item.source != self.id:
            return ""
        try:
            return await self._read(item.url)
        except Exception as exc:
            logger.warning("periodical.read_failed source=%s why=%s", self.id, reason_of(exc))
            return ""

    # ── 자료원마다 ──
    async def _find(self, lane: str, period: Period, fields: Sequence[FieldSpec], got: Got) -> None:
        raise NotImplementedError

    async def _read(self, url: str) -> str:
        raise NotImplementedError

    # ── 도구 ──
    def item(self, lane: str, **values) -> FoundItem:
        return FoundItem(source=self.id, lane=lane, **{"outlet": self.label, **values})

    def about_rail(self, title: str, body: str) -> bool:
        o = self.options
        return not o.rail_words or is_about(title, body, o.rail_words, o.lookalikes)

    async def get(self, url: str, params: Params = None) -> bytes:
        """간격을 지키고 robots.txt 를 본 뒤 받는다."""
        async with self._turn:
            if self.check_robots:
                host = urlsplit(url).hostname or ""
                rules = await self._rules(host)
                if not rules.allowed(str(httpx.URL(url, params=params) if params else url)):
                    raise Trouble("refused")
                self._asking = (host, rules)
            try:
                _headers, body, _url = await self.client.get_raw(url, params)
            finally:
                self._asking = None
            return body

    def _hop(self, url: str) -> None:
        """넘겨받은 주소도 robots.txt 가 막은 자리면 가지 않는다. 규칙을 읽지 않은 다른 곳도."""
        if self._asking is None:  # robots.txt 자체이거나, robots.txt 를 보지 않는 API
            return
        host, rules = self._asking
        if urlsplit(url).hostname != host or not rules.allowed(url):
            raise Trouble("refused")

    async def html(self, url: str, params: Params = None) -> str:
        return (await self.get(url, params)).decode("utf-8", "replace")

    async def json(self, url: str, params: Params = None) -> dict[str, Any]:
        body = await self.get(url, params)  # BlockedURL 도 ValueError 라 아래와 한데 묶지 않는다
        try:
            data = json.loads(body)
        except ValueError:
            raise bad_answer() from None
        if not isinstance(data, dict):
            raise bad_answer()
        return data

    async def _rules(self, host: str) -> Robots:
        kept = self._robots.get(host)
        if kept and self._clock() - kept[0] < ROBOTS_KEEP_SEC:
            return kept[1]
        try:
            _h, body, _u = await self.client.get_raw(f"https://{host}/robots.txt")
            text = body.decode("utf-8", "replace")
        except FetchError as exc:
            # 파일이 없으면 막지 않은 것이다. 그 밖에 읽지 못하면 허용으로 보지 않는다
            if exc.status not in (404, 410):
                raise
            text = ""
        rules = Robots(text, user_agent=USER_AGENT)
        if rules.delay:
            self.client.min_interval = max(self.client.min_interval, rules.delay)
        self._robots[host] = (self._clock(), rules)
        return rules

    async def fill_texts(
        self, got: Got, *, last: Callable[[FoundItem], bool] | None = None
    ) -> None:
        """찾은 것마다 글을 읽어 채운다 — 정한 시간까지만. 못 읽은 것은 글 없이 남고, 고른 뒤
        `read` 로 다시 읽는다. 한 건을 못 읽어도 나머지는 이어 가지만, 막히거나 한도에 닿으면
        더 두드리지 않는다. `last` 가 참인 것은 나중에 읽는다."""
        end = self._clock() + self.options.text_seconds
        order = range(min(len(got.items), self.options.max_items))
        if last is not None:
            order = sorted(order, key=lambda i: last(got.items[i]))
        for i in order:
            left = end - self._clock()
            if left <= 0:
                logger.info("periodical.text_time_over source=%s", self.id)
                return
            try:
                async with asyncio.timeout(left):
                    text = await self._read(got.items[i].url)
            except Exception as exc:
                why = reason_of(exc)
                logger.warning("periodical.text_failed source=%s why=%s", self.id, why)
                if why in ("refused", "quota"):
                    return
                continue
            got.items[i] = got.items[i].model_copy(update={"text": text})


def inside(item: FoundItem, period: Period) -> bool:
    """날짜를 아는데 기간 밖이면 거짓. 날짜를 모르는 것은 남겨 규칙이 세게 한다."""
    d = item.published
    return d.value is None or d.precision != "day" or period.start <= d.value <= period.end


def feed_is_short(items: Sequence[FoundItem], period: Period) -> bool:
    """가장 오래된 줄이 기간의 첫날보다 뒤면, 새 글 목록이 기간을 다 덮지 못한 것이다."""
    days = [i.published.value for i in items if i.published.value]
    return bool(days) and min(days) > period.start
