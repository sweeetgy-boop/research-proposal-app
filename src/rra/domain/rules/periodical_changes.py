"""달라진 값과 때를 바로 옮겼는가 (ADR 0147). 순수 함수. 막지 않고 다시 부탁하거나 알린다.

- "30분에서 12분으로 줄어 18분을 줄였다" 를 "12분대 단축" 으로 — 12분은 줄어든 폭이 아니라 뒤의 값.
- 자료는 "9일 고시한다" 인데 "고시했다" 로, 또는 그 말을 그대로 옮겨 이미 지난 일을 앞일처럼.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from rra.domain.models.periodical import NewsItem, Period
from rra.domain.models.periodical_content import Content, MonthlyContent, Sentence
from rra.domain.models.periodical_diagram import BeforeAfter, Measure, Side
from rra.domain.rules import periodical_days as days
from rra.domain.rules.periodical_fields import news_of
from rra.domain.rules.periodical_fields import slot as field_slot
from rra.domain.rules.periodical_layout import notes_of, slots

_N = r"\d[\d,]*(?:\.\d+)?(?:\s?[만억조천])?"
_U = r"(?:시간|분기|분|초|개월|년|일|주|%p?|％|㎞|㎡|㎜|[a-zA-Z]{1,5}(?:/h)?|[가-힣]{1,3}?)"
_Q = rf"({_N})\s?({_U})((?:\s?{_N}\s?(?:분|초|개월))?)"
_ABOUT = r"(?:약|최대|평균|현재|기존)?\s?"
_TURN = (
    r"(?:단축|감소|절감|감축|축소|줄어|줄었|줄이|줄인|줄였|증가|늘어|늘었|늘리|늘린|늘렸|상승|확대)"
)
# "90분에서"·"90분 걸리던 것을"·"90분이던 시간을"
_FROM = r"(?:에서\s|(?:이나)?\s?(?:걸리던|들던|이던|이었던|였던)\s(?:[가-힣]{1,8}\s){0,2}?)"
_PAIR = re.compile(
    rf"(?<![\d.,]){_Q}(?:\([^)]*\))?{_FROM}{_ABOUT}{_Q}(?:\([^)]*\))?(?:으로|로|까지)"
)
_CHANGE = re.compile(
    rf"(?<![\d.,]){_Q}\s?(대|가량|정도|여|이상)?\s?(?:이나|만큼|씩|을|를|이|가)?\s?{_TURN}"
)


@dataclass(frozen=True)
class Amount:
    value: str
    unit: str
    rest: str = ""  # "2시간 20분" 의 "20분"

    @property
    def text(self) -> str:
        return f"{self.value}{self.unit}{' ' if self.rest else ''}{self.rest}"


def _amount(value: str, unit: str, rest: str) -> Amount:
    return Amount(value.strip(), unit, re.sub(r"\s", "", rest))


def pairs(text: str) -> list[tuple[Amount, Amount]]:
    """ "30분에서 12분으로" — 한 자료가 스스로 견준 앞뒤의 값."""
    found = ((_amount(*m.group(1, 2, 3)), _amount(*m.group(4, 5, 6))) for m in _PAIR.finditer(text))
    return [(a, b) for a, b in found if a != b and a.unit == b.unit]


def _changes(text: str) -> list[tuple[Amount, str]]:
    return [(_amount(*m.group(1, 2, 3)), m[4] or "") for m in _CHANGE.finditer(text)]


def _same(said: Amount, loose: str, known: Amount) -> bool:
    """ "2시간대" 는 "2시간 20분" 을 줄여 적은 것이다."""
    value, other = (re.sub(r"[\s,]", "", x.value) for x in (said, known))
    if (value, said.unit) != (other, known.unit):
        return False
    return said.rest == known.rest or (not said.rest and bool(loose))


def _width(a: Amount, b: Amount) -> Amount | None:
    """두 값의 차 — "80분에서 40분으로" 는 40분을 줄인 것이기도 하다."""
    if a.rest or b.rest:
        return None
    try:
        gap = abs(Decimal(a.value.replace(",", "")) - Decimal(b.value.replace(",", "")))
    except InvalidOperation:  # "3만"
        return None
    return Amount(str(gap), a.unit)


def wrong_change(text: str, source: str) -> str:
    """달라진 폭으로 적었는데 자료에서는 앞이나 뒤의 값인 것 — 없으면 ""."""
    known = pairs(source)
    told = [a for a, _ in _changes(source)]
    for said, loose in _changes(text):
        widths = (w for pair in known if (w := _width(*pair)))
        if any(_same(said, loose, t) for t in (*told, *widths)):
            continue
        if any(_same(said, loose, x) for pair in known for x in pair):
            return said.text
    return ""


def _source(s: Sentence, read: Mapping[str, str]) -> str:
    return "\n".join(read.get(i, "") for i in s.sources)


def _lines(content: Content) -> Iterator[tuple[str, Sentence]]:
    """제목과 문장 — (자리의 이름, 글). AI 가 쓴 것만."""
    names = slots(content)
    rows: list[tuple[str, Sentence]] = []
    for h in content.highlights:
        rows += [(f"highlights.{h.id}", s) for s in (h.title, *h.body)]
    if isinstance(content, MonthlyContent):
        rows += [("flow", s) for s in content.flow.lead]
        rows += [("flow", x.text) for w in content.flow.weeks for x in w.lines]
        deep = content.deep
        rows += [("deep.title", deep.title), *(("deep.body", s) for s in deep.body)]
        rows += [(slot, s) for slot, n in notes_of(deep) for s in (n.title, *n.body)]
    else:
        rows += [("lead.title", content.lead.title)]
        rows += [("lead.body", s) for s in content.lead.body]
    for r in content.news:
        rows += [(f"news.{r.id}", s) for s in (r.title, *r.body)]
    for p in content.field_pages:
        rows += [(field_slot(p, "summary"), p.summary)]
        rows += [(name, s) for name, title, body in news_of(p) for s in (title, *body)]
    return ((names.get(slot, "글"), s) for slot, s in rows if s.text and s.by == "ai")


def misread(content: Content, read: Mapping[str, str]) -> list[tuple[str, str, str]]:
    """[(자리, 글, 폭으로 잘못 적은 값)]."""
    return [
        (where, s.text, wrong)
        for where, s in _lines(content)
        if (wrong := wrong_change(s.text, _source(s, read)))
    ]


def mistimed(
    content: Content, read: Mapping[str, str], items: Mapping[str, NewsItem], period: Period
) -> list[tuple[str, str]]:
    """[(자리, 글)] — 자료가 앞일로 적은 일을 끝난 일이나 이제 할 일로 쓴 것."""
    return [
        (where, s.text)
        for where, s in _lines(content)
        if any(
            days.mistimed(s.text, read.get(i, ""), items[i].published.value, period.end)
            for i in s.sources
            if i in items
        )
    ]


def two_values(said: Sequence[Sentence], title: str) -> BeforeAfter | None:
    """글이 말한 앞뒤의 값으로 만든 전후 비교 — 값 둘과 이름만 있는 틀. 없으면 None."""
    for s in said:
        for a, b in pairs(s.text):
            if a.rest or b.rest:  # 한 값으로 찍을 수 없다
                continue
            before, after = (Measure(value=x.value, unit=x.unit) for x in (a, b))
            return BeforeAfter(
                title=title,
                sources=s.sources,
                before=Side(label="이전", measure=before),
                after=Side(label="이후", measure=after),
            )
    return None
