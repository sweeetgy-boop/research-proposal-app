"""예상 성과의 종류 (ADR 0122) — 종류의 설정 모양과, 특허·논문 밖의 종류의 추천 한 건.

종류는 코드가 아니라 `config/outcomes.yaml kinds` 에 있다 — 하나를 더하면 추천·저장·화면까지
그대로 따라온다. 특허·논문만 코드가 이름을 안다(기존 특허·논문을 찾아 견주는 갈래라서).

저장: 특허·논문은 종전 칸(`candidates`·`chosen`) 그대로이고, 나머지 종류는 새 최상위 칸
(`more`·`more_chosen`)에만 둔다. 직전 코드(c6caa599)는 `candidates[].branch` 에 모르는 값이 있으면
문서 전체를 빈 것으로 읽기 때문이다. 후보에는 종류 이름도 함께 저장한다 — 설정에서 종류를 빼도 옛
문서가 그대로 열린다.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from rra.domain.models.selection import UTILIZATION

SEARCHED_KINDS: tuple[str, ...] = ("patent", "paper")
MAX_SEARCHED = 5  # 소유자 요구 — 특허·논문은 각 0~5개
MAX_OTHER = 3  # 나머지는 종류마다 0~3개
MAX_KINDS = 30
# "차. 실용화계획 있음" 은 성과 종류가 아니다 — 사용자가 직접 체크한다(소유자 결정)
NOT_LINKED_CHECK = "commercialization"
TITLE_SLOT = "{title}"

# 완료보고서(별지 제6호서식)에서 "계획했던 성과"를 모아 보일 묶음 — 서식 항목 key
ReportGroup = Literal["intellectual_property", "papers", "prototype", "other_outcomes"]

_KEY = re.compile(r"[a-z][a-z0-9_]{0,30}")


class FieldOrder(BaseModel):
    """확인한 분야에 따라 보여 주는 자리(작은 수가 먼저). 적지 않으면 뒤에 기본 순서대로."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    management: int = Field(default=1000, ge=0, le=1000)
    technology: int = Field(default=1000, ge=0, le=1000)


class OutcomeKind(BaseModel):
    """성과 종류 하나 — `config/outcomes.yaml kinds` 의 한 항목. 모르는 칸은 시작할 때 오류."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    label: str = Field(min_length=1, max_length=40)
    # 근거 — 규정 조항이나 서식 항목. 화면에 작게 보인다. 없으면 비운다(지어내지 않는다)
    rule: str = Field(default="", max_length=120)
    # 근거에 관한 기록(예: 조항을 찾지 못함) — 설정·문서에만 남고 응답·화면에 나가지 않는다
    rule_note: str = Field(default="", max_length=200)
    max: int = Field(default=MAX_OTHER, ge=1, le=MAX_SEARCHED)
    guide: str = Field(default="", max_length=400)  # AI 에게 주는 설명
    # 이 종류가 이름을 지을 수 있는 규정·지침류 낱말 — 공용 `invented` 검사에서 이 낱말만 뺀다.
    # 앞말이 과제 글에 있어야 하는 것은 어느 종류나 같다(`rules/outcome_kinds.rule_name_ok`)
    name_words: tuple[str, ...] = ()
    # 고른 것을 기대효과·활용방안에 넣을 문장 — `{title}` 자리에 이름(안)
    effect_line: str = Field(max_length=120)
    use_line: str = Field(max_length=120)
    # 고르면 체크를 제안할 실용화 계획 항목(별지 제2·3호 가~자의 key)
    checks: tuple[str, ...] = ()
    report_group: ReportGroup = "other_outcomes"
    # 고르면 홍보문의 "출원 전 주의"를 켠다(출원 전에 공개하면 안 되는 종류)
    pre_filing: bool = False
    order: FieldOrder = Field(default_factory=FieldOrder)

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        if not _KEY.fullmatch(v):
            raise ValueError(f"종류 key 는 소문자로 시작하는 소문자·숫자·밑줄입니다: {v!r}")
        return v

    @field_validator("effect_line", "use_line")
    @classmethod
    def _line(cls, v: str) -> str:
        rest = v.replace(TITLE_SLOT, "", 1)
        if TITLE_SLOT not in v or "{" in rest or "}" in rest or "\n" in v:
            raise ValueError(f"문장에는 {TITLE_SLOT} 가 한 번만 있어야 합니다: {v!r}")
        return v

    @field_validator("checks")
    @classmethod
    def _checks(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        for key in v:
            if key == NOT_LINKED_CHECK:
                raise ValueError("'차. 실용화계획 있음'은 성과 종류와 연결하지 않습니다")
            if key not in UTILIZATION:
                raise ValueError(f"실용화 계획 항목에 없는 key 입니다: {key!r}")
        if len(set(v)) != len(v):
            raise ValueError("실용화 계획 항목이 겹칩니다")
        return v

    @model_validator(mode="after")
    def _limit(self) -> OutcomeKind:
        if self.key not in SEARCHED_KINDS and self.max > MAX_OTHER:
            raise ValueError(f"{self.key}: 특허·논문 밖의 종류는 {MAX_OTHER}개까지입니다")
        return self


# 설정에 `kinds` 가 없을 때 — 종전처럼 특허·논문만. 문장은 종전 [넣기] 문장 그대로다
DEFAULT_KINDS: tuple[OutcomeKind, ...] = (
    OutcomeKind(
        key="patent",
        label="특허",
        max=MAX_SEARCHED,
        effect_line="특허 「{title}」",
        use_line="특허 「{title}」 출원 검토",
        report_group="intellectual_property",
        pre_filing=True,
    ),
    OutcomeKind(
        key="paper",
        label="논문",
        max=MAX_SEARCHED,
        effect_line="논문 「{title}」",
        use_line="논문 「{title}」 게재 검토",
        report_group="papers",
    ),
)


class KindCandidate(BaseModel):
    """특허·논문 밖의 종류의 추천 하나 — 검증을 지난 것만 저장된다. 비슷한 기존 건·차이점은 없다."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str  # "manual-1" (문서 안에서만 쓰는 번호)
    kind: str
    kind_label: str  # 받을 때의 종류 이름 — 설정에서 빠져도 보인다
    title: str
    basis: list[str] = Field(default_factory=list)
    basis_titles: list[str] = Field(default_factory=list)
    quote: str = ""  # 과제의 그 구절(그대로)
    department: str = ""  # 쓸 부서 — 입력에 있을 때만
    target: str = ""  # 적용 대상 — 과제 글에 있는 말만
    pre_filing: bool = False  # 받을 때의 종류 설정


class AskedKind(BaseModel):
    """받을 때 AI 에게 물은 종류 — 옛 문서(묻지 않음)와 "추천 없음"을 가른다."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    key: str
    label: str
    ok: bool = True  # AI 가 답했나 — False 면 "추천 없음"이 아니라 확인하지 못한 것
    reason: str | None = None  # 답하지 못한 까닭(열거값 — 화면에는 한국어로)
