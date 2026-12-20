"""도면 부호·용어 일치 점검 (ADR 0104) — 순수 함수. AI 없음.

명세서 본문·청구항의 "구성요소명(부호)" 꼴을 모아 문제 목록을 낸다:

    issues = check(sections, reference_signs, claims, titles=SECTION_TITLES)
    # sections: {항목 key: [문장]}, reference_signs: [(부호, 이름)], claims: [청구항 글]

문제 갈래(`CODES`, 이 순서로 낸다):
1. `sign_names` — 같은 부호에 다른 이름("센서(110)" 와 "감지부(110)"). 부호의 설명 이름도 견준다.
2. `name_signs` — 같은 이름에 다른 부호("센서(110)" 와 "센서(120)"). 부호의 설명도 견준다.
3. `undescribed_sign` — 본문·청구항에 쓴 부호가 부호의 설명에 없다.
4. `unused_sign` — 부호의 설명에만 있고 본문·청구항에 쓰이지 않은 부호.
5. `claim_term` — 청구항의 구성요소(부호를 단 이름, "상기 ○○" 로 가리킨 이름)가 발명의 설명
   (청구항 밖의 본문 항목)에 없다 — 용어 불일치. 낱말 경계로 견준다("센서" ≠ "센서부").
6. `claim_unsupported` — (경고, 버리지 않음) 청구항의 구성요소가 신고서 값·과제 글(`basis`) 어디에도
   없다 — "발명자 확인 필요". `basis` 를 줄 때만 본다.

부호가 아닌 괄호: 1900~2099 네 자리("선행 문헌(2024)" — 연도, 단 부호의 설명에 있으면 부호), 줄 머리
열거("(1) …"). 범위 "(10 내지 30)"·"(10~30)" 는 두 끝 부호와 그 사이의 부호의 설명 부호를 쓰인
것으로 센다.

부호 꼴: `10`·`110`·`10a`(끝 영문자 하나)·`100-1`(붙임표 번호)·`10'`(프라임). 괄호 안에 쉼표로
여럿(`(10, 20)`)이면 부호마다 "쓰였다"로 세되, 이름과는 묶지 않는다(앞말을 이름 여럿으로 나누는
방법이 확실하지 않다 — 이름 갈래 1·2 에서 빠진다). 다섯 자리 이상 숫자·단위가 붙은 괄호
("(10 mm)")·연도는 부호가 아니다.

이름: 괄호 바로 앞 어절부터 앞으로, 꾸밈 낱말("상기·해당·각·및·또는…")·조사나 어미로 끝나는
어절을 만나기 전까지 세 어절까지. "제1"·"제2" 는 이름에 든다. 견줄 때는 띄어쓰기를 무시한다
("영상 처리부" = "영상처리부").
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from rra.domain.models.patents import TermIssue

CODES: tuple[str, ...] = (
    "sign_names",
    "name_signs",
    "undescribed_sign",
    "unused_sign",
    "claim_term",
    "claim_unsupported",
)
CODE_LABELS: dict[str, str] = {
    "sign_names": "같은 부호에 다른 이름",
    "name_signs": "같은 이름에 다른 부호",
    "undescribed_sign": "부호의 설명에 없는 부호",
    "unused_sign": "쓰이지 않는 부호",
    "claim_term": "청구항 용어가 설명에 없음",
    "claim_unsupported": "신고서·과제 글에 없는 구성요소",
}
REFERENCE_LIST = "부호의 설명"

SIGN_PATTERN = r"\d{1,4}[a-zA-Z]?(?:-\d{1,3})?'?"
_SIGN_FULL = re.compile(rf"\s*({SIGN_PATTERN})\s*")
# 괄호: (10) · (10a) · (100-1) · (10, 20) · （10） — 안에 부호만 있을 때
_PAREN = re.compile(rf"[(（]\s*({SIGN_PATTERN}(?:\s*[,，、]\s*{SIGN_PATTERN})*)\s*[)）]")
# 범위: (10 내지 30) · (10~30)
_RANGE = re.compile(rf"[(（]\s*({SIGN_PATTERN})\s*(?:~|∼|〜|내지)\s*({SIGN_PATTERN})\s*[)）]")
_YEAR = re.compile(r"(?:19|20)\d\d")
# 부호를 지운 글(수치 대조용) — 부호 괄호·도면 번호·서수·청구항 번호
_FIGURE = re.compile(
    r"(?<![가-힣A-Za-z])(?:도면?|figure|fig\.?)\s*\d{1,3}[a-zA-Z]?(?![0-9%])", re.IGNORECASE
)
_ORDINAL = re.compile(r"제\s*\d{1,3}(?=\s*[가-힣])")
_CLAIM_REF = re.compile(r"(?:청구항\s*\d{1,3}|제\s*\d{1,3}\s*항)")

MAX_NAME_WORDS = 3
MAX_NAME_CHARS = 40
# 이름 앞에서 멈추는 꾸밈 낱말
DETERMINERS: frozenset[str] = frozenset(
    (
        "상기 해당 각 각각 그 이 저 및 또는 혹은 상기한 전술한 후술할 후술하는 복수 다수 하나 "
        "적어도 일 본 다른 또 그리고 내 외 중 위 아래 서로 "
        # 이름 앞에 오는 동사·부사 꼴(끝 글자만으로는 가리기 어려운 것)
        "있고 없고 이고 않고 받고 갖고 주고 있으며 이며 있어 위해 통해 따라 의해 대해 함께 더 "
        # 앞 구절의 끝("도 1에 도시된 바와 같이 장치(100)")
        "같이 바와 바 따라서 또한 즉 이때 여기서 특히 예를 들어 다음 아래와 위와 "
        "따르면 의하면 첫째 둘째 셋째"
    ).split()
)
# 이 끝으로 끝나는 어절은 이름이 아니다(조사·어미) — 긴 것부터. 이름 끝에 흔한
# 글자(로·도·서·면·인·진 —
# 선로·온도·센서·표면·라인·엔진)는 넣지 않는다
_STOP_ENDINGS: tuple[str, ...] = tuple(
    sorted(
        (
            "으로부터 로부터 에서는 에서 에게 으로 하는 되는 하고 되고 하여 되어 하며 되며 "
            "은 는 을 를 의 에 와 과 한 된 할 될 적"
        ).split(),
        key=len,
        reverse=True,
    )
)
# "상기 ○○" 의 끝 어절에서 떼는 조사 — 긴 것부터. 이·가 는 남는 말이 두 글자 이상일 때만
_PARTICLES: tuple[str, ...] = tuple(
    sorted(
        (
            "으로부터 로부터 에서는 에서도 에서 에게 으로써 으로서 으로 로써 로서 와의 과의 와는 "
            "과는 "
            "은 는 을 를 의 에 로 와 과 도 만 이 가"
        ).split(),
        key=len,
        reverse=True,
    )
)
_WORD = re.compile(r"[가-힣A-Za-z0-9]+")
_TRAILING_PUNCT = ",.;:!?·…\"'“”‘’「」『』[]{}"
# "상기 ○○" 에서 이름으로 보지 않는 낱말(일반어)
GENERIC_REFS: frozenset[str] = frozenset(
    "것 경우 단계 방법 과정 결과 값 정보 데이터 신호 상태 위치 시간 방향 내용 기능 동작 구성 "
    "구성요소 부분 영역 장치 시스템 발명 청구항".split()
)


def squash(text: str) -> str:
    """견줄 때의 꼴 — 띄어쓰기를 지우고 영문은 소문자."""
    return "".join(str(text or "").split()).lower()


def normalize_sign(sign: str) -> str:
    """부호 꼴 맞추기 — 공백 제거·영문 소문자·전각 붙임표는 붙임표로."""
    return "".join(str(sign or "").split()).replace("－", "-").replace("‐", "-").lower()


def is_sign(text: str) -> bool:
    """부호 꼴인가 (`10`·`10a`·`100-1`·`10'`)."""
    return _SIGN_FULL.fullmatch(str(text or "")) is not None


def signs_in(paren_body: str) -> list[str]:
    return [normalize_sign(s) for s in re.split(r"[,，、]", paren_body) if s.strip()]


def _ends_with_stop(word: str) -> bool:
    return any(word.endswith(e) and len(word) > len(e) for e in _STOP_ENDINGS)


_LEAD_PUNCT = "([{「『\"'“‘<〈"
_TAIL_WORD = re.compile(r"[가-힣A-Za-z0-9]+$")


def name_before(text: str, known: Iterable[str] = ()) -> str:
    """괄호 앞 글 → 구성요소 이름(띄어쓰기 그대로, 없으면 빈 글).

    `known`(부호의 설명에 적힌 이름 등)이 괄호 앞 글의 끝과 (띄어쓰기를 무시하고) 맞으면 가장 긴
    것을 그대로 쓴다 — 조사처럼 보이는 글자로 끝나는 낱말이 든 이름("회로 기판")도 온전히 잡는다.
    아니면 어절 규칙으로 앞으로 넓힌다."""
    head = text.rstrip()
    flat = squash(head)
    best = ""
    for name in known:
        key = squash(name)
        if key and flat.endswith(key) and len(key) > len(squash(best)):
            before = flat[: -len(key)]
            if not before or not _TAIL_WORD.search(before[-1:]) or _boundary(head, name):
                best = name
    if best:
        return " ".join(best.split())
    words = head.split()
    picked: list[str] = []
    for i, raw in enumerate(reversed(words)):
        if i == 0:
            word = raw.lstrip(_LEAD_PUNCT)
            if not word or word[-1] in _TRAILING_PUNCT:
                break
            if not _WORD.fullmatch(word):  # 어절 안에 문장 부호 — 끝의 글자 묶음만 이름
                tail = _TAIL_WORD.search(word)
                if tail:
                    picked.append(tail.group(0))
                break
            picked.append(word)
            continue
        word = raw.lstrip(_LEAD_PUNCT)
        if len(picked) >= MAX_NAME_WORDS or not _WORD.fullmatch(word):
            break
        if word in DETERMINERS or _ends_with_stop(word):
            break
        picked.append(word)
        if word != raw:  # 여는 따옴표·괄호 — 이름의 시작
            break
    name = " ".join(reversed(picked)).strip()
    return name if len(name) <= MAX_NAME_CHARS else ""


def _boundary(head: str, name: str) -> bool:
    """괄호 앞 글이 이름 앞에서 어절이 끊기는가 ("…된 회로 기판" 의 "회로 기판")."""
    words = name.split()
    tail = head.split()[-len(words) :] if words else []
    return [w.lstrip(_LEAD_PUNCT) for w in tail] == words


@dataclass(frozen=True)
class Mention:
    """본문·청구항에서 찾은 부호 하나. `name` 은 부호가 하나뿐인 괄호에서만(여럿이면 빈 글)."""

    sign: str
    name: str
    where: str
    in_claims: bool


def _sign_parens(text: str, listed: Iterable[str] = ()) -> list[tuple[int, int, list[str], bool]]:
    """글의 부호 괄호 — (시작, 끝, 부호들, 이름과 묶는가). 연도(1900~2099, 부호의 설명에 없을 때)·
    줄 머리 열거("(1) …")는 빼고, 범위는 두 끝과 그 사이의 부호의 설명 부호로 푼다."""
    text = text or ""
    listed_set = {normalize_sign(x) for x in listed}
    out: list[tuple[int, int, list[str], bool]] = []
    for m in _RANGE.finditer(text):
        a, b = normalize_sign(m.group(1)), normalize_sign(m.group(2))
        signs = [a, b]
        if a.isdigit() and b.isdigit():
            lo, hi = sorted((int(a), int(b)))
            between = [x for x in listed_set if x not in signs and lo < (_base(x) or 0) < hi]
            signs += sorted(between, key=_sign_sort)
        out.append((m.start(), m.end(), signs, False))
    for m in _PAREN.finditer(text):
        if not text[: m.start()].split("\n")[-1].strip():
            continue  # 줄 머리 열거 "(1) …"
        signs = [
            s for s in signs_in(m.group(1)) if not (_YEAR.fullmatch(s) and s not in listed_set)
        ]
        if signs:
            out.append((m.start(), m.end(), signs, len(signs) == 1))
    return sorted(out)


def signs_used(text: str, listed: Iterable[str] = ()) -> set[str]:
    """글에 쓰인 부호(연도·열거 제외, 범위는 풀어서)."""
    return {sign for _s, _e, signs, _n in _sign_parens(text, listed) for sign in signs}


def _base(sign: str) -> int | None:
    m = re.match(r"\d+", sign)
    return int(m.group(0)) if m and m.group(0) == sign.rstrip("'") else None


def mentions(
    text: str,
    where: str,
    *,
    in_claims: bool = False,
    known: Sequence[str] = (),
    listed: Iterable[str] = (),
) -> list[Mention]:
    """글 하나에서 "구성요소명(부호)" 꼴을 모두 찾는다. `known` 은 `name_before` 에, `listed` 는
    부호의 설명의 부호(연도처럼 보여도 부호로 본다·범위 사이 부호)."""
    out: list[Mention] = []
    for start, _end, signs, named in _sign_parens(text, listed):
        name = name_before(text[:start], known) if named else ""
        for s in signs:
            out.append(Mention(sign=s, name=name, where=where, in_claims=in_claims))
    return out


def strip_structure(text: str, signs: Mapping[str, str] | None = None) -> str:
    """지어낸 수치 검사에 넘길 글 — 도면 번호·서수("제1")·청구항 번호를 지운다(사실 수치가 아니다).

    괄호는 `signs`(그 초안의 부호의 설명 {부호: 이름})에 있는 부호이면서 **괄호 앞 이름이 그 부호의
    이름과 맞는 것만** 지운다("제어부(120)"). 이름이 다르거나("임계값(60)") 부호의 설명에 없는
    괄호의
    숫자는 남아 수치로 대조된다. `signs` 가 없으면(신고서·조사서 — 부호 없는 글) 괄호를 지우지
    않는다.
    범위·여러 부호 괄호는 모든 부호가 부호의 설명에 있고 앞 이름이 그 가운데 하나의 이름일 때만."""
    out = text or ""
    if signs:
        table = {normalize_sign(k): " ".join(str(v or "").split()) for k, v in signs.items()}
        known = [v for v in table.values() if v]
        cuts: list[tuple[int, int]] = []
        for start, end, found, _named in _sign_parens(out, table):
            if not all(s in table for s in found):
                continue
            name = squash(name_before(out[:start], known))
            if name and any(squash(table[s]) == name for s in found):
                cuts.append((start, end))
        for start, end in reversed(cuts):
            out = out[:start] + out[end:]
    out = _CLAIM_REF.sub("", out)
    out = _FIGURE.sub("", out)
    out = _ORDINAL.sub("", out)
    return " ".join(out.split())


def _strip_particle(word: str) -> str:
    for p in _PARTICLES:
        if word.endswith(p) and len(word) > len(p):
            rest = word[: -len(p)]
            if p in ("이", "가") and len(rest) < 2:
                continue
            return rest
    return word


def referred_terms(text: str) -> list[str]:
    """ "상기 ○○" 로 가리킨 이름 — 조사로 끝나는 어절까지(조사는 뗀다), 세 어절까지. 부호 괄호를
    지운 글에서 찾는다(부호를 단 이름은 `mentions` 가 본다)."""
    plain = _RANGE.sub("", _PAREN.sub("", text or ""))
    words = plain.split()
    out: list[str] = []
    for i, w in enumerate(words):
        if w != "상기":
            continue
        picked: list[str] = []
        for raw in words[i + 1 : i + 1 + MAX_NAME_WORDS]:
            word = raw.strip(_TRAILING_PUNCT)
            if not word or not _WORD.fullmatch(word) or word in DETERMINERS:
                break
            stem = _strip_particle(word)
            ended = stem != word or raw != word
            picked.append(stem)
            if ended:
                break
        name = " ".join(picked).strip()
        if name and squash(name) not in GENERIC_REFS and len(name) <= MAX_NAME_CHARS:
            out.append(name)
    return out


@dataclass
class _Seen:
    shown: dict[str, str] = field(default_factory=dict)  # 맞춘 꼴 → 처음 본 꼴
    where: dict[str, list[str]] = field(default_factory=dict)

    def add(self, key: str, shown: str, where: str) -> None:
        self.shown.setdefault(key, shown)
        places = self.where.setdefault(key, [])
        if where not in places:
            places.append(where)


def _sign_sort(sign: str) -> tuple[int, str]:
    m = re.match(r"\d+", sign)
    return (int(m.group(0)) if m else 0, sign)


def check(
    sections: Mapping[str, Sequence[str]],
    reference_signs: Iterable[tuple[str, str]],
    claims: Sequence[str],
    *,
    titles: Mapping[str, str] | None = None,
    basis: Sequence[str] | None = None,
) -> list[TermIssue]:
    """명세서 본문 항목·부호의 설명·청구항 → 문제 목록(갈래 순서, 갈래 안에서는 부호·이름 순).
    `basis`(신고서 값·과제 글)를 주면 청구항 구성요소의 근거도 본다(`claim_unsupported`, 경고)."""
    titles = titles or {}
    listed: dict[str, str] = {}  # 부호 → 부호의 설명 이름(처음 것)
    for sign, name in reference_signs:
        s = normalize_sign(sign)
        if s and s not in listed:
            listed[s] = " ".join(str(name or "").split())
    known = [n for n in listed.values() if n]
    found: list[Mention] = []
    body_text: list[str] = []
    for key, lines in sections.items():
        where = titles.get(key, key)
        for line in lines or []:
            body_text.append(line)
            found.extend(mentions(line, where, known=known, listed=listed))
    for i, text in enumerate(claims, start=1):
        found.extend(mentions(text, f"청구항 {i}", in_claims=True, known=known, listed=listed))

    # 부호별 이름, 이름별 부호
    names_of: dict[str, _Seen] = {}
    signs_of: dict[str, _Seen] = {}
    used: _Seen = _Seen()
    for m in found:
        used.add(m.sign, m.sign, m.where)
        if m.name:
            names_of.setdefault(m.sign, _Seen()).add(squash(m.name), m.name, m.where)
            signs_of.setdefault(squash(m.name), _Seen()).add(m.sign, m.sign, m.where)
    for sign, name in listed.items():
        if name:
            names_of.setdefault(sign, _Seen()).add(squash(name), name, REFERENCE_LIST)
            signs_of.setdefault(squash(name), _Seen()).add(sign, sign, REFERENCE_LIST)

    issues: list[TermIssue] = []
    for sign in sorted(names_of, key=_sign_sort):
        seen = names_of[sign]
        if len(seen.shown) > 1:
            names = list(seen.shown.values())
            issues.append(
                TermIssue(
                    code="sign_names",
                    sign=sign,
                    values=names,
                    where=_places(seen),
                    message=f"부호 {sign} 에 이름이 여러 개입니다: {', '.join(names)}",
                )
            )
    for key in sorted(signs_of):
        seen = signs_of[key]
        if len(seen.shown) > 1:
            signs = sorted(seen.shown.values(), key=_sign_sort)
            name = _display_name(key, names_of, seen)
            issues.append(
                TermIssue(
                    code="name_signs",
                    name=name,
                    values=signs,
                    where=_places(seen),
                    message=f"'{name}' 에 부호가 여러 개입니다: {', '.join(signs)}",
                )
            )
    for sign in sorted(used.shown, key=_sign_sort):
        if sign not in listed:
            name = _first_name(names_of.get(sign))
            label = f"부호 {sign}" + (f"({name})" if name else "")
            issues.append(
                TermIssue(
                    code="undescribed_sign",
                    sign=sign,
                    name=name,
                    where=list(used.where.get(sign, [])),
                    message=f"{label} — 부호의 설명에 없습니다",
                )
            )
    for sign in sorted(listed, key=_sign_sort):
        if sign not in used.shown:
            name = listed[sign]
            label = f"부호 {sign}" + (f"({name})" if name else "")
            issues.append(
                TermIssue(
                    code="unused_sign",
                    sign=sign,
                    name=name,
                    where=[REFERENCE_LIST],
                    message=f"{label} — 부호의 설명에만 있고 본문·청구항에 쓰이지 않습니다",
                )
            )
    issues.extend(_claim_terms(found, claims, body_text, basis))
    return issues


def _places(seen: _Seen) -> list[str]:
    out: list[str] = []
    for places in seen.where.values():
        for p in places:
            if p not in out:
                out.append(p)
    return out


def _first_name(seen: _Seen | None) -> str:
    if seen is None or not seen.shown:
        return ""
    return next(iter(seen.shown.values()))


def _display_name(key: str, names_of: Mapping[str, _Seen], seen: _Seen) -> str:
    for sign in seen.shown.values():
        shown = names_of.get(sign)
        if shown is not None and key in shown.shown:
            return shown.shown[key]
    return key


_SUFFIX = "(?:들)?(?:" + "|".join(re.escape(p) for p in _PARTICLES) + ")?"


def has_term(name: str, text: str) -> bool:
    """이름이 글에 **낱말로** 있는가 — 띄어쓰기는 무시하되 앞뒤가 다른 글자로 이어지면 아니다
    ("센서" 는 "센서부" 에 없다, "센서는"·"센서들의" 에는 있다)."""
    words = [re.escape(w) for w in str(name or "").split()]
    if not words:
        return False
    pattern = rf"(?<![가-힣A-Za-z0-9]){r'\s*'.join(words)}{_SUFFIX}(?![가-힣A-Za-z0-9])"
    return re.search(pattern, text or "") is not None


def _claim_terms(
    found: Sequence[Mention],
    claims: Sequence[str],
    body: Sequence[str],
    basis: Sequence[str] | None,
) -> list[TermIssue]:
    """청구항의 구성요소가 발명의 설명(청구항 밖 본문)에 없다 / 신고서·과제 글에 없다(경고)."""
    desc = " ".join(_RANGE.sub(" ", _PAREN.sub(" ", t)) for t in body)
    terms: dict[str, tuple[str, list[str]]] = {}
    for m in found:
        if m.in_claims and m.name:
            shown, where = terms.setdefault(squash(m.name), (m.name, []))
            if m.where not in where:
                where.append(m.where)
    for i, text in enumerate(claims, start=1):
        for name in referred_terms(text):
            shown, where = terms.setdefault(squash(name), (name, []))
            if f"청구항 {i}" not in where:
                where.append(f"청구항 {i}")
    out: list[TermIssue] = []
    for key in sorted(terms):
        shown, where = terms[key]
        if not key or has_term(shown, desc):
            continue
        out.append(
            TermIssue(
                code="claim_term",
                name=shown,
                where=where,
                message=f"청구항의 '{shown}' 이(가) 발명의 설명에 없습니다 — 용어를 맞춰 주십시오",
            )
        )
    if basis is not None:
        ground = " ".join(_RANGE.sub(" ", _PAREN.sub(" ", t)) for t in basis if t)
        for key in sorted(terms):
            shown, where = terms[key]
            plain = _ORDINAL_NAME.sub("", shown).strip() or shown
            if not key or has_term(shown, ground) or has_term(plain, ground):
                continue
            out.append(
                TermIssue(
                    code="claim_unsupported",
                    name=shown,
                    where=where,
                    message=(
                        f"청구항의 '{shown}' — 신고서·과제 글에 없는 구성요소입니다 — 발명자 확인 "
                        "필요"
                    ),
                )
            )
    return out


_ORDINAL_NAME = re.compile(r"^제\s*\d{1,3}\s*")


def counts(issues: Iterable[TermIssue]) -> dict[str, int]:
    out = {c: 0 for c in CODES}
    for i in issues:
        out[i.code] = out.get(i.code, 0) + 1
    return out
