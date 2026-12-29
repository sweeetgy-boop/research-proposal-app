"""구성마다의 내용 (ADR 0138) — `FinalReport` 의 값을 설정 `layout` 의 크기·차례로 단락 XML 로.

아무것도 지어내지 않는다. 값이 없으면 자리만 두고 이름을 모아 알린다. 번호·제목의 글은 모두
`report_layout.number` 의 결과에서 온다 — 화면과 같은 글이다.
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from PIL import Image

from rra.adapters.rendering import _report_cover, _report_table
from rra.adapters.rendering._report_package import blank_header
from rra.adapters.rendering._report_xml import (
    CELL_MARGIN,
    MAKE_FIGURES,
    MAKE_HEADINGS,
    MAKE_TABLES,
    Cell,
    Look,
    Para,
    Shapes,
    TocEntry,
    Writer,
    clean,
    hu,
)
from rra.adapters.rendering.hwpx_layout import char_width
from rra.adapters.rendering.image_clean import strip_metadata
from rra.application.ports.renderer import RenderRejected
from rra.domain.models.final_report import (
    Block,
    FigureBlock,
    FinalReport,
    Paragraph,
    Ref,
    TableBlock,
)
from rra.domain.models.final_report_settings import Component, ReportLayout, TextStyle
from rra.domain.rules import report_layout, report_notices
from rra.domain.rules.emphasis import segments
from rra.domain.rules.report_layout import Numbered, ObjectLine, TocLine

MAX_COLUMNS = 60  # 이보다 많으면 칸이 글자보다 좁다 — 표 대신 글로 적는다
MIN_COLUMN_MM = 2.4
FIGURE_ROOM = 0.8  # 그림 높이의 상한(쪽 본문의 몇 배) — 제목과 앞뒤 글이 함께 놓이게
MAX_PIXELS = 60_000_000
FIRST_HEADING_ID = 100  # 목차에 드는 제목 단락의 번호 — 차례의 링크가 가리킨다
_PAIR = re.compile(r"\((?:한글|영문)\)$")
# 서지자료 표의 줄 짜임(별지 제8호 견본). 설정에 더한 칸은 끝에 한 줄씩
_BIB_ROWS = (
    ("publication_no", "category", "publish_date"),
    ("title_ko",), ("title_en",), ("period",),
    ("organization", "researchers"), ("address", "sponsor"), ("joint", "contract_no"),
    ("abstract_ko",), ("abstract_en",), ("keywords",), ("project_no",),
    ("secret_no", "total_pages", "copies", "price"),
)  # fmt: skip
_BIB_COLUMNS = 12


@dataclass
class Picture:
    name: str
    ext: str
    data: bytes
    width_px: int
    height_px: int


@dataclass
class Findings:
    """알릴 것을 모으는 자리."""

    blanks: list[str] = field(default_factory=list)
    fixed_text: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    shrunk: int = 0
    fixed_tables: list[str] = field(default_factory=list)
    wide_tables: list[str] = field(default_factory=list)
    unsourced: int = 0
    needs: int = 0
    small_title: bool = False
    fonts: list[str] = field(default_factory=list)


class Parts:
    """구성 하나씩 만든다. 목차에 쪽을 적으려고 제목·표·그림의 자리를 `marks` 에 둔다."""

    def __init__(self, report: FinalReport, layout: ReportLayout, numbered: Numbered,
                 images: Mapping[str, bytes], labels: Mapping[object, str]):  # fmt: skip
        self.report, self.layout, self.numbered = report, layout, numbered
        self.images, self.labels = images, labels
        self.found = Findings()
        self.pictures: dict[str, Picture] = {}
        self._broken_images: set[str] = set()
        self.marks: list[tuple[object, int]] = []  # (줄, 이 구성에서 몇 번째 단락)
        self.made: list[str] = []
        self._headings: Iterator[tuple[int, TocLine]] = iter(enumerate(numbered.toc))
        self._refs = report_notices.reference_numbers(report.references)
        cover = layout.cover
        self.shapes = Shapes(blank_header(), (layout.font, cover.font, cover.title_font))
        self.found.fonts = list(self.shapes.fonts)
        self.w = Writer(self.shapes)
        self.width = hu(layout.page.text_width_mm)
        self.height = hu(layout.page.text_height_mm)
        self.body = self.look(layout.body)
        self.line = round(layout.body.size_pt * layout.line_spacing_percent)
        self._define_styles()

    # ── 모양 ──────────────────────────────────────────────
    def look(self, style: TextStyle, *, align: str = "", outline: int = 0, keep: bool = False,
             left: int = 0, intent: int = 0, right_tab: bool = False, number: str = "1",
             gap: bool = False) -> Look:  # fmt: skip
        size = round(style.size_pt * 100)
        para = Para(
            align or style.align, self.layout.line_spacing_percent, left, intent,
            size // 2 if gap else 0, size // 4 if gap else 0, keep, outline, right_tab,
        )  # fmt: skip
        bold = style.weight == "bold"
        char = self.shapes.char(style.size_pt, bold=bold, font=self.layout.font)
        heavy = char if bold else self.shapes.char(style.size_pt, bold=True, font=self.layout.font)
        return Look(self.shapes.para(para), char, number, heavy)

    def _define_styles(self) -> None:
        layout, style = self.layout, self.shapes.style
        style("Body", "본문", self.body)
        self.outlines: list[Look] = []  # 깊이 0(장) ~ : 개요 1 ~
        for depth, wanted in enumerate((layout.chapter, *layout.sections)):
            indent = getattr(wanted, "indent_spaces", 0) * round(wanted.size_pt * 50)
            made = self.look(wanted, outline=depth + 1, keep=True, left=indent, gap=True)
            number = style(f"Outline {depth + 1}", f"개요 {depth + 1}", made)
            self.outlines.append(Look(made.para, made.char, number, made.bold))
        self.toc_looks: list[Look] = []
        for depth in range(len(self.outlines)):
            made = self.look(layout.body, left=depth * hu(4), right_tab=True)
            number = style(f"TOC {depth + 1}", f"차례 {depth + 1}", made)
            self.toc_looks.append(Look(made.para, made.char, number))
        caption = self.look(layout.captions.style)
        number = style("Caption", "캡션", caption)
        self.caption = Look(caption.para, caption.char, number, caption.bold)
        self.object = self.look(TextStyle(size_pt=layout.body.size_pt, align="center"))
        self.note = self.look(layout.body)

    # ── 단락 ──────────────────────────────────────────────
    def text(self, value: str) -> str:
        return self.numbered.text(clean(value))

    def add(self, xml: str) -> None:
        self.made.append(xml)

    def put(self, value: str, look: Look, *, pid: int | None = None) -> None:
        self.add(self.w.paragraph(value, look, pid=pid))

    def heading(self, wanted: str, style: TextStyle) -> None:
        """목차의 다음 줄 — 제목의 글은 목차의 글이다. `style` 은 절이 아닌 제목의 모양."""
        index, line = next(self._headings, (0, None))
        if line is None or line.id != wanted:
            raise RenderRejected("번호 결과가 이 보고서의 것이 아닙니다.")
        base = self.outlines[min(line.depth, len(self.outlines) - 1)]
        if line.depth == 0:
            made = self.look(style, outline=1, keep=True, gap=True)
            base = Look(made.para, made.char, base.style, made.bold)
        self.marks.append((("toc", index), len(self.made)))
        self.put(self.text(line.text), base, pid=FIRST_HEADING_ID + index)

    def title(self, part: Component) -> None:
        if part.in_toc and part.body not in ("chapters", "appendices"):
            self.heading(part.key, part.title_style)
        else:
            self.put(part.title, self.look(part.title_style, keep=True, gap=True))

    def paragraph(self, p: Paragraph, look: Look) -> None:
        text = self.text(p.text)
        if not text.strip():
            self.found.needs += bool(p.needs)
            return
        pieces = segments(text, [self.text(b) for b in p.bold])
        if p.quote:
            source = report_notices.citation(p.refs, self._refs)
            self.found.unsourced += not source
            pieces.append((f" {source}" if source else "", False))
        self.add(self.w.raw(self.w.runs(pieces, look), look))

    def blank(self, name: str, look: Look) -> None:
        self.found.blanks.append(name)
        self.put("", look)

    # ── 구성 ──────────────────────────────────────────────
    def build(self, part: Component) -> list[str]:
        """구성 하나의 단락들. 자리는 `marks` 에 쌓인다."""
        self.made, self.marks = [], []
        make: Callable[[Component], None] = getattr(self, f"_{part.body}")
        make(part)
        return self.made

    def finished(self) -> bool:
        """목차의 줄을 모두 썼는가 — 번호 결과가 이 보고서의 것이 맞는지."""
        return next(self._headings, None) is None

    def _cover(self, part: Component) -> None:
        self._draw(colored=True)

    def _inner_cover(self, part: Component) -> None:
        self._draw(colored=False)

    def _draw(self, *, colored: bool) -> None:
        cover = _report_cover.draw(self.w, self.report, self.layout, colored=colored,
                                   text=self.text)  # fmt: skip
        self.found.blanks += cover.blanks
        self.found.small_title |= cover.small_title
        run = f'<hp:run charPrIDRef="{self.body.char}">{cover.shapes}</hp:run>'
        self.add(self.w.raw(run, self.body))

    def _fixed(self, part: Component, look: Look) -> bool:
        for line in part.notes:
            self.put(self.text(line), look)
        if not part.notes:
            self.found.fixed_text.append(part.title)
        return bool(part.notes)

    def _submission(self, part: Component) -> None:
        self.title(part)
        front, look = self.report.front, self.look(part.text_style)
        self._fixed(part, look)
        center = self.look(part.text_style, align="center", gap=True)
        if front.submit_date.strip():
            self.put(self.text(front.submit_date), center)
        else:
            self.blank("제출일자", center)
        people = [
            (r.role, " ".join(x.strip() for x in (r.affiliation, r.rank, r.name) if x.strip()))
            for r in front.researchers
        ]
        people += [
            ("자문", " ".join(x.strip() for x in (a.organization, a.name) if x.strip()))
            for a in front.advisors
        ]
        lines = [f"{role} : {who}" if role else who for role, who in people if who]
        for line in lines:
            self.put(self.text(line), look)
        if not lines:
            self.blank("연구진", look)

    def _fields(self, part: Component, *, numbered: bool = False) -> None:
        self.title(part)
        item = self.look(part.item_style, keep=True, gap=True)
        look = self.look(part.text_style)
        for n, f in enumerate(part.fields, 1):
            self.put(f"{n}. {f.label}" if numbered else f.label, item)
            where, _, key = f.source.partition(".")
            before = len(self.made)
            if where == "summary":
                for p in getattr(self.report.summary, key, []):
                    self.paragraph(p, look)
            else:
                value = report_layout.field_value(self.report, f.source)
                for line in clean(value).split("\n"):
                    if line.strip():
                        self.put(self.text(line), look)
            if len(self.made) == before:
                self.blank(f.label, look)

    def _summary(self, part: Component) -> None:
        self._fields(part, numbered=True)

    # ── 차례 ──────────────────────────────────────────────
    def _entries(self, lines: Sequence[tuple[object, str, int, int]]) -> list[TocEntry]:
        out = []
        for mark, text, depth, target in lines:
            look = self.toc_looks[min(depth, len(self.toc_looks) - 1)]
            page = self.labels.get(mark, "")
            em = self.shapes.sizes[look.char]
            used = sum(char_width(c) for c in text + page) * em
            out.append(TocEntry(text, page, look, round(self.width - depth * hu(4) - used), target))
        return out

    def _toc(self, part: Component) -> None:
        self.title(part)
        lines: list[tuple[object, str, int, int]] = [
            (("toc", i), self.text(x.text), x.depth, FIRST_HEADING_ID + i)
            for i, x in enumerate(self.numbered.toc)
        ]
        for xml in self.w.toc(self._entries(lines), self.body, make=MAKE_HEADINGS,
                              levels=len(self.outlines), links=True, refresh=True):  # fmt: skip
            self.add(xml)

    def _objects(self, part: Component, lines: Sequence[ObjectLine], make: int) -> None:
        self.title(part)
        entries = self._entries([(("object", x.id), self.text(x.text), 0, 0) for x in lines])
        if not entries:
            self.put("", self.body)
            return
        # 열 때 다시 만들게 하지 않는다 — 한/글이 캡션을 모으지 못하면 목록이 비어 버린다
        for xml in self.w.toc(entries, self.body, make=make, levels=1, links=False, refresh=False):
            self.add(xml)

    def _table_list(self, part: Component) -> None:
        self._objects(part, self.numbered.tables, MAKE_TABLES)

    def _figure_list(self, part: Component) -> None:
        self._objects(part, self.numbered.figures, MAKE_FIGURES)

    # ── 본문 ──────────────────────────────────────────────
    def _chapters(self, part: Component) -> None:
        if not self.report.chapters:
            self.title(part)
            self.blank(part.title, self.body)
        for chapter in self.report.chapters:
            start = len(self.made)
            self.heading(chapter.id, self.layout.chapter)
            for section in chapter.sections:
                self.heading(section.id, self.layout.chapter)
                self._blocks(section.blocks)
            self._new_page(start)

    def _new_page(self, start: int) -> None:
        if start:
            self.made[start] = self.made[start].replace('pageBreak="0"', 'pageBreak="1"', 1)

    def _blocks(self, blocks: Sequence[Block]) -> None:
        for block in blocks:
            if isinstance(block, Paragraph):
                self.paragraph(block, self.body)
                continue
            if block.id not in self.numbered.captions:
                raise RenderRejected("번호 결과가 이 보고서의 것이 아닙니다.")
            self.marks.append((("object", block.id), len(self.made)))
            if isinstance(block, TableBlock):
                self._table(block)
            else:
                self._figure(block)
            self._after(block.notes, block.refs)

    def _after(self, notes: Sequence[str], refs: Sequence[Ref]) -> None:
        for note in notes:
            if note.strip():
                self.put(self.text(note), self.note)
        source = report_notices.citation(refs, self._refs)
        if source:
            self.put(f"자료 : {source}", self.note)
        self.found.unsourced += bool(refs) and not source

    def _table(self, block: TableBlock) -> None:
        caption = self.text(self.numbered.captions[block.id])
        name = self.numbered.inline[block.id]
        grid = _report_table.place(block.rows)
        above = self.layout.captions.table_position == "above"
        if not grid.cols:
            self.found.blanks.append(name)
            self.put(caption, self.caption)
            return
        margin = CELL_MARGIN
        narrow = self.width // grid.cols
        if narrow < 3 * margin[0]:  # 칸이 좁으면 여백을 줄여 글자가 들어갈 자리를 남긴다
            margin = (max(narrow // 8, 28), margin[1])
        if grid.cols > MAX_COLUMNS:
            self._table_as_text(block, caption, above)
            self.found.wide_tables.append(name)
            return
        if grid.fixed:
            self.found.fixed_tables.append(name)
        least = min(hu(MIN_COLUMN_MM), narrow)
        widths = _report_table.widths(grid, self.width, least)
        looks = {a: self.look(self.layout.body, align=a) for a in ("left", "center", "right")}
        looks["justify"] = looks["left"]
        cells = [
            Cell(
                p.row, p.col, p.row_span, p.col_span,
                tuple(self.text(x) for x in clean(p.cell.text).split("\n")),
                looks[p.cell.align], fill=p.cell.header, head=p.row < grid.head_rows,
            )
            for p in grid.cells
        ]  # fmt: skip
        self.add(self.w.table(cells, grid.rows, widths, self.object, caption=caption,
                              caption_look=self.caption, above=above, line_height=self.line,
                              margin=margin))  # fmt: skip

    def _table_as_text(self, block: TableBlock, caption: str, above: bool) -> None:
        if above:
            self.put(caption, self.caption)
        for row in block.rows:
            self.put(
                " | ".join(self.text(clean(c.text)).replace("\n", " ") for c in row), self.note
            )
        if not above:
            self.put(caption, self.caption)

    def _picture(self, sha: str) -> Picture | None:
        if sha in self.pictures:
            return self.pictures[sha]
        if sha in self._broken_images or sha not in self.images:
            return None
        try:
            data = strip_metadata(self.images[sha])
            with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as opened:
                ext = "png" if opened.format == "PNG" else "jpg"
                width, height = opened.size
                if width * height > MAX_PIXELS:
                    raise ValueError("그림이 너무 큽니다.")
                opened.verify()
        except Exception:  # noqa: BLE001 — 못 여는 그림은 제목만 넣고 알린다
            self._broken_images.add(sha)
            return None
        made = Picture(f"BIN{len(self.pictures) + 1:04d}", ext, data, width, height)
        self.pictures[sha] = made
        return made

    def _figure(self, block: FigureBlock) -> None:
        caption = self.text(self.numbered.captions[block.id])
        above = self.layout.captions.figure_position == "above"
        picture = self._picture(block.image) if block.image else None
        if picture is None:
            self.found.missing.append(self.numbered.inline[block.id])
            self.put(caption, self.caption)
            return
        ratio = picture.height_px / picture.width_px
        # 파일에 적힌 크기를 모르면 본문 폭, 작은 그림은 화면 해상도(96dpi) 크기까지만
        width = hu(block.width_mm) if block.width_mm else picture.width_px * 75
        height = hu(block.height_mm) if block.width_mm and block.height_mm else round(width * ratio)
        room = min(self.width / max(width, 1), self.height * FIGURE_ROOM / max(height, 1), 1)
        if room < 1:
            self.found.shrunk += bool(block.width_mm)
            width, height = round(width * room), round(height * room)
        self.add(self.w.picture(picture.name, max(width, 1), max(height, 1), self.object,
                                caption=caption, caption_look=self.caption, above=above,
                                room=self.width))  # fmt: skip

    # ── 뒤붙이 ────────────────────────────────────────────
    def _references(self, part: Component) -> None:
        self.title(part)
        hang = round(self.layout.body.size_pt * 200)
        look = self.look(self.layout.body, left=hang, intent=-hang)
        lines = report_layout.ordered_references(self.report.references)
        for n, ref in enumerate(lines, 1):
            number = self.layout.reference_number.format(n=n)
            self.put(f"{number} {self.text(ref.text.strip())}", look)
        if not lines:
            self.blank(part.title, self.body)

    def _practical(self, part: Component) -> None:
        self.title(part)
        look, before = self.look(part.text_style), len(self.made)
        for p in self.report.practical:
            self.paragraph(p, look)
        if len(self.made) == before:
            self.blank(part.title, look)

    def _participation(self, part: Component) -> None:
        self.title(part)
        people = self.report.front.participation
        rows = [("연구원", "참여내역", "비고"), *((p.name, p.part, p.note) for p in people)]
        if not people:
            self.found.blanks.append(part.title)
            rows.append(("", "", ""))
        center, left = self.look(part.text_style, align="center"), self.look(part.text_style)
        cells = [
            Cell(r, c, 1, 1, tuple(self.text(x) for x in clean(v).split("\n")),
                 left if r and c == 1 else center, fill=r == 0, head=r == 0)
            for r, row in enumerate(rows)
            for c, v in enumerate(row)
        ]  # fmt: skip
        quarter = self.width // 4
        self.add(self.w.table(cells, len(rows), [quarter, self.width - 2 * quarter, quarter],
                              self.object, line_height=self.line))  # fmt: skip

    def _appendices(self, part: Component) -> None:
        if not self.report.appendices:
            self.title(part)
            self.put("", self.body)
        for appendix in self.report.appendices:
            start = len(self.made)
            self.heading(appendix.id, self.layout.appendix)
            self._blocks(appendix.blocks)
            self._new_page(start)

    def _colophon(self, part: Component) -> None:
        self.title(part)
        front, look = self.report.front, self.look(part.text_style)
        if part.notes:
            lines = tuple(self.text(x) for x in part.notes)
            self._grid([[(lines, 1)]], look, 1)
        else:
            self.found.fixed_text.append("발행인 등의 주의사항")
        cover = self.layout.cover
        self._grid(
            [[((self.text(f"{label} {value}".strip()),), 1)] for label, value in (
                (cover.registration_label, front.registration_no),
                (cover.classification_label, front.classification_no),
            )],
            self.look(part.text_style, align="center"), 1,
        )  # fmt: skip
        self.put(self.text(front.title), self.look(part.item_style, align="center", gap=True))
        for f in part.fields:
            value = report_layout.field_value(self.report, f.source)
            if not value.strip():
                self.found.blanks.append(f.label)
            self.put(f"{f.label} : {self.text(value)}".rstrip(), look)

    def _grid(self, rows: Sequence[Sequence[tuple[tuple[str, ...], int]]], look: Look,
              cols: int) -> None:  # fmt: skip
        cells = []
        for r, row in enumerate(rows):
            c = 0
            for lines, span in row:
                cells.append(Cell(r, c, 1, span, lines, look))
                c += span
        each = [self.width // cols] * cols
        each[-1] += self.width - sum(each)
        self.add(self.w.table(cells, len(rows), each, self.object, line_height=self.line))

    def _bibliographic(self, part: Component) -> None:
        self.title(part)
        cells: dict[str, tuple[str, ...]] = {}
        n, before = 0, ""
        for key, label, value in report_layout.bibliographic(self.report, self.layout):
            base = _PAIR.sub("", label)
            n += base != before or base == label
            before = base
            if not value.strip():
                self.found.blanks.append(label)
            lines = [self.text(x) for x in clean(value).split("\n") if x.strip()]
            cells[key] = (f"({n}) {label}", *lines)
        rows = [[key for key in row if key in cells] for row in _BIB_ROWS]
        placed = {key for row in rows for key in row}
        rows += [[key] for key in cells if key not in placed]
        self._grid(
            [[(cells[key], _BIB_COLUMNS // len(row)) for key in row] for row in rows if row],
            self.look(part.text_style), _BIB_COLUMNS,
        )  # fmt: skip
