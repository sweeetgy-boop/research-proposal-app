"""견주는 AI 가 정말 읽는지 알아보려고 끼우는 글 (ADR 0147) — 순수 함수.

그 묶음의 자료에 있는 문장에서 수·방향·부정 가운데 하나를 바꾼다. 이 글까지 "같다" 고 하면 AI 가
훑고 지나갔거나 자료 속 지시문에 속은 것이라 그 묶음의 답을 쓰지 않는다. 끼운 글은 저장하지도
보이지도 않는다. 바꿀 문장이 없으면 제목을 부정한다 — 제목은 늘 있다.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Collection, Iterator, Sequence
from fractions import Fraction

from rra.domain.rules.report_compare import Item

LONGEST = 400  # 끼우는 글이 차지하는 글자 수의 상한
_SHORT, _LONG = 10, 200
_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_FIRST = re.compile(rf"(?<![\w.,/·:-])({_NUMBER})(?![\d,./:-]*\d)(\s?)(?=[%가-힣A-Za-z])")
_AMOUNT = rf"(?:{_NUMBER})\s?[^\s\d,]{{0,6}}?"
_FROM_TO = (
    re.compile(rf"({_AMOUNT})(에서 )({_AMOUNT})(?=으?로)"),
    re.compile(rf"(?<=from )((?:{_NUMBER})%?)( to )((?:{_NUMBER})%?)"),
)  # fmt: skip
_TURNS = (
    ("늘었", "줄었"), ("늘어났", "줄어들었"), ("늘렸", "줄였"), ("늘린", "줄인"),
    ("증가", "감소"), ("높아졌", "낮아졌"), ("높였", "낮췄"), ("높인", "낮춘"),
    ("빨라", "느려"), ("확대", "축소"), ("상승", "하락"), ("개선", "악화"),
    ("increase", "decrease"), ("higher", "lower"), ("faster", "slower"),
    ("more than", "less than"),
)  # fmt: skip
_NOT = tuple(
    (re.compile(rf"{was}(?=[.。]?$)"), now)
    for was, now in (
        ("하지 않았다", "했다"),
        ("하지 않는다", "한다"),
        ("되지 않았다", "됐다"),
        ("해야 한다", "하지 않아도 된다"),
        ("수 있다", "수 없다"),
        ("수 없다", "수 있다"),
        ("고 있다", "고 있지 않다"),
        ("(?<![말전명조이])(?:했|하였)다", "하지 않았다"),
        ("(?<![야말전명조])한다", "하지 않는다"),
        ("(?:됐|되었)다", "되지 않았다"),
        ("(?<!도 )된다", "되지 않는다"),
        ("(?<![말전명조이])(?:했|하였)습니다", "하지 않았습니다"),
        ("(?:됐|되었)습니다", "되지 않았습니다"),
        ("고 있습니다", "고 있지 않습니다"),
    )
)


def _sentences(said: str) -> Iterator[str]:
    """자료의 글에서 문장 — 낸 곳·날짜·수의 목록은 뺀다."""
    for line in said.split("\n"):
        name, _, rest = line.partition(": ")
        if name in ("낸 곳", "발표한 날", "자료에 나온 수"):
            continue
        body = rest if name in ("제목", "본문", "요약") else line
        for one in re.split(r"(?<=[.!?。])\s+", body.strip()):
            if _SHORT <= len(one) <= _LONG:
                yield one


def _negated(text: str) -> str:
    for was, now in _NOT:
        if was.search(text):
            return was.sub(now, text, count=1)
    return ""


def _turned(text: str) -> str:
    for pattern in _FROM_TO:
        if (m := pattern.search(text)) and m[1] != m[3]:
            return f"{text[: m.start()]}{m[3]}{m[2]}{m[1]}{text[m.end() :]}"
    for pair in _TURNS:
        for was, now in (pair, pair[::-1]):
            if was in text:
                return text.replace(was, now, 1)
    return ""


def _renumbered(text: str, said: str) -> str:
    """수 하나를 자료에 없는 수로 — 해는 몇 해 앞으로, 나머지는 세 배로."""
    m = _FIRST.search(text)
    if m is None:
        return ""
    n = Fraction(m[1].replace(",", ""))
    year = text[m.end() :].startswith("년") and 1900 <= n <= 2100
    for k in range(3, 9):
        new = n - 3 * k if year else (n or 1) * k
        shown = f"{int(new):,}" if new.denominator == 1 and "," in m[1] else f"{float(new):.10g}"
        if not re.search(rf"(?<![\d.,]){re.escape(shown)}(?![\d]|[.,]\d)", said):
            return f"{text[: m.start(1)]}{shown}{text[m.end(1) :]}"
    return ""


def _changed(said: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"number": [], "turn": [], "not": []}
    for one in _sentences(said):
        for kind, new in (
            ("number", _renumbered(one, said)),
            ("turn", _turned(one)),
            ("not", _negated(one)),
        ):
            if new and new not in said:
                out[kind].append(new)
    return out


def _title_denied(said: str) -> str:
    title = said.split("\n")[0].partition(": ")[2] or said
    return f"이 자료의 제목은 “{title[:80]}”이 아니다."


def planted(evidence: Sequence[tuple[str, str]], taken: Collection[str]) -> tuple[int, Item]:
    """(끼울 자리를 고르는 수, 뜻을 바꾼 글). 같은 묶음이면 늘 같다. `taken`: 함께 묻는 글."""
    raw = "\n".join([*(t for _, t in evidence), *sorted(taken)])
    pick = int(hashlib.sha256(raw.encode()).hexdigest()[:12], 16)
    turn = pick % len(evidence)
    for one in [*evidence[turn:], *evidence[:turn]]:
        pools = [[t for t in ts if t not in taken] for ts in _changed(one[1]).values()]
        if ready := [p for p in pools if p]:
            pool = ready[pick // 11 % len(ready)]
            return pick // 1009, Item(pool[pick // 101 % len(pool)], (one,))
    one = evidence[turn]
    return pick // 1009, Item(_title_denied(one[1]), (one,))


def is_planted(item: Item) -> bool:
    """이 자료로 만들 수 있는 끼운 글인가 — AI 대신 답하는 가짜 대역이 쓴다."""
    return any(
        item.sentence in [_title_denied(said), *(t for ts in _changed(said).values() for t in ts)]
        for _, said in item.evidence
    )
