"""쪽 HTML 의 공용 조각 (ADR 0147) — 주간과 월간이 함께 쓴다.

글은 `esc` 를 거쳐서만 들어간다(보안 F) — 쓸 수 없는 글자를 지우고 이스케이프한다.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Sequence
from html import escape, unescape

from rra.adapters.rendering import _periodical_text as T
from rra.adapters.rendering._periodical_big import BigNumbers
from rra.adapters.rendering._report_xml import clean
from rra.adapters.rendering.image_clean import JPEG, strip_metadata
from rra.application.ports.periodical_print import PrintFailed
from rra.domain.models.periodical_content import Highlight, Sentence
from rra.domain.models.periodical_sheet import PeriodicalSheet

_WEB = re.compile(r"https?://", re.I)
_TAG = re.compile(r"<[^>]*>")


# 수와 단위 사이의 빈칸에서 줄을 바꾸지 않는다 — "28.25 / km"
_SPLIT = re.compile(
    r"(?<=\d) (?=[만억조천]|km|㎞|㎡|m²|mm|㎜|cm|kg|kV|kW|MW|MPa|Hz|[%％℃]"
    r"|시간|분|초|개|건|명|곳|대|배|원|회|량|편성|호선|년|월|일|m\b)"
    r"|(?<=\d\.) (?=\d{1,2}\.)|(?<=\d년) (?=\d{1,2}월)|(?<=\d월) (?=\d{1,2}일)"  # 날짜는 붙여서
)


def esc(value: str) -> str:
    return escape(_SPLIT.sub("\u00a0", clean(value)), quote=True)


def data_uri(kind: str, data: bytes) -> str:
    return f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}"


def picture(data: bytes) -> str:
    kind = "image/jpeg" if data.startswith(JPEG) else "image/png"
    try:
        return data_uri(kind, strip_metadata(data))
    except ValueError:
        raise PrintFailed("표지 그림을 읽지 못했습니다. 다른 그림을 골라 주십시오.") from None


FULL = 8  # 쪽 아래 출처가 이만큼이면 본문의 사이를 줄인다


def text_of(body: str) -> str:
    """HTML 에 찍히는 글자들 (이스케이프를 푼 것)."""
    return unescape(_TAG.sub(" ", body))


def page(sheet: PeriodicalSheet, number: int, body: str, *, top: str = "",
         strip: bool = False) -> str:  # fmt: skip
    inner = f'<div class="b {top}" data-end>{body}</div>'
    if rows := sheet.feet.get(number):  # 쪽 아래 출처 — 본문은 그 위에서 끝난다
        lines = "".join(f"<span>[{f.number}] {esc(f.text)}</span>" for f in rows)
        top = f"{top} full" if len(rows) >= FULL else top
        inner = f'<div class="frame {top}">{inner}<div class="feet">{lines}</div></div>'
    band = '<div class="strip art"></div>' if strip else ""
    return (
        f'<section class="p" data-page="{number}"><div class="rh"><span>{esc(T.running(sheet))}'
        f"</span><span>{esc(sheet.period_label)}</span></div>{band}"
        f"{inner}"
        f'<div class="pf">{esc(sheet.department)}</div><div class="pn">{number}</div></section>'
    )


def link(text: str, url: str) -> str:
    """http·https 만 잇는다."""
    if not _WEB.match(url):
        return esc(text)
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(text)}</a>'


def title(text: str) -> str:
    """제목은 담당자가 줄을 나눌 수 있다. 휴대전화에서는 줄을 잇는다."""
    return ' <br class="wide">'.join(esc(x.strip()) for x in text.splitlines() if x.strip())


AIR = '<i class="air"></i>'  # 쪽이 차면 줄어드는 사이 (`pages.css` 의 .fill)


def sup(mark: str) -> str:
    """출처 번호 — 앞 낱말과 같은 줄에 (줄지도 끊기지도 않는 빈칸)."""
    return f"\u00a0<sup>{esc(mark)}</sup>" if mark else ""


def said(sheet: PeriodicalSheet, sentences: Sequence[Sentence], above: Sequence[str] = ()) -> str:
    """글과 출처 번호. 굵게 할 구절은 이스케이프한 뒤에 감싼다. `above` 는 위의 제목·큰 숫자의
    출처 — 글에 없는 번호를 끝에 더한다."""
    body = " ".join(
        "".join(f"<b>{esc(t)}</b>" if bold else esc(t) for t, bold in m.pieces) + sup(m.mark)
        for m in T.marked(sheet, sentences)
    )
    return body + sup(T.rest(sheet, above, sentences))


def cover(sheet: PeriodicalSheet) -> str:
    return (
        '<section class="p cover art" data-page="1"><div class="shade"></div>'
        f'<div class="mast"><b>{esc(sheet.masthead)}</b><span>{esc(T.cover_right(sheet))}</span>'
        '</div><div class="rule"></div>'
        f'<h1 class="se" data-slot="cover.title" data-line>{esc(sheet.cover_title)}</h1>'
        f'<div class="sub" data-slot="cover.subtitle" data-line>{esc(sheet.cover_subtitle)}</div>'
        f'<div class="foot"><b>{esc(sheet.department)}</b><span>{esc(sheet.range_label)}</span>'
        "</div></section>"
    )


def glance(sheet: PeriodicalSheet, rows: Sequence[Highlight], big: BigNumbers) -> str:
    made = []
    numbers = [T.figure(h.figure) for h in rows if h.figure.measure.value]
    less = big.less("week" if sheet.kind == "weekly" else "month", numbers)
    accent = sheet.accent or (rows[0].id if rows else "")
    for h in rows:
        value, unit = T.figure(h.figure)
        more = T.leads_to(sheet, h) if sheet.kind == "weekly" else ""  # 월간 견본에는 없다
        body = said(sheet, h.body, [*h.title.sources, h.figure.item])
        shape = (" strong" if h.id == accent else "") + (
            (" less" if less else "") if h.figure.measure.value else " word"
        )
        made.append(
            (AIR if sheet.kind == "monthly" else "")
            + f'<div class="row" data-slot="highlights.{h.id}"><div class="big{shape}" data-fit>'
            f'<span class="se">{esc(value)}</span><span class="unit">{esc(unit)}</span></div>'
            f"<div><h3>{esc(h.title.text)}</h3><p>{body}"
            f"{f' <b class="more">{more}</b>' if more else ''}</p></div></div>"
        )
    return f'<h2 class="se glance-title">{T.glance(sheet)}</h2>' + "".join(made)
