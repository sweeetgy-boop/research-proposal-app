"""PeriodicalPagesPort 구현 — 종이 한 부 → 쪽 HTML (ADR 0147).

화면 미리보기와 PDF 가 이 HTML 하나를 쓴다. 크기·여백은 `config/periodicals/pages.css`(견본의 값),
색은 색 묶음에서 온다. 글꼴·그림은 파일 안에 넣고(`data:`) 바깥 주소는 하나도 부르지 않는다 — CSP 도
함께 적는다. 글은 `esc` 를 거쳐서만 들어간다(보안 F).

넘침을 재는 표시: `data-slot`(칸 이름) · `data-line`(한 줄이어야 하는 글) · `data-fit`(칸보다
넓으면 안 되는 큰 글) · `data-end`(쪽 본문 —
아래끝이 바닥글을 넘으면 안 된다). 재는 것은 인쇄 어댑터다.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from rra.adapters.rendering import _periodical_text as T
from rra.adapters.rendering._periodical_big import BigNumbers
from rra.adapters.rendering._periodical_fields import field_pages, studies
from rra.adapters.rendering._periodical_fonts import FILES, PeriodicalFonts
from rra.adapters.rendering._periodical_html import (
    cover,
    data_uri,
    esc,
    glance,
    link,
    page,
    picture,
    said,
    sup,
    text_of,
    title,
)
from rra.adapters.rendering._periodical_look import css, inks
from rra.adapters.rendering._periodical_month import month_pages, source_pages
from rra.adapters.rendering._periodical_sources import SourceLines
from rra.adapters.rendering.periodical_svg import to_svg
from rra.domain.models.periodical_content import (
    LeadArticle,
    NewsRow,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Diagram
from rra.domain.models.periodical_sheet import PeriodicalSheet
from rra.domain.rules.periodical_drawing import draw, draw_field
from rra.domain.rules.periodical_fields import STUDIED

CSP = (
    "default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; "
    "base-uri 'none'; form-action 'none'"
)
_ASCII = "".join(map(chr, range(0x20, 0x7F))) + "←→옆으로밀어보기"  # pages.css 의 글까지


class PeriodicalPages:
    def __init__(self, fonts: PeriodicalFonts, css: Path):
        self._fonts, self._css = fonts, css

    def html(self, sheet: PeriodicalSheet, cover: bytes) -> str:
        """처음 부를 때 글꼴을 읽는다(1초 안팎) — 부르는 쪽이 스레드에서 부른다."""
        body = "".join(self._pages(sheet))
        return (
            '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
            f'<meta http-equiv="Content-Security-Policy" content="{CSP}">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{esc(T.running(sheet))} {esc(sheet.period_label)}</title>"
            f"<style>{self._faces(sheet, body)}{css(sheet.palette, sheet.strip)}"
            f".art{{background-image:url({picture(cover)})}}"
            f"{self._css.read_text('utf-8')}</style></head>"
            f'<body class="{sheet.kind}{_look(sheet)}">{body}</body></html>'
        )

    def missing(self, sheet: PeriodicalSheet) -> list[str]:
        """글꼴에 없어 찍을 수 없는 글자 (옛 한자·일본어 신자체·그림글자)."""
        return self._fonts.missing(text_of("".join(self._pages(sheet))))

    # ── 글꼴 ──────────────────────────────────────────────
    def _faces(self, sheet: PeriodicalSheet, body: str) -> str:
        every = "".join(sorted(set(_ASCII + text_of(body))))
        some = "".join(sorted(set(_ASCII + sheet.cover_subtitle)))
        out = []
        for family, weight in FILES:
            chars = some if weight == 500 else every
            data = data_uri("font/ttf", self._fonts.cut(family, weight, chars))
            out.append(f"@font-face{{font-family:'{family}';font-weight:{weight};src:url({data})}}")
        return "".join(out)

    # ── 쪽 ────────────────────────────────────────────────
    def _pages(self, sheet: PeriodicalSheet) -> list[str]:
        content = sheet.content
        look = self._css.read_text("utf-8")
        big = BigNumbers(self._fonts, look)
        lines = SourceLines(self._fonts, look)
        if not isinstance(content, WeeklyContent):
            return month_pages(sheet, content, self._svg, big, lines)
        front = [
            cover(sheet),
            page(sheet, 2, glance(sheet, content.highlights, big), top="under-strip", strip=True),
            page(sheet, 3, self._lead(sheet, content.lead, big)),
        ]
        if not sheet.fields:
            return [*front, page(sheet, 4, _news(sheet, content.news))]
        made = [*front, *field_pages(sheet, self._svg, big)]
        return [*made, *source_pages(sheet, lines, len(made) + 1)]

    def _lead(self, sheet: PeriodicalSheet, lead: LeadArticle, big: BigNumbers) -> str:
        value, unit = T.figure(lead.figure)
        field = T.field(sheet, lead.field)
        kicker = f"{T.LEAD} · {field}" if field else T.LEAD
        body = said(sheet, lead.body, lead.title.sources)
        out = [
            f'<div class="k">{esc(kicker)}</div>',
            f'<h2 class="se lead-title" data-slot="lead.title">{title(lead.title.text)}</h2>',
            f'<p class="lead-body" data-slot="lead.body">{body}</p>',
        ]
        if lead.diagram is not None:
            out.append(self._diagram(sheet, lead.diagram))
        left = right = ""
        if value or lead.figure_note:
            note = said(sheet, lead.figure_note, [lead.figure.item])
            less = " less" if big.less("fact", [(value, unit)]) else ""
            left = (
                f'<div class="fact" data-slot="lead.figure"><div class="se fact-value{less}"'
                f' data-fit>{esc(value)}<span class="fact-unit">{esc(unit)}</span>'
                f"</div><p>{note}</p></div>"
            )
        if lead.meaning.sentences:
            tag = "" if lead.meaning.checked else f'<span class="tag">{T.AI_TAG}</span>'
            right = (
                '<div class="meaning" data-slot="lead.meaning"><div class="meaning-title">'
                f"{esc(T.meaning_heading(sheet, lead.meaning))}{tag}</div>"
                f"<p>{said(sheet, lead.meaning.sentences)}</p></div>"
            )
        if box := studies(sheet, lead.research, "lead.research"):
            right = right or box
        if left or right:
            shape = "pair" if left and right else "pair one"
            out.append(f'<div class="{shape}">{left}{right}</div>')
        return "".join(out)

    def _svg(self, sheet: PeriodicalSheet, d: Diagram, *, dark: bool = False,
             field: bool = False) -> str:  # fmt: skip
        """`dark` 는 월간의 어두운 상자 안 — 상자의 안쪽 폭에 맞춰 그린다. `field` 는 분야 쪽."""
        if field:
            made = draw_field(d, self._fonts.width, low=sheet.layout == STUDIED)
        else:
            made = draw(d, self._fonts.width, 956.0 if dark else 1040.0)
        return to_svg(made, inks(sheet.palette, dark=dark), d.title)

    def _diagram(self, sheet: PeriodicalSheet, d: Diagram) -> str:
        svg = self._svg(sheet, d)
        caption = f' <span class="caption">{esc(d.caption)}</span>' if d.caption else ""
        under = f'<p class="condition">{esc(d.condition)}</p>' if d.condition else ""
        return (
            '<div class="card" data-slot="lead.diagram"><div class="card-title">'
            f"{esc(d.title)}{caption}{sup(T.mark(sheet, d.sources))}</div>{under}{svg}</div>"
        )


def _look(sheet: PeriodicalSheet) -> str:
    """분야마다 한 쪽인 모양의 이름 — `pages.css` 가 읽는다."""
    return (" each" if sheet.fields else "") + (" studied" if sheet.layout == STUDIED else "")


def _news(sheet: PeriodicalSheet, rows: Sequence[NewsRow]) -> str:
    out = [f'<h2 class="se news-title">{T.NEWS}</h2>']
    for row in rows:
        lane = T.lane(sheet, row)
        body = said(sheet, row.body, row.title.sources)
        under = f'<div class="lane">{esc(lane)}</div>' if lane else ""
        out.append(
            f'<div class="item" data-slot="news.{row.id}"><div><div class="field">'
            f"{esc(T.field(sheet, row.field))}</div>{under}</div>"
            f"<div><h3>{esc(row.title.text)}</h3><p>{body}</p></div></div>"
        )
    if sheet.gaps:
        lines = "".join(
            f"<div><b>{esc(g.label)}</b><span>{esc(g.text)}</span></div>" for g in sheet.gaps
        )
        out.append(f'<div class="gaps">{lines}</div>')
    if sheet.sources:
        lines = "".join(f"<div>[{s.number}] {link(s.text, s.url)}</div>" for s in sheet.sources)
        out.append(
            f'<div class="sources" data-slot="sources"><div class="sources-title">{T.SOURCES}'
            f"</div>{lines}</div>"
        )
    if sheet.notes:
        lines = " ".join(map(esc, sheet.notes))
        head = f"<b>{esc(sheet.notes_heading)}</b> " if sheet.notes_heading else ""
        out.append(f'<p class="notes" data-slot="notes">{head}{lines}</p>')
    return "".join(out)
