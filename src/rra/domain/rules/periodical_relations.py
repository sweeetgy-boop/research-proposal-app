"""글이 자료의 짜임을 바꾸지 않았는가 (ADR 0147) — 자료가 잇지 않은 두 사실을 까닭으로 이은 문장,
남의 말을 제 말처럼 쓴 문장, 무엇인지 말하지 않은 큰 숫자. 순수 함수.

어느 문장을 옮긴 것인지는 겹치는 낱말로 어림한다 — 막지 않고, 다시 부탁하거나 담당자에게 알린다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping, Sequence

from rra.domain.models.periodical_content import (
    BigFigure,
    Content,
    FieldPage,
    Highlight,
    LeadArticle,
    MonthlyContent,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Measure
from rra.domain.rules.periodical_numbers import facts_in, same_measure

_LINK = re.compile(
    r"[가-힣]+(?:어서|아서|여서|라서|돼서|져서|워서|해서|려서|므로)(?=[\s,])"
    r"|때문에|탓(?:에|으로)|덕분에|(?:로|으로) 인해|에 따라(?:서)?(?=[\s,])|따라서"
)
_NOT_LINK = re.compile(
    r"(?:대|통|관|위|비|의|더불|이|걸|나아|앞)(?:해|어|가|아)서$|^(?:이어서|그래서|나서)$"
)
_LEADING = re.compile(r"(이에 따라|이에|그래서|따라서|이 때문에|그 결과),?\s+")
_BREAK = re.compile(r"(?<=[.!?])\s+|\n|□|ㅇ\s")
_QUOTED = re.compile(r"[“\"]([^”\"]{15,600})[”\"]")
_TOLD = re.compile(
    r"(?:다|라|자)고\s|밝혔|밝힌|설명|강조|말했|말한|전했|덧붙|평가했|에 따르면|했다며"
)
_WORD = re.compile(r"[가-힣]{2,}")


def _stems(text: str) -> set[str]:
    return {w[:2] for w in _WORD.findall(text)}


def _links(text: str) -> Iterator[re.Match[str]]:
    for m in _LINK.finditer(text):
        if m[0].endswith("원인이어서") or not _NOT_LINK.search(m[0]):
            yield m


def joins(text: str, source: str) -> str:
    """자료에 없는 까닭으로 두 일을 이은 말 — 없으면 "". 우리말 자료만 견준다."""
    if len(_WORD.findall(source)) < 10:
        return ""
    parts = [p for p in _BREAK.split(source) if p.strip()]
    near = parts + [f"{a} {b}" for a, b in zip(parts, parts[1:], strict=False)]
    for m in _links(text):
        left, right = _stems(text[: m.end()]), _stems(text[m.end() :])
        if len(left) < 2 or len(right) < 2:
            continue
        said = any(
            any(True for _ in _links(p)) and len(left & (s := _stems(p))) > 1 and len(right & s) > 1
            for p in near
        )
        if not said:
            return m[0].strip()
    return ""


def speaks_for_itself(text: str, source: str) -> bool:
    """자료에서는 누군가의 말(따옴표 안)인데 문장은 사실처럼 말하는가."""
    if _TOLD.search(text):
        return False
    own = _stems(text)
    quoted = max((len(own & _stems(m[1])) for m in _QUOTED.finditer(source)), default=0)
    rest = _QUOTED.sub("\n", source)
    plain = max((len(own & _stems(p)) for p in _BREAK.split(rest)), default=0)
    return quoted >= 4 and quoted > plain


def says_figure(h: Highlight) -> bool:
    """큰 숫자가 제목이나 본문에 나오는가 — 숫자가 없으면 볼 것이 없다."""
    measure = h.figure.measure
    return not measure.value or any(tells(s, measure) for s in (h.title, *h.body))


def tells(s: Sentence, measure: Measure) -> bool:
    return any(same_measure(f.measure, measure) for f in facts_in(s.text))


def note_tells(lead: LeadArticle) -> bool:
    """핵심 기사의 큰 숫자 아래 설명이 그 수를 말하는가 — 숫자가 없으면 볼 것이 없다."""
    measure = lead.figure.measure
    return not measure.value or any(tells(s, measure) for s in lead.figure_note)


# 때와 차례는 크게 찍어도 무엇의 양인지 말하지 않는다
_NOT_BIG = re.compile(
    r"(?:년|년도|월|일|시|분기|차|차원|단계|호선|호기|회차|번째|등급|세대|개월|년차|층)$"
)
# 규모도 결과도 아닌 수 — 월간의 핵심에는 크게 찍지 않는다
_WEAK = re.compile(r"(?:년간|일간|주간|개월간|회|차례|번|가지|종)$")
_AMOUNT = re.compile(r"[\d.,]+\s?[조억만천]*")


def _said_amount(
    rows: Sequence[Sentence],
    read: Mapping[str, str],
    out: Measure | None = None,
    *,
    big: bool = False,
) -> BigFigure | None:
    """글이 말하고 자료에도 있는, 크게 찍을 수 있는 첫 수. `out` 과 같은 수는 뺀다. `big` 이면
    횟수·기간처럼 규모도 결과도 아닌 수를 뺀다."""
    for s in rows:
        for item in s.sources:
            known = facts_in(read.get(item, ""))
            for f in facts_in(s.text):
                m = f.measure
                if not m.unit or _NOT_BIG.search(m.unit) or (big and _WEAK.search(m.unit)):
                    continue
                if not _AMOUNT.fullmatch(m.value):
                    continue
                if out and out.value and same_measure(m, out):
                    continue
                if any(same_measure(k.measure, m) for k in known):
                    return BigFigure(item=item, measure=m)
    return None


def _explained(lead: LeadArticle, read: Mapping[str, str]) -> LeadArticle:
    """큰 숫자와 그 설명을 맞춘다: 그 수를 말하는 본문의 문장 → 설명이나 본문이 말하는 다른 수 →
    둘 다 비운다. 사람이 쓴 설명은 두고 본다."""
    if note_tells(lead) or any(s.by == "person" for s in lead.figure_note):
        return lead

    def plain(s: Sentence) -> list[Sentence]:
        return [s.model_copy(update={"bold": []})]

    measure = lead.figure.measure
    for s in lead.body:
        if tells(s, measure):
            return lead.model_copy(update={"figure_note": plain(s)})
    for s in (*lead.figure_note, *lead.body):
        if big := _said_amount([s], read):
            big = big.model_copy(update={"word": lead.figure.word})
            return lead.model_copy(update={"figure": big, "figure_note": plain(s)})
    return lead.model_copy(update={"figure": BigFigure(), "figure_note": []})


def body_for(article: LeadArticle) -> list[Sentence]:
    """'한눈에' 첫 줄에 옮길 핵심 기사의 문장 — 큰 숫자를 말하는 문장이 먼저."""
    measure = article.figure.measure
    if measure.value and (said := [s for s in article.body if tells(s, measure)]):
        return said[:1]
    return article.body[:1]


def word_instead[C: (WeeklyContent, MonthlyContent)](
    content: C,
    words: Mapping[str, str],
    read: Mapping[str, str] | None = None,
    gone: Mapping[str, Measure] | None = None,
) -> C:
    """글이 말하지 않는 큰 숫자는 낱말로 바꾼다. 빈 자리는 그 줄의 글이 말하는 다른 수, 없으면
    낱말로 채운다(`gone` 은 자료와 달라 뺀 수 — 다시 넣지 않는다). `words` 는 낱말이 없을 때 쓸
    소식의 분야 이름. 월간에서는 횟수·기간 같은 약한 수도 빈 자리로 본다. 사람이 고친 줄은 두고
    본다."""
    monthly = isinstance(content, MonthlyContent)
    rows = []
    for h in content.highlights:
        weak = monthly and h.figure.measure.value and _WEAK.search(h.figure.measure.unit)
        empty = weak or not (h.figure.measure.value or h.figure.word)
        by_ai = all(s.by == "ai" for s in (h.title, *h.body))
        out = (gone or {}).get(h.id, Measure())
        if (
            empty
            and by_ai
            and (big := _said_amount([*h.body, h.title], read or {}, out, big=monthly))
        ):
            h = h.model_copy(update={"figure": big})
        elif (empty or not says_figure(h)) and by_ai:
            word = h.figure.word or next((words[i] for i in h.title.sources if i in words), "")
            if word:
                item = h.figure.item or next(iter(h.title.sources), "")
                figure = BigFigure(item=item, word=word)
                h = h.model_copy(update={"figure": figure})
        rows.append(h)
    return content.model_copy(update={"highlights": rows})


def _loose(s: Sentence, read: Mapping[str, str]) -> Sentence:
    """자료에 없는 첫머리의 이음말("이에")을 뗀다 — 떼어도 문장은 온전하고 뜻을 더하지 않는다."""
    if s.by != "ai" or not (m := _LEADING.match(s.text)):
        return s
    if m[1] in _source(s, read):
        return s
    return s.model_copy(update={"text": s.text[m.end() :]})


def settled(content: WeeklyContent, read: Mapping[str, str]) -> WeeklyContent:
    """AI 가 막 쓴 글에서 규칙만으로 바로잡을 것: 자료에 없는 첫머리 이음말을 떼고, 핵심
    기사의 큰 숫자와 그 설명을 맞춘다. 걸린 문장을 뺀 **다음에** 부른다."""

    def loose(rows: Sequence[Sentence]) -> list[Sentence]:
        return [_loose(s, read) for s in rows]

    lead = content.lead.model_copy(update={"body": loose(content.lead.body)})
    lead = _explained(lead, read)
    return content.model_copy(
        update={
            "lead": lead,
            "highlights": [
                h.model_copy(update={"body": loose(h.body)}) for h in content.highlights
            ],
            "news": [r.model_copy(update={"body": loose(r.body)}) for r in content.news],
            "field_pages": [_page_loose(p, loose) for p in content.field_pages],
        }
    )


def _page_loose(p: FieldPage, loose: Callable[[Sequence[Sentence]], list[Sentence]]) -> FieldPage:
    others = [r.model_copy(update={"body": loose(r.body)}) for r in p.others]
    return p.model_copy(update={"body": loose(p.body), "others": others})


def month_settled(content: MonthlyContent, read: Mapping[str, str]) -> MonthlyContent:
    """월간의 `settled` — 자료에 없는 첫머리 이음말을 뗀다."""

    def loose(rows: Sequence[Sentence]) -> list[Sentence]:
        return [_loose(s, read) for s in rows]

    deep = content.deep
    notes = [n.model_copy(update={"body": loose(n.body)}) for n in deep.notes]
    dark = deep.dark.model_copy(update={"body": loose(deep.dark.body)})
    parts = {"body": loose(deep.body), "dark": dark, "notes": notes}
    return content.model_copy(
        update={
            "highlights": [
                h.model_copy(update={"body": loose(h.body)}) for h in content.highlights
            ],
            "deep": deep.model_copy(update=parts),
            "news": [r.model_copy(update={"body": loose(r.body)}) for r in content.news],
            "field_pages": [_page_loose(p, loose) for p in content.field_pages],
            "insights": loose(content.insights),
        }
    )


def _sentences(content: Content) -> Iterator[tuple[str, Sentence]]:
    for h in content.highlights:
        yield from (("한눈에", s) for s in h.body)
    if isinstance(content, MonthlyContent):
        yield from _month_sentences(content)
    else:
        yield from (("핵심 기사", s) for s in content.lead.body)
    for r in content.news:
        yield from (("분야별 소식", s) for s in r.body)
    for p in content.field_pages:
        name = p.label or p.field
        yield from ((name, s) for s in p.body)
        yield from ((f"{name} 그 밖의 소식", s) for r in p.others for s in r.body)


def _month_sentences(content: MonthlyContent) -> Iterator[tuple[str, Sentence]]:
    yield from (("한 달의 흐름", s) for s in content.flow.lead)
    yield from (("한 달의 흐름", x.text) for w in content.flow.weeks for x in w.lines)
    deep = content.deep
    yield from (("심층 주제", s) for s in deep.body)
    yield from (("심층 주제의 단계", c.text) for s in deep.stages for c in s.cases)
    for n in (deep.dark, *deep.notes):
        yield from (("심층 주제의 짧은 글", s) for s in n.body)
    yield from (("과제 제안", s) for p in content.proposals for s in p.basis)


def _source(s: Sentence, read: Mapping[str, str]) -> str:
    return "\n".join(read.get(i, "") for i in s.sources)


def unjoined(content: Content, read: Mapping[str, str]) -> list[tuple[str, str, str]]:
    """[(자리, 잇는 말, 문장)] — AI 가 쓴 것만."""
    return [
        (where, link, s.text)
        for where, s in _sentences(content)
        if s.by == "ai" and (link := joins(s.text, _source(s, read)))
    ]


def unattributed(content: Content, read: Mapping[str, str]) -> list[tuple[str, str]]:
    return [
        (where, s.text)
        for where, s in _sentences(content)
        if s.by == "ai" and speaks_for_itself(s.text, _source(s, read))
    ]


def unsaid(rows: Sequence[Highlight]) -> list[tuple[str, str]]:
    """[(제목, 큰 숫자)]."""
    return [(h.title.text, h.figure.measure.text) for h in rows if not says_figure(h)]
