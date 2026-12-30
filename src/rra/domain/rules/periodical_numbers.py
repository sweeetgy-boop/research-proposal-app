"""자료의 수와 그 조건 (ADR 0147) — 뽑기, 견주기, 빠진 조건 찾기. 순수 함수.

자료의 글에서 남기는 것은 수와 단위, 그 수에 붙은 조건 말("최대·약·이상·예정")뿐이다. 쓸 때와 확정할
때 같은 `facts` 로 재므로, 쓸 때 지난 글이 확정할 때 걸리지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from fractions import Fraction

from rra.domain.models.periodical import Fact
from rra.domain.models.periodical_diagram import Measure
from rra.domain.models.periodical_settings import ConditionSpec
from rra.domain.rules import edit_measures
from rra.domain.rules import invented_claims as claims
from rra.domain.rules import periodical_values as values

MAX_FACTS = 1000
_SPLIT = re.compile(r"([-±]?\d.*?[\d십백천만억조]?)\s*([^\d십백천만억조\s,.][^\d]*)?")
_STOP = re.compile(r"[,.;:()\n·]")
# 영문 자료의 수를 우리말로 옮겨 적은 꼴 — 뜻이 꼭 같은 것만
_BIG = re.compile(
    r"([$€£])?\s?(\d[\d,]*(?:\.\d+)?)\s?(thousand|million|billion|trillion|bn)\b", re.IGNORECASE
)
_SIZE = {
    "thousand": 10**3,
    "million": 10**6,
    "billion": 10**9,
    "bn": 10**9,
    "trillion": 10**12,
}
_MONEY = {"$": " 달러", "€": " 유로", "£": " 파운드"}
_PER_HOUR = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s?(?:km/h|kph|kmph)\b", re.IGNORECASE)


def facts_in(*texts: str, conditions: Sequence[ConditionSpec] = ()) -> list[Fact]:
    """글에 있는 수와 단위, 조건 — 겹치지 않게. 같은 수라도 조건이 다르면 따로 담는다."""
    out: dict[tuple[str, tuple[str, ...]], Fact] = {}
    for text in (values.in_korean(values.plain(t or "")) for t in texts):
        for shown, start, end, room in _numbers(text):
            shown = values.counted(text, shown, end)
            found = _conditions(text, start, end, room, conditions)
            if shown and (shown, tuple(found)) not in out:
                out[shown, tuple(found)] = Fact(text=shown, measure=split(shown), conditions=found)
            if len(out) >= MAX_FACTS:
                return list(out.values())
    return list(out.values())


def _numbers(text: str) -> list[tuple[str, int, int, tuple[int, int]]]:
    """(표기, 시작, 끝, 조건을 찾을 수 있는 범위) — 범위는 옆의 수를 넘지 않는다."""
    spans = [(" ".join(m.shown.split())[:60], m.start, m.end) for m in edit_measures.measures(text)]
    for m in claims.KOREAN_NUMBER.finditer(text):
        if not any(s < m.end() and m.start() < e for _, s, e in spans):
            spans.append((" ".join(m[0].split())[:60], m.start(), m.end()))
    spans += [(_korean_big(m), m.start(), m.end()) for m in _BIG.finditer(text)]
    spans += [(f"시속 {m[1]}km", m.start(), m.end()) for m in _PER_HOUR.finditer(text)]
    spans.sort(key=lambda s: (s[1], s[2]))
    return [
        (
            shown,
            start,
            end,
            (
                max((e for _, _, e in spans if e <= start), default=0),
                min((s for _, s, _ in spans if s >= end), default=len(text)),
            ),
        )
        for shown, start, end in spans
    ]


def _korean_big(m: re.Match[str]) -> str:
    """ "$1.5 billion" → "15억 달러"."""
    whole = Fraction(m[2].replace(",", "")) * _SIZE[m[3].lower()]
    if whole.denominator != 1:
        return ""
    left, parts = int(whole), []
    for size, name in ((10**12, "조"), (10**8, "억"), (10**4, "만"), (1, "")):
        count, left = divmod(left, size)
        if count:
            parts.append(f"{count}{name}")
    return (" ".join(parts) + _MONEY.get(m[1] or "", ""))[:60]


def split(shown: str) -> Measure:
    """ "7만 km" → 7만 · km. 나눌 수 없으면("월 1회"·"절반") 통째로 값이다."""
    m = _SPLIT.fullmatch(shown)
    if m is None or len(m[1]) > 30 or len(m[2] or "") > 20:
        return Measure(value=shown[:30])
    return Measure(value=m[1].strip(), unit=(m[2] or "").strip())


def same_measure(a: Measure, b: Measure) -> bool:
    """띄어쓰기와 자릿점만 다르면 같은 값이다."""
    return _squash(a.value + a.unit) == _squash(b.value + b.unit)


def _squash(text: str) -> str:
    return re.sub(r"[\s,]", "", text)


# ── 조건 ─────────────────────────────────────────────────
def _has(word: str, text: str) -> bool:
    """영문은 낱말째, 한글은 낱말의 첫머리에서("계약" 의 "약" 은 아니다)."""
    tail = r"(?![A-Za-z])" if word[-1].isascii() else ""
    return re.search(rf"(?<![A-Za-z가-힣]){re.escape(word)}{tail}", text, re.IGNORECASE) is not None


def _conditions(
    text: str, start: int, end: int, room: tuple[int, int], specs: Sequence[ConditionSpec]
) -> list[str]:
    out = []
    for c in specs:
        before = _STOP.split(text[max(room[0], start - c.reach) : start])[-1]
        cut = start - len(before)
        if cut > 0 and before[:1].strip():  # 낱말의 가운데에서 자르지 않는다
            before = "가" * (text[cut - 1].isalpha()) + before
        after = _STOP.split(text[end : min(room[1], end + c.reach)])[0]
        near = after.lstrip()
        if (
            any(_has(w, before) for w in c.before)
            or any(near.startswith(w) for w in c.attached)
            or any(w in after for w in c.after)
        ):
            out.append(c.id)
    return out


def lost_conditions(
    text: str, facts: Iterable[Fact], specs: Sequence[ConditionSpec], near: str = ""
) -> list[tuple[str, str]]:
    """글의 수에서 빠진 조건 — [(표기, 조건 이름)]. `near` 는 그 수와 함께 읽히는 글(큰 숫자
    옆의 제목).

    자료에 같은 수가 조건을 달고 여러 번 나오면 그 가운데 하나만 갖춰도 된다. 조건 없이도 한 번
    나왔다는 까닭으로 봐주지는 않는다 — 어느 쪽을 옮긴 것인지 알 수 없다."""
    by_id = {c.id: c for c in specs}
    bound = [f for f in facts if any(c in by_id for c in f.conditions)]
    if not bound:
        return []
    said = f"{text}\n{near}"
    out: list[tuple[str, str]] = []
    for m in _numbers(text):
        missing: list[list[str]] = []
        for f in bound:
            if _squash(f.text) != _squash(m[0]) and edit_measures.wrong(m[0], [f.text]):
                continue
            if not edit_measures.measures(m[0]) and _squash(f.text) != _squash(m[0]):
                continue
            missing.append(
                [c for c in f.conditions if c in by_id and not _said(by_id[c], said, text, m)]
            )
        if missing and all(missing):
            fewest = min(missing, key=len)
            out += [(m[0], by_id[c].label) for c in fewest if (m[0], by_id[c].label) not in out]
    return out


def _said(c: ConditionSpec, said: str, text: str, m: tuple) -> bool:
    if text[m[2] : m[2] + 1] == "여" and "여" in c.accept:  # "30여 명"
        return True
    return any(
        w in said if len(w) > 1 and not w.isascii() else _has(w, said) for w in c.words if w != "여"
    )


def unknown_numbers(text: str, allowed: Sequence[str]) -> list[str]:
    """글에 있으나 허용 글에 없는 수."""

    def known(n: str) -> bool:
        """ "두 번" ↔ "2회". 셀 수 없는 어림("수백 명")은 자료에 그대로 있어야 한다."""
        read = edit_measures.measures(n)
        return bool(read) and edit_measures.all_known(read, allowed)

    hay = claims.squash(" ".join(allowed))
    korean = [
        n for n in claims.korean_numbers(text) if claims.squash(n) not in hay and not known(n)
    ]
    found = [shown for _, shown in edit_measures.wrong(text, allowed)]
    return list(dict.fromkeys([*found, *korean]))
