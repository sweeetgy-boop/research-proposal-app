"""도해의 이름과 값이 자료에서도 짝인가 (ADR 0147). 순수 함수.

자료의 한 문장(표는 한 줄)에서 이름과 수를 함께 찾는다. 다른 이름의 수가 붙은 것이 분명할 때만
말한다 — 이름을 바꿔 적었거나 영어 자료를 우리말로 옮긴 도해는 알 수 없다. 막지 않고 알린다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from itertools import permutations

from rra.domain.models.periodical_diagram import Diagram, Measure
from rra.domain.rules.periodical_numbers import canonical, facts_in, same_measure

_BREAK = re.compile(r"(?<=[.!?])\s+|\n")
# 한 문장 안에서 서로 견주면 이름과 수의 차례가 엇갈린다 — "가는 나(8건)보다 많은 12건",
# "가는 나의 8건을 넘는 12건", "가는 나의 3배인 건수"
_AGAINST = re.compile(
    r"보다|대비|비해|비하|비교|견주|넘는|넘어|넘은|넘긴|넘겼|넘었|웃도|웃돌|밑도|밑돌|앞지르|앞질"
    r"|능가|못 미치|못미치|\d\s?배|두 배|세 배|갑절|곱절|절반|차이|많[은고다아]|적[은고다어]"
)
Pair = tuple[str, Measure]


def _shown(d: Diagram) -> list[Pair]:
    if d.kind == "before_after":
        rows: Sequence = [d.before, d.after]
    else:
        rows = d.steps if d.kind == "flow" else d.bars if d.kind == "bars" else []
    return [(r.label.strip(), r.measure) for r in rows if r.measure.value and r.label.strip()]


def _at(m: Measure, line: str) -> int:
    """이 값이 줄의 어디에 있는가 — 없으면 -1."""
    for f in facts_in(line):
        if same_measure(f.measure, m):
            return line.find(f.text)
    return -1


def _swapped(a: Pair, b: Pair, lines: Sequence[str]) -> bool:
    """`a` 의 이름에 `b` 의 값이 붙어 있고, 제 값이 붙은 줄은 하나도 없는가."""
    if same_measure(a[1], b[1]) or a[0] in b[0] or b[0] in a[0]:
        return False
    wrong = False
    for line in lines:
        name, other = line.find(a[0]), line.find(b[0])
        if name < 0 or _AGAINST.search(line):
            continue
        mine, theirs = _at(a[1], line), _at(b[1], line)
        if other >= 0 and mine >= 0 and theirs >= 0:
            if (name < other) == (mine < theirs):
                return False
            wrong = True
        elif mine >= 0:
            return False
        elif theirs >= 0 and other < 0:
            wrong = True
    return wrong


def swapped(d: Diagram | None, read: Mapping[str, str]) -> list[tuple[str, str]]:
    """자료에서는 다른 이름의 것인 값 — [(이름, 값)]."""
    if d is None or len(pairs := _shown(d)) < 2:
        return []
    text = "\n".join(read.get(i, "") for i in d.sources)
    lines = [canonical(x) for x in _BREAK.split(text) if x.strip()]
    found = [a for a, b in permutations(pairs, 2) if _swapped(a, b, lines)]
    return list(dict.fromkeys((name, m.text) for name, m in found))
