"""종이 한 부 (ADR 0147) — 쪽 틀·한글 파일·화면이 함께 읽는, 찍을 글이 모두 정해진 모양.

`rules/periodical_layout.sheet` 가 호와 설정에서 만든다. 그리는 쪽(어댑터)은 여기 있는 글을 옮기기만
하고 번호·문구를 스스로 정하지 않는다. 내부 번호(`n1`)는 `numbers` 로 바꿔 찍는다.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.periodical import IssueKind, Strip
from rra.domain.models.periodical_content import Content
from rra.domain.models.periodical_settings import Palette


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


class SheetField(_Model):
    """분야 한 쪽의 머리. 글은 `content.field_pages` 의 같은 차례에 있다."""

    field: str  # 설정의 id
    number: int  # 1부터
    label: str
    page: int  # 쪽 번호
    empty: str = ""  # 고른 소식이 없을 때만 — 찾지 않음·찾았지만 없음·연결하지 못함
    searched: str = ""  # 찾아본 자료원 한 줄


class SheetStudy(_Model):
    """연구 자료마다 찍는 말."""

    side: Literal["world", "home"]
    label: str = ""  # "국가 과제"
    line: str = ""  # "가상대학교 · 2031. 3. 4."


class SheetFoot(_Model):
    """쪽 아래의 출처 한 줄."""

    number: int
    text: str


class PeriodicalSheet(_Model):
    kind: IssueKind
    masthead: str  # 제호
    kind_label: str  # 주간·월간
    issue_label: str  # "제3호", 확정 전이면 "호수 미정"
    period_label: str  # "2027년 1월 1주", 월간은 "2027년 1월호"
    range_label: str  # "2027. 1. 4. ~ 1. 10.", 끝나지 않은 달이면 " (1월 31일 오전 기준)" 이 붙는다
    department: str
    cover_title: str
    cover_subtitle: str
    palette: Palette
    strip: Strip  # 2쪽 머리 띠의 자리
    accent: str = ""  # '한눈에' 에서 강조색을 쓰는 하나
    content: Content
    numbers: dict[str, int] = Field(default_factory=dict)  # 소식 id → 찍는 번호
    lane_labels: dict[str, str] = Field(default_factory=dict)
    field_labels: dict[str, str] = Field(default_factory=dict)
    pages: dict[str, int] = Field(default_factory=dict)  # '한눈에' 줄의 id → 이어지는 쪽
    layout: str = ""  # Issue.layout
    fields: list[SheetField] = Field(default_factory=list)
    feet: dict[int, list[SheetFoot]] = Field(default_factory=dict)  # 쪽 → 그 쪽에서 쓴 출처
    studies: dict[str, SheetStudy] = Field(default_factory=dict)  # 연구 자료 id → 찍는 말
    see: dict[str, int] = Field(default_factory=dict)  # "lead"·"deep" → 쪽 번호
    related: dict[str, str] = Field(default_factory=dict)  # 소식 id → "전기·차량"
    gaps: list[SheetGap] = Field(default_factory=list)
    sources: list[SheetSource] = Field(default_factory=list)
    meaning_heading: str = ""
    empty_week: str = ""  # 월간 흐름표에서 소식이 없는 주
    week_notes: dict[str, str] = Field(default_factory=dict)  # 주의 첫날 → 다르게 적을 말
    proposal_note: str = ""  # 월간 7쪽 아래
    notes_heading: str = ""
    notes: list[str] = Field(default_factory=list)  # 마지막 쪽의 "읽기 전에"

    def empty_line(self, week: date) -> str:
        """흐름표에서 줄이 없는 주에 적는 말."""
        return self.week_notes.get(week.isoformat(), self.empty_week)
