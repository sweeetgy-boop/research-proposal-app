"""통계의 집계 기간 (ADR 0147) — "2011~2014년 장애 300건" 을 "최근 300건" 으로 옮기지 않게.
순수 함수.

막지 않는다: 어느 수까지 그 기간의 것인지는 글의 짜임으로 어림한 것이라, 글을 쓸 때 한 번 더
부탁하고 그래도 없으면 알린다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping, Sequence

from rra.domain.models.periodical_content import (
    Content,
    FieldPage,
    LeadArticle,
    MonthlyContent,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Diagram, Measure
from rra.domain.rules.periodical_numbers import canonical, facts_in, same_measure
from rra.domain.rules.periodical_text import diagram_texts, diagram_values
from rra.domain.rules.periodical_values import plain, showable

_AT = r"(?:\d{4}년(?:도|\s?\d{1,2}월(?:\s?\d{1,2}일)?)?|\d{4}(?!\d))"
_PERIOD = re.compile(
    rf"{_AT}\s?(?:~|∼|～|–|-|부터|에서|to|through|and)\s?(?:{_AT}|\d{{1,2}}월)(?:까지)?"
    r"|(?:지난|최근|past|last|previous)\s?\d{1,2}\s?(?:년|개월)(?:간|\s?동안)?"
    r"|\d{4}년\s?(?:상반기|하반기|한\s?해|\d분기)"
)
_SAID = re.compile(rf"{_PERIOD.pattern}|\d+\s?(?:년|개월)\s?(?:간|동안|치)")
_BREAK = re.compile(r"[.!?。](?:\s|$)|\n")
_YEARLY = re.compile(r"(\d{4})년[^\d,.]{0,12}?(\d[\d,.]*)\s?(건|명|%|회|편)")
REACH = 60  # 기간의 끝에서 이 글자 안의 수를 그 기간의 것으로 본다


def periods_of(text: str) -> list[tuple[Measure, str]]:
    """자료의 수와 그 바로 앞에 적힌 집계 기간."""
    out: list[tuple[Measure, str]] = []
    for part in _BREAK.split(canonical(plain(text))):
        found = list(_PERIOD.finditer(part))
        for n, m in enumerate(found):
            end = found[n + 1].start() if n + 1 < len(found) else len(part)
            near = part[m.end() : min(end, m.end() + REACH)]
            if len(part) > m.end() + REACH:  # 잘린 끝의 수는 보지 않는다
                near = re.sub(r"\S*$", "", near)
            out += [(f.measure, m[0].strip()) for f in facts_in(near) if showable(f.measure)]
    return out


def comparable(text: str) -> tuple[str, list[str]]:
    """막대로 견줄 만한 수 — (기간, 수들). 같은 기간을 센 같은 단위의 수, 없으면 해마다의 수.

    비율이 있으면 비율을 준다: "총 250건 중 110건(44%), 70건(28%)" 의 건수에는 전체가 섞여 있다."""
    groups: dict[tuple[str, str], list[str]] = {}
    for m, period in periods_of(text):
        rows = groups.setdefault((period, m.unit), [])
        if (shown := m.text.replace(" ", "")) not in rows:
            rows.append(shown)
    good = [(k, rows) for k, rows in groups.items() if len(rows) > 1]
    if good:
        (period, _), rows = min(good, key=lambda g: g[0][1] != "%")
        return period, rows
    for part in _BREAK.split(canonical(plain(text))):
        years: dict[str, dict[str, str]] = {}
        for year, value, unit in _YEARLY.findall(part):
            years.setdefault(unit, {})[year] = f"{year}년 {value}{unit}"
        if best := max(years.values(), key=len, default={}):
            if len(best) > 1:
                return "해마다", list(best.values())
    return "", []


def ratios(text: str) -> set[str]:
    """한 문단에 둘 이상 함께 적힌 비율 — 기간이 없어도 서로 견줄 수 있다."""
    out: set[str] = set()
    for part in plain(text).split("\n"):
        rows = {_tight(f.measure) for f in facts_in(part) if f.measure.unit == "%"}
        out |= rows if len(rows) > 1 else set()
    return out


def _tight(m: Measure) -> str:
    return m.text.replace(" ", "")


def compare_order(text: str) -> Callable[[Measure], int]:
    """수를 AI 에게 보낼 차례(작은 것부터): 견줄 짝, 같은 문단의 비율, 기간이 있는 수, 나머지."""
    pairs = {r.split()[-1] for r in comparable(text)[1]}
    shares, counted = ratios(text), [m for m, _ in periods_of(text)]

    def rank(m: Measure) -> int:
        if _tight(m) in pairs:
            return 0
        if _tight(m) in shares:
            return 1
        return 2 if any(same_measure(m, c) for c in counted) else 3

    return rank


def says_period(text: str) -> bool:
    return _SAID.search(canonical(text)) is not None


Piece = tuple[str, str, list[Measure], set[str]]  # (자리, 글, 크게 찍은 값, 출처)


def _together(where: str, said: Sequence[Sentence], shown: Sequence[Measure] = ()) -> Piece:
    return where, " ".join(s.text for s in said), list(shown), _ids(said)


def _drawn(d: Diagram) -> Piece:
    texts = " ".join(t for t in diagram_texts(d) if t)
    return "도해", texts, diagram_values(d), set(d.sources)


def _pieces(content: Content) -> Iterator[Piece]:
    """함께 읽히는 글 한 덩이씩."""
    for h in content.highlights:
        yield _together("한눈에", [h.title, *h.body], [h.figure.measure])
    if isinstance(content, WeeklyContent):
        yield from _lead_pieces(content.lead)
    else:
        yield from _month_pieces(content)
    for r in content.news:
        yield _together("분야별 소식", [r.title, *r.body])
    for p in content.field_pages:
        yield from _page_pieces(p)


def _page_pieces(p: FieldPage) -> Iterator[Piece]:
    name = p.label or p.field
    yield _together(name, [p.title, *p.body])
    if p.summary.text:
        yield _together(f"{name} 한 문장 요약", [p.summary])
    if p.figure.measure.value:
        note = " ".join(s.text for s in p.figure_note)
        yield f"{name} 큰 숫자", note, [p.figure.measure], {p.figure.item}
    if p.diagram:
        yield _drawn(p.diagram)
    yield from (_together(f"{name} 그 밖의 소식", [r.title, *r.body]) for r in p.others)


def _lead_pieces(lead: LeadArticle) -> Iterator[Piece]:
    yield _together("핵심 기사", [lead.title, *lead.body])
    note = " ".join(s.text for s in lead.figure_note)
    yield "핵심 기사의 큰 숫자", note, [lead.figure.measure], {lead.figure.item}
    if lead.diagram:
        yield _drawn(lead.diagram)


def _month_pieces(content: MonthlyContent) -> Iterator[Piece]:
    yield _together("한 달의 흐름", content.flow.lead)
    yield from (_together("한 달의 흐름", [x.text]) for w in content.flow.weeks for x in w.lines)
    deep = content.deep
    yield _together("심층 주제", [deep.title, *deep.body])
    yield from (_together("심층 주제의 단계", [c.text]) for s in deep.stages for c in s.cases)
    yield from map(_drawn, deep.diagrams)
    for note in (deep.dark, *deep.notes):
        yield _together("심층 주제의 짧은 글", [note.title, *note.body])
    yield _together("시사점", content.insights)
    yield from (_together("과제 제안", p.basis) for p in content.proposals)


def _ids(said) -> set[str]:
    return {i for s in said for i in s.sources}


def missing(content: Content, read: Mapping[str, str]) -> list[tuple[str, str, str]]:
    """집계 기간 없이 쓴 수 — [(자리, 수, 자료의 기간)]. 같은 덩이에 기간이 한 번 있으면 된다."""
    known = {i: periods_of(t) for i, t in read.items() if t}
    out: list[tuple[str, str, str]] = []
    for where, text, shown, sources in _pieces(content):
        if says_period(text):
            continue
        used = [*(f.measure for f in facts_in(text)), *(m for m in shown if m.value)]
        rows = [row for i in sources for row in known.get(i, ())]
        for m in used:
            period = next((p for k, p in rows if same_measure(m, k)), "")
            row = (where, m.text.replace(" ", ""), period)
            if period and row not in out:
                out.append(row)
    return out
