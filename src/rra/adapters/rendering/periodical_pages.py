"""PeriodicalPagesPort 구현 — 종이 한 부 → 쪽 HTML (ADR 0147).

화면 미리보기와 PDF 가 이 HTML 하나를 쓴다. 크기·여백은 `config/periodicals/pages.css`(견본의 값),
색은 색 묶음에서 온다. 글꼴·그림은 파일 안에 넣고(`data:`) 바깥 주소는 하나도 부르지 않는다 — CSP 도
함께 적는다. 글은 `_e` 를 거쳐서만 들어간다(보안 F).

넘침을 재는 표시: `data-slot`(칸 이름) · `data-line`(한 줄이어야 하는 글) · `data-fit`(칸보다
넓으면 안 되는 큰 글) · `data-end`(쪽 본문 —
아래끝이 바닥글을 넘으면 안 된다). 재는 것은 인쇄 어댑터다.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Sequence
from html import escape, unescape
from pathlib import Path

from rra.adapters.rendering import _periodical_text as T
from rra.adapters.rendering._periodical_fonts import FILES, PeriodicalFonts
from rra.adapters.rendering._periodical_look import css, inks
from rra.adapters.rendering._report_xml import clean
from rra.adapters.rendering.image_clean import JPEG, strip_metadata
from rra.adapters.rendering.periodical_svg import to_svg
from rra.application.ports.periodical_print import PrintFailed
from rra.domain.models.periodical_content import (
    Highlight,
    LeadArticle,
    NewsRow,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Diagram
from rra.domain.models.periodical_sheet import PeriodicalSheet
from rra.domain.rules.periodical_drawing import draw

CSP = (
    "default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; "
    "base-uri 'none'; form-action 'none'"
)
_WEB = re.compile(r"https?://", re.I)
_TAG = re.compile(r"<[^>]*>")
_ASCII = "".join(map(chr, range(0x20, 0x7F)))


def _e(value: str) -> str:
    return escape(clean(value), quote=True)


def _data(kind: str, data: bytes) -> str:
    return f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}"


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
            f"<title>{_e(T.running(sheet))} {_e(sheet.period_label)}</title>"
            f"<style>{self._faces(sheet, body)}{css(sheet.palette, sheet.strip)}"
            f".art{{background-image:url({_picture(cover)})}}"
            f"{self._css.read_text('utf-8')}</style></head><body>{body}</body></html>"
        )

    def missing(self, sheet: PeriodicalSheet) -> list[str]:
        """글꼴에 없어 찍을 수 없는 글자 (옛 한자·일본어 신자체·그림글자)."""
        return self._fonts.missing(_text_of("".join(self._pages(sheet))))

    # ── 글꼴 ──────────────────────────────────────────────
    def _faces(self, sheet: PeriodicalSheet, body: str) -> str:
        every = "".join(sorted(set(_ASCII + _text_of(body))))
        some = "".join(sorted(set(_ASCII + sheet.cover_subtitle)))
        out = []
        for family, weight in FILES:
            chars = some if weight == 500 else every
            data = _data("font/ttf", self._fonts.cut(family, weight, chars))
            out.append(
                f"@font-face{{font-family:'{family}';font-weight:{weight};src:url({data})}}"
            )
        return "".join(out)

    # ── 쪽 ────────────────────────────────────────────────
    def _pages(self, sheet: PeriodicalSheet) -> list[str]:
        content = sheet.content
        if not isinstance(content, WeeklyContent):
            raise PrintFailed("월간 보고서의 쪽은 아직 만들 수 없습니다.")
        return [
            _cover(sheet),
            _page(sheet, 2, _glance(sheet, content.highlights), top="under-strip", strip=True),
            _page(sheet, 3, self._lead(sheet, content.lead)),
            _page(sheet, 4, _news(sheet, content.news)),
        ]

    def _lead(self, sheet: PeriodicalSheet, lead: LeadArticle) -> str:
        value, unit = T.figure(lead.figure)
        field = T.field(sheet, lead.field)
        kicker = f"{T.LEAD} · {field}" if field else T.LEAD
        body = _said(sheet, lead.body, lead.title.sources)
        out = [
            f'<div class="k">{_e(kicker)}</div>',
            f'<h2 class="se lead-title" data-slot="lead.title">{_title(lead.title.text)}</h2>',
            f'<p class="lead-body" data-slot="lead.body">{body}</p>',
        ]
        if lead.diagram is not None:
            out.append(self._diagram(sheet, lead.diagram))
        left = right = ""
        if value or lead.figure_note:
            note = _said(sheet, lead.figure_note, [lead.figure.item])
            left = (
                f'<div class="fact" data-slot="lead.figure"><div class="se fact-value" data-fit>'
                f'{_e(value)}<span class="fact-unit">{_e(" " + unit) if unit else ""}</span></div>'
                f"<p>{note}</p></div>"
            )
        if lead.meaning.sentences:
            tag = "" if lead.meaning.checked else f'<span class="tag">{T.AI_TAG}</span>'
            right = (
                '<div class="meaning" data-slot="lead.meaning"><div class="meaning-title">'
                f"{_e(T.meaning_heading(sheet, lead.meaning))}{tag}</div>"
                f"<p>{_sentences(sheet, lead.meaning.sentences)}</p></div>"
            )
        if left or right:
            shape = "pair" if left and right else "pair one"
            out.append(f'<div class="{shape}">{left}{right}</div>')
        return "".join(out)

    def _diagram(self, sheet: PeriodicalSheet, d: Diagram) -> str:
        svg = to_svg(draw(d, self._fonts.width), inks(sheet.palette), d.title)
        caption = f' <span class="caption">{_e(d.caption)}</span>' if d.caption else ""
        under = f'<p class="condition">{_e(d.condition)}</p>' if d.condition else ""
        return (
            '<div class="card" data-slot="lead.diagram"><div class="card-title">'
            f"{_e(d.title)}{caption}{_sup(T.mark(sheet, d.sources))}</div>{under}{svg}</div>"
        )


def _picture(data: bytes) -> str:
    kind = "image/jpeg" if data.startswith(JPEG) else "image/png"
    try:
        return _data(kind, strip_metadata(data))
    except ValueError:
        raise PrintFailed("표지 그림을 읽지 못했습니다. 다른 그림을 골라 주십시오.") from None


def _text_of(body: str) -> str:
    """HTML 에 찍히는 글자들 (이스케이프를 푼 것)."""
    return unescape(_TAG.sub(" ", body))


def _page(sheet: PeriodicalSheet, number: int, body: str, *, top: str = "",
          strip: bool = False) -> str:  # fmt: skip
    band = '<div class="strip art"></div>' if strip else ""
    return (
        f'<section class="p" data-page="{number}"><div class="rh"><span>{_e(T.running(sheet))}'
        f"</span><span>{_e(sheet.period_label)}</span></div>{band}"
        f'<div class="b {top}" data-end>{body}</div>'
        f'<div class="pf">{_e(sheet.department)}</div><div class="pn">{number}</div></section>'
    )


def _cover(sheet: PeriodicalSheet) -> str:
    return (
        '<section class="p cover art" data-page="1"><div class="shade"></div>'
        f'<div class="mast"><b>{_e(sheet.masthead)}</b><span>{_e(T.cover_right(sheet))}</span>'
        '</div><div class="rule"></div>'
        f'<h1 class="se" data-slot="cover.title" data-line>{_e(sheet.cover_title)}</h1>'
        f'<div class="sub" data-slot="cover.subtitle" data-line>{_e(sheet.cover_subtitle)}</div>'
        f'<div class="foot"><b>{_e(sheet.department)}</b><span>{_e(sheet.range_label)}</span>'
        "</div></section>"
    )


def _glance(sheet: PeriodicalSheet, rows: Sequence[Highlight]) -> str:
    made = []
    accent = sheet.accent or (rows[0].id if rows else "")
    for h in rows:
        value, unit = T.figure(h.figure)
        more = T.leads_to(sheet, h)
        body = _said(sheet, h.body, [*h.title.sources, h.figure.item])
        shape = (" strong" if h.id == accent else "") + ("" if h.figure.measure.value else " word")
        made.append(
            f'<div class="row" data-slot="highlights.{h.id}"><div class="big{shape}" data-fit>'
            f'<span class="se">{_e(value)}</span><span class="unit">{_e(unit)}</span></div>'
            f"<div><h3>{_e(h.title.text)}</h3><p>{body}"
            f"{f' <b class="more">{more}</b>' if more else ''}</p></div></div>"
        )
    return f'<h2 class="se glance-title">{T.GLANCE[sheet.kind]}</h2>' + "".join(made)


def _news(sheet: PeriodicalSheet, rows: Sequence[NewsRow]) -> str:
    out = [f'<h2 class="se news-title">{T.NEWS}</h2>']
    for row in rows:
        lane = T.lane(sheet, row)
        under = f'<div class="lane">{_e(lane)}</div>' if lane else ""
        body = _said(sheet, row.body, row.title.sources)
        out.append(
            f'<div class="item" data-slot="news.{row.id}"><div><div class="field">'
            f"{_e(T.field(sheet, row.field))}</div>{under}</div>"
            f"<div><h3>{_e(row.title.text)}</h3><p>{body}</p></div></div>"
        )
    if sheet.gaps:
        lines = "".join(
            f"<div><b>{_e(g.label)}</b><span>{_e(g.text)}</span></div>" for g in sheet.gaps
        )
        out.append(f'<div class="gaps">{lines}</div>')
    if sheet.sources:
        lines = "".join(_source(s.number, s.text, s.url) for s in sheet.sources)
        out.append(
            f'<div class="sources" data-slot="sources"><div class="sources-title">{T.SOURCES}'
            f"</div>{lines}</div>"
        )
    if sheet.notes:
        lines = " ".join(map(_e, sheet.notes))
        head = f"<b>{_e(sheet.notes_heading)}</b> " if sheet.notes_heading else ""
        out.append(f'<p class="notes" data-slot="notes">{head}{lines}</p>')
    return "".join(out)


def _source(number: int, text: str, url: str) -> str:
    words = _e(text)
    if _WEB.match(url):  # http·https 만 잇는다
        words = f'<a href="{_e(url)}" target="_blank" rel="noopener noreferrer">{words}</a>'
    return f"<div>[{number}] {words}</div>"


def _title(text: str) -> str:
    """제목은 담당자가 줄을 나눌 수 있다. 휴대전화에서는 줄을 잇는다."""
    return ' <br class="wide">'.join(_e(x.strip()) for x in text.splitlines() if x.strip())


def _sup(mark: str) -> str:
    return f" <sup>{_e(mark)}</sup>" if mark else ""


def _sentences(sheet: PeriodicalSheet, sentences: Sequence[Sentence]) -> str:
    """굵게 할 구절은 이스케이프한 뒤에 감싼다."""
    return " ".join(
        "".join(f"<b>{_e(t)}</b>" if bold else _e(t) for t, bold in m.pieces) + _sup(m.mark)
        for m in T.marked(sheet, sentences)
    )


def _said(sheet: PeriodicalSheet, sentences: Sequence[Sentence], above: Sequence[str]) -> str:
    """글과, 그 위의 제목·큰 숫자(`above`)의 출처 가운데 글에 없는 번호."""
    return _sentences(sheet, sentences) + _sup(T.rest(sheet, above, sentences))

