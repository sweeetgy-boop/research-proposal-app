from __future__ import annotations

import logging
import re
import secrets
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from http.cookies import SimpleCookie
from typing import Any

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from rra.adapters.security.client_ip import access_user_hash, client_ip
from rra.adapters.security.sessions import COOKIE_NAME, CSRF_HEADER, SessionStore
from rra.domain.rules import guest_cap
from rra.domain.rules.auth_policy import LoginGuard, admin_principal, lock_log_lines, lockout_ip

log = logging.getLogger("rra.api.auth")

AUTH_HEADER = "x-rra-token"  # 또는 Authorization: Bearer <token>
# API 응답: 아무것도 싣지 않는다. SPA(web/dist) 응답: 같은 출처의 스크립트·스타일만, 인라인 없음.
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
SPA_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
    "form-action 'self'"
)
# 앱이 만든 온전한 HTML 쪽 — 우리 화면의 iframe 안에서 본다(ADR 0147). 이 주소의 200 응답만 다르다.
# 스크립트·바깥 주소·양식을 막고, 새 창으로 열어도 sandbox 라 앱의 쿠키·저장소에 닿지 못한다.
PAGES_PATH = re.compile(r"/v1/periodicals/[a-z]+-\d+/pages")
PAGES_HEADERS: dict[str, str] = {
    "content-security-policy": (
        "default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:; "
        "frame-ancestors 'self'; base-uri 'none'; form-action 'none'; "
        "sandbox allow-popups allow-popups-to-escape-sandbox"
    ),
    "x-frame-options": "SAMEORIGIN",
}
SECURITY_HEADERS: dict[str, str] = {
    "content-security-policy": API_CSP,
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "x-content-type-options": "nosniff",
    "cache-control": "no-store",
}
# 로그아웃이 끝난 응답에만 — 브라우저가 이 주소의 저장소와 캐시를 지운다 (ADR 0142).
# 쿠키는 응답이 따로 지운다("cookies" 는 이웃 하위 도메인의 쿠키까지 지울 수 있어 넣지 않는다).
# https·localhost 에서만 듣고 모르는 브라우저는 무시한다 — 화면의 창 비우기를 대신하지 않는다.
LOGOUT_HEADERS: dict[str, str] = {"clear-site-data": '"cache", "storage"'}
SESSION_PATH = "/v1/session"
API_PREFIXES = ("/v1", "/healthz")
DEFAULT_MAX_BODY = 64 * 1024
PROBLEM_JSON = "application/problem+json"
STATE_CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_ORIGIN_DETAIL = "허용되지 않은 출처(Origin)입니다."


def problem(
    status: int,
    detail: str,
    *,
    headers: dict[str, str] | None = None,
    code: str | None = None,
) -> JSONResponse:
    """RFC 9457 problem+json. 한국어 detail. 미들웨어·앱이 같은 모양을 쓴다. code 는 화면이 갈래를
    나눌 때만 (예: 사진 올리기 photo_too_large)."""
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": _TITLES.get(status, "오류"),
        "status": status,
        "detail": detail,
    }
    if code:
        body["code"] = code
    return JSONResponse(
        body,
        status_code=status,
        headers=headers,
        media_type=PROBLEM_JSON,
    )


_TITLES = {
    400: "잘못된 요청",
    401: "인증 필요",
    403: "권한 없음",
    404: "없음",
    409: "상태 충돌",
    411: "본문 길이 필요",
    413: "본문 너무 큼",
    422: "입력 오류",
    429: "요청 과다",
    503: "사용 불가",
}


def _cookie(scope: Scope, name: str) -> str | None:
    raw = _header(scope, "cookie")
    if not raw:
        return None
    jar: SimpleCookie = SimpleCookie()
    try:
        jar.load(raw)
    except Exception:  # 깨진 쿠키 헤더 — 없는 것으로 본다
        return None
    morsel = jar.get(name)
    return morsel.value if morsel else None


def _header(scope: Scope, name: str) -> str | None:
    target = name.lower().encode("latin-1")
    for key, value in scope.get("headers") or []:
        if key.lower() == target:
            return value.decode("latin-1")
    return None


def normalize_origin(value: str | None) -> str:
    """출처 비교용 정규화: 소문자, 양끝 공백·끝 슬래시 제거."""
    return (value or "").strip().lower().rstrip("/")


