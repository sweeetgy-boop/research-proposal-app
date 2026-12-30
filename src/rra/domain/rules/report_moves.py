"""고치며 다른 문단으로 옮겨 간 글 — 나누기·합치기·잘라 붙이기 (ADR 0140 덧붙임 3). 순수 함수.

원칙: **확실할 때만 잇고, 아니면 붙이지 않고 알린다.** 없는 출처가 붙는 것이 잃는 것보다 나쁘다.

- 견주는 단위는 문장이다. 있던 문단에서 빠진 문장과 다른 문단에 새로 나타난 문장이 처음부터 끝까지
  같아야 하고, 이어진 문장은 한 묶음(`_Run`)으로 본다.
- 묶음은 한 곳에만 있던 글이 `SURE` 자 이상이어야 옮긴 것이다. 흔한 말·흔한 끝 문장은 사람이 새로 쓴
  것과 가릴 수 없다. 편집 화면에서 나눈 조각(번호가 원래 문단에서 왔다)은 짧거나 흔해도 된다.
- 견주어 볼 표시는 너그럽게 잇는다 — 문장이 통째로 같으면 짧아도 된다. 경고는 없어지는 쪽이 나쁘다.
- 잇지 않았는데 옛 문장이나 그 흔적이 있으면 `lost` 가 자리를 말한다. 흔적 없이 지운 글은 말하지
  않는다.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import cached_property

from rra.domain.models.final_report import CheckNote, Paragraph
from rra.domain.rules.source_outline import tight

SURE = 20  # 이만큼 같으면 옮긴 글이다 (띄어쓰기를 뺀 글자 수)
PIECE = 10  # 나눈 조각이 문장의 가운데 토막일 때
ALIKE = 0.33  # 고친 문장으로 볼 만큼 남은 글(세 글자씩)의 몫
_GRAM = 3
# "…했다.다음 글" 처럼 붙어 있어도 한글 뒤의 마침표는 문장의 끝이다 (문단을 합친 자리)
_END = re.compile(
    r"(?<=[.!?。])\s+|(?<=[.!?。][”\"’')\]])\s+|(?<=[가-힣][.!?])(?=[^\s.!?”\"’')\]])"
)


def sentences(text: str) -> list[str]:
    return [s for s in _END.split(text.strip()) if s]


def _tight(text: str) -> list[str]:
    return [t for s in sentences(text) if (t := tight(s))]


def _says(text: str) -> bool:
    """말이 든 글인가 — "1." 같은 차례 번호는 알릴 것이 없다."""
    return sum(c.isalpha() for c in text) > 1


def same_check(c: CheckNote) -> tuple[str, str]:
    return tight(c.text), c.reason


def check_in(check: CheckNote, text: str) -> CheckNote | None:
    """이 글에 있는 표시 — 띄어쓰기만 달라졌으면 지금 글에 맞춘다."""
    if check.text in text:
        return check
    letters = r"\s*".join(map(re.escape, tight(check.text)))
    found = re.search(letters, text) if letters else None
    return check.model_copy(update={"text": found[0]}) if found else None


def grounds(p: Paragraph) -> tuple[str, ...]:
    """무엇에 근거한 글인가 — 견주기만 한다."""
    return tuple(sorted(r.model_dump_json() for r in p.refs))


@dataclass
class Came:
    """문단 하나로 옮겨 온 것."""

    owners: list[Paragraph] = field(default_factory=list)
    checks: list[CheckNote] = field(default_factory=list)


@dataclass(frozen=True)
class Lost:
    """알릴 것. `at` = 글이 있는 문단의 번호(문단이 아닌 칸이면 그 칸의 이름)."""

    at: str
    text: str  # 있던 문장
    kind: str  # "check"·"source" 잇지 못함, "mixed" 이은 출처 옆에 새로 쓴 글이 있음


@dataclass(frozen=True)
class _Left:
    """문단에서 빠진 문장 하나."""

    text: str  # 빠진 글 — 반쪽이 남아 있으면 나머지 반쪽
    whole: str  # 있던 문장


@dataclass(frozen=True)
class _Run:
    new: str
    start: int
    old: str
    first: int
    size: int
    weight: int


class Moves:
    """before·after: 고치기 전과 뒤의 문단들 (번호가 같으면 같은 문단)."""

    def __init__(self, before: Iterable[Paragraph], after: Iterable[Paragraph]):
        self.before = {p.id: p for p in before}
        self.after = {p.id: p for p in after}
        self.left: dict[str, dict[int, _Left]] = {}  # 문단 → 빠진 문장의 자리
        self.new: dict[str, dict[int, str]] = {}  # 문단 → 새로 나타난 문장의 자리
        for id_ in dict.fromkeys([*self.before, *self.after]):
            self._differ(id_)
        self._grounds: dict[str, set[tuple[str, ...]]] = defaultdict(set)
        if self.new:
            for p in self.before.values():
                for s in _tight(p.text):
                    self._grounds[s].add(grounds(p))
        self._linked: dict[str, set[int]] = defaultdict(set)  # 이은 자리 (빠진 쪽)
        self._taken: dict[str, set[int]] = defaultdict(set)  # 이은 자리 (나타난 쪽)
        self._checked: set[tuple[str, int]] = set()  # 이은 표시
        self._pieces: dict[tuple[str, int], str] = {}  # 가운데 토막만 이은 문장의 남은 글
        self._came: dict[str, Came] = {}
        self._link()

    def _differ(self, id_: str) -> None:
        was, now = self.before.get(id_), self.after.get(id_)
        old, new = (tight(p.text) if p else "" for p in (was, now))
        if old == new:
            return
        gone, come = _apart(was.text if was else "", now.text if now else "")
        if gone and was and (was.refs or was.checks):
            self.left[id_] = gone
        if come:
            self.new[id_] = come

    def _parent(self, id_: str) -> str:
        """나눈 조각이면 원래 문단의 번호 (`edit_report` 가 `<번호>-<순번>` 을 준다)."""
        head = id_.rpartition("-")[0]
        return head if id_ not in self.before and head in self.left else ""

    # ── 잇기 ──────────────────────────────────────────────
    def _runs(self) -> list[_Run]:
        spots: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for id_, left in self.left.items():
            for n, x in left.items():
                spots[x.text].append((id_, n))
        out = []
        for id_, new in self.new.items():
            parent = self._parent(id_)
            for start, text in new.items():
                found = [x for x in spots.get(text, ()) if x[0] != id_]
                if parent and len(text) >= PIECE:
                    pieces = ((parent, n) for n, x in self.left[parent].items() if text in x.text)
                    found = list(dict.fromkeys([*found, *pieces]))
                for old, first in found:
                    left = self.left[old]
                    if start - 1 in new and first - 1 in left:
                        if new[start - 1] == left[first - 1].text:
                            continue  # 앞에서 이어진 묶음에 들어 있다
                    size = 1
                    while (
                        start + size in new
                        and first + size in left
                        and new[start + size] == left[first + size].text
                    ):
                        size += 1
                    said = [(new[start + k], left[first + k].whole) for k in range(size)]
                    weight = sum(len(s) for s, whole in said if len(self._grounds[whole]) == 1)
                    out.append(_Run(id_, start, old, first, size, weight))
        return sorted(out, key=lambda r: (-r.weight, self._parent(r.new) != r.old))

    def _link(self) -> None:
        for run in self._runs():
            split = self._parent(run.new) == run.old
            if run.weight < SURE and not split:
                continue
            new = set(range(run.start, run.start + run.size))
            old = set(range(run.first, run.first + run.size))
            piece = split and self.new[run.new][run.start] != self.left[run.old][run.first].text
            if new & self._taken[run.new] or (old & self._linked[run.old] and not piece):
                continue  # 하나는 한 번만
            self._taken[run.new] |= new
            self._linked[run.old] |= old
            if piece:
                at, text = (run.old, run.first), self.new[run.new][run.start]
                rest = self._pieces.get(at, self.left[run.old][run.first].text)
                self._pieces[at] = rest.replace(text, "", 1)
            came = self._came.setdefault(run.new, Came())
            was = self.before[run.old]
            if was not in came.owners:
                came.owners.append(was)
            said = "".join(self.new[run.new][n] for n in sorted(new))
            for n, c in enumerate(was.checks):
                if tight(c.text) in said and (made := check_in(c, self.after[run.new].text)):
                    came.checks.append(made)
                    self._checked.add((run.old, n))
        self._carry_checks()
        order = {id_: n for n, id_ in enumerate(self.before)}
        for came in self._came.values():
            came.owners.sort(key=lambda p: order[p.id])

    def _carry_checks(self) -> None:
        """출처를 잇지 못한 문장의 표시 — 통째로 같은 문장이 새로 나타난 자리마다."""
        spots: dict[str, dict[str, None]] = defaultdict(dict)
        for id_, new in self.new.items():
            for n, text in new.items():
                if n not in self._taken[id_]:
                    spots[text][id_] = None
        for id_, left in self.left.items():
            for n, c in enumerate(self.before[id_].checks):
                flat = tight(c.text)
                homes = [
                    at
                    for k, x in left.items()
                    if k not in self._linked[id_] and flat in x.whole
                    for at in spots.get(x.whole, ())
                ]
                for at in dict.fromkeys(homes):
                    if made := check_in(c, self.after[at].text):
                        checks = self._came.setdefault(at, Came()).checks
                        if made not in checks:
                            checks.append(made)
                        self._checked.add((id_, n))

    def to(self, id_: str) -> Came:
        return self._came.get(id_) or Came()

    # ── 알릴 것 ───────────────────────────────────────────
    def lost(
        self, made: Sequence[Paragraph], other: Mapping[str, tuple[str, str]] | None = None
    ) -> list[Lost]:
        """made: 이어 붙인 뒤의 문단들. other: 문단이 아닌 고친 칸의 (전, 뒤) 글."""
        traces = _Traces(self, other or {})
        now = {p.id: p for p in made}
        homes: dict[str, list[str]] = defaultdict(list)  # 글이 조금이라도 옮겨 간 자리
        for id_, came in self._came.items():
            for p in came.owners:
                homes[p.id].append(id_)
        out: dict[Lost, None] = {}
        for id_, left in self.left.items():
            p = self.before[id_]
            missed = [x for n, x in left.items() if n not in self._linked[id_]]
            missed += [
                _Left(rest, left[n].whole) for (old, n), rest in self._pieces.items() if old == id_
            ]
            found = {x: traces.of(x, id_) for x in missed}
            raw = {tight(t): t for t in sentences(p.text)}
            for x, spots in found.items():
                for at in spots:
                    if p.refs and not (at in now and all(r in now[at].refs for r in p.refs)):
                        out[Lost(at, raw[x.whole], "source")] = None
            rest = [*homes[id_], *(at for spots in found.values() for at in spots)]
            for n, c in enumerate(p.checks):
                flat = tight(c.text)
                near = [at for x, spots in found.items() if flat in x.whole for at in spots]
                stays = id_ in now and any(same_check(c) == same_check(k) for k in now[id_].checks)
                if (id_, n) in self._checked or (stays and not near):
                    continue
                here = [id_] if id_ in now else []  # 고친 문장이 제자리에 있으면 여기, 아니면 간 곳
                if any(flat in x.whole and self._alike(x, id_) for x in missed):
                    near = []
                at = [*near, *here, *rest]
                if at:
                    out[Lost(at[0], c.text, "check")] = None
        for id_, came in self._came.items():
            if came.owners and any(p.refs for p in came.owners) and self._fresh(id_):
                out[Lost(id_, came.owners[0].text, "mixed")] = None
        return list(out)

    def _alike(self, x: _Left, id_: str) -> bool:
        """빠진 문장을 고친 것이 그 문단에 있는가."""
        old = set(_grams(x.text))
        return any(
            len(old & set(_grams(text))) >= ALIKE * len(old)
            for text in self.new.get(id_, {}).values()
        )

    def _fresh(self, id_: str) -> bool:
        """옮겨 온 문장 옆에 새로 쓴 문장이 있는가 — 옮겨 온 문장을 고친 것은 새 글이 아니다."""
        owners = {p.id for p in self._came[id_].owners}
        moved = [
            set(_grams(x.text))
            for o in owners
            for n, x in self.left[o].items()
            if n not in self._linked[o]
        ]
        for n, text in self.new[id_].items():
            if n in self._taken[id_] or not _says(text):
                continue
            grams = set(_grams(text))
            if not any(len(grams & old) >= ALIKE * max(len(grams), len(old)) for old in moved):
                return True
        return False


def _apart(was: str, now: str) -> tuple[dict[int, _Left], dict[int, str]]:
    """한 문단에서 빠진 문장과 새로 나타난 문장 — 문장의 자리마다."""
    old, new = _tight(was), _joined(was, now)
    gone, come = dict(enumerate(old)), dict(enumerate(new))
    for m in SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks():
        for k in range(m.size):
            gone.pop(m.a + k)
            come.pop(m.b + k)
    for n, text in list(gone.items()):  # 차례만 바뀐 문장
        if (at := next((k for k, s in come.items() if s == text), None)) is not None:
            gone.pop(n)
            come.pop(at)
    left = {n: _Left(text, text) for n, text in gone.items()}
    for n, text in gone.items():  # 문장 가운데를 나눴다 — 반쪽이 남아 있다
        for k, half in list(come.items()):
            if len(half) > 1 and text.startswith(half):
                left[n] = _Left(text[len(half) :], text)
            elif len(half) > 1 and text.endswith(half):
                left[n] = _Left(text[: -len(half)], text)
            else:
                continue
            come.pop(k)
            break
    return left, come


def _joined(was: str, now: str) -> list[str]:
    """지금 글의 문장들 — 있던 글에 다른 글을 이어 붙였으면 마침표가 없어도 그 자리에서 나눈다."""
    was, now = was.strip(), now.strip()
    if was and now.startswith(was):
        return [*_tight(was), *_tight(now[len(was) :])]
    if was and now.endswith(was):
        return [*_tight(now[: -len(was)]), *_tight(was)]
    return _tight(now)


class _Traces:
    """새로 나타난 글에 남은 옛 문장의 흔적 — 그 자리에 전부터 있던 글은 뺀다."""

    def __init__(self, moves: Moves, other: Mapping[str, tuple[str, str]]):
        self.where: dict[str, dict[str, None]] = defaultdict(dict)
        self.exact: dict[str, dict[str, None]] = defaultdict(dict)
        self.words: dict[str, dict[tuple[str, str], None]] = defaultdict(dict)  # 첫 세 글자 → 글
        places = [
            (id_, moves.before[id_].text if id_ in moves.before else "", moves.after[id_].text)
            for id_ in moves.new
        ]
        places += [(key, was, now) for key, (was, now) in other.items()]
        for at, was, now in places:
            for gram in Counter(_grams(tight(now))) - Counter(_grams(tight(was))):
                self.where[gram][at] = None
        for id_, new in moves.new.items():
            for text in new.values():
                self.exact[text][id_] = None
                if _says(text):
                    self.words[text[:_GRAM]][text, id_] = None

    def of(self, x: _Left, own: str) -> list[str]:
        if not _says(x.text):
            return []
        grams = set(_grams(x.text))
        part = [
            at
            for g in dict.fromkeys(_grams(x.whole))
            for text, at in self.words.get(g, ())
            if text in x.whole  # 마침표 없는 말만 떼어 옮겼다
        ]
        votes = Counter(at for g in grams for at in self.where.get(g, ()))
        alike = [at for at, n in votes.most_common() if n >= ALIKE * len(grams)]
        return [
            at for at in dict.fromkeys([*self.exact.get(x.text, ()), *alike, *part]) if at != own
        ]


def _grams(text: str) -> list[str]:
    return [text[i : i + _GRAM] for i in range(max(1, len(text) - _GRAM + 1))] if text else []


# ── 앞 판에서 되돌아온 문단 ─────────────────────────────────────
class Past:
    """저장된 앞 판(새것부터)의 문단 — 지웠다가 다시 넣은 글의 출처를 찾는다."""

    def __init__(self, versions: Iterable[Iterable[tuple[str, Paragraph]]] = ()):
        self.said: dict[str, dict[str, tuple[Paragraph, str]]] = defaultdict(dict)
        for paragraphs in versions:
            for home, p in paragraphs:
                self.said[tight(p.text)].setdefault(p.id, (p, home))

    @cached_property
    def ids(self) -> set[str]:
        return {id_ for said in self.said.values() for id_ in said}

    def back(
        self, now: Sequence[tuple[str, Paragraph]], new: Sequence[tuple[str, Paragraph]]
    ) -> tuple[dict[str, tuple[Paragraph, str]], list[Lost]]:
        """now: 지금 판의 (자리, 문단). new: 고친 판의 (자리, 새 문단) — 옮겨 온 것이 없는 것만.
        (새 문단의 번호 → 그것이던 문단과 자리, 알릴 것)."""
        here: dict[str, list[tuple[Paragraph, str]]] = defaultdict(list)
        for home, p in now:
            here[tight(p.text)].append((p, home))
        waiting = [(home, p, t) for home, p in new if (t := tight(p.text)) in self.said]
        gone = {
            t: {id_: x for id_, x in self.said[t].items() if all(id_ != p.id for p, _ in here[t])}
            for _, _, t in waiting
        }
        found: dict[str, tuple[Paragraph, str]] = {}
        for _, p, text in waiting:  # 번호와 글이 모두 같다
            if p.id in gone[text]:
                found[p.id] = gone[text].pop(p.id)
        for near in (True, False):  # 같은 절에 있던 것이 먼저다
            for home, p, text in waiting:
                if p.id in found or len(text) < SURE:
                    continue
                # 지금 문서에 그대로 있는 같은 글도 후보다 — 베낀 것일 수 있다
                rest = [x for x in gone[text].values() if x[1] == home or not near]
                twins = [x for x in here[text] if x[1] == home or not near]
                if rest and len({(grounds(x), str(x.checks)) for x, _ in [*rest, *twins]}) == 1:
                    found[p.id] = gone[text].pop(rest[0][0].id)
        unsure = [
            Lost(p.id, p.text, kind)
            for _, p, text in waiting
            if text and p.id not in found  # 빈 문단은 번호가 같을 때만 그것이다
            for kind in ("source", "check")
            if any(x.refs if kind == "source" else x.checks for x, _ in gone[text].values())
        ]
        return found, unsure
