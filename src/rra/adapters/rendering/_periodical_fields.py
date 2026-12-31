"""분야 한 쪽의 HTML — 주간과 월간이 같은 틀을 쓴다. 모양은 `pages.css` 의 `.fields`.

차례는 늘 같다: 이름과 요약 / 큰 숫자와 대표 소식 / 흰 상자 / 짧은 소식 / 의미. 소식이 적은 분야는
흰 상자에 도해 대신 앞으로 볼 일정이, 짧은 소식 자리에 지난 소식이 온다. 빈 칸은 찍지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from rra.adapters.rendering import _periodical_text as T
from rra.adapters.rendering._periodical_big import BigNumbers
from rra.adapters.rendering._periodical_html import esc, link, page, said
from rra.adapters.rendering._periodical_info import infographic
from rra.domain.models.periodical_content import (
    FieldPage,
    NewsRow,
    Research,
    SeenElsewhere,
    StudyEntry,
)
from rra.domain.models.periodical_diagram import Diagram
from rra.domain.models.periodical_sheet import PeriodicalSheet, SheetField
from rra.domain.rules import periodical_research as research

GAP = '<i class="gap"></i>'
DrawSvg = Callable[..., str]


def field_pages(sheet: PeriodicalSheet, svg: DrawSvg, big: BigNumbers) -> list[str]:
    made = {p.field: p for p in sheet.content.field_pages}
    return [
        page(sheet, head.page, _body(sheet, head, made.get(head.field), svg, big), top="fields")
        for head in sheet.fields
    ]


def _body(sheet: PeriodicalSheet, head: SheetField, p: FieldPage | None, svg: DrawSvg,
          big: BigNumbers) -> str:  # fmt: skip
    p = p or FieldPage(field=head.field)
    at = f"fields.{head.field}"
    summary = said(sheet, [p.summary])
    top = (
        f'<div class="top"><span class="se number">{head.number}</span>'
        f'<h2 class="se">{esc(head.label)}</h2></div>'
        f'<p class="summary" data-slot="{at}.summary">{summary}</p>'
    )
    main, rest = _main(sheet, head, p, at, big)
    lines = "".join(_other(sheet, r, at) for r in p.others)
    lines += "".join(_elsewhere(sheet, e, at) for e in rest)
    parts = (
        main,
        _diagram(sheet, p.diagram, at, svg) if p.diagram else "",
        _ahead(sheet, p, at),
        f'<div class="lines">{lines}</div>' if lines else "",
        _past(p, at),
        _meaning(sheet, p, at),
        studies(sheet, p.research, f"{at}.research"),
        infographic(sheet, p.infographic, f"{at}.infographic"),
    )
    return top + GAP.join(x for x in parts if x)


def _main(sheet: PeriodicalSheet, head: SheetField, p: FieldPage, at: str,
          big: BigNumbers) -> tuple[str, list[SeenElsewhere]]:  # fmt: skip
    """큰 숫자와 대표 소식 — 없으면 다른 쪽에 실은 소식이나 "자료 없음" 이 그 자리에 온다.
    (HTML, 아래 줄로 적을 다른 쪽의 소식)."""
    left, rest = _figure(sheet, p, at, big), list(p.elsewhere)
    if p.title.text.strip():
        related = T.related(sheet, p.title.sources)
        under = f'<div class="related">{esc(related)}</div>' if related else ""
        right = (
            f'<div data-slot="{at}.main"><h3>{esc(p.title.text)}</h3>{under}'
            f"<p>{said(sheet, p.body, p.title.sources)}</p></div>"
        )
    elif rest:
        first = rest.pop(0)
        left = left or (
            f'<div class="see"><b>{T.ELSEWHERE[first.where]}</b>'
            f'<div class="se">→ {sheet.see.get(first.where, "")}쪽</div></div>'
        )
        right = f'<div data-slot="{at}.elsewhere"><p>{said(sheet, [first.text])}</p></div>'
    elif head.empty:
        searched = f"<p>{esc(head.searched)}</p>" if head.searched else ""
        right = f"<div><h3>{esc(head.empty)}</h3>{searched}</div>"
    else:
        right = ""
    if not left and not right:
        return "", rest
    alone = "" if left and right else " alone"
    return f'<div class="main{alone}">{left}{right}</div>', rest


def _figure(sheet: PeriodicalSheet, p: FieldPage, at: str, big: BigNumbers) -> str:
    value, unit = T.figure(p.figure, apart=True)
    if not value:
        return ""
    if not p.figure.measure.value:
        shape = " word"
    else:
        shape = " less" if big.less("field", [(value, unit)]) else ""
    note = said(sheet, p.figure_note, [p.figure.item])
    return (
        f'<div data-slot="{at}.figure"><div class="se value{shape}" data-fit>{esc(value)}'
        f"{f'<span>{esc(unit)}</span>' if unit else ''}</div>"
        f"{f'<div class="value-note">{note}</div>' if note else ''}</div>"
    )


def _diagram(sheet: PeriodicalSheet, d: Diagram, at: str, svg: DrawSvg) -> str:
    under = " · ".join(esc(x) for x in (d.caption, d.condition) if x)
    under = f"{under} {esc(T.mark(sheet, d.sources))}".strip()  # 견본처럼 번호를 글과 같은 크기로
    line = f'<p class="condition">{under}</p>' if under else ""
    return (
        f'<div class="card" data-slot="{at}.diagram"><div class="card-title">{esc(d.title)}</div>'
        f"{line}{svg(sheet, d, field=True)}</div>"
    )


def _other(sheet: PeriodicalSheet, r: NewsRow, at: str) -> str:
    related = T.related(sheet, r.title.sources)
    under = f'<div class="related">{esc(related)}</div>' if related else ""
    return (
        f'<div class="line" data-slot="{at}.others.{r.id}"><div><b>{esc(r.title.text)}</b>{under}'
        f"</div><p>{said(sheet, r.body, r.title.sources)}</p></div>"
    )


def _elsewhere(sheet: PeriodicalSheet, e: SeenElsewhere, at: str) -> str:
    return (
        f'<div class="line" data-slot="{at}.elsewhere"><b class="goto">{esc(T.see(sheet, e))}</b>'
        f"<p>{said(sheet, [e.text])}</p></div>"
    )


def _ahead(sheet: PeriodicalSheet, p: FieldPage, at: str) -> str:
    rows = "".join(
        f'<div class="when-row"><div class="se">{esc(x.when)}</div>'
        f"<p>{said(sheet, [x.text])}</p></div>"
        for x in p.ahead
    )
    if not rows:
        return ""
    return (
        f'<div class="card days-ahead" data-slot="{at}.ahead">'
        f'<div class="card-title">{T.AHEAD}</div>{rows}</div>'
    )


def _past(p: FieldPage, at: str) -> str:
    rows = "".join(
        f'<div class="past-line"><b>{link(x.title, x.url)}</b>'
        f"<span>{esc(T.past_source(x))}</span></div>"
        for x in p.past
    )
    if not rows:
        return ""
    tag = f'<span class="tag">{T.PAST_TAG}</span>'
    return f'<div data-slot="{at}.past"><div class="past-title">{T.PAST}{tag}</div>{rows}</div>'


def studies(sheet: PeriodicalSheet, box: Research | None, at: str) -> str:
    """세계와 국내의 연구 — 왼쪽 해외, 오른쪽 국내. 한쪽뿐이면 그 제목 아래 두 단으로."""
    rows = research.shown(box)
    if box is None or not rows:
        return ""
    sides = [
        (name, [e for e in rows if sheet.studies[e.item].side == side])
        for side, name in research.SIDES.items()
    ]
    columns = [_side(sheet, name, found, at) for name, found in sides if found]
    alone = " alone" if len(columns) == 1 else ""
    return (
        f'<div class="studies box{alone}" data-slot="{at}">'
        f"<h3>{esc(research.heading(sheet.kind, box))}</h3>"
        f'<div class="sides">{"".join(columns)}</div></div>'
    )


def _side(sheet: PeriodicalSheet, name: str, rows: Sequence[StudyEntry], at: str) -> str:
    out = []
    for e in rows:
        told = sheet.studies[e.item]
        label = f"<i>{esc(told.label)}</i> &nbsp;" if told.label else ""
        out.append(
            f'<div class="study" data-slot="{at}.{e.id}"><b>{label}{esc(e.title.text)}</b>'
            f'<p>{esc(T.grouped(sheet, e.body))}</p><div class="by">{esc(told.line)}</div></div>'
        )
    return f'<div class="side"><div class="side-name">{esc(name)}</div>{"".join(out)}</div>'


def _meaning(sheet: PeriodicalSheet, p: FieldPage, at: str) -> str:
    m = p.meaning
    if m is None or not m.sentences:
        return ""
    tag = "" if m.checked else f'<span class="tag">{T.AI_TAG}</span>'
    return (
        f'<div class="our box" data-slot="{at}.meaning"><b>{esc(T.meaning_heading(sheet, m))}</b>'
        f"{tag}<p>{said(sheet, m.sentences)}</p></div>"
    )
