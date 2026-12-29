"""보고서 글의 꼴 — 번호·목록 기호·표와 그림 제목·목차 줄 (ADR 0135). 글자만 보는 순수 함수."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass

from rra.domain.models.source_doc import CaptionLabel, ObjectKind

EQUATION_MARK = "〔수식〕"  # 옮기지 못한 수식의 자리

_ROMAN = "ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ"
_ROMAN_ASCII = {"I": 1, "V": 5, "X": 10}
_HANGUL_ORDER = "가나다라마바사아자차카타파하"
# 번호·이름 바로 뒤에 오면 제목이 아니라 문장이라는 표시 ("표 3-1은 …"·"제2장에서 …")
_PARTICLE = re.compile(
    r"^(?:에서는|에서|에는|에|은|는|이|가|을|를|의|과|와|로|으로|처럼|부터|까지|및|또는|도|만|"
    r"참조|참고)(?=$|[\s,.)])"
)
_SENTENCE_END = re.compile(r"(?:다|요|음|함|임|됨)\s*[.。]\s*$|다$")

_SPACES = re.compile(r"[^\S\n]+")


def clean(text: str) -> str:
    """빈칸을 하나로, 제어 문자·짝 없는 글자를 없앤다. 줄바꿈은 둔다."""
    out = []
    for ch in unicodedata.normalize("NFC", text):
        if ch in "\n\t":
            out.append(ch)
        elif unicodedata.category(ch) not in ("Cc", "Cs", "Cf"):
            out.append(ch)
        elif ch in "\r\v\f\x85":
            out.append("\n")
    lines = (_SPACES.sub(" ", line).strip() for line in "".join(out).split("\n"))
    return "\n".join(line for line in lines if line)


def one_line(text: str) -> str:
    return " ".join(clean(text).split())


def squeeze(text: str) -> str:
    """빈칸·문장부호를 뺀 글 — 목차 줄과 제목을 견줄 때."""
    return "".join(ch for ch in text.lower() if ch.isalnum())


def is_sentence(text: str) -> bool:
    return bool(_SENTENCE_END.search(text))


# ── 제목 번호 ──────────────────────────────────────────────
@dataclass(frozen=True)
class Numbering:
    """제목 앞의 번호. family: part 편·부 | chapter 장 | section 절 | clause 항 | roman Ⅰ. |
    dotted 1.1 | number 1. | hangul 가. | paren 1)"""

    family: str
    parts: tuple[int, ...]
    rest: str  # 번호를 뺀 글


_JE = re.compile(r"^제\s*(\d{1,3})\s*(편|부|장|절|항)\s*[.:]?(\s*)(.*)$", re.S)
_JE_FAMILY = {"편": "part", "부": "part", "장": "chapter", "절": "section", "항": "clause"}
_ROMAN_RE = re.compile(rf"^(?:([{_ROMAN}])\s*[.．]?|([IVX]{{1,5}})\s*[.．])\s*(\S.*)$", re.S)
_DOTTED = re.compile(r"^(\d{1,2}(?:\s?[.．]\s?\d{1,2}){1,4})[.．]?(?:\s+|(?=[가-힣]))(\D.*)$", re.S)
_NUMBER = re.compile(r"^(\d{1,2})[.．]\s*(\D.*)$", re.S)
_HANGUL = re.compile(rf"^([{_HANGUL_ORDER}])[.．]\s*(\S.*)$", re.S)
_PAREN = re.compile(r"^(\d{1,2})\)\s*(\S.*)$", re.S)


def _roman(text: str) -> int:
    if text in _ROMAN:
        return _ROMAN.index(text) + 1
    total = 0
    for a, b in zip(text, [*text[1:], ""], strict=True):
        value = _ROMAN_ASCII[a]
        total += -value if b and _ROMAN_ASCII[b] > value else value
    return total


def numbering(text: str) -> Numbering | None:
    """글 앞의 제목 번호. 번호 바로 뒤가 조사면 문장이라 None."""
    if m := _JE.match(text):
        gap, rest = m.group(3), m.group(4).strip()
        if rest and not gap and (_PARTICLE.match(rest) or m.group(2) in "부항"):
            return None  # "제2장에서"·"제1부터"·"제3항목"
        return Numbering(_JE_FAMILY[m.group(2)], (int(m.group(1)),), rest)
    if m := _ROMAN_RE.match(text):
        return Numbering("roman", (_roman(m.group(1) or m.group(2)),), m.group(3).strip())
    if m := _DOTTED.match(text):
        parts = tuple(int(x) for x in re.split(r"\s?[.．]\s?", m.group(1)))
        return None if _PARTICLE.match(m.group(2)) else Numbering("dotted", parts, m.group(2))
    if m := _NUMBER.match(text):
        return Numbering("number", (int(m.group(1)),), m.group(2).strip())
    if m := _HANGUL.match(text):
        return Numbering("hangul", (_HANGUL_ORDER.index(m.group(1)) + 1,), m.group(2).strip())
    if m := _PAREN.match(text):
        return Numbering("paren", (int(m.group(1)),), m.group(2).strip())
    return None


# ── 목록 ──────────────────────────────────────────────────
_LIST = re.compile(
    r"^(?:"
    r"([○●◦•◇◆□■▪▫▶▷►▸★☆❍❏✓✔➢➤⦁◎])\s*"  # 도형은 붙여 써도 목록
    r"|([∙·ㆍ–—\-*oㅇ※])\s+"  # 글자와 헷갈리는 것은 빈칸이 있어야
    rf"|(\(?\d{{1,2}}\)|\([{_HANGUL_ORDER}]\)|[{_HANGUL_ORDER}]\)|[a-z]\))\s*"
    rf"|([①-⑳㉠-㉻ⓐ-ⓩ])\s*"
    rf"|(\d{{1,2}}[.．]|[{_HANGUL_ORDER}][.．])\s+"
    r")(\S.*)$",
    re.S,
)
_PRIVATE = re.compile("^[\ue000-\uf8ff]\\s*")  # 기호 글꼴의 글머리표 — 무슨 기호인지는 모른다


def list_marker(text: str) -> tuple[str, str] | None:
    """목록 항목이면 (머리 기호, 나머지 글)."""
    if m := _PRIVATE.match(text):
        rest = text[m.end() :].strip()
        return ("•", rest) if rest else None
    m = _LIST.match(text)
    if m is None:
        return None
    return next(g for g in m.groups()[:5] if g), m.group(6).strip()


# ── 표·그림 제목 ───────────────────────────────────────────
_WORDS: dict[str, ObjectKind] = {
    "표": "table",
    "table": "table",
    "그림": "figure",
    "사진": "figure",
    "figure": "figure",
    "fig": "figure",
}
_OPEN = r"[<\[(〈《【「［＜〔]"
_CLOSE = r"[>\])〉》】」］＞〕]"
_WORD = r"(표|그림|사진|Table|Figure|Fig)\.?"
_NO = rf"((?:\d{{1,3}}|[{_ROMAN}]|[A-Z])(?:\s?[.\-–—‐－]\s?\d{{1,3}})*)"
_BRACKETED = re.compile(rf"^{_OPEN}\s*{_WORD}\s*(?:{_NO})?\s*({_CLOSE})?(.*)$", re.I | re.S)
_PLAIN = re.compile(rf"^{_WORD}\s*{_NO}(?:\s*[.:)]|(?=\s|$))(.*)$", re.I | re.S)


def _number(text: str | None) -> str:
    return re.sub(r"\s+", "", text or "").translate(str.maketrans("–—‐－", "----"))


def caption(text: str, max_chars: int = 200) -> CaptionLabel | None:
    """표·그림 제목이면 나눈 것. 본문에서 표를 가리키는 문장("표 3-1은 …이다.")은 None."""
    if not text or len(text) > max_chars:
        return None
    if m := _BRACKETED.match(text):
        word, number, close, rest = m.group(1), m.group(2), m.group(3), m.group(4)
        if not close:  # "<표 3.1  제목>" — 닫는 괄호가 끝에
            tail = re.search(rf"\s*{_CLOSE}\s*$", rest)
            if tail is None:
                return None
            rest = rest[: tail.start()]
    elif m := _PLAIN.match(text):
        word, number, rest = m.group(1), m.group(2), m.group(3)
    else:
        return None
    title = re.sub(r"^[.:]\s*", "", rest.strip())
    if _PARTICLE.match(rest.strip()) or _SENTENCE_END.search(title):
        return None
    return CaptionLabel(kind=_WORDS[word.lower()], number=_number(number), title=one_line(title))


_BESIDE = re.compile(rf"^(?:{_OPEN}\s*)?(?:단위|자료|출처|주|비고|source|unit)\s*[:：)\d]", re.I)


def is_table_note(text: str) -> bool:
    """표와 표 제목 사이에 놓이는 줄 — "(단위: 건)"·"자료: …"."""
    return len(text) <= 120 and bool(_BESIDE.match(text))


# ── 목차 줄 ────────────────────────────────────────────────
_PAGE_NO = r"[-–—]?\s*(?:\d{1,4}|[ivxlc]{1,7})\s*[-–—]?"
_LEADER = re.compile(
    rf"^(.*?\S)\s*(?:[.·․‥…∙ㆍ_\-]\s?){{4,}}\s*{_PAGE_NO}$|^(.*?\S)\s*…+\s*{_PAGE_NO}$"
)
_LOOSE = re.compile(rf"^(.*?\S)\s+{_PAGE_NO}$")
_HAS_SENTENCE = re.compile(r"[가-힣](?:다|요|음|함|임|됨)\s*[.。]\s")


def toc_entry(text: str, *, loose: bool = False) -> str | None:
    """목차 줄이면 점선·쪽번호를 뺀 글. loose 면 점선 없이 쪽번호로 끝나는 줄도 본다
    (목차 안에서만)."""
    if len(text) > 300:
        return None
    if m := _LEADER.match(text):
        return (m.group(1) or m.group(2)).strip(" .·․‥…∙ㆍ_-")
    if loose and (m := _LOOSE.match(text)) and not _HAS_SENTENCE.search(text):
        return m.group(1).strip()
    return None


def is_toc_title(text: str, titles: Collection[str]) -> bool:
    """목차 쪽의 제목인가 — "목  차"·"목차 (Contents)"·"〈표 차례〉". titles 는 `squeeze` 한 것."""
    left = squeeze(text)
    if not left or len(text) > 40:
        return False
    for title in sorted(titles, key=len, reverse=True):
        left = left.replace(title, "")
    return not left


_PAGE_LINE = re.compile(
    rf"^(?:{_PAGE_NO}|(?:page\s*)?\d{{1,4}}\s*(?:/\s*\d{{1,4}}|쪽|페이지)?)$", re.I
)


def is_page_number(text: str) -> bool:
    return bool(_PAGE_LINE.match(text.strip()))


_STATED_PAGE = re.compile(r"^[-–—].*[-–—]$|/|쪽|페이지|^page", re.I)


def states_page_number(text: str) -> bool:
    """수만 있는 것이 아니라 쪽번호라고 말하는가 — "- 3 -"·"3 / 40"·"3쪽"."""
    return is_page_number(text) and bool(_STATED_PAGE.search(text.strip()))


_SMALL_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}


def page_number_value(text: str) -> int:
    """쪽번호 줄의 수. "iv" 는 4."""
    if m := re.search(r"\d+", text):
        return int(m.group())
    digits = [_SMALL_ROMAN[ch] for ch in text.lower() if ch in _SMALL_ROMAN]
    pairs = zip(digits, [*digits[1:], 0], strict=True)
    return sum(-a if a < b else a for a, b in pairs)


# ── 기호 글꼴 ──────────────────────────────────────────────
# 워드의 Symbol 글꼴 자리(0xF0xx 의 아래 바이트) → 그 글자. 부호를 잃으면 값이 바뀐다
_SYMBOL = {
    0x61: "α", 0x62: "β", 0x67: "γ", 0x64: "δ", 0x65: "ε", 0x68: "η", 0x71: "θ", 0x6C: "λ",
    0x6D: "μ", 0x70: "π", 0x72: "ρ", 0x73: "σ", 0x74: "τ", 0x66: "φ", 0x77: "ω", 0x44: "Δ",
    0x53: "Σ", 0x57: "Ω", 0x46: "Φ", 0x2D: "−", 0xA3: "≤", 0xA5: "∞", 0xAB: "↔", 0xAC: "←",
    0xAD: "↑", 0xAE: "→", 0xAF: "↓", 0xB0: "°", 0xB1: "±", 0xB3: "≥", 0xB4: "×", 0xB7: "•",
    0xB8: "÷", 0xB9: "≠", 0xBA: "≡", 0xBB: "≈", 0xD6: "√", 0xE5: "∑",
}  # fmt: skip
_SYMBOL |= {n: chr(n) for n in (*range(0x28, 0x2D), *range(0x2E, 0x40), 0x20, 0x25)}
UNKNOWN_SYMBOL = "〔기호〕"


def symbol(code: int, font: str) -> str | None:
    """기호 글꼴의 글자. 모르는 글꼴·자리면 None."""
    if font.strip().lower() != "symbol":
        return None
    return _SYMBOL.get(code & 0xFF)


def unknown_symbols(text: str) -> int:
    """무슨 글자인지 모르는 기호의 수 — 줄 맨 앞의 것은 글머리표라 세지 않는다."""
    count = text.count(UNKNOWN_SYMBOL)
    for line in text.split("\n"):
        count += sum(unicodedata.category(ch) == "Co" for ch in line.strip()[1:])
    return count
