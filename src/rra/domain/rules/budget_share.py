"""산출내역(`budget_estimate`)의 공유 본문 (ADR 0115 덧붙임) — 순수 함수. 받은 사람의 공유 화면이
항목마다 의견을 달 수 있게 읽을 글로 묶는다.

    items = share_items(doc.content, settings)

- 금액은 저장된 결과 칸을 믿지 않고 `budget_estimate.read_content` 가 입력에서 다시 낸 것만 쓴다.
  새로 셈하는 것은 없다. 모르는 값은 "—"(0 이 아니다), '해당 없음'을 고른 비목은 "해당 없음".
- 받는 것은 `content` 뿐이다 — `meta`(유사과제 참고: 다른 과제의 제목·연구비, 제안서 번호)는 이
  함수에 들어오지 않는다. 본문 금액 기준·예산과목·별첨 여부도 싣지 않는다.
- 성명은 `read_content` 가 비우고, 여기서도 읽지 않는다.
- 항목 key 는 설정의 세목 key 에서 정해져 줄을 더하거나 지워도 바뀌지 않는다(단 의견이 남는다).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from rra.domain.models.budget import (
    GROSS_TITLE,
    INPUT_OF,
    NET_TITLE,
    UNPAID_LABEL,
    BudgetSettings,
    EstimateResult,
)
from rra.domain.models.plans import BudgetInput
from rra.domain.models.shares import ShareItem
from rra.domain.rules import plan_budget as pb
from rra.domain.rules.budget_appendix import NONE_LABEL, entered_amount, is_none, number_text
from rra.domain.rules.budget_estimate import EMPTY, clean_input, money, read_content, summary

DETAIL_GROUP = "비목별 명세"
SEP = " · "
ENTERED_NOTE = "넣은 금액으로 계산"  # 편집기의 알림과 같은 뜻 — 산식 값과 다른 줄에만


def _line(value: object) -> str:
    return " ".join(str(value or "").split())


def _labelled(label: str, value: object) -> str:
    text = _line(value)
    return f"{label} {text}" if text else ""


def _measure(parsed: tuple[Decimal | None, str], raw: object, unit: str) -> str:
    """읽은 수는 쉼표와 단위를 붙여, 읽지 못한 글은 적은 그대로."""
    text = _line(raw)
    return number_text(parsed, text) + (unit if parsed[0] is not None else "")


def _amount(amount: int | None, *, differs: bool = False) -> str:
    if amount is None:
        return ""
    return f"금액 {money(amount)}" + (f"({ENTERED_NOTE})" if differs else "")


def _entered_rows(result: EstimateResult, name: str) -> set[int]:
    """넣은 금액이 산식 값과 다르다고 계산 규칙이 알린 줄 — 금액 칸에 알림이 있는데 금액이 있는 줄
    (잘못 친 금액은 금액이 빈칸이다)."""
    found = (p.field.split(".") for p in result.problems)
    return {int(f[1]) for f in found if len(f) == 3 and f[0] == name and f[2] == "amount"}


def _count(row: Any) -> str:
    """수량과 단위 — 단위가 숫자로 시작하면("1식"·"100m") 수량과 붙어 읽히지 않게 뗀다."""
    parsed, unit = pb.parse_quantity(row.quantity), _line(row.unit)
    if not _line(row.quantity):
        return f"단위 {unit}" if unit else ""
    if unit and (unit[0].isnumeric() or unit[0] in ".,"):
        return f"수량 {_measure(parsed, row.quantity, '')} (단위 {unit})"
    return f"수량 {_measure(parsed, row.quantity, unit)}"


def _join(parts: Sequence[str]) -> str:
    return SEP.join(p for p in parts if p)


def _labor(row: Any, amount: int | None, months: int | None, *, differs: bool = False) -> str:
    base = _measure(pb.parse_base(row.base), row.base, "천원")
    rate = _measure(pb.parse_rate(row.rate), row.rate, "%")
    period = f"{months}개월" if months is not None and base and rate else ""
    factors = [
        f"대표호봉(월) {base}" if base else "",
        period,
        f"참여율 {rate}" if rate else "",
    ]
    return _join(
        [
            _line(row.kind),
            _line(row.series),
            _line(row.rank),
            " × ".join(f for f in factors if f),
            _amount(amount, differs=differs),
            _labelled("비고:", row.note),
        ]
    )


def _equipment(row: Any, amount: int | None, *, differs: bool) -> str:
    price = _measure(pb.parse_price(row.price), row.price, "천원")
    factors = [_count(row), f"단가 {price}" if price else ""]
    return _join(
        [
            _line(row.kind),
            _line(row.item),
            _line(row.spec),
            " × ".join(f for f in factors if f),
            _amount(amount, differs=differs),
            _labelled("비고:", row.note),
        ]
    )


def _typed(value: object, settings: BudgetSettings) -> str:
    text = entered_amount(value, settings)
    return f"금액 {text}천원" if text else ""


def _rows(
    key: str, inp: BudgetInput, result: EstimateResult, settings: BudgetSettings
) -> list[str]:
    if key == "labor_internal":
        pairs = zip(inp.internal, result.internal_amounts, strict=True)
        return [_labor(row, amount, result.months) for row, amount in pairs]
    if key == "labor_external":
        pairs = zip(inp.external, result.external_amounts, strict=True)
        entered = _entered_rows(result, "external")
        return [
            _labor(row, amount, result.months, differs=i in entered)
            for i, (row, amount) in enumerate(pairs)
        ]
    if key == "direct_equipment":
        pairs = zip(inp.equipment, result.equipment_amounts, strict=True)
        entered = _entered_rows(result, "equipment")
        return [_equipment(row, amt, differs=i in entered) for i, (row, amt) in enumerate(pairs)]
    if key == "direct_activity":
        return [
            _join(
                [
                    kind.name,
                    _labelled("산출근거:", row.basis),
                    _typed(row.amount, settings),
                    _labelled("비고:", row.note),
                ]
            )
            for kind in settings.activity_rows
            if (row := inp.activity.get(kind.key)) is not None
        ]
    if key == "commissioned":
        return [
            _join(
                [
                    _line(row.task),
                    _line(row.type),
                    _labelled("시작일", row.start),
                    _labelled("종료일", row.end),
                    _labelled("개월수", row.months),
                    _typed(row.total, settings),
                    _labelled("비고:", row.note),
                ]
            )
            for row in inp.commissioned
        ]
    return [
        _join(
            [
                _line(row.item),
                _labelled("산출근거:", row.basis),
                _typed(row.amount, settings),
                _labelled("비고:", row.note),
            ]
        )
        for row in inp.indirect
    ]


def _detail(key: str, inp: BudgetInput, result: EstimateResult, settings: BudgetSettings) -> str:
    """비목 하나의 명세 — 줄마다 번호, 끝에 합계. 채운 줄이 없으면 "해당 없음" 또는 빈 글(화면이
    '비어 있는 항목'으로 접는다)."""
    if is_none(inp, key):
        return NONE_LABEL
    rows = [row for row in _rows(key, inp, result, settings) if row]
    if not rows:
        return ""
    line = result.line(key)
    total = money(line.amount if line is not None else None)
    return "\n".join([*(f"{n}. {row}" for n, row in enumerate(rows, 1)), f"합계 {total}"])


def _total_table(inp: BudgetInput, view: Mapping[str, Any]) -> str:
    """총괄표 — 비목·소계마다 한 줄(두 합계는 따로 항목이 있어 뺀다)."""
    out = []
    for row in view["lines"]:
        if row["kind"] == "total":
            continue
        none = row["key"] in INPUT_OF and is_none(inp, row["key"])
        note = f" ({row['note']})" if row["note"] else ""
        out.append(f"{row['title']}{note}: {NONE_LABEL if none else row['text']}")
    return "\n".join(out)


def share_items(content: Mapping[str, Any] | None, settings: BudgetSettings) -> list[ShareItem]:
    """산출내역 내용 → 공유 화면의 본문 항목('문서 전체'는 공유 규칙이 붙인다)."""
    # 깨진 입력을 빈 산출내역으로 보이지 않는다 — 여기서 나는 예외는 "본문을 읽지 못했습니다"
    raw = content.get("budget") if isinstance(content, Mapping) else content
    clean_input(raw, settings, drop_empty=True)
    read = read_content(content, settings)
    inp, result = read.budget, read.budget_result
    view = summary(result, settings)
    months = f"{result.months}개월" if result.months is not None else EMPTY
    return [
        ShareItem(key="months", title="연구기간", text=months),
        ShareItem(key="total_table", title="총괄표", text=_total_table(inp, view)),
        ShareItem(key="net_total", title=NET_TITLE, text=view["net"]["text"]),
        ShareItem(key="gross_total", title=GROSS_TITLE, text=view["gross"]["text"]),
        *(
            ShareItem(
                key=f"detail_{c.key}",
                title=f"{c.name} ({UNPAID_LABEL})" if c.unpaid else c.name,
                text=_detail(c.key, inp, result, settings),
                group=DETAIL_GROUP,
            )
            for c in settings.categories
        ),
    ]
