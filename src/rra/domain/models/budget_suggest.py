"""AI 품목·산출근거 제안 (ADR 0119) — 설정(`config/budget.yaml suggest`)과 제안 모델.

**제안에는 금액·단가·수량·단위·횟수·인원 칸이 없다**(모델이 모르는 칸을 받지 않는다). 저장하지
않는다 — 화면에만 보이고, 사용자가 [넣기]를 누른 문구만 편집기의 새 줄이 된다.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from rra.domain.models.outcomes import SameContentRule

# 제안하는 자리 → (입력 묶음, 문구가 들어가는 칸의 길이). 인건비는 없다 — 사람·직급·호봉은 AI 가
# 모른다. 묶음 "activity" 는 줄이 고정된 연구활동비의 구분이라 산출근거 문구만 쓴다.
# 길이는 `BudgetInput` 의 칸(장비·위탁의 비고 80자, 산출근거 200자)을 넘지 않는다.
TARGET_FIELDS: dict[str, tuple[str, int]] = {
    "direct_equipment": ("equipment", 80),
    "domestic_travel": ("activity", 200),
    "conference": ("activity", 200),
    "printing": ("activity", 200),
    "advisory": ("activity", 200),
    "commissioned": ("commissioned", 80),
    "indirect": ("indirect", 200),
}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SuggestTarget(_Model):
    key: str = Field(min_length=1, max_length=40)
    about: str = Field(min_length=1, max_length=120)  # 무엇이 드는 자리인가(요지 — 원문이 아니다)


class SuggestSettings(_Model):
    max_per_category: int = Field(default=5, ge=1, le=10)
    max_name_chars: int = Field(default=40, ge=5, le=80)
    max_basis_chars: int = Field(default=120, ge=20, le=200)
    max_item_chars: int = Field(default=3000, ge=200, le=20000)  # AI 에 보내는 항목 하나의 글자
    max_tokens: int = Field(default=4000, ge=500, le=32000)
    same_content: SameContentRule = Field(default_factory=SameContentRule)
    # 제안서에 없어도 되는 흔한 기술 약어(회사·제품 이름은 넣지 않는다, 숫자는 적을 수 없다)
    terms: list[Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2,10}$")]] = Field(
        default_factory=list, max_length=100
    )
    targets: list[SuggestTarget] = Field(default_factory=list, max_length=len(TARGET_FIELDS))


class EvidenceRef(_Model):
    key: str
    title: str


class Suggestion(_Model):
    id: str
    category: str  # TARGET_FIELDS 의 key
    category_name: str
    name: str  # 품명·과업명·내역. 연구활동비는 그 줄의 이름
    basis: str  # 산출근거 문구
    evidence: list[EvidenceRef]
