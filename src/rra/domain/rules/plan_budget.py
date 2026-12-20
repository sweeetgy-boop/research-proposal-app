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
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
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

_SPACES = re.compile(r"[\s,]")
_INT = re.compile(r"\d{1,12}")
_DEC = re.compile(r"\d{1,12}(?:\.\d{1,3})?")


# ── 값 읽기 ────────────────────────────────────────────────
def _plain(text: object) -> str:
    return _SPACES.sub("", str(text or ""))


def parse_amount(text: object) -> tuple[int | None, str]:
    """금액(천원, 0 이상 정수) → (값, 문제). 빈 칸은 (None, "")."""
    raw = _plain(text)
    if not raw:
        return None, ""
    if not _INT.fullmatch(raw):
        return None, "금액은 천원 단위 숫자로 넣습니다."
    value = int(raw)
    if value > MAX_AMOUNT:
        return None, "금액이 너무 큽니다."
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
) -> BudgetResult:
    """입력 → 총괄표 9줄·내부인건비 줄 금액·과학문화활동비 상한·경고. 부작용 없음."""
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
            internal_amounts.append(labor_amount(base, months, rate))  # type: ignore[arg-type]
    internal_total = _sum(internal_amounts)
    if not rows:
        if "internal" in none:
            internal_total = 0  # 내부 인원이 없는 과제 — 사람이 '해당 없음'을 골랐다
        else:
            internal_missing.append("내부인건비를 넣거나 '해당 없음'을 고르십시오")
    line("labor_internal", internal_total, internal_missing)
    if months is None and rows:
        warnings.append(MONTHS_MISSING)

    def amounts_of(name: str, items: Sequence[Any], attr: str) -> int | None:
        filled = [r for r in items if _filled(r)]
        if not filled:
            if name in none:
                return 0
            return None
        values: list[int | None] = []
        for i, row in enumerate(filled):
            value, m = parse_amount(getattr(row, attr))
            problems.add(f"{name}.{i}.{attr}", m)
            values.append(value)
        return _sum(values)

    def missing_of(name: str, value: int | None, items: Sequence[Any]) -> list[str]:
        if value is not None:
            return []
        label = CATEGORY_LABELS[name]
        if not any(_filled(r) for r in items):
            return [f"{label}을(를) 넣거나 '해당 없음'을 고르십시오"]
        return [f"{label} 금액이 빈 줄이 있습니다"]

    external = amounts_of("external", inp.external, "amount")
    line("labor_external", external, missing_of("external", external, inp.external))
    labor = _add(lines["labor_internal"].amount, external)
    line("labor_subtotal", labor, ["내부인건비·외부인건비를 모두 알아야 합니다"])

    equipment = amounts_of("equipment", inp.equipment, "amount")
    line("direct_equipment", equipment, missing_of("equipment", equipment, inp.equipment))
    activity_rows = [inp.activity[k] for k in ACTIVITY_KEYS if k in inp.activity]
    activity = amounts_of("activity", activity_rows, "amount")
    line("direct_activity", activity, missing_of("activity", activity, activity_rows))
    direct = _add(equipment, activity)
    line("direct_subtotal", direct, ["연구시설·장비·재료비·연구활동비를 모두 알아야 합니다"])

    commissioned = amounts_of("commissioned", inp.commissioned, "total")
    line("commissioned", commissioned, missing_of("commissioned", commissioned, inp.commissioned))
    indirect = amounts_of("indirect", inp.indirect, "amount")
    line("indirect", indirect, missing_of("indirect", indirect, inp.indirect))
    total = _add(labor, direct, commissioned, indirect)
    line("total", total, ["빈 비목이 있어 총계를 내지 않았습니다"])

    # 과학문화활동비 상한 (인건비 소계 × 5%)
    cap: int | None = None
    over = False
    if labor is not None:
        exact = Decimal(labor) * Decimal(rate_percent) / Decimal(100)
        cap = int(exact.to_integral_value(rounding=ROUND_FLOOR))
        if indirect is not None and Decimal(indirect) > exact:
            over = True
            warnings.append(
                f"과학문화활동비({fmt(indirect)}천원)가 인건비 소계의 {rate_percent}%"
                f"({fmt(cap)}천원)를 넘습니다({INDIRECT_BASIS}). 저장은 되지만 금액을 확인해 "
                "주십시오."
            )
    elif indirect:
        warnings.append(
            "인건비 소계를 모르면 과학문화활동비 상한"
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


def coerce_input(raw: Mapping[str, Any] | None, *, max_rows: int = MAX_BUDGET_ROWS) -> BudgetInput:
    """저장된·들어온 입력 → BudgetInput. 모양이 틀리면 ValueError(pydantic). 표 행 수 상한."""
    inp = BudgetInput.model_validate(dict(raw or {}))
    for name in ("internal", "external", "equipment", "commissioned", "indirect"):
        if len(getattr(inp, name)) > max_rows:
            raise ValueError(f"{CATEGORY_LABELS[name]} 줄이 너무 많습니다 (최대 {max_rows}).")
    unknown = sorted(k for k in inp.activity if k not in ACTIVITY_KEYS)
    if unknown:
        raise ValueError("연구활동비 구분이 올바르지 않습니다.")
    return inp
