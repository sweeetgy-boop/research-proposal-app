"""산출내역 → 별첨 "연구개발비 산출내역(안)" 의 표 (ADR 0117) — 순수 함수. 금액 단위는 **천원**.

    out = appendix_of(inp, result, settings)
    out.appendix   # Appendix 또는 None(채운 내용이 없거나 만들 수 없다)
    out.message    # 만들지 않은 까닭 — 화면 문구(만들었으면 빈 글)

표는 세칙 별지 제3호서식 7(연구개발비)의 당해연도 총괄표·소요명세서와 같은 행·열·병합이다. 서식과
다른 점(까닭은 ADR 0117): 직접비의 번호를 (2)로, 연구활동비 합계 행에 금액 칸을, 총괄표 끝에 "실제
소요예산(내부인건비 제외)" 한 행을 둔다.

- 금액은 `budget_estimate.compute` 의 결과를 옮길 뿐 다시 셈하지 않는다. 모르는 값은 빈칸이다 —
  0 은 '해당 없음'을 고른 비목과 0 을 넣은 칸에만 나온다.
- 성명 열은 늘 빈칸이다(입력에 무엇이 들어 있어도).
- 비목은 설정(`config/budget.yaml categories`)에 있는 것만 그린다.
- 글을 자르지 않는다. 별첨 모델의 상한을 넘으면 어느 칸 때문인지 알린다(`message`).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from rra.domain.models.appendix import (
    MAX_CELL_CHARS,
    MAX_CELL_LINES,
    MAX_ROWS,
    Appendix,
    Column,
    Heading,
    Note,
    Table,
)
from rra.domain.models.budget import (
    APPENDIX_NAME,
    GROSS_TITLE,
    INPUT_OF,
    NET_TITLE,
    UNPAID_LABEL,
    BudgetSettings,
    EstimateResult,
)
from rra.domain.models.plans import ActivityRow, BudgetInput
from rra.domain.rules import plan_budget as pb
from rra.domain.rules.appendix import clean_text
from rra.domain.rules.budget_estimate import SUBTOTALS, basis_line

NONE_LABEL = "해당 없음"
EMPTY_MESSAGE = "채운 내용이 없어 붙지 않습니다."
REFUSED = "별첨을 만들 수 없습니다 — "
TOTAL = "합계"

# 총괄표의 비목 묶음 — (세목 key 들, 소계 줄 key). 서식 순서
GROUPS: tuple[tuple[tuple[str, ...], str], ...] = (
    (SUBTOTALS["labor_subtotal"], "labor_subtotal"),
    (SUBTOTALS["direct_subtotal"], "direct_subtotal"),
    (("commissioned",), ""),
    (("indirect",), ""),
)

# 열 (제목, 서식의 폭 mm)
LABOR_COLUMNS = (
    ("구분", 15.0),
    ("성명", 21.0),
    ("직렬", 17.0),
    ("직급", 17.0),
    ("대표호봉(월)", 25.0),
    ("참여율(%)", 22.0),
    ("금액", 22.0),
    ("비고", 18.0),
)
EQUIPMENT_COLUMNS = (
    ("구분", 20.3),
    ("품명", 20.3),
    ("규격", 20.3),
    ("단위", 20.3),
    ("수량", 20.3),
    ("단가", 20.3),
    ("금액", 20.3),
    ("비고", 15.3),
)
ACTIVITY_COLUMNS = (("구분", 40.6), ("산출근거", 40.6), ("금액", 40.6), ("비고", 35.6))
COMMISSIONED_COLUMNS = (
    ("과업명", 23.2),
    ("성격(용역/공동)", 33.2),
    ("시작일", 19.9),
    ("종료일", 19.9),
    ("개월수", 19.9),
    ("총액", 23.2),
    ("비고", 18.2),
)
INDIRECT_COLUMNS = (("내역", 40.6), ("산출근거", 40.6), ("금액", 40.6), ("비고", 35.6))
NUMBER_TITLES = frozenset({"대표호봉(월)", "참여율(%)", "수량", "단가", "금액", "총액"})


@dataclass(frozen=True)
class AppendixOutcome:
    """별첨 또는 만들지 않은 까닭. empty = 채운 내용이 없다(오류가 아니다)."""

    appendix: Appendix | None = None
    empty: bool = False
    message: str = ""


@dataclass
class _Cells:
    """사용자가 넣은 글이 지나는 자리 — 별첨 모델의 상한을 넘는 칸을 이름으로 모은다."""

    too_long: list[str] = field(default_factory=list)

    def text(self, value: object, where: str) -> str:
        try:
            return clean_text(
                str(value or ""), limit=MAX_CELL_CHARS, multiline=True, max_lines=MAX_CELL_LINES
            )
        except ValueError:
            self.too_long.append(where)
            return ""


def _filled(row: Any) -> bool:
    return any(str(v or "").strip() for v in row.model_dump().values())


def is_none(inp: BudgetInput, key: str) -> bool:
    """'해당 없음'으로 센 비목인가 — 넣은 줄이 있으면 줄이 먼저다(계산 규칙과 같다)."""
    name = INPUT_OF[key]
    if name not in inp.none:
        return False
    rows = inp.activity.values() if name == "activity" else getattr(inp, name)
    return not any(_filled(r) for r in rows)


def is_blank(inp: BudgetInput, result: EstimateResult) -> bool:
    """붙일 내용이 없다 — 채운 줄이 하나도 없고 합계도 모두 빈칸(연구기간만 있는 것도 빈 것)."""
    rows = [
        *inp.internal,
        *inp.external,
        *inp.equipment,
        *inp.activity.values(),
        *inp.commissioned,
        *inp.indirect,
    ]
    lines = [*result.lines, result.net_total]
    return not any(_filled(r) for r in rows) and all(ln.amount is None for ln in lines)


def _amount(result: EstimateResult, key: str) -> str:
    line = result.line(key)
    return pb.fmt(line.amount if line is not None else None)


def number_text(parsed: tuple[Decimal | None, str], text: str) -> str:
    """읽은 수는 쉼표를 넣어, 읽지 못한 글은 적은 그대로."""
    value, _ = parsed
    if value is None:
        return text
    whole, _, frac = format(value.normalize(), "f").partition(".")
    return f"{int(whole):,}" + (f".{frac}" if frac else "")


def _table(
    columns: Sequence[tuple[str, float]],
    rows: Sequence[Sequence[str]],
    *,
    merges: Sequence[tuple[int, int, int, int]] = (),
) -> Table:
    return Table(
        columns=[
            Column(title=t, width_mm=w, align="right" if t in NUMBER_TITLES else "center")
            for t, w in columns
        ],
        rows=rows,
        merges=merges,
    )


# ── 가. 총괄표 ──────────────────────────────────────────────
def _total_table(inp: BudgetInput, result: EstimateResult, settings: BudgetSettings) -> Table:
    rows: list[tuple[str, str, str, str]] = []
    merges: list[tuple[int, int, int, int]] = [(0, 0, 0, 1)]
    for keys, subtotal in GROUPS:
        found = [c for c in settings.categories if c.key in keys]
        if not found:
            continue
        first = len(rows) + 1  # 격자의 0 번 행은 열 제목
        for i, c in enumerate(found):
            note = UNPAID_LABEL if c.unpaid else NONE_LABEL if is_none(inp, c.key) else ""
            group = c.group if i == 0 else ""
            name = "" if c.name == c.group else c.name
            rows.append((group, name, _amount(result, c.key), note))
            if not name:
                merges.append((first + i, 0, first + i, 1))
        if subtotal:
            rows.append(("", "소계", _amount(result, subtotal), ""))
            merges.append((first, 0, len(rows), 0))
    for title, key in ((GROSS_TITLE, "total"), (NET_TITLE, "net_total")):
        rows.append((title, "", _amount(result, key), ""))
        merges.append((len(rows), 0, len(rows), 1))
    return _table((("구분", 16.1), ("", 41.0), ("금액", 71.0), ("비고", 27.1)), rows, merges=merges)


# ── 나. 소요명세서 ──────────────────────────────────────────
def _with_total(
    columns: Sequence[tuple[str, float]],
    rows: list[list[str]],
    amount: str,
    *,
    none: bool,
    amount_at: int,
) -> Table:
    """자료 행 + 합계 행(금액 칸 앞을 모두 합친다). 자료가 없으면 서식처럼 빈 행 하나."""
    width = len(columns)
    if not rows:
        rows = [[NONE_LABEL if none and c == 0 else "" for c in range(width)]]
    note = NONE_LABEL if none else ""
    total = [TOTAL, *[""] * (amount_at - 1), amount, note]
    at = len(rows) + 1
    return _table(columns, [*rows, total], merges=[(at, 0, at, amount_at - 1)])


def _labor_table(
    name: str, rows: Sequence[Any], amounts: Sequence[int | None], *, none: bool, cells: _Cells
) -> Table:
    out: list[list[str]] = []
    for i, (row, amount) in enumerate(zip(rows, amounts, strict=True)):
        if not _filled(row):
            continue

        def text(attr: str, label: str, row: Any = row, n: int = i + 1) -> str:
            return cells.text(getattr(row, attr), f"{name} {n}번째 줄 {label}")

        out.append(
            [
                text("kind", "구분"),
                "",  # 성명 — 제안서 단계에서는 적지 않는다
                text("series", "직렬"),
                text("rank", "직급"),
                number_text(pb.parse_base(row.base), text("base", "대표호봉(월)")),
                number_text(pb.parse_rate(row.rate), text("rate", "참여율(%)")),
                pb.fmt(amount),
                text("note", "비고"),
            ]
        )
    if not out:
        out = [[NONE_LABEL, "", "", "", "", "", "0", ""] if none else [""] * len(LABOR_COLUMNS)]
    return _table(LABOR_COLUMNS, out)


def _equipment_table(
    name: str, inp: BudgetInput, result: EstimateResult, *, none: bool, cells: _Cells
) -> Table:
    out: list[list[str]] = []
    for i, (row, amount) in enumerate(zip(inp.equipment, result.equipment_amounts, strict=True)):
        if not _filled(row):
            continue

        def text(attr: str, label: str, row: Any = row, n: int = i + 1) -> str:
            return cells.text(getattr(row, attr), f"{name} {n}번째 줄 {label}")

        out.append(
            [
                text("kind", "구분"),
                text("item", "품명"),
                text("spec", "규격"),
                text("unit", "단위"),
                number_text(pb.parse_quantity(row.quantity), text("quantity", "수량")),
                number_text(pb.parse_price(row.price), text("price", "단가")),
                pb.fmt(amount),
                text("note", "비고"),
            ]
        )
    total = _amount(result, "direct_equipment")
    return _with_total(EQUIPMENT_COLUMNS, out, total, none=none, amount_at=6)


def entered_amount(value: object, settings: BudgetSettings) -> str:
    """금액 칸의 글 → "1,234". 계산이 읽지 못한 금액은 빈칸(합계에도 들어가지 않았다)."""
    return pb.fmt(pb.parse_amount(value, settings.max_amount_thousand)[0])


def _activity_table(
    inp: BudgetInput,
    result: EstimateResult,
    settings: BudgetSettings,
    *,
    none: bool,
    cells: _Cells,
) -> Table:
    out = []
    for kind in settings.activity_rows:
        row = inp.activity.get(kind.key) or ActivityRow()
        out.append(
            [
                kind.name,
                cells.text(row.basis, f"{kind.name} 산출근거"),
                entered_amount(row.amount, settings),
                cells.text(row.note, f"{kind.name} 비고"),
            ]
        )
    total = _amount(result, "direct_activity")
    return _with_total(ACTIVITY_COLUMNS, out, total, none=none, amount_at=2)


def _commissioned_table(
    name: str,
    inp: BudgetInput,
    result: EstimateResult,
    settings: BudgetSettings,
    *,
    none: bool,
    cells: _Cells,
) -> Table:
    labels = (
        ("task", "과업명"),
        ("type", "성격"),
        ("start", "시작일"),
        ("end", "종료일"),
        ("months", "개월수"),
    )
    out = []
    for i, row in enumerate(inp.commissioned):
        if not _filled(row):
            continue
        where = f"{name} {i + 1}번째 줄"
        out.append(
            [
                *(cells.text(getattr(row, attr), f"{where} {label}") for attr, label in labels),
                entered_amount(row.total, settings),
                cells.text(row.note, f"{where} 비고"),
            ]
        )
    total = _amount(result, "commissioned")
    return _with_total(COMMISSIONED_COLUMNS, out, total, none=none, amount_at=5)


def _indirect_table(
    name: str,
    inp: BudgetInput,
    result: EstimateResult,
    settings: BudgetSettings,
    *,
    none: bool,
    cells: _Cells,
) -> Table:
    out = []
    for i, row in enumerate(inp.indirect):
        if not _filled(row):
            continue
        where = f"{name} {i + 1}번째 줄"
        out.append(
            [
                cells.text(row.item, f"{where} 내역"),
                cells.text(row.basis, f"{where} 산출근거"),
                entered_amount(row.amount, settings),
                cells.text(row.note, f"{where} 비고"),
            ]
        )
    total = _amount(result, "indirect")
    return _with_total(INDIRECT_COLUMNS, out, total, none=none, amount_at=2)


def _cap_note(name: str, result: EstimateResult) -> str:
    text = f"※ {name}{pb.particle(name, '은', '는')} 인건비의 {result.indirect_rate_percent}% 이하"
    if result.indirect_cap is not None:
        text += f" — 상한 {pb.fmt(result.indirect_cap)}천원"
    if result.indirect_over:
        text += ". 상한을 넘었습니다"
    return text + "."


def _detail_blocks(
    inp: BudgetInput, result: EstimateResult, settings: BudgetSettings, cells: _Cells
) -> list[Any]:
    blocks: list[Any] = []
    number = 0
    for keys, _subtotal in GROUPS:
        found = [c for c in settings.categories if c.key in keys]
        if not found:
            continue
        number += 1
        blocks.append(Heading(text=f"({number}) {found[0].group}", level=2))
        for c in found:
            none = is_none(inp, c.key)
            if c.name != c.group:
                label = f"{c.name}({UNPAID_LABEL})" if c.unpaid else c.name
                blocks.append(Heading(text=f"⦁ {label}", level=2))
            if c.key == "labor_internal":
                rows, amounts = inp.internal, result.internal_amounts
                blocks.append(_labor_table(c.name, rows, amounts, none=none, cells=cells))
                blocks.append(
                    Note(text=f"※ {c.name} = 대표호봉(월)×연구기간×참여율 (천원 미만 버림)")
                )
            elif c.key == "labor_external":
                rows, amounts = inp.external, result.external_amounts
                blocks.append(_labor_table(c.name, rows, amounts, none=none, cells=cells))
                blocks.append(
                    Note(
                        text=f"※ {c.name}{pb.particle(c.name, '은', '는')} 공동연구원·사무원 등 "
                        "외부 인력의 인건비입니다."
                    )
                )
            elif c.key == "direct_equipment":
                blocks.append(_equipment_table(c.name, inp, result, none=none, cells=cells))
            elif c.key == "direct_activity":
                blocks.append(_activity_table(inp, result, settings, none=none, cells=cells))
            elif c.key == "commissioned":
                blocks.append(
                    _commissioned_table(c.name, inp, result, settings, none=none, cells=cells)
                )
            elif c.key == "indirect":
                blocks.append(
                    _indirect_table(c.name, inp, result, settings, none=none, cells=cells)
                )
                blocks.append(Note(text=_cap_note(c.name, result)))
    return blocks


# ── 별첨 ────────────────────────────────────────────────────
def appendix_of(
    inp: BudgetInput, result: EstimateResult, settings: BudgetSettings
) -> AppendixOutcome:
    """산출내역 → 별첨. 채운 내용이 없으면 `empty`, 별첨 모델의 상한에 걸리면 까닭을 적은 결과
    (예외를 내지 않는다). `result` 는 같은 `inp` 를 계산한 것(`budget_estimate.compute`)."""
    if is_blank(inp, result):
        return AppendixOutcome(empty=True, message=EMPTY_MESSAGE)
    for c in settings.categories:  # 합계 행까지 표 하나의 행 상한 안
        rows = getattr(inp, INPUT_OF[c.key])
        if len(rows) + 1 > MAX_ROWS:
            return AppendixOutcome(
                message=f"{REFUSED}'{c.name}' 표를 {MAX_ROWS - 1}줄 안으로 줄여 주십시오."
            )
    cells = _Cells()
    months = str(result.months) if result.months is not None else "(  )"
    try:
        blocks = [
            Note(text=f"(금액단위 : 천원) · 연구기간 : {months}개월"),
            Note(text=f"근거: {basis_line(settings)}"),
            Heading(text="가. 총괄표"),
            _total_table(inp, result, settings),
            Heading(text="나. 소요명세서"),
            *_detail_blocks(inp, result, settings, cells),
        ]
        if not cells.too_long:
            return AppendixOutcome(Appendix(title=APPENDIX_NAME, blocks=blocks))
    except ValueError:  # 칸 전체 수 상한 등 — 한 칸의 탓이 아닌 것
        return AppendixOutcome(message=f"{REFUSED}표의 줄 수를 줄여 주십시오.")
    where = "·".join(f"'{w}'" for w in cells.too_long[:3])
    more = f" 외 {len(cells.too_long) - 3}칸" if len(cells.too_long) > 3 else ""
    return AppendixOutcome(
        message=f"{REFUSED}{where}{more} 칸을 {MAX_CELL_CHARS}자·{MAX_CELL_LINES}줄 안으로 "
        "줄여 주십시오."
    )


def attach_state(outcome: AppendixOutcome, *, attach: bool) -> dict[str, Any]:
    """화면에 보일 별첨 상태 — `will_attach` 는 지금 마무리하면 붙는가."""
    if not attach:
        return {"will_attach": False, "state": "off", "message": "별첨으로 붙이지 않습니다."}
    if outcome.appendix is not None:
        message = f'마무리하면 한글 파일 뒤에 별첨 "{APPENDIX_NAME}"이 붙습니다.'
        return {"will_attach": True, "state": "ready", "message": message}
    state = "empty" if outcome.empty else "refused"
    return {"will_attach": False, "state": state, "message": outcome.message}
