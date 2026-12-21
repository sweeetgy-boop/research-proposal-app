"""보고회 발표자료 PPTX (ADR 0105) — `SlidesRendererPort` 구현, python-pptx(MIT).

표준 꼴만 쓴다: 16:9, python-pptx 기본 틀의 "제목 슬라이드"·"제목만" 배치 + 글상자(글머리
목록) + 표.
- 표지: 과제명, "<보고회> 발표자료", "초안 — 내용을 확인한 뒤 쓰십시오", 근거 조항·구성 안내,
  발표자·부서 칸(빈칸 — 이름을 넣지 않는다).
- 내용 슬라이드: 제목, 글머리(없으면 자리 표시 문구), 발표자 노트(근거 항목 이름).
- **표는 다음 장("<제목> (표)")으로 나눈다.** 한 장 높이를 넘으면 행을 여러 장으로(머리줄 반복) —
  값을 바꾸거나 열을 묶지 않는다. 표만 있는 참고 슬라이드는 그 장에 바로 표.
- 넘침: 글자 크기는 좌표 어림(`fit_size` — 글자 폭 1em·줄 높이 1.25em)으로 상자 안에 들어가는 가장
  큰 크기, 그리고 글상자에 `normAutofit`(보는 프로그램이 글자를 줄인다).
- 글꼴: 번들 Pretendard 가 있으면 **이름만** 지정한다(글꼴 파일을 끼워 넣지 않는다). 없으면
  지정하지 않는다(보는 쪽 기본 글꼴).
- 파일 정보: 작성자·설명(`dc:description`)·주제·키워드 비움, 만든·고친 시각 = 지금, app.xml 은
  슬라이드 수·형식만 맞춘 짧은 것으로 바꾼다(기본 틀의 낡은 값 없음).
- 그림 없음. 글은 다시 한 번 제어 문자·양방향 제어 문자·폭 없는 공백을 지운다 — `<&>` 는
  python-pptx(lxml)가 escape 한다.
"""

from __future__ import annotations

import io
import logging
import math
import re
import zipfile
from collections.abc import Sequence
from datetime import UTC, datetime

from rra.application.ports.slides_renderer import SlidesRendererUnavailable, SlidesRenderFailed
from rra.domain.models.slides import DeckSlide, DeckText

logger = logging.getLogger("rra.slides")

_CONTROL = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069"
    "\ufeff\ud800-\udfff\ufffe\uffff]"
)
_SPACES = re.compile(r"\s+")

# python-pptx 기본 틀의 배치 번호
_LAYOUT_TITLE = 0  # 제목 슬라이드
_LAYOUT_TITLE_ONLY = 5  # 제목만

_MAX_TABLE_COLS = 16

# 좌표(인치) — 16:9
SLIDE_W, SLIDE_H = 13.333, 7.5
BODY = (0.8, 1.6, 11.7, 5.4)  # 글머리 상자 (left, top, width, height)
TABLE_TOP = 1.95  # 표 장의 표 위치 (머리말 상자는 그 위)
TABLE_BOTTOM = 7.1
TEXT_SIZES: tuple[float, ...] = (18, 16, 14, 12, 11, 10, 9, 8)
LINE = 1.25  # 줄 높이 = 글자 크기 × 1.25
BOX_PAD_W, BOX_PAD_H = 0.2, 0.1  # 글상자 안쪽 여백 (좌우 합·위아래 합, python-pptx 기본)
CELL_PAD_W, CELL_PAD_H = 0.2, 0.1  # 표 칸 안쪽 여백


def _clean(text: object) -> str:
    out = _CONTROL.sub(" ", str(text or ""))
    return _SPACES.sub(" ", out).strip()


def _lines_needed(text: str, width_in: float, pt: float) -> int:
    """글 한 단락이 그 폭에서 차지하는 줄 수 어림 — 글자 하나 = 1em(한글 기준, 넉넉히)."""
    per_line = max(1, int(width_in / (pt / 72)))
    return max(1, math.ceil(len(text) / per_line))


def text_height(lines: Sequence[str], width_in: float, pt: float) -> float:
    """글상자에 단락들을 넣을 때의 높이 어림(인치, 안쪽 여백 포함)."""
    inner = width_in - BOX_PAD_W
    rows = sum(_lines_needed(t, inner, pt) for t in lines)
    return rows * pt / 72 * LINE + BOX_PAD_H


def fit_size(lines: Sequence[str], width_in: float, height_in: float) -> float:
    """상자 안에 들어가는 가장 큰 글자 크기(어림). 다 넘으면 가장 작은 크기."""
    for pt in TEXT_SIZES:
        if text_height(lines, width_in, pt) <= height_in:
            return pt
    return TEXT_SIZES[-1]


