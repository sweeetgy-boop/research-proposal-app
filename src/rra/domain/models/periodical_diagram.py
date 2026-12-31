"""정기 보고서의 도해 (ADR 0147) — 정해진 틀 네 가지에 들어갈 글과 값.

그림은 AI 가 그리지 않는다. 이 자료를 순수 규칙이 배치하고 SVG 로 그린다. 값(`Measure`)은 바탕
소식의 `facts` 에 있는 것만 쓸 수 있다(`rules/periodical_text`). 화면·PDF·한글 파일이 같은 자료를
쓴다.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

DiagramKind = Literal["before_after", "flow", "principle", "bars"]
DIAGRAM_KINDS: tuple[DiagramKind, ...] = ("before_after", "flow", "principle", "bars")
ItemId = Annotated[str, Field(pattern=r"^n[1-9]\d{0,4}$")]
Line = Annotated[str, Field(max_length=200)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Measure(_Model):
    """출처에 있는 값 하나 — 글자 그대로("42"·"km"). 셈하거나 환산하지 않는다."""

    value: str = Field(default="", max_length=30)
    unit: str = Field(default="", max_length=20)

    @property
    def text(self) -> str:
        return f"{self.value} {self.unit}".strip() if self.value else ""


class _Diagram(_Model):
    title: Line = ""
    caption: Line = ""  # 제목 옆의 작은 설명
    condition: Line = ""  # 제목 아래의 조건 — "최댓값", "시연 결과", "해당 기관 발표"
    sources: list[ItemId] = Field(default_factory=list, max_length=20)


class Side(_Model):
    label: Line = ""  # "전"·"후" 대신 쓸 이름
    about: str = Field(default="", max_length=10)  # 값 앞에 작게 — "약"
    measure: Measure = Field(default_factory=Measure)
    lines: list[Line] = Field(default_factory=list, max_length=10)


class BeforeAfter(_Diagram):
    """전후 비교 — 왼쪽과 오른쪽."""

    kind: Literal["before_after"] = "before_after"
    before: Side = Field(default_factory=Side)
    after: Side = Field(default_factory=Side)


class FlowStep(_Model):
    label: Line = ""
    note: Line = ""
    measure: Measure = Field(default_factory=Measure)


class Flow(_Diagram):
    """흐름 — 왼쪽에서 오른쪽으로 이어지는 단계."""

    kind: Literal["flow"] = "flow"
    steps: list[FlowStep] = Field(default_factory=list, max_length=10)


class PrincipleRow(_Model):
    """원리의 한 상태 — 왼쪽에 이름과 설명, 오른쪽에 모양과 화살표, 그 위에 상태."""

    name: Line = ""  # "상태 이름"
    note: Line = ""  # 이름 아래의 작은 글
    state: Line = ""  # 화살표 위의 글
    arrows: Literal["none", "in", "out", "left", "right"] = "none"  # in: 가운데로 모임
    shape: Literal["straight", "bent", "gap"] = "straight"  # 곧음·휨·벌어짐
    tone: Literal["neutral", "warm", "cool"] = "neutral"


class Principle(_Diagram):
    """원리 — 상태마다 한 줄."""

    kind: Literal["principle"] = "principle"
    rows: list[PrincipleRow] = Field(default_factory=list, max_length=10)


class Bar(_Model):
    label: Line = ""
    note: Line = ""  # 이름 아래의 작은 글
    about: str = Field(default="", max_length=10)  # 값 앞에 — "약"
    measure: Measure = Field(default_factory=Measure)
    strong: bool = False  # 강조색으로


class Bars(_Diagram):
    """막대 — 단위가 같은 값끼리."""

    kind: Literal["bars"] = "bars"
    bars: list[Bar] = Field(default_factory=list, max_length=20)


Diagram = Annotated[BeforeAfter | Flow | Principle | Bars, Field(discriminator="kind")]
