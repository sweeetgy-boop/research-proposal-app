"""글자가 든 PDF → 중간 모양 (ADR 0135). 격리 자식 안에서만 돈다(`_source_worker`). PyMuPDF 만 쓴다.

PDF 에는 문단도 표도 없다 — 글자의 자리와 선뿐이다. 줄을 모아 문단을 만들고, 선으로 둘러싸인 칸을
표로, 그림과 선 뭉치를 그림으로 읽는다. 쪽은 정확하다. 머리말·꼬리말·쪽번호·각주는 자리로 가린다.
세워 쓴 글(옆으로 눕혀 넣은 표)은 그 방향으로 읽고, 비스듬한 글·보이지 않는 글·글자를 그림 조각으로
바꾼 자리는 읽지 않고 알린다. 자리 계산은 `_source_pdf`. 자바스크립트·첨부·링크는 건드리지 않는다.
"""

from __future__ import annotations

import inspect
import io
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from rra.adapters.parsing import _source_pdf as geo
from rra.adapters.parsing._source_common import Context, Lost, Opened, Rejected
from rra.adapters.parsing._source_pdf import Box, Line, Page, Placed, center, inside, union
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
from rra.domain.rules import scan_check, source_lines, source_page, source_script
from rra.domain.rules import source_text as text_rules

MARGIN = 0.12  # 머리말·꼬리말을 찾는 위아래 띠
CLIP_DPI = 200
MAX_LABELS = 600  # 그림 위의 글이 이보다 많으면 그림 속 글이 아니라 본문이다
BACKDROP = 0.85  # 쪽을 이만큼 덮는 그림은 바탕이다
MIN_SIDE = 14  # 이보다 작은 그림은 글머리·장식
MANY_SMALL = 8  # 작은 그림이 이만큼 모이면 하나하나가 그림이 아니라 조각이다
SPECK = 4  # 이보다 작은 것은 점·선이다
CELL_PADDING = 12  # 칸의 양쪽 여백을 더한 것
MIN_GROUP = 60
LOW = 60  # 글 두세 줄의 높이
OUTLINE = 12  # 한 길로 이은 윤곽선은 이만큼(pt)씩 묶어 글자 하나로 센다
MAX_CLIP_PIXELS = 12_000_000
_FOOTNOTE = re.compile(r"^(?:(\d{1,3})\)|\*{1,3}\s|(\d{1,3})\s+\D)")
_NUMBER = re.compile(r"\d")


@dataclass(slots=True)
class _Work:
    """쪽 하나를 읽는 동안의 것. 상자는 모두 그 쪽에서 글이 가장 많은 방향(turn)의 틀이다."""

    number: int
    wide: float  # 돌리기 전 쪽의 크기
    high: float
    turn: int = 0
    pieces: list[Line] = field(default_factory=list)
    tables: list[tuple[Box, int, RawTable]] = field(default_factory=list)
    placed: list[tuple[int, Placed]] = field(default_factory=list)  # (방향, 표)
    figures: list[Placed] = field(default_factory=list)
    tilted: list[Box] = field(default_factory=list)
    rules: list[Box] = field(default_factory=list)  # 짧은 가로줄
    labels: list[Line] = field(default_factory=list)  # 그림 제목

    def turned(self, box: Any) -> Box:
        return geo.turned(box, self.turn, self.wide, self.high)

    @property
    def area(self) -> float:
        return self.wide * self.high

    def drop(self, gone: list[Line]) -> None:
        ids = {id(p) for p in gone}
        self.pieces = [p for p in self.pieces if id(p) not in ids]