def table_size(n_cols: int) -> float:
    return 12 if n_cols <= 4 else 10 if n_cols <= 8 else 8


def row_height(cells: Sequence[str], width_in: float, pt: float) -> float:
    """표 한 행의 높이 어림 — 가장 긴 칸의 줄 수."""
    col_w = width_in / max(1, len(cells)) - CELL_PAD_W
    rows = max((_lines_needed(c, max(col_w, 0.2), pt) for c in cells), default=1)
    return rows * pt / 72 * LINE + CELL_PAD_H


def paginate(
    columns: Sequence[str], rows: Sequence[Sequence[str]], width_in: float, height_in: float
) -> list[list[list[str]]]:
    """표 행을 장마다 나눈다 — 머리줄 + 그 장의 행 높이 합이 height_in 을 넘지 않게(행 하나가
    혼자 넘으면 그 행만 한 장). 값은 그대로."""
    pt = table_size(len(columns))
    head = row_height(list(columns), width_in, pt)
    pages: list[list[list[str]]] = []
    page: list[list[str]] = []
    used = head
    for r in rows:
        h = row_height(list(r), width_in, pt)
        if page and used + h > height_in:
            pages.append(page)
            page, used = [], head
        page.append(list(r))
        used += h
    if page:
        pages.append(page)
    return pages


_APP_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
    'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
    "<TotalTime>0</TotalTime><PresentationFormat>Widescreen</PresentationFormat>"
    "<Slides>{slides}</Slides><Notes>{notes}</Notes><HiddenSlides>0</HiddenSlides>"
    "</Properties>"
)


def _rewrite_app_xml(data: bytes, slides: int, notes: int) -> bytes:
    """app.xml 을 슬라이드 수·형식만 맞춘 짧은 것으로 바꾼 파일."""
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            blob = src.read(info.filename)
            if info.filename == "docProps/app.xml":
                blob = _APP_XML.format(slides=slides, notes=notes).encode("utf-8")
            dst.writestr(info, blob)
    return out.getvalue()


