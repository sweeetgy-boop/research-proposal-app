"""글자가 든 PDF → 중간 모양 (ADR 0135). 격리 자식 안에서만 돈다(`_source_worker`). PyMuPDF 만 쓴다.

PDF 에는 문단도 표도 없다 — 글자의 자리와 선뿐이다. 줄을 모아 문단을 만들고, 선으로 둘러싸인 칸을
표로, 그림과 선 뭉치를 그림으로 읽는다. 쪽은 정확하다. 머리말·꼬리말·쪽번호·각주는 자리로 가린다.
자바스크립트·첨부·링크는 건드리지 않는다.
"""

from __future__ import annotations

import inspect
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from rra.adapters.parsing._source_common import Context, Lost, Opened, Rejected
from rra.domain.models.source_raw import (
    PageStat,
    RawAside,
    RawCell,
    RawFigure,
    RawItem,
    RawPara,
    RawSource,
    RawTable,
)
from rra.domain.rules import scan_check, source_page
from rra.domain.rules import source_text as text_rules

type Box = tuple[float, float, float, float]

MARGIN = 0.12  # 머리말·꼬리말을 찾는 위아래 띠
CLIP_DPI = 200
MAX_LABELS = 600  # 그림 위의 글이 이보다 많으면 그림 속 글이 아니라 본문이다
NEAR = 18  # 이만큼(pt) 안에 있는 선·도형은 한 그림으로 본다 (막대 사이의 틈)
_FOOTNOTE = re.compile(r"^(?:\d{1,3}\)|\*{1,3}\s|\d{1,3}\s+\D)")


@dataclass(slots=True)
class _Line:
    text: str  # 끝의 빈칸을 그대로 둔다 — 낱말 가운데서 줄이 바뀌었는지 알려 준다
    box: Box
    size: float
    bold: bool
    gap: bool = False  # 사이가 크게 벌어져 있다 (목차의 쪽번호)

    @property
    def middle(self) -> float:
        return (self.box[1] + self.box[3]) / 2


@dataclass(slots=True)
class _Page:
    number: int
    width: float
    height: float
    lines: list[_Line] = field(default_factory=list)
    tables: list[tuple[Box, RawTable]] = field(default_factory=list)
    figures: list[tuple[Box, RawFigure]] = field(default_factory=list)
    notes: list[_Line] = field(default_factory=list)


def _inside(box: Box, x: float, y: float, slack: float = 1.0) -> bool:
    return box[0] - slack <= x <= box[2] + slack and box[1] - slack <= y <= box[3] + slack


def _area(box: Box) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _union(a: Box, b: Box) -> Box:
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _touch(a: Box, b: Box, slack: float = 1.5) -> bool:
    return (
        a[0] <= b[2] + slack
        and b[0] <= a[2] + slack
        and a[1] <= b[3] + slack
        and b[1] <= a[3] + slack
    )


def _clusters(boxes: list[Box]) -> list[Box]:
    """가까이 있는 선·도형을 한 덩어리로."""
    out = boxes
    while True:
        merged: list[Box] = []
        for box in out:
            rest = []
            for other in merged:
                if _touch(box, other, NEAR):
                    box = _union(box, other)
                else:
                    rest.append(other)
            merged = [*rest, box]
        if len(merged) == len(out):
            return merged
        out = merged


# ── 줄 ─────────────────────────────────────────────────────
def _spans(raw: dict[str, Any]) -> list[_Line]:
    """글자 정보 → 줄 조각. 위첨자(각주 번호)와 돌려 쓴 글은 뺀다."""
    out = []
    for block in raw["blocks"]:
        for line in block.get("lines", ()):
            if abs(line["dir"][0]) < 0.99:
                continue
            kept, sizes, bold, chars = [], Counter(), 0, 0
            box: Box | None = None
            for span in line["spans"]:
                text = "".join(c["c"] for c in span["chars"]) if "chars" in span else span["text"]
                mark = text.strip()
                if span["flags"] & 1 and re.fullmatch(r"[\d)*,]{1,6}", mark):
                    continue
                kept.append(text.replace("\xa0", " "))  # 줄 바꿈 없는 빈칸도 빈칸이다
                n = sum(not c.isspace() for c in text)
                sizes[round(span["size"], 1)] += n
                chars += n
                bold += n if span["flags"] & 16 or "bold" in span["font"].lower() else 0
                if n:
                    box = tuple(span["bbox"]) if box is None else _union(box, tuple(span["bbox"]))
            if box is not None and chars:
                size = sizes.most_common(1)[0][0]
                out.append(_Line("".join(kept), box, size, bold == chars))
    return out


