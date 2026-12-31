"""월간 8쪽의 HTML (ADR 0147). 모양은 `config/periodicals/pages.css` 의 `.monthly`."""

from __future__ import annotations

from typing import Protocol

from rra.adapters.rendering import _periodical_text as T
from rra.adapters.rendering._periodical_big import BigNumbers
from rra.adapters.rendering._periodical_fields import field_pages
from rra.adapters.rendering._periodical_html import (
    AIR,
    cover,
    esc,
    glance,
    link,
    page,
    said,
    sup,
    title,
)
from rra.adapters.rendering._periodical_sources import SourceLines
from rra.domain.models.periodical_content import (
    DeepArticle,
    Implication,
    Implications,
    MonthFlow,
    MonthlyContent,
    NoteBlock,
    ProjectProposal,
    Stage,
    WeekRow,
)
from rra.domain.models.periodical_diagram import Diagram
from rra.domain.models.periodical_sheet import PeriodicalSheet
from rra.domain.rules import periodical_research as research


class DrawSvg(Protocol):
    def __call__(self, sheet: PeriodicalSheet, d: Diagram, *, dark: bool = False,
                 field: bool = False) -> str: ...  # fmt: skip


def month_pages(
    sheet: PeriodicalSheet, c: MonthlyContent, svg: DrawSvg, big: BigNumbers, lines: SourceLines
) -> list[str]:
    front = [
        cover(sheet),
        page(sheet, 2, glance(sheet, c.highlights, big), top="under-strip fill", strip=True),
        page(sheet, 3, _flow(sheet, c.flow), top="fill"),
        page(sheet, 4, _stages(sheet, c.deep), top="fill"),
        page(sheet, 5, _figures(sheet, c.deep, svg)),
    ]
    if not sheet.fields:
        return [
            *front,
            page(sheet, 6, _news(sheet, c), top="fill"),
            page(sheet, 7, _proposals(sheet, c)),
            page(sheet, 8, _sources(sheet, lines), top="fill"),
        ]
    made = [*front, *field_pages(sheet, svg, big)]
    ideas = _implications(sheet, c.implications) if c.implications else _proposals(sheet, c)
    made.append(page(sheet, len(made) + 1, ideas))
    return [*made, *source_pages(sheet, lines, len(made) + 1)]


def source_pages(sheet: PeriodicalSheet, lines: SourceLines, first: int) -> list[str]:
    """분야마다 한 쪽인 호의 끝 — 출처가 한 쪽을 넘을 때만 두 쪽이다. 안내는 맨 끝에."""
    notes = [*(f"{g.label}: {g.text}" for g in sheet.gaps), *sheet.notes]
    form, counts = lines.split([s.text for s in sheet.sources], " ".join(notes))
    out, at = [], 0
    for n, count in enumerate(counts):
        rows = "".join(
            f"<div><b>[{s.number}]</b><span>{link(s.text, s.url)}</span></div>"
            for s in sheet.sources[at : at + count]
        )
        at += count
        body = f'<h2 class="se">{T.SOURCES}</h2>'
        body += f'<div class="rows" data-slot="sources">{rows}</div>' if rows else ""
        if notes and n == len(counts) - 1:
            body += (
                f'<div class="before box" data-slot="notes"><b>{esc(sheet.notes_heading)}</b>'
                f"<br>{' '.join(map(esc, notes))}</div>"
            )
        out.append(page(sheet, first + n, body, top=f"list {form}"))
    return out


def _flow(sheet: PeriodicalSheet, flow: MonthFlow) -> str:
    lead = said(sheet, flow.lead)
    top = f'<p class="lead" data-slot="flow">{lead}</p>' if lead else ""
    other = " other" if T.other_month(flow.weeks) else ""
    return f'<h2 class="se">{T.FLOW}</h2>{top}<div class="weeks{other}">' + "".join(
        _week(sheet, w) for w in flow.weeks
    ) + "</div>"  # fmt: skip


