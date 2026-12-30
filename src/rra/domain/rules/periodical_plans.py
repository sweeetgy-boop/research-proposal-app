"""계획을 한 일처럼 말하는 제목 (ADR 0147) — "불편을 줄인다" 가 아니라 "줄이기로 했다". 순수 함수.

막지 않는다: 제목이 어느 문장의 것인지는 겹치는 낱말로 어림한 것이라, 한 번 더 부탁하고 그래도
남으면 담당자에게 알린다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from rra.domain.models.periodical_content import Content, MonthlyContent, Sentence

PLANS = re.compile(
    r"예정|방침|계획(?:이다|이며|이라|했|\s?중|을 밝|을 세)|\s계획[.\s]*$|기로\s?(?:했|한|하)"
    r"|추진(?:한다|할|하기로|하고 있|\s?중)|겠다고|앞두"
)
SAID = re.compile(r"계획|예정|방침|목표|추진|기로|앞두|겠다|나선다|려\s?한다|검토|준비|구상")
_END = re.compile(r"([가-힣])다[\"'”’)\]]*$")
_BREAK = re.compile(r"(?<=[.!?])\s+|\n|□|ㅇ\s")
_WORD = re.compile(r"[가-힣]{2,}")
_SS = 20  # 받침 ㅆ 의 자리


def _stems(text: str) -> set[str]:
    return {w[:2] for w in _WORD.findall(text)}


def _nearest(title: str, parts: Sequence[str], least: int) -> list[str]:
    """제목과 낱말이 가장 많이 겹치는 문장들."""
    own = _stems(title)
    scored = [(len(own & _stems(p)), p) for p in parts]
    most = max((n for n, _ in scored), default=0)
    return [p for n, p in scored if n == most] if most >= least else []


def hides_plan(title: str, body: Sequence[str], source: str) -> bool:
    """제목은 "~한다"·"~했다" 로 끝나는데 본문이나 자료의 그 문장은 계획·예정인가."""
    said = " ".join(title.split())
    end = _END.search(said)
    if end is None or SAID.search(said):
        return False
    done = (ord(end[1]) - 0xAC00) % 28 == _SS
    near = _nearest(said, body, 1) if done else body
    near = [*near, *_nearest(said, _BREAK.split(source), 2)]
    return any(PLANS.search(p) for p in near)


def missing(content: Content, read: Mapping[str, str]) -> list[tuple[str, str]]:
    """계획이 드러나지 않는 제목 — [(자리, 제목)]. 사람이 쓴 제목은 보지 않는다."""
    blocks: list[tuple[str, Sentence, list[Sentence]]] = [
        ("한눈에", h.title, h.body) for h in content.highlights
    ]
    if isinstance(content, MonthlyContent):
        deep = content.deep
        blocks.append(("심층 주제", deep.title, deep.body))
        blocks += [("심층 주제의 짧은 글", n.title, n.body) for n in (deep.dark, *deep.notes)]
        blocks += [("한 달의 흐름", x.text, []) for w in content.flow.weeks for x in w.lines]
    else:
        blocks.append(("핵심 기사", content.lead.title, content.lead.body))
    blocks += [("분야별 소식", r.title, r.body) for r in content.news]
    return [
        (where, " ".join(title.text.split()))
        for where, title, body in blocks
        if title.by == "ai"
        and title.text
        and hides_plan(
            title.text, [s.text for s in body], "\n".join(read.get(i, "") for i in title.sources)
        )
    ]