def _rows(pieces: list[_Line]) -> list[_Line]:
    """같은 높이의 조각을 한 줄로 잇는다."""
    out: list[_Line] = []
    for piece in sorted(pieces, key=lambda p: (p.middle, p.box[0])):
        last = out[-1] if out else None
        if last is not None and abs(last.middle - piece.middle) < 0.4 * min(last.size, piece.size):
            left, right = (last, piece) if last.box[0] <= piece.box[0] else (piece, last)
            space = right.box[0] - left.box[2]
            glue = "" if space < 0.15 * left.size or left.text.endswith(" ") else " "
            wide = left.gap or right.gap or space > 3 * left.size
            big = left if len(left.text) >= len(right.text) else right
            out[-1] = _Line(
                left.text + glue + right.text,
                _union(left.box, right.box),
                big.size,
                left.bold and right.bold,
                wide,
            )
        else:
            out.append(piece)
    return out


def _columns(pieces: list[_Line], width: float) -> list[list[_Line]]:
    """두 단으로 짠 쪽이면 왼쪽·오른쪽으로 나눈다."""
    middle = width / 2
    left = [p for p in pieces if p.box[2] <= middle + 4]
    right = [p for p in pieces if p.box[0] >= middle - 4]
    across = len(pieces) - len(left) - len(right)
    if min(len(left), len(right)) < 10 or across > 0.15 * len(pieces):
        return [pieces]
    # 양쪽에 걸친 줄(제목)은 그보다 아래의 단보다 먼저 읽는다
    top = [p for p in pieces if p not in left and p not in right]
    return [top, left, right]


# ── 표 ─────────────────────────────────────────────────────
def _marks(values: list[float]) -> list[float]:
    out: list[float] = []
    for value in sorted(values):
        if not out or value - out[-1] > 2.5:
            out.append(value)
    return out


def _slot(marks: list[float], value: float) -> int:
    return min(range(len(marks)), key=lambda n: abs(marks[n] - value))


def _grid(cells: list[Box]) -> list[tuple[int, int, int, int, Box]]:
    """칸 상자 → (행, 열, 행 병합, 열 병합, 상자)."""
    xs = _marks([v for c in cells for v in (c[0], c[2])])
    ys = _marks([v for c in cells for v in (c[1], c[3])])
    out = []
    for cell in cells:
        row, col = _slot(ys, cell[1]), _slot(xs, cell[0])
        rows, cols = _slot(ys, cell[3]) - row, _slot(xs, cell[2]) - col
        if rows > 0 and cols > 0:
            out.append((row, col, rows, cols, cell))
    return out


