"""공유와 의견 (ADR 0103) — 작업 문서를 사번 계정 사용자에게 보기만·의견 쓰기 권한으로 연다.

- `Share`: 공유 한 건 — 문서(`doc_id`)·공유한 사람(`owner`, 문서 주인의 소유자 키)·받는 사람
  (`recipient`, 소유자 키 = 가명)·권한(`level`)·순번(`seq` — 화면의 "직원 1"·"직원 2")·메모 이름
  (`memo` — 공유한 사람이 붙인 글, 공유한 사람에게만 보인다). **사번 원문은 어디에도 없다** — 받는
  사람은 로그인과 같은 정규화·HMAC 으로 만든 소유자 키로만 적는다.
- `ShareComment`: 문서의 항목(`item_key` — 서식 항목 key 또는 기능이 정한 구획 key, 문서 전체는
  `whole`)에 달린 의견 한 건. 쓴 사람은 소유자 키(`author`)와 그때의 순번(`author_seq` — 0 = 문서
  주인)으로 적는다(공유를 거둬도 이름표가 바뀌지 않게). 해결 표시는 `resolved_at`·`resolved_by`.
- `ShareItem`: 공유 보기 화면에 그리는 본문 한 항목(읽기 전용) — `rules/shares.body_items` 가
  만든다.
- `SharesSettings`: `config/shares.yaml`.

여러 명이 같은 본문을 함께 고치는 기능은 없다 — 받은 사람은 본문을 고칠 수 없다(권한 표
`rules/shares.allows`).
"""

from __future__ import annotations

import secrets
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ShareLevel = Literal["view", "comment"]  # 보기만 | 의견 쓰기
LEVELS: tuple[ShareLevel, ...] = ("view", "comment")
LEVEL_LABELS: dict[str, str] = {"view": "보기만", "comment": "의견 쓰기"}

SHARE_PREFIX = "s-"
COMMENT_PREFIX = "c-"
MAX_COMMENT = 5000  # 의견 글의 절대 상한(설정으로 더 줄인다)
MAX_MEMO = 40
WHOLE_KEY = "whole"  # 문서 전체에 다는 의견의 항목 key
WHOLE_TITLE = "문서 전체"


def new_share_id() -> str:
    """`s-<12자 소문자 16진수>`."""
    return f"{SHARE_PREFIX}{secrets.token_hex(6)}"


def new_comment_id() -> str:
    """`c-<12자 소문자 16진수>`."""
    return f"{COMMENT_PREFIX}{secrets.token_hex(6)}"


class Share(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(default_factory=new_share_id)
    doc_id: str
    owner: str = Field(min_length=1, max_length=64)  # 공유한 사람 = 문서 주인의 소유자 키
    recipient: str = Field(min_length=1, max_length=64)  # 받는 사람의 소유자 키(가명)
    level: ShareLevel = "view"
    seq: int = Field(ge=1, le=10_000)  # 화면의 "직원 n"
    memo: str = Field(default="", max_length=MAX_MEMO)  # 공유한 사람에게만 보이는 메모 이름
    created_at: str = ""  # UTC ISO
    updated_at: str = ""


class ShareComment(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(default_factory=new_comment_id)
    doc_id: str
    item_key: str = Field(min_length=1, max_length=64)
    author: str = Field(min_length=1, max_length=64)  # 쓴 사람의 소유자 키
    author_seq: int = Field(default=0, ge=0, le=10_000)  # 0 = 문서 주인, n = "직원 n"
    # 문서 주인의 소유자 키 — 공유를 모두 거둔 뒤에도 문서가 남아 있는지 싸게 확인하는 데 쓴다(정리)
    doc_owner: str = Field(default="", max_length=64)
    body: str = Field(min_length=1, max_length=MAX_COMMENT)
    created_at: str = ""
    updated_at: str = ""
    resolved_at: str | None = None
    resolved_by: str | None = None  # 해결 표시한 사람의 소유자 키(문서 주인)

    @property
    def resolved(self) -> bool:
        return self.resolved_at is not None


class ShareItem(BaseModel):
    """공유 보기 화면의 본문 한 항목 — 읽기 전용 글."""

    model_config = ConfigDict(frozen=True)

    key: str
    title: str
    text: str = ""
    group: str = ""


class ProposalSharesSettings(BaseModel):
    """제안서(초안) 공유 스위치 (ADR 0128) — 작업 문서 공유(`enabled`)가 켜져 있어야 뜻이 있다."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False


class SharesSettings(BaseModel):
    """`config/shares.yaml`."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    proposals: ProposalSharesSettings = Field(default_factory=ProposalSharesSettings)
    comment_max_chars: int = Field(default=2000, ge=10, le=MAX_COMMENT)  # 의견 글 상한
    max_shares_per_doc: int = Field(default=20, ge=1, le=200)  # 문서 하나를 공유할 수 있는 사람 수
    max_comments_per_doc: int = Field(default=500, ge=10, le=10_000)  # 문서 하나의 의견 수
    memo_max_chars: int = Field(default=20, ge=0, le=MAX_MEMO)  # 메모 이름 글자 수 상한
    # 등록되지 않은 사번을 넣은 횟수 — 한 시간에 이보다 많으면 잠시 막는다(사번 맞히기 방지)
    lookup_failures_per_hour: int = Field(default=10, ge=1, le=1000)
    # 지워진 문서의 공유·의견 정리 — 과제 응답(과제마다 불린다)에서는 이 간격에 한 번만 훑는다.
    # 받은 문서 목록·주인의 공유 목록에서는 늘 훑는다
    sweep_interval_seconds: int = Field(default=60, ge=0, le=86_400)