def _week(sheet: PeriodicalSheet, w: WeekRow) -> str:
    lines = (
        "".join(
            f'<div class="day{" strong" if line.strong else ""}"><b>{T.day_name(w, line)}</b>'
            f"<span>{said(sheet, [line.text])}</span></div>"
            for line in w.lines
            if line.text.text.strip()
        )
        or f'<div class="none">{esc(sheet.empty_line(w.start))}</div>'
    )
    return (
        f'<div class="week" data-slot="flow.{w.start.isoformat()}"><div class="when">'
        f'<div class="se">{T.week_name(w)}</div><div class="range">{T.week_range(w)}</div></div>'
        f'<div class="dot"><i></i></div><div class="days">{lines}</div></div>'
    )


def _stages(sheet: PeriodicalSheet, deep: DeepArticle) -> str:
    field = T.field(sheet, deep.field)
    kicker = f"{T.DEEP} · {field}" if field else T.DEEP
    half = (len(deep.stages) + 1) // 2  # 앞 절반은 보조색, 뒤 절반은 강조색
    boxes = "".join(_stage(sheet, s, n, n > half) for n, s in enumerate(deep.stages, 1))
    return (
        f'<div class="k">{esc(kicker)}</div>'
        f'<h2 class="se deep-title" data-slot="deep.title">{title(deep.title.text)}</h2>'
        f'<p class="lead" data-slot="deep.body">{said(sheet, deep.body, deep.title.sources)}</p>'
        f'<div class="stages{" odd" if len(deep.stages) % 2 else ""}">{boxes}</div>'
    )


def _stage(sheet: PeriodicalSheet, s: Stage, number: int, late: bool) -> str:
    cases = "".join(
        f'<div class="case"><b>{esc(c.name)}</b><br><span>{said(sheet, [c.text])}</span></div>'
        for c in s.cases
    )
    return (
        f'<div class="stage box{" late" if late else ""}" data-slot="deep.stages.{s.id}">'
        f'<div class="se number">{number}</div><div class="name">{esc(s.name)}</div>'
        f'<div class="note">{esc(s.note)}</div><div class="cases">{cases}</div></div>'
    )


def _figures(sheet: PeriodicalSheet, deep: DeepArticle, svg: DrawSvg) -> str:
    light, dark = T.split_dark(deep)
    out = []
    for n, d in light:
        out.append(
            f'<div class="figure" data-slot="deep.diagram{n}">{_figure_head(sheet, d)}'
            f"{svg(sheet, d)}</div>"
        )
    box = _dark_note(sheet, deep.dark)
    if dark is not None:
        n, d = dark
        # 상자의 글이 있으면 그것이 제목이다. 도해의 제목은 조건과 함께 작은 줄로 내려간다
        head = _figure_head(sheet, d, small=bool(box))
        box += f'<div data-slot="deep.diagram{n}">{head}{svg(sheet, d, dark=True)}</div>'
    if box:
        out.append(f'<div class="dark box">{box}</div>')
    if deep.notes:
        rows = "".join(
            f'<div data-slot="deep.notes.{n.id}"><div class="name">{esc(n.title.text)}'
            f"</div><p>{said(sheet, n.body, n.title.sources)}</p></div>"
            for n in deep.notes
        )
        out.append(f'<div class="asides">{rows}</div>')
    return "".join(out)


def _figure_head(sheet: PeriodicalSheet, d: Diagram, *, small: bool = False) -> str:
    mark = sup(T.mark(sheet, d.sources))
    under = [d.title] if small else []
    line = " · ".join(esc(x) for x in (*under, d.caption, d.condition) if x)
    head = "" if small else f'<div class="name">{esc(d.title)}{"" if line else mark}</div>'
    return head + (f'<p class="condition">{line}{mark}</p>' if line else "")


def _dark_note(sheet: PeriodicalSheet, note: NoteBlock) -> str:
    if not note.title.text and not note.body:
        return ""
    body = said(sheet, note.body, note.title.sources)
    return (
        f'<div data-slot="deep.dark"><div class="name">{esc(note.title.text)}</div>'
        f"{f'<p class="told">{body}</p>' if body else ''}</div>"
    )