# ── 문서 ───────────────────────────────────────────────────
class _Reader:
    def __init__(self, doc: Any, ctx: Context):
        self.doc, self.ctx = doc, ctx
        self.raw = RawSource(page_count=doc.page_count)
        # 쪽마다 실제로 놓인 그림. 쪽의 자원 목록(`get_images`)은 여러 쪽이 하나를 함께 쓰기도 해서
        # 그것으로 세면 한 번 나온 그림도 되풀이된 것으로 보인다
        self.images = []
        for page in doc:
            self.images.append(page.get_image_info(xrefs=True))
            _forget()
        self.placed = Counter(_spot(i) for found in self.images for i in found)
        self.pages: list[_Page] = []
        self.flowing = False  # 줄 끝의 빈칸을 남기는 PDF 인가

    def read(self) -> RawSource:
        for page in self.doc:
            if self.ctx.truncated:
                break
            self.pages.append(self._page(page))
            _forget()
        if self.ctx.truncated:
            self.raw.truncated = True
        self._running()
        body = Counter[float]()
        for page in self.pages:
            for line in page.lines:
                body[round(line.size * 2) / 2] += len(line.text)
        self.body = body.most_common(1)[0][0] if body else 10.0
        self._footnotes()
        self._flow()
        marks = self._bookmarks()
        for page in self.pages:
            self._emit(page, marks)
        self._join_tables()
        return self.raw

    # ── 쪽 하나 ────────────────────────────────────────────
    def _page(self, page: Any) -> _Page:
        import pymupdf

        out = _Page(page.number + 1, page.rect.width, page.rect.height)
        images = self.images[page.number]
        total = out.width * out.height
        share = max((_area(i["bbox"]) / total for i in images), default=0.0)
        drawings = page.get_cdrawings()
        flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
        raw = page.get_text("dict", flags=flags)
        plain = "".join(
            s["text"] for b in raw["blocks"] for x in b.get("lines", ()) for s in x["spans"]
        )
        legible, broken = scan_check.count_text(plain)
        self.raw.pages.append(PageStat(legible, broken, min(1.0, share)))
        self.ctx.take(plain)
        pieces = _spans(raw)

        found = self._tables(page, drawings)
        if found:
            chars = page.get_text("rawdict", flags=flags)
            pieces = self._fill(out, found, chars)
        taken = [box for box, _ in out.tables]
        pieces = self._pictures(out, images, pieces, taken)
        pieces = self._drawings(out, drawings, pieces, taken)
        for column in _columns(pieces, out.width):
            out.lines.extend(_rows(column))
        return out

    def _tables(self, page: Any, drawings: list[Any]) -> list[list[Box]]:
        """표의 칸 상자들. 선이 몇 개 없는 쪽은 찾지 않는다."""
        if len(drawings) < 2 and not any(len(d["items"]) >= 4 for d in drawings):
            return []
        if time.monotonic() > self.ctx.table_deadline:
            self.raw.tables_skipped.append(page.number + 1)
            return []
        return [
            [tuple(c) for c in table.cells if c is not None] for table in _find_tables(page).tables
        ]

    def _fill(self, out: _Page, found: list[list[Box]], raw: dict[str, Any]) -> list[_Line]:
        """글자를 칸에 나눠 담고, 표 밖의 줄을 돌려준다."""
        grids = []
        for cells in found:
            grid = _grid(cells)
            if grid:
                box = grid[0][4]
                for *_, cell in grid:
                    box = _union(box, cell)
                grids.append((box, grid, [[] for _ in grid]))
        outside: list[_Line] = []
        for block in raw["blocks"]:
            for line in block.get("lines", ()):
                parts: dict[tuple[int, int], dict[str, Any]] = {}
                for span in line["spans"]:
                    for char in span["chars"]:
                        x = (char["bbox"][0] + char["bbox"][2]) / 2
                        y = (char["bbox"][1] + char["bbox"][3]) / 2
                        where = _where(grids, x, y)
                        part = parts.setdefault(where, {"dir": line["dir"], "spans": []})
                        if not part["spans"] or part["spans"][-1]["from"] is not span:
                            part["spans"].append({**span, "chars": [], "bbox": None, "from": span})
                        own = part["spans"][-1]
                        own["chars"].append(char)
                        if not char["c"].isspace():
                            box = tuple(char["bbox"])
                            own["bbox"] = box if own["bbox"] is None else _union(own["bbox"], box)
                for (t, c), part in parts.items():
                    part["spans"] = [s for s in part["spans"] if s["bbox"] is not None]
                    pieces = _spans({"blocks": [{"lines": [part]}]})
                    (outside if t < 0 else grids[t][2][c]).extend(pieces)
        for box, grid, texts in grids:
            filled = sum(bool(t) for t in texts)
            if not filled or (len(grid) > 3 and filled < 0.3 * len(grid)):
                outside.extend(p for t in texts for p in t)  # 눈금선 — 표가 아니다
                continue
            table = RawTable(key=self.ctx.key(), page=out.number, page_end=out.number)
            for (row, col, rows, cols, cell), pieces in zip(grid, texts, strict=True):
                if not self.ctx.cell():
                    break
                items: list[RawItem] = list(self._paras(_rows(pieces), cell, out.number))
                table.cells.append(RawCell(row, col, rows, cols, items))
            out.tables.append((box, table))
        return outside

    def _pictures(
        self, out: _Page, images: list[Any], pieces: list[_Line], tables: list[Box]
    ) -> list[_Line]:
        """들어 있는 그림. 쪽을 덮는 바탕, 되풀이되는 상표, 아주 작은 것은 뺀다."""
        total, usable = out.width * out.height, []
        for info in images:
            box = tuple(info["bbox"])
            wide, high = box[2] - box[0], box[3] - box[1]
            often = self.placed[_spot(info)] >= max(3, 0.3 * self.doc.page_count)
            if _area(box) / total >= 0.85 or min(wide, high) < 14 or (info["xref"] and often):
                continue
            usable.append((box, info["xref"]))
        groups: list[tuple[Box, list[int]]] = []
        for box, xref in usable:  # 조각조각 나뉘어 저장된 그림을 하나로
            joined, refs = box, [xref]
            rest = []
            for other, others in groups:
                if _touch(joined, other):
                    joined, refs = _union(joined, other), [*others, *refs]
                else:
                    rest.append((other, others))
            groups = [*rest, (joined, refs)]
        for box, refs in groups:
            over = [p for p in pieces if _inside(box, (p.box[0] + p.box[2]) / 2, p.middle)]
            if sum(len(p.text) for p in over) > MAX_LABELS:
                over = []  # 글 뒤에 깐 바탕 그림이다 — 글은 본문이다
            alone = len(refs) == 1 and refs[0] and not over
            name = f"xref:{refs[0]}" if alone else _clip_name(out.number, box)
            figure = RawFigure(self.ctx.key(), image=name, page=out.number, drawn=not alone)
            pieces = [p for p in pieces if p not in over]
            home = next((n for n, t in enumerate(tables) if _inside(t, *_center(box), 0)), None)
            if home is None:
                out.figures.append((box, figure))
            else:
                self._into_table(out.tables[home][1], figure)
        return pieces

    @staticmethod
    def _into_table(table: RawTable, figure: RawFigure) -> None:
        if table.cells:  # 어느 칸인지는 중요하지 않다 — 표 뒤에 그림으로 나간다
            table.cells[-1].items.append(figure)

    def _drawings(
        self, out: _Page, drawings: list[Any], pieces: list[_Line], tables: list[Box]
    ) -> list[_Line]:
        """선과 도형으로 그린 그림(그래프·흐름도) — 그 자리를 화면 그대로 찍는다."""
        free = [
            d
            for d in drawings
            if not any(_inside(t, *_center(d["rect"]), 2) for t in tables)
            and not any(_inside(b, *_center(d["rect"]), 2) for b, _ in out.figures)
        ]
        if not free:
            return pieces
        labels = [
            (p, label.kind)
            for p in pieces
            if (label := text_rules.caption(text_rules.one_line(p.text))) is not None
        ]
        total = out.width * out.height
        for box in _clusters([tuple(d["rect"]) for d in free]):
            wide, high = box[2] - box[0], box[3] - box[1]
            count = sum(_inside(box, *_center(d["rect"]), 2) for d in free)
            if min(wide, high) < 30 or not 0.01 <= _area(box) / total <= 0.7:
                continue
            captioned = any(
                kind == "figure" and (0 <= p.box[1] - box[3] < 40 or 0 <= box[1] - p.box[3] < 40)
                for p, kind in labels
            )
            if not captioned and count < 8:
                continue
            over = [
                p
                for p in pieces
                if _inside(box, (p.box[0] + p.box[2]) / 2, p.middle)
                and not any(p is q for q, _ in labels)
            ]
            if sum(len(p.text) for p in over) > MAX_LABELS:
                continue  # 글을 두른 테두리다
            if captioned:  # 그림 제목이 없으면 그림인지 확실하지 않다 — 글을 본문에도 남긴다
                for p in over:
                    box = _union(box, p.box)
                pieces = [p for p in pieces if p not in over]
            figure = RawFigure(
                self.ctx.key(), image=_clip_name(out.number, box), page=out.number, drawn=True
            )
            out.figures.append((box, figure))
        return pieces

    # ── 쪽을 넘나드는 판정 ─────────────────────────────────
    def _running(self) -> None:
        """머리말·꼬리말·쪽번호를 떼어 낸다."""
        lines = []
        for page in self.pages:
            for n, line in enumerate(page.lines):
                top = line.middle < page.height * MARGIN
                if top or line.middle > page.height * (1 - MARGIN):
                    place = line.box[1] if top else page.height - line.box[3]
                    text = text_rules.one_line(line.text)
                    lines.append(
                        source_page.MarginLine(page.number, n, text, top, place, line.size)
                    )
        found = source_page.running(lines, len(self.pages))
        for page in self.pages:
            kept = []
            for n, line in enumerate(page.lines):
                kind = found.get((page.number, n))
                if kind is None:
                    kept.append(line)
                else:
                    self.raw.asides.append(RawAside(kind=kind, text=line.text, page=page.number))
            page.lines = kept

    def _footnotes(self) -> None:
        """쪽 아래의 작은 글 — 각주 번호로 시작하는 줄부터 끝까지."""
        for page in self.pages:
            low = max((box[3] for box, _ in (*page.tables, *page.figures)), default=0.0)
            start = len(page.lines)
            while start and self._is_note(page.lines[start - 1], page, low):
                start -= 1
            tail = page.lines[start:]
            first = next((n for n, x in enumerate(tail) if _FOOTNOTE.match(x.text.strip())), None)
            if first is not None:
                page.notes = tail[first:]
                page.lines = page.lines[: start + first]

    def _is_note(self, line: _Line, page: _Page, low: float) -> bool:
        return (
            line.size <= self.body - 0.9 and line.middle > page.height * 0.5 and line.box[1] >= low
        )

    def _flow(self) -> None:
        """이어지는 줄의 끝에 빈칸을 남기는 PDF 인지 — 남긴다면, 빈칸 없이 끝난 줄은 낱말
        가운데다."""
        spaced = total = 0
        for page in self.pages:
            for a, b in zip(page.lines, page.lines[1:], strict=False):
                if a.size == b.size and a.box[2] > page.width * 0.75:
                    total += 1
                    spaced += a.text.endswith(" ") or b.text.startswith(" ")
        self.flowing = total >= 3 and spaced >= 0.2 * total

    def _bookmarks(self) -> dict[tuple[int, str], int]:
        out = {}
        for level, title, page, *_ in self.doc.get_toc(simple=True)[:2000]:
            out[(page, text_rules.squeeze(str(title)))] = int(level)
        return out

    # ── 문단 ───────────────────────────────────────────────
    def _paras(self, lines: list[_Line], area: Box, page: int) -> list[RawPara]:
        """줄 → 문단. 줄 간격·들여쓰기·글자 크기·짧게 끝난 줄로 나눈다."""
        out: list[RawPara] = []
        if not lines:
            return out
        left = min(x.box[0] for x in lines)
        right = max(max(x.box[2] for x in lines), area[2] - 0.06 * (area[2] - area[0]))
        steps = Counter(
            round(b.middle - a.middle)
            for a, b in zip(lines, lines[1:], strict=False)
            if a.size == b.size and b.middle > a.middle
        )
        pitch = min((s for s, n in steps.items() if n >= max(steps.values()) * 0.5), default=0)
        group: list[_Line] = []
        for line in lines:
            if group and self._starts(group, line, left, right, pitch):
                out.append(self._para(group, page))
                group = []
            group.append(line)
        out.append(self._para(group, page))
        return out

    def _starts(
        self, group: list[_Line], line: _Line, left: float, right: float, pitch: float
    ) -> bool:
        """이 줄에서 새 문단이 시작되는가."""
        last, first = group[-1], group[0]
        size = line.size
        step = line.middle - last.middle
        text = text_rules.one_line(line.text)
        before = text_rules.one_line(last.text)
        if abs(size - last.size) > 0.6 or line.bold != last.bold or step < 0:
            return True
        if step > max(pitch * 1.35, size * 1.1) and (pitch or step > size * 2.4):
            return True
        if last.gap or line.gap or text_rules.toc_entry(before):
            return True
        if _ended(last, line, right):
            return True
        if text_rules.list_marker(text) or text_rules.caption(text):
            return True
        if text_rules.caption(text_rules.one_line(first.text)) and len(group) == 1:
            return True
        number = text_rules.numbering(text)
        if number is not None and number.family in ("part", "chapter", "section", "dotted"):
            return True
        inset = line.box[0] - last.box[0] > 0.7 * size and line.box[0] - left > 0.7 * size
        hanging = len(group) == 1 and text_rules.list_marker(before) is not None
        return inset and not hanging

    def _para(self, group: list[_Line], page: int) -> RawPara:
        text = ""
        for line in group:
            text = self._glue(text, line.text) if text else line.text.lstrip()
        sizes = Counter[float]()
        for line in group:
            sizes[line.size] += len(line.text)
        return RawPara(
            text=text,
            page=page,
            page_end=page,
            size=sizes.most_common(1)[0][0],
            bold=all(x.bold for x in group),
        )

    def _glue(self, a: str, b: str) -> str:
        if a.endswith(" ") or b.startswith(" "):
            return f"{a.rstrip()} {b.lstrip()}"
        hangul = "가" <= a[-1:] <= "힣" and "가" <= b[:1] <= "힣"
        return a + b if self.flowing and hangul else f"{a} {b}"

    # ── 내보내기 ───────────────────────────────────────────
    def _emit(self, page: _Page, marks: dict[tuple[int, str], int]) -> None:
        """줄과 표·그림을 위에서 아래로 늘어놓는다."""
        area = (0.0, 0.0, 0.0, 0.0)
        if page.lines:
            area = page.lines[0].box
            for line in page.lines:
                area = _union(area, line.box)
        objects = sorted((*page.tables, *page.figures), key=lambda x: (x[0][1], x[0][0]))
        items: list[RawItem] = []
        pending: list[_Line] = []

        def flush() -> None:
            items.extend(self._paras(pending, area, page.number))
            pending.clear()

        for line in page.lines:
            while objects and objects[0][0][1] < line.middle and _above(objects[0][0], line):
                flush()
                items.append(objects.pop(0)[1])
            pending.append(line)
        flush()
        items.extend(item for _, item in objects)
        for item in items:
            if isinstance(item, RawPara):
                level = marks.get((page.number, text_rules.squeeze(item.text)))
                if level is not None:
                    item.level, item.basis = level, "bookmark"
        self._continue(items, page, area)
        self.raw.items.extend(items)
        for note in self._paras(page.notes, area, page.number):
            self.raw.asides.append(RawAside(kind="footnote", text=note.text, page=page.number))

    def _continue(self, items: list[RawItem], page: _Page, area: Box) -> None:
        """쪽을 넘어 이어지는 문단을 잇는다."""
        last = self.raw.items[-1] if self.raw.items else None
        first = items[0] if items else None
        if not (isinstance(last, RawPara) and isinstance(first, RawPara) and page.lines):
            return
        line = text_rules.one_line(first.text)
        ended = (
            text_rules.is_sentence(text_rules.one_line(last.text))
            or last.text.rstrip()[-1:] in ".。:;"
        )
        if (
            last.page_end == page.number - 1
            and self._full(page)
            and not ended
            and abs((last.size or 0) - (first.size or 0)) <= 0.6
            and last.bold == first.bold
            and first.level is None
            and text_rules.list_marker(line) is None
            and text_rules.numbering(line) is None
            and text_rules.caption(line) is None
            and text_rules.caption(text_rules.one_line(last.text)) is None
            and text_rules.toc_entry(line) is None
            and text_rules.toc_entry(text_rules.one_line(last.text)) is None
        ):
            last.text = self._glue(last.text, first.text)
            last.page_end = first.page_end
            items.pop(0)

    def _full(self, after: _Page) -> bool:
        """바로 앞쪽의 마지막 줄이 이 쪽의 첫 줄로 이어지는가 (끝까지 찼는가)."""
        page = self.pages[after.number - 2]
        if not page.lines:
            return False
        right = max(x.box[2] for x in page.lines)
        return not _ended(page.lines[-1], after.lines[0], right)

    def _join_tables(self) -> None:
        """쪽을 넘어 이어지는 표를 하나로 — 열이 같고 사이에 아무것도 없을 때. 되풀이된 머리
        행은 뺀다."""
        out: list[RawItem] = []
        for item in self.raw.items:
            last = out[-1] if out else None
            if (
                isinstance(item, RawTable)
                and isinstance(last, RawTable)
                and last.page_end is not None
                and item.page == last.page_end + 1
                and len(last.cells) > 1
                and _shape(last) == _shape(item)
            ):
                head = _row(last, 0)
                skip = 1 if head == _row(item, 0) and any(head) else 0
                down = max(c.row + c.row_span for c in last.cells) - skip
                for cell in item.cells:
                    if cell.row >= skip:
                        cell.row += down
                        last.cells.append(cell)
                last.page_end = item.page_end
                continue
            out.append(item)
        self.raw.items = out

    # ── 그림 꺼내기 ────────────────────────────────────────
    def image(self, name: str) -> Any:
        """그림 하나 → 픽셀(PIL). `xref:` 는 들어 있는 그림, `clip:` 은 그 자리를 찍은 것."""
        _forget()
        import pymupdf
        from PIL import Image

        kind, _, rest = name.partition(":")
        try:
            if kind == "clip":
                page, *box = rest.split(",")
                rect = pymupdf.Rect(*map(float, box))
                pix = self.doc[int(page) - 1].get_pixmap(clip=rect, dpi=CLIP_DPI, alpha=False)
                return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            found = self.doc.extract_image(int(rest))
            if not found or found["width"] * found["height"] > Image.MAX_IMAGE_PIXELS:
                raise Lost("too_large" if found else "damaged")
            pix = pymupdf.Pixmap(self.doc, int(rest))
            if pix.colorspace is None or pix.colorspace.n != 3:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            if found.get("smask"):
                mask = pymupdf.Pixmap(self.doc, found["smask"])
                if (mask.width, mask.height) == (pix.width, pix.height):
                    pix = pymupdf.Pixmap(pymupdf.Pixmap(pix, 0) if pix.alpha else pix, mask)
            mode = "RGBA" if pix.alpha else "RGB"
            image = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
            image.format = "JPEG" if found["ext"] in ("jpeg", "jpg", "jpx") else "PNG"
            return image
        except (RuntimeError, ValueError) as exc:
            raise Lost("damaged") from exc


