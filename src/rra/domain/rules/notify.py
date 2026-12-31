"""알림 규칙 (ADR 0093) — 누구에게 어느 갈래로 보낼지, 메일에 무엇을 적을지. 순수 함수.

지키는 것:
- 직원에게 가는 메일은 **사내 업무메일(@korail.com)로만**, 제목·본문은 고정 문구("확인할 것이
  있습니다") + 앱 주소뿐이다. 알림의 제목(`Notification.title`)·문서 제목·과제명·사람 이름은 메일에
  들어갈 길이 없다 — `user_mail` 은 알림을 받지 않는다(앱 주소만 받는다). 예외는 정해진 글의 이름
  (`Notification.letter`)을 단 알림뿐이고, 그때도 `LETTER_TEXT` 의 글과 화면 주소만 간다.
- 받지 않기(`NotifyPrefs.mail_off`)를 켠 사람·주소를 넣지 않은 사람·공용 계정에는 메일을 보내지
  않는다. 앱 안 알림함에는 그대로 남는다.
- 메일 설정이 빠져 있으면 메일은 건너뛴다. 빠진 항목은 **이름만** 돌려준다(값은 다루지 않는다).
- 관리자 알림 메일의 제목·본문 줄은 줄바꿈·제어 문자를 지워 한 줄씩으로 만든다(헤더 주입 차단).
- 문자·카카오톡 알림은 없다. "하루 한 번 할 일"은 알림용이다(자료 자동 수집에 쓰지 않는다).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time

from pydantic import BaseModel, ConfigDict, Field, field_validator

from rra.domain.models.notification import (
    MAX_LINK,
    MAX_MAIL_LINE,
    MAX_MAIL_LINES,
    MAX_MAIL_SUBJECT,
    DeliveryReason,
    MailNote,
    Notification,
    NotifyPrefs,
)
from rra.domain.models.principal import Principal

# ── 설정 (config/notify.yaml · config/admin.yaml) ───────────
_CLOCK = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def parse_clock(value: str) -> time:
    """ "08:00" → time. 꼴이 다르면 ValueError."""
    found = _CLOCK.fullmatch(value.strip()) if isinstance(value, str) else None
    if found is None:
        raise ValueError(f"시각은 HH:MM 꼴입니다: {value!r}")
    return time(int(found.group(1)), int(found.group(2)))


class DailySettings(BaseModel):
    """하루 한 번 할 일 — 알림용(기한 알림 등). 자료 수집에 쓰지 않는다."""

    model_config = ConfigDict(extra="forbid")

    run_at: str = "08:00"  # 이 시각(서버의 로컬 시각) 뒤에 그날 한 번
    check_minutes: int = Field(default=10, ge=1, le=120)  # 돌릴 때가 됐는지 보는 간격
    job_timeout_minutes: int = Field(default=10, ge=1, le=120)  # 일 하나의 시간 제한
    quiet_from: str = "02:30"  # 이 사이에는 돌리지 않는다(백업 시간)
    quiet_to: str = "03:30"

    @field_validator("run_at", "quiet_from", "quiet_to")
    @classmethod
    def _clock(cls, value: str) -> str:
        parse_clock(value)
        return value.strip()


class NotifySettings(BaseModel):
    """config/notify.yaml. 파일이 없으면 이 기본값."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    throttle_seconds: int = Field(default=60, ge=0, le=3600)  # 같은 사람·같은 보낸 쪽에 메일 1통
    retry_delay_seconds: int = Field(default=120, ge=0, le=3600)  # 실패한 메일을 다시 보내기까지
    mail_timeout_seconds: float = Field(default=10.0, gt=0, le=60)  # 메일 서버 응답 제한
    mail_concurrency: int = Field(default=2, ge=1, le=8)  # 뒤에서 한꺼번에 보내는 메일 수
    shutdown_grace_seconds: float = Field(default=5.0, ge=0, le=60)  # 끝날 때 기다리는 시간
    inbox_keep: int = Field(default=200, ge=10, le=2000)  # 사용자 알림함에 남기는 건수
    admin_inbox_keep: int = Field(default=500, ge=10, le=5000)  # 관리자 알림함
    failure_keep: int = Field(default=500, ge=10, le=5000)  # 메일 실패 기록
    daily: DailySettings = Field(default_factory=DailySettings)