def origin_allowed(scope: Scope, public_origin: str = "") -> bool:
    """브라우저 Origin 헤더 검사 (쿠키 인증의 상태 변경 요청·로그인).

    Origin 이 없으면 통과(브라우저 밖 클라이언트·CSRF 토큰이 따로 막는다). 있으면 요청 Host 와 같은
    출처(http·https) 또는 설정의 public_origin(역프록시 공개 주소)만 허용한다. "null" 은 거부.
    """
    raw = _header(scope, "origin")
    if raw is None:
        return True
    origin = normalize_origin(raw)
    if not origin or origin == "null":
        return False
    allowed = {normalize_origin(public_origin)} if public_origin else set()
    host = normalize_origin(_header(scope, "host"))
    if host:
        allowed |= {f"http://{host}", f"https://{host}"}
    return origin in allowed


class SecurityHeadersMiddleware:
    """모든 HTTP 응답에 보안 헤더를 붙인다 (오류 응답 포함).

    CSP 는 경로별: /v1·/healthz 는 default-src 'none', 그 밖(정적 SPA)은 같은 출처만·인라인 없음.
    여기 적은 헤더는 라우트가 붙인 같은 이름의 헤더를 **덮는다** — /v1 응답은 라우트가 무엇을 적든
    no-store 다. 다른 것은 쪽 보기(`PAGES_PATH`) 하나뿐이고 그 헤더도 여기서 정한다.
    """

    def __init__(self, app: ASGIApp, headers: dict[str, str] | None = None, spa_csp: str = SPA_CSP):
        self.app = app
        self.headers = {k.lower(): v for k, v in (headers or SECURITY_HEADERS).items()}
        self.spa_csp = spa_csp

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "") or ""
        headers = dict(self.headers)
        if not path.startswith(API_PREFIXES):
            headers["content-security-policy"] = self.spa_csp
            headers["cache-control"] = "no-cache"

        logout = scope.get("method") == "DELETE" and path == SESSION_PATH
        pages = PAGES_PATH.fullmatch(path) is not None

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                if logout and message["status"] == 204:
                    headers.update(LOGOUT_HEADERS)
                if pages and message["status"] == 200:
                    headers.update(PAGES_HEADERS)
                ours = {k.encode("latin-1") for k in headers}  # 응답 헤더의 이름은 bytes 다
                raw = [(k, v) for k, v in message.get("headers", []) if k.lower() not in ours]
                raw.extend((k.encode("latin-1"), v.encode("latin-1")) for k, v in headers.items())
                message = {**message, "headers": raw}
            await send(message)

        await self.app(scope, receive, send_with_headers)