def _spot(info: dict[str, Any]) -> tuple[int, ...]:
    """같은 그림이 같은 자리에 — 쪽마다 되풀이되는 상표를 가린다."""
    return info["xref"], *(round(v / 4) for v in info["bbox"])


def _forget() -> None:
    """MuPDF 가 다시 쓰려고 쥐고 있는 글꼴·그림을 놓는다 — 그림 많은 파일에서 메모리가 쌓인다."""
    import pymupdf

    pymupdf.TOOLS.store_shrink(100)


def _find_tables(page: Any) -> Any:
    """선으로 찾는 표만. 곁들이 패키지(`pymupdf-layout`)가 깔려 있으면 PyMuPDF 가 배치 모델을 몰래
    부르므로 끈다 — 깔린 것에 따라 결과가 달라지지 않게 하고 메모리도 아낀다."""
    from pymupdf import table

    known = inspect.signature(table.find_tables).parameters
    return page.find_tables(**({"use_layout": False} if "use_layout" in known else {}))


def _ended(last: _Line, line: _Line, right: float) -> bool:
    """줄이 짧게 끝났는가 — 다음 줄의 첫 낱말이 들어갈 자리가 남아 있었다면 문단이 끝난 것이다."""
    text = line.text.strip()
    word = len(text.split(" ", 1)[0]) / max(len(text), 1) * (line.box[2] - line.box[0])
    return right - last.box[2] > word + line.size


