"""고른 문단을 AI 로 고친 결과 (ADR 0134, 계약 docs/contracts/editor.md 9절).

저장하는 것이 아니다 — 후보와 차이를 화면에 보이는 꼴이다. 화면에서 [적용]한 글은 여느 편집처럼 자동
저장으로 돌아온다. 요청 종류와 상한은 `edit_doc.RewriteSettings`(config/editor.yaml ai).
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from rra.domain.models.edit_doc import EditParagraph, _Model

DiffOp = Literal["same", "add", "del"]
# changed 고친 글이 있다 · same 고칠 것이 없었다 · kept 받아들일 글이 없어 원래 글을 둔다
ChangeState = Literal["changed", "same", "kept"]
# warn 뜻이 바뀌었을 수 있다 · faint 말이 더해지거나 빠졌거나 결만 다르다 (`rules/edit_levels`)
NoticeLevel = Literal["warn", "faint"]


class DiffPart(_Model):
    op: DiffOp
    text: str


class NoticeSpot(_Model):
    """견주어 볼 자리 — 원래 글의 구절과 고친 글의 구절. 한쪽에만 있으면 다른 쪽은 빈 글."""

    before: str = ""
    after: str = ""


class RewriteNotice(_Model):
    """고친 글을 적용하기 전에 볼 것 — 막지는 않는다."""

    code: str
    level: NoticeLevel = "warn"
    message: str
    items: list[str] = Field(default_factory=list)
    spots: list[NoticeSpot] = Field(default_factory=list)


class DroppedSentence(_Model):
    text: str
    reason: str
    message: str


class PassageChange(_Model):
    """원래 문단 하나와 그 자리에 들어갈 문단들."""

    id: str
    state: ChangeState = "kept"
    before: str = ""
    blocks: list[EditParagraph] = Field(default_factory=list)  # kept 면 원래 문단 그대로
    diff: list[DiffPart] = Field(default_factory=list)
    notices: list[RewriteNotice] = Field(default_factory=list)
    dropped: list[DroppedSentence] = Field(default_factory=list)


class RewriteResult(_Model):
    cell: str
    action: str
    # ok 적용할 것이 있다 · none 받아들일 글이 없다 · failed AI 가 답하지 못했다
    status: Literal["ok", "none", "failed"] = "none"
    message: str = ""
    notes: list[str] = Field(default_factory=list)  # 따르지 않은 요청·다르게 나온 길이
    changes: list[PassageChange] = Field(default_factory=list)
