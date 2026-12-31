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


def noun_hides_plan(text: str, source: str) -> bool:
    """명사로 끝나는 줄("○○ 개통")이 자료에서는 앞으로의 일인가."""
    said = " ".join(text.split())
    if _END.search(said) or SAID.search(said):
        return False
    return any(PLANS.search(p) for p in _nearest(said, _BREAK.split(source), 2))


def ends_as_verb(text: str) -> bool:
    return _END.search(text.rstrip(" .")) is not None


_CLAUSE = re.compile(r"(?<=[가-힣](?:고|며))[,\s]\s*|(?<=[.!?])\s+")
_DONE = re.compile(r"[가-힣](?:다|고|며|으며)[.,\s]*$")


def _done(clause: str) -> bool:
    """ "고시되었고"·"열렸다" — 이미 일어난 일로 말하는가."""
    if SAID.search(clause) or not (m := _DONE.search(clause)):
        return False
    before = clause[: m.start() + 1]
    return (ord(before[-1]) - 0xAC00) % 28 == _SS


def uneven(content: MonthlyContent) -> list[tuple[str, str]]:
    """흐름표에서는 하기로 한 일인데 다른 자리에서는 끝난 일로 말한 글 — [(자리, 글)]."""
    ahead = [x.text for w in content.flow.weeks for x in w.lines if SAID.search(x.text.text)]
    places = [("한 달의 흐름의 첫 글", s) for s in content.flow.lead]
    places += [("이달의 핵심", s) for h in content.highlights for s in (h.title, *h.body)]
    places += [("심층 주제 글", s) for s in content.deep.body]
    out = []
    for where, s in places:
        parts = [p for p in _CLAUSE.split(s.text) if p.strip()]
        for line in ahead:
            if s.by == "ai" and set(line.sources) & set(s.sources):
                # 긴 줄은 낱말 셋이 겹쳐야 같은 일이다
                near = _nearest(line.text, parts, 3 if len(line.text.split()) > 4 else 2)
                if any(map(_done, near)) and (where, s.text) not in out:
                    out.append((where, s.text))
    return out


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
    for p in content.field_pages:
        name = p.label or p.field
        blocks.append((name, p.title, p.body))
        blocks += [(f"{name} 그 밖의 소식", r.title, r.body) for r in p.others]
    out = []
    if isinstance(content, MonthlyContent):
        lines = [x.text for w in content.flow.weeks for x in w.lines if x.text.by == "ai"]
        out = [
            ("한 달의 흐름", s.text)
            for s in lines
            if noun_hides_plan(s.text, "\n".join(read.get(i, "") for i in s.sources))
        ]
    return out + [
        (where, " ".join(title.text.split()))
        for where, title, body in blocks
        if title.by == "ai"
        and title.text
        and hides_plan(
            title.text, [s.text for s in body], "\n".join(read.get(i, "") for i in title.sources)
        )
    ]