# ── 문서 ───────────────────────────────────────────────────
class _Reader:
    def __init__(self, doc: Any, ctx: Context):
        self.doc, self.ctx = doc, ctx
        self.raw = RawSource(page_count=doc.page_count)
        # 쪽마다 실제로 놓인 그림. 쪽의 자원 목록(`get_images`)은 여러 쪽이 하나를 함께 쓰기도 해서
        # 그것으로 세면 한 번 나온 그림도 되풀이된 것으로 보인다
        self.images: list[list[Any]] = []
        self.rotations: list[int] = []
        self.sizes: dict[int, int] = {}
        for page in doc:
            self.rotations.append(page.rotation % 360)
            page.set_rotation(0)  # 자리는 늘 돌리기 전 좌표로 — 방향은 글을 보고 정한다
            try:
                found = page.get_image_info(xrefs=True)
            except MemoryError:
                raise
            except Exception:  # noqa: BLE001
                found = []
                self.raw.note("damaged_part", page.number + 1)
            self.images.append(found)
            self.sizes.update({i["xref"]: i["width"] * i["height"] for i in found})
            _forget()
        self.placed = Counter(_spot(i) for found in self.images for i in found)
        self.pages: list[Page] = []  # 읽는 차례대로 (한 쪽이 방향별로 둘일 수 있다)
        self.spots: dict[int, tuple[Page, Placed]] = {}
        self.flowing = False  # 줄 끝의 빈칸을 남기는 PDF 인가

    def read(self) -> RawSource:
        for page in self.doc:
            if self.ctx.truncated:
                break
            try:
                self.pages.extend(self._page(page))
            except MemoryError:
                raise
            except Exception:  # noqa: BLE001 — 그 쪽만 잃고 알린다
                self.raw.note("damaged_part", page.number + 1)
                self.raw.pages.extend([PageStat(0)] * (page.number + 1 - len(self.raw.pages)))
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
        self._edges()
        self._flow()
        marks = self._bookmarks()
        self.last: tuple[Page, int, list[Line]] | None = None  # 바로 앞에 읽은 줄들
        for page in self.pages:
            self._emit(page, marks)
        self._join_tables()
        self._parted()
        return self.raw

    def _parted(self) -> None:
        """잇지 않은 두 문단에 수 하나가 갈라져 있는 듯하면 알린다."""
        last: RawPara | None = None
        for item in self.raw.items:
            if isinstance(item, RawPara):
                if last is not None and source_lines.splits_number(last.text, item.text):
                    self.raw.note("split_number", item.page)  # 짧은 줄이거나 사이에 표가 있다
                last = item

    def _album(self, work: _Work, images: list[Any]) -> bool:
        """떨어져 놓인 사진 여러 장과 그 아래의 짧은 설명 — 글이 적어도 스캔본이 아니다."""
        boxes = [work.turned(i["bbox"]) for i in images if not self._often(i)]
        groups = [box for box, _ in geo.gather([b for b in boxes if _side(b) >= LOW], 4)]
        if len(groups) < 2:
            return False
        deep = self._size(work)[1]
        named = [
            p
            for p in work.pieces
            if deep * MARGIN <= p.middle <= deep * (1 - MARGIN)
            and any(0 <= p.place[1] - b[3] < 25 and _over(p.place, b) for b in groups)
        ]
        return bool(named)

    # ── 쪽 하나 ────────────────────────────────────────────
    def _page(self, page: Any) -> list[Page]:
        import pymupdf

        work = _Work(page.number + 1, page.rect.width, page.rect.height)
        images = self.images[page.number]
        drawings = page.get_cdrawings()
        flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
        raw = page.get_text("dict", flags=flags)
        stat = self._measure(work, raw, self.rotations[page.number])
        twice = geo.overprinted(raw)
        if found := self._tables(page, drawings):
            chars = page.get_text("rawdict", flags=flags)
            if twice:
                geo.drop_overprint(chars)
            self._fill(work, found, chars)
        else:
            if twice or _mixed(raw):  # 첨자·겹친 글은 글자마다의 자리가 있어야 가린다
                raw = page.get_text("rawdict", flags=flags)
            if twice:
                geo.drop_overprint(raw)
            work.pieces = self._lines(work, raw)
        work.labels = [p for p in work.pieces if _is_figure_title(p)]
        stat.captioned = bool(work.labels) or self._album(work, images)
        small = self._pictures(work, images)
        if not work.labels:  # 여러 줄이 한 장인 조각 — 제목 없는 낮은 그림이 많은 쪽
            small = [i["bbox"] for i in images if _side(i["bbox"]) < LOW and not self._often(i)]
        work.rules = [r for r in (work.turned(d["rect"]) for d in drawings) if _is_rule(r, work)]
        glyphs = self._drawings(work, drawings)
        self._side_labels(work)
        shown = [b.box for b in work.figures] + [box for box, *_ in work.tables]
        known = [box for box in shown if any(_by(p, box) for p in work.labels)]
        known += [box for box, *_ in work.tables]
        left = [
            [b for b in map(work.turned, boxes) if not any(inside(s, *center(b)) for s in known)]
            for boxes in (small, glyphs)
        ]
        stat.unread = scan_check.unread_chars(*left, *self._size(work))
        slanted = [b for b in work.tilted if not any(inside(s, *center(b), 6) for s in shown)]
        if slanted:
            self.raw.note("tilted_text", work.number)
        self.raw.pages.append(stat)
        return self._views(work)

    @staticmethod
    def _size(work: _Work) -> tuple[float, float]:
        side = work.turn in (90, 270)
        return (work.high, work.wide) if side else (work.wide, work.high)

    def _measure(self, work: _Work, raw: dict[str, Any], rotation: int) -> PageStat:
        """글의 양과 그림이 덮은 자리, 이 쪽에서 글이 가장 많은 방향."""
        shown: list[str] = []
        body: list[str] = []
        turns: Counter[int] = Counter()
        hidden = 0
        for block in raw["blocks"]:
            for line in block.get("lines", ()):
                turn = geo.direction(line["dir"])
                texts = [s["text"] for s in line["spans"] if not _invisible(s)]
                hidden += sum(len(s["text"].strip()) for s in line["spans"] if _invisible(s))
                shown.extend(texts)
                own = geo.turned(line["bbox"], turn or 0, work.wide, work.high)
                deep = work.wide if turn in (90, 270) else work.high
                if deep * MARGIN <= center(own)[1] <= deep * (1 - MARGIN):
                    body.extend(texts)
                    if turn is not None:
                        turns[turn] += sum(len(t.strip()) for t in texts)
        if hidden:
            self.raw.note("hidden_text", work.number)
        most = max(turns.values(), default=0)
        work.turn = next((t for t in (0, 90, 270, 180) if most and turns[t] == most), rotation)
        plain = "".join(shown)
        self.ctx.take(plain)
        legible, broken = scan_check.count_text(plain)
        pictures = [
            i["bbox"]
            for i in self.images[work.number - 1]
            if not self._often(i) or geo.area(i["bbox"]) > 0.3 * work.area
        ]
        return PageStat(
            legible,
            broken,
            scan_check.covered(pictures, work.wide, work.high),
            scan_check.count_text("".join(body))[0],
        )

    def _often(self, info: dict[str, Any]) -> bool:
        """쪽마다 같은 자리에 되풀이되는 상표."""
        often = self.placed[_spot(info)] >= max(3, 0.3 * self.doc.page_count)
        return bool(info["xref"]) and often

    def _lines(self, work: _Work, raw: dict[str, Any]) -> list[Line]:
        out = []
        for block in raw["blocks"]:
            for line in block.get("lines", ()):
                piece = self._line(work, line)
                if piece is not None:
                    out.append(piece)
        return out

    def _line(self, work: _Work, line: dict[str, Any]) -> Line | None:
        spans = [s for s in line["spans"] if not _invisible(s)]
        if not any(_text_of(s).strip() for s in spans):
            return None
        turn = geo.direction(line["dir"])
        if turn is None:
            work.tilted.append(work.turned(line["bbox"]))
            return None
        piece = geo.read_line({**line, "spans": spans}, turn, work.wide, work.high)
        if piece is not None:
            raw = geo.unturned(piece.box, turn, work.wide, work.high)
            piece.place = work.turned(raw)
        return piece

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

    def _fill(self, work: _Work, found: list[list[Box]], raw: dict[str, Any]) -> None:
        """글자를 칸에 나눠 담고, 표 밖의 줄을 남긴다."""
        grids = []
        for cells in found:
            grid = [(cell, []) for cell in cells if geo.area(cell)]
            if grid:
                box = grid[0][0]
                for cell, _ in grid:
                    box = union(box, cell)
                grids.append((box, grid))
        for block in raw["blocks"]:
            for line in block.get("lines", ()):
                parts, over = _split(line, grids)
                if over:
                    self.raw.note("cell_overflow", work.number, over)
                for (t, c), part in parts.items():
                    piece = self._line(work, part)
                    if piece is not None:
                        (work.pieces if t < 0 else grids[t][1][c][1]).append(piece)
        for box, cells in grids:
            filled = sum(bool(t) for _, t in cells)
            if not filled or (len(cells) > 3 and filled < 0.3 * len(cells)):
                work.pieces.extend(p for _, t in cells for p in t)  # 눈금선 — 표가 아니다
                continue
            self._table(work, box, cells)

    def _table(self, work: _Work, box: Box, cells: list[tuple[Box, list[Line]]]) -> None:
        turns: Counter[int] = Counter()
        for _, texts in cells:
            for piece in texts:
                turns[piece.turn] += len(piece.text.strip())
        turn = turns.most_common(1)[0][0]
        own = [geo.turned(cell, turn, work.wide, work.high) for cell, _ in cells]
        texts_of = {spot: texts for spot, (_, texts) in zip(own, cells, strict=True)}
        table = RawTable(key=self.ctx.key(), page=work.number, page_end=work.number)
        for row, col, rows, cols, cell in geo.grid(own):
            if not self.ctx.cell():
                break
            items: list[RawItem] = []
            by_turn: dict[int, list[Line]] = defaultdict(list)
            for piece in texts_of[cell]:
                by_turn[piece.turn].append(piece)
            for way in sorted(by_turn, key=lambda t: t != turn):
                area = cell if way == turn else (0.0, 0.0, 0.0, 0.0)
                lines = geo.rows(by_turn[way])
                found = self._paras(lines, area[2], area[2] - area[0], work, cell=way == turn)
                items.extend(p for p, _ in found)
            table.cells.append(RawCell(row, col, rows, cols, items))
        marks = tuple(geo.marks([v for c in own for v in (c[0], c[2])]))
        spot = Placed(geo.turned(box, turn, work.wide, work.high), table, marks=marks)
        work.tables.append((work.turned(box), turn, table))
        work.placed.append((turn, spot))

    # ── 그림 ───────────────────────────────────────────────
    def _pictures(self, work: _Work, images: list[Any]) -> list[Box]:
        """들어 있는 그림. 쪽을 덮는 바탕, 되풀이되는 상표, 아주 작은 것은 뺀다. 작은 조각이 많으면
        제목이 달린 덩어리만 그림으로 두고, 나머지 조각은 자리만 돌려준다(글자일 수 있다)."""
        usable: list[tuple[Box, Any]] = []
        small: list[tuple[Box, Any]] = []
        for info in images:
            box = work.turned(info["bbox"])
            side = min(box[2] - box[0], box[3] - box[1])
            if self._often(info) or geo.area(box) / work.area >= BACKDROP or side < 1:
                continue
            (small if side < scan_check.PIECE_SIDE else usable).append((box, info))
        if len(small) < MANY_SMALL:
            usable += [x for x in small if _side(x[0]) >= MIN_SIDE]
            if tiny := sum(SPECK <= _side(box) < MIN_SIDE for box, _ in small):
                self.raw.note("small_pictures", work.number, tiny)
            self._figures(work, usable, near=1.5)
            return [box for box, _ in small]
        self._figures(work, usable, near=1.5)
        loose = []
        for box, members in geo.clusters([box for box, _ in small], 6):
            titled = any(_by(p, box) for p in work.labels)
            if titled and _side(box) >= MIN_GROUP and geo.area(box) / work.area < BACKDROP:
                self._figure(work, box, [small[n][1] for n in members])
            else:
                loose.extend(small[n] for n in members)
        lost = sum(_side(box) >= MIN_SIDE for box, _ in loose)
        if lost:
            self.raw.note("small_pictures", work.number, lost)
        return [geo.unturned(b, work.turn, work.wide, work.high) for b, _ in loose]

    def _figures(self, work: _Work, usable: list[tuple[Box, Any]], near: float) -> None:
        """조각조각 나뉘어 저장된 그림을 하나로."""
        boxes = [box for box, _ in usable]
        for box, members in geo.gather(boxes, near):
            if geo.area(box) / work.area < BACKDROP:
                self._figure(work, box, [usable[n][1] for n in members])

    def _figure(self, work: _Work, box: Box, infos: list[Any]) -> None:
        over = [p for p in work.pieces if inside(box, *center(p.place))]
        if sum(len(p.text) for p in over) > MAX_LABELS:
            over = []  # 글 뒤에 깐 바탕 그림이다 — 글은 본문이다
        info = infos[0]
        alone = len(infos) == 1 and info["xref"] and not over
        plain = alone and geo.upright(info["transform"], work.turn)
        name = f"xref:{info['xref']}" if plain else _clip_name(work, box)
        figure = RawFigure(self.ctx.key(), image=name, page=work.number, drawn=not alone)
        work.drop(over)
        home = next((t for b, _, t in work.tables if inside(b, *center(box), 0)), None)
        if home is None:
            work.figures.append(Placed(box, figure))
        elif home.cells:  # 어느 칸인지는 중요하지 않다 — 표 뒤에 그림으로 나간다
            home.cells[-1].items.append(figure)

    def _drawings(self, work: _Work, drawings: list[Any]) -> list[Box]:
        """선과 도형으로 그린 그림(그래프·흐름도) — 그 자리를 화면 그대로 찍는다. 글자를 윤곽선으로
        바꾼 토막의 자리를 돌려준다."""
        glyphs = _letters([g for d in drawings for g in _outlines(d)])
        taken = [b for b, *_ in work.tables] + [f.box for f in work.figures]
        free = []
        for d in drawings:
            box = work.turned(d["rect"])
            if not any(inside(t, *center(box), 2) for t in taken):
                free.append((box, "f" in d["type"]))
        for box, members in geo.clusters([box for box, _ in free]):
            if _side(box) < 30 or not 0.01 <= geo.area(box) / work.area <= 0.7:
                continue
            titled = any(_by(p, box) for p in work.labels)
            over = [
                p
                for p in work.pieces
                if inside(box, *center(p.place)) and not any(p is q for q in work.labels)
            ]
            letters = sum(len(p.text.strip()) for p in over)
            if letters > MAX_LABELS:
                continue  # 글을 두른 테두리다
            if not titled:
                shapes = sum(free[n][1] for n in members)
                if len(members) < 8 and not (shapes >= 3 and letters <= 30):
                    continue
            else:  # 그림 제목이 없으면 그림인지 확실하지 않다 — 글을 본문에도 남긴다
                for p in over:
                    box = union(box, p.place)
                work.drop(over)
            figure = RawFigure(
                self.ctx.key(), image=_clip_name(work, box), page=work.number, drawn=True
            )
            work.figures.append(Placed(box, figure))
        return glyphs

    def _side_labels(self, work: _Work) -> None:
        """그림 옆에 세워 쓴 짧은 글(축 이름)은 그림의 일부다."""
        for piece in [p for p in work.pieces if p.turn != work.turn]:
            if len(piece.text.strip()) > 40:
                continue
            for figure in work.figures:
                if geo.touch(piece.place, figure.box, geo.NEAR):
                    figure.box = union(figure.box, piece.place)
                    figure.item.image = _clip_name(work, figure.box)  # type: ignore[union-attr]
                    work.drop([piece])
                    break

    # ── 방향 ───────────────────────────────────────────────
    def _views(self, work: _Work) -> list[Page]:
        """쪽 → 읽는 방향마다 하나. 글이 가장 많은 방향의 쪽에 그림이 함께 든다."""
        pieces: dict[int, list[Line]] = defaultdict(list)
        for piece in work.pieces:
            pieces[piece.turn].append(piece)
        objects: dict[int, list[Placed]] = defaultdict(list)
        objects[work.turn].extend(work.figures)
        for turn, table in work.placed:
            objects[turn].append(table)
        out = []
        for turn in sorted({*pieces, *objects}):
            side = turn in (90, 270)
            size = (work.high, work.wide) if side else (work.wide, work.high)
            view = Page(work.number, turn, *size, objects=objects[turn])
            view.rules = work.rules if turn == work.turn else []
            geo.arrange(view, pieces[turn])
            if view.loose:
                self.raw.loose_tables.append(work.number)
            for thing in view.objects:
                if isinstance(thing.item, RawTable):
                    self.spots[thing.item.key] = (view, thing)
            out.append(view)
        return out

    # ── 쪽을 넘나드는 판정 ─────────────────────────────────
    def _running(self) -> None:
        """머리말·꼬리말·쪽번호를 떼어 낸다."""
        lines, owner = [], {}
        for v, page in enumerate(self.pages):
            for n, line in enumerate(page.lines):
                top = line.middle < page.height * MARGIN
                if top or line.middle > page.height * (1 - MARGIN):
                    place = line.box[1] if top else page.height - line.box[3]
                    text = text_rules.one_line(line.text)
                    number = len(owner)
                    owner[number] = (v, n)
                    lines.append(
                        source_page.MarginLine(page.number, number, text, top, place, line.size)
                    )
        found = {
            owner[n]: kind
            for (_, n), kind in source_page.running(
                lines, len({p.number for p in self.pages})
            ).items()
        }
        for v, page in enumerate(self.pages):
            kept = []
            for n, line in enumerate(page.lines):
                kind = found.get((v, n))
                if kind is None:
                    kept.append(line)
                else:
                    self.raw.asides.append(RawAside(kind=kind, text=line.text, page=page.number))
            page.lines = kept

    def _footnotes(self) -> None:
        """쪽(단) 아래의 작은 글 — 각주 번호로 시작하는 줄부터 끝까지. 본문에 그 번호가 위첨자로
        있거나 각주를 가르는 짧은 줄이 있을 때만."""
        for page in self.pages:
            marks = {m.raw.strip(" )*,") for x in page.lines for m in x.marks}
            kept: list[Line] = []
            for lane in range(page.lanes):
                lines = [x for x in page.lines if x.lane == lane]
                low = max((o.box[3] for o in page.objects if o.lane == lane), default=0.0)
                start = len(lines)
                while start and self._is_note(lines[start - 1], page, low):
                    start -= 1
                first = next(
                    (n for n in range(start, len(lines)) if self._opens(lines[n], page, marks)),
                    len(lines),
                )
                page.notes += lines[first:]
                kept += lines[:first]
            page.lines = kept
            numbers = set()
            for line in page.notes:
                if m := _FOOTNOTE.match(line.text.strip()):
                    numbers.add(m[1] or m[2])
            for line in page.lines:
                _drop_marks(line, numbers)

    def _is_note(self, line: Line, page: Page, low: float) -> bool:
        return (
            line.size <= self.body - 0.9 and line.middle > page.height * 0.5 and line.box[1] >= low
        )

    @staticmethod
    def _opens(line: Line, page: Page, marks: set[str]) -> bool:
        """각주가 시작되는 줄인가."""
        m = _FOOTNOTE.match(line.text.strip())
        if m is None:
            return False
        ruled = any(
            0 <= line.box[1] - rule[3] < 3 * line.size and abs(rule[0] - line.box[0]) < 40
            for rule in page.rules
        )
        return ruled or m[1] is not None or m[2] in marks or not (m[1] or m[2])

    def _edges(self) -> None:
        """단마다 글이 끝나는 오른쪽 끝과, 쪽마다 글이 내려가는 아래 끝."""
        rights: dict[tuple[Any, ...], list[float]] = defaultdict(list)
        for page in self.pages:
            for lane, side in enumerate(page.sides):
                ends = [x.box[2] for x in page.lines if x.lane == lane]
                if len(ends) >= 3:
                    rights[_kind(page, side)].append(max(ends))
        self.rights = {k: sorted(v)[len(v) // 2] for k, v in rights.items()}
        self.lows: dict[tuple[Any, ...], float] = {}
        for page in self.pages:
            for box in (*(x.box for x in page.lines), *(o.box for o in page.objects)):
                kind = _kind(page, 0)
                self.lows[kind] = max(self.lows.get(kind, 0.0), box[3])

    def _right(self, page: Page, lane: int) -> float:
        ends = [x.box[2] for x in page.lines if x.lane == lane]
        return max(*ends, self.rights.get(_kind(page, page.sides[lane]), 0.0), 0.0)

    def _flow(self) -> None:
        """이어지는 줄의 끝에 빈칸을 남기는 PDF 인지 — 남긴다면, 빈칸 없이 끝난 줄은 낱말
        가운데다."""
        spaced = total = 0
        for page in self.pages:
            rights = [self._right(page, lane) for lane in range(page.lanes)]
            for a, b in zip(page.lines, page.lines[1:], strict=False):
                if a.size == b.size and a.lane == b.lane and a.box[2] > rights[a.lane] * 0.88:
                    total += 1
                    spaced += a.text.endswith(" ") or b.text.startswith(" ")
        self.flowing = total >= 3 and spaced >= 0.2 * total

    def _bookmarks(self) -> dict[tuple[int, str], int]:
        out = {}
        for level, title, page, *_ in self.doc.get_toc(simple=True)[:2000]:
            out[(page, text_rules.squeeze(str(title)))] = int(level)
        return out

    # ── 문단 ───────────────────────────────────────────────
    def _paras(
        self,
        lines: list[Line],
        right: float,
        wide: float,
        page: Page | _Work,
        *,
        cell: bool = False,
        notes: bool = False,
    ) -> list[tuple[RawPara, Box]]:
        """줄 → 문단. 줄 간격·들여쓰기·글자 크기·짧게 끝난 줄로 나눈다. right·wide 는 글이 놓인
        칸(단)의 오른쪽 끝과 너비. cell 은 표의 칸, notes 는 각주 자리."""
        out: list[tuple[RawPara, Box]] = []
        if not lines:
            return out
        left = min(x.box[0] for x in lines)
        right = max(max(x.box[2] for x in lines), right - 0.06 * wide)
        steps = Counter(
            round(b.middle - a.middle)
            for a, b in zip(lines, lines[1:], strict=False)
            if a.size == b.size and b.middle > a.middle
        )
        pitch = min((s for s, n in steps.items() if n >= max(steps.values()) * 0.5), default=0)
        group: list[Line] = []
        for line in lines:
            if group:
                last = group[-1]
                if cell and source_lines.doubtful(last.text, line.text):
                    # 칸이 좁아 수가 갈라졌다면 앞줄이 꽉 찼거나 쉼표로 끝난다
                    free = wide - (last.box[2] - last.box[0])
                    ended = free > 0.6 * last.size + CELL_PADDING
                    ended = ended and not source_lines.splits_number(last.text, line.text)
                else:
                    ended = _ended(last, line, right)
                fresh = notes and _FOOTNOTE.match(line.text.strip()) is not None
                if ended or fresh or self._starts(group, line, left, pitch):
                    if not fresh and not cell and self._maybe_one(group, line, ended):
                        self.raw.note("split_number", page.number)
                    out.append(self._para(group, page.number))
                    group = []
            group.append(line)
        out.append(self._para(group, page.number))
        return out

    @staticmethod
    def _maybe_one(group: list[Line], line: Line, ended: bool) -> bool:
        """문단을 나눈 자리에 수 하나가 갈라져 있을 수 있는가 — 앞줄이 짧게 끝났으면 아니다. 다만
        오른쪽을 들여 쓴 글은 늘 짧아 보이므로 이웃한 줄의 끝과도 견준다."""
        last = group[-1]
        if last.gap or line.gap or not source_lines.doubtful(last.text, line.text):
            return False
        if text_rules.toc_entry(text_rules.one_line(last.text)):
            return False  # 목차의 쪽번호
        beside = max(x.box[2] for x in [*group[:-1], line])
        return not ended or beside - last.box[2] < 1.2 * last.size and last.size == line.size

    def _starts(self, group: list[Line], line: Line, left: float, pitch: float) -> bool:
        """앞줄이 짧게 끝나지 않았어도 이 줄에서 새 문단이 시작되는가."""
        last, first = group[-1], group[0]
        size = line.size
        step = line.middle - last.middle
        text = text_rules.one_line(line.text)
        before = text_rules.one_line(last.text)
        if abs(size - last.size) > 0.6 or line.bold != last.bold or step < 0:
            return True
        if step > max(pitch * 1.35, size * 1.1) and (pitch or step > size * 2.4):
            return True
        if source_lines.splits_number(last.text, line.text):
            return False
        if last.gap or line.gap or text_rules.toc_entry(before):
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

    def _para(self, group: list[Line], page: int) -> tuple[RawPara, Box]:
        text, box = "", group[0].box
        sizes = Counter[float]()
        for line in group:
            text = self._glue(text, line.text, page) if text else line.text.lstrip()
            box = union(box, line.box)
            sizes[line.size] += len(line.text)
        if doubts := sum(line.doubts for line in group):
            self.raw.note("split_number", page, doubts)
        para = RawPara(
            text=text,
            page=page,
            page_end=page,
            size=sizes.most_common(1)[0][0],
            bold=all(x.bold for x in group),
        )
        return para, box

    def _glue(self, a: str, b: str, page: int) -> str:
        found = source_lines.joint(a, b, flowing=self.flowing)
        if found.guess:
            self.raw.note("split_number", page)
        return a.rstrip() + found.glue + b.lstrip()

    # ── 내보내기 ───────────────────────────────────────────
    def _emit(self, page: Page, marks: dict[tuple[int, str], int]) -> None:
        for lane in range(page.lanes):
            lines = [x for x in page.lines if x.lane == lane]
            objects = [o for o in page.objects if o.lane == lane]
            items = self._ordered(page, lane, lines, objects)
            _lean(items)
            out: list[RawItem] = [item for item, _ in items]
            for item in out:
                if isinstance(item, RawPara):
                    level = marks.get((page.number, text_rules.squeeze(item.text)))
                    if level is not None:
                        item.level, item.basis = level, "bookmark"
            if out:
                self._continue(out, page, lane, lines)
                self.last = (page, lane, lines[-4:]) if lines else None
            self.raw.items.extend(out)
        if page.notes:
            ends = max(x.box[2] for x in page.notes)
            for note, _ in self._paras(page.notes, ends, 0, page, notes=True):
                self.raw.asides.append(RawAside(kind="footnote", text=note.text, page=page.number))

    def _ordered(
        self, page: Page, lane: int, lines: list[Line], objects: list[Placed]
    ) -> list[tuple[RawItem, Box]]:
        """줄과 표·그림을 위에서 아래로 늘어놓는다."""
        objects = sorted(objects, key=lambda o: (o.box[1], o.box[0]))
        right = self._right(page, lane) if lines else 0.0
        wide = right - min((x.box[0] for x in lines), default=right)
        items: list[tuple[RawItem, Box]] = []
        pending: list[Line] = []

        def flush() -> None:
            items.extend(self._paras(pending, right, wide, page))
            pending.clear()

        for line in lines:
            while objects and objects[0].box[1] < line.middle and _above(objects[0].box, line):
                flush()
                items.append((objects[0].item, objects.pop(0).box))
            pending.append(line)
        flush()
        items.extend((o.item, o.box) for o in objects)
        return items

    def _continue(self, items: list[RawItem], page: Page, lane: int, lines: list[Line]) -> None:
        """단·쪽을 넘어 이어지는 문단을 잇는다."""
        last = self.raw.items[-1] if self.raw.items else None
        first = items[0]
        if not (isinstance(last, RawPara) and isinstance(first, RawPara) and self.last and lines):
            return
        before, above, ends = self.last
        end = ends[-1]
        turning = page.number - before.number  # 0 이면 같은 쪽의 다음 단
        sides = before.sides[above], page.sides[lane]
        follows = sides == (0, 1) if turning == 0 else sides in ((2, 2), (1, 0))
        line, tail = text_rules.one_line(first.text), text_rules.one_line(last.text)
        short = _ended(end, lines[0], self._right(before, above))
        split = not short and source_lines.splits_number(last.text, first.text)
        ended = text_rules.is_sentence(tail) or last.text.rstrip()[-1:] in ".。:;"
        if (
            turning in (0, 1)
            and before.turn == page.turn
            and follows
            and (split or (not ended and not short))
            and abs((last.size or 0) - (first.size or 0)) <= 0.6
            and last.bold == first.bold
            and first.level is None
            and text_rules.list_marker(line) is None
            and text_rules.numbering(line) is None
            and text_rules.caption(line) is None
            and text_rules.caption(tail) is None
            and text_rules.toc_entry(line) is None
            and text_rules.toc_entry(tail) is None
        ):
            last.text = self._glue(last.text, first.text, page.number)
            last.page_end = first.page_end
            items.pop(0)
        elif turning in (0, 1) and not split and self._maybe_one(ends, lines[0], short):
            self.raw.note("split_number", page.number)

    def _join_tables(self) -> None:
        """쪽을 넘어 이어지는 표를 하나로 — 세로줄 자리가 같고, 사이에 아무것도 없고, 머리 행이
        되풀이되거나 앞 표가 쪽 끝까지 찼을 때만. 되풀이된 머리 행은 뺀다."""
        out: list[RawItem] = []
        for item in self.raw.items:
            last = out[-1] if out else None
            if isinstance(item, RawTable) and isinstance(last, RawTable):
                same = self._continued(last, item)
                if same is not None:
                    skip = int(same)
                    down = max(c.row + c.row_span for c in last.cells) - skip
                    for cell in item.cells:
                        if cell.row >= skip:
                            cell.row += down
                            last.cells.append(cell)
                    last.page_end = item.page_end
                    self.spots[last.key] = (
                        self.spots[item.key][0],
                        Placed(
                            self.spots[item.key][1].box, last, marks=self.spots[item.key][1].marks
                        ),
                    )
                    continue
            out.append(item)
        self.raw.items = out

    def _continued(self, a: RawTable, b: RawTable) -> bool | None:
        """표 b 가 a 의 뒷부분인가 — 아니면 None, 맞으면 머리 행이 되풀이되는가."""
        if a.page_end is None or b.page != a.page_end + 1 or len(a.cells) < 2 or not b.cells:
            return None
        (page, one), (after, two) = self.spots[a.key], self.spots[b.key]
        if page.turn != after.turn or len(one.marks) != len(two.marks):
            return None
        if any(abs(x - y) > 3 for x, y in zip(one.marks, two.marks, strict=True)):
            return None
        head = _row(a, 0)
        if any(head) and head == _row(b, 0):
            return True
        room = self.lows.get(_kind(page, 0), 0.0) - one.box[3]
        tall = max(c.row + c.row_span for c in b.cells)
        first = (two.box[3] - two.box[1]) / tall
        return None if room > 2.5 * max(first, 12) or _looks_head(b) else False

    # ── 그림 꺼내기 ────────────────────────────────────────
    def image(self, name: str) -> Any:
        """그림 하나 → 픽셀(PIL). `xref:` 는 들어 있는 그림, `clip:` 은 그 자리를 찍은 것."""
        _forget()
        kind, _, rest = name.partition(":")
        try:
            return self._clip(rest) if kind == "clip" else self._stored(int(rest))
        except (Lost, MemoryError):
            raise
        except Exception as exc:  # noqa: BLE001 — 어떤 깨진 그림이든 그 그림만 잃는다
            raise Lost("damaged") from exc

    def _clip(self, rest: str) -> Any:
        import pymupdf
        from PIL import Image

        page, turn, *box = rest.split(",")
        rect = pymupdf.Rect(*map(float, box))
        limit = min(Image.MAX_IMAGE_PIXELS or MAX_CLIP_PIXELS, MAX_CLIP_PIXELS)
        most = limit / max(rect.width * rect.height, 1)
        dpi = max(1, min(CLIP_DPI, int(72 * most**0.5)))
        pix = self.doc[int(page) - 1].get_pixmap(clip=rect, dpi=dpi, alpha=False)
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        way = {
            90: Image.Transpose.ROTATE_270,
            180: Image.Transpose.ROTATE_180,
            270: Image.Transpose.ROTATE_90,
        }.get(int(turn))
        return image if way is None else image.transpose(way)

    def _stored(self, xref: int) -> Any:
        import pymupdf
        from PIL import Image

        if self.sizes.get(xref, 0) > (Image.MAX_IMAGE_PIXELS or 60_000_000):
            raise Lost("too_large")  # 풀기 전에 본다
        found = self.doc.extract_image(xref)
        if not found:
            raise Lost("damaged")
        photo = found["ext"] in ("jpeg", "jpg", "jpx")
        if photo:  # MuPDF 는 잘린 사진도 회색으로 채워 돌려준다
            with Image.open(io.BytesIO(found["image"])) as whole:
                whole.draft(whole.mode, (64, 64))
                whole.load()
        pix = pymupdf.Pixmap(self.doc, xref)
        if pix.colorspace is None or pix.colorspace.n != 3:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        if found.get("smask"):
            mask = pymupdf.Pixmap(self.doc, found["smask"])
            if (mask.width, mask.height) == (pix.width, pix.height):
                pix = pymupdf.Pixmap(pymupdf.Pixmap(pix, 0) if pix.alpha else pix, mask)
        mode = "RGBA" if pix.alpha else "RGB"
        image = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
        image.format = "JPEG" if photo else "PNG"
        return image


# ── 글자 ───────────────────────────────────────────────────
def _text_of(span: dict[str, Any]) -> str:
    return "".join(c["c"] for c in span["chars"]) if "chars" in span else span["text"]


def _invisible(span: dict[str, Any]) -> bool:
    """칠하지도 두르지도 않은 글 — 스캔한 그림 위에 깔아 둔 것."""
    flags = span.get("char_flags")
    return flags is not None and not flags & (16 | 32)


def _mixed(raw: dict[str, Any]) -> bool:
    """작은 글자가 있는 쪽인가."""
    sizes = [
        s["size"]
        for b in raw["blocks"]
        for x in b.get("lines", ())
        for s in x["spans"]
        if s["text"].strip()
    ]
    return bool(sizes) and min(sizes) <= source_script.SMALLER * max(sizes)


def _split(
    line: dict[str, Any], grids: list[Any]
) -> tuple[dict[tuple[int, int], dict[str, Any]], int]:
    """줄 하나의 글자를 (표, 칸)마다 나눈다 — 표 밖이면 (-1, 0). 이어 쓴 토막은 칸의 선을 넘어도
    나누지 않고 가장 많이 든 칸에 둔다. 선을 넘은 토막의 수도 돌려준다."""
    words: list[list[tuple[dict[str, Any], dict[str, Any], tuple[int, int]]]] = []
    last = None
    for span in line["spans"]:
        for char in span["chars"]:
            if char["c"].isspace():
                last = None
            elif last is None or geo.apart(last["bbox"], char["bbox"], span["size"]):
                words.append([])
                last = char
            else:
                last = char
            if not words:
                words.append([])
            words[-1].append((span, char, _where(grids, *center(char["bbox"]))))
    parts: dict[tuple[int, int], dict[str, Any]] = {}
    over = 0
    for word in words:
        spots = Counter(spot for _, char, spot in word if not char["c"].isspace())
        if not spots:
            continue
        where = spots.most_common(1)[0][0]
        over += len(spots) > 1
        part = parts.setdefault(where, {"dir": line["dir"], "spans": []})
        for span, char, _ in word:
            if not part["spans"] or part["spans"][-1]["from"] is not span:
                part["spans"].append({**span, "chars": [], "bbox": None, "from": span})
            own = part["spans"][-1]
            own["chars"].append(char)
            if not char["c"].isspace():
                box = tuple(char["bbox"])
                own["bbox"] = box if own["bbox"] is None else union(own["bbox"], box)
    out = {}
    for where, part in parts.items():
        part["spans"] = [s for s in part["spans"] if s["bbox"] is not None]
        if part["spans"]:
            part["bbox"] = part["spans"][0]["bbox"]
            for span in part["spans"]:
                part["bbox"] = union(part["bbox"], span["bbox"])
            out[where] = part
    return out, over


def _where(grids: list[Any], x: float, y: float) -> tuple[int, int]:
    """글자가 든 (표, 칸)."""
    for t, (box, cells) in enumerate(grids):
        if inside(box, x, y):
            for c, (cell, _) in enumerate(cells):
                if cell[0] <= x < cell[2] and cell[1] <= y < cell[3]:
                    return t, c
            spots = [center(cell) for cell, _ in cells]
            return t, min(
                range(len(cells)), key=lambda c: abs(spots[c][0] - x) + abs(spots[c][1] - y)
            )
    return -1, 0


def _drop_marks(line: Line, numbers: set[str]) -> None:
    """본문에 붙은 각주 번호를 뺀다 — 그 쪽에 그 각주가 있을 때만, 그 표시가 적힌 자리에서. 수·영문·
    닫는 괄호 뒤의 것은 지수일 수 있어("10²"·"m²") 두고 본다."""
    for mark in sorted(line.marks, key=lambda m: -m.start):
        if mark.raw.strip(" )*,") not in numbers:
            continue
        before = line.text[mark.start - 1 : mark.start]
        if ")" in mark.raw or not (before.isascii() and before.isalnum()) and before not in ")]}":
            line.text = line.text[: mark.start] + line.text[mark.end :]


def _over(a: Box, b: Box) -> bool:
    return a[0] < b[2] and a[2] > b[0]


# ── 자리 ───────────────────────────────────────────────────
def _side(box: Box) -> float:
    return min(box[2] - box[0], box[3] - box[1])


def _is_rule(box: Box, work: _Work) -> bool:
    return box[3] - box[1] < 2 and 40 <= box[2] - box[0] <= 0.6 * work.wide


def _is_figure_title(piece: Line) -> bool:
    label = text_rules.caption(text_rules.one_line(piece.text))
    return label is not None and label.kind == "figure"


def _by(label: Line, box: Box) -> bool:
    """그림 제목이 이 상자의 바로 위나 아래에 있는가."""
    own = label.place
    near = 0 <= own[1] - box[3] < 40 or 0 <= box[1] - own[3] < 40
    return near and own[0] < box[2] and own[2] > box[0]


def _letters(shapes: list[Box]) -> list[Box]:
    """크기가 두세 가지뿐이고 줄을 맞추지 않은 작은 도형은 글자가 아니라 산점도의 점이다."""
    sizes = Counter((round(b[2] - b[0]), round(b[3] - b[1])) for b in shapes)
    usual = sum(n for _, n in sizes.most_common(3))
    heights = {round(b[1]) for b in shapes}
    dots = usual >= 0.8 * len(shapes) and len(heights) >= 0.3 * len(shapes)
    return [] if dots else shapes


def _outlines(drawing: dict[str, Any]) -> list[Box]:
    """글자 윤곽선일 수 있는 토막 — 곡선이 든, 속을 칠한 작은 도형."""
    items = drawing["items"]
    if "f" not in drawing["type"] or not any(i[0] == "c" for i in items):
        return []
    limit = scan_check.GLYPH_SIDE
    x0, y0, x1, y1 = drawing["rect"]
    if x1 - x0 <= limit and y1 - y0 <= limit:
        return [(x0, y0, x1, y1)]
    out: list[Box] = []
    for item in items:  # 여러 글자를 한 길로 이은 것
        points = [p for p in item[1:] if isinstance(p, tuple) and len(p) == 2]
        if item[0] not in "cl" or not points:
            continue
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        box = min(xs), min(ys), max(xs), max(ys)
        if max(box[2] - box[0], box[3] - box[1]) > limit:
            continue
        last = union(out[-1], box) if out else None
        if last and max(last[2] - last[0], last[3] - last[1]) <= OUTLINE:
            out[-1] = last
        else:
            out.append(box)
    return out


def _kind(page: Page, side: int) -> tuple[Any, ...]:
    return page.turn, round(page.width), side


def _lean(items: list[tuple[RawItem, Box]]) -> None:
    """위아래에 모두 표·그림이 있는 제목은 더 가까운 쪽의 것이다."""
    for n in range(1, len(items) - 1):
        para, box = items[n]
        (above, high), (below, low) = items[n - 1], items[n + 1]
        if (
            not isinstance(para, RawPara)
            or isinstance(above, RawPara)
            or isinstance(below, RawPara)
        ):
            continue
        up, down = max(box[1] - high[3], 0.5), max(low[1] - box[3], 0.5)
        if up > 1.3 * down:
            para.leans = 1
        elif down > 1.3 * up:
            para.leans = -1


def _looks_head(table: RawTable) -> bool:
    """첫 행이 새 표의 머리 행으로 보이는가 — 첫 행에만 수가 없거나 첫 행만 굵다."""
    head, rest = _row(table, 0), [c for c in table.cells if c.row > 0]
    if not any(head) or not rest:
        return False
    bold = [
        [i.bold for c in cells for i in c.items if isinstance(i, RawPara)]
        for cells in ([c for c in table.cells if c.row == 0], rest)
    ]
    if bold[0] and all(bold[0]) and not any(bold[1]):
        return True
    numbers = {c.col for c in rest if any(map(_NUMBER.search, _texts(c)))}
    return bool(numbers) and not any(map(_NUMBER.search, head))


def _texts(cell: RawCell) -> list[str]:
    return [text_rules.one_line(i.text) for i in cell.items if isinstance(i, RawPara)]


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
    import pymupdf
    from pymupdf import table

    if hasattr(pymupdf, "no_recommend_layout"):
        pymupdf.no_recommend_layout()  # "깔아 보라"는 말을 표준 출력에 적는다 — 자식의 답이 섞인다

    known = inspect.signature(table.find_tables).parameters
    return page.find_tables(**({"use_layout": False} if "use_layout" in known else {}))


def _ended(last: Line, line: Line, right: float) -> bool:
    """줄이 짧게 끝났는가 — 다음 줄의 첫 낱말이 들어갈 자리가 남아 있었다면 문단이 끝난 것이다."""
    text = line.text.strip()
    word = len(text.split(" ", 1)[0]) / max(len(text), 1) * (line.box[2] - line.box[0])
    return right - last.box[2] > word + line.size


def _above(box: Box, line: Line) -> bool:
    """이 표·그림이 줄보다 먼저 오는가 — 가운데가 줄보다 위에 있거나 줄이 그 아래에 있다."""
    return (box[1] + box[3]) / 2 < line.middle


def _row(table: RawTable, row: int) -> list[str]:
    cells = sorted((c for c in table.cells if c.row == row), key=lambda c: c.col)
    return [" ".join(_texts(c)) for c in cells]


def _clip_name(work: _Work, box: Box) -> str:
    raw = geo.unturned(box, work.turn, work.wide, work.high)
    return f"clip:{work.number},{work.turn}," + ",".join(f"{v:.1f}" for v in raw)


def read(data: bytes, ctx: Context) -> Opened:
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001
        raise Rejected("damaged") from None
    if doc.needs_pass:
        raise Rejected("encrypted")
    if doc.page_count == 0:
        raise Rejected("damaged")
    if doc.page_count > ctx.max_pages:
        raise Rejected("too_many_pages")
    try:
        reader = _Reader(doc, ctx)
    except (MemoryError, Rejected):
        raise
    except Exception:  # noqa: BLE001 — PyMuPDF 의 오류는 종류가 많다
        raise Rejected("damaged") from None
    return Opened(reader.read(), reader.image)