class TokenAuthMiddleware:
    """단일 관리 토큰 — 헤더(X-RRA-Token / Bearer) 또는 세션 쿠키. 비교는 상수 시간.

    토큰이 비어 있으면 모든 요청을 거부한다 (조립이 토큰 없는 기동을 먼저 막는다 — 마지막 방어선).
    세션 쿠키로 인증된 상태 변경 요청(POST·PUT·PATCH·DELETE)은 CSRF 헤더(X-RRA-CSRF)가 세션의
    값과 같아야 하고, 브라우저가 보낸 Origin 은 같은 출처 또는 public_origin 이어야 한다.
    /v1/session 은 로그인 자체라 인증을 면제하되(Origin 은 검사) 본문의 토큰을 라우트가 검사한다.
    정적 파일(/v1·/healthz 밖)은 인증 없이 서빙한다 — SPA 가 로그인 화면을 보여야 하므로.
    접속자 IP(client_ip, trust_cf)·Access 사용자 해시는 scope state 에 두고 거부 로그에만 쓴다.
    `guard`(로그인과 같은 LoginGuard)가 있으면 틀린 헤더 토큰을 접속자 IP 창에 센다 — 상한을 넘은
    IP 는 헤더 토큰을 낸 요청이 401(맞는 토큰도). 계정 키 없음·IP 를 모르면(루프백) 잠금 없음.
    헤더 토큰을 내지 않은 요청(세션 쿠키)은 이 잠금과 무관하다.
    """

    def __init__(
        self,
        app: ASGIApp,
        token: str,
        exempt_paths: Iterable[str] = ("/healthz",),
        sessions: SessionStore | None = None,
        session_path: str = SESSION_PATH,
        protected_prefixes: Iterable[str] = API_PREFIXES,
        public_origin: str = "",
        trust_cf: bool = False,
        trust_forwarded: bool = False,
        guard: LoginGuard | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self.app = app
        self.token = token or ""
        self.guard = guard
        self._clock = clock
        self.trust_forwarded = bool(trust_forwarded)
        self.exempt = frozenset(exempt_paths)
        self.sessions = sessions
        self.session_path = session_path
        self.protected = tuple(protected_prefixes)
        self.public_origin = normalize_origin(public_origin)
        self.trust_cf = bool(trust_cf)

    def _presented(self, scope: Scope) -> str:
        direct = _header(scope, AUTH_HEADER)
        if direct:
            return direct.strip()
        auth = _header(scope, "authorization") or ""
        scheme, _, value = auth.partition(" ")
        return value.strip() if scheme.lower() == "bearer" else ""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "") or ""
        method = scope.get("method", "GET")
        if path in self.exempt or not path.startswith(self.protected):
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        state["rra_client_ip"] = client_ip(
            scope, self.trust_cf, trust_forwarded=self.trust_forwarded
        )
        state["rra_access_user"] = access_user_hash(scope)
        if path == self.session_path and method == "POST":  # 로그인 — 라우트가 토큰을 검사
            if not origin_allowed(scope, self.public_origin):
                await self._reject(scope, receive, send, 403, _ORIGIN_DETAIL)
                return
            await self.app(scope, receive, send)
            return
        presented = self._presented(scope)
        matches = (
            bool(self.token) and bool(presented) and secrets.compare_digest(presented, self.token)
        )
        if presented and self.guard is not None:
            if self._header_token_refused(state.get("rra_client_ip"), matches):
                await self._reject(
                    scope,
                    receive,
                    send,
                    401,
                    "인증 토큰이 필요합니다.",
                    headers={"www-authenticate": "Bearer"},
                )
                return
        if matches:
            state["rra_auth"] = "token"
            state["rra_principal"] = admin_principal()  # 관리 토큰 = 관리자
            await self.app(scope, receive, send)
            return
        session = self.sessions.get(_cookie(scope, COOKIE_NAME)) if self.sessions else None
        if session is None or not self.token:
            await self._reject(
                scope,
                receive,
                send,
                401,
                "인증 토큰이 필요합니다.",
                headers={"www-authenticate": "Bearer"},
            )
            return
        if method in STATE_CHANGING:
            if not origin_allowed(scope, self.public_origin):
                await self._reject(scope, receive, send, 403, _ORIGIN_DETAIL)
                return
            if not self.sessions.csrf_ok(session, _header(scope, CSRF_HEADER)):
                await self._reject(
                    scope, receive, send, 403, "CSRF 토큰이 없거나 맞지 않습니다 (X-RRA-CSRF)."
                )
                return
        state["rra_auth"] = "session"
        state["rra_session_id"] = session.id
        state["rra_principal"] = session.who
        await self.app(scope, receive, send)

    def _header_token_refused(self, raw_ip: str | None, matches: bool) -> bool:
        """헤더 토큰 시도 한 건을 판정한다. True 면 거부(그 IP 가 잠겨 있다). 틀린 토큰은 IP 창에
        세고(잠기기 전에는 종전대로 세션 쿠키 검사로 넘어간다) 잠금 시작·잠긴 뒤 시도를 남긴다
        — 종류·범위·IP 만, 토큰 값 없음."""
        guard = self.guard
        if guard is None:
            return False
        now = self._clock()
        ip = lockout_ip(raw_ip)
        blocked = guard.lock_scope(None, ip, now)
        if blocked is None and matches:
            return False
        outcome = guard.failure(None, ip, now)
        for line in lock_log_lines(
            "token", ip, blocked=blocked, outcome=outcome, policy=guard.policy
        ):
            log.warning("%s", line)
        return blocked is not None

    async def _reject(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        status: int,
        detail: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        """거부 로그: 상태·메서드·경로·접속자 IP·Access 사용자 해시(이메일 원문 없음)."""
        state = scope.get("state") or {}
        log.info(
            "api.auth.reject status=%s method=%s path=%s ip=%s access_user=%s",
            status,
            scope.get("method", ""),
            scope.get("path", ""),
            state.get("rra_client_ip") or "-",
            state.get("rra_access_user") or "-",
        )
        await problem(status, detail, headers=headers)(scope, receive, send)


class BodyLimitMiddleware:
    """요청 본문 상한. Content-Length 가 없는 본문(chunked)은 받지 않는다.

    path_limits: 경로별 상한 {경로: (상한 bytes, 넘을 때 문구, 코드)} — 그 경로의 POST 만 푼다
    (현황 사진 올리기, ADR 0086). 다른 경로는 전역 상한 그대로.
    pattern_limits: 경로 꼴별 상한 [(정규식, 메서드들, 상한 bytes, 문구, 코드)] — 경로 전체가
    정규식에 맞고 메서드가 맞을 때만 푼다 (작업 문서 저장·기능의 파일 올리기, ADR 0092)."""

    def __init__(
        self,
        app: ASGIApp,
        max_bytes: int = DEFAULT_MAX_BODY,
        path_limits: Mapping[str, tuple[int, str, str]] | None = None,
        pattern_limits: Sequence[tuple[str, Sequence[str], int, str, str]] | None = None,
    ):
        self.app = app
        self.max_bytes = int(max_bytes)
        self.path_limits = dict(path_limits or {})
        self.pattern_limits = [
            (re.compile(pattern), frozenset(m.upper() for m in methods), int(cap), detail, code)
            for pattern, methods, cap, detail, code in (pattern_limits or ())
        ]

    def _special(self, method: str, path: str) -> tuple[int, str, str] | None:
        if method == "POST" and path in self.path_limits:
            return self.path_limits[path]
        for pattern, methods, cap, detail, code in self.pattern_limits:
            if method in methods and pattern.fullmatch(path):
                return cap, detail, code
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        method = scope.get("method", "GET")
        length_header = _header(scope, "content-length")
        if length_header is None:
            if method in ("POST", "PUT", "PATCH") and _header(scope, "transfer-encoding"):
                await problem(411, "Content-Length 가 필요합니다.")(scope, receive, send)
                return
            await self.app(scope, receive, send)
            return
        try:
            length = int(length_header)
        except ValueError:
            await problem(400, "Content-Length 형식 오류")(scope, receive, send)
            return
        cap = self.max_bytes
        special = self._special(method, scope.get("path", ""))
        if special is not None:
            cap = int(special[0])
        if length > cap:
            if special is not None:
                await problem(413, special[1], code=special[2])(scope, receive, send)
            else:
                await problem(413, f"요청 본문이 상한 {cap} bytes 를 넘습니다.")(
                    scope, receive, send
                )
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > cap:  # 선언보다 많이 보내는 경우
                    raise RuntimeError("request body exceeds declared length")
            return message

        await self.app(scope, limited_receive, send)


access_log = logging.getLogger("rra.api.access")


class GuestAiCapMiddleware:
    """공용 계정의 하루 AI 호출 상한 (ADR 0069). 인증 미들웨어 안쪽에 둔다 — `rra_principal` 이
    공용 계정이고 요청이 AI 호출(`domain/rules/guest_cap`)일 때만 카운터를 하나 쓴다. 상한이면 429
    (problem+json). 사번·관리자 요청과 공용 계정의 읽기·저장 요청은 그대로 지나간다.

    `budget` 은 `try_spend()`·`limit` 을 가진 하루 카운터(FileDailyBudget). None 이면 상한 없음.
    상한에 닿은 사실은 하루에 한 번만 WARNING 으로 남긴다(아이디·접속 주소 없음).
    카운터가 세기만 하는 방식(`count_only`, 상한 0 — ADR 0070)이면 막지 않고, 오늘 호출 수가
    `guest_cap.USAGE_LOG_EVERY` 의 배수가 될 때마다 INFO 한 줄을 남긴다."""

    def __init__(self, app: ASGIApp, budget: Any | None = None, today: Any | None = None):
        self.app = app
        self.budget = budget
        self._today = today or (lambda: time.strftime("%Y-%m-%d"))
        self._logged = ""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self.budget is None:
            await self.app(scope, receive, send)
            return
        who = (scope.get("state") or {}).get("rra_principal")
        kind = getattr(who, "kind", None)
        if not guest_cap.counts(kind, scope.get("method", "GET"), scope.get("path", "") or ""):
            await self.app(scope, receive, send)
            return
        if self.budget.try_spend():
            if getattr(self.budget, "count_only", False):
                used = self.budget.used()
                if guest_cap.usage_log_due(used):
                    log.info("%s", guest_cap.usage_log_line(used))
            await self.app(scope, receive, send)
            return
        day = self._today()
        if self._logged != day:
            self._logged = day
            log.warning("%s", guest_cap.cap_log_line(getattr(self.budget, "limit", 0)))
        await problem(429, guest_cap.CAP_MESSAGE)(scope, receive, send)


class AccessLogMiddleware:
    """4xx·5xx 응답만 한 줄씩 남긴다(상태·메서드·경로·접속자 IP). 본문·쿼리·헤더 값·토큰 없음.
    접속 장애를 상태 코드별로 셀 수 있게 (2026-10-28 — uvicorn 접근 로그는 꺼져 있다)."""

    def __init__(self, app: ASGIApp, trust_cf: bool = False, trust_forwarded: bool = False):
        self.app = app
        self.trust_cf = bool(trust_cf)
        self.trust_forwarded = bool(trust_forwarded)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status_holder: dict[str, int] = {}

        async def wrapped(message: Message) -> None:
            if message.get("type") == "http.response.start":
                status_holder["status"] = int(message.get("status", 0))
            await send(message)

        await self.app(scope, receive, wrapped)
        status = status_holder.get("status", 0)
        if status >= 400:
            access_log.info(
                "api.access status=%s method=%s path=%s ip=%s",
                status,
                scope.get("method", ""),
                (scope.get("path", "") or "")[:200],
                client_ip(scope, self.trust_cf, trust_forwarded=self.trust_forwarded) or "-",
            )
