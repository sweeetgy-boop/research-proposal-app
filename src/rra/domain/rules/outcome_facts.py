"""추천한 성과의 사실 대조 (ADR 0122) — 나오는 구절·쓸 부서·적용 대상. 순수 함수.

- `quoted`: AI 가 댄 구절이 그 근거 항목 글에 **그대로** 있나(공백·가운뎃점 문자 차이만 봐준다).
- `department_of`: 입력에 글자 그대로 있는 부서 이름만. 없으면 빈칸 — 짐작하지 않는다.
- `target_of`: 적용 대상(시설·업무)의 낱말이 모두 과제 글에 있을 때만.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence

from rra.domain.models.outcomes import BasisItem
from rra.domain.rules.invented_claims import NOT_ORG, invented
from rra.domain.rules.outcome_text import clean_text, title_words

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


# ── 구절·부서·적용 대상 ───────────────────────────────────
_QUOTE_MARKS = " \"'“”‘’「」『』"


def quoted(value: object, keys: Sequence[str], basis: Mapping[str, BasisItem]) -> tuple[str, str]:
    """AI 가 댄 구절이 그 근거 항목 글에 그대로 있나 → (항목 key, 구절). 없으면 ("", "")."""
    text = clean_text(value, MAX_QUOTE_CHARS).strip(_QUOTE_MARKS) if value else ""
    flat = squash(text)
    if len(flat) < MIN_QUOTE_CHARS:
        return "", ""
    for key in keys:
        item = basis.get(key)
        if item is not None and flat in squash(item.text):
            return key, text
    return "", ""


_AFTER_NAME = (
    r"(?=$|[^가-힣A-Za-z0-9]|(?:은|는|이|가|을|를|의|에|에서|에게|와|과|도|만|로|으로|및)"
    r"(?:[^가-힣A-Za-z0-9]|$))"
)
# 본문에서 온 이름은 부서 꼴이어야 한다("배수로 점검"을 부서로 적지 않게)
_DEPARTMENT = re.compile(
    r"(?:처|부|국|팀|센터|본부|사업단|관리단|정비단|사업소|관리소|분소|주재소|사무소|연구원|연구소"
    r"|관제실|차량기지)$"
)
# 부서 꼴로 끝나지만 부서가 아닌 낱말(`NOT_ORG` 에 더해)
_NOT_DEPARTMENT: frozenset[str] = NOT_ORG | frozenset(
    "한국 미국 영국 중국 외국 각국 근처 여부 공부 승부 콘크리트부 접속부 연결부 체결부".split()
)
_SPLIT = re.compile(r"\s*[,，、;/]\s*|\s+및\s+")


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
    """쓸 부서 — 입력에 글자 그대로 있는 것만. `users` = 활용 부서 칸(활용 주체 부서·활용부서),
    `texts` = 과제 글(여기서는 부서 꼴의 이름만). 하나도 없으면 빈칸."""
    raw = ", ".join(str(v) for v in value) if isinstance(value, list) else value
    if not isinstance(raw, str):
        return ""
    whole = clean_text(raw, MAX_DEPARTMENT_CHARS)
    if not whole:
        return ""
    body = "\n".join(texts)

    def known(name: str) -> bool:
        if _names_it(name, users):
            return True
        if _DEPARTMENT.search(name) is None or name in _NOT_DEPARTMENT:
            return False
        return _names_it(name, body)

    if known(whole):
        return whole
    kept = [p for p in (x.strip() for x in _SPLIT.split(whole)) if p and known(p)]
    return ", ".join(dict.fromkeys(kept))


def in_text(word: str, flat: str) -> bool:
    return squash(word).lower() in flat


def target_of(value: object, *, texts: Sequence[str]) -> str:
    """적용 대상(시설·업무) — 낱말이 모두 과제 글에 있고 지어낸 이름·수치가 없을 때만."""
    if not isinstance(value, str) or not value.strip():
        return ""
    text = clean_text(value, MAX_TARGET_CHARS)
    words = title_words(text)
    flat = squash(" ".join(texts)).lower()
    if not words or not all(in_text(w, flat) for w in words):
        return ""
    return "" if invented(text, texts) is not None else text
