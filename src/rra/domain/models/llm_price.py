"""외부 AI 의 단가 — `config/llm.yaml` 의 `prices` 와 `periodical_image` (ADR 0147)."""

from __future__ import annotations

from typing import Annotated, NamedTuple

from pydantic import BaseModel, ConfigDict, Field

PerMillion = Annotated[float, Field(ge=0, le=10_000, allow_inf_nan=False)]  # 100만 토큰당 달러


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TokenPrice(_Config):
    input: PerMillion
    output: PerMillion  # 추론 토큰 포함


class PriceTable(_Config):
    models: dict[str, TokenPrice] = Field(default_factory=dict)
    # 표에 없는 모델에 쓰는 넉넉한 값 — 이 값으로 셈한 비용은 어림이라고 표시한다
    unknown: TokenPrice = TokenPrice(input=10, output=50)


class ImagePrice(_Config):
    input: PerMillion
    image: PerMillion  # 그림 토큰
    text: PerMillion  # 글·추론 토큰
    estimate_usd: float = Field(gt=0, le=10, allow_inf_nan=False)  # 사용량을 받지 못한 한 장


class PeriodicalImageSettings(_Config):
    """정기 보고서 표지 그림의 모델. 제안서 그림(`image_model`)과 따로다."""

    model: str = Field(min_length=1)
    size: str = Field(default="2K", pattern=r"^[1248]K$")
    aspect: str = Field(default="2:3", pattern=r"^\d{1,2}:\d{1,2}$")
    price: ImagePrice
    daily_cap: int = Field(default=30, ge=1, le=1000)  # 하루에 부르는 횟수
    budget_counter: str = "data/cache/periodical_image_budget.json"


class Cost(NamedTuple):
    usd: float
    estimated: bool = False  # 단가나 사용량을 몰라 넉넉히 어림했다
