"""보고회 발표자료 PPTX (ADR 0105) — `SlidesRendererPort` 구현, python-pptx(MIT).

표준 꼴만 쓴다: 16:9, python-pptx 기본 틀의 "제목 슬라이드"·"제목만" 배치 + 글상자(글머리
목록) + 표.
- 표지: 과제명, "<보고회> 발표자료", "초안 — 내용을 확인한 뒤 쓰십시오", 근거 조항·구성 안내,
  발표자·부서 칸(빈칸 — 이름을 넣지 않는다).
- 내용 슬라이드: 제목, 글머리(없으면 자리 표시 문구), 표(문서 값 그대로), 발표자 노트(근거
  항목 이름).
- 글꼴: 번들 Pretendard 가 있으면 **이름만** 지정한다(글꼴 파일을 끼워 넣지 않는다). 없으면
  지정하지 않는다(보는 쪽 기본 글꼴).
- 그림 없음. 글은 다시 한 번 제어 문자를 지운다(XML 에 넣을 수 없는 글자) — `<&>` 는
  python-pptx(lxml)가 escape 한다.
"""

from __future__ import annotations

import io
import logging
import re

from rra.application.ports.slides_renderer import SlidesRenderFailed
from rra.domain.models.slides import DeckSlide, DeckText, SlideTable

logger = logging.getLogger("rra.slides")

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]")
_SPACES = re.compile(r"\s+")

# python-pptx 기본 틀의 배치 번호
_LAYOUT_TITLE = 0  # 제목 슬라이드
_LAYOUT_TITLE_ONLY = 5  # 제목만

_MAX_TABLE_COLS = 16


def _clean(text: object) -> str:
    out = _CONTROL.sub(" ", str(text or ""))
    return _SPACES.sub(" ", out).strip()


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
        frame.clear()
        frame.word_wrap = True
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
        self._set_text(shape.text_frame, [text], size=size, bold=True)

    def _box(self, slide, left, top, width, height, lines, *, size: float, bold: bool = False):
        box = slide.shapes.add_textbox(left, top, width, height)
        self._set_text(box.text_frame, lines, size=size, bold=bold)
        return box

    # ── 표 ──────────────────────────────────────────────
    def _table(self, slide, table: SlideTable, left, top, width, height) -> None:
        from pptx.util import Pt

        columns = [_clean(c) for c in table.columns][:_MAX_TABLE_COLS]
        rows = [[_clean(c) for c in r][: len(columns)] for r in table.rows]
        if not columns or not rows:
            return
        n_rows, n_cols = len(rows) + 1, len(columns)
        shape = slide.shapes.add_table(n_rows, n_cols, left, top, width, height)
        grid = shape.table
        size = 12 if n_cols <= 4 else 10 if n_cols <= 8 else 8
        for c, name in enumerate(columns):
            self._cell(grid.cell(0, c), name, size=size, bold=True)
        for r, row in enumerate(rows, start=1):
            for c in range(n_cols):
                self._cell(grid.cell(r, c), row[c] if c < len(row) else "", size=size)
        caption = _clean(table.title) + (" — 앞쪽 행만" if table.truncated else "")
        self._box(slide, left, top - Pt(26), width, Pt(24), [caption], size=11)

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

    def _content(self, prs, item: DeckSlide) -> None:
        from pptx.util import Inches

        slide = prs.slides.add_slide(prs.slide_layouts[_LAYOUT_TITLE_ONLY])
        self._title(slide, item.title)
        lines = [f"• {b}" for b in item.bullets] or ([item.placeholder] if item.placeholder else [])
        has_table = item.table is not None and item.table.rows
        body_h = Inches(2.3) if has_table else Inches(5.2)
        if lines:
            self._box(slide, Inches(0.8), Inches(1.6), Inches(11.7), body_h, lines, size=18)
        if has_table:
            top = Inches(4.3) if lines else Inches(2.0)
            self._table(slide, item.table, Inches(0.8), top, Inches(11.7), Inches(2.6))
        if item.notes:
            slide.notes_slide.notes_text_frame.text = _clean(item.notes)

    def render(self, deck: DeckText) -> bytes:
        try:
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError as exc:  # 운영 설치 묶음에 python-pptx 가 없다
            raise SlidesRenderFailed("python-pptx 가 설치되어 있지 않습니다.") from exc
        try:
            prs = Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
            prs.core_properties.title = _clean(deck.title)[:200]
            prs.core_properties.author = ""  # 사람 이름을 넣지 않는다
            prs.core_properties.last_modified_by = ""
            self._cover(prs, deck)
            for item in deck.slides:
                self._content(prs, item)
            out = io.BytesIO()
            prs.save(out)
        except SlidesRenderFailed:
            raise
        except Exception as exc:  # noqa: BLE001 — 내용은 로그에 남기지 않는다(종류만)
            logger.warning("slides.render_failed error=%s", type(exc).__name__)
            raise SlidesRenderFailed("발표자료 파일을 만들지 못했습니다.") from None
        return out.getvalue()