def _above(box: Box, line: _Line) -> bool:
    """이 표·그림이 줄보다 먼저 오는가 — 가운데가 줄보다 위에 있거나 줄이 그 아래에 있다."""
    return (box[1] + box[3]) / 2 < line.middle


def _shape(table: RawTable) -> int:
    return max((c.col + c.col_span for c in table.cells), default=0)


def _row(table: RawTable, row: int) -> list[str]:
    cells = sorted((c for c in table.cells if c.row == row), key=lambda c: c.col)
    return [
        " ".join(text_rules.one_line(i.text) for i in c.items if isinstance(i, RawPara))
        for c in cells
    ]


def _center(box: Any) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _clip_name(page: int, box: Box) -> str:
    return f"clip:{page}," + ",".join(f"{v:.1f}" for v in box)


def _where(grids: list[Any], x: float, y: float) -> tuple[int, int]:
    """글자가 든 (표, 칸). 표 밖이면 (-1, 0)."""
    for t, (box, grid, _) in enumerate(grids):
        if _inside(box, x, y):
            for c, (*_, cell) in enumerate(grid):
                if cell[0] <= x < cell[2] and cell[1] <= y < cell[3]:
                    return t, c
            near = min(
                range(len(grid)),
                key=lambda c: abs(_center(grid[c][4])[0] - x) + abs(_center(grid[c][4])[1] - y),
            )
            return t, near
    return -1, 0


def read(data: bytes, ctx: Context) -> Opened:
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except (RuntimeError, ValueError):
        raise Rejected("damaged") from None
    if doc.needs_pass:
        raise Rejected("encrypted")
    if doc.page_count == 0:
        raise Rejected("damaged")
    if doc.page_count > ctx.max_pages:
        raise Rejected("too_many_pages")
    reader = _Reader(doc, ctx)
    return Opened(reader.read(), reader.image)
