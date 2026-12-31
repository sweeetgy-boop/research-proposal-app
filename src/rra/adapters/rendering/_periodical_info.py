"""연구를 견주어 보이는 인포그래픽 칸 — HTML 과, 한글 파일이 함께 쓰는 줄글.

카드의 출처는 제목에 찍고, 그 가운데 일부만의 수나 글에는 그 번호를 따로 단다.
"""

from __future__ import annotations

from collections.abc import Sequence

from rra.adapters.rendering import _periodical_text as T
from rra.adapters.rendering._periodical_html import esc
from rra.domain.models.periodical_content import (
    InfoBar,
    InfoCard,
    InfoFigure,
    Infographic,
    InfoSide,
    Sentence,
)
from rra.domain.models.periodical_sheet import PeriodicalSheet
from rra.domain.rules import periodical_infographic as rules


def titled(sheet: PeriodicalSheet, title: Sentence) -> str:
    return f"{title.text} {T.mark(sheet, title.sources)}".strip()


def body(sheet: PeriodicalSheet, title: Sentence, sentences: Sequence[Sentence]) -> str:
    return " ".join(f"{s.text} {_own(sheet, title, s)}".strip() for s in sentences if s.text)


def _own(sheet: PeriodicalSheet, title: Sentence, s: Sentence) -> str:
    """제목의 출처와 다를 때만 적는 번호."""
    return "" if set(s.sources) == set(title.sources) else T.mark(sheet, s.sources)


def lines(sheet: PeriodicalSheet, c: InfoCard) -> list[str]:
    """카드의 글을 줄마다."""
    out = []
    if c.steps:
        out.append(" → ".join(f"{s.label}({s.note})" if s.note else s.label for s in c.steps))
    for f in c.figures:
        value, unit = T.figure(f.figure)
        shown = f"{value}{unit} {f.after}".strip()
        out.append(f"{shown}: {body(sheet, c.title, [f.label])}" if f.label.text else shown)
    out += [f"{b.label}: {rules.bar_text(b)}" for b in c.bars]
    return [x for x in (*out, body(sheet, c.title, c.body)) if x]


def infographic(sheet: PeriodicalSheet, box: Infographic | None, at: str) -> str:
    if box is None or not box.cards:
        return ""
    under = f'<div class="under">{esc(box.subtitle)}</div>' if box.subtitle else ""
    cards = "".join(
        _card(sheet, tag, c, at) for tag, c in zip(rules.tags(box.cards), box.cards, strict=True)
    )
    sides = "".join(_side(sheet, s, at) for s in box.sides)
    versus = f'<div class="versus">{sides}</div>' if sides else ""
    return (
        f'<div class="info box" data-slot="{at}">'
        f'<div class="head"><h3>{esc(box.title)}</h3>{under}</div>'
        f'<div class="cards">{cards}</div>{versus}'
        f'<div class="caution">{esc(box.caution)}</div></div>'
    )


def _marked(text: str, mark: str) -> str:
    return esc(text) + (f" <sup>{esc(mark)}</sup>" if mark else "")


def _title(sheet: PeriodicalSheet, s: Sentence) -> str:
    return f"<b>{_marked(s.text, T.mark(sheet, s.sources))}</b>"


def _said(sheet: PeriodicalSheet, title: Sentence, found: Sequence[Sentence]) -> str:
    text = " ".join(_marked(s.text, _own(sheet, title, s)) for s in found if s.text)
    return f"<p>{text}</p>" if text else ""


def _card(sheet: PeriodicalSheet, kind: str, c: InfoCard, at: str) -> str:
    tag = f'<div class="kind">{esc(kind)}</div>' if kind else ""
    figures = "".join(_figure(sheet, c.title, f) for f in c.figures)
    return (
        f'<div class="info-card" data-slot="{at}.{c.id}">{tag}{_title(sheet, c.title)}{_steps(c)}'
        f"{f'<div class="info-figures">{figures}</div>' if figures else ''}"
        f"{_bars(c.bars)}{_said(sheet, c.title, c.body)}</div>"
    )


def _steps(c: InfoCard) -> str:
    each = (
        f"<span>{esc(s.label)}{f'<small>{esc(s.note)}</small>' if s.note else ''}</span>"
        for s in c.steps
    )
    row = "<i>→</i>".join(each)
    return f'<div class="info-steps">{row}</div>' if row else ""


def _figure(sheet: PeriodicalSheet, title: Sentence, f: InfoFigure) -> str:
    value, unit = T.figure(f.figure)
    small = " ".join(x for x in (unit, f.after) if x)
    mark = _own(sheet, title, f.label)
    told = esc(f.label.text)
    return (
        f"<div><strong>{esc(value)}{f'<span>{esc(small)}</span>' if small else ''}"
        f"{f' <sup>{esc(mark)}</sup>' if mark else ''}</strong>"
        f"{f'<span class="told">{told}</span>' if told else ''}</div>"
    )


def _bars(bars: Sequence[InfoBar]) -> str:
    wide = rules.shares(bars) or [0.0] * len(bars)  # 견줄 수 없으면 이름과 값만
    return "".join(
        f'<div class="info-bar{" strong" if b.strong else ""}"><span>{esc(b.label)}</span>'
        f'<div><i style="width:{w:g}%"></i></div><em>{esc(rules.bar_text(b))}</em></div>'
        for b, w in zip(bars, wide, strict=True)
    )


def _side(sheet: PeriodicalSheet, s: InfoSide, at: str) -> str:
    return (
        f'<div class="{"good" if s.better else "bad"}" data-slot="{at}.{s.id}">'
        f"{_title(sheet, s.title)}{_said(sheet, s.title, s.body)}</div>"
    )
