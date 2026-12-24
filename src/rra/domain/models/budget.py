"""제안서 "예상 연구비(안)" · 별첨 "연구개발비 산출내역(안)" (ADR 0115) — 설정과 문서 모델.

- 설정 `config/budget.yaml` → `BudgetSettings`: 근거(문서·조항·개정일), 비목·세목(수행기준 별표 5 의
  여섯 세목)·계산식 설명·짧은 산정기준, 과학문화활동비 상한율, 행 수·금액 상한. **설정과 계산 규칙이
  어긋나면 읽을 때 실패한다**(앱이 뜨지 않는다 — 엔진이 모르는 세목·다른 계산식·순서가 어긋난 목록).
- 작업 문서 `budget_estimate`(제안서 하나에 하나, `meta.run_id`) 내용:
  `{"budget": BudgetInput(연구계획서와 같은 꼴 — 그대로 넘기려고), "budget_result": EstimateResult,
    "body_basis": net|gross|none, "account": 예산과목, "attach": 별첨으로 붙일지}`.
  `budget_result` 는 늘 서버가 `budget` 에서 다시 계산한다(`domain/rules/budget_estimate`).
- 계산 결과 모델을 연구계획서의 `BudgetResult` 와 따로 둔다 — 그 모델은 `extra="forbid"` 이고 저장된
  연구계획서의 `budget_result` 를 직전 버전 코드가 그 모델로 읽는다(칸을 더하면 되돌렸을 때 깨진다).
- 성명은 받지 않는다(제안서 단계) — 인건비 줄의 `name` 은 늘 빈칸이다(규칙이 비운다).
- 금액 단위는 모두 **천원**. 빈 칸은 모르는 값(None)이고 0 이 아니다.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rra.domain.models.budget_help import BudgetHelp
from rra.domain.models.budget_suggest import TARGET_FIELDS, SuggestSettings
from rra.domain.models.plans import (
    ACTIVITY_KEYS,
    MAX_BUDGET_ROWS,
    BudgetInput,
    BudgetLine,
    BudgetProblem,
)

FEATURE = "budget"
DOC_KIND = "budget_estimate"
CAP = "budget.estimate"  # 되돌리기 표식(ADR 0108) — 이 문서의 저장 규칙을 모르는 코드는 잠근다
SHOWN_NAME = "예상 연구비(안)"
APPENDIX_NAME = "연구개발비 산출내역(안)"
UNPAID_LABEL = "미지급"
NET_TITLE = "실제 소요예산(내부인건비 제외)"
GROSS_TITLE = "총계(내부인건비 포함)"
MAX_ACCOUNT = 200  # 제안서 요청의 예산과목 칸과 같은 길이(`request.SHORT_MAX`)
ENGINE_MAX_AMOUNT = 10**9  # 천원 — 계산 엔진이 읽는 금액의 상한(`plan_budget.MAX_AMOUNT`)

BodyBasis = Literal["net", "gross", "none"]
BODY_BASES: tuple[str, ...] = ("net", "gross", "none")
BODY_LABELS: dict[str, str] = {
    "net": NET_TITLE,
    "gross": GROSS_TITLE,
    "none": "넣지 않음 — 입력 화면에서 적은 금액 그대로",
}

# 계산 엔진(`plan_budget`)이 아는 세목 — (총괄표 줄 key, 입력 묶음 이름, 계산식 이름).
# 순서 = 서식 순서.
#   labor          대표호봉(월) × 연구기간(개월) × 참여율
#   quantity_price 수량 × 단가 (금액을 직접 넣으면 그 값)
#   basis_amount   산출근거 + 금액
#   amount         금액
Formula = Literal["labor", "quantity_price", "basis_amount", "amount"]
ENGINE_CATEGORIES: tuple[tuple[str, str, str], ...] = (
    ("labor_internal", "internal", "labor"),
    ("labor_external", "external", "labor"),
    ("direct_equipment", "equipment", "quantity_price"),
    ("direct_activity", "activity", "basis_amount"),
    ("commissioned", "commissioned", "amount"),
    ("indirect", "indirect", "basis_amount"),
)
ENGINE_KEYS: tuple[str, ...] = tuple(k for k, _, _ in ENGINE_CATEGORIES)
INPUT_OF: dict[str, str] = {k: name for k, name, _ in ENGINE_CATEGORIES}
FORMULA_OF: dict[str, str] = {k: formula for k, _, formula in ENGINE_CATEGORIES}
LABOR_KEYS = frozenset({"labor_internal", "labor_external"})
UNPAID_KEY = "labor_internal"  # 내부인건비 — 미지급(수행기준 별표 5), 실제 소요예산에서 뺀다


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── 설정 (config/budget.yaml) ────────────────────────────────
class BasisSource(_Model):
    """근거 문서 하나 — 조항 번호와 개정일만(원문은 옮기지 않는다)."""

    name: str = Field(min_length=1, max_length=40)  # 화면에 보일 짧은 이름 ("수행기준")
    document: str = Field(min_length=1, max_length=80)
    article: str = Field(min_length=1, max_length=120)
    # 개정일 — 문서에서 확인한 날짜만. 모르면 빈칸(화면에 "개정일 확인 필요")
    revised: str = Field(default="", max_length=20)
    # item = 그 조항·별표·서식 자체의 개정 표기 / document = 문서의 최종 개정일
    revised_scope: Literal["item", "document"] = "document"


class BudgetBasis(_Model):
    sources: list[BasisSource] = Field(min_length=1, max_length=6)
    checked_on: str = Field(default="", max_length=20)  # 위 내용을 규정 자료에서 확인한 날


class BudgetCategory(_Model):
    """세목 하나(수행기준 별표 5). key 는 계산 엔진의 총괄표 줄 key 와 같다."""

    key: str = Field(min_length=1, max_length=40)
    group: str = Field(min_length=1, max_length=20)  # 비목 (인건비·직접비·위탁연구비·간접비)
    name: str = Field(min_length=1, max_length=40)  # 세목 이름
    formula: Formula
    formula_text: str = Field(min_length=1, max_length=120)  # 계산식 설명 한 줄
    basis: str = Field(min_length=1, max_length=120)  # 근거 조항
    rule: str = Field(default="", max_length=120)  # 산정기준 요지 한 줄(원문이 아니다)
    unpaid: bool = False  # 미지급 표시 — 내부인건비만


class ActivityName(_Model):
    key: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=40)


class ReferenceSettings(_Model):
    """유사과제 연구비 참고(ADR 0118) — 통계에 쓰는 연구비의 하한·상한(원)."""

    min_krw: int = Field(default=1_000_000, ge=1)
    max_krw: int = Field(default=100_000_000_000, ge=1)

    @model_validator(mode="after")
    def _ordered(self) -> ReferenceSettings:
        if self.min_krw > self.max_krw:
            raise ValueError("config/budget.yaml reference: 하한(min_krw)이 상한보다 큽니다.")
        return self


RATE_MARK = "{rate}"  # 설정의 설명 글에서 상한율이 들어갈 자리
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*[%％]")


class BudgetSettings(_Model):
    """`config/budget.yaml`. 비목·근거는 코드에 기본값을 두지 않는다 — 파일이 없으면 기능이 꺼진다
    (`enabled` 기본 False). 켜져 있는데 근거·세목이 비었거나 계산 규칙과 어긋나면 읽을 때
    실패한다."""

    enabled: bool = False
    basis: BudgetBasis | None = None
    categories: list[BudgetCategory] = Field(default_factory=list, max_length=6)
    activity_rows: list[ActivityName] = Field(default_factory=list, max_length=4)
    # 과학문화활동비 상한(인건비의 %) — `config/plans.yaml` 의 같은 값과 다르면 조립이 멈춘다
    indirect_rate_percent: int = Field(default=5, ge=1, le=100)
    max_rows: int = Field(default=MAX_BUDGET_ROWS, ge=1, le=200)  # 표 하나의 줄 수 상한
    max_amount_thousand: int = Field(default=ENGINE_MAX_AMOUNT, ge=1, le=ENGINE_MAX_AMOUNT)
    suggest: SuggestSettings | None = None  # AI 품목·산출근거 제안 (ADR 0119)
    help: BudgetHelp | None = None  # 산출근거 작성 도움말 (ADR 0119)
    reference: ReferenceSettings = Field(default_factory=ReferenceSettings)

    @model_validator(mode="after")
    def _matches_engine(self) -> BudgetSettings:
        if not self.enabled and not self.categories and not self.activity_rows:
            return self  # 꺼져 있고 내용도 없다(파일이 없거나 `enabled: false` 한 줄)
        if self.basis is None or not self.categories:
            raise ValueError(
                "config/budget.yaml: 근거(basis)와 세목(categories)이 있어야 합니다 — "
                "비목·계산식·근거 조항은 이 파일에만 둡니다."
            )
        keys = [c.key for c in self.categories]
        unknown = [k for k in keys if k not in ENGINE_KEYS]
        if unknown:
            raise ValueError(
                f"config/budget.yaml categories: 계산 규칙이 모르는 세목입니다 {unknown} — "
                f"쓸 수 있는 key 는 {list(ENGINE_KEYS)} 입니다."
            )
        if len(set(keys)) != len(keys):
            raise ValueError("config/budget.yaml categories: 같은 세목 key 가 두 번 나옵니다.")
        if keys != [k for k in ENGINE_KEYS if k in keys]:
            raise ValueError(
                "config/budget.yaml categories: 세목 순서가 서식(총괄표)의 순서와 다릅니다 — "
                f"{[k for k in ENGINE_KEYS if k in keys]} 순서로 적습니다."
            )
        for c in self.categories:
            if c.formula != FORMULA_OF[c.key]:
                raise ValueError(
                    f"config/budget.yaml categories.{c.key}: 계산식 이름 {c.formula!r} 이 계산 "
                    f"규칙({FORMULA_OF[c.key]!r})과 다릅니다."
                )
            if c.unpaid != (c.key == UNPAID_KEY):
                raise ValueError(
                    f"config/budget.yaml categories.{c.key}: 미지급 표시(unpaid)는 내부인건비"
                    f"({UNPAID_KEY})에만, 그리고 꼭 적습니다."
                )
        rows = [r.key for r in self.activity_rows]
        if rows != list(ACTIVITY_KEYS):
            raise ValueError(
                "config/budget.yaml activity_rows: 연구활동비 구분이 계산 규칙과 다릅니다 — "
                f"{list(ACTIVITY_KEYS)} 를 이 순서로 적습니다."
            )
        return self

    @model_validator(mode="after")
    def _extras_inside_categories(self) -> BudgetSettings:
        """도움말·AI 제안의 자리는 별표 5 의 세목·연구활동비 구분뿐이고 인건비는 없다 (ADR 0119)."""
        tips = [t.key for t in self.help.tips] if self.help is not None else []
        targets = [t.key for t in self.suggest.targets] if self.suggest is not None else []
        for name, keys, allowed in (
            ("help.tips", tips, {*ENGINE_KEYS, *ACTIVITY_KEYS} - LABOR_KEYS),
            ("suggest.targets", targets, set(TARGET_FIELDS)),
        ):
            wrong = [k for k in keys if k not in allowed]
            if wrong or len(set(keys)) != len(keys):
                raise ValueError(
                    f"config/budget.yaml {name}: 쓸 수 없거나 두 번 나온 key 입니다 "
                    f"{wrong or keys} — 쓸 수 있는 key 는 {sorted(allowed)} 입니다."
                )
        return self

    @model_validator(mode="after")
    def _rate_in_words(self) -> BudgetSettings:
        """설명 글(계산식 설명·산정기준)의 `{rate}` 에 상한율을 넣는다. 과학문화활동비의 글에 다른
        비율이 적혀 있으면 실패한다 — 계산은 새 상한으로 하면서 설명은 옛 숫자로 남지 않게."""
        rate = str(self.indirect_rate_percent)
        filled = []
        for c in self.categories:
            texts = {n: getattr(c, n).replace(RATE_MARK, rate) for n in ("formula_text", "rule")}
            wrong = [n for t in texts.values() for n in _PERCENT.findall(t) if n != rate]
            if c.key == "indirect" and wrong:
                raise ValueError(
                    f"config/budget.yaml categories.{c.key}: 설명 글의 비율 {wrong[0]}% 가 상한율"
                    f"(indirect_rate_percent {rate})과 다릅니다 — 숫자 대신 "
                    f"{RATE_MARK} 로 적습니다."
                )
            filled.append(c.model_copy(update=texts))
        self.categories = filled
        return self

    @property
    def input_names(self) -> dict[str, str]:
        """입력 묶음 이름 → 설정의 세목 이름 (안내 문구에 쓴다)."""
        return {INPUT_OF[c.key]: c.name for c in self.categories}

    def category(self, key: str) -> BudgetCategory | None:
        return next((c for c in self.categories if c.key == key), None)

    def has(self, key: str) -> bool:
        return self.category(key) is not None


# ── 계산 결과 ────────────────────────────────────────────────
class EstimateResult(_Model):
    """산출내역 계산 결과 — 줄 금액은 **입력 줄 순서 그대로**(빈 줄 자리는 None)."""

    months: int | None = None  # 연구기간(개월)
    internal_amounts: list[int | None] = Field(default_factory=list)
    external_amounts: list[int | None] = Field(default_factory=list)
    equipment_amounts: list[int | None] = Field(default_factory=list)
    # 총괄표 줄(엔진 key·순서 — 설정에 없는 세목은 없다). 마지막 줄 `total` 은 내부인건비 포함 총계
    lines: list[BudgetLine] = Field(default_factory=list)
    net_total: BudgetLine  # key "net_total" — 실제 소요예산(내부인건비 제외)
    # 과학문화활동비 상한(천원 미만 버림) — 인건비 소계를 모르면 None
    indirect_cap: int | None = None
    indirect_over: bool = False
    indirect_rate_percent: int = 5
    problems: list[BudgetProblem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    def line(self, key: str) -> BudgetLine | None:
        if key == "net_total":
            return self.net_total
        return next((ln for ln in self.lines if ln.key == key), None)

    @property
    def gross(self) -> int | None:
        total = self.line("total")
        return total.amount if total is not None else None


class BodyAmount(_Model):
    """본문 "소요예산(추정액)" 칸에 넣을 금액 — 낼 수 없으면 amount None + 까닭."""

    basis: BodyBasis = "none"
    amount: int | None = None
    reason: str = ""


class EstimateContent(_Model):
    """작업 문서 `budget_estimate` 의 내용."""

    budget: BudgetInput = Field(default_factory=BudgetInput)
    budget_result: EstimateResult
    body_basis: BodyBasis = "none"
    account: str = Field(default="", max_length=MAX_ACCOUNT)
    attach: bool = True
