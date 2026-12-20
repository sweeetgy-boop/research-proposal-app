"""오류·건의 접수 (ADR 0098) — 사용자가 어느 화면에서든 보내는 오류 신고·건의 한 건.

- `FeedbackReport`: 저장하는 값 전부. 내용(`text`)·화면 위치(`screen` 사람이 읽는 화면 이름,
  `path` 번호를 가린 앱 안 경로)·계정 종류·시각·앱 버전·처리 상태, 그리고 보낸 사람의 소유자 키
  (`owner`, 가명). `owner` 는 **도배 방지(접수 간격)와 메일 묶음 제한에만** 쓴다 — 목록 응답·메일·
  로그 어디에도 내보내지 않는다.
- `FeedbackView`: 밖으로 나가는 모양(관리자 목록·메일의 재료). **`owner` 칸이 없다** — 메일 문구를
  만드는 규칙(`rules/feedback.mail_note`)은 이 값만 받으므로 소유자 키가 메일에 실릴 길이 없다.

사번·이름·메일 주소·제안서 제목·제안서 번호·제안서 본문·첨부는 어떤 칸에도 들어가지 않는다. 앱이
자동으로 붙이는 것은 화면 이름과 번호를 가린 경로뿐이다(사용자가 글 칸에 직접 적은 것은 그대로다 —
화면이 "사번·비밀번호·제안서 본문은 적지 마십시오"라고 안내한다).
"""

from __future__ import annotations

import secrets
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FeedbackKind = Literal["bug", "idea"]  # 오류 | 건의
AccountKind = Literal["staff", "guest", "admin"]  # 사번 계정 | 공용 계정 | 관리자 토큰
FeedbackStatus = Literal["new", "seen", "done"]  # 새 접수 | 확인함 | 처리함

ID_PREFIX = "f-"
MAX_TEXT = 2000  # 내용의 상한(설정으로 더 줄일 수 있다) — 이보다 긴 값은 모델이 받지 않는다
MAX_SCREEN = 60
MAX_PATH = 200
MAX_VERSION = 40


def new_feedback_id() -> str:
    """`f-<16자 소문자 16진수>` — 접수 한 건을 가리키는 번호(관리자 화면의 상태 바꾸기에 쓴다)."""
    return f"{ID_PREFIX}{secrets.token_hex(8)}"


class FeedbackView(BaseModel):
    """밖으로 나가는 접수 한 건 — 소유자 키가 없다."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    kind: FeedbackKind
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    screen: str = Field(max_length=MAX_SCREEN)  # 사람이 읽는 화면 이름
    path: str = Field(max_length=MAX_PATH)  # 번호를 가린 앱 안 경로 (`/runs/:id/draft`)
    account_kind: AccountKind
    created_at: str  # UTC ISO 시각
    app_version: str = Field(default="", max_length=MAX_VERSION)  # 배포 버전(커밋 앞 7자)
    status: FeedbackStatus = "new"


class FeedbackReport(FeedbackView):
    """저장하는 접수 한 건 = 밖으로 나가는 값 + 보낸 사람의 소유자 키."""

    id: str = Field(default_factory=new_feedback_id)
    owner: str  # 소유자 키(가명) — 접수 간격·메일 묶음 제한용. 밖으로 내보내지 않는다
    # 접수 간격을 세는 키 — 사번·관리자는 소유자 키와 같고(빈 값), 공용 계정은 소유자 키 + 세션
    # 쿠키의 해시 앞 16자(`rules.feedback.intake_key`). 세션 원문은 저장하지 않는다.
    # 밖으로 내보내지 않는다
    intake: str = Field(default="", max_length=120)

    def view(self) -> FeedbackView:
        """소유자 키를 뗀 값 — 목록 응답과 메일은 이것만 쓴다."""
        return FeedbackView(**self.model_dump(exclude={"owner", "intake"}))
