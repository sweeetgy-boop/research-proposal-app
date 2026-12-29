"""겉표지·속표지의 도형 (ADR 0138) — 자리·색·크기는 모두 설정 `layout.cover`.

색 띠·원·상자를 종이의 자리에 놓는 도형으로 그린다. 그림 파일을 쓰지 않는다. 로고는 넣지 않고 자리만
점선 상자로 둔다. 속표지는 같은 자리에 색과 분야 꼬리표 없이 그린다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from rra.adapters.rendering._report_xml import Look, Para, Writer, hu
from rra.adapters.rendering.hwpx_layout import char_width, wrap
from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_settings import CoverSettings, ReportLayout, TextStyle

BLACK = "#000000"
MIN_TITLE_PT = 14.0  # 제목은 이보다 작게 줄이지 않는다
_SLACK = 1.12  # 글상자의 줄 높이 여유


@dataclass
class Cover:
    shapes: str
    blanks: list[str] = field(default_factory=list)
    small_title: bool = False


def fitted_title(text: str, size_pt: float, spacing: int, width: int, height: int) -> float:
    """상자에 들어가는 제목 글자 크기 — 설정 크기에서 1pt 씩 줄인다."""
    size = size_pt
    while size > MIN_TITLE_PT:
        em = size * 100
        lines = len(wrap(text, [char_width(c) * em for c in text], width, width, keep_word=True))
        if lines * em * spacing / 100 * _SLACK <= height:
            break
        size = max(size - 1, MIN_TITLE_PT)
    return size


def draw(w: Writer, report: FinalReport, layout: ReportLayout, *, colored: bool,
         text: Callable[[str], str]) -> Cover:  # fmt: skip
    cfg, front = layout.cover, report.front
    g, page = cfg.geometry, layout.page
    fill = cfg.colors.get(report.field, "") if colored else ""
    ink = cfg.band_text_color if fill else BLACK  # 색 띠가 없으면 흰 글씨가 보이지 않는다
    band = g.band_height_mm
    out: list[str] = []
    blanks: list[str] = []

    def look(style: TextStyle, color: str, size: float | None = None, font: str = "") -> Look:
        char = w.shapes.char(size or style.size_pt, bold=style.weight == "bold", color=color,
                             font=font or cfg.font or layout.font)  # fmt: skip
        return Look(w.shapes.para(Para(style.align, cfg.line_spacing_percent)), char)

    def line_mm(style: TextStyle) -> float:
        return style.size_pt * 25.4 / 72 * cfg.line_spacing_percent / 100 * _SLACK

    def box(x: float, y: float, width: float, height: float) -> tuple[int, int, int, int]:
        return hu(x), hu(y), hu(width), hu(height)

    def value(label: str, found: str) -> str:
        if not found.strip():
            blanks.append(label)
        return text(found)

    if fill:
        out.append(w.shape("rect", box(0, 0, page.width_mm, band), fill=fill, behind=True))
        label = cfg.field_labels.get(report.field, "")
        if label:
            out.append(w.shape(
                "rect", box(g.label_left_mm, g.label_top_mm, g.label_width_mm, g.label_height_mm),
                fill=cfg.label_color, lines=[label],
                look=look(cfg.label_style, cfg.band_text_color),
            ))  # fmt: skip

    # 번호 상자 — 이름, 테두리 있는 두 칸, 보고서 종류
    small = look(cfg.number_box_style, ink)
    rows = (
        (cfg.number_title, False),
        (f"{cfg.registration_label} "
         f"{value(cfg.registration_label, front.registration_no)}".strip(), True),
        (f"{cfg.classification_label} "
         f"{value(cfg.classification_label, front.classification_no)}".strip(), True),
        (cfg.kind_labels.get(report.report_kind, ""), False),
    )  # fmt: skip
    for i, (words, lined) in enumerate(rows):
        where = box(g.number_left_mm, g.number_top_mm + i * g.number_row_mm, g.number_width_mm,
                    g.number_row_mm)  # fmt: skip
        out.append(w.shape("rect", where, line=ink if lined else "", lines=[words], look=small))

    vertical = cfg.vertical_text.get(report.field, "")
    if vertical:
        where = box(g.vertical_left_mm, g.vertical_top_mm, g.vertical_width_mm,
                    g.vertical_height_mm)  # fmt: skip
        out.append(w.shape("rect", where, lines=[vertical], look=look(cfg.vertical_style, ink),
                           down=True))  # fmt: skip
    out += [w.shape("ellipse", box(x, y, cfg.circle_mm, cfg.circle_mm), line=ink)
            for x, y in circles(cfg)]  # fmt: skip

    left = page.width_mm - g.right_mm - g.text_width_mm
    high = line_mm(cfg.year_style)
    year = value("생산년도", front.year)
    out.append(w.shape("rect", box(left, band - g.year_bottom_mm - high, g.text_width_mm, high),
                       lines=[year], look=look(cfg.year_style, ink)))  # fmt: skip
    top, high = band + g.department_top_mm, line_mm(cfg.department_style)
    department = value("부서명", front.department)
    out.append(w.shape("rect", box(left, top, g.text_width_mm, high), lines=[department],
                       look=look(cfg.department_style, BLACK)))  # fmt: skip
    top += high
    logo_top = page.height_mm - g.logo_bottom_mm - g.logo_height_mm
    title = value("제목", front.title)
    where = box(left, top, g.text_width_mm, max(logo_top - top, 1))
    size = fitted_title(title, cfg.title_style.size_pt, cfg.line_spacing_percent, where[2],
                        where[3])  # fmt: skip
    face = cfg.title_font or cfg.font
    out.append(w.shape("rect", where, lines=[title],
                       look=look(cfg.title_style, BLACK, size, face)))  # fmt: skip
    where = box(page.width_mm - g.right_mm - g.logo_width_mm, logo_top, g.logo_width_mm,
                g.logo_height_mm)  # fmt: skip
    out.append(w.shape("rect", where, line=cfg.logo_line_color, dotted=True))
    return Cover("".join(out), blanks, size < cfg.title_style.size_pt)


def circles(cfg: CoverSettings) -> list[tuple[float, float]]:
    """원의 왼쪽 위(mm) — 아랫줄부터 한 개씩 줄어드는 탑 모양(3개면 아래 2, 위 1)."""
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
        out += [(x + step * i, y - step * row) for i in range(n)]
        left -= n
    return out
