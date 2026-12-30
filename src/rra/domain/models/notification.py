"""알림 (ADR 0093) — 앱 안 알림함·사내 업무메일·관리자 알림이 함께 쓰는 값.

- `Notification`: 알림 하나. 기능(기한·공유·오류·건의 …)은 이것을 만들어 `NotifierPort.notify` 에
  넘기기만 한다. `title` 은 **앱 안 알림함에만** 보이는 한 줄이다 — 사용자에게 가는 메일의 제목·
  본문에는 들어가지 않는다(메일 문구는 `rules/notify.user_mail` 의 고정 문구 + 앱 주소뿐).
- `MailNote`: **관리자 알림 메일에만** 쓰는 제목·본문 줄(오류·건의가 준다). 사용자 알림에 붙여도
  쓰이지 않는다.
- `NotifyPrefs`: 받는 사람의 알림 설정 — 사내 업무메일 주소(본인이 넣는다)와 받지 않기.
- `Delivery`: 갈래 하나의 결과. 알림은 호출한 기능을 실패시키지 않는다 — 실패도 값으로 돌려준다.

받는 사람·보낸 쪽은 소유자 키(가명 — `auth_policy.run_user`)로만 적는다. 사번·이름·메일 주소는
알림에 들어가지 않는다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Audience = Literal["user", "admin"]
NotificationKind = Literal["deadline", "share", "feedback", "system"]
Channel = Literal["inapp", "mail", "admin"]
# queued = 메일을 뒤에서 보내려고 맡겼다(요청은 기다리지 않는다) — 결과는 메일 실패 기록에서 본다
DeliveryStatus = Literal["sent", "queued", "skipped", "failed"]
# 건너뛰거나 실패한 사유 — 열거값만(주소·본문·오류 문구 없음). 화면에는 내보내지 않는다.
DeliveryReason = Literal[
    "",  # 보냄
    "inbox_only",  # 부른 쪽이 메일은 보내지 말라고 했다
    "invalid",  # 알림의 꼴이 맞지 않음(받는 사람·주소 등)
    "store_failed",  # 알림함에 쓰지 못함
    "mail_not_ready",  # 메일 설정이 없다(또는 꼴이 맞지 않는다)
    "not_staff",  # 사번 계정이 아니다 — 메일은 사번 계정에게만
    "no_address",  # 받는 사람이 사내 업무메일 주소를 넣지 않았다
    "mail_off",  # 받는 사람이 받지 않기를 켰다
    "no_admin_address",  # 관리자 알림을 받을 주소(FEEDBACK_EMAIL_TO)가 없다
    "throttled",  # 묶음 제한 — 알림함에는 남고 메일만 건너뛴다
    "send_failed",  # 메일을 뒤에서 보내도록 맡기지 못했다
]
# unknown = 기한을 넘겨 포기했는데 보냈는지 알 수 없다(다시 보내지 않는다 — 두 통보다 빠지는 쪽)
# cancelled = 보내기 전·다시 보내기를 기다리는 중에 프로세스가 끝났다
MailError = Literal[
    "connect", "tls", "auth", "rejected", "timeout", "unknown", "cancelled", "other"
]

# 정해진 글로 나가는 알림 — 글은 rules/notify.LETTER_TEXT. 메일에는 그 글과 알림의 주소만 간다
Letter = Literal[
    "", "periodical_ready", "periodical_nothing", "periodical_no_weeklies", "periodical_unfinished"
]

ID_PREFIX = "n-"
ID_BYTES = 8
MAX_TITLE = 200
MAX_LINK = 300
MAX_MAIL_SUBJECT = 120
MAX_MAIL_LINES = 40
MAX_MAIL_LINE = 500


def notification_id(token: str) -> str:
    """`n-<16자 소문자 16진수>` — 알림함 안에서 한 건을 가리키는 번호. 임의 글자(`ID_BYTES` 바이트의
    16진수)는 밖에서 받는다."""
    return f"{ID_PREFIX}{token}"


class MailNote(BaseModel):
    """관리자 알림 메일의 제목과 본문 줄. 정리(줄바꿈·제어 문자 제거, 길이 상한)는
    `rules/notify.admin_mail` 이 한다 — 여기서는 모양만 받는다."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    subject: str = ""
    lines: list[str] = Field(default_factory=list)


class Notification(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = ""  # 비우면 알림을 받는 쪽(NotifyRouter)이 붙인다
    audience: Audience
    user: str | None = None  # 받는 사람의 소유자 키(가명). 관리자 알림은 None
    kind: NotificationKind
    title: str  # 앱 안 알림함에만 보이는 한 줄
    link: str = "/"  # 앱 안 경로(`/projects/…`) — 바깥 주소는 받지 않는다
    actor: str | None = None  # 보낸 쪽 소유자 키 — 묶음 제한용
    created_at: str = ""  # 비우면 알림을 받는 쪽(NotifyRouter)이 지금 시각을 적는다
    read_at: str | None = None
    mail: MailNote | None = None  # 관리자 알림 메일에만 쓰인다
    # 보낼 때만 쓰고 알림함에 적지 않는다 — 옛 코드가 모르는 칸이 든 알림을 읽지 못한다
    letter: Letter = Field(default="", exclude=True)
    inbox_only: bool = Field(default=False, exclude=True)  # 메일은 이미 나갔다 — 알림함에만 넣는다

    @field_validator("title", mode="before")
    @classmethod
    def _one_line(cls, value: object) -> object:
        """한 줄로 — 줄바꿈·제어 문자는 빈칸으로, 길면 자른다(알림을 만드는 기능이 예외를 받지
        않게 고쳐서 받는다)."""
        if not isinstance(value, str):
            return value
        text = "".join(ch if ch.isprintable() else " " for ch in value)
        return " ".join(text.split())[:MAX_TITLE]

    @property
    def read(self) -> bool:
        return bool(self.read_at)


class NotifyPrefs(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    email: str | None = None  # 사내 업무메일 주소(정규화된 것만 저장한다)
    mail_off: bool = False  # 메일 받지 않기


class Delivery(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    channel: Channel
    status: DeliveryStatus
    reason: DeliveryReason = ""


class MailFailure(BaseModel):
    """메일 보내기 실패 기록 한 줄 — 시각·종류·오류 종류만. 주소·제목·본문은 없다."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    at: str
    audience: Audience
    kind: NotificationKind
    error: MailError
    attempt: int = 1  # 1 = 처음, 2 = 다시 보내기
    final: bool = False  # 다시 보내기까지 실패


class JobRun(BaseModel):
    """하루 한 번 하는 일의 마지막 실행 — 날짜·결과·오류 종류만."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    date: str  # YYYY-MM-DD (로컬 날짜)
    at: str = ""
    # started = 돌기 시작함(끝나면 ok·failed 로 바뀐다 — 남아 있으면 도는 중이거나 중간에 멈춘 것)
    status: Literal["started", "ok", "failed"] = "ok"
    error: str = ""  # 예외 종류 이름만