class PptxSlidesRenderer:
    """`render(deck) -> bytes`. `font_name` 이 있으면 모든 글에 그 이름을 지정한다."""

    def __init__(self, *, font_name: str | None = None):
        self.font_name = font_name

    # ── 글 ──────────────────────────────────────────────
    def _font(self, run, *, size: float | None = None, bold: bool | None = None) -> None:
        from pptx.util import Pt

        if self.font_name:
            run.font.name = self.font_name
        if size is not None:
            run.font.size = Pt(size)
        if bold is not None:
            run.font.bold = bold

    def _set_text(self, frame, lines, *, size: float, bold: bool = False) -> None:
        from pptx.enum.text import MSO_AUTO_SIZE

        frame.clear()
        frame.word_wrap = True
        frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE  # normAutofit — 넘치면 보는 쪽이 줄인다
        first = True
        for line in lines:
            para = frame.paragraphs[0] if first else frame.add_paragraph()
            first = False
            run = para.add_run()
            run.text = _clean(line)
            self._font(run, size=size, bold=bold)

    def _title(self, slide, text: str, *, size: float = 28, top: float = 0.4) -> None:
        from pptx.util import Inches

        shape = slide.shapes.title
        if shape is None:
            return
        # 기본 틀의 자리는 4:3 기준 — 16:9 폭에 맞춰 다시 놓는다
        shape.left, shape.top = Inches(0.6), Inches(top)
        shape.width, shape.height = Inches(12.1), Inches(1.0)
        fitted = min(size, fit_size([_clean(text)], 12.1, 1.0))
        self._set_text(shape.text_frame, [text], size=fitted, bold=True)

    def _box(self, slide, left, top, width, height, lines, *, size: float, bold: bool = False):
        box = slide.shapes.add_textbox(left, top, width, height)
        self._set_text(box.text_frame, lines, size=size, bold=bold)
        return box

    # ── 표 ──────────────────────────────────────────────
    def _table(self, slide, columns: list[str], rows: list[list[str]], caption: str) -> None:
        from pptx.util import Inches

        left, width = BODY[0], BODY[2]
        n_cols = len(columns)
        size = table_size(n_cols)
        heights = [row_height(columns, width, size)] + [row_height(r, width, size) for r in rows]
        shape = slide.shapes.add_table(
            len(rows) + 1,
            n_cols,
            Inches(left),
            Inches(TABLE_TOP),
            Inches(width),
            Inches(sum(heights)),
        )
        grid = shape.table
        for i, h in enumerate(heights):
            grid.rows[i].height = Inches(h)
        for c, name in enumerate(columns):
            self._cell(grid.cell(0, c), name, size=size, bold=True)
        for r, row in enumerate(rows, start=1):
            for c in range(n_cols):
                self._cell(grid.cell(r, c), row[c] if c < len(row) else "", size=size)
        self._box(
            slide,
            Inches(left),
            Inches(TABLE_TOP - 0.4),
            Inches(width),
            Inches(0.35),
            [caption],
            size=11,
        )

    def _cell(self, cell, text: str, *, size: float, bold: bool = False) -> None:
        frame = cell.text_frame
        frame.clear()
        frame.word_wrap = True
        run = frame.paragraphs[0].add_run()
        run.text = text
        self._font(run, size=size, bold=bold)

    # ── 슬라이드 ────────────────────────────────────────
    def _cover(self, prs, deck: DeckText) -> None:
        from pptx.util import Inches

        slide = prs.slides.add_slide(prs.slide_layouts[_LAYOUT_TITLE])
        self._title(slide, deck.title, size=32, top=1.8)
        sub = next((p for p in slide.placeholders if p.placeholder_format.idx == 1), None)
        if sub is not None:
            sub.left, sub.top = Inches(0.6), Inches(3.1)
            sub.width, sub.height = Inches(12.1), Inches(0.8)
            self._set_text(sub.text_frame, [deck.subtitle], size=22)
        lines = [deck.notice, deck.order_note, *[f"{name}: " for name in deck.presenter_fields]]
        self._box(slide, Inches(1.0), Inches(5.6), Inches(11.3), Inches(1.6), lines, size=14)
        slide.notes_slide.notes_text_frame.text = _clean(deck.notice)

    def _notes(self, slide, text: str) -> None:
        if text:
            slide.notes_slide.notes_text_frame.text = _clean(text)

    def _content(self, prs, item: DeckSlide) -> None:
        from pptx.util import Inches

        lines = [f"• {_clean(b)}" for b in item.bullets]
        if not lines and item.placeholder:
            lines = [_clean(item.placeholder)]
        table = item.table if item.table is not None and item.table.rows else None
        if lines or table is None:
            slide = prs.slides.add_slide(prs.slide_layouts[_LAYOUT_TITLE_ONLY])
            self._title(slide, item.title)
            if lines:
                left, top, width, height = BODY
                size = fit_size(lines, width, height)
                self._box(
                    slide,
                    Inches(left),
                    Inches(top),
                    Inches(width),
                    Inches(height),
                    lines,
                    size=size,
                )
            self._notes(slide, item.notes)
        if table is None:
            return
        columns = [_clean(c) for c in table.columns][:_MAX_TABLE_COLS]
        rows = [[_clean(c) for c in r][: len(columns)] for r in table.rows]
        pages = paginate(columns, rows, BODY[2], TABLE_BOTTOM - TABLE_TOP)
        caption = _clean(table.title) + (" — 앞쪽 행만" if table.truncated else "")
        for n, page in enumerate(pages, start=1):
            slide = prs.slides.add_slide(prs.slide_layouts[_LAYOUT_TITLE_ONLY])
            if lines:
                suffix = " (표)" if len(pages) == 1 else f" (표 {n}/{len(pages)})"
            else:
                suffix = "" if len(pages) == 1 else f" ({n}/{len(pages)})"
            self._title(slide, f"{item.title}{suffix}")
            self._table(slide, columns, page, caption)
            self._notes(slide, item.notes)

    def render(self, deck: DeckText) -> bytes:
        try:
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError:  # 운영 설치 묶음에 python-pptx 가 없다 — 다시 시도해도 안 된다
            raise SlidesRendererUnavailable("python-pptx 가 설치되어 있지 않습니다.") from None
        try:
            prs = Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
            now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
            core = prs.core_properties
            core.title = _clean(deck.title)[:200]
            core.author = ""  # 사람 이름을 넣지 않는다
            core.last_modified_by = ""
            core.comments = ""  # dc:description (기본 틀의 "generated using …" 를 비운다)
            core.subject = ""
            core.keywords = ""
            core.category = ""
            core.revision = 1
            core.created = now
            core.modified = now
            self._cover(prs, deck)
            for item in deck.slides:
                self._content(prs, item)
            out = io.BytesIO()
            prs.save(out)
            count = len(prs.slides)
            data = _rewrite_app_xml(out.getvalue(), count, count)
        except SlidesRenderFailed:
            raise
        except Exception as exc:  # noqa: BLE001 — 내용은 로그에 남기지 않는다(종류만)
            logger.warning("slides.render_failed error=%s", type(exc).__name__)
            raise SlidesRenderFailed("발표자료 파일을 만들지 못했습니다.") from None
        return data
