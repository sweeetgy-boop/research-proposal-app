"""정기 보고서의 내용 (ADR 0147) — 주간 2~4쪽과 월간 2~8쪽에 들어가는 글.

화면·PDF·한글 파일에 나가는 글은 모두 `Sentence` 이고, 문장마다 바탕 소식의 번호(`NewsItem.id`)를
단다. 종이에 찍히는 `[1]` 은 저장하지 않는다 — 소식을 바꾸면 달라지므로 그릴 때 센다
(`rules/periodical_layout.numbering`). 쪽 번호·"자료 없음"·출처 줄도 마찬가지로 규칙이 만든다.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.periodical_diagram import Diagram, ItemId, Measure

BlockId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Sentence(_Model):
    text: str = Field(default="", max_length=1000)
    sources: list[ItemId] = Field(default_factory=list, max_length=20)
    by: Literal["ai", "person"] = "ai"  # 저장할 때 서버가 적는다


class BigFigure(_Model):
    """큰 숫자. `measure` 는 `item` 의 facts 에 있는 값, 없으면 짧은 낱말 `word`."""

    item: ItemId | Literal[""] = ""
    measure: Measure = Field(default_factory=Measure)
    word: str = Field(default="", max_length=40)


class Highlight(_Model):
    """'한눈에' 의 한 줄 — 큰 숫자, 제목, 한두 문장."""

    id: BlockId
    figure: BigFigure = Field(default_factory=BigFigure)
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=10)


class AiProposal(_Model):
    """AI 가 낸 제안 — 담당자가 확인(`checked`)해야 확정할 수 있다. 글을 고치면 확인이 풀린다."""

    id: BlockId
    heading: str = Field(default="", max_length=100)
    sentences: list[Sentence] = Field(default_factory=list, max_length=10)
    ai_proposal: Literal[True] = True
    checked: bool = False  # 확인하는 주소로만 바뀐다


class LeadArticle(_Model):
    """핵심 기사 — 제목, 짧은 글, 도해 하나, 큰 숫자와 설명, 우리 연구원에 주는 의미."""

    field: str = Field(default="", max_length=40)
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=20)
    diagram: Diagram | None = None
    figure: BigFigure = Field(default_factory=BigFigure)
    figure_note: list[Sentence] = Field(default_factory=list, max_length=5)
    meaning: AiProposal = Field(default_factory=lambda: AiProposal(id="meaning"))


class NewsRow(_Model):
    """분야별 소식 한 칸. `lane`·`field` 는 설정의 id."""

    id: BlockId
    lane: str = Field(default="", max_length=40)
    field: str = Field(default="", max_length=40)
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=10)


class WeeklyContent(_Model):
    kind: Literal["weekly"] = "weekly"
    highlights: list[Highlight] = Field(default_factory=list, max_length=10)
    lead: LeadArticle = Field(default_factory=LeadArticle)
    news: list[NewsRow] = Field(default_factory=list, max_length=60)


# ── 월간 (자리만 — 흐름은 주간을 확인받은 뒤에 만든다) ────────────
class WeekRow(_Model):
    """주별 흐름표의 한 줄. 빠진 주는 `issue` 가 비어 있다."""

    start: date  # 그 주의 월요일
    issue: str = Field(default="", max_length=40)
    lines: list[Sentence] = Field(default_factory=list, max_length=10)


class DeepArticle(_Model):
    """심층 주제 2쪽."""

    field: str = Field(default="", max_length=40)
    title: Sentence = Field(default_factory=Sentence)
    body: list[Sentence] = Field(default_factory=list, max_length=40)
    diagrams: list[Diagram] = Field(default_factory=list, max_length=4)


class MonthlyContent(_Model):
    kind: Literal["monthly"] = "monthly"
    highlights: list[Highlight] = Field(default_factory=list, max_length=10)
    weeks: list[WeekRow] = Field(default_factory=list, max_length=6)
    deep: DeepArticle = Field(default_factory=DeepArticle)
    news: list[NewsRow] = Field(default_factory=list, max_length=200)
    insights: list[Sentence] = Field(default_factory=list, max_length=20)
    proposals: list[AiProposal] = Field(default_factory=list, max_length=10)


Content = Annotated[WeeklyContent | MonthlyContent, Field(discriminator="kind")]
