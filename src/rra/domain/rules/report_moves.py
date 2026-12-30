"""고치며 다른 문단으로 옮겨 간 글 — 나누기·합치기·잘라 붙이기 (ADR 0140 덧붙임 3). 순수 함수.

있던 문단에서 없어진 문장이 다른 문단에 새로 나타나면 옮긴 것이다. 그 문장의 출처와 '견주어 볼 곳'
표시가 따라간다(`Moves.to`). 옮기며 고친 문장은 같은 글이라 할 수 없으므로 잇지 않고, 그 흔적이 있는
자리를 말한다(`Moves.lost`) — 말없이 없애지 않는다. 있던 자리에 그대로 있는 글(베낀 글)과 흔적 없이
지운 글은 옮긴 것이 아니다.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from rra.domain.models.final_report import CheckNote, Paragraph
from rra.domain.rules.source_outline import tight

MIN_MOVED = 10  # 이보다 짧은 글은 다른 글 속에 우연히 들어 있을 수 있다 (띄어쓰기를 뺀 글자 수)
MIN_SENTENCE = 4  # 문장 하나가 통째로 같을 때 — "1." 같은 조각은 옮긴 문장이 아니다
ALIKE = 0.35  # 고친 문장으로 볼 만큼 남은 글(세 글자씩)의 몫
_GRAM = 3
_END = re.compile(r"(?<=[.!?。])\s+|(?<=[.!?。][”\"’')\]])\s+")


def sentences(text: str) -> list[str]:
    return [s for s in _END.split(text.strip()) if s]


def same_check(c: CheckNote) -> tuple[str, str]:
    return tight(c.text), c.reason


def check_in(check: CheckNote, text: str) -> CheckNote | None:
    """이 글에 있는 표시 — 띄어쓰기만 달라졌으면 지금 글에 맞춘다."""
    if check.text in text:
        return check
    letters = r"\s*".join(map(re.escape, tight(check.text)))
    found = re.search(letters, text) if letters else None
    return check.model_copy(update={"text": found[0]}) if found else None


@dataclass
class Came:
    """문단 하나로 옮겨 온 것."""

    owners: list[Paragraph] = field(default_factory=list)
    checks: list[CheckNote] = field(default_factory=list)


@dataclass(frozen=True)
class Lost:
    """잇지 못한 것. `at` = 고친 글이 있는 문단의 번호(문단이 아닌 칸이면 그 칸의 이름)."""

    at: str
    text: str  # 있던 문장
    check: bool  # 표시인가, 출처인가


@dataclass(frozen=True)
class _Part:
    owner: int
    text: str  # 띄어쓰기를 뺀 글
    said: str
    check: CheckNote | None = None


class Moves:
    """before·after: 고치기 전과 뒤의 문단들 (번호가 같으면 같은 문단)."""

    def __init__(self, before: Iterable[Paragraph], after: Iterable[Paragraph]):
        self.before = {p.id: p for p in before}
        self.after = {p.id: p for p in after}
        self.cut: list[Paragraph] = []
        self.parts: list[_Part] = []
        self._heads: dict[str, list[int]] = defaultdict(list)  # 첫 열 글자 → 긴 조각
        self._whole: dict[str, list[int]] = defaultdict(list)  # 짧은 문장 → 조각
        self._short: list[int] = []  # 짧은 표시
        self._grams: dict[str, dict[int, None]] = defaultdict(dict)  # 세 글자 → 글을 잃은 문단
        for p in self.before.values():
            if (p.refs or p.checks) and tight(p.text) and self._text(p.id) != tight(p.text):
                self._add(p)
        self.landed: set[int] = set()
        self._came = {p.id: self._arrivals(p) for p in self.after.values() if self._changed(p)}

    def _text(self, id_: str) -> str:
        p = self.after.get(id_)
        return tight(p.text) if p else ""

    def _changed(self, p: Paragraph) -> bool:
        was = self.before.get(p.id)
        return bool(p.text.strip()) and (was is None or tight(was.text) != tight(p.text))

    def _add(self, p: Paragraph) -> None:
        owner, whole, left = len(self.cut), tight(p.text), self._text(p.id)
        self.cut.append(p)
        for i in range(len(whole)):
            self._grams[whole[i : i + _GRAM]][owner] = None
        said = [(s, None) for s in dict.fromkeys([*sentences(p.text), p.text])]
        for text, check in [*said, *((c.text, c) for c in p.checks)]:
            flat = tight(text)
            if not flat or whole.count(flat) <= left.count(flat):
                continue  # 있던 자리에 그대로 있다
            n = len(self.parts)
            self.parts.append(_Part(owner, flat, text, check))
            if len(flat) >= MIN_MOVED:
                self._heads[flat[:MIN_MOVED]].append(n)
            elif check is not None:
                self._short.append(n)
            elif len(flat) >= MIN_SENTENCE:
                self._whole[flat].append(n)

    def _found(self, p: Paragraph, text: str) -> Iterator[int]:
        for i in range(len(text) - MIN_MOVED + 1):
            yield from self._heads.get(text[i : i + MIN_MOVED], ())
        for s in sentences(p.text):
            yield from self._whole.get(tight(s), ())
        yield from self._short

    def _arrivals(self, p: Paragraph) -> Came:
        text, was = tight(p.text), self.before.get(p.id)
        had = tight(was.text) if was else ""
        owners: set[int] = set()
        checks: list[int] = []
        for n in sorted(set(self._found(p, text))):
            part = self.parts[n]
            if self.cut[part.owner].id == p.id or text.count(part.text) <= had.count(part.text):
                continue
            self.landed.add(n)
            if part.check is None:
                owners.add(part.owner)
            else:
                checks.append(n)
        if was is None:  # 문장 가운데를 나눈 조각
            for owner in self._grams.get(text[:_GRAM], ()):
                old = self.cut[owner]
                if text in tight(old.text) and text not in self._text(old.id):
                    owners.add(owner)
        found = [check_in(self.parts[n].check, p.text) for n in checks]
        return Came([self.cut[o] for o in sorted(owners)], [c for c in found if c])

    def to(self, id_: str) -> Came:
        return self._came.get(id_) or Came()

    # ── 잇지 못한 것 ──────────────────────────────────────
    def lost(
        self, made: Sequence[Paragraph], other: Mapping[str, tuple[str, str]] | None = None
    ) -> list[Lost]:
        """made: 이어 붙인 뒤의 문단들. other: 문단이 아닌 고친 칸의 (전, 뒤) 글."""
        traces = _Traces(self, other or {})
        now = {p.id: p for p in made}
        number = {p.id: n for n, p in enumerate(self.cut)}
        homes: dict[int, list[str]] = defaultdict(list)  # 글이 조금이라도 옮겨 간 자리
        for id_, came in self._came.items():
            for p in came.owners:
                homes[number[p.id]].append(id_)
        seen: dict[int, list[tuple[_Part, list[str]]]] = defaultdict(list)
        for n, part in enumerate(self.parts):
            if part.check is None and part.text == tight(self.cut[part.owner].text):
                if len(sentences(part.said)) > 1:
                    continue  # 문단 전체 — 문장마다 본다
            if n not in self.landed:
                seen[part.owner].append((part, traces.of(part.text)))
        out: dict[Lost, None] = {}
        for owner, parts in seen.items():
            p = self.cut[owner]
            spots = [*homes[owner], *(at for _, found in parts for at in found)]
            for part, found in parts:
                if part.check is not None:
                    at = [p.id] if p.id in now else [*found, *spots]
                    if at:
                        out[Lost(at[0], part.said, check=True)] = None
                    continue
                for at in found:
                    if p.refs and not (at in now and all(r in now[at].refs for r in p.refs)):
                        out[Lost(at, part.said, check=False)] = None
        return list(out)


class _Traces:
    """새로 나타난 글에 남은 옛 문장의 흔적 — 그 자리에 전부터 있던 글은 뺀다."""

    def __init__(self, moves: Moves, other: Mapping[str, tuple[str, str]]):
        self.where: dict[str, list[str]] = defaultdict(list)
        places = [
            (p.id, was.text if (was := moves.before.get(p.id)) else "", p.text)
            for p in moves.after.values()
            if moves._changed(p)
        ]
        places += [(key, was, now) for key, (was, now) in other.items()]
        for at, was, now in places:
            for gram in Counter(_grams(tight(now))) - Counter(_grams(tight(was))):
                self.where[gram].append(at)

    def of(self, text: str) -> list[str]:
        grams = set(_grams(text))
        votes = Counter(at for g in grams for at in self.where.get(g, ()))
        return [at for at, n in votes.most_common() if n >= ALIKE * len(grams)]


def _grams(text: str) -> list[str]:
    return [text[i : i + _GRAM] for i in range(max(1, len(text) - _GRAM + 1))] if text else []
