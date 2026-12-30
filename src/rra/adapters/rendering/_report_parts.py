"""구성마다의 내용 (ADR 0138) — `FinalReport` 의 값을 설정 `layout` 의 크기·차례로 단락 XML 로.

아무것도 지어내지 않는다. 값이 없으면 자리만 두고 이름을 모아 알린다. 번호·제목의 글은 모두
`report_layout.number` 의 결과에서 온다 — 화면과 같은 글이다.
"""

from __future__ import annotations

import io
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from PIL import Image, ImageChops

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

MAX_PIXELS = 60_000_000  # 그림 하나의 화소 — 이보다 크면 풀다가 메모리가 모자랄 수 있다
FIRST_HEADING_ID = 100  # 목차에 드는 제목 단락의 번호 — 차례의 링크가 가리킨다
ESTIMATE_LINE = 2000  # 쪽을 어림할 때 한 줄로 두는 글자 수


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
    tight: list[str] = field(default_factory=list)  # 표지의 자리보다 긴 글
    spine: bool = False
    small_title: bool = False
    fonts: list[str] = field(default_factory=list)


class Pictures:
    """받은 그림 바이트 → 파일에 넣을 그림. 한 번 열어 본 결과를 두 번의 조립이 함께 쓴다."""

    def __init__(self, images: Mapping[str, bytes]):
        self._images = images
        self._opened: dict[str, Picture | None] = {}

    def get(self, sha: str) -> Picture | None:
        """넣을 수 없는 그림(없음·깨짐·너무 큼)이면 None."""
        if sha not in self._opened:
            name = f"BIN{len(self.used) + 1:04d}"
            self._opened[sha] = _open(self._images[sha], name) if sha in self._images else None
        return self._opened[sha]

    @property
    def used(self) -> list[Picture]:
        return [p for p in self._opened.values() if p is not None]


def _open(raw: bytes, name: str) -> Picture | None:
    try:
        data = strip_metadata(raw)
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as opened:
            ext = "png" if opened.format == "PNG" else "jpg"
            width, height = opened.size
            if width * height > MAX_PIXELS:
                return None
            opened.verify()
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as opened:
            opened.load()  # 화소까지 읽어야 잘린 파일이 드러난다
            if ext == "jpg" and _cut_short(data, opened):
                return None
    except Exception:  # noqa: BLE001 — 못 여는 그림은 제목만 넣고 알린다
        return None
    return Picture(name, ext, data, width, height)


def _cut_short(data: bytes, whole: Image.Image) -> bool:
    """끝 표식은 있으나 화소가 모자란 JPEG — 읽는 쪽이 말없이 회색으로 채운다. 끝 표식 앞에
    군더더기를 넣어 보면, 온전한 그림은 그대로이고 모자란 그림은 달라진다."""
    at = data.rfind(b"\xff\xd9")
    more = data[:at] + b"\x5a\xa5\x3c\xc3" * 64 + data[at:]
    with Image.open(io.BytesIO(more), formats=("JPEG",)) as opened:
        return ImageChops.difference(whole, opened).getbbox() is not None