class AdminSettings(BaseModel):
    """config/admin.yaml — 관리자 화면 틀."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True


# ── 알림함 이름·받는 사람 ──────────────────────────────────
ADMIN_BOX = "admin"  # 관리자 알림함의 이름 — 사용자 키로는 쓸 수 없다
_USER_KEY = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
_ID = re.compile(r"n-[0-9a-f]{16}")
STAFF_KEY_PREFIX = "staff-"


def is_user_key(value: object) -> bool:
    """소유자 키(폴더 이름이 된다) — 제안서 저장소와 같은 꼴. 관리자 알림함 이름은 아니다."""
    return isinstance(value, str) and _USER_KEY.fullmatch(value) is not None and value != ADMIN_BOX


def is_notification_id(value: object) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def is_staff_key(user: object) -> bool:
    """사번 계정의 소유자 키인가 (`staff-<가명>`). 메일은 사번 계정에게만 보낸다."""
    return is_user_key(user) and str(user).startswith(STAFF_KEY_PREFIX)


# ── 주소 ───────────────────────────────────────────────────
WORK_MAIL_DOMAIN = "korail.com"
_WORK_MAIL = re.compile(r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?@korail\.com")
_ANY_MAIL = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9._+-]{0,62}[A-Za-z0-9])?"
    r"@[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)+"
)
MAX_MAIL_ADDRESS = 120


def _has_control(text: str) -> bool:
    return any(not ch.isprintable() for ch in text)


def normalize_work_mail(addr: object) -> str | None:
    """사내 업무메일 주소면 정규화한 값(앞뒤 빈칸 제거·소문자), 아니면 None.

    주소 하나만 받는다 — 줄바꿈·탭 같은 제어 문자가 **어디에든** 있으면 거절한다(지우고 받지
    않는다: 헤더 주입 시도를 조용히 고쳐 주지 않는다). 가운데 빈칸·쉼표·표시 이름(`이름 <주소>`)·
    하위 도메인(`@x.korail.com`)·뒤에 붙인 도메인(`@korail.com.evil.kr`)은 모두 거절."""
    if not isinstance(addr, str) or len(addr) > MAX_MAIL_ADDRESS or _has_control(addr):
        return None
    if not addr.isascii():  # 소문자로 바꾸면 영문자가 되는 다른 글자(K 꼴 기호 등)를 받지 않는다
        return None
    text = addr.strip(" ").lower()
    if ".." in text or _WORK_MAIL.fullmatch(text) is None:
        return None
    return text


def is_work_mail(addr: object) -> bool:
    """정규화하면 `<이름>@korail.com` 하나인가."""
    return normalize_work_mail(addr) is not None


def is_mail_address(addr: object) -> bool:
    """메일 주소 하나인가(도메인 무관) — 서버 설정(SMTP_FROM·FEEDBACK_EMAIL_TO)의 꼴 검사용.
    표시 이름·여러 주소·빈칸·제어 문자는 거절."""
    if not isinstance(addr, str) or len(addr) > MAX_MAIL_ADDRESS or _has_control(addr):
        return False
    return addr.isascii() and ".." not in addr and _ANY_MAIL.fullmatch(addr) is not None


# ── 메일 문구 ──────────────────────────────────────────────
MAIL_TAG = "[Research Studio]"
USER_MAIL_SUBJECT = f"{MAIL_TAG} 확인할 것이 있습니다"
USER_MAIL_LINE = "확인할 것이 있습니다."
ADMIN_MAIL_SUBJECT = f"{MAIL_TAG} 관리자 알림"
_APP_URL = re.compile(r"https?://[A-Za-z0-9.-]{1,200}(?::\d{1,5})?")


def clean_app_url(url: object) -> str:
    """앱 주소(`https://호스트[:포트]`)만 — 경로·쿼리·빈칸·제어 문자가 있으면 빈 값."""
    if not isinstance(url, str):
        return ""
    text = url.strip().rstrip("/")
    return text if _APP_URL.fullmatch(text) else ""


def user_mail(app_url: str = "") -> tuple[str, str]:
    """직원에게 가는 알림 메일의 (제목, 본문) — **"확인할 것이 있습니다" + 앱 주소만**.

    알림을 인자로 받지 않는다: 알림 제목·문서 제목·과제명·사람 이름이 메일에 들어갈 길이 없다.
    그 밖의 안내(받지 않는 방법 등)도 넣지 않는다 — 받지 않기는 앱의 알림 설정에 있다."""
    lines = [USER_MAIL_LINE]
    address = clean_app_url(app_url)
    if address:
        lines += ["", address]
    return USER_MAIL_SUBJECT, "\n".join(lines) + "\n"


LETTER_TEXT: dict[str, str] = {
    "periodical_ready": "정기 보고서 초안이 준비됐습니다.",
    "periodical_nothing": "정기 보고서 초안을 만들지 않았습니다. 쓸 수 있는 자료가 없습니다.",
    "periodical_no_weeklies": "확정된 주간호가 없어 월간 보고서의 글을 쓰지 않았습니다.",
    "periodical_unfinished": "정기 보고서 초안을 끝내지 못했습니다. 화면에서 확인해 주십시오.",
}


def letter_mail(letter: str, app_url: str, link: str) -> tuple[str, str]:
    """정해진 글로 나가는 알림 메일의 (제목, 본문) — 글과 그 화면의 주소뿐이다. 알림의 제목은 받지
    않는다."""
    text = LETTER_TEXT[letter]
    address, path = clean_app_url(app_url), safe_link(link)
    lines = [text] + (["", f"{address}{path}"] if address and path else [])
    return f"{MAIL_TAG} {text}", "\n".join(lines) + "\n"


def one_line(text: object, limit: int) -> str:
    """한 줄로 — 줄바꿈·제어 문자를 빈칸으로 바꾸고 빈칸을 하나로 줄인 뒤 자른다."""
    if not isinstance(text, str):
        return ""
    cleaned = "".join(ch if ch.isprintable() else " " for ch in text)
    return " ".join(cleaned.split())[:limit]


def admin_mail(note: MailNote | None, app_url: str = "") -> tuple[str, str]:
    """관리자 알림 메일의 (제목, 본문). 제목은 한 줄(줄바꿈·제어 문자 제거 — 헤더 주입 차단)이고
    늘 `[Research Studio]` 로 시작한다. 본문 줄도 한 줄씩 정리하고 줄 수·길이를 자른다."""
    subject = one_line(note.subject if note else "", MAX_MAIL_SUBJECT)
    if not subject:
        subject = ADMIN_MAIL_SUBJECT
    elif not subject.startswith(MAIL_TAG):
        subject = f"{MAIL_TAG} {subject}"[:MAX_MAIL_SUBJECT]
    lines = [one_line(line, MAX_MAIL_LINE) for line in (note.lines if note else [])]
    lines = lines[:MAX_MAIL_LINES] or [USER_MAIL_LINE]
    address = clean_app_url(app_url)
    if address:
        lines += ["", f"{address}/admin"]
    return subject, "\n".join(lines) + "\n"


# ── 메일 설정 ──────────────────────────────────────────────
MAIL_SETTING_NAMES = (
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "SMTP_FROM",
    "FEEDBACK_EMAIL_TO",
)
_HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")


@dataclass(frozen=True)
class MailSetup:
    """메일 설정 상태 — 참/거짓과 항목 **이름**만 담는다(값은 없다)."""

    ready: bool  # 직원 알림 메일을 보낼 수 있다(SMTP 다섯 항목이 있고 꼴이 맞다)
    admin_ready: bool  # 관리자 알림 메일도 보낼 수 있다(+ FEEDBACK_EMAIL_TO)
    missing: tuple[str, ...] = ()  # 값이 없는 항목의 이름
    invalid: tuple[str, ...] = ()  # 값은 있으나 꼴이 맞지 않는 항목의 이름


def mail_setup(
    *,
    host: str | None,
    port: int | None,
    user: str | None,
    has_password: bool,
    sender: str | None,
    admin_to: str | None,
) -> MailSetup:
    """설정 값에서 상태를 만든다. 비밀번호는 있는지만 받는다."""
    missing: list[str] = []
    invalid: list[str] = []

    def check(name: str, value: object, ok: bool) -> None:
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(name)
        elif not ok:
            invalid.append(name)

    check("SMTP_HOST", host, bool(host) and _HOST.fullmatch(str(host).strip()) is not None)
    check("SMTP_PORT", port, isinstance(port, int) and 0 < port < 65536)
    check("SMTP_USER", user, bool(user) and not _has_control(str(user)))
    if not has_password:
        missing.append("SMTP_PASSWORD")
    check("SMTP_FROM", sender, is_mail_address(sender))
    check("FEEDBACK_EMAIL_TO", admin_to, is_mail_address(admin_to))
    smtp_bad = [n for n in (*missing, *invalid) if n != "FEEDBACK_EMAIL_TO"]
    ready = not smtp_bad
    admin_ready = ready and "FEEDBACK_EMAIL_TO" not in (*missing, *invalid)
    return MailSetup(ready, admin_ready, tuple(missing), tuple(invalid))


def missing_mail_settings(setup: MailSetup) -> list[str]:
    """관리자 화면 "메일 설정 필요"에 보일 항목 이름 — 없는 것과 꼴이 틀린 것, 정해진 순서로."""
    found = {*setup.missing, *setup.invalid}
    return [name for name in MAIL_SETTING_NAMES if name in found]


# ── 묶음 제한 ──────────────────────────────────────────────
def throttled(last_sent_at: datetime | None, now: datetime, per_seconds: float = 60) -> bool:
    """마지막으로 보낸 지 per_seconds 가 안 됐으면 True — 메일만 건너뛴다(알림함에는 남는다)."""
    if last_sent_at is None or per_seconds <= 0:
        return False
    return (now - last_sent_at).total_seconds() < per_seconds


def throttle_key(notification: Notification) -> str:
    """묶음 제한을 세는 단위 — 사용자 알림은 받는 사람, 관리자 알림은 보낸 쪽."""
    if notification.audience == "user":
        return f"user:{notification.user}"
    return f"admin:{notification.actor or '-'}"


# ── 갈래 ───────────────────────────────────────────────────
@dataclass(frozen=True)
class MailDecision:
    send: bool
    reason: DeliveryReason = ""
    to: str | None = None  # 사용자 알림일 때 받는 주소(관리자 알림의 주소는 조립이 안다)


def mail_route(
    notification: Notification,
    prefs: NotifyPrefs | None,
    setup: MailSetup,
    *,
    is_throttled: bool = False,
) -> MailDecision:
    """이 알림을 메일로도 보낼지. 보내지 않으면 사유(열거값)."""
    if notification.inbox_only:
        return MailDecision(False, "inbox_only")
    if notification.audience == "admin":
        if not setup.ready:
            return MailDecision(False, "mail_not_ready")
        if not setup.admin_ready:
            return MailDecision(False, "no_admin_address")
        if is_throttled:
            return MailDecision(False, "throttled")
        return MailDecision(True)
    if not setup.ready:
        return MailDecision(False, "mail_not_ready")
    if not is_staff_key(notification.user):
        return MailDecision(False, "not_staff")
    if prefs is None or prefs.mail_off:
        return MailDecision(False, "mail_off" if prefs is not None else "no_address")
    to = normalize_work_mail(prefs.email)
    if to is None:
        return MailDecision(False, "no_address")
    if is_throttled:
        return MailDecision(False, "throttled")
    return MailDecision(True, "", to)


# ── 알림의 꼴 ──────────────────────────────────────────────
_LINK = re.compile(r"/[A-Za-z0-9/_\-.~?=&%#:+,@!]*")


def safe_link(link: object) -> str | None:
    """앱 안 경로만 — `/` 로 시작하는 상대 경로. `//host`·`/\\host`·주소(scheme)·빈칸·제어 문자·
    `..` 조각은 거절(None)."""
    if not isinstance(link, str) or not link or len(link) > MAX_LINK:
        return None
    if _LINK.fullmatch(link) is None or link.startswith("//"):
        return None
    path = link.split("?", 1)[0].split("#", 1)[0]
    if ".." in path.split("/"):
        return None
    return link


def problem(notification: Notification) -> str | None:
    """받을 수 없는 알림이면 까닭(로그용 짧은 말), 아니면 None."""
    if not is_notification_id(notification.id):
        return "id"
    if not notification.title:
        return "title"
    if safe_link(notification.link) is None:
        return "link"
    if notification.audience == "user":
        if not is_user_key(notification.user):
            return "user"
    elif notification.user is not None:
        return "user"
    if notification.actor is not None and not is_user_key(notification.actor):
        return "actor"
    return None


# ── 알림함 ─────────────────────────────────────────────────
def trim[T](items: Sequence[T], keep: int) -> list[T]:
    """오래된 것부터 버려 최근 keep 건만 남긴다(items 는 오래된 것이 앞)."""
    if keep <= 0:
        return []
    return list(items[-keep:])


def unread_count(items: Sequence[Notification]) -> int:
    return sum(1 for item in items if not item.read)


# ── 권한 ───────────────────────────────────────────────────
def may_open_inbox(viewer_key: str, box: str) -> bool:
    """사용자 알림함은 본인만 — 관리자도 남의 알림함을 열지 않는다."""
    return is_user_key(viewer_key) and viewer_key == box


def may_open_admin(principal: Principal | None) -> bool:
    """관리자 알림함·관리자 화면은 관리자 토큰만."""
    return principal is not None and principal.is_admin


def may_set_address(principal: Principal | None) -> bool:
    """메일 주소는 사번 계정만 넣을 수 있다(공용 계정·관리자 토큰은 아니다)."""
    return principal is not None and principal.kind == "staff"


# ── 하루 한 번 할 일 ───────────────────────────────────────
def in_quiet(now: time, quiet_from: time, quiet_to: time) -> bool:
    """돌리지 않는 시간대인가(양 끝 포함). 자정을 넘는 구간도 받는다."""
    if quiet_from <= quiet_to:
        return quiet_from <= now <= quiet_to
    return now >= quiet_from or now <= quiet_to


def job_due(
    last_date: date | None,
    now: datetime,
    *,
    run_at: time,
    quiet_from: time,
    quiet_to: time,
) -> bool:
    """오늘 아직 돌지 않았고, 지금이 정한 시각 이후이고, 돌리지 않는 시간대가 아니면 True.
    now 는 서버의 로컬 시각."""
    if last_date is not None and last_date >= now.date():
        return False
    clock = now.time().replace(tzinfo=None)
    return clock >= run_at and not in_quiet(clock, quiet_from, quiet_to)


_JOB_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")


def is_job_name(value: object) -> bool:
    return isinstance(value, str) and _JOB_NAME.fullmatch(value) is not None


# ── 화면 이름 ──────────────────────────────────────────────
KIND_LABELS: dict[str, str] = {
    "deadline": "기한",
    "share": "공유",
    "feedback": "오류·건의",
    "system": "안내",
}
MAIL_ERROR_LABELS: dict[str, str] = {
    "connect": "메일 서버에 연결하지 못했습니다",
    "tls": "암호화 연결을 맺지 못했습니다",
    "auth": "메일 서버 로그인에 실패했습니다",
    "rejected": "메일 서버가 받지 않았습니다",
    "timeout": "메일 서버가 응답하지 않았습니다",
    "unknown": "기한 안에 끝나지 않아 보냈는지 확인하지 못했습니다",
    "cancelled": "보내기 전에 서버가 꺼졌습니다",
    "other": "알 수 없는 오류",
}


def kind_label(kind: str) -> str:
    return KIND_LABELS.get(kind, "알림")


def mail_error_label(error: str) -> str:
    return MAIL_ERROR_LABELS.get(error, MAIL_ERROR_LABELS["other"])


# 다시 보내지 않는 오류 — 결과를 모르거나(두 통이 될 수 있다) 프로세스가 끝났다
NO_RETRY_ERRORS = frozenset({"unknown", "cancelled"})


def retry_note(*, attempt: int, final: bool) -> str:
    """메일 실패 기록 한 줄에 붙일 말 — 그 뒤에 어떻게 했는가."""
    if not final:
        return "잠시 뒤 한 번 다시 보냅니다"
    return "다시 보냈으나 실패했습니다" if attempt >= 2 else "다시 보내지 않았습니다"
