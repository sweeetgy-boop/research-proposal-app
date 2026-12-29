"""문서 한 줄 평가 (ADR 0131) — "도움이 됐나요?"와 "직접 썼다면 걸렸을 시간".

저장하는 것은 종류마다의 합계(`RatingBox`)뿐이다. 이 모듈의 모델에는 소유자 키·문서 번호·제목·
답한 시각이 들어갈 자리가 없다. "문서마다 한 번"은 합계와 따로 둔 표시(문서 번호의 지문)로 지킨다 —
표시에는 답이 없다.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from rra.domain.models.project import is_known_kind

KEY_PATTERN = r"[a-z][a-z0-9_]{0,39}"
MIN_SHOWN = 5  # 설정으로도 이보다 작은 묶음을 보이게 할 수 없다


class RatingChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str = Field(pattern=rf"^{KEY_PATTERN}$")
    label: str = Field(min_length=1, max_length=20)


class RatingsSettings(BaseModel):
    """`config/ratings.yaml` — 모르는 키는 시작할 때 거절된다. 파일이 없으면 꺼짐."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    question: str = Field(default="도움이 됐나요?", min_length=1, max_length=60)
    choices: tuple[RatingChoice, ...] = ()
    hours_label: str = Field(default="", max_length=60)
    max_hours: float = Field(default=1000, gt=0, le=10_000)
    min_shown: int = Field(default=MIN_SHOWN, ge=MIN_SHOWN, le=1000)
    kinds: tuple[str, ...] = ()

    @field_validator("kinds")
    @classmethod
    def _known(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        unknown = [k for k in value if not is_known_kind(k)]
        if unknown or len(set(value)) != len(value):
            raise ValueError(f"묻는 문서 종류가 겹치거나 모르는 종류입니다: {unknown}")
        return value

    @model_validator(mode="after")
    def _usable(self) -> RatingsSettings:
        keys = [c.key for c in self.choices]
        if len(set(keys)) != len(keys):
            raise ValueError("선택지 key 가 겹칩니다.")
        if self.enabled and len(keys) < 2:
            raise ValueError("선택지는 둘 이상이어야 합니다.")
        return self


@dataclass(frozen=True)
class RatingAnswer:
    """규칙을 지난 답 하나 — 합계에 더한 뒤 버린다."""

    choice: str
    hours: float | None = None


class RatingTally(BaseModel):
    """답 여러 건의 합계."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    counts: dict[str, int] = Field(default_factory=dict)
    hours_count: int = Field(default=0, ge=0)
    hours_sum: float = Field(default=0, ge=0, allow_inf_nan=False)

    @field_validator("counts")
    @classmethod
    def _positive(cls, value: dict[str, int]) -> dict[str, int]:
        if any(n < 0 for n in value.values()):
            raise ValueError("건수는 0 이상입니다.")
        return value


class RatingBox(BaseModel):
    """한 종류의 합계 둘. 새 답은 `waiting` 에 모였다가 묶음(`min_shown`)이 차면 `shown` 으로
    옮겨진다 — 화면은 `shown` 만 본다. 선택지 건수와 시간은 따로 찬다."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    shown: RatingTally = Field(default_factory=RatingTally)
    waiting: RatingTally = Field(default_factory=RatingTally)


# {문서 종류: 합계}
RatingTotals = dict[str, RatingBox]


@dataclass(frozen=True)
class RatingRow:
    """관리자 화면의 한 줄. 아직 한 묶음도 안 찼으면 `counts`·`total` 이 None 이다("5건 미만")."""

    kind: str
    label: str
    counts: dict[str, int] | None
    total: int | None
    average_hours: float | None  # 시간을 적은 답이 한 묶음 차기 전이면 None
