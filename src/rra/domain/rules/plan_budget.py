"""연구계획서 7. 연구개발비 계산 (ADR 0095) — 순수 함수. 금액 단위는 모두 **천원**.

근거(조항 번호·짧은 기준만): 세칙 별지 제3호서식 7-다-(1) 각주 "내부인건비 = 대표호봉(월)*연구기간*
참여율", 수행기준 별표 5 "과학문화활동비: 인건비의 5% 이하", 별지 제3호 총괄표(인건비 = 내부 + 외부
소계, 직접비 = 연구시설·장비·재료비 + 연구활동비 소계, 위탁연구비, 간접비, 총계).

규칙:
- **빈 칸은 모르는 값이다.** 그 칸과 그 값에 기대는 합계는 빈칸(None)이고 0 으로 바꾸지 않는다.
  비목 전체가 '해당 없음'이면 사람이 `none` 에 그 비목을 넣는다 — 그때만 0 이다. 칸이 하나도 없는 줄
  (모든 칸이 빈 줄)은 없는 줄로 본다.
- 내부인건비 한 줄 = 대표호봉(월) × 연구기간(개월) × 참여율(%) ÷ 100, **천원 미만 버림**(줄마다
  버린 뒤 더한다 — 넘치게 잡지 않는다).
- 과학문화활동비 상한 = 인건비 소계 × 5%(설정), 화면에 보이는 상한은 천원 미만 버림. 넣은 값이
  인건비 소계 × 5% 를 **넘으면** 경고(정확히 5% 는 통과) — 저장은 막지 않는다(사람이 고친다).
  인건비 소계를 모르면 상한도 빈칸.
- 금액은 **당해연도(1차년도)** 금액이다 — 총괄표 '연도별 1' 열과 당해연도 총괄표·소요명세서에
  들어간다. 연구기간(개월)은 사람이 넣은 값이 먼저, 없으면 **1차년도의 달 수**(착수일부터 그해
  12월 31일과 완료예정일 가운데 이른 날까지)가 **꼭 달 단위로 떨어질 때만**
  (`research_deadlines.period_end` 와 같은 달 셈). 떨어지지 않으면 빈칸 + 안내. 여러 해 과제의
  '계' 열은 비운다(2차년도 이후를 모른다).
- 제안서 소요예산(추정액)은 참고로만 돌려준다 — 총괄표에 넣지 않는다.
- 잘못 친 값(글자·음수·범위 밖)은 `problems` 에 적고 그 칸은 빈칸으로 계산한다(422 로 막지 않는다 —
  치는 중인 표를 계산만 해 보이는 경로라서).

제안서 "예상 연구비(안)"(ADR 0115)이 같은 엔진을 넓혀 쓴다 — **연구계획서의 결과는 그대로다**
(`compute` 의 새 인자는 기본값이 종전 동작이고 `BudgetResult` 의 꼴도 그대로):
- `compute(..., derive=True)`: 금액 칸이 **비었을 때만** 산식으로 낸다 — 연구시설·장비·재료비는
  수량 × 단가(천원), 외부인건비는 대표호봉(월) × 연구기간 × 참여율(둘 다 줄마다 천원 미만 버림).
  금액을 직접 넣었으면 그 값을 쓰고, 산식 값과 다르면 `problems` 에 알린다. 수량·단가(대표호봉·
  참여율) 가운데 하나만 있으면 그 줄은 빈칸(모름). `max_amount` 는 금액 상한(설정).
- `compute(..., names={입력 묶음: 세목 이름})`·`coerce_input(..., names=…)`: 안내 문구에 쓸
  세목 이름(설정의 이름)과 자연스러운 조사. 주지 않으면 연구계획서의 종전 문구 그대로다.
- `net_total(result)`: "실제 소요예산(내부인건비 제외)" = 외부인건비 + 직접비 소계 + 위탁연구비 +
  과학문화활동비 — 내부인건비가 빈칸이어도 나머지를 알면 낸다(총계는 하나라도 모르면 빈칸).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_FLOOR, Decimal
from typing import Any

from rra.domain.models.plans import (
    ACTIVITY_KEYS,
    MAX_BUDGET_ROWS,
    BudgetInput,
    BudgetLine,
    BudgetProblem,
    BudgetResult,
)
from rra.domain.rules.research_deadlines import period_end

MAX_AMOUNT = 10**9  # 천원 — 1조 원
MAX_MONTHS = 120
INDIRECT_BASIS = "수행기준 별표 5"
LABOR_BASIS = "세칙 별지 제3호서식 7-다"

# 총괄표 행 (config/forms/bylaw_annex03.yaml budget_total.rows 와 같은 key·순서)
LINE_TITLES: tuple[tuple[str, str], ...] = (
    ("labor_internal", "내부인건비"),
    ("labor_external", "외부인건비"),
    ("labor_subtotal", "인건비 소계"),
    ("direct_equipment", "연구시설·장비·재료비"),
    ("direct_activity", "연구활동비"),
    ("direct_subtotal", "직접비 소계"),
    ("commissioned", "위탁연구비"),
    ("indirect", "과학문화활동비"),
    ("total", "총계"),
)
# 연구계획서에서 이 규칙이 늘 다시 계산하는 서식 칸
BUDGET_KEYS: tuple[str, ...] = (
    "budget_total",
    "budget_year",
    "cost_period",
    "cost_labor_internal",
    "cost_labor_external",
    "cost_equipment",
    "cost_activity",
    "cost_commissioned",
    "cost_indirect",
)
CATEGORY_LABELS = {
    "internal": "내부인건비",
    "external": "외부인건비",
    "equipment": "연구시설·장비·재료비",
    "activity": "연구활동비",
    "commissioned": "위탁연구비",
    "indirect": "과학문화활동비",
}
MONTHS_HINT = (
    "1차년도(착수일부터 그해 말 또는 완료예정일까지)가 달 단위로 떨어지지 않아 당해연도 "
    "연구기간(개월)을 세지 않았습니다 — 직접 넣어 주십시오."
)
MONTHS_MISSING = "당해연도 연구기간(개월)을 넣으면 내부인건비를 계산합니다."
TOO_LARGE = "금액이 너무 큽니다."
# 금액 칸이 비었을 때 산식으로 내는 세목(`compute(derive=True)`)의 빈 줄 안내
DERIVE_MISSING = {
    "external": "금액(또는 대표호봉(월)·참여율·연구기간)이 빈 줄이 있습니다",
    "equipment": "금액(또는 수량·단가)이 빈 줄이 있습니다",
}

_SPACES = re.compile(r"[\s,]")
_INT = re.compile(r"\d{1,12}")
_DEC = re.compile(r"\d{1,12}(?:\.\d{1,3})?")


# ── 문구 ────────────────────────────────────────────────────
def particle(word: str, closed: str, opened: str) -> str:
    """낱말 뒤의 조사 — 받침이 있으면 closed("을"), 없으면 opened("를"). 끝의 괄호는 떼고 보고,
    한글로 끝나지 않으면 "을(를)" 꼴."""
    last = re.sub(r"\([^()]*\)\s*$", "", word or "").strip()[-1:]
    if not "가" <= last <= "힣":
        return f"{closed}({opened})"
    return closed if (ord(last) - ord("가")) % 28 else opened


# ── 값 읽기 ────────────────────────────────────────────────
def _plain(text: object) -> str:
    return _SPACES.sub("", str(text or ""))


def parse_amount(text: object, limit: int = MAX_AMOUNT) -> tuple[int | None, str]:
    """금액(천원, 0 이상 정수) → (값, 문제). 빈 칸은 (None, "")."""
    raw = _plain(text)
    if not raw:
        return None, ""
    if not _INT.fullmatch(raw):
        return None, "금액은 천원 단위 숫자로 넣습니다."
    value = int(raw)
    if value > limit:
        return None, TOO_LARGE
    return value, ""


def parse_base(text: object) -> tuple[Decimal | None, str]:
    """대표호봉(월, 천원) — 0 보다 큰 수, 소수 셋째 자리(원)까지."""
    raw = _plain(text)
    if not raw:
        return None, ""
    if not _DEC.fullmatch(raw):
        return None, "대표호봉(월)은 천원 단위 숫자로 넣습니다."
    value = Decimal(raw)
    if value <= 0 or value > MAX_AMOUNT:
        return None, "대표호봉(월)을 확인해 주십시오."
    return value, ""


def parse_rate(text: object) -> tuple[Decimal | None, str]:
    """참여율(%) — 0 보다 크고 100 이하, 소수 둘째 자리까지. '%' 는 떼고 읽는다."""
    raw = _plain(text).removesuffix("%")
    if not raw:
        return None, ""
    if not re.fullmatch(r"\d{1,3}(?:\.\d{1,2})?", raw):
        return None, "참여율은 숫자(%)로 넣습니다."
    value = Decimal(raw)
    if value <= 0 or value > 100:
        return None, "참여율은 0 보다 크고 100 이하입니다."
    return value, ""


def parse_quantity(text: object) -> tuple[Decimal | None, str]:
    """수량 — 0 보다 큰 수, 소수 셋째 자리까지."""
    raw = _plain(text)
    if not raw:
        return None, ""
    if not _DEC.fullmatch(raw):
        return None, "수량은 숫자로 넣습니다(소수 셋째 자리까지)."
    value = Decimal(raw)
    if value <= 0 or value > MAX_AMOUNT:
        return None, "수량을 확인해 주십시오."
    return value, ""


def parse_price(text: object) -> tuple[Decimal | None, str]:
    """단가(천원) — 0 보다 큰 수, 소수 셋째 자리(원)까지."""
    raw = _plain(text)
    if not raw:
        return None, ""
    if not _DEC.fullmatch(raw):
        return None, "단가는 천원 단위 숫자로 넣습니다."
    value = Decimal(raw)
    if value <= 0 or value > MAX_AMOUNT:
        return None, "단가를 확인해 주십시오."
    return value, ""


def parse_months(text: object) -> tuple[int | None, str]:
    raw = _plain(text).removesuffix("개월")
    if not raw:
        return None, ""
    if not _INT.fullmatch(raw) or not 1 <= int(raw) <= MAX_MONTHS:
        return None, f"연구기간은 1~{MAX_MONTHS} 사이의 개월 수로 넣습니다."
    return int(raw), ""


def period_months(started_on: date | None, due_on: date | None) -> int | None:
    """착수일~완료예정일(양 끝 포함)이 꼭 n 달이면 n — 아니면(날짜가 없거나 달 단위로 떨어지지
    않으면) None. 달 셈은 `research_deadlines.period_end`(착수일을 첫날로 넣어 n 달이 차는 날)."""
    if started_on is None or due_on is None or due_on < started_on:
        return None
    for n in range(1, MAX_MONTHS + 1):
        end = period_end(started_on, n)
        if end == due_on:
            return n
        if end > due_on:
            return None
    return None


def first_year_end(started_on: date | None, due_on: date | None) -> date | None:
    """1차년도의 끝 — 착수한 해의 12월 31일과 완료예정일 가운데 이른 날. 날짜가 없으면 None."""
    if started_on is None or due_on is None or due_on < started_on:
        return None
    return min(date(started_on.year, 12, 31), due_on)


def first_year_months(started_on: date | None, due_on: date | None) -> int | None:
    """1차년도(당해연도)의 달 수 — 꼭 달 단위로 떨어질 때만, 아니면 None.
    예: 2027-01-01~2028-12-31 → 12, 2027-07-01~2028-06-30 → 6, 2027-03-02~… → None."""
    return period_months(started_on, first_year_end(started_on, due_on))


def year_note(started_on: date | None, due_on: date | None) -> str:
    """금액 기준 표시 — "1차년도(2027년) 기준". 날짜가 없으면 "당해연도 기준"."""
    if started_on is None or due_on is None or due_on < started_on:
        return "당해연도 기준"
    return f"1차년도({started_on.year}년) 기준"


def single_year_of(started_on: date | None, due_on: date | None) -> bool | None:
    if started_on is None or due_on is None:
        return None
    return started_on.year == due_on.year


def fmt(amount: int | None) -> str:
    """천원 금액 → "1,234" (빈칸이면 "")."""
    return "" if amount is None else f"{amount:,}"


def _fmt_dec(value: Decimal | None) -> str:
    if value is None:
        return ""
    text = format(value.normalize(), "f")
    whole, _, frac = text.partition(".")
    return f"{int(whole):,}" + (f".{frac}" if frac else "")


def labor_amount(base: Decimal, months: int, rate: Decimal) -> int:
    """내부인건비 한 줄 = 대표호봉(월) × 연구기간 × 참여율 ÷ 100, 천원 미만 버림."""
    value = base * Decimal(months) * rate / Decimal(100)
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def product_amount(quantity: Decimal, price: Decimal) -> int:
    """수량 × 단가(천원), 천원 미만 버림 — 인건비 줄과 같은 결."""
    return int((quantity * price).to_integral_value(rounding=ROUND_FLOOR))


@dataclass
class RowAmount:
    """한 줄의 금액 — `derived` 면 산식으로 낸 값, `problems` 는 (칸 이름, 문구)."""

    amount: int | None = None
    derived: bool = False
    problems: list[tuple[str, str]] = field(default_factory=list)


def _entered_or_derived(
    entered_text: object,
    derived: int | None,
    *,
    formula: str,
    max_amount: int,
    out: RowAmount,
) -> RowAmount:
    """금액 칸이 먼저 — 비었을 때만 산식 값. 둘 다 있고 다르면 알리고 넣은 금액을 쓴다."""
    entered, msg = parse_amount(entered_text, max_amount)
    if msg:
        out.problems.append(("amount", msg))
        return out  # 잘못 친 금액 — 그 줄은 빈칸(산식으로 덮지 않는다)
    if entered is not None:
        if derived is not None and derived != entered:
            out.problems.append(
                (
                    "amount",
                    f"{formula}({fmt(derived)}천원)과 넣은 금액({fmt(entered)}천원)이 다릅니다 — "
                    "넣은 금액으로 계산했습니다.",
                )
            )
        out.amount = entered
        return out
    if derived is None:
        return out
    if derived > max_amount:
        out.problems.append(("amount", TOO_LARGE))
        return out
    out.amount, out.derived = derived, True
    return out


def equipment_amount(row: Any, *, max_amount: int = MAX_AMOUNT) -> RowAmount:
    """연구시설·장비·재료비 한 줄 — 금액을 넣었으면 그 값, 비었고 수량·단가가 있으면 수량 × 단가.
    수량·단가 가운데 하나만 있으면 빈칸(모름)."""
    out = RowAmount()
    quantity, m1 = parse_quantity(row.quantity)
    price, m2 = parse_price(row.price)
    if m1:
        out.problems.append(("quantity", m1))
    if m2:
        out.problems.append(("price", m2))
    both = quantity is not None and price is not None
    derived = product_amount(quantity, price) if both else None  # type: ignore[arg-type]
    return _entered_or_derived(
        row.amount, derived, formula="수량 × 단가", max_amount=max_amount, out=out
    )


def external_amount(row: Any, months: int | None, *, max_amount: int = MAX_AMOUNT) -> RowAmount:
    """외부인건비 한 줄 — 금액을 넣었으면 그 값, 비었고 대표호봉(월)·참여율·연구기간이 있으면
    내부인건비와 같은 산식(천원 미만 버림)."""
    out = RowAmount()
    base, m1 = parse_base(row.base)
    rate, m2 = parse_rate(row.rate)
    if m1:
        out.problems.append(("base", m1))
    if m2:
        out.problems.append(("rate", m2))
    derived = (
        labor_amount(base, months, rate)
        if base is not None and rate is not None and months is not None
        else None
    )
    return _entered_or_derived(
        row.amount,
        derived,
        formula="대표호봉(월) × 연구기간 × 참여율",
        max_amount=max_amount,
        out=out,
    )


def _filled(row: Any) -> bool:
    return any(str(v or "").strip() for v in row.model_dump().values())


def _sum(values: Sequence[int | None]) -> int | None:
    if not values or any(v is None for v in values):
        return None
    return sum(v for v in values if v is not None)


def _add(*values: int | None) -> int | None:
    return None if any(v is None for v in values) else sum(v for v in values if v is not None)


class _Problems:
    def __init__(self) -> None:
        self.items: list[BudgetProblem] = []

    def add(self, where: str, message: str) -> None:
        if message:
            self.items.append(BudgetProblem(field=where, message=message))


# ── 계산 ────────────────────────────────────────────────────
def compute(
    inp: BudgetInput,
    *,
    project_months: int | None = None,
    project_single_year: bool | None = None,
    proposal_budget: str = "",
    rate_percent: int = 5,
    year_note: str = "",
    derive: bool = False,
    max_amount: int = MAX_AMOUNT,
    names: Mapping[str, str] | None = None,
) -> BudgetResult:
    """입력 → 총괄표 9줄·내부인건비 줄 금액·과학문화활동비 상한·경고. 부작용 없음.

    `derive`·`max_amount`·`names` 는 제안서 "예상 연구비(안)"이 쓴다(ADR 0115) — 기본값은
    연구계획서의 종전 동작 그대로다: 외부인건비·연구시설·장비·재료비는 금액 칸만 읽고, 문구도
    종전 글이다."""
    labels = {**CATEGORY_LABELS, **(names or {})}

    def fill_hint(name: str) -> str:
        old = "를" if name == "internal" else "을(를)"  # 연구계획서의 종전 문구
        obj = old if names is None else particle(labels[name], "을", "를")
        return f"{labels[name]}{obj} 넣거나 '해당 없음'을 고르십시오"

    def both_hint(first: str, second: str) -> str:
        obj = "를" if names is None else particle(labels[second], "을", "를")
        return f"{labels[first]}·{labels[second]}{obj} 모두 알아야 합니다"

    problems = _Problems()
    warnings: list[str] = []
    lines: dict[str, BudgetLine] = {}

    def line(key: str, amount: int | None, missing: list[str]) -> None:
        title = dict(LINE_TITLES)[key]
        lines[key] = BudgetLine(
            key=key, title=title, amount=amount, missing=[] if amount is not None else missing
        )

    # 연구기간
    months, msg = parse_months(inp.months)
    problems.add("months", msg)
    source = "input" if months is not None else "none"
    if months is None and not str(inp.months or "").strip() and project_months is not None:
        months, source = project_months, "project"

    none = set(inp.none)

    # 내부인건비 — 줄마다
    internal_amounts: list[int | None] = []
    internal_missing: list[str] = []
    rows = [r for r in inp.internal if _filled(r)]
    for i, row in enumerate(rows):
        base, m1 = parse_base(row.base)
        rate, m2 = parse_rate(row.rate)
        problems.add(f"internal.{i}.base", m1)
        problems.add(f"internal.{i}.rate", m2)
        gaps = []
        if base is None:
            gaps.append("대표호봉(월)")
        if rate is None:
            gaps.append("참여율")
        if months is None:
            gaps.append("연구기간(개월)")
        if gaps:
            internal_amounts.append(None)
            internal_missing.append(f"{i + 1}번째 줄의 " + "·".join(gaps))
        else:
            amount = labor_amount(base, months, rate)  # type: ignore[arg-type]
            if derive and amount > max_amount:  # 설정의 금액 상한 — 그 줄은 빈칸
                problems.add(f"internal.{i}.base", TOO_LARGE)
                internal_amounts.append(None)
                internal_missing.append(f"{i + 1}번째 줄의 금액(상한을 넘습니다)")
            else:
                internal_amounts.append(amount)
    internal_total = _sum(internal_amounts)
    if not rows:
        if "internal" in none:
            internal_total = 0  # 내부 인원이 없는 과제 — 사람이 '해당 없음'을 골랐다
        else:
            internal_missing.append(fill_hint("internal"))
    line("labor_internal", internal_total, internal_missing)
    if months is None and rows:
        warnings.append(MONTHS_MISSING)

    def amounts_of(
        name: str,
        items: Sequence[Any],
        attr: str,
        row_amount: Callable[[Any], RowAmount] | None = None,
    ) -> int | None:
        filled = [r for r in items if _filled(r)]
        if not filled:
            if name in none:
                return 0
            return None
        values: list[int | None] = []
        for i, row in enumerate(filled):
            if row_amount is None:
                value, m = parse_amount(getattr(row, attr), max_amount)
                problems.add(f"{name}.{i}.{attr}", m)
            else:  # 금액 칸이 비었으면 산식으로 (derive)
                found = row_amount(row)
                for where, m in found.problems:
                    problems.add(f"{name}.{i}.{where}", m)
                value = found.amount
            values.append(value)
        return _sum(values)

    def missing_of(name: str, value: int | None, items: Sequence[Any]) -> list[str]:
        if value is not None:
            return []
        if not any(_filled(r) for r in items):
            return [fill_hint(name)]
        if derive and name in DERIVE_MISSING:
            return [f"{labels[name]}: {DERIVE_MISSING[name]}"]
        return [f"{labels[name]} 금액이 빈 줄이 있습니다"]

    def by_formula(fn: Callable[[Any], RowAmount]) -> Callable[[Any], RowAmount] | None:
        return fn if derive else None

    external = amounts_of(
        "external",
        inp.external,
        "amount",
        by_formula(lambda row: external_amount(row, months, max_amount=max_amount)),
    )
    line("labor_external", external, missing_of("external", external, inp.external))
    labor = _add(lines["labor_internal"].amount, external)
    line("labor_subtotal", labor, [both_hint("internal", "external")])

    equipment = amounts_of(
        "equipment",
        inp.equipment,
        "amount",
        by_formula(lambda row: equipment_amount(row, max_amount=max_amount)),
    )
    line("direct_equipment", equipment, missing_of("equipment", equipment, inp.equipment))
    activity_rows = [inp.activity[k] for k in ACTIVITY_KEYS if k in inp.activity]
    activity = amounts_of("activity", activity_rows, "amount")
    line("direct_activity", activity, missing_of("activity", activity, activity_rows))
    direct = _add(equipment, activity)
    line("direct_subtotal", direct, [both_hint("equipment", "activity")])

    commissioned = amounts_of("commissioned", inp.commissioned, "total")
    line("commissioned", commissioned, missing_of("commissioned", commissioned, inp.commissioned))
    indirect = amounts_of("indirect", inp.indirect, "amount")
    line("indirect", indirect, missing_of("indirect", indirect, inp.indirect))
    total = _add(labor, direct, commissioned, indirect)
    line("total", total, ["빈 비목이 있어 총계를 내지 않았습니다"])

    # 과학문화활동비 상한 (인건비 소계 × 5%)
    cap: int | None = None
    over = False
    indirect_name = labels["indirect"]
    if labor is not None:
        exact = Decimal(labor) * Decimal(rate_percent) / Decimal(100)
        cap = int(exact.to_integral_value(rounding=ROUND_FLOOR))
        if indirect is not None and Decimal(indirect) > exact:
            over = True
            warnings.append(
                f"{indirect_name}({fmt(indirect)}천원)"
                f"{particle(indirect_name, '이', '가')} 인건비 소계의 {rate_percent}%"
                f"({fmt(cap)}천원)를 넘습니다({INDIRECT_BASIS}). 저장은 되지만 금액을 확인해 "
                "주십시오."
            )
    elif indirect:
        warnings.append(
            f"인건비 소계를 모르면 {indirect_name} 상한"
            f"(인건비의 {rate_percent}%)을 확인할 수 없습니다."
        )

    single = inp.single_year if inp.single_year is not None else bool(project_single_year)
    return BudgetResult(
        months=months,
        months_source=source,  # type: ignore[arg-type]
        internal_amounts=internal_amounts,
        lines=[lines[k] for k, _ in LINE_TITLES],
        indirect_cap=cap,
        indirect_over=over,
        single_year=single,
        problems=problems.items,
        warnings=warnings,
        proposal_budget=proposal_budget,
        year_note=year_note,
    )


def net_total(result: BudgetResult) -> int | None:
    """실제 소요예산(내부인건비 제외) = 외부인건비 + 직접비 소계 + 위탁연구비 + 과학문화활동비.
    내부인건비(미지급)가 빈칸이어도 낸다 — 나머지 가운데 하나라도 모르면 빈칸(None)."""

    def amount(key: str) -> int | None:
        found = result.line(key)
        return found.amount if found is not None else None

    return _add(
        amount("labor_external"),
        amount("direct_subtotal"),
        amount("commissioned"),
        amount("indirect"),
    )


# ── 서식 칸 값 ─────────────────────────────────────────────
def form_values(inp: BudgetInput, result: BudgetResult) -> dict[str, Any]:
    """연구개발비 서식 칸 값 {BUDGET_KEYS 의 key: 값} — `forms.normalize` 에 넣을 모양. 빈 금액은
    빈칸(""), 총괄표 '계' 열은 한 해 과제일 때만 당해연도와 같은 값. 비고의 인쇄 글자('미지급')를
    덮지 않게 비고 열에는 쓰지 않는다."""
    amounts = {ln.key: fmt(ln.amount) for ln in result.lines}
    total_rows = {
        key: {"year1": amounts[key], **({"sum": amounts[key]} if result.single_year else {})}
        for key, _ in LINE_TITLES
    }
    year_rows = {key: {"amount": amounts[key]} for key, _ in LINE_TITLES}
    internal = []
    filled = [r for r in inp.internal if _filled(r)]
    for row, amount in zip(filled, result.internal_amounts, strict=False):
        base, _ = parse_base(row.base)
        rate, _ = parse_rate(row.rate)
        internal.append(
            {
                "kind": row.kind,
                "name": row.name,
                "series": row.series,
                "rank": row.rank,
                "base": _fmt_dec(base) if base is not None else row.base,
                "rate": _fmt_dec(rate) if rate is not None else row.rate,
                "amount": fmt(amount),
                "note": row.note,
            }
        )

    def amount_text(text: str) -> str:
        value, _ = parse_amount(text)
        return fmt(value) if value is not None else str(text or "").strip()

    external = [
        {**r.model_dump(), "amount": amount_text(r.amount)} for r in inp.external if _filled(r)
    ]
    equipment = [
        {**r.model_dump(), "amount": amount_text(r.amount)} for r in inp.equipment if _filled(r)
    ]
    activity = {
        key: {**row.model_dump(), "amount": amount_text(row.amount)}
        for key, row in inp.activity.items()
        if key in ACTIVITY_KEYS and _filled(row)
    }
    commissioned = [
        {**r.model_dump(), "total": amount_text(r.total)} for r in inp.commissioned if _filled(r)
    ]
    indirect = [
        {**r.model_dump(), "amount": amount_text(r.amount)} for r in inp.indirect if _filled(r)
    ]
    return {
        "budget_total": total_rows,
        "budget_year": year_rows,
        "cost_period": str(result.months) if result.months is not None else "",
        "cost_labor_internal": internal,
        "cost_labor_external": external,
        "cost_equipment": equipment,
        "cost_activity": activity,
        "cost_commissioned": commissioned,
        "cost_indirect": indirect,
    }


def summary_lines(result: BudgetResult) -> list[str]:
    """AI 자가 점검에 보내는 연구개발비 요약 — 앱이 계산한 값만(빈칸은 '빈칸')."""
    months = result.months if result.months is not None else "빈칸"
    out = [f"당해연도 연구기간(개월): {months}"]
    if result.year_note:
        out.append(f"금액 기준: {result.year_note}")
    for ln in result.lines:
        out.append(f"{ln.title}: {fmt(ln.amount) + '천원' if ln.amount is not None else '빈칸'}")
    if result.indirect_cap is not None:
        out.append(f"과학문화활동비 상한(인건비 소계의 5%): {fmt(result.indirect_cap)}천원")
    if result.indirect_over:
        out.append("과학문화활동비가 상한을 넘음")
    return out


def coerce_input(
    raw: Mapping[str, Any] | None,
    *,
    max_rows: int = MAX_BUDGET_ROWS,
    names: Mapping[str, str] | None = None,
) -> BudgetInput:
    """저장된·들어온 입력 → BudgetInput. 모양이 틀리면 ValueError(pydantic). 표 행 수 상한."""
    labels = {**CATEGORY_LABELS, **(names or {})}
    inp = BudgetInput.model_validate(dict(raw or {}))
    for name in ("internal", "external", "equipment", "commissioned", "indirect"):
        if len(getattr(inp, name)) > max_rows:
            raise ValueError(f"{labels[name]} 줄이 너무 많습니다 (최대 {max_rows}).")
    unknown = sorted(k for k in inp.activity if k not in ACTIVITY_KEYS)
    if unknown:
        raise ValueError(f"{labels['activity']} 구분이 올바르지 않습니다.")
    return inp
