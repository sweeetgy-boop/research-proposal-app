"""정기 보고서의 곁기록 (ADR 0153) — 호의 파일(`Issue`)에 넣지 않는 것. 앞 버전의 앱은 이 파일들을
모르고 지나친다.

- `Payment`: AI 에 돈을 낸 일 하나. 날짜·호·종류·금액만 — 글과 사람은 적지 않는다.
- `Trail`: 호 하나에 AI 가 마지막으로 쓴 글과, 단계마다 걸린 시간. 사람이 고친 곳을 나중에 견준다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.periodical import IssueId

# 일을 끝내지 못한 까닭. 비용 상한은 결과(`TryResult`)로 따로 있다
FailWhy = Literal["time", "sources", "ai", "ai_limit", "cut_off", "not_saved", "other"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Payment(_Model):
    at: str  # UTC ISO
    issue: IssueId
    kind: str = Field(max_length=20)  # 단계(`JobKind`) 또는 "entry"(직접 넣은 자료)
    usd: float = Field(default=0, ge=0)
    unpriced: int = Field(default=0, ge=0)  # 값을 모르는 호출


class AiText(_Model):
    """한 자리에 AI 가 마지막으로 쓴 글 — 찍히는 차례대로."""

    lines: list[str] = Field(default_factory=list, max_length=200)
    step: str = Field(default="", max_length=20)
    at: str = ""


class StepRun(_Model):
    kind: str = Field(max_length=20)
    status: str = Field(max_length=20)
    at: str = ""  # 시작
    seconds: float = Field(default=0, ge=0)
    usd: float = Field(default=0, ge=0)


class Trail(_Model):
    format: int = 1
    texts: dict[str, AiText] = Field(default_factory=dict)
    steps: list[StepRun] = Field(default_factory=list)
