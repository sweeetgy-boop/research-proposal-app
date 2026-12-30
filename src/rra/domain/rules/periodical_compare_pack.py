"""견줄 글을 묶기 (ADR 0147) — 같은 자료를 쓰는 글끼리 묶고, 자료는 그 글들에 필요한 문단만. 순수.

자료를 글마다 통째로 보내면 묶음이 늘어 다 묻지 못한다. 자료마다 그 자료를 쓰는 글들과 낱말·수가
겹치는 문단을 먼저 고르고, 남는 자리는 앞에서부터 채운다(글을 쓴 AI 도 앞부분을 보았다). 뺀 자리에는
`CUT` 을 적어 AI 가 안다. 정한 번수 안에 다 들어가지 않으면 자료의 몫을 줄인다.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from rra.domain.models.periodical_settings import PeriodicalCompareSettings
from rra.domain.rules import periodical_compare as rules
from rra.domain.rules import periodical_compare_plant as plant
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.periodical_numbers import canonical
from rra.domain.rules.report_compare import Item

CUT = "(가운데 줄임)"
_PIECE = 400  # 이보다 긴 문단은 문장에서 나눈다
_LONGEST = 600
_CLOSEST = 4  # 글 하나에 먼저 고르는 문단
_SMALLEST = 1000  # 자료의 몫을 이보다 줄이지 않는다
_WORDS = re.compile(r"\d+(?:[.,]\d+)*|[A-Za-z]{3,}|[가-힣]{2,}")
_BREAK = re.compile(r"(?<=[.!?。])\s+")


# ── 자료에서 문단 고르기 ──────────────────────────────────
def _pieces(body: str) -> list[tuple[int, int]]:
    """문단의 자리 — 긴 문단은 문장을 모아 `_PIECE` 자쯤으로."""
    out: list[tuple[int, int]] = []
    for line in re.finditer(r"[^\n]*\S[^\n]*", body):
        start, end = line.span()
        cuts = [m.end() for m in _BREAK.finditer(body, start, end)]
        at = start
        for n, cut in enumerate([*cuts, end]):
            after = [*cuts, end][n + 1] if n < len(cuts) else None
            if after is None or after - at > _PIECE:
                while cut - at > _LONGEST:
                    out.append((at, at + _LONGEST))
                    at += _LONGEST
                if cut > at:
                    out.append((at, cut))
                at = cut
    return out


def _marks(text: str) -> set[str]:
    """견줄 말 — 수, 로마자 낱말, 한글 두 글자씩(조사가 달라도 겹치게)."""
    out: set[str] = set()
    for word in _WORDS.findall(canonical(text)):
        if "가" <= word[0] <= "힣":
            out |= {word[n : n + 2] for n in range(len(word) - 1)}
        else:
            out.add(word.lower().replace(",", ""))
    return out


class Body:
    """자료의 글 하나와 그것을 쓰는 글들 — 어느 문단부터 보낼지는 한 번만 정한다."""

    def __init__(self, text: str, said: Iterable[str]):
        self._text = text
        self._spans = _pieces(text)
        self._order = self._ranked([_marks(t) for t in said]) if self._spans else []

    def _ranked(self, wanted: Sequence[set[str]]) -> list[int]:
        marks = [_marks(self._text[a:b]) for a, b in self._spans]
        seen = Counter(m for one in marks for m in one)
        worth = {
            m: math.log(1 + len(marks) / n) * (3 if m[0].isdigit() else 1) for m, n in seen.items()
        }
        near = []  # 글마다 가까운 문단의 차례
        for want in wanted:
            score = [sum(worth[m] for m in sorted(want & have)) for have in marks]
            near.append(sorted((n for n, x in enumerate(score) if x), key=lambda n: (-score[n], n)))
        order = [0]
        for k in range(_CLOSEST):
            for best in near:
                order += best[k : k + 1]
            if k == 0:  # 가장 가까운 문단은 앞뒤도 — "이는" 이 받는 말과 붙은 조건
                order += [n + d for best in near for n in best[:1] for d in (1, -1)]
        order += range(len(marks))
        return [n for n in dict.fromkeys(order) if 0 <= n < len(marks)]

    def cut(self, room: int) -> str:
        """`room` 자 안에서 고른 문단들 — 원래 차례대로."""
        text, spans = self._text, self._spans
        if len(text) <= room:
            return text
        chosen: set[int] = set()
        gap = len(CUT) + 2
        used = gap
        ends = [*(start for start, _ in spans[1:]), len(text)]
        for n in self._order:
            # 이미 고른 문단과 붙으면 줄임 표시가 그만큼 줄어든다
            size = ends[n] - spans[n][0] + gap * (1 - (n - 1 in chosen) - (n + 1 in chosen))
            if used + size <= room:
                chosen.add(n)
                used += size
        out: list[str] = []
        last = -1
        for n in sorted(chosen):
            a, b = spans[n]
            if out and n == last + 1:
                out[-1] += text[spans[last][1] : b]
            else:
                out += [CUT] * (n > last + 1) + [text[a:b]]
            last = n
        return "\n".join([*out, *([CUT] if last < len(spans) - 1 else [])])


# ── 묶기 ─────────────────────────────────────────────────
@dataclass(frozen=True)
class Pack:
    """한 번에 묻는 것 — 글들과, 앱이 일부러 뜻을 바꿔 끼운 글 하나(`at` 의 자리)."""

    questions: tuple[rules.Question, ...]
    items: tuple[Item, ...]
    at: int

    def read(self, got: Mapping[int, Sequence]) -> dict[str, Sequence | None]:
        """{지문: 표시}. 끼운 글까지 같다고 했거나 답하지 않았으면 이 묶음의 답은 믿지 않는다."""
        ok = self.caught(got)
        return {
            q.key: got.get(n + (n >= self.at)) if ok else None for n, q in enumerate(self.questions)
        }

    def caught(self, got: Mapping[int, Sequence]) -> bool:
        return bool(got.get(self.at))


class Sources:
    """물을 글들이 바탕으로 한 소식 — 소식 하나의 글은 그것을 쓰는 글들에 맞춘 하나다."""

    def __init__(self, found: Sequence[rules.Question], base: texts.Ground):
        using: dict[str, list[str]] = {}
        for q in found:
            for i in q.sources:
                if i in base.items:
                    using.setdefault(i, []).append(f"{q.before} {q.text}")
        self._base = base
        self._bodies = {i: Body(base.texts.get(i, "").strip(), said) for i, said in using.items()}

    def within(self, share: int) -> dict[str, tuple[str, str]]:
        """소식 번호 → (번호, 자료의 글) — 자료마다 `share` 자까지."""
        return {
            i: (i, rules.source_text(self._base, i, body.cut, share))
            for i, body in self._bodies.items()
        }


def _grouped(
    found: Sequence[rules.Question], said: Mapping[str, tuple[str, str]], chars: int, most: int
) -> list[list[rules.Question]]:
    """여러 자료를 쓰는 글부터 자리를 잡고, 나머지는 제 자료가 이미 있는 묶음으로."""
    groups: list[tuple[list[rules.Question], set[str]]] = []
    sizes: list[int] = []
    order = {i: n for n, i in enumerate(said)}
    for q in sorted(found, key=lambda q: (-len(q.sources), [order.get(i, -1) for i in q.sources])):
        own = len(q.before) + len(q.text)
        best, cost = -1, 0
        for n, (inside, have) in enumerate(groups):
            more = own + sum(len(said[i][1]) for i in q.sources if i in said and i not in have)
            if len(inside) < most and sizes[n] + more <= chars and (best < 0 or more < cost):
                best, cost = n, more
        if best < 0:
            groups.append(([], set()))
            sizes.append(0)
            best, cost = -1, own + sum(len(said[i][1]) for i in q.sources if i in said)
        groups[best][0].append(q)
        groups[best][1].update(q.sources)
        sizes[best] += cost
    return [inside for inside, _ in groups]


def fitted(
    found: Sequence[rules.Question],
    base: texts.Ground,
    cfg: PeriodicalCompareSettings,
    calls: int,
) -> tuple[list[list[rules.Question]], dict[str, tuple[str, str]]]:
    """(묶음들, 자료의 글) — `calls` 번 안에 들어갈 때까지 자료의 몫을 줄인다."""
    most = cfg.batch_sentences - 1  # 끼우는 글의 자리
    chars = cfg.batch_chars - plant.LONGEST
    calls = max(calls, math.ceil(len(found) / most))
    widest = max((len(q.sources) for q in found), default=1)
    share = min(cfg.source_chars, max(_SMALLEST, chars * 9 // 10 // widest))
    sources = Sources(found, base)
    while True:
        said = sources.within(share)
        groups = _grouped(found, said, chars, most)
        if len(groups) <= calls or share <= _SMALLEST:
            return groups, said
        share = max(_SMALLEST, share * 4 // 5)


def packs(
    found: Sequence[rules.Question], base: texts.Ground, cfg: PeriodicalCompareSettings
) -> list[Pack]:
    """물을 묶음들. `max_calls` 를 넘은 것은 묻지 않는다."""
    groups, said = fitted(found, base, cfg, cfg.max_calls)
    out = []
    for group in groups[: cfg.max_calls]:
        items = [
            Item(q.text, tuple(said[i] for i in q.sources if i in said), q.before, q.look)
            for q in group
        ]
        used = list(dict.fromkeys(e for item in items for e in item.evidence))
        at, extra = plant.planted(used, {q.text for q in group})
        at %= len(items) + 1
        out.append(Pack(tuple(group), (*items[:at], extra, *items[at:]), at))
    return out