class Parts:
    """구성 하나씩 만든다. 목차에 쪽을 적으려고 제목·표·그림의 자리를 `marks` 에 둔다."""

    def __init__(self, report: FinalReport, layout: ReportLayout, numbered: Numbered,
                 pictures: Pictures, labels: Mapping[object, str] | None):  # fmt: skip
        """`labels` 는 목차의 줄 → 쪽 번호. None 이면 쪽을 어림하려고 만드는 파일이다."""
        self.report, self.layout, self.numbered = report, layout, numbered
        self.pictures, self.labels = pictures, labels or {}
        self.found = Findings()
        self.marks: list[tuple[object, int]] = []  # (줄, 이 구성에서 몇 번째 단락)
        self.made: list[str] = []
        self._headings: Iterator[tuple[int, TocLine]] = iter(enumerate(numbered.toc))
        self._refs = report_notices.reference_numbers(report.references)
        cover = layout.cover
        self.shapes = Shapes(
            blank_header(),
            (
                layout.font,
                cover.font,
                cover.title_font,
                *([cover.spine.font] if cover.spine.enabled else []),
            ),
        )
        self.found.fonts = list(self.shapes.fonts)
        self.w = Writer(self.shapes, head_fill=layout.tables.head_color,
                        line_limit=ESTIMATE_LINE if labels is None else 0)  # fmt: skip
        self.width = hu(layout.page.text_width_mm)
        self.height = hu(layout.page.text_height_mm)
        self.body = self.look(layout.body)
        self._define_styles()

    # ── 모양 ──────────────────────────────────────────────
    def look(self, style: TextStyle, *, align: str = "", outline: int = 0, keep: bool = False,
             left: int = 0, intent: int = 0, right_tab: bool = False, number: str = "1",
             gap: bool = False) -> Look:  # fmt: skip
        size, gaps = round(style.size_pt * 100), self.layout.spacing
        para = Para(
            align or style.align, self.layout.line_spacing_percent, left, intent,
            round(size * gaps.heading_before) if gap else 0,
            round(size * gaps.heading_after) if gap else 0, keep, outline, right_tab,
        )  # fmt: skip
        bold = style.weight == "bold"
        char = self.shapes.char(style.size_pt, bold=bold, font=self.layout.font)
        heavy = char if bold else self.shapes.char(style.size_pt, bold=True, font=self.layout.font)
        return Look(self.shapes.para(para), char, number, heavy)

    def _define_styles(self) -> None:
        layout, style = self.layout, self.shapes.style
        style("Body", "본문", self.body)
        self.outlines: list[Look] = []  # 깊이 0(장) ~ : 개요 1 ~
        self.unlisted: list[Look] = []  # 목차에 들지 않는 구성의 같은 제목 — 개요가 아니다
        for depth, wanted in enumerate((layout.chapter, *layout.sections)):
            indent = getattr(wanted, "indent_spaces", 0) * round(wanted.size_pt * 50)
            made = self.look(wanted, outline=depth + 1, keep=True, left=indent, gap=True)
            number = style(f"Outline {depth + 1}", f"개요 {depth + 1}", made)
            self.outlines.append(Look(made.para, made.char, number, made.bold))
            self.unlisted.append(self.look(wanted, keep=True, left=indent, gap=True))
        self.toc_looks: list[Look] = []
        self.indent = hu(layout.spacing.toc_indent_mm)
        for depth in range(len(self.outlines)):
            made = self.look(layout.body, left=depth * self.indent, right_tab=True)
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
        """구성의 제목과 늘 적는 글(`notes`)."""
        if part.in_toc and part.body not in ("chapters", "appendices"):
            self.heading(part.key, part.title_style)
        else:
            self.put(part.title, self.look(part.title_style, keep=True, gap=True))
        if part.body != "colophon":  # 발행인 등의 글은 상자 안에 적는다
            self.fixed(part)

    def fixed(self, part: Component) -> None:
        for line in part.notes:
            self.put(self.text(line), self.look(part.text_style))

    def inner(self, part: Component, wanted: str, style: TextStyle) -> None:
        """장·절·부록의 제목."""
        if part.in_toc:
            self.heading(wanted, style)
            return
        if wanted not in self.numbered.headings:
            raise RenderRejected("번호 결과가 이 보고서의 것이 아닙니다.")
        depth = self.numbered.depths.get(wanted, 0)
        look = self.unlisted[min(depth, len(self.unlisted) - 1)]
        if depth == 0:
            look = self.look(style, keep=True, gap=True)
        self.put(self.text(self.numbered.headings[wanted]), look)

    def paragraph(self, p: Paragraph, look: Look) -> None:
        text = self.text(p.text)
        if not text.strip():
            return
        pieces = segments(text, [self.text(b) for b in p.bold])
        if p.quote:
            source = report_notices.citation(p.refs, self._refs).text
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
        self._drawn(_report_cover.draw(self.w, self.report, self.layout, colored=True,
                                       text=self.text, notes=part.notes))  # fmt: skip
        if self.layout.cover.spine.enabled:
            self._drawn(_report_cover.spine(self.w, self.report, self.layout, self.text), True)
            self.found.spine = True

    def _inner_cover(self, part: Component) -> None:
        self._drawn(_report_cover.draw(self.w, self.report, self.layout, colored=False,
                                       text=self.text, notes=part.notes))  # fmt: skip

    def _drawn(self, cover: _report_cover.Cover, new_page: bool = False) -> None:
        self.found.blanks += cover.blanks
        self.found.tight += cover.tight
        self.found.small_title |= cover.small_title
        run = f'<hp:run charPrIDRef="{self.body.char}">{cover.shapes}</hp:run>'
        self.add(self.w.raw(run, self.body, new_page=new_page))

    def _lines(self, part: Component) -> None:
        """칸을 한 줄씩 — 줄의 글과 차례는 규칙이 정한다."""
        for line in report_layout.field_lines(self.report, part):
            if line.blank:
                self.found.blanks.append(line.blank)
            align = line.align or part.text_style.align
            look = self.look(part.text_style, align=align, gap=bool(line.align))
            self.put(self.text(line.text), look)

    def _submission(self, part: Component) -> None:
        self.title(part)
        if not part.notes:
            self.found.fixed_text.append(part.title)
        self._lines(part)

    def _fields(self, part: Component) -> None:
        self.title(part)
        item = self.look(part.item_style, keep=True, gap=True)
        look = self.look(part.text_style)
        for title, f in zip(report_layout.item_titles(part), part.fields, strict=True):
            self.put(title, item)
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
        self._fields(part)

    # ── 차례 ──────────────────────────────────────────────
    def _entries(self, lines: Sequence[tuple[object, str, int, int]]) -> list[TocEntry]:
        out = []
        for mark, text, depth, target in lines:
            look = self.toc_looks[min(depth, len(self.toc_looks) - 1)]
            page = self.labels.get(mark, "")
            em = self.shapes.sizes[look.char]
            used = sum(char_width(c) for c in text + page) * em
            tab = round(self.width - depth * self.indent - used)
            out.append(TocEntry(text, page, look, tab, target))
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
        else:
            self.fixed(part)
        for i, chapter in enumerate(self.report.chapters):
            start = len(self.made)
            self.inner(part, chapter.id, self.layout.chapter)
            for section in chapter.sections:
                self.inner(part, section.id, self.layout.chapter)
                self._blocks(section.blocks)
            self._new_page(start if i else 0)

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
        source = report_notices.citation(refs, self._refs).text
        if source:
            self.put(self.layout.captions.source_line.format(source=source), self.note)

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
        if grid.cols > self.layout.tables.max_columns:
            self._table_as_text(block, caption, above)
            self.found.wide_tables.append(name)
            return
        if grid.fixed:
            self.found.fixed_tables.append(name)
        least = min(hu(self.layout.tables.min_column_mm), narrow)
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
                              caption_look=self.caption, above=above,
                              spacing=self.layout.line_spacing_percent, margin=margin))  # fmt: skip

    def _table_as_text(self, block: TableBlock, caption: str, above: bool) -> None:
        if above:
            self.put(caption, self.caption)
        for row in block.rows:
            self.put(
                " | ".join(self.text(clean(c.text)).replace("\n", " ") for c in row), self.note
            )
        if not above:
            self.put(caption, self.caption)

    def _figure(self, block: FigureBlock) -> None:
        caption = self.text(self.numbered.captions[block.id])
        above = self.layout.captions.figure_position == "above"
        picture = self.pictures.get(block.image) if block.image else None
        if picture is None:
            self.found.missing.append(self.numbered.inline[block.id])
            self.put(caption, self.caption)
            return
        ratio = picture.height_px / picture.width_px
        # 파일에 적힌 크기를 모르면 본문 폭, 작은 그림은 화면 해상도(96dpi) 크기까지만
        width = hu(block.width_mm) if block.width_mm else picture.width_px * 75
        height = hu(block.height_mm) if block.width_mm and block.height_mm else round(width * ratio)
        highest = self.height * self.layout.figure_height_ratio
        room = min(self.width / max(width, 1), highest / max(height, 1), 1)
        if room < 1:
            self.found.shrunk += bool(block.width_mm)
            width, height = round(width * room), round(height * room)
        self.add(self.w.picture(picture.name, max(width, 1), max(height, 1), self.object,
                                caption=caption, caption_look=self.caption, above=above,
                                room=self.width))  # fmt: skip

    # ── 뒤붙이 ────────────────────────────────────────────
    def _references(self, part: Component) -> None:
        self.title(part)
        hang = round(self.layout.body.size_pt * 100 * self.layout.spacing.reference_hang)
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
        rows = [part.columns, *((p.name, p.part, p.note) for p in people)]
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
                              self.object, spacing=self.layout.line_spacing_percent))  # fmt: skip

    def _appendices(self, part: Component) -> None:
        self.title(part)
        if not self.report.appendices:
            self.put("", self.body)
        for i, appendix in enumerate(self.report.appendices):
            start = len(self.made)
            self.inner(part, appendix.id, self.layout.appendix)
            self._blocks(appendix.blocks)
            self._new_page(start if i else 0)  # 첫 부록은 "부록" 제목 바로 아래

    def _colophon(self, part: Component) -> None:
        self.title(part)
        look, center = self.look(part.text_style), self.look(part.text_style, align="center")
        if part.notes:
            self._grid([[(tuple(self.text(x) for x in part.notes), 1)]], look, 1)
        else:
            self.found.fixed_text.append(part.title)
        lines = report_layout.number_box(self.report, self.layout.cover)
        self._grid([[((self.text(x.text),), 1)] for x in lines], center, 1,
                   boxed=[x.boxed for x in lines])  # fmt: skip
        self.put(self.text(self.report.front.title),
                 self.look(part.item_style, align="center", gap=True))  # fmt: skip
        self._lines(part)

    def _grid(self, rows: Sequence[Sequence[tuple[tuple[str, ...], int]]], look: Look, cols: int,
              boxed: Sequence[bool] = ()) -> None:  # fmt: skip
        """(칸의 글, 차지하는 열 수)의 표. `boxed` 가 있으면 참인 줄에만 테두리를 긋는다."""
        cells = []
        for r, row in enumerate(rows):
            c = 0
            for lines, span in row:
                cells.append(Cell(r, c, 1, span, lines, look, line=not boxed or boxed[r]))
                c += span
        each = [self.width // cols] * cols
        each[-1] += self.width - sum(each)
        self.add(self.w.table(cells, len(rows), each, self.object,
                              spacing=self.layout.line_spacing_percent))  # fmt: skip

    def _bibliographic(self, part: Component) -> None:
        self.title(part)
        cells: dict[str, tuple[str, ...]] = {}
        for key, label, value in report_layout.bibliographic(self.report, self.layout):
            if not value.strip():
                self.found.blanks.append(label)
            lines = [self.text(x) for x in clean(value).split("\n") if x.strip()]
            cells[key] = (label, *lines)
        rows = report_layout.bibliographic_rows(self.layout)
        if not rows:
            self.put("", self.body)
            return
        cols = math.lcm(*(len(row) for row in rows))
        self._grid([[(cells[key], cols // len(row)) for key in row] for row in rows],
                   self.look(part.text_style), cols)  # fmt: skip
