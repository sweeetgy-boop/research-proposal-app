"""오류·건의 규칙 (ADR 0098) — 무엇을 받고, 화면 위치를 어떻게 가리고, 메일에 무엇을 적는가.
순수 함수.

지키는 것:
- 앱이 자동으로 붙이는 화면 정보에는 **제안서·과제·문서 번호와 제목이 남지 않는다** — 경로의 번호
  조각은 `:id` 로 바꾸고(`mask_path`), 물음표 뒤(검색어·번호가 들어갈 수 있다)는 버린다. 화면 이름은
  한 줄로 정리하고 번호 꼴 글자를 지운다(`screen_name`).
- 메일 문구(`mail_note`)는 `FeedbackView` 만 받는다 — 그 값에는 소유자 키가 없다. 사번 계정은
  "직원"으로만 적힌다. 제안서 본문·제목·첨부는 받는 인자에 없으므로 실릴 길이 없다.
- 같은 사람의 접수는 간격과 하루 건수로 묶는다(`intake_block`) — 도배 방지. 메일의 1분 1통은 알림
  포트가 한다(ADR 0093, 관리자 알림의 `actor`).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.feedback import (
    MAX_PATH,
    MAX_SCREEN,
    MAX_TEXT,
    MAX_VERSION,
    AccountKind,
    FeedbackKind,
    FeedbackReport,
    FeedbackStatus,
    FeedbackView,
)
from rra.domain.models.notification import MAX_MAIL_LINE, MailNote


# ── 설정 (config/feedback.yaml) ────────────────────────────
class FeedbackSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    max_chars: int = Field(default=MAX_TEXT, ge=10, le=MAX_TEXT)  # 내용 글자 수 상한
    min_interval_seconds: int = Field(default=10, ge=0, le=3600)  # 같은 사람의 접수 간격
    per_day: int = Field(default=50, ge=1, le=10_000)  # 같은 사람이 24시간에 보낼 수 있는 건수
    # 공용 계정 전체가 24시간에 보낼 수 있는 건수 — 공용 계정은 세션마다 따로 세므로 계정 전체에도
    # 상한을 둔다
    guest_per_day: int = Field(default=200, ge=1, le=100_000)
    keep: int = Field(default=5000, ge=10, le=100_000)  # 남기는 최근 건수
    list_limit: int = Field(default=200, ge=1, le=1000)  # 관리자 목록 한 번에 보이는 건수


# ── 이름표 (화면·메일에 보이는 말) ─────────────────────────
KINDS: tuple[FeedbackKind, ...] = ("bug", "idea")
STATUSES: tuple[FeedbackStatus, ...] = ("new", "seen", "done")
KIND_LABELS: dict[str, str] = {"bug": "오류", "idea": "건의"}
ACCOUNT_LABELS: dict[str, str] = {"staff": "직원", "guest": "공용 계정", "admin": "관리자"}
STATUS_LABELS: dict[str, str] = {"new": "새 접수", "seen": "확인함", "done": "처리함"}
UNKNOWN_SCREEN = "이름 없는 화면"
ADMIN_LINK = "/admin?tab=feedback"  # 관리자 화면의 오류·건의 탭


def kind_label(kind: str) -> str:
    return KIND_LABELS.get(kind, "건의")


def account_kind(principal_kind: object) -> AccountKind:
    """로그인 종류 → 저장하는 계정 종류. 모르는 값은 가장 권한이 낮은 쪽(공용 계정)으로 적는다."""
    if principal_kind == "admin":
        return "admin"
    return "staff" if principal_kind == "staff" else "guest"


def account_label(kind: str) -> str:
    """계정 종류의 표시 — 사번 계정은 "직원"으로만(사번·가명은 어디에도 적지 않는다)."""
    return ACCOUNT_LABELS.get(kind, "공용 계정")


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, "새 접수")


# ── 내용 ───────────────────────────────────────────────────
RejectReason = Literal["empty", "too_long", "kind"]
REJECT_MESSAGES: dict[str, str] = {
    "empty": "내용을 적어 주십시오.",
    "too_long": "내용이 너무 깁니다. 줄여서 다시 보내 주십시오.",
    "kind": "오류와 건의 가운데 하나를 골라 주십시오.",
}


class FeedbackRejected(ValueError):
    """받을 수 없는 접수 — `reason` 은 열거값, 화면 문구는 `message`."""

    def __init__(self, reason: RejectReason):
        super().__init__(reason)
        self.reason: RejectReason = reason

    @property
    def message(self) -> str:
        return REJECT_MESSAGES[self.reason]


def _printable(text: str, *, keep_newline: bool) -> str:
    """제어 문자·보이지 않는 서식 문자를 지운다(탭은 빈칸으로, 줄바꿈은 고를 수 있다)."""
    out: list[str] = []
    for ch in text:
        if ch == "\n" and keep_newline:
            out.append(ch)
        elif ch in "\t\n\r\v\f\u2028\u2029":
            out.append(" ")
        elif ch.isprintable():
            out.append(ch)
    return "".join(out)


def clean_text(text: object, max_chars: int = MAX_TEXT) -> str:
    """사용자가 쓴 글 정리 — 제어 문자 제거, 줄 끝 빈칸·줄 안의 겹친 빈칸 정리, 빈 줄은 하나까지.
    줄바꿈은 살린다. 빈 글·상한을 넘는 글은 `FeedbackRejected`(조용히 자르지 않는다 — 잘린 건의는
    뜻이 달라질 수 있다)."""
    if not isinstance(text, str):
        raise FeedbackRejected("empty")
    body = _printable(text.replace("\r\n", "\n").replace("\r", "\n"), keep_newline=True)
    lines: list[str] = []
    for raw in body.split("\n"):
        line = " ".join(raw.split())
        if not line and (not lines or not lines[-1]):
            continue  # 맨 앞의 빈 줄·잇단 빈 줄
        lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    cleaned = "\n".join(lines)
    if not cleaned:
        raise FeedbackRejected("empty")
    if len(cleaned) > min(max_chars, MAX_TEXT):
        raise FeedbackRejected("too_long")
    return cleaned


def check_kind(kind: object) -> FeedbackKind:
    if kind == "bug":
        return "bug"
    if kind == "idea":
        return "idea"
    raise FeedbackRejected("kind")


# ── 화면 위치 ──────────────────────────────────────────────
ID_MARK = ":id"
MAX_SEGMENTS = 8
# 화면 주소의 고정 조각 — 소문자 낱말(과 `-`)뿐이다. 숫자·대문자·밑줄·한글·`%` 가 하나라도 있으면
# 번호로 보고 가린다(제안서 `<14자리>-<8자 16진수>`, 과제 `p-…`, 문서 `d-…`, 그 밖의 값 전부).
_WORD = re.compile(r"[a-z]{1,24}(?:-[a-z]{1,24}){0,3}")
# 낱말 꼴이어도 번호일 수 있는 것 — `p-`·`d-` 뒤에 12자(소문자만으로 된 번호가 나올 수 있다)
_ID_LIKE = re.compile(r"[a-z]-[a-z0-9]{12}")
# 화면 이름에 섞여 들어온 번호 꼴(웹이 잘못 보냈을 때를 대비해 지운다)
_ID_IN_TEXT = re.compile(r"\d{14}-[0-9a-f]{8}|\b[a-z]-[a-z0-9]{12}\b")


def mask_path(path: object) -> str:
    """앱 안 경로 → 번호를 가린 경로. `/runs/20261219103000-ab12cd34/draft` → `/runs/:id/draft`.

    - 물음표·`#` 뒤는 버린다(검색어·과제 번호가 들어갈 수 있다).
    - `/` 로 시작하는 앱 안 경로만 받는다 — 바깥 주소(`//host`·`https:`)·역슬래시·제어 문자가 있거나
      너무 길면 빈 값("모름")이다.
    - 조각마다: 소문자 낱말이면 그대로, 아니면 `:id`. 조각이 많으면 앞의 8개만 남긴다."""
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("//"):
        return ""
    if len(path) > 2000 or "\\" in path or any(not ch.isprintable() for ch in path):
        return ""
    bare = path.split("?", 1)[0].split("#", 1)[0]
    out: list[str] = []
    for piece in bare.split("/"):
        if not piece:
            continue
        if len(out) >= MAX_SEGMENTS:
            break
        plain = _WORD.fullmatch(piece) is not None and _ID_LIKE.fullmatch(piece) is None
        out.append(piece if plain else ID_MARK)
    return ("/" + "/".join(out))[:MAX_PATH]


def version_text(version: object) -> str:
    """앱 버전(배포 커밋 앞 7자 등) — 한 줄·40자. 모르면 빈 값."""
    if not isinstance(version, str):
        return ""
    return " ".join(_printable(version, keep_newline=False).split())[:MAX_VERSION]


def screen_name(screen: object, masked_path: str = "") -> str:
    """웹이 보낸 화면 이름 정리 — 한 줄, 제어 문자 제거, 번호 꼴 글자 제거, 60자. 서버는 이 글자를
    믿지 않는다(웹은 경로 표시에서 제목을 뺀 이름을 보낸다 — 그래도 번호 꼴은 한 번 더 지운다).
    비어 있으면 가린 경로, 그것도 없으면 "이름 없는 화면"."""
    text = _printable(screen, keep_newline=False) if isinstance(screen, str) else ""
    text = " ".join(_ID_IN_TEXT.sub(" ", text).split())[:MAX_SCREEN].strip()
    return text or masked_path[:MAX_SCREEN] or UNKNOWN_SCREEN


# ── 메일 (관리자에게 가는 한 통 — 보내기·1분 1통·다시 보내기는 알림 포트가 한다) ──
MAIL_SUBJECT_HEAD = "[Research Studio] 오류 또는 건의"
MAIL_TEXT_LINES = 28  # 본문에 싣는 내용 줄 수 — 넘으면 줄이고 관리자 화면을 가리킨다
MAIL_MORE = "… (이하 줄임 — 전체 내용은 관리자 화면에 있습니다)"
MAIL_FOOT = "관리자 화면의 오류·건의 탭에서 확인하고 상태를 바꿀 수 있습니다."
KST = timezone(timedelta(hours=9))  # 한국 시각(서머타임 없음)


def _when(created_at: str) -> str:
    """UTC ISO 시각 → "2026-12-20 14:03 (한국 시각)". 읽을 수 없으면 빈 값."""
    try:
        at = datetime.fromisoformat(created_at)
    except (TypeError, ValueError):
        return ""
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return f"{at.astimezone(KST):%Y-%m-%d %H:%M} (한국 시각)"


def _one_line(text: str) -> str:
    return " ".join(_printable(text, keep_newline=False).split())


def _wrap(line: str, width: int) -> list[str]:
    return [line[i : i + width] for i in range(0, len(line), width)] or [""]


def mail_subject(screen: str) -> str:
    """ "[Research Studio] 오류 또는 건의 — <화면 이름>" (한 줄 — 헤더 주입 문자는 빈칸이 된다)."""
    return f"{MAIL_SUBJECT_HEAD} — {_one_line(screen) or UNKNOWN_SCREEN}"


def mail_note(view: FeedbackView) -> MailNote:
    """관리자 알림 메일의 제목·본문 줄. **`FeedbackView` 만 받는다** — 소유자 키·사번·제안서 제목·
    본문·첨부는 이 값에 없다. 계정은 종류의 이름("직원"·"공용 계정"·"관리자")으로만 적는다.
    줄마다 한 줄로 정리한다(줄바꿈·제어 문자 제거) — 길이·줄 수 상한은 알림 규칙이 한 번 더 본다."""
    text_lines: list[str] = []
    for raw in view.text.split("\n"):
        text_lines += _wrap(_one_line(raw), MAX_MAIL_LINE)
    if len(text_lines) > MAIL_TEXT_LINES:
        text_lines = [*text_lines[: MAIL_TEXT_LINES - 1], MAIL_MORE]
    lines = [
        f"종류: {kind_label(view.kind)}",
        f"화면: {_one_line(view.screen) or UNKNOWN_SCREEN}",
        f"위치: {_one_line(view.path) or '-'}",
        f"계정: {account_label(view.account_kind)}",
        f"시각: {_when(view.created_at) or '-'}",
        f"앱 버전: {_one_line(view.app_version) or '-'}",
        "",
        "내용:",
        *text_lines,
        "",
        MAIL_FOOT,
    ]
    return MailNote(subject=mail_subject(view.screen), lines=lines)


def inbox_title(view: FeedbackView) -> str:
    """관리자 알림함에 보일 한 줄 — 종류와 화면 이름만(쓴 글은 넣지 않는다)."""
    return f"{kind_label(view.kind)} 접수 — {_one_line(view.screen) or UNKNOWN_SCREEN}"


# ── 접수 간격 (도배 방지) ──────────────────────────────────
BlockReason = Literal["too_soon", "daily_cap", "guest_cap"]
# 하루 상한은 "지난 24시간" 으로 센다 — 안내도 그 규칙대로(한 시간 뒤 다시, 응답 Retry-After 3600)
BLOCK_MESSAGES: dict[str, str] = {
    "too_soon": "방금 보낸 것이 접수됐습니다. 잠시 뒤에 다시 보내 주십시오.",
    "daily_cap": (
        "지난 24시간 동안 보낼 수 있는 건수를 넘었습니다. 한 시간쯤 뒤에 다시 보내 주십시오."
    ),
    "guest_cap": (
        "공용 계정으로 지난 24시간 동안 들어온 접수가 많습니다. 한 시간쯤 뒤에 다시 보내 주시거나 "
        "사번으로 로그인해 주십시오."
    ),
}
DAY = timedelta(hours=24)


def _parse(at: str) -> datetime | None:
    try:
        found = datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return None
    return found if found.tzinfo is not None else found.replace(tzinfo=UTC)


def intake_block(
    sent_at: Iterable[str], now: datetime, settings: FeedbackSettings
) -> BlockReason | None:
    """같은 사람이 앞서 보낸 시각들(`sent_at`)을 보고 지금 받을 수 없으면 사유, 받으면 None.

    - 마지막 접수 뒤 `min_interval_seconds` 가 **지나야** 받는다(딱 그 시각이면 받는다).
    - 지난 24시간의 접수가 `per_day` 건이면 받지 않는다.
    읽을 수 없는 시각·앞으로의 시각(시계가 뒤로 간 경우)은 "방금"으로 치지 않고 건수에만 센다."""
    recent = 0
    last: datetime | None = None
    for raw in sent_at:
        at = _parse(raw)
        if at is None:
            continue
        if now - at < DAY:
            recent += 1
        if at <= now and (last is None or at > last):
            last = at
    if last is not None and (now - last).total_seconds() < settings.min_interval_seconds:
        return "too_soon"
    if recent >= settings.per_day:
        return "daily_cap"
    return None


def guest_block(
    guest_sent: Iterable[str], now: datetime, settings: FeedbackSettings
) -> BlockReason | None:
    """공용 계정 전체의 지난 24시간 접수가 `guest_per_day` 건이면 "guest_cap". 공용 계정은 여럿이
    한 계정을 쓰므로 간격·하루 건수는 세션마다 세고(`intake_key`), 계정 전체는 이 넉넉한 상한으로
    막는다."""
    recent = 0
    for raw in guest_sent:
        at = _parse(raw)
        if at is not None and now - at < DAY:
            recent += 1
    return "guest_cap" if recent >= settings.guest_per_day else None


SESSION_TAG = 16  # 세션 해시 앞 글자 수


def intake_key(owner: str, account: str, session: object = None) -> str:
    """접수 간격·하루 건수를 세는 키. 사번·관리자는 소유자 키 그대로. 공용 계정은 여럿이 한 계정을
    쓰므로 소유자 키에 **세션 쿠키의 SHA-256 앞 16자**를 붙인다(원문은 어디에도 남기지 않는다 —
    접속 주소는 쓰지 않는다). 세션이 없으면(토큰 등) 소유자 키 그대로."""
    if account != "guest" or not isinstance(session, str) or not session:
        return owner
    digest = hashlib.sha256(session.encode("utf-8")).hexdigest()[:SESSION_TAG]
    return f"{owner}#{digest}"


def retry_after(reason: BlockReason, settings: FeedbackSettings) -> int:
    """다시 보내 볼 때까지의 초(응답 `Retry-After`). 하루 상한은 한 시간 뒤에 다시 보게 한다."""
    return max(1, settings.min_interval_seconds) if reason == "too_soon" else 3600


# ── 목록·건수 ──────────────────────────────────────────────
_ID = re.compile(r"f-[0-9a-f]{16}")


def is_feedback_id(value: object) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def newest_first(reports: Sequence[FeedbackReport]) -> list[FeedbackReport]:
    """최근 것이 앞 — 시각이 같으면 나중에 저장된 것이 앞."""
    return [r for _, r in sorted(enumerate(reports), key=lambda p: (p[1].created_at, p[0]))][::-1]


def local_day(created_at: str) -> date | None:
    """접수 시각의 한국 날짜 — 기간별 건수는 이 날짜로 센다."""
    at = _parse(created_at)
    return at.astimezone(KST).date() if at is not None else None


def in_range(created_at: str, since: date | None, until: date | None) -> bool:
    """`since`~`until`(둘 다 그날 포함, 한국 날짜) 안의 접수인가. None 은 그쪽 끝이 열려 있다."""
    day = local_day(created_at)
    if day is None:
        return False
    return (since is None or day >= since) and (until is None or day <= until)


def count_by_kind(
    reports: Iterable[FeedbackReport], since: date | None = None, until: date | None = None
) -> dict[str, int]:
    """기간 안의 종류별 건수 `{"bug": n, "idea": n}` — 사용 실적이 쓴다."""
    out = dict.fromkeys(KINDS, 0)
    for report in reports:
        if in_range(report.created_at, since, until):
            out[report.kind] += 1
    return out


def trim[T](rows: Sequence[T], keep: int) -> list[T]:
    """최근 keep 건만 남긴다(뒤가 최근)."""
    return list(rows[-keep:]) if keep > 0 else []
