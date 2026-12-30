"""표의 칸 자리 (ADR 0138) — `TableBlock.rows`(합친 칸은 왼쪽 위에 한 번만) → 격자.

한/글은 칸마다 자리와 크기가 꼭 맞아야 연다. 겹치거나 모자란 표는 합친 칸을 줄이고 빈칸을 더해
맞추고 `fixed` 로 알린다. 칸의 글은 하나도 버리지 않는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from rra.domain.models.final_report import ReportCell
from rra.domain.rules.appendix import column_widths, text_units


@dataclass(frozen=True)
class Placed:
    row: int
    col: int
    row_span: int
    col_span: int
    cell: ReportCell


@dataclass(frozen=True)
class Grid:
    cells: tuple[Placed, ...]
    rows: int
    cols: int
    head_rows: int  # 쪽마다 되풀이할 머리 행의 수
    fixed: bool = False


def place(rows: Sequence[Sequence[ReportCell]]) -> Grid:
    taken: set[tuple[int, int]] = set()
    cells: list[Placed] = []
    fixed = False
    for r, row in enumerate(rows):
        c = 0
        for cell in row:
            while (r, c) in taken:
                c += 1
            high = min(cell.rowspan, len(rows) - r)
            wide = 1
            while wide < cell.colspan and (r, c + wide) not in taken:
                wide += 1
            fixed |= (high, wide) != (cell.rowspan, cell.colspan)
            taken.update((r + i, c + j) for i in range(high) for j in range(wide))
            cells.append(Placed(r, c, high, wide, cell))
            c += wide
    cols = max((c for _, c in taken), default=-1) + 1
    for r in range(len(rows)):
        for c in range(cols):
            if (r, c) not in taken:
                fixed = True
                cells.append(Placed(r, c, 1, 1, ReportCell()))
    cells, count = _drop_covered_rows(cells, len(rows))
    cells.sort(key=lambda p: (p.row, p.col))
    return Grid(tuple(cells), count, cols, _head_rows(cells, count), fixed)


def _drop_covered_rows(cells: list[Placed], rows: int) -> tuple[list[Placed], int]:
    """위에서 합쳐 내려온 칸뿐인 줄 — 시작하는 칸이 없는 줄은 보이지 않으므로 뺀다."""
    started = {p.row for p in cells}
    kept = [r for r in range(rows) if r in started]
    if len(kept) == rows:
        return cells, rows
    new = {r: i for i, r in enumerate(kept)}
    out = [
        replace(p, row=new[p.row], row_span=sum(p.row <= r < p.row + p.row_span for r in kept))
        for p in cells
    ]
    return out, len(kept)


def _head_rows(cells: Sequence[Placed], rows: int) -> int:
    n = 0
    while n < rows and all(p.cell.header for p in cells if p.row == n):
        n += 1
    if n == rows:  # 모두 머리면 되풀이할 것이 없다
        return 0
    # 아래로 합친 칸이 머리 밖까지 이어지면 그 줄까지는 되풀이하지 않는다
    while n and any(p.row < n < p.row + p.row_span for p in cells):
        n -= 1
    return n


def widths(grid: Grid, total: int, min_width: int) -> list[int]:
    """글의 길이에 견준 열 폭. 칸이 너무 많아 나눌 수 없으면 ValueError."""
    weights = [2.0] * grid.cols

    def need(p: Placed) -> float:
        return min(max((text_units(x) for x in p.cell.text.split("\n")), default=0), 40) + 2.0

    for p in grid.cells:
        if p.col_span == 1:
            weights[p.col] = max(weights[p.col], need(p))
    return column_widths(total, [(None, w) for w in weights], min_width=min_width)
