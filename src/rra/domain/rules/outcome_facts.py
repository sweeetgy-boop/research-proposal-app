"""추천한 성과의 사실 대조 (ADR 0122) — 나오는 구절·쓸 부서·적용 대상. 순수 함수.

- `quoted`: AI 가 댄 구절이 그 근거 항목 글에 **그대로** 있나(공백·가운뎃점 문자 차이, 구절 끝의
  문장부호, 인용 번호 `[1]`·강조 기호 `**` 만 봐준다).
- `department_of`: 입력에 글자 그대로 있는 부서 이름만. 없으면 빈칸 — 짐작하지 않는다.
- `target_of`: 적용 대상(시설·업무)의 낱말이 모두 과제 글에 있을 때만.
- `word_in_text`: 낱말이 글에 있나 — 공용 `stem` 은 "도로"를 "도"로 줄이므로 그대로 쓰지 않는다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence

from rra.domain.models.outcomes import BasisItem
from rra.domain.rules.invented_claims import NOT_ORG, invented, stem
from rra.domain.rules.outcome_text import TITLE_STOPWORDS, clean_text

MAX_QUOTE_CHARS = 200
MIN_QUOTE_CHARS = 6  # 공백을 뺀 글자 수 — "연구" 같은 한 낱말은 근거가 되지 않는다
MAX_DEPARTMENT_CHARS = 80
MAX_TARGET_CHARS = 80

_DOTS = str.maketrans({"・": "·", "ㆍ": "·", "･": "·", "‧": "·", "∙": "·"})


def norm(text: str) -> str:
    """글자 대조용 — 유니코드 정규화, 가운뎃점 통일(양식마다 문자가 다르다)."""
    # 가운뎃점을 먼저 — NFKC 는 "ㆍ" 를 다른 글자(ᆞ)로 바꾼다
    return unicodedata.normalize("NFKC", str(text or "").translate(_DOTS)).translate(_DOTS)


def squash(text: str) -> str:
    return "".join(norm(text).split())


# ── 낱말 ─────────────────────────────────────────────────
_TOKEN = re.compile(r"[0-9A-Za-z가-힣]+")


def words_of(text: str) -> list[str]:
    """어절을 나온 순서대로(조사는 떼지 않는다). 이어 주는 말은 뺀다."""
    return [w for w in _TOKEN.findall(norm(text).lower()) if w not in TITLE_STOPWORDS]


class SourceText:
    """낱말을 대조할 글. 띄어쓰기 차이("배수점검" = "배수 점검")는 봐주되:

    - 여러 어절에 걸친 것은 어절의 처음에서 시작해 어절의 끝(뒤에 조사만)에서 끝나야 한다 —
      "레일 용접부"에 "레일용접"은 없다.
    - 한 어절 안의 두 글자 낱말은 그 어절의 **처음**에 있을 때만 — "하수도"의 "수도", "철도로"의
      "도로"는 그 낱말이 아니다."""

    def __init__(self, texts: Iterable[str]) -> None:
        self.tokens = _TOKEN.findall(norm("\n".join(t for t in texts if t)).lower())

    def has(self, word: str) -> bool:
        w = "".join(_TOKEN.findall(norm(word).lower()))
        if not w:
            return False
        if any(t.startswith(w) or (len(w) > 2 and w in t) for t in self.tokens):
            return True
        return any(self._joined(w, i) for i in range(len(self.tokens)))

    def _joined(self, word: str, at: int) -> bool:
        """`at` 번째 어절부터 이어 붙인 글이 그 낱말인가(마지막 어절에는 조사가 붙어도 된다)."""
        rest = word
        for token in self.tokens[at:]:
            if rest in (token, stem(token)):
                return True
            if not rest.startswith(token):
                return False
            rest = rest[len(token) :]
        return False


def base_of(word: str) -> str:
    """조사를 뗀 말 — 두 글자 이상 남을 때만 뗀다("도로"·"고가"·"수도"는 그대로)."""
    short = stem(word)
    return short if len(short) >= 2 else word


def word_in_text(word: str, source: SourceText) -> bool:
    """그 어절이 글에 있거나, 조사를 뗀 말(두 글자 이상)이 글에 있나."""
    return source.has(word) or (base_of(word) != word and source.has(base_of(word)))


# ── 구절·부서·적용 대상 ───────────────────────────────────
_QUOTE_MARKS = " \"'“”‘’「」『』"
_QUOTE_TAIL = _QUOTE_MARKS + ".,;:!?。…·"
_REF_MARK = re.compile(r"\[\d{1,3}\]|\*\*")  # 원문의 인용 번호·강조 기호


def quoted(value: object, keys: Sequence[str], basis: Mapping[str, BasisItem]) -> tuple[str, str]:
    """AI 가 댄 구절이 그 근거 항목 글에 그대로 있나 → (항목 key, 구절). 없으면 ("", "")."""
    # 구절의 인용 번호·강조 기호는 `clean_text` 가 지운다 — 원문 쪽도 지우고 견준다
    text = clean_text(value or "", MAX_QUOTE_CHARS).lstrip(_QUOTE_MARKS).rstrip(_QUOTE_TAIL)
    flat = squash(text)
    if len(flat) < MIN_QUOTE_CHARS:
        return "", ""
    for key in keys:
        item = basis.get(key)
        if item is not None and flat in squash(_REF_MARK.sub("", item.text)):
            return key, text
    return "", ""


# 이름 뒤 — 어절의 끝이거나 조사(겹쳐 써도: "시설처에서는"·"시설처만의")
_AFTER_NAME = (
    r"(?=(?:에서|에게|으로|부터|까지|은|는|이|가|을|를|의|에|와|과|도|만|로|및){0,3}"
    r"(?:[^가-힣A-Za-z0-9]|$))"
)
# 본문에서 온 이름은 부서 꼴이어야 한다("배수로 점검"을 부서로 적지 않게)
_DEPARTMENT = re.compile(
    r"(?:처|부|국|팀|센터|본부|사업단|관리단|정비단|사업소|관리소|분소|주재소|사무소|연구원|연구소"
    r"|관제실|차량기지)$"
)
# 부서 꼴로 끝나지만 부서가 아닌 낱말(`NOT_ORG` 에 더해)
_NOT_DEPARTMENT: frozenset[str] = NOT_ORG | frozenset(
    "한국 미국 영국 중국 외국 각국 근처 거래처 발주처 수요처 사용처 활용처 적용처 납품처 구매처 "
    "판매처 설치처 문의처 연락처".split()
)
# "○○부"는 용접부·이음부·분기부처럼 부위인 때가 많다 — 하는 일로 끝나는 앞말일 때만 부서로 본다
_WORK_BEFORE_BU = re.compile(
    r"(?:영업|기획|총무|인사|재무|회계|홍보|안전|시설|전기|신호|통신|차량|운전|수송|물류|관제|운영|관리"
    r"|기술|연구|개발|사업|경영|감사|품질|환경|건설|토목|건축|정비|계약|자재|정보|지원|교육)부$"
)
# 부서를 가리키는 일반어 — 활용 부서 칸에 있어도 부서 이름이 아니다
_ROLE_WORDS: frozenset[str] = frozenset(
    "담당 담당자 담당부서 부서 현업 현업부서 관련부서 해당부서 유관부서 소관부서 주관부서".split()
)
_SPLIT = re.compile(r"\s*[,，、;/]\s*|\s+및\s+")


def is_part(word: str) -> bool:
    """ "용접부"·"이음부"처럼 부위를 가리키는 말 — 부서가 아니다."""
    return word.endswith("부") and not word.endswith("본부") and not _WORK_BEFORE_BU.search(word)


def part_words(text: str, source: SourceText) -> list[str]:
    """글에 든 부위 낱말 가운데 과제 글에 있는 것 — 공용 검사가 "…부"를 기관 이름으로 보지 않게."""
    found = (base_of(w) for w in words_of(text))
    return [w for w in found if len(w) >= 3 and is_part(w) and source.has(w)]


def _names_it(name: str, text: str) -> bool:
    """`text` 에 그 이름이 낱말로 그대로 있나("전기처" 안의 "기처"는 아니다)."""
    words = [re.escape(w) for w in norm(name).split()]
    if not words or len("".join(name.split())) < 2:
        return False
    return (
        re.search(r"(?<![가-힣A-Za-z0-9])" + r"\s+".join(words) + _AFTER_NAME, norm(text))
        is not None
    )


def department_of(value: object, *, users: str, texts: Iterable[str]) -> str:
    """쓸 부서 — 입력에 글자 그대로 있는 것만. `users` = 사용자가 직접 적은 활용 부서 칸
    (활용 주체 부서·활용부서 — 적은 이름 그대로), `texts` = 과제 글(부서 꼴의 이름만, "용접부" 같은
    부위는 뺀다). 하나도 없으면 빈칸."""
    raw = ", ".join(str(v) for v in value) if isinstance(value, list) else value
    if not isinstance(raw, str):
        return ""
    whole = clean_text(raw, MAX_DEPARTMENT_CHARS)
    if not whole:
        return ""
    body = "\n".join(texts)

    def known(name: str) -> bool:
        if "".join(name.split()) in _ROLE_WORDS or name in _NOT_DEPARTMENT:
            return False
        if _names_it(name, users):  # 사용자가 적은 이름 — "궤도부"도 그대로(부위 검사는 본문만)
            return True
        if is_part(name):
            return False
        if _DEPARTMENT.search(name) is None:
            return False
        return _names_it(name, body)

    if known(whole):
        return whole
    kept = [p for p in (x.strip() for x in _SPLIT.split(whole)) if p and known(p)]
    return ", ".join(dict.fromkeys(kept))


def target_of(value: object, *, texts: Sequence[str]) -> str:
    """적용 대상(시설·업무) — 낱말이 모두 과제 글에 있고 지어낸 이름·수치가 없을 때만."""
    if not isinstance(value, str) or not value.strip():
        return ""
    text = clean_text(value, MAX_TARGET_CHARS)
    words = words_of(text)
    source = SourceText(texts)
    if not words or not all(word_in_text(w, source) for w in words):
        return ""
    return "" if invented(text, texts) is not None else text
