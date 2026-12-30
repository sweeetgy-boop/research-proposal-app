"""겉표지·속표지·책등의 도형 (ADR 0138) — 자리·색·크기는 모두 설정 `layout.cover`.

색 띠·원·상자를 종이의 자리에 놓는 도형으로 그린다. 그림 파일을 쓰지 않는다. 로고는 넣지 않고 자리만
점선 상자로 둔다. 속표지는 같은 자리에 색과 분야 꼬리표 없이 그린다. 자리보다 긴 글은 자르지 않고
이름을 모아 알린다.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from rra.adapters.rendering._report_xml import Look, Para, Writer, hu
from rra.adapters.rendering.hwpx_layout import wrap
from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_settings import CoverSettings, ReportLayout, TextStyle
from rra.domain.rules import report_layout

BLACK = "#000000"


@dataclass
class Cover:
    shapes: str = ""
    blanks: list[str] = field(default_factory=list)
    tight: list[str] = field(default_factory=list)  # 자리보다 긴 글의 이름
    small_title: bool = False


def text_height(text: str, size_pt: float, spacing: int, width: int) -> float:
    """폭 `width` 에 놓은 글의 높이(HWPUNIT)."""
    em = size_pt * 100
    lines = len(wrap(text, [em] * len(text), width, width, keep_word=True))
    return em + (lines - 1) * em * spacing / 100


def fitted_title(text: str, cfg: CoverSettings, width: int, height: int) -> float:
    """상자에 들어가는 제목 글자 크기 — 설정 크기에서 1pt 씩 `title_min_pt` 까지 줄인다."""
    size, least = cfg.title_style.size_pt, min(cfg.title_min_pt, cfg.title_style.size_pt)
    room = height / cfg.text_room
    steps = [size, *(s for i in range(1, math.ceil(size)) if (s := size - i) > least), least]
    low, high = 0, len(steps) - 1  # 작을수록 들어가기 쉽다 — 들어가는 첫 크기를 반씩 좁혀 찾는다
    while low < high:
        mid = (low + high) // 2
        if text_height(text, steps[mid], cfg.line_spacing_percent, width) <= room:
            high = mid
        else:
            low = mid + 1
    return steps[low]


class _Board:
    """도형을 놓는 자리 하나(종이 한 장)."""

    def __init__(self, w: Writer, layout: ReportLayout, text: Callable[[str], str]):
        self.w, self.layout, self.cfg, self.text = w, layout, layout.cover, text
        self.made = Cover()

    def look(self, style: TextStyle, color: str, size: float | None = None, font: str = "") -> Look:
        char = self.w.shapes.char(
            size or style.size_pt, bold=style.weight == "bold", color=color,
            font=font or self.cfg.font or self.layout.font,
        )  # fmt: skip
        para = self.w.shapes.para(Para(style.align, self.cfg.line_spacing_percent))
        return Look(para, char)

    def shape(self, kind: str, x: float, y: float, width: float, height: float,
              **more: object) -> None:  # fmt: skip
        where = (hu(x), hu(y), hu(width), hu(height))
        self.made.shapes += self.w.shape(kind, where, **more)  # type: ignore[arg-type]

    def value(self, label: str, found: str) -> str:
        if not found.strip():
            self.made.blanks.append(label)
        return self.text(found)

    def words(self, name: str, lines: Sequence[str], style: TextStyle, color: str, x: float,
              y: float, width: float, height: float, *, font: str = "", size: float | None = None,
              pad: float = 0, down: bool = False, **more: object) -> None:  # fmt: skip
        """글상자. 글이 자리보다 크면 `name` 을 알린다."""
        along, across = hu(height if down else width - pad), hu(width if down else height)
        spacing = self.cfg.line_spacing_percent
        used = sum(text_height(line, size or style.size_pt, spacing, along)
                   for line in lines)  # fmt: skip
        if used * self.cfg.text_room > across:
            self.made.tight.append(name)
        self.shape("rect", x, y, width, height, lines=list(lines), down=down, pad=hu(pad),
                   look=self.look(style, color, size, font), **more)  # fmt: skip

    def line_mm(self, style: TextStyle) -> float:
        return style.size_pt * 25.4 / 72 * self.cfg.line_spacing_percent / 100 * self.cfg.text_room


def draw(w: Writer, report: FinalReport, layout: ReportLayout, *, colored: bool,
         text: Callable[[str], str], notes: Sequence[str] = ()) -> Cover:  # fmt: skip
    cfg, front = layout.cover, report.front
    g, page = cfg.geometry, layout.page
    fill = cfg.colors.get(report.field, "") if colored else ""
    ink = cfg.band_text_color if fill else BLACK  # 색 띠가 없으면 흰 글씨가 보이지 않는다
    band = g.band_height_mm
    board = _Board(w, layout, text)
    if fill:
        board.shape("rect", 0, 0, page.width_mm, band, fill=fill, behind=True)
        label = cfg.field_labels.get(report.field, "")
        if label:
            board.words(label, [label], cfg.label_style, cfg.band_text_color, g.label_left_mm,
                        g.label_top_mm, g.label_width_mm, g.label_height_mm,
                        fill=cfg.label_color, pad=cfg.label_padding_mm)  # fmt: skip
    for i, row in enumerate(report_layout.number_box(report, cfg)):
        if row.blank:
            board.made.blanks.append(row.blank)
        name = (cfg.registration_label, cfg.classification_label)[i - 1] if row.boxed else row.text
        board.words(name, [text(row.text)], cfg.number_box_style, ink, g.number_left_mm,
                    g.number_top_mm + i * g.number_row_mm, g.number_width_mm, g.number_row_mm,
                    line=ink if row.boxed else "")  # fmt: skip
    vertical = cfg.vertical_text.get(report.field, "")
    if vertical:
        board.words(
            vertical, [vertical], cfg.vertical_style, ink, g.vertical_left_mm, g.vertical_top_mm,
            g.vertical_width_mm, g.vertical_height_mm, down=True,
        )  # fmt: skip
    for x, y in circles(cfg):
        board.shape("ellipse", x, y, cfg.circle_mm, cfg.circle_mm, line=ink,
                    fill=cfg.circle_color)  # fmt: skip

    left, wide = page.width_mm - g.right_mm - g.text_width_mm, g.text_width_mm
    high = board.line_mm(cfg.year_style)
    board.words(cfg.year_label, [board.value(cfg.year_label, front.year)], cfg.year_style, ink,
                left, band - g.year_bottom_mm - high, wide, high)  # fmt: skip
    top, high = band + g.department_top_mm, board.line_mm(cfg.department_style)
    department = board.value(cfg.department_label, front.department)
    board.words(cfg.department_label, [department], cfg.department_style, BLACK, left, top, wide,
                high)  # fmt: skip
    top += high
    logo_top = page.height_mm - g.logo_bottom_mm - g.logo_height_mm
    title = board.value(cfg.title_label, front.title)
    high = max(logo_top - top, 1)
    size = fitted_title(title, cfg, hu(wide), hu(high))
    board.made.small_title = size < cfg.title_style.size_pt
    board.words(cfg.title_label, [title], cfg.title_style, BLACK, left, top, wide, high,
                size=size, font=cfg.title_font)  # fmt: skip
    logo_left = page.width_mm - g.right_mm - g.logo_width_mm
    board.shape("rect", logo_left, logo_top, g.logo_width_mm, g.logo_height_mm,
                line=cfg.logo_line_color, dotted=True)  # fmt: skip
    if notes:  # 구성에 적어 둔 글 — 로고 왼쪽의 빈자리
        board.words(cfg.notes_label, [text(x) for x in notes], layout.body, BLACK, g.right_mm,
                    logo_top, logo_left - 2 * g.right_mm, page.height_mm - logo_top)  # fmt: skip
    return board.made


def spine(w: Writer, report: FinalReport, layout: ReportLayout,
          text: Callable[[str], str]) -> Cover:  # fmt: skip
    """책등 — 위에서부터 발간번호·과제명·로고 자리. 종이 가운데에 띠로 그린다."""
    cfg, s, front = layout.cover, layout.cover.spine, report.front
    board = _Board(w, layout, text)
    left = (layout.page.width_mm - s.width_mm) / 2
    font = s.font or cfg.font
    board.shape("rect", left, 0, s.width_mm, layout.page.height_mm, line=BLACK)
    for label, found, style, top, high in (
        (cfg.registration_label, front.registration_no, s.number_style, s.number_top_mm,
         s.number_height_mm),
        (cfg.title_label, front.title, s.title_style, s.title_top_mm, s.title_height_mm),
    ):  # fmt: skip
        name = cfg.spine_label.format(label=label)
        board.words(name, [board.value(label, found)], style, BLACK, left, top, s.width_mm,
                    high, font=font, down=True)  # fmt: skip
    logo_left = left + (s.width_mm - s.logo_width_mm) / 2
    board.shape("rect", logo_left, s.logo_top_mm, s.logo_width_mm, s.logo_height_mm,
                line=cfg.logo_line_color, dotted=True)  # fmt: skip
    return board.made


def circles(cfg: CoverSettings) -> list[tuple[float, float]]:
    """원의 왼쪽 위(mm) — 아랫줄부터 한 개씩 줄어드는 탑 모양(3개면 아래 2, 위 1).
    이웃한 원 사이는 어느 쪽으로나 `circle_gap_mm` 이다."""
    g, step = cfg.geometry, cfg.circle_mm + cfg.geometry.circle_gap_mm
    base = 0
    while base * (base + 1) // 2 < cfg.circles:
        base += 1
    out: list[tuple[float, float]] = []
    y = g.band_height_mm - g.circles_bottom_mm - cfg.circle_mm
    left = cfg.circles
    for row in range(base):
        n = min(base - row, left)
        x = g.circles_left_mm + step * row / 2
        out += [(x + step * i, y - step * row * math.sqrt(3) / 2) for i in range(n)]
        left -= n
    return out
