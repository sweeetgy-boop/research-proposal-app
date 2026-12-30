"""받은 글과 날짜 다듬기 (순수).

- 담당자·작성자 이름, 전화, 메일은 여기서 버린다 — 뒤의 어느 단계도 보지 않는다.
- 글을 자를 때는 문장 끝에서 자른다 — "최대"·"목표" 같은 조건 말이 수와 떨어지지 않게.
- 날짜는 받은 글자 그대로와 정밀도를 준다. 모르는 월·일을 아는 것처럼 적지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date

from rra.adapters.sources.korail_web._pii import EMAIL, PHONE, strip_pii
from rra.domain.models.periodical import SourceDate

_YMD = re.compile(r"(\d{4})(?:[-./](\d{1,2})(?:[-./](\d{1,2}))?)?(?=$|[T\s])")
_YYYYMMDD = re.compile(r"(\d{4})(\d{2})(\d{2})")
_SENTENCE_END = re.compile(r"[.!?][\"”’')\]]*(?=\s|$)|[。！？][」』）]*")

# 보도자료 끝의 "담당 부서 / 책임자 / 과장 / 이름 / (전화)" 표
_CONTACT_HEAD = re.compile(r"^(?:<[^>]*>|\W)*담당\s*(?:부서|자|과)(?:\s|$|[:：(])")
_CONTACT_STOP = re.compile(r"^\W*(?:(?:참\s?고|붙\s?임|별\s?첨|첨\s?부)\s*\d*|□.*)")
_CONTACT_LINES = 80
_POST = (
    r"(?:제?\s?[12]\s?차관|부총리|장관|차관|청장|이사장|사장|원장|위원장|본부장|국장|실장|정책관|"
    r"회장|시장|도지사|지사|처장|총장|단장|과장|팀장|교수|대표)"
)
_POST_NAME = re.compile(
    rf"\(\s*(?:[가-힣A-Za-z·\s]{{0,20}})?{_POST}(?:\s*직무대행)?\s*[가-힣]{{2,4}}\s*\)"
)
_SURNAME = (
    "김이박최정강조윤장임한오서신권황안송류유홍전고문양손배백허남심노하곽성차주우구민나진지엄채원"
    "천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용"
)
_NAME_POST = re.compile(
    rf"(?<![가-힣])[{_SURNAME}][가-힣]{{2}}\s+(?=(?:[가-힣A-Za-z·]{{2,20}}\s+)?[가-힣]{{0,12}}{_POST}"
    r"(?:은|는|이|가|도|의|,|\s|$))"
)
# 표가 한 칸 한 줄로 풀리면 직급과 이름이 두 줄이 된다 — "과  장" / "홍길동"
_SPLIT_RANK = re.compile(r"(?<![가-힣])([가-힣]{0,4}[과처부팀국실차계단소원]) +장(?![가-힣])")
_RANK_ONLY = re.compile(
    r"(?:[가-힣]{0,6}(?:과장|처장|부장|팀장|국장|실장|차장|계장|단장|소장|원장|센터장|정책관|기획관)|"
    r"사무관|서기관|주무관|연구관|연구사|행정관|대리|주임|경정|경감)"
)
_NAME_ONLY = re.compile(r"[가-힣]\s?[가-힣]\s?[가-힣]{0,2}")
_ROLE_ONLY = frozenset({"담당부서", "책임자", "담당자", "담당"})
_JA_CONTACT = re.compile(r"(?:問い?合わ?せ先|連絡先)")
_JA_LINE = re.compile(r"TEL|ＴＥＬ|内線|直通|FAX")
_EN_CONTACT = re.compile(
    r"^\s*(?:notes? (?:to|for) editors?|media (?:enquiries|contacts?)|press (?:office|enquiries)|"
    r"contact(?: us| details)?\s*:?\s*$|for further information contact)\b",
    re.IGNORECASE,
)
_EN_PHONE = re.compile(r"(?<!\d)(?:\+44\s?|\(?0)\d{2,4}\)?[\s-]\d{3,4}[\s-]?\d{3,4}(?!\d)")


# ── 날짜 ─────────────────────────────────────────────────
def source_date(raw: str) -> SourceDate:
    """ "2026-12-27"·"2026/12/27"·"20261227"·ISO 시각 → 원문과 아는 데까지. "20261200" 은 달까지."""
    text = " ".join((raw or "").split())[:60]
    m = _YYYYMMDD.fullmatch(text) or _YMD.match(text)
    if m is None:
        return SourceDate(raw=text)
    y, mo, d = (int(x or 0) for x in m.groups())
    precision = "day" if mo and d else "month" if mo else "year"
    try:
        return SourceDate(
            raw=text, value=date(y, mo or 1, (d or 1) if mo else 1), precision=precision
        )
    except ValueError:
        return SourceDate(raw=text)


# ── 글 ───────────────────────────────────────────────────
def cut(text: str, limit: int) -> str:
    """상한 안의 마지막 문장 끝까지. 문장 끝이 없으면 줄 끝, 그것도 없으면 빈 글."""
    text = text.strip()
    if len(text) <= limit:
        return text
    ends = [m.end() for m in _SENTENCE_END.finditer(text) if m.end() <= limit]
    at = ends[-1] if ends else text.rfind("\n", 0, limit + 1)
    return text[: max(at, 0)].strip()


def clean_korean(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        if _CONTACT_HEAD.match(lines[i].strip()):
            i = _after_contacts(lines, i)
            continue
        out.append(lines[i])
        i += 1
    body = _NAME_POST.sub("", _POST_NAME.sub("", "\n".join(_without_names(out))))
    kept = [ln for ln in body.splitlines() if not (EMAIL.search(ln) or PHONE.search(ln))]
    return strip_pii("\n".join(kept)).strip()


def _after_contacts(lines: Sequence[str], start: int) -> int:
    """연락처 표가 끝나는 줄 — "참고 1"·"□" 앞의 마지막 전화번호 다음. 전화가 없으면 이 줄만."""
    last = start
    for j in range(start + 1, min(len(lines), start + _CONTACT_LINES)):
        if _CONTACT_STOP.match(lines[j].strip()):
            break
        if PHONE.search(lines[j]):
            last = j
    return last + 1


def _without_names(lines: Sequence[str]) -> list[str]:
    """전화번호 없이 남은 표 — 직급만 있는 줄과 바로 다음의 이름 줄을 뺀다."""
    out: list[str] = []
    after_rank = False
    for line in lines:
        text = _SPLIT_RANK.sub(r"\1장", line).strip()
        if after_rank and _NAME_ONLY.fullmatch(text):
            after_rank = False
            continue
        after_rank = _RANK_ONLY.fullmatch(text) is not None
        if not after_rank and "".join(text.split()) not in _ROLE_ONLY:
            out.append(text)
    return out


def clean_japanese(text: str) -> str:
    m = _JA_CONTACT.search(text)
    body = text[: m.start()] if m else text
    return "\n".join(
        ln for ln in body.splitlines() if not (_JA_LINE.search(ln) or EMAIL.search(ln))
    ).strip()


def clean_english(text: str) -> str:
    out: list[str] = []
    for ln in text.splitlines():
        if _EN_CONTACT.match(ln):
            break
        if not (EMAIL.search(ln) or _EN_PHONE.search(ln)):
            out.append(ln)
    return "\n".join(out).strip()


# ── 제목 거르기 ──────────────────────────────────────────
def has_any(title: str, words: Sequence[str]) -> bool:
    low = "".join(title.split()).casefold()
    return any("".join(w.split()).casefold() in low for w in words if w.strip())


# ── 철도 이야기인가 ──────────────────────────────────────
# 낱말 뒤에 붙어 한 덩이가 되는 말 — "철도 차량, 선박 등" 의 "차량"
_TAIL = (
    r"(?:\s?(?:차량|산업|분야|시설|교통|운송|터널|교량|건설|공사)"
    r"|\s(?:tunnels?|bridges?|lines?|tracks?|systems?|vehicles?|networks?|infrastructure|stations?))?"
)
_MARK = r"(?:[,，、·ㆍ/]|\s(?:및|또는|and|or)\s)"
_LIST_BEFORE = re.compile(rf"{_MARK}\s*(?:(?:및|또는|and|or)\s+)?$", re.IGNORECASE)
_LIST_AFTER = re.compile(rf"{_TAIL}(?:\s*{_MARK}|\s?등(?![가-힣]{{2}})|\s?etc\b)", re.IGNORECASE)
_LIST_MORE = re.compile(rf"{_MARK}|\s등(?:[의에을과\s]|$)|\setc\b", re.IGNORECASE)
_NEAR = 30


def mentions(text: str, words: Sequence[str], lookalikes: Sequence[str] = ()) -> bool:
    """글이 `words` 를 뚜렷이 말하는가. "자동차, 철도, 선박 등" 처럼 늘어놓은 이름은 치지 않는다.
    `lookalikes` 는 글자만 같은 다른 말("열차단"·"철도금")이다."""
    text = " ".join(text.split())
    for other in lookalikes:
        text = text.replace(other, "■")
    wanted = [
        rf"\b{re.escape(w)}(?:s|ways?|roads?)?\b" if w.isascii() else re.escape(w)
        for w in words
        if w.strip()
    ]
    if not wanted:
        return False
    found = re.finditer("|".join(wanted), text, re.IGNORECASE)
    return any(not _listed(text, m.start(), m.end()) for m in found)


def _listed(text: str, start: int, end: int) -> bool:
    """이름을 늘어놓은 자리인가 — 앞뒤가 모두 쉼표·"및"·"등" 이거나, 한쪽 너머에 더 이어진다."""
    before = _LIST_BEFORE.search(text[:start])
    after = _LIST_AFTER.match(text, end)
    if before and after:
        return True
    if after:
        return bool(
            _LIST_MORE.search(re.split(r"[.。]", text[after.end() : after.end() + _NEAR])[0])
        )
    if before:
        left = text[max(0, before.start() - _NEAR) : before.start()]
        return bool(_LIST_MORE.search(re.split(r"[.。]", left)[-1]))
    return False


def is_about(title: str, body: str, words: Sequence[str], lookalikes: Sequence[str] = ()) -> bool:
    """제목에 있거나, 글이 뚜렷이 말한다. 낱말로 찾은 답에서 스치기만 한 것을 거른다."""
    return mentions(title + " ", words, lookalikes) or mentions(body, words, lookalikes)
