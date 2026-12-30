"""C. 아웃바운드 허용목록 + 7. 원본 캐시.

모든 소스 어댑터는 네트워크를 `GuardedClient` 로만 쓴다. 요청마다(리다이렉트 hop 포함)
`check_url()` 을 통과해야 한다:

- https 만, userinfo 금지, 기본 포트(443) 만
- 호스트가 config/security.yaml 의 allowed_domains 에 정확히 일치
- 호스트가 사설·루프백·링크로컬로 해석되면 거부 (해석 실패도 거부)

알려진 한계: DNS 검사 시점과 실제 연결 시점 사이의 rebinding 은 막지 못한다.
허용목록이 공개 API 도메인뿐이라 수용하고, 대신 리다이렉트는 hop 마다 다시 검사한다.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import socket
import time
from collections.abc import Awaitable, Callable, Iterable
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

# D: httpx·httpcore 는 INFO 레벨에서 요청 URL 을 통째로 로그에 남긴다 (쿼리스트링의 키 포함).
# 애플리케이션 로그 설정과 무관하게 WARNING 미만은 내보내지 않도록 고정한다.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

# 쿼리스트링에 실리는 비밀. 오류 메시지·캐시 키에서 제거된다 (대소문자 무시).
SECRET_PARAMS = {
    "key",
    "apikey",
    "api_key",
    "servicekey",
    "accesskey",
    "token",
    "client_id",
    "accounts",
    "refreshtoken",
    "apprvkey",  # ScienceON · NTIS (Step 7)
}
PRIVATE_NETS = [
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
]
USER_AGENT = "rra/0.1"
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})

# httpcore(1.0.x) 는 요청을 보내는 길(`_send_event`)에서 h11 의 LocalProtocolError 를 감싸지
# 않는다 — 풀에서 꺼낸 연결이 이미 깨진 상태(ERROR·엇갈린 사이클)면 httpx.TransportError 가 아닌
# h11 예외가 그대로 올라온다(2026-11-05 운영 OpenAlex `err=LocalProtocolError`). httpcore 는 그
# 연결을 닫으므로 전송 오류와 같이 새 연결로 재시도한다.
try:
    import h11 as _h11

    TRANSPORT_ERRORS: tuple[type[BaseException], ...] = (
        httpx.TransportError,
        _h11.LocalProtocolError,
    )
except ImportError:  # pragma: no cover - h11 은 httpx 의 의존성
    TRANSPORT_ERRORS = (httpx.TransportError,)
DEFAULT_TIMEOUT = httpx.Timeout(10.0, read=30.0)

Resolver = Callable[[str], bool]


class BlockedURL(ValueError):
    """허용목록·SSRF 규칙 위반. 재시도하지 않는다."""


class UnreachableHost(BlockedURL):
    """이름이 풀리지 않거나 사설 주소로 풀린다 — 접속이 끊겼을 때도 여기로 온다."""


class FetchError(RuntimeError):
    """상태 코드·크기·형식 오류. 메시지에는 비밀 제거된 URL 만 넣는다 (D).

    `status` 는 받은 상태 코드, `transport` 는 답을 받지 못한 까닭("timeout"·"connection") —
    둘 다 없으면 답은 받았으나 쓸 수 없는 것이다(형식·크기)."""

    def __init__(self, message: str = "", *, status: int | None = None, transport: str = ""):
        super().__init__(message)
        self.status = status
        self.transport = transport


class RateLimited(FetchError):
    """429 재시도를 다 썼거나 서버가 상한보다 긴 대기(Retry-After)를 요구했다.

    더 두드리지 않는다 — 호출자는 이 소스 수집을 멈춘다.
    """


class RequestBudgetExceeded(FetchError):
    """이 클라이언트에 허용된 요청 수(run 당 예산)를 다 썼다. 수집을 멈추라는 신호."""


def strip_secrets(url: str) -> str:
    p = urlsplit(url)
    q = [
        (k, v)
        for k, v in parse_qsl(p.query, keep_blank_values=True)
        if k.lower() not in SECRET_PARAMS
    ]
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), ""))


def cache_key(url: str) -> str:
    return hashlib.sha256(strip_secrets(url).encode()).hexdigest()


def host_allowed(url: str, allowed: set[str]) -> bool:
    host = urlsplit(url).hostname or ""
    return host in allowed


def _is_private_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 → 127.0.0.1
    return any(ip in n for n in PRIVATE_NETS)


def resolves_private(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):
        return True
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return True
        if _is_private_ip(ip):
            return True
    return False


def check_url(url: str, allowed: set[str], *, resolver: Resolver = resolves_private) -> str:
    """요청 직전 단일 관문. 통과하면 url 을 그대로 돌려주고, 아니면 BlockedURL."""
    safe = strip_secrets(url)
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise BlockedURL(f"https 만 허용합니다: {safe}")
    if parts.username is not None or parts.password is not None:
        raise BlockedURL(f"URL 에 userinfo 를 넣을 수 없습니다: {safe}")
    try:
        port = parts.port
    except ValueError as exc:
        raise BlockedURL(f"잘못된 포트: {safe}") from exc
    if port not in (None, 443):
        raise BlockedURL(f"443 외 포트는 허용하지 않습니다: {safe}")
    if not host_allowed(url, allowed):
        raise BlockedURL(f"허용목록에 없는 호스트입니다: {safe}")
    if resolver(parts.hostname or ""):
        raise UnreachableHost(f"사설·루프백 주소로 해석되는 호스트입니다: {safe}")
    return url


class GuardedClient:
    """허용목록 강제 httpx 클라이언트. 리다이렉트는 직접 따라가며 hop 마다 check_url()."""

    def __init__(
        self,
        allowed: Iterable[str],
        *,
        timeout: httpx.Timeout | float = DEFAULT_TIMEOUT,
        max_redirects: int = 3,
        max_response_bytes: int = 20 * 1024 * 1024,
        rate_limit: float | None = None,
        max_requests: int | None = None,
        retries: int = 3,
        backoff_sec: float = 0.5,
        max_backoff_sec: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = resolves_private,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        user_agent: str = USER_AGENT,
        accept: str = "application/json",
        check_hop: Callable[[str], None] | None = None,
    ):
        """`check_hop` 은 넘겨받은 주소로 가기 전에 부른다 — 막으려면 예외를 낸다(robots.txt 등)."""
        self._check_hop = check_hop
        self.allowed = {d.strip().lower().rstrip(".") for d in allowed if d.strip()}
        self.max_redirects = max_redirects
        self.max_response_bytes = max_response_bytes
        self.min_interval = 1.0 / rate_limit if rate_limit else 0.0
        self.max_requests = max_requests
        self.requests_made = 0  # 실제로 보낸 HTTP 요청 수 (리다이렉트 hop·재시도 포함)
        self.retries = retries
        self.backoff_sec = backoff_sec
        self.max_backoff_sec = max_backoff_sec
        self._resolver = resolver
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None
        self._client = httpx.AsyncClient(
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
            headers={"User-Agent": user_agent, "Accept": accept},
        )

    def __repr__(self) -> str:
        return f"GuardedClient(allowed={sorted(self.allowed)!r})"

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> GuardedClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        headers, body, safe = await self._get(url, params)
        ctype = headers.get("content-type", "").split(";")[0].strip().lower()
        if ctype != "application/json" and not ctype.endswith("+json"):
            raise FetchError(f"JSON 이 아닌 응답({ctype or '없음'}): {safe}")
        try:
            return json.loads(body)
        except ValueError as exc:
            raise FetchError(f"JSON 파싱 실패: {safe}") from exc

    async def get_raw(
        self, url: str, params: dict[str, Any] | None = None
    ) -> tuple[dict[str, str], bytes, str]:
        """HTML·파일 공용 GET — (응답 헤더(소문자 키), 본문, 비밀 제거된 최종 URL).

        content-type 검사는 호출자가 한다 (웹 페이지 크롤러처럼 여러 형식을 받는 어댑터용).
        크기 상한·허용목록·리다이렉트 검사는 get_json 과 같다."""
        headers, body, safe = await self._get(url, params)
        return {k.lower(): v for k, v in headers.items()}, body, safe

    async def post_form(
        self, url: str, data: dict[str, Any], *, accept: str | None = None
    ) -> tuple[dict[str, str], bytes, str]:
        """공개 검색 폼(POST, application/x-www-form-urlencoded) — 목록 조회 전용 (IRIS 사업공고
        등).

        허용목록·크기 상한·재시도·간격은 GET 과 같다. 비밀은 보내지 않는다(폼 값은 검색 조건만)."""
        headers = {"Accept": accept} if accept else None
        hdrs, body, safe = await self._get(
            url, None, headers=headers, method="POST", content=urlencode(data).encode()
        )
        return {k.lower(): v for k, v in hdrs.items()}, body, safe

    async def get_bytes(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        *,
        accept_types: Iterable[str],
    ) -> bytes:
        """파일 다운로드. content-type 이 accept_types 에 없으면 FetchError. 크기 상한 동일.

        Accept 헤더도 accept_types 로 보낸다 (application/json 만 보내면 XML API 가 406 을 준다).
        """
        accepted = {t.lower() for t in accept_types}
        accept = ", ".join(sorted(accepted)) + ", */*;q=0.1"
        headers, body, safe = await self._get(url, params, headers={"Accept": accept})
        ctype = headers.get("content-type", "").split(";")[0].strip().lower()
        if ctype not in accepted:
            raise FetchError(f"허용되지 않은 content-type({ctype or '없음'}): {safe}")
        return body

    async def _get(
        self,
        url: str,
        params: dict[str, Any] | None,
        *,
        headers: dict[str, str] | None = None,
        method: str = "GET",
        content: bytes | None = None,
    ) -> tuple[httpx.Headers, bytes, str]:
        """재시도·상태 코드 처리 공통 경로. (헤더, 본문, 비밀 제거된 최종 URL)."""
        target = httpx.URL(url, params=params) if params else httpx.URL(url)
        attempt = 0
        while True:
            try:
                status, headers, body, final = await self._fetch(
                    target, headers, method=method, content=content
                )
            except TRANSPORT_ERRORS as exc:
                if attempt >= self.retries:
                    safe = strip_secrets(str(target))
                    why = "timeout" if isinstance(exc, httpx.TimeoutException) else "connection"
                    raise FetchError(f"{type(exc).__name__}: {safe}", transport=why) from None
                await self._sleep(self._retry_delay(attempt, None))
                attempt += 1
                continue
            safe = strip_secrets(str(final))
            if status == 429:
                wait = _retry_after_seconds(headers.get("retry-after"))
                if wait is not None and wait > self.max_backoff_sec:
                    raise RateLimited(f"HTTP 429, Retry-After {wait:.0f}s > 상한: {safe}")
                if attempt >= self.retries:
                    raise RateLimited(f"HTTP 429, 재시도 {self.retries}회 소진: {safe}")
            if status in RETRY_STATUS and attempt < self.retries:
                await self._sleep(self._retry_delay(attempt, headers.get("retry-after")))
                attempt += 1
                continue
            if status != 200:
                raise FetchError(f"HTTP {status}: {safe}", status=status)
            return headers, body, safe

    async def _fetch(
        self,
        target: httpx.URL,
        headers: dict[str, str] | None = None,
        *,
        method: str = "GET",
        content: bytes | None = None,
    ) -> tuple[int, httpx.Headers, bytes, httpx.URL]:
        for _ in range(self.max_redirects + 1):
            check_url(str(target), self.allowed, resolver=self._resolver)
            if self.max_requests is not None and self.requests_made >= self.max_requests:
                raise RequestBudgetExceeded(
                    f"요청 예산 {self.max_requests}회를 다 썼습니다: {strip_secrets(str(target))}"
                )
            await self._throttle()
            self.requests_made += 1
            req_headers = dict(headers or {})
            if method == "POST":
                req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
            async with self._client.stream(
                method, target, headers=req_headers or None, content=content
            ) as resp:
                if resp.has_redirect_location:
                    target = target.join(resp.headers["location"])
                    if self._check_hop is not None:
                        self._check_hop(str(target))
                    method, content = "GET", None  # 리다이렉트 뒤는 GET (폼은 다시 보내지 않음)
                    continue  # 다음 hop 도 check_url 을 다시 거친다
                body = await self._read_capped(resp, target)
                return resp.status_code, resp.headers, body, target
        safe = strip_secrets(str(target))
        raise BlockedURL(f"리다이렉트가 {self.max_redirects}회를 넘었습니다: {safe}")

    async def _read_capped(self, resp: httpx.Response, target: httpx.URL) -> bytes:
        declared = resp.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > self.max_response_bytes:
            raise FetchError(f"응답이 상한을 넘습니다: {strip_secrets(str(target))}")
        buf = bytearray()
        async for part in resp.aiter_bytes():  # 압축 해제 후 크기 기준
            buf.extend(part)
            if len(buf) > self.max_response_bytes:
                raise FetchError(f"응답이 상한을 넘습니다: {strip_secrets(str(target))}")
        return bytes(buf)

    async def _throttle(self) -> None:
        if self.min_interval and self._last_request is not None:
            wait = self._last_request + self.min_interval - self._clock()
            if wait > 0:
                await self._sleep(wait)
        self._last_request = self._clock()

    def _retry_delay(self, attempt: int, retry_after: str | None) -> float:
        wait = _retry_after_seconds(retry_after)
        if wait is not None:
            return min(wait, self.max_backoff_sec)
        return min(self.backoff_sec * (2**attempt), self.max_backoff_sec)


def _retry_after_seconds(value: str | None) -> float | None:
    """Retry-After 의 초 단위 값. HTTP-date 형식·이상한 값은 None (기본 백오프 사용)."""
    text = (value or "").strip()
    return float(text) if text.isdigit() else None
