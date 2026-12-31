"""한 달에서 큰 소식 가려내기와 흐름표에 적을 짧은 이름 (ADR 0147). 순수 함수.

크기는 규칙의 어림이다: 나라의 계획·법인가, 조 단위의 돈이 걸렸는가, 여러 자료가 다뤘는가. 새로
찾은 주에는 핵심 기사를 정한 사람이 없으므로 이 어림으로 하나를 정해 주간호의 핵심 기사처럼 지킨다.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence

from rra.domain.models.periodical import NewsItem, Period, Suggestion, WeekChoice
from rra.domain.rules import periodical_period as periods
from rra.domain.rules.periodical_plans import ends_as_verb

SHORT = 45  # 흐름표의 한 줄
_TRILLION = re.compile(r"\d\s?조(?:\s?[\d,]+억)?\s?원")
_NOTE = re.compile(r"^\s*(?:\[[^\]]{1,12}\]|<[^>]{1,12}>)\s*")
_SLOGAN = re.compile(r"^\s*[\"“'‘][^\"”'’]{4,}[\"”'’]\s*[,:]?\s*(?=\S)")
_TAIL = re.compile(r"\s*[\"“'‘][^\"”'’]{8,}[\"”'’]\s*$")  # 뒤에 붙은 구호
_NOT_NAME = re.compile(r"(?:게|도록|히|에서|으로|을|를)$")  # "더 편리하게"
_ASIDE = re.compile(r"\s?\([^()]*\)")
_LINK = re.compile(r"(?:은|는|을|를|의|한|된|할|에|로|담은|이른바)$")
_DEED = re.compile(r"([가-힣]+(?:·[가-힣]+)*?)(할 (?:예정|계획)|하기로|했|한다|됐|되었)")


def scale(item: NewsItem, big: Sequence[str]) -> int:
    """0~2 — 나라의 계획·법, 조 단위의 돈."""
    said = f"{item.title}\n{item.summary}"
    return any(w in said for w in big) + bool(_TRILLION.search(said))


def points(
    pick: Suggestion, items: Mapping[str, NewsItem], news: Collection[str], big: Sequence[str]
) -> int:
    """핵심 후보의 무게 — 주간의 무게(0~2)에 크기(0~2)와, 보도자료(`news` 갈래) 여럿이 다룬 일이면
    하나를 더한다."""
    own = [items[i] for i in pick.items if i in items]
    told = sum(1 + len(i.also) for i in own if i.lane in news)
    most = max((i.weight + scale(i, big) for i in own), default=0)
    return most + (told > 1)


def with_leads(
    period: Period,
    items: Sequence[NewsItem],
    picks: Collection[str],
    weeks: Sequence[WeekChoice],
    news: Collection[str],
    big: Sequence[str],
) -> list[NewsItem]:
    """새로 찾은 주마다 가장 큰 소식에 핵심 기사의 무게를 준다. 이미 정한 주는 그대로 — 담당자가
    그 소식을 빼도 다른 것을 대신 올리지 않는다."""
    chosen = set()
    spans = {w.start: w for w in periods.weeks_of(period)}
    for w in weeks:
        week = spans.get(w.start)
        own = [i for i in items if week and periods.within(i.published, week)]
        if w.choice != "find" or any(i.weight == 2 for i in own):
            continue
        rows = [i for i in own if i.id in picks and i.summary]
        rows = [i for i in rows if i.lane in news] or rows
        if rows:  # 같으면 받은 차례
            chosen.add(max(rows, key=lambda i: scale(i, big) + bool(i.also)).id)
    return [i.model_copy(update={"weight": 2}) if i.id in chosen else i for i in items]


def leads_by_week(period: Period, items: Sequence[NewsItem]) -> list[tuple[int, NewsItem]]:
    """(몇째 주, 그 주의 핵심 소식)."""
    return [
        (w.number, i)
        for w in periods.weeks_of(period)
        for i in items
        if i.weight == 2 and periods.within(i.published, w)
    ]


# ── 짧은 이름 ─────────────────────────────────────────────
def _bare(title: str) -> str:
    """제목에서 머리표·구호·괄호를 뗀 이름."""
    said = _TAIL.sub("", _SLOGAN.sub("", _NOTE.sub("", title)))
    said = _ASIDE.sub("", said).translate(str.maketrans("", "", "「」『』"))
    return " ".join(said.split()).strip(" .")


def _planned(summary: str, big: Sequence[str]) -> str:
    """요약이 말하는 계획·법의 이름과 한 일 — "제3차 가상망 기본계획 고시 예정"."""
    first = summary.split(". ")[0]
    names = "|".join(map(re.escape, sorted(big, key=len, reverse=True)))
    if not names:
        return ""
    m = re.search(rf"제\d+차\s(?:[가-힣·]+\s)?[가-힣·]*(?:{names})", first)
    m = m or re.search(rf"(?:[가-힣·]+\s){{0,2}}[가-힣·]*(?:{names})", first)
    if m is None:
        return ""
    words = m[0].split()
    cut = max((n for n, w in enumerate(words[:-1], 1) if _LINK.search(w)), default=0)
    name = " ".join(words[cut:])
    deed = _DEED.search(first[m.end() :])
    if deed is None:
        return name
    ahead = " 예정" if deed[2].startswith("할") or deed[2] == "하기로" else ""
    return f"{name} {deed[1]}{ahead}"


def short_names(item: NewsItem, big: Sequence[str]) -> list[str]:
    """흐름표의 줄로 쓸 명사로 끝나는 짧은 이름 — 우리말 제목, 요약이 말하는 계획의 이름 차례."""
    found = [_bare(item.title), _planned(item.summary, big)]
    ours = [t for t in found if re.search("[가-힣]", t)]
    return [t for t in ours if is_name(t)]


def is_name(text: str) -> bool:
    """흐름표의 줄이 될 만큼 짧고 명사로 끝나는가."""
    return len(text) <= SHORT and not ends_as_verb(text) and not _NOT_NAME.search(text)


def headline(item: NewsItem, big: Sequence[str]) -> str:
    """핵심 후보의 제목 — 짧은 이름, 없으면 우리말 제목, 그것도 없으면 요약의 첫 문장."""
    if names := short_names(item, big):
        return names[0]
    first = item.summary.split(". ")[0].rstrip(". ")
    said = item.title if re.search("[가-힣]", item.title) or not first else first
    return said if len(said) <= 100 else f"{said[:99]}…"
