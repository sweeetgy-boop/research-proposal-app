"""종이 한 부 (ADR 0147) — 쪽 틀·한글 파일·화면이 함께 읽는, 찍을 글이 모두 정해진 모양.

`rules/periodical_layout.sheet` 가 호와 설정에서 만든다. 그리는 쪽(어댑터)은 여기 있는 글을 옮기기만
하고 번호·문구를 스스로 정하지 않는다. 내부 번호(`n1`)는 `numbers` 로 바꿔 찍는다.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.periodical import IssueKind
from rra.domain.models.periodical_content import Content


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SheetSource(_Model):
    number: int
    item: str
    text: str  # "매체, 제목, 2026. 12. 23."
    url: str = ""


class SheetGap(_Model):
    """소식이 없는 갈래에 찍는 줄."""

    lane: str
    label: str
    text: str


class PeriodicalSheet(_Model):
    kind: IssueKind
    masthead: str  # 제호
    kind_label: str  # 주간·월간
    issue_label: str  # "제3호", 확정 전이면 "호수 미정"
    period_label: str  # "2027년 1월 1주"
    range_label: str  # "2027. 1. 4. ~ 1. 10."
    department: str
    cover_title: str
    cover_subtitle: str
    content: Content
    numbers: dict[str, int] = Field(default_factory=dict)  # 소식 id → 찍는 번호
    lane_labels: dict[str, str] = Field(default_factory=dict)
    field_labels: dict[str, str] = Field(default_factory=dict)
    pages: dict[str, int] = Field(default_factory=dict)  # '한눈에' 줄의 id → 이어지는 쪽
    gaps: list[SheetGap] = Field(default_factory=list)
    sources: list[SheetSource] = Field(default_factory=list)
    meaning_heading: str = ""
    notes: list[str] = Field(default_factory=list)  # 마지막 쪽 아래에 찍는 줄
