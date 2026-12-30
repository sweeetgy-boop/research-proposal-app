"""로그인 정책 — 순수 규칙 (레인 A, 2026-10-27).

- 가명 ID 형식: staff:<HMAC 앞 12자(hex)> / guest:<아이디> / admin:local. run 저장소 키(디렉터리
  이름)는 `run_user()` — `staff-…`, `guest-…`, 관리자는 `local`(기존 run 이 있는 곳).
- 잠금·지연 판정(`LoginGuard`): 계정별 연속 실패 N회 → 잠금, 접속자 IP 별 창 안 실패 M회 → 잠금,
  전체 실패가 창 안 K회를 넘으면 응답 지연. 시각은 호출자가 넣는다(테스트 가능).
- 일일 생성 상한(`daily_run_limit`, `daily_limit_reached`): 공용 계정·직원 1인 기준. 관리자는 없음.
- 관리 토큰 시도(세션 로그인 kind=token·헤더 토큰)는 계정 키 없이 IP·전체만 센다 — 남이 관리자를
  잠가 버릴 수 없게(2026-11-10). 잠금 로그 문장은 `lock_log_lines`(종류·범위·IP 만).
- 사번·비밀번호 원문은 이 모듈에 들어오지 않는다 — 계정 키는 가명 ID 다.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

from rra.domain.models.principal import Principal

LOGIN_FAILED_MESSAGE = "사번 또는 아이디·비밀번호를 확인하세요"
STAFF_PREFIX = "staff:"
ADMIN_MARK = "admin"  # 관리 토큰은 하나 — 가릴 사람이 없다
MARK_HEX = 12
GUEST_PREFIX = "guest:"
ADMIN_ID = "admin:local"
ADMIN_RUN_USER = "local"
STAFF_PSEUDONYM_HEX = 12

_GUEST_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{1,19}$")
_STAFF_NO = re.compile(r"^[A-Za-z0-9-]{2,32}$")
_HEX12 = re.compile(r"^[0-9a-f]{12}$")


def valid_guest_id(value: str) -> bool:
    """공용 아이디: 소문자·숫자·_·- 2~20자 (run 디렉터리 이름 규칙 안)."""
    return bool(_GUEST_ID.match(value or ""))


DEFAULT_MIN_PASSWORD_LENGTH = 8


def valid_password(value: str, min_length: int = DEFAULT_MIN_PASSWORD_LENGTH) -> bool:
    """공용 계정 비밀번호 — 비어 있지 않고 최소 길이 이상.
    최소 길이는 설정(auth.yaml guest.min_password_length)."""
    return bool(value) and len(value) >= max(1, int(min_length))


def valid_staff_no(value: str) -> bool:
    """사번 형식(영숫자·하이픈 2~32자). 값은 검사만 하고 어디에도 남기지 않는다."""
    return bool(_STAFF_NO.match(value or ""))


def lockout_ip(ip: str | None) -> str | None:
    """IP 별 잠금에 쓸 키. 접속자를 알 수 없는 주소(빈 값·루프백 — 역프록시 Funnel 뒤에서는
    모든 외부 접속이 127.0.0.1 로 보인다)는 None → IP 별 잠금을 걸지 않는다(계정별 잠금·전체
    지연은 그대로). 한 사람의 오타가 동료 전원을 잠그던 문제(2026-10-28)."""
    value = (ip or "").strip()
    if not value or value in ("unknown", "-"):
        return None
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        return None
    return None if addr.is_loopback or addr.is_unspecified else str(addr)


def staff_pseudonym(digest_hex: str) -> str:
    """HMAC-SHA256 hex → `staff:<앞 12자>`."""
    head = (digest_hex or "").lower()[:STAFF_PSEUDONYM_HEX]
    if not _HEX12.match(head):
        raise ValueError("HMAC 다이제스트 형식이 올바르지 않습니다.")
    return f"{STAFF_PREFIX}{head}"


def account_mark(digest_hex: str) -> str:
    """같은 사번이 다시 로그인했는지 화면이 가리는 뜻 없는 표식 (ADR 0142).

    비밀 키로 만든 다이제스트 **전체**를 한 번 더 해시한다 — 표식으로 사번·가명 ID(다이제스트 앞
    12자)를 되짚을 수 없고, 가명 ID 를 알아도 표식을 만들 수 없다."""
    return hashlib.sha256(f"account-mark:{digest_hex.lower()}".encode()).hexdigest()[:MARK_HEX]


def guest_principal(guest_id: str) -> Principal:
    if not valid_guest_id(guest_id):
        raise ValueError("공용 아이디 형식이 올바르지 않습니다.")
    return Principal(kind="guest", id=f"{GUEST_PREFIX}{guest_id}")


def staff_principal(digest_hex: str, *, test: bool = False) -> Principal:
    """직원 주체. test 는 저장소가 시험 계정으로 표시한 사번일 때만 True."""
    return Principal(kind="staff", id=staff_pseudonym(digest_hex), test=bool(test))


def admin_principal() -> Principal:
    return Principal(kind="admin", id=ADMIN_ID)


def run_user(principal: Principal) -> str:
    """run 저장소 키(`runs/<user>/`). 관리자는 기존 `local`, 그 외는 가명 ID 의 `:` 를 `-` 로."""
    if principal.kind == "admin":
        return ADMIN_RUN_USER
    return principal.id.replace(":", "-", 1)


def kind_label(kind: str) -> str:
    return {"admin": "관리자", "staff": "직원", "guest": "공용 계정"}.get(kind, kind)


# ── 일일 생성 상한 ───────────────────────────────────────
@dataclass(frozen=True)
class DailyLimits:
    guest_runs_per_day: int = 10
    staff_runs_per_day: int = 20


def daily_run_limit(principal: Principal, limits: DailyLimits | None = None) -> int | None:
    """None 이면 상한 없음 — 관리자, 그리고 설정값이 0 이하인 계정 종류(ADR 0070)."""
    limits = limits or DailyLimits()
    if principal.kind == "guest":
        value = limits.guest_runs_per_day
    elif principal.kind == "staff":
        value = limits.staff_runs_per_day
    else:
        return None
    return value if value > 0 else None


def daily_limit_reached(created_at: list[str], today: str, limit: int | None) -> bool:
    """created_at 은 ISO 시각 문자열, today 는 `YYYY-MM-DD`(같은 시간대 기준)."""
    if limit is None:
        return False
    return sum(1 for ts in created_at if (ts or "")[:10] == today) >= limit


# ── 무차별 대입 방지 ─────────────────────────────────────
@dataclass(frozen=True)
class LockoutPolicy:
    account_failures: int = 5  # 계정별 연속 실패 → 잠금
    account_lock_sec: int = 600
    # 공용 계정(guest:)은 여럿이 한 비밀번호를 쓰므로 더 오래 잠근다. 풀린 뒤 또 잠기면 배로
    # 늘리고(상한까지), 하루 동안 실패가 없으면 처음 길이로 돌아간다 (ADR 0068).
    guest_lock_sec: int = 1800
    guest_lock_factor: float = 2.0
    guest_lock_max_sec: int = 14400
    guest_repeat_forget_sec: int = 86400
    # 한 접속자 IP 에서 공용 계정 로그인(아이디 무관)이 창 안에 이만큼 틀리면 그 IP 의 공용 계정
    # 로그인만 따로 오래 막는다 — 사번·관리 토큰 로그인은 아래 ip_* 규칙 그대로다.
    guest_ip_failures: int = 10
    guest_ip_window_sec: int = 600
    guest_ip_lock_sec: int = 3600
    guest_ip_lock_factor: float = 2.0
    guest_ip_lock_max_sec: int = 86400
    ip_failures: int = 20  # 접속자 IP 별 창 안 실패 → 잠금
    ip_window_sec: int = 600
    global_failures: int = 50  # 전체 실패가 창 안에 이를 넘으면 응답 지연
    global_window_sec: int = 600
    global_delay_sec: float = 2.0

    def lock_seconds(self, account: str | None, repeat: int = 0) -> int:
        """계정 잠금 길이(초). 공용 계정은 `guest_lock_sec` × factor^repeat(상한
        `guest_lock_max_sec`), 그 밖의 계정(사번)은 `account_lock_sec` 그대로."""
        if account is None or not account.startswith(GUEST_PREFIX):
            return self.account_lock_sec
        factor = max(float(self.guest_lock_factor), 1.0)
        seconds = self.guest_lock_sec * factor ** min(max(repeat, 0), 32)
        return int(min(seconds, max(self.guest_lock_max_sec, self.guest_lock_sec)))

    def guest_ip_lock_seconds(self, repeat: int = 0) -> int:
        """공용 계정 로그인을 그 IP 에서 막는 길이(초) — `guest_ip_lock_sec` × factor^repeat,
        상한 `guest_ip_lock_max_sec` 까지."""
        factor = max(float(self.guest_ip_lock_factor), 1.0)
        seconds = self.guest_ip_lock_sec * factor ** min(max(repeat, 0), 32)
        return int(min(seconds, max(self.guest_ip_lock_max_sec, self.guest_ip_lock_sec)))


LockScope = Literal["account", "ip"]


@dataclass(frozen=True)
class FailureOutcome:
    """실패 한 건을 기록한 결과 — 로그용 열거값·숫자만(계정 키·값 없음)."""

    started: tuple[LockScope, ...] = ()  # 이 실패로 새로 걸린 잠금 범위
    slowdown_started: bool = False  # 이 실패로 전체 지연이 걸리기 시작했다
    failures: int = 0  # 창 안 전체 실패 수(이 실패 포함)
    lock_sec: int = 0  # 이 실패로 계정 잠금이 시작됐으면 그 길이(초)
    repeat: int = 0  # 그 계정이 앞서 잠겼다 풀린 횟수(공용 계정은 이만큼 길어진다)
    ip_lock_sec: int = 0  # 이 실패로 그 IP 의 공용 계정 로그인 차단이 시작됐으면 그 길이(초)


@dataclass
class LoginGuard:
    """실패 기록으로 잠금·지연을 판정한다. 메모리에만(프로세스 재시작이면 초기화). 키는 가명
    ID·IP 문자열 — 사번·비밀번호 원문은 받지 않는다."""

    policy: LockoutPolicy = field(default_factory=LockoutPolicy)
    # 키 → (연속 실패, 마지막 실패 시각, 잠겼다 풀린 횟수)
    _account: dict[str, tuple[int, float, int]] = field(default_factory=dict)
    _ip: dict[str, deque[float]] = field(default_factory=dict)
    _all: deque[float] = field(default_factory=deque)
    _guest_ip: dict[str, deque[float]] = field(default_factory=dict)  # IP → 공용 계정 실패 시각
    _guest_ip_block: dict[str, tuple[float, int]] = field(default_factory=dict)  # IP → (끝, 반복)

    def _account_locked(self, account: str | None, now: float) -> bool:
        if account is None:
            return False
        count, last, repeat = self._account.get(account, (0, 0.0, 0))
        if count < self.policy.account_failures:
            return False
        return now - last < self.policy.lock_seconds(account, repeat)

    def _ip_locked(self, ip: str | None, now: float) -> bool:
        window = self._ip.get(ip) if ip is not None else None
        if window is None:
            return False
        self._trim(window, now - self.policy.ip_window_sec)
        return len(window) >= self.policy.ip_failures

    def _guest_ip_blocked(self, account: str | None, ip: str | None, now: float) -> bool:
        """공용 계정 로그인이고 그 IP 가 공용 계정 차단 중인가."""
        if ip is None or account is None or not account.startswith(GUEST_PREFIX):
            return False
        until, _repeat = self._guest_ip_block.get(ip, (0.0, 0))
        return now < until

    def lock_scope(self, account: str | None, ip: str | None, now: float) -> LockScope | None:
        """지금 잠겨 있으면 그 범위(계정 먼저), 아니면 None."""
        if self._account_locked(account, now):
            return "account"
        if self._ip_locked(ip, now) or self._guest_ip_blocked(account, ip, now):
            return "ip"
        return None

    def locked(self, account: str | None, ip: str | None, now: float) -> bool:
        return self.lock_scope(account, ip, now) is not None

    def delay(self, now: float) -> float:
        """전체 실패가 창 안에 상한을 넘으면 지연 초, 아니면 0."""
        self._trim(self._all, now - self.policy.global_window_sec)
        return self.policy.global_delay_sec if len(self._all) > self.policy.global_failures else 0.0

    def failure(self, account: str | None, ip: str | None, now: float) -> FailureOutcome:
        """실패 한 건을 센다. 돌려주는 값은 "방금 무엇이 시작됐는가"(잠금 범위·전체 지연)."""
        was_account = self._account_locked(account, now)
        was_ip = self._ip_locked(ip, now) or self._guest_ip_blocked(account, ip, now)
        was_slow = self.delay(now) > 0
        repeat = 0
        if account is not None:
            count, last, repeat = self._account.get(account, (0, 0.0, 0))
            if now - last >= self.policy.lock_seconds(account, repeat):
                if count >= self.policy.account_failures:
                    repeat += 1  # 잠겼다 풀린 뒤 또 틀렸다 — 다음 잠금은 더 길게(공용 계정)
                count = 0  # 잠금 시간이 지났으면 새로 센다
            if now - last >= self.policy.guest_repeat_forget_sec:
                repeat = 0
            self._account[account] = (count + 1, now, repeat)
        if ip is not None:
            window = self._ip.setdefault(ip, deque())
            window.append(now)
            self._trim(window, now - self.policy.ip_window_sec)
        self._all.append(now)
        self._trim(self._all, now - self.policy.global_window_sec)
        ip_lock_sec = self._guest_ip_failure(account, ip, now)
        started: list[LockScope] = []
        lock_sec = 0
        if not was_account and self._account_locked(account, now):
            started.append("account")
            lock_sec = self.policy.lock_seconds(account, repeat)
        if not was_ip and (self._ip_locked(ip, now) or ip_lock_sec):
            started.append("ip")
        outcome = FailureOutcome(
            started=tuple(started),
            slowdown_started=not was_slow and self.delay(now) > 0,
            failures=len(self._all),
            lock_sec=lock_sec,
            repeat=repeat if lock_sec else 0,
            ip_lock_sec=ip_lock_sec,
        )
        for table in (self._ip, self._guest_ip, self._guest_ip_block):
            if len(table) > 10_000:  # 메모리 상한 — 오래된 IP 부터 버린다
                table.pop(next(iter(table)))
        return outcome

    def _guest_ip_failure(self, account: str | None, ip: str | None, now: float) -> int:
        """공용 계정 로그인 실패를 IP 별로 센다. 이 실패로 그 IP 의 공용 계정 차단이 시작되면 그
        길이(초), 아니면 0. 차단 중인 시도는 세지 않는다(끝 시각을 밀지 않는다)."""
        if ip is None or account is None or not account.startswith(GUEST_PREFIX):
            return 0
        until, repeat = self._guest_ip_block.get(ip, (0.0, -1))
        if now < until:
            return 0
        window = self._guest_ip.setdefault(ip, deque())
        window.append(now)
        self._trim(window, now - self.policy.guest_ip_window_sec)
        if len(window) < self.policy.guest_ip_failures:
            return 0
        # 풀린 뒤 하루 안에 또 걸리면 배로 길게, 그보다 조용했으면 처음 길이로
        again = repeat + 1 if now - until < self.policy.guest_repeat_forget_sec else 0
        seconds = self.policy.guest_ip_lock_seconds(again)
        self._guest_ip_block[ip] = (now + seconds, again)
        window.clear()
        return seconds

    def success(self, account: str | None) -> None:
        if account is not None:
            self._account.pop(account, None)

    @staticmethod
    def _trim(window: deque[float], cutoff: float) -> None:
        while window and window[0] <= cutoff:
            window.popleft()


def lock_log_lines(
    kind: str,
    ip: str | None,
    *,
    blocked: LockScope | None,
    outcome: FailureOutcome | None,
    policy: LockoutPolicy,
) -> tuple[str, ...]:
    """잠금 상태 로그 문장(WARNING 용). 종류·범위·접속자 IP·초만 — 사번·아이디·가명 ID·비밀번호·
    토큰 값은 인자로도 받지 않는다. `ip` 는 `lockout_ip` 를 거친 값(모르면 `-`).

    - 잠긴 상태에서 또 온 시도: `api.login.blocked kind=… scope=… ip=…`
    - 이 실패로 잠금 시작: `api.login.locked kind=… scope=… ip=… seconds=…` — 계정 잠금의 초는
      실제 길이(공용 계정은 반복될수록 길다), 앞서 잠긴 적이 있으면 끝에 ` repeat=n`
    - 이 실패로 전체 지연 시작: `api.login.slowdown failures=… delay=…`
    """
    where = ip or "-"
    lines: list[str] = []
    if blocked is not None:
        lines.append(f"api.login.blocked kind={kind} scope={blocked} ip={where}")
    for scope in outcome.started if outcome else ():
        if scope == "account":
            seconds = (outcome.lock_sec if outcome else 0) or policy.account_lock_sec
        else:
            seconds = (outcome.ip_lock_sec if outcome else 0) or policy.ip_window_sec
        again = ""
        if outcome and scope == "account" and outcome.repeat:
            again = f" repeat={outcome.repeat}"
        lines.append(
            f"api.login.locked kind={kind} scope={scope} ip={where} seconds={seconds}{again}"
        )
    if outcome is not None and outcome.slowdown_started:
        lines.append(
            f"api.login.slowdown failures={outcome.failures} delay={policy.global_delay_sec:g}"
        )
    return tuple(lines)