def _news(sheet: PeriodicalSheet, c: MonthlyContent) -> str:
    out = [f'<h2 class="se news-title">{T.NEWS}</h2>']
    for name, rows in T.by_field(sheet, c.news):
        items = "".join(
            f'<div class="news" data-slot="news.{r.id}"><b>{esc(r.title.text)}</b>'
            f"<p>{said(sheet, r.body, r.title.sources)}</p></div>"
            for r in rows
        )
        field = f'<div class="field">{esc(name)}</div>'
        out.append(AIR + f'<div class="group">{field}<div>{items}</div></div>')
    return "".join(out)


def _proposals(sheet: PeriodicalSheet, c: MonthlyContent) -> str:
    lead = said(sheet, c.insights)
    tag = "" if c.insights_checked else f'<span class="tag first">{T.AI_TAG}</span>'
    top = f'<p class="lead" data-slot="insights">{tag}{lead}</p>' if lead else ""
    cards = "".join(_proposal(sheet, p, n) for n, p in enumerate(c.proposals, 1))
    note = f'<p class="notes">{esc(sheet.proposal_note)}</p>' if sheet.proposal_note else ""
    return f'<h2 class="se">{T.PROPOSALS}</h2>{top}{cards}{note}'


def _implications(sheet: PeriodicalSheet, own: Implications) -> str:
    rows = "".join(_implication(sheet, r, n) for n, r in enumerate(own.rows, 1))
    point = f" <b>{esc(own.point)}</b>" if own.point else ""
    return (
        f'<h2 class="se">{research.IMPLICATIONS}</h2>'
        f'<p class="lead implied" data-slot="implications">{esc(own.lead)}{point}</p>{rows}'
        f'<p class="implied-note">{esc(sheet.proposal_note)}</p>'
    )


def _implication(sheet: PeriodicalSheet, r: Implication, number: int) -> str:
    tag = "" if r.checked else f'<span class="tag">{T.AI_TAG}</span>'
    facts = "".join(
        f'<div class="fact-line"><b>{esc(f.label)}</b><span>{said(sheet, [f.text])}</span></div>'
        for f in r.facts
    )
    return (
        f'<div class="implication" data-slot="implications.{r.id}"><div class="number">{number}'
        f"</div><div><h3>{esc(r.title)}{tag}</h3>{facts}"
        f'<p class="reading-of box">{esc(r.reading)}</p></div></div>'
    )


def _proposal(sheet: PeriodicalSheet, p: ProjectProposal, number: int) -> str:
    tag = "" if p.checked else f'<span class="tag">{T.AI_TAG}</span>'
    parts = ((T.BASIS, said(sheet, p.basis)), (T.WORK, esc(p.work)), (T.USE, esc(p.use)))
    rows = "".join(
        f'<div class="part"><b>{name}</b><span>{text}</span></div>' for name, text in parts if text
    )
    return (
        f'<div class="proposal box" data-slot="proposals.{p.id}"><div class="se number">{number}'
        f'</div><div><div class="name">{esc(p.title)}{tag}</div>{rows}</div></div>'
    )


def _sources(sheet: PeriodicalSheet, lines: SourceLines) -> str:
    shown = lines.fitted([s.text for s in sheet.sources], " ".join(sheet.notes))
    rows = "".join(
        f'{AIR}<div class="source"><b>[{s.number}]</b><span>{link(text, s.url)}</span></div>'
        for s, text in zip(sheet.sources, shown, strict=True)
    )
    notes = " ".join(map(esc, sheet.notes))
    box = (
        f'{AIR}<div class="reading box" data-slot="notes"><b>{esc(sheet.notes_heading)}</b>'
        f"<br>{notes}</div>"
        if notes
        else ""
    )
    table = f'<div class="source-list" data-slot="sources">{rows}</div>' if rows else ""
    return f'<h2 class="se sources-head">{T.SOURCES}</h2>{table}{box}'
