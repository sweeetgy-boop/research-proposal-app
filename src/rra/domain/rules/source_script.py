"""위첨자·아래첨자 (ADR 0135). "10⁶" 을 "106" 으로, "m²" 을 "m2" 로 읽으면 수가 바뀐다.

쓰는 꼴은 하나다: 유니코드에 있는 글자면 그것으로("10⁶"·"H₂O"·"10⁻³"), 하나라도 없으면 통째로
`^(…)`·`_(…)` 로. 앞에 글이 없으면(각주 줄의 머리 번호) 첨자일 까닭이 없으므로 그대로 둔다.
"""

from __future__ import annotations

import re
from typing import Literal

Script = Literal["", "super", "sub"]

_UP = dict(
    zip(
        "0123456789+-−–=()abcdefghijklmnoprstuvwxyz",
        "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ",
        strict=True,
    )
)
_DOWN = dict(
    zip(
        "0123456789+-−–=()aehijklmnoprstuvx",
        "₀₁₂₃₄₅₆₇₈₉₊₋₋₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ",
        strict=True,
    )
)
_SAME = frozenset(",* \t\n")  # 첨자 꼴이 없어도 뜻이 달라지지 않는 것
_OWN_NUMBER = re.compile(r"\d{4}|\d,\d{3}|\d\.\d")
_TABLES = {"super": (_UP, "^"), "sub": (_DOWN, "_")}

SMALLER = 0.86  # 첨자는 본문 글자보다 이만큼은 작다
TINY = 0.45  # 이보다 작으면 첨자가 아니라 큰 글 옆의 다른 글이다
RAISED = 0.18  # 밑줄(baseline)이 본문 크기의 이만큼 위에 있으면 위첨자
LOWERED = 0.06


def write(text: str, script: Script, before: bool = True) -> str:
    """첨자를 글로. `before` 는 이 줄의 앞에 글이 있는가."""
    core = text.strip()
    if not script or not before or not core:
        return text
    table, sign = _TABLES[script]
    if not any(ch in table for ch in core):
        return text  # 별표·글머리표 — 올려 쓴 것일 뿐이다
    if all(ch in table or ch in _SAME for ch in core):
        made = "".join(table.get(ch, ch) for ch in core)
    else:
        made = f"{sign}({core})"
    at = text.index(core)
    return text[:at] + made + text[at + len(core) :]


def by_place(size: float, base: float, main: float, main_base: float) -> Script:
    """글자 크기와 밑줄 자리로 본 첨자 — PDF 에는 첨자라는 표시가 없다."""
    if not TINY * main <= size <= SMALLER * main:
        return ""
    up = main_base - base  # 아래로 갈수록 큰 자리
    if up > RAISED * main:
        return "super"
    return "sub" if -up > LOWERED * main else ""


def plausible(text: str) -> bool:
    """첨자로 쓸 만한 글인가. 네 자리 수나 "1,234"·"5.2" 는 큰 수 옆에 작게 적은 다른 수다."""
    return _OWN_NUMBER.search(text) is None


def note_mark(number: str) -> str:
    """각주 번호 "1)" 이 본문에 위첨자로 적힌 꼴."""
    return write(number, "super")
