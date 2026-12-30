"""연구보고서 문장을 원문과 견주기 (ADR 0137) — 순수 함수.

`report_writing.sentence_problem` 은 자료에 **없는 것**(수·이름·출처·결과)을 적은 문장을 버린다.
여기는 자료에 **있는 것을 다르게** 적은 문장을 찾는다 — 버리지 않고 "원문과 견주어 보십시오" 로
표시해 사람이 정한다. 표시에는 늘 **쓴 것과 원문**을 나란히 보인다.

- 수는 값·단위·조건(이상·이하)까지 견주고, 그 수가 말하는 대상이 원문과 같은지 본다. "두 번" 과
  "2회" 는 같은 것이다. "1.5km" 를 "1,500m" 로 적은 것은 글자가 다르므로 표시한다.
- 부정하는 말(않다·없다·어렵다)은 부정한 말까지 견준다. 원문에 있던 부정이 빠진 것도 찾는다.
- 견줌(보다·비해)의 두 쪽, 범위(모두·에도·만), 정한 것과 실제, 계획과 실적을 본다.
- 무엇이 다른지 말할 수 없는 것(원문에 없는 풀이말, 두 문장을 합친 것)은 표시하지 않는다 — 옳은
  문장의 절반에 붙어 아무도 보지 않게 된다. 그쪽은 견주는 AI(`report_compare`)가 본다.
- 까닭은 둘로 나눈다. 수·단위·조건·부정의 유무가 다른 것은 **확실한 것**이라 늘 보인다. 나머지는
  **의심**이라 견주는 AI 가 다르다고 할 때, 또는 AI 에 묻지 못했을 때만 보인다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache

from rra.domain.rules import (
    counted_nouns,
    edit_meaning,
    edit_measures,
    edit_tense,
    edit_words,
    number_words,
)
from rra.domain.rules import invented_claims as claims

LOOK = "원문과 견주어 보십시오."
UNCOMPARED = "이 문단은 AI 가 원문과 견주지 못했습니다."
DOUBTS: dict[str, str] = {
    "number": "수나 단위가 원문과 다릅니다.",
    # 값은 같다 — 틀렸다는 말이 되지 않게
    "written": "숫자나 단위를 원문과 다르게 적었습니다.",
    "pair": "수와 그 대상의 짝이 원문과 다를 수 있습니다.",
    "bound": "수에 붙은 조건(이상·이하 등)이 원문과 다릅니다.",
    "uncompared": UNCOMPARED,
    "extreme": "가장 크거나 작다는 말이 원문과 다릅니다.",
    "cycle": "하루·한 달·한 해 같은 주기가 원문과 다를 수 있습니다.",
    "negation": "부정하는 말(않다·없다·어렵다)이 원문과 다릅니다.",
    "reversed": "원문과 반대로 읽힐 수 있습니다.",
    "compare": "무엇을 무엇과 견주었는지 원문과 다를 수 있습니다.",
    "result": "이미 이루었다는 말이 원문에 없습니다.",
    "far": "원문의 말과 많이 다릅니다.",
    "scope": "범위를 말하는 말(모두·에도·만 등)이 원문에 없습니다.",
    "rule": "정한 것과 실제로 한 것이 원문과 다를 수 있습니다.",
    "tense": "이미 한 일인지 앞으로 할 일인지 원문과 다를 수 있습니다.",
    "mixed": "서로 다른 자료의 내용을 하나로 이었을 수 있습니다.",
    "advice": "원문에는 없는 제안입니다.",
    "plan": "권하거나 제안한 것을 정해진 계획으로 적었을 수 있습니다.",
    "computed": "자료의 숫자로 셈한 값입니다.",
    "counted": "원문에 늘어놓은 것을 센 수입니다.",
    "count": "이 수를 원문에서 찾지 못했습니다.",
    "plan_name": "이 계획·사업의 이름이 원문에 없습니다.",
    "dangling": "무엇을 받는 말인지 이 글에서는 알 수 없습니다.",
    "whose": "어느 자료의 조사인지 알 수 없습니다.",
    "orphan": "바로 앞 문장이 빠져 무엇을 말하는지 달라졌을 수 있습니다.",
    "unsure_number": "자료마다 숫자가 다를 수 있는 항목입니다.",
    "hidden_number": "자료마다 숫자가 다른데 목록에 다 보이지 못한 항목입니다.",
}
# 말의 꼴로 짐작하는 갈래 — 옳은 문장에도 붙는다
UNSURE = frozenset(
    "pair reversed compare result far scope rule tense mixed orphan cycle count".split()
)
MAX_REASONS = 2
SHOWN = 70  # 까닭에 보이는 구절의 길이


@dataclass(frozen=True)
class Doubt:
    """견주어 볼 까닭 하나 — 쓴 구절과, 그것과 다른 원문의 구절(없으면 빈칸)."""

    code: str
    mine: str = ""
    theirs: str = ""
    label: str = ""  # DOUBTS 에 없는 갈래(견주는 AI)의 문구
    # 글자로 견주어 확실히 다른 것(수·단위·조건·부정의 유무). 아니면 의심일 뿐이라, 견주는 AI 가
    # 같다고 하면 보이지 않는다(`report_writing.settle`)
    sure: bool = True


def _short(text: str) -> str:
    text = " ".join(text.split()).strip(" ,.;")
    return text if len(text) <= SHOWN else text[: SHOWN - 1].rstrip() + "…"


def _say(d: Doubt) -> str:
    head = d.label or DOUBTS[d.code]
    mine, theirs = _short(d.mine), _short(d.theirs)
    if mine and theirs:
        return f"{head} 쓴 글 “{mine}” ↔ 원문 “{theirs}”"
    if theirs:
        return f"{head} 원문 “{theirs}”"
    return f"{head} 쓴 글 “{mine}”" if mine else head


_FIRST = ("number", "negation")  # 여럿이면 이것부터 보인다


def _rank(d: Doubt) -> int:
    texts = [DOUBTS[c] for c in _FIRST]
    return 0 if d.code in _FIRST or any(d.label.startswith(t) for t in texts) else 1


def reason(found: Sequence[Doubt]) -> str:
    """화면에 보일 까닭 — "원문과 견주어 보십시오. … 쓴 글 “…” ↔ 원문 “…”". 수와 부정이 앞이고, 다
    보이지 못하면 몇 가지가 더 있는지 말한다."""
    first: dict[str, Doubt] = {}
    for d in found:
        first.setdefault(d.code, d)
    every = sorted(first.values(), key=_rank)
    said = [_MORE_THAN.sub("", _say(d)).strip() for d in every[:MAX_REASONS]]
    more = max(len(every) - MAX_REASONS, 0) + sum(
        int(n) for d in every for n in _MORE_THAN.findall(d.label)
    )
    return " ".join([LOOK, *said, *([f"그 밖에 {more}가지가 더 있습니다."] if more else [])])


_MORE_THAN = re.compile(r"\s*그 밖에 (\d+)가지가 더 있습니다\.")


# ── 1. 글 나누기 ───────────────────────────────────────────
_SENTENCE = re.compile(r"(?<=[^\d\s][.!?])\s+")
_CLAUSE = re.compile(
    r"[,;]\s+|(?<=[가-힣]으나)\s+|(?<=지만)\s+|(?<=[하되]나)\s+|(?<=[가-힣]으며)\s+|(?<=[하되이]며)\s+"
    r"|(?<=[았었였했됐이하되]고)\s+"
)
_TOKEN = re.compile(r"[A-Za-z0-9가-힣]+")
_EMPTY = frozenset(
    "결과 가운데 이상 이하 미만 초과 이내 각각 모두 이는 이를 그리고 또한 다만".split()
)


@lru_cache(maxsize=4096)
def head(token: str) -> str:
    """활용·조사를 뗀 견줌 말. "A구간"·"B구간" 은 다른 말이다."""
    if re.match(r"[A-Za-z0-9]", token):
        return claims.stem(token).lower()
    return edit_words.head(claims.stem(token))


def _heads(text: str) -> list[str]:
    return [
        head(t)
        for t in _TOKEN.findall(text)
        if not re.fullmatch(r"\d+", t) and claims.stem(t) not in _EMPTY and len(t) > 1
    ]


@lru_cache(maxsize=512)
def _clauses(text: str) -> tuple[str, ...]:
    return tuple(c for s in _SENTENCE.split(text) for c in _CLAUSE.split(s) if c.strip())


def _sentences(allowed: Sequence[str]) -> list[str]:
    return [s for t in allowed for s in _SENTENCE.split(" ".join(t.split())) if s]


def _nearest(part: str, source: Sequence[str], room: float = 1.0) -> list[str]:
    """겹치는 말이 가장 많은 절들 — 여러 절에 나오는 말은 가볍게 센다."""
    mine = set(_heads(part))
    sets = [set(_heads(c)) for c in source]
    often = Counter(h for s in sets for h in s)
    scores = [sum(1 / often[h] for h in mine & s) for s in sets]
    best = max(scores, default=0)
    return (
        [c for n, c in zip(scores, source, strict=True) if n > best * room - 1e-9] if best else []
    )


# ── 2. 수 ─────────────────────────────────────────────────
@dataclass(frozen=True)
class _Number:
    key: tuple
    token: str  # 글자 그대로 — "30도이상"
    before: frozenset[str]
    after: frozenset[str]
    tail: frozenset[str]  # 다음 수까지의 말 전부
    ruled: bool
    change: bool  # "18.5% 낮았다" — 값이 아니라 차이다
    base: str  # "상담의 41%" 의 "상담" — 무엇에 대한 비율인가
    whole: bool  # "212km 가운데" — 전체를 말하는 수
    when: str  # "5년 뒤"·"5년마다"
    edge: str  # "2028년부터"·"2028년까지"
    clause: str


_BOUND = re.compile(
    r"\s*(?:인\s*)?(이상|이하|미만|이내|안에|까지|내외|안팎"
    r"|(?:이나|[을를이가은는도나])?\s*(?:(?:훌쩍|크게|조금|약간|살짝)\s*)?(?:초과|넘|밑돌|웃돌)"
    r"|[이가도은는]?\s*(?:채\s*)?(?:안\s*[되된됐]|[되돼]지\s*[않못])"
    r"|[을를이]?\s*지[난났](?!\s*(?:뒤|후|해))|(?:에|에는|에도)?\s*(?:못\s*미|미치지\s*못)|\s*아래)"
)
_CHANGE = re.compile(
    r"\s*(?:더\s*)?(?:높|낮|늘[어었리렸]|줄[어었이인였]|많[았은다이]|적[었은다게]|작[았은다]"
    r"|크[다고며게]|컸|증가|감소|절감|저감|상승|하락|길[었고다]|짧|빨라|빨랐|빠르|느리"
    r"|떨어|내[려렸]|올[라랐]|오르|올랐|단축)"
)
_BASE = re.compile(
    r"([A-Za-z가-힣][A-Za-z0-9가-힣]{1,19}?)(?:의|\s*(?:가운데|중)(?:에서|에|의)?[는도만]?)\s*(?:약|평균|모두|전체|각각)?\s*\Z"
)
# "5년 전에"·"5년 전부터" 의 전이 아니라 낱말의 앞머리다
_WHOLE_WORDS = "[체국문기력동자화선달망류압시략면환송담용반수]|구간|부[는가의를]"
_WHEN = re.compile(rf"\s*(마다|뒤|후|전(?!{_WHOLE_WORDS})|만에|동안|안에)")
_EDGE = re.compile(r"\s*(부터|까지)")
_WHOLE = re.compile(
    r"\s*(?:의\s*[가-힣]+\s*)?(?:가운데|중(?:에서|에|의)?[는도만]?(?![가-힣])|(?:[을를에]|에서)?\s*(?:조사|점검|살[펴핀]))"
)
_LEAD = re.compile(r"(?:약|대략|거의|최대|최소)\s*\Z")
# "두 번 하도록 정하였다" — 정한 것이지 실제로 한 것이 아니다
_RULE = re.compile(
    r"도록|추정|예상|해야|하여야|[가-힣]아야|(?<![가-힣])정[하한해했]|규정|기준|계획|예정|목표|필요|권장"
    r"|의무|요구|방침"
)


_OWN = re.compile(r"의\s+\S+")


def _split(text: str) -> list[tuple[int, int]]:
    out, at = [], 0
    for m in _CLAUSE.finditer(text):
        out.append((at, m.start()))
        at = m.end()
    return [*out, (at, len(text))]


def _next(found: Sequence[edit_measures.Measure], i: int, end: int) -> int:
    """단위가 같은 다음 수의 자리."""
    unit = found[i].unit
    return next((m.start for m in found[i + 1 :] if edit_measures.same_unit(m.unit, unit)), end)


@lru_cache(maxsize=1024)
def _numbers(sentence: str) -> tuple[_Number, ...]:
    text = " ".join(sentence.split())
    found = [m for m in number_words.measures(text) if m.start < m.end]
    spans = _split(text)
    out = []
    for i, m in enumerate(found):
        low = found[i - 1].end if i else 0
        if i and (own := _OWN.match(text, low)):  # "20개의 시편" — 앞 수의 말이다
            low = own.end()
        high = found[i + 1].start if i + 1 < len(found) else len(text)
        a, b = next(((a, b) for a, b in spans if a <= m.start < b), (0, len(text)))
        tail = _BOUND.match(text, m.end)
        lead = _LEAD.search(text, 0, m.start)
        shown = (lead[0] if lead else "") + text[m.start : m.end] + (tail[1] if tail else "")
        out.append(
            _Number(
                (m.value, m.unit),
                claims.squash(shown).replace(",", ""),
                frozenset(_heads(text[max(low, a) : m.start])),
                frozenset(_heads(text[m.end : min(high, b)])[:1]),
                frozenset(_heads(text[m.end : _next(found, i, len(text))])),
                _RULE.search(text[a:b]) is not None,
                _CHANGE.match(text, m.end) is not None,
                head(found_base[1]) if (found_base := _BASE.search(text, a, m.start)) else "",
                _WHOLE.match(text, m.end) is not None,
                when[1].replace("후", "뒤") if (when := _WHEN.match(text, m.end)) else "",
                edge[1] if (edge := _EDGE.match(text, m.end)) else "",
                text[a:b],
            )
        )
    return tuple(out)


def _owner(n: _Number, found: Sequence[_Number]) -> list[float]:
    """원문의 수마다 — 문장이 이 수에 붙인 말과 얼마나 같은가. 어느 수에나 붙은 말은 가볍게 센다."""
    often = Counter(h for t in found for h in t.before | t.after)
    near = n.before | n.after
    return [
        sum(2 / often[h] for h in n.before & t.before)
        + sum(1 / often[h] for h in near & (t.before | t.after))
        for t in found
    ]


def _elsewhere(n: _Number, found: Sequence[_Number], same: Sequence[_Number]) -> bool:
    """그 수의 뒤에 이어진 말이 원문에서는 다른 수의 뒤에 있었는가."""
    own = max(len(n.tail & t.tail) for t in same)
    other = max((len(n.tail & t.tail) for t in found if not _equal(t, n)), default=0)
    return other >= own + 2


def _equal(a: _Number, b: _Number) -> bool:
    """값과 단위가 같은가 — "7도" 와 "7℃", "14곳" 과 "14개 역", "1.2km" 와 "1,200m"."""
    return a.key[0] == b.key[0] and edit_measures.same_unit(a.key[1], b.key[1])


def _could_swap(a: _Number, b: _Number) -> bool:
    """단위가 같은 다른 수 — 단위가 다르면 바뀐 짝은 글자부터 다르다("68명"·"45%")."""
    return not _equal(a, b) and edit_measures.same_unit(a.key[1], b.key[1])


_DAYS = re.compile(r"(?<![가-힣])(하루|이틀|사흘|나흘|닷새|엿새|이레|열흘|보름)")


def _other_days(sentence: str, source: str) -> str | None:
    """날수를 다른 말로 적었는가 — "이틀을 쉬면" 을 "하루를 쉬면" 으로."""
    there = set(_DAYS.findall(source))
    return next((d for d in _DAYS.findall(sentence) if d not in there), None) if there else None


_TAIL = re.compile(
    r"(이상|이하|미만|초과|이내|안에|넘|밑돌|웃돌|지난|지났|못미|미치지못|아래|안[되된됐]|[되돼]지[않못])$"
)
_SAME_TAIL = {"초과": "넘", "웃돌": "넘", "밑돌": "미만", "이내": "이하", "안에": "이하",
              "못미": "미만", "미치지못": "미만", "아래": "미만", "지났": "지난"}  # fmt: skip


def _bounds(token: str) -> str:
    m = _TAIL.search(token)
    if m is None:
        return ""
    return "미만" if m[1][-1] in "되된됐않못" else _SAME_TAIL.get(m[1], m[1])


def _bound_differs(mine: str, theirs: set[str]) -> bool:
    """수에 붙은 조건이 원문과 다른가. "30년이 지난" 은 "30년" 이기도 "30년이 넘은" 이기도 하다."""
    if "지난" in theirs:
        theirs = {*theirs, "넘", ""}
    return not ({"넘", ""} & theirs if mine == "지난" else mine in theirs)


def _number_doubts(sentence: str, allowed: Sequence[str]) -> list[Doubt]:
    # 표는 줄 이름과 칸 이름이 멀리 있어 짝을 글로 견줄 수 없다 — 글자만 본다
    theirs = [n for s in _sentences(allowed) for n in _numbers(s)]
    plain = _numbers(plain_counts(" ".join(allowed)))
    return [
        d
        for n in _numbers(sentence)
        if any(_equal(t, n) for t in theirs) or not any(_equal(t, n) for t in plain)
        for d in _number_doubt(n, theirs)
    ]


def _number_doubt(n: _Number, theirs: Sequence[_Number]) -> list[Doubt]:
    near = [t for t in theirs if _equal(t, n) or _could_swap(t, n)]
    same = [t for t in near if _equal(t, n)]
    if not same:
        return [Doubt("number", n.token, ", ".join(dict.fromkeys(t.token for t in near)))]
    owner = _owner(n, near)
    best = max(x for x, t in zip(owner, near, strict=True) if _equal(t, n))
    to = next(t for x, t in zip(owner, near, strict=True) if _equal(t, n) and x == best)
    out = []
    whens = {t.when for t in same}
    bases = {t.base for t in same if t.base}
    edges = {t.edge for t in same if t.edge}
    claim = not _no_claim(n.clause)
    for code, wrong in (
        ("bound", _bound_differs(_bounds(n.token), {_bounds(t.token) for t in same})),
        ("bound", bool(n.edge) and bool(edges) and n.edge not in edges),
        ("when", bool(n.when) and n.when not in whens and any(whens)),
        ("rule", claim and n.ruled not in {t.ruled for t in same}),
        ("pair", any(x > best + 1e-9 for x in owner) or _elsewhere(n, near, same)),
        ("pair", n.change not in {t.change for t in same}),
        ("pair", bool(n.base) and bool(bases) and n.base not in bases),
        ("pair", claim and not n.whole and all(t.whole for t in same)),
    ):
        if wrong:
            real = "bound" if code == "when" else code
            out.append(Doubt(real, n.clause, to.clause, sure=code == "bound"))
    return out


_ONES = {"한": 1, "두": 2, "세": 3, "석": 3, "네": 4, "넉": 4, "다섯": 5, "여섯": 6, "일곱": 7,
         "여덟": 8, "아홉": 9, "열": 10}  # fmt: skip
_BARE_COUNT = re.compile(rf"(?<![가-힣])({'|'.join(_ONES)})\s+(?=[가-힣]{{1,8}})")


# "한 해에" 는 "해마다" 이기도 하다 — 그대로 둔다
_YEARS = re.compile(
    rf"(?<![가-힣])({'|'.join(w for w in _ONES if w != '한')})"
    r"\s+해(?=\s|동안|째|마다|에|를|가|뒤|[.,])"
)
_PER_ONE = re.compile(r"(?<![가-힣\d])(?:한|1)\s*(시간|분|초)(?:에|마다)\s+(?=(?:약\s*)?\d)")


# "한 해 이용객"·"연간 이용객"·"1년 동안" — 자료에도 이런 말이 있을 때만 같은 말로 본다
_A_YEAR = re.compile(
    r"(?<![가-힣\d])(?:연간|(?:한|일)\s*(?:해|년)(?:간|\s*동안)?(?=\s|에|의|[,.]|$)"
    r"|1\s*년(?:간|\s*동안))"
)
# "단추를 한 번 누르면" — 횟수가 아니라 "…하기만 하면" 이다
_WHEN_ONCE = re.compile(r"(?<![가-힣])한\s*번(?=\s+[가-힣]+(?:면|고\s*나면)(?![가-힣]))")


# "달마다 30만 원"·"한 해에 360만 원" — 바로 뒤의 수가 그 주기의 것이다
_CYCLE_NAMES = {"달마다": "매달", "주마다": "매주", "해마다": "매년", "한 해에": "1년에"}
_EACH_CYCLE = re.compile(r"(?<![가-힣])(달마다|주마다|해마다|한 해에)(?=\s+(?:약\s*|평균\s*)?\d)")


def same_counts(text: str) -> str:
    """같은 수를 달리 적은 것을 한 꼴로 — "세 해" 는 "3년", "한 시간에 30mm" 는 "시간당 30mm"."""
    return _plainly(_EACH_CYCLE.sub(lambda m: _CYCLE_NAMES[m[1]], _WHEN_ONCE.sub(" ", text)))


def _per_one(text: str) -> str:
    return _PER_ONE.sub(lambda m: f"{m[1]}당 ", text)


def _plainly(text: str) -> str:
    text = _per_one(_YEARS.sub(lambda m: f"{_ONES[m[1]]}년", text))
    return number_words.plain(text)


def aligned(sentence: str, allowed: Sequence[str]) -> tuple[str, list[str]]:
    """문장과 자료를 같은 수는 같은 꼴로 적은 글로."""
    same, plain = same_counts(sentence), [same_counts(t) for t in allowed]
    if any(map(_A_YEAR.search, plain)):
        same, plain = _A_YEAR.sub("연간", same), [_A_YEAR.sub("연간", t) for t in plain]
    return same, plain


def plain_counts(text: str) -> str:
    """단위 없이 센 수를 단위와 함께 — "두 역" 은 "2개 역", "석 달" 은 "3개월" 이다."""
    short = [
        f"{_ONES[m[1]]}개월" if text[m.end()] == "달" else f"{_ONES[m[1]]}개. {_ONES[m[1]]}곳"
        for m in _BARE_COUNT.finditer(text)
    ]
    # "열두 역"·"스무 창가"
    more = [f"{c.n}개. {c.n}곳" for c in counted_nouns.bare(text) if c.n > 10 and not c.doubtful]
    return ". ".join([*short, *more])


# ── 3. 부정 ───────────────────────────────────────────────
_NOT = re.compile(
    r"(?P<word>[가-힣A-Za-z0-9%]{1,8}?)(?:"
    r"(?P<ji>지)(?:는|도|를|만은|조차|까지|마저)?\s*(?P<not>않|못|아니|말)"
    r"|(?:[이가은는도을를]|[다라]고)?\s+(?:수\s*)?(?P<none>없|아니|아닌|어렵|어려|힘들|곤란|불가|못)"
    r"(?!이\s*[가-힣]))"
)
_LOST_NOT = re.compile(
    r"지(?:는|도|를|만은|조차|까지|마저)?\s*(?:않|못|아니|말)|없[는다었으고음어이]|어렵|어려[운워움웠울]|힘들|아니[다라며었고]|아닌"
    r"|곤란|불가"
)


_KINDS = {"않": "않", "못": "못", "아니": "않", "아닌": "않", "말": "않", "없": "없"}


def _denied(text: str) -> dict[tuple[str, str], str]:
    """(부정한 말의 앞머리, 갈래) → 적힌 글. "않다"·"못하다"·"없다"·"어렵다" 는 서로 다르다 —
    하지 않은 것과 하지 못한 것은 같은 말이 아니다."""
    out = {}
    for m in _NOT.finditer(text):
        kind = _KINDS.get(m["not"] or m["none"], "어렵")
        out[head(m["word"] + "다" if m["ji"] else m["word"])[:2], kind] = m[0]
    return out


def _denials(text: str) -> int:
    """부정의 수 — "않았다고 보기는 어렵다" 에서 뒤쪽만 빠져도 뜻이 뒤집힌다."""
    return len(_LOST_NOT.findall(text))


NEAR = 2 / 3  # 절의 말이 이만큼 같으면 원문의 그 절을 옮긴 것으로 본다


# "…인 것으로 나타났다" — 사실이 아니라 옮기는 말이다
_REPORTED = re.compile(r"\s*것(?:으로|이라고|이)\s+[가-힣]+\s*[.]?\s*$")


# "60%밖에 쓰지 못했다"·"12%에 지나지 않았다" — 부정이 아니라 "~만" 이라는 말이다
_JUST = re.compile(
    r"(밖에)\s+(?:[가-힣]+\s+){0,2}[가-힣]*(?:\s*지(?:는|도)?\s*)?(?:않|못|없)[가-힣]*|에\s*지나지\s*않[가-힣]*"
)
# 부정하는 말 없이 부정을 뜻하는 말 — "재사용을 멈춘다" 와 "재사용하지 않는다" 는 같은 말일 수 있다
_IMPLIED = re.compile(
    r"멈[추춘췄]|중단|중지|사라[지진졌]|끊[기긴겼]|잘못|부족|실패|벗어[나난났]|빠[지진졌뜨]|제외|거부|미달"
    r"|밑돌|금지|드[물문]|미흡|한계|(?<![가-힣])[미비무불]\s*[가-힣]{2}"
)
_LOOSE_END = re.compile(r"[가-힣](?:에|에서|은|는|을|를|의|와|과|로)\s*[.,]?$")
_TELLS = re.compile(r"[다고며나만]\s*[.,]?$")


def _plain_only(text: str) -> str:
    return _JUST.sub(lambda m: "만 있" if m[1] else "만 되", text)


def _negation_doubt(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """부정의 유무와 그 대상이 원문과 같은가. 같은 일을 다른 말로 부정한 것("측정하지는 않" ↔
    "재지는 않")은 다른 것이 아니다. 견준 두 절이 많이 닮지 않았으면 의심(`sure=False`)이다."""
    sentence, allowed = _plain_only(sentence), [_plain_only(t) for t in allowed]
    source = " ".join(allowed)
    there = [c for t in allowed for c in _clauses(t)]
    theirs, mine = _denied(source), _denied(sentence)
    # 절이 여럿인 문장은 원문의 여러 문장을 묶어 줄인 것일 수 있다 — 부정이 다른 절로 갈 수 있다
    alone = len(_clauses(sentence)) == 1
    maybe: Doubt | None = None
    for part in _clauses(sentence):
        near = _nearest(part, there)
        if _denials(part):
            found = _added_denial(part, near, source)
        else:
            silent = _no_claim(part) or _LOOSE_END.search(part) and not _TELLS.search(part)
            found = None if silent else _lost_denial(part, near, sentence, mine)
        if found is not None and not alone and theirs:
            found = replace(found, sure=False)
        if found is not None and found.sure:
            return found
        maybe = maybe or found
    if maybe is not None:
        return maybe
    for (word, kind), text in mine.items():  # 하지 않은 것과 하지 못한 것
        same = {k: t for (w, k), t in theirs.items() if w == word}
        if same and kind not in same:
            return Doubt("negation", text, next(iter(same.values())), sure=False)
    if not mine:  # 원문이 부정하기만 한 말을 부정 없이 썼다
        plain = {h[:2] for c in there if not _denials(c) for h in _heads(c)}
        for part in _clauses(sentence):
            has = set() if _no_claim(part) else {h[:2] for h in _heads(part)}
            for (word, _), text in theirs.items():
                if len(word) > 1 and word in has - plain:
                    return Doubt("negation", part, text, sure=False)
    return None


def _alike(part: str, near: str) -> bool:
    has = set(_heads(_REPORTED.sub("", part)))
    return len(has & set(_heads(near))) >= max(2, len(has) * NEAR)


def _says_all(part: str, near: str) -> bool:
    """원문의 그 절이 말한 것을 (부정만 빼고) 모두 말하는가."""
    want = set(_heads(_LOST_NOT.sub(" ", near)))
    return len(want) >= 3 and want <= set(_heads(part))


def _added_denial(part: str, near: Sequence[str], source: str) -> Doubt | None:
    """부정한 절 — 원문의 그 절에도 부정이 있는가."""
    if any(_denials(c) for c in near):
        if any(_denials(c) == _denials(part) for c in near):
            return None
        ends = _LOST_NOT.findall(part)[-1][:2]
        same_end = any(ends in _LOST_NOT.findall(c)[-1:] for c in near)
        sure = not same_end and any(_alike(part, c) for c in near)
        return Doubt("negation", part, near[0], sure=sure)
    sure = not _LOST_NOT.search(source) or any(_alike(part, c) for c in near)
    sure = sure and not any(_IMPLIED.search(c) for c in near)
    return Doubt("negation", part, near[0] if near else "", sure=sure)


def _lost_denial(
    part: str, near: Sequence[str], sentence: str, mine: dict[tuple[str, str], str]
) -> Doubt | None:
    """부정이 없는 절 — 원문의 그 절에 있던 부정이 빠졌는가. "조사한 결과," 처럼 절이 달리 나뉘어
    부정이 문장의 다른 절에 있으면 빠진 것이 아니다."""
    for c in near:
        if not _denials(c) or not (_alike(part, c) or _says_all(part, c)):
            continue
        if not mine and not _denials(sentence):
            return Doubt("negation", part, c, sure=not _IMPLIED.search(part))
        if _denials(sentence) < _denials(c) or not {w for w, _ in mine} & {
            w for w, _ in _denied(c)
        }:
            return Doubt("negation", part, c, sure=False)
    return None


# ── 4. 견줌 ───────────────────────────────────────────────
_THAN = re.compile(
    r"([A-Za-z0-9가-힣]{1,20})(?:보다|에\s*비(?:해서?|하여|하면)|\s*대비로?)(?:는|도|야)?(?![가-힣])"
)
_MORE = re.compile(r"(?<![가-힣])(?:가장|덜|제일)(?![가-힣])")
_TOPIC = re.compile(r"([A-Za-z0-9가-힣]{1,20}?)(?:은|는|이|가|의)(?=\s)")


_PARTICLE = re.compile(r"(?:[을를은는이가도면고니]|에서?|으?로)$")


def _compares(text: str) -> list[tuple[frozenset[str], frozenset[str], str]]:
    """(견준 쪽의 말, 그 앞뒤에서 말하는 주체들, 문장)."""
    out = []
    for s in _SENTENCE.split(text):
        for m in _THAN.finditer(s):
            topics = {head(t[1]) for t in _TOPIC.finditer(s) if t.start() != m.start()}
            words = s[: m.start()].split()
            if m[1][0].isdigit() and words:  # "유인 역의 21초보다" — 견준 것은 수의 임자다
                other = " ".join(words[-2:])
            else:
                other = " ".join([*(w for w in words[-1:] if not _PARTICLE.search(w)), m[1]])
            out.append((_side(other), frozenset(topics), s))
    return out


def _compare_doubt(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    source = " ".join(allowed)
    mine, theirs = _compares(sentence), _compares(source)
    if not mine and (m := _MORE.search(sentence)) and not _MORE.search(source):
        return Doubt("compare", sentence[m.start() :], "")
    for side, topics, _ in mine:
        if not theirs:
            break
        exact = [(t, s) for o, t, s in theirs if o <= side or side <= o]
        if not exact or (topics and not any(topics & t for t, _ in exact)):
            return Doubt("compare", sentence, (exact or [theirs[0][1:]])[0][1])
    return None


def _most_doubt(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """ "가장 많다" 를 원문이 다른 것에 붙인 말로 적었는가."""
    there = [c for t in allowed for c in _clauses(t)]
    most = [(set(_heads(c)), c) for c in there if "가장" in c]
    known = {h for c in there for h in _heads(c)}
    for part in _clauses(sentence):
        if "가장" in part and most and all((set(_heads(part)) & known) - m for m, _ in most):
            return Doubt("compare", part, most[0][1])
    return None


def _side(other: str) -> frozenset[str]:
    """ "기존 방식" 과 "새 방식" 을 가르는 말."""
    return frozenset(claims.stem(w)[:2] for w in other.split() if not w[0].isdigit())


# 커짐·작아짐처럼 방향이 있는 풀이말 — 한 줄이 (한쪽, 반대쪽)
_WAYS = tuple(
    (re.compile(rf"(?<![가-힣])(?:{a})"), re.compile(rf"(?<![가-힣])(?:{b})"))
    for a, b in (
        (r"높", r"낮|저조|저하"),
        (r"늘[어었리린렸]|증가|많[아았은다고]", r"줄[어었이인였]|감소|적[어었은다고]|저감|절감"),
        (r"크[다고며지]|컸|큰\s|커[서지]", r"작[아았은다고]"),
        (r"길[어었다고]|긴\s", r"짧"),
        (r"좋[아았은다고]|개선|향상|호전|우수", r"나쁘|나빠|나빴|악화|저하|미흡"),
        (r"올[라랐]|오르|상승", r"떨어[지졌진]|내[려렸]|하락|감소|낮아"),
        (r"빠르|빨라|빨랐", r"느리|느려|느렸|늦"),
        (r"강[하한해했]", r"약[하한해했]"),
        (r"유리|편하|편리|쉽|쉬[운웠]", r"불리|불편|어렵|어려[운웠]"),
        (r"가능", r"불가"),
        (r"충분", r"부족|모자라"),
        (r"유의하(?!지)|유의미", r"유의하지\s*않|무의미"),
        (r"안전", r"위험"),
        (r"성공|달성", r"실패|미달"),
        (r"찬성|동의", r"반대"),
        (r"넘[어었는은지]|초과", r"못\s*미[치쳤]|밑돌|미달"),
    )
)


def _turned(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """원문이 한쪽으로만 말한 것을 다른 쪽으로 말하는가."""
    source = " ".join(allowed)
    there = [c for t in allowed for c in _clauses(t)]
    for part in _clauses(sentence):
        for a, b in _WAYS:
            for here, other in ((a, b), (b, a)):
                if here.search(part) and not other.search(part) and not here.search(source):
                    if near := next((c for c in there if other.search(c)), None):
                        return Doubt("reversed", part, near)
    return None


# 셈한 비율이 무엇의 비율인지 말해 주지 않는 풀이말
_IDLE = frozenset(
    head(w)
    for w in "이다 있다 없다 되다 하다 답하였다 답했다 응답하였다 느꼈다 나타났다 말하였다 밝혔다"
    " 해당한다 해당하였다 차지한다 차지하였다 달한다 달하였다 이른다 이르렀다 전체 정도 수준 비율"
    " 감소하였다 증가하였다 줄었다 늘었다 낮아졌다 높아졌다 셈이다 뒤".split()
)


def same_target(sentence: str, shown: str, bases: Sequence[str], allowed: Sequence[str]) -> str:
    """셈한 비율·배수가 바탕의 수와 같은 것을 말하는가 — yes·unsure·no. "35%가 소음을 호소" 로
    "3분의 1 이상이 다쳤다" 를 셈할 수는 있어도 같은 것의 비율이 아니다. 수 뒤의 말(없으면 앞의
    말)로 가린다."""
    part = next((c for c in _clauses(sentence) if shown in c), sentence)
    before, _, after = part.partition(shown)
    lines = [ss for t in allowed for ss in [_SENTENCE.split(t)]]
    source = {
        h
        for ss in lines
        for i, s in enumerate(ss)
        if any(b in s for b in bases)
        for h in _heads(" ".join(ss[max(0, i - 1) : i + 1]))  # "이 중"·"이에" 는 앞 문장을 받는다
    }
    after = re.sub(r"\A[가-힣]+", " ", after)  # "61%였다"·"절반 미만이었다" 의 끝
    told = [h for h in _heads(after) if h not in _IDLE]
    if told:
        hits = [h in source for h in told]
        return "no" if not any(hits) else "yes" if hits[-1] else "unsure"
    topic = [h for h in _heads(before) if h not in _IDLE]
    if not any(h in source for h in topic):  # "이는 전체의 15%이다" — 대상이 앞 절에 있다
        rest = [h for h in _heads(sentence.split(part)[0]) if h not in _IDLE]
        return "unsure" if any(h in source for h in rest) else "no"
    hits = [h in source for h in topic]
    return "yes" if sum(hits) * 2 >= len(hits) else "unsure"


# ── 5. 범위·정한 것·새 말 ───────────────────────────────────
_SCOPE = re.compile(
    r"(?<![가-힣])(?:모두|전부|모든|항상|언제나|전체|전적으로|완전히|오직|유일|거의|대부분|대다수|크게|매우"
    r"|뚜렷|현저|대폭|상당히|훨씬|급격|그대로|반드시|전혀|결코|전\s(?=[가-힣]{2}))"
)
_EVEN = re.compile(r"([가-힣A-Za-z0-9]{1,12}?)(?:에도|에서도|까지도|조차|마저)(?=[\s.,도는은의가])")
_ONLY = re.compile(r"([가-힣A-Za-z0-9]{2,12}?)(?:에서만|에만|만으로|뿐)(?=[\s.,이은는도의])")
_THUS = re.compile(r"때문|(?:으로|로)\s*인해|덕분|탓|영향으로|결과로")
_LINKING = re.compile(
    r"\A(?:다만|그러나|하지만|반면|이는|이를|이로|이에|이러한|이와|그\s|그런데|따라서|그래서|특히|또한"
    r"|한편|즉|나아가|그\s*결과)"
)


_HIGH = r"최(?:고|대|댓)|가장\s*(?:높|크|큰|많|길|긴|빠|빨)"
_LOW = r"최(?:저|소|솟)|가장\s*(?:낮|작|적|짧|느)"
_EXTREME = re.compile(rf"(?P<high>{_HIGH})|(?P<low>{_LOW})")
# 문장에서는 값을 가리키는 말만 — "가장 많다" 는 `_most_doubt` 가 본다
_TOLD = re.compile(r"(?P<high>최(?:고|대|댓))|(?P<low>최(?:저|소|솟))")
_TOLD_WORD = re.compile(r"최[가-힣]{2,}|최[가-힣]\s+[가-힣]+")  # "최댓값과"·"최대 하중"
_LEAST = re.compile(r"최[소대][화한]")  # "최소화하였다" 는 값을 말하는 것이 아니다
_LIMIT = {
    "high": re.compile(r"까지|이하|이내|한도|상한|넘지"),
    "low": re.compile(r"이상|적어도|하한|부터"),
}
_TOP = re.compile(r"최[고대](?!\s*(?:규모|수준|급|의\s))")
_MEASURED = re.compile(r"최[고대](?=\s*(?:[값치]|(?:약\s*)?\d))")


def without_extremes(text: str, allowed: Sequence[str]) -> str:
    """ "최고값"·"최대 78dB" 의 "최고"·"최대" 를 뺀 글 — 잰 값을 말하는 것이지 자랑이 아니다. 원문의
    말과 같은지는 `_extreme_doubt` 가 본다."""
    there = {(key, kind) for t in allowed for key, kind, _ in _extremes(t)}
    for key, kind, part in _extremes(text, _TOLD):
        if (key, kind) in there:  # 원문도 그 수를 가장 큰 값이라고 한다
            text = text.replace(part, _TOP.sub(" ", part))
    return _MEASURED.sub(" ", text)


def _extremes(text: str, pattern: re.Pattern[str] = _EXTREME) -> list[tuple[tuple, str, str]]:
    """수마다 거기에 붙은 가장 큰·작은 — (값과 단위, high·low, 절)."""
    out = []
    for part in _clauses(text):
        found = [m for m in number_words.measures(part) if m.start < m.end]
        for hit in pattern.finditer(part):
            after = next((m for m in found if m.start >= hit.end()), None)
            if (m := after or (found[-1] if found else None)) is not None:
                out.append(((m.value, m.unit), str(hit.lastgroup), part))
    return out


def _extreme_doubt(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """가장 크거나 작다는 말을 원문도 하는가 — 견줄 값이 없거나 못 찾아도 원문에서 그 말을 찾지
    못하면 알린다("누수 건수는 최고값을 기록하였다"). 버릴 자랑일 수 있는 문장을 살린 것이다."""
    theirs = [x for t in allowed for x in _extremes(t)]
    there = [c for t in allowed for c in _clauses(t)]
    tight = claims.squash(" ".join(allowed))
    for part in _clauses(sentence):
        keys = _extremes(part, _TOLD)
        for hit in _TOLD.finditer(part):
            kind = str(hit.lastgroup)
            key = next((k for k, way, _ in keys if way == kind), None)
            if len({way for _, way, _ in keys}) > 1:  # "최댓값과 최솟값의 차이는 17dB"
                key = None
            word = _TOLD_WORD.match(part, hit.start())
            valued = key is not None and any(way == kind for _, way, _ in theirs)
            if word and not valued and claims.squash(claims.stem(word[0])) in tight:
                continue  # "최대 하중"·"최솟값" — 원문의 말 그대로다
            if key is None and _LEAST.match(part, hit.start()):
                continue
            if any(way == kind and (k == key if key else _about(part, c)) for k, way, c in theirs):
                continue
            if key is None and any(_way(c) == kind and _about(part, c) for c in there):
                continue
            near = [
                c for c in there if any((m.value, m.unit) == key for m in number_words.measures(c))
            ]
            if not any(_LIMIT[kind].search(c) for c in near):
                return Doubt("extreme", part, (near or _nearest(part, there) or [""])[0])
    return None


def _way(clause: str) -> str:
    found = _EXTREME.search(clause)
    return str(found.lastgroup) if found else ""


def _about(part: str, clause: str) -> bool:
    """두 절이 같은 것을 말하는가."""
    return bool(set(_heads(part)) & set(_heads(_EXTREME.sub(" ", clause))))


_CYCLE = {
    "day": re.compile(r"(?<![가-힣])(?:하루(?!\s*(?:종일|만|이틀))|일일|매일)"),
    "week": re.compile(r"(?<![가-힣])(?:일주일|매주|주간\s)"),
    "month": re.compile(r"(?<![가-힣])(?:한\s*달|매월|매달|월간\s)"),
    "year": re.compile(r"(?<![가-힣])(?:연간|한\s*해|매년|해마다|1\s*년)"),
}


def _cycle_doubt(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """ "연간 이용객" 을 "하루 이용객" 으로 — 수에서 떨어진 주기의 말."""
    source = " ".join(allowed)
    there = {k for k, p in _CYCLE.items() if p.search(source)}
    for name, pattern in _CYCLE.items():
        if there and name not in there and (m := pattern.search(sentence)):
            every = (c for t in allowed for c in _clauses(t))
            near = next((c for c in every if any(_CYCLE[k].search(c) for k in there)), "")
            return Doubt("cycle", _clause_at(sentence, m[0]), near)
    return None


def _scope_doubt(sentence: str, source: str) -> Doubt | None:
    tight = claims.squash(source)
    for m in _SCOPE.finditer(sentence):
        if claims.squash(m[0]) not in tight:
            return Doubt("scope", _clause_at(sentence, m[0]))
    for pattern in (_EVEN, _ONLY):
        for m in pattern.finditer(sentence):
            if claims.squash(m[0]) in tight:
                continue
            clause = _clause_at(sentence, m[0])
            if pattern is _EVEN and _denials(clause) and m[1] in tight and _denials(source):
                continue  # "바꾼 뒤에도 … 줄지 않았다" — 원문도 않았다고 한 것
            return Doubt("scope", clause)
    if (m := _THUS.search(sentence)) and not re.search(
        r"때문|인해|덕분|탓|영향|까닭|원인|이유|따라|결과", source
    ):
        return Doubt("scope", _clause_at(sentence, m[0]))
    return None


def _clause_at(sentence: str, words: str) -> str:
    return next((c for c in _clauses(sentence) if words in c), sentence)


_DONE = re.compile(r"[았었였했됐]다|[았었였했됐]으[나며]|[았었였했됐]고")


def _rule_doubt(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """정해 둔 것(…하도록 정하였다)을 실제로 한 일로 적었는가."""
    there = [c for t in allowed for c in _clauses(t)]
    for part in _clauses(sentence):
        if _RULE.search(part) or not _DONE.search(part) or _denials(part):
            continue
        near = _nearest(part, there)
        if near and all(_RULE.search(c) for c in near):
            return Doubt("rule", part, near[0])
    return None


_ONGOING = re.compile(r"([가-힣]{1,8})(?<!정하)고\s*있")


def _tense_doubt(sentence: str, allowed: Sequence[str], source: str) -> Doubt | None:
    now = {head(m[1]) for m in _ONGOING.finditer(source)}
    for m in _ONGOING.finditer(sentence):
        if head(m[1]) not in now:
            return Doubt("tense", _clause_at(sentence, m[0]), "")
    if not edit_tense.PLAN.search(source) and not _FIRM.search(source):
        return None
    for part in _clauses(sentence):  # 하기로 한 것을 한 것으로
        if _DONE.search(part) and not _FIRM.search(part) and not _denials(part):
            near = _nearest(part, [c for t in allowed for c in _clauses(t)])
            if near and all(_FIRM.search(c) and _alike(part, c) for c in near):
                return Doubt("tense", part, near[0])
    if edit_tense.achieved(sentence, source) or edit_tense.unclear(sentence, source):
        there = [c for t in allowed for c in _clauses(t)]
        for part in _clauses(sentence):
            for c in _nearest(part, there):
                if edit_tense.PLAN.search(c):
                    return Doubt("tense", part, c)
    return None


_ADVICE = re.compile(r"야\s*(?:한다|하며|할)|필요(?!\s*없)|바람직|방안을")
_ADVISED = re.compile(
    r"야\s*(?:한다|하며|할\s*것)|필요(?:가\s*있|하다|하며|할\s*것)|바람직|하는\s*(?:것|편)이\s*좋"
)
_SETTLED = re.compile(r"도록|규정|의무|해야|하여야|(?<![가-힣])정[하한해했](?!지\s*[않못])")
# "…을 비교하였다" — 자료의 사실이 아니라 이 보고서가 한 일을 말하는 끝
_ABOUT_WORK = re.compile(
    r"(?:검토|조사|측정|비교|정리|평가|분석|기록)(?:하여\s*[가-힣]+)?(?:하였다|했다|한다)[.]?\s*$"
    r"|살펴\s*(?:보았|본)다[.]?\s*$|다룬다[.]?\s*$"
)


def _no_claim(part: str) -> bool:
    """사실을 말하는 절이 아니다 — 하자는 말이거나 이 보고서가 한 일."""
    return _ADVICE.search(part) is not None or _ABOUT_WORK.search(part) is not None


def share(sentence: str, allowed: Sequence[str]) -> float:
    """내용 낱말 가운데 원문에 있는 것의 비율."""
    known = edit_words.pairs(claims.squash(" ".join(allowed)))
    found = edit_words.words(sentence)
    found = [w for w in found if w[:2] not in edit_words.COMMON]
    if not found:
        return 1.0
    return sum(bool(edit_words.pairs(w[:2]) & known) for w in found) / len(found)


def doubts(sentence: str, allowed: Sequence[str]) -> list[Doubt]:
    """사람이 원문과 견주어 볼 까닭 — 없으면 빈 목록."""
    found = _doubts(sentence, allowed)
    same, plain = aligned(sentence, allowed)
    if same == sentence and plain == list(allowed):
        return found
    # 같은 수를 달리 적었을 뿐이면 표시가 사라진다. 보일 글은 되도록 적힌 그대로 둔다
    left, known = _doubts(same, plain), {d.code: d for d in found}
    return [known.get(d.code, d) for d in left]


def _clock_doubt(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """오전과 오후를 바꾸어 적었는가 — 수만 보면 같다."""
    mine = number_words.clocks(sentence)[0]
    if not mine:
        return None
    named, bare = number_words.clocks(" ".join(allowed))
    for hour in mine - named - bare:
        if (hour + 12) % 24 in named:
            near = (_nearest(sentence, _sentences(allowed)) or [""])[0]
            return Doubt("number", sentence, near)
    return None


# 정해진 앞일 — "할 계획이다"·"하기로 하였다"
_FIRM = re.compile(
    r"[가-힣]\s*(?:계획|예정|방침)(?:이다|입니다|이며|이고|임)|기로\s*(?:하였|했|한다|결정|정하)|기로\s*한\s"
    r"|(?:할|될)\s*것이다"
)
_URGED = re.compile(
    r"야\s*(?:한다|하며|하고|할|합니다)|필요|바람직|(?:것|편)이\s*(?:좋|낫|알맞)|권[하고장한]|제안|제언"
)


def _plan_doubt(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """권하거나 제안한 것("…하는 것이 좋다"·"…을 세운다")을 정해진 계획으로 적었는가. 원문이 뚜렷이
    권하는 말이면 확실하고, 사실처럼 적은 말이면 의심이다."""
    there = [c for t in allowed for c in _clauses(t)]
    for part in _clauses(sentence):
        if not _FIRM.search(part):
            continue
        near = _nearest(part, there)
        if not near or any(_FIRM.search(c) or edit_tense.PLAN.search(c) for c in near):
            continue
        return Doubt("plan", part, near[0], sure=all(_URGED.search(c) for c in near))
    return None


def against_origin(sentence: str, origin: Sequence[str]) -> list[Doubt]:
    """본문을 줄인 문장을 본문이 바탕으로 삼은 원문과도 — 수의 경계·부정·한정만(원문의 다른
    말까지 견주면 줄인 문장마다 걸린다). 본문이 원문과 달라진 것을 요약문이 이어받을 때 잡는다."""
    same, plain = aligned(sentence, origin)
    found = [d for d in _number_doubts(same, plain) if d.code == "bound"]
    if (denied := _negation_doubt(same, plain)) is not None:
        found.append(denied)
    if (scope := _scope_doubt(same, " ".join(plain))) is not None:
        found.append(scope)
    return settled(found)


def carried(sentence: str, text: str, marks: Sequence[tuple[str, str]]) -> list[Doubt]:
    """본문에서 표시가 붙은 문장을 줄인 것이면 그 표시를 **모두** 잇는다 — 갈래를 고르지 않는다.
    어느 문장을 줄였는지 가릴 수 없으면 잇는다. 견주지 못한 문단의 표시는 어느 문장이든 잇는다."""
    out: list[Doubt] = []
    if any(UNCOMPARED in why for _, why in marks):
        out.append(Doubt("uncompared"))
    for marked, why in marks:
        near = share(sentence, [marked])
        others = [s for s in _SENTENCE.split(text) if s != marked]
        closest = near >= max((share(sentence, [s]) for s in others), default=0)
        # 두 문장을 이어 줄였으면 표시 붙은 문장에서만 온 낱말이 있다
        if closest or share(sentence, [marked, *others]) > share(sentence, others):
            label = why.removeprefix(LOOK).replace(UNCOMPARED, "").strip()
            if label and all(d.label != label for d in out):
                out.append(Doubt(f"carried{len(out)}", label=label))
    return out


_FIGURE = re.compile(r"\d.*?(?=(?:간|동안)?\Z)", re.S)


def _written(m: edit_measures.Measure) -> str:
    """숫자부터 단위까지 적힌 그대로("1년간"·"1년 동안" 은 "1년"). 쉼표와 빈칸만 다른 것은 같은
    글자로 본다."""
    found = _FIGURE.search(claims.squash(m.shown).replace(",", ""))
    return found[0] if found else ""


def rewritten(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """값은 같지만 숫자나 단위를 원문과 다른 글자로 적었는가 — "2리터" 를 "2,000mL" 로. 어느 한쪽이
    말로 적은 수("두 건")면 여기서 보지 않는다."""
    there = [m for t in allowed for m in number_words.measures(_per_one(t))]
    for m in number_words.measures(_per_one(sentence)):
        if not (mine := _written(m)):
            continue
        same = [k for k in there if k.value == m.value and edit_measures.same_unit(k.unit, m.unit)]
        shapes = {_written(k) for k in same}
        if shapes and "" not in shapes and mine not in shapes:
            return Doubt("written", m.shown, same[0].shown)
    return None


def reworded(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """잦기("매주 두 차례" ↔ "한 주에 두 번")나 세는 말("세 항목" ↔ "세 가지 항목")을 바꾸어
    적었는가. 말만 숫자로 옮겨도 원문에 있는 수("두 건" ↔ "2건")는 아니다."""
    said, plain = _plainly(sentence), [_plainly(t) for t in allowed]
    odd = next((d for d in _doubts(said, plain) if d.code == "number"), None)
    if odd is not None:
        return replace(odd, code="written")
    there = _numbers(" ".join(plain) + ". " + plain_counts(" ".join(plain)))
    known = {n.key for n in there}
    for n in _numbers(said):
        same = [t for t in there if _equal(t, n)]
        if same and n.key not in known:
            return Doubt("written", n.token, same[0].token)
    return None


THIN = 3  # 이보다 낱말이 많은 문장은 낱말이 겹치는 비율로 본다


def thin(sentence: str, allowed: Sequence[str]) -> bool:
    """낱말 몇 개뿐인 문장("이용객이 만족하였다.")인데 그 말들이 원문의 한 문장에 함께 있지 않은가 —
    따로따로는 어디에나 있어서 겹치는 비율로는 알 수 없다."""
    mine = set(_heads(sentence))
    if len(mine) > THIN or number_words.measures(sentence):
        return False
    return not any(mine <= set(_heads(s)) for s in _sentences(allowed))


def _doubts(sentence: str, allowed: Sequence[str]) -> list[Doubt]:
    source = " ".join(t for t in allowed if t)
    there = [c for t in allowed for c in _clauses(t)]
    near = (_nearest(sentence, there) or [""])[0]
    out: list[Doubt | None] = list(_number_doubts(sentence, allowed))
    codes = {d.code for d in out if d}
    if "number" not in codes:
        out += [Doubt("number", raw, near) for _, raw in _odd_numbers(sentence, allowed)]
    if all(d is None or d.code != "number" for d in out):
        if (odd := counted_nouns.odd(sentence, allowed)) is not None:
            out.append(Doubt(*odd))
    if edit_measures.flipped_bounds(sentence, source):
        out.append(Doubt("bound", sentence, near))
    out.append(_negation_doubt(sentence, allowed))
    out.append(_turned(sentence, allowed))
    if edit_meaning.flipped(sentence, source):
        out.append(Doubt("reversed", sentence, near))
    out.append(_compare_doubt(sentence, allowed) or _most_doubt(sentence, allowed))
    out.append(_scope_doubt(sentence, source))
    out.append(_extreme_doubt(sentence, allowed))
    out.append(_cycle_doubt(sentence, allowed))
    out.append(_rule_doubt(sentence, allowed))
    out.append(_plan_doubt(sentence, allowed))
    out.append(_clock_doubt(sentence, allowed))
    if made_up_result(sentence, allowed):
        out.append(Doubt("result", sentence, near))
    if not _no_claim(sentence):
        out.append(_tense_doubt(sentence, allowed, source))
    if (m := _ADVISED.search(sentence)) and not _ADVISED.search(source):
        if not _SETTLED.search(source):  # 정해 둔 것을 "해야 한다" 로 옮긴 것은 제안이 아니다
            out.append(Doubt("advice", _clause_at(sentence, m[0])))
    return settled(d for d in out if d is not None)


def settled(found: Iterable[Doubt]) -> list[Doubt]:
    """갈래마다 하나 — 확실한 것이 앞에 온다."""
    first: dict[str, Doubt] = {}
    every = [replace(d, sure=d.sure and d.code not in UNSURE) for d in found]
    for d in sorted(every, key=lambda d: not d.sure):
        first.setdefault(d.code, d)
    return list(first.values())


def mixed(sentence: str, by_source: Mapping[str, Sequence[str]]) -> Doubt | None:
    """두 자료를 함께 든 문장에서, 한 자료에만 있는 말과 다른 자료에만 있는 말이 한 절에 모였는가.
    두 자료를 나란히 옳게 적은 문장에도 걸린다 — 견주는 AI 에 꼭 물을 자리를 고르는 것이다."""
    if len(by_source) < 2:
        return None
    said = {
        k: {h for t in texts for h in _heads(t)}
        | {n.key for t in texts for s in _sentences([t]) for n in _numbers(s)}
        for k, texts in by_source.items()
    }
    for part in _clauses(sentence):
        mine = {*_heads(part), *(n.key for n in _numbers(part))}
        alone = [
            k for k, has in said.items()
            if mine & has - set().union(*(o for j, o in said.items() if j != k))
        ]  # fmt: skip
        if len(alone) > 1:
            return Doubt("mixed", part, sure=False)
    return None


def _odd_numbers(sentence: str, allowed: Sequence[str]) -> list[tuple[str, str]]:
    found = edit_measures.wrong(sentence, [*allowed, plain_counts(" ".join(allowed))])
    if (day := _other_days(sentence, " ".join(allowed))) is not None:
        found.append(("days", day))
    return found[:1]


# 이루었다는 말 — 자료에 없으면 표시한다. 버리지는 않는다: 자료가 이미 한 일을 다른 말로 옮긴
# 문장이 대부분이다
_WON = ("완료", "성공", "달성", "획득", "입증", "상용화")
_DID = re.compile(
    r"(설치|구축|개발|도입|제작|적용|시행|운영|확인|확보|개선|교체|완공|준공|보급)(?:을|를|이|가)?\s*"
    r"(?:하였|했|되었|됐|완료|함(?![가-힣])|됨(?![가-힣]))"
)


def made_up_result(sentence: str, allowed: Sequence[str]) -> bool:
    """자료가 앞으로 할 일로 적었거나 적지 않은 것을 이미 이룬 일로 적었는가."""
    source = " ".join(allowed)
    tight = claims.squash(source)
    if any(w in claims.squash(sentence) and w not in tight for w in _WON):
        return True
    there = [c for t in allowed for c in _clauses(t)]
    for part in _clauses(sentence):
        for m in _DID.finditer(part):
            if _LOST_NOT.search(part[m.end() - 1 :]):
                continue
            done = [c for c in there if m[1] in claims.squash(c)]
            planned = [c for c in done if edit_tense.PLAN.search(c) or _LOST_NOT.search(c)]
            if done and len(planned) == len(done):
                return True
    return False


_POINTS_BACK = re.compile(
    r"(?<![가-힣])(?:이러한|이런|그러한|그런|이는|이를|이에|이로|이보다|이와\s*(?:같|함께|달리)"
    r"|앞선|앞의|위의|전자|후자"
    r"|(?:이|그)\s+(?:결과|경향|값|차이|방법|방식|조사|까닭|때문|가운데|중))"
)
_WHOSE = re.compile(
    r"(?<![가-힣])(?:한|다른|또\s*다른|어느|어떤)\s+(?:조사|연구|자료|용역|보고서|시험|점검)"
    r"(?:에서|는|은|의|가|에\s*따르면)"
)


_CAUSE = re.compile(
    r"때문|영향(?:을|으로|이)|탓|말미암|인하여|인한|인해|덕분|원인|까닭|에\s*따(?:른|라)\s+(?!정한|나눈)"
    r"|비롯(?:된|되|한)|야기|초래|유발"
)


def blames(sentence: str, allowed: Iterable[str]) -> bool:
    """원인이라고 했는데 원문에는 원인을 말하는 말이 없다 — 함께 나타난 것일 뿐일 수 있다. 옳은
    문장에도 흔해 표시하지 않고, 견주는 AI 에 꼭 물을 자리로만 쓴다."""
    return bool(_CAUSE.search(sentence)) and not any(map(_CAUSE.search, allowed))


def dangling(sentence: str) -> bool:
    """받는 말이 그 문장 안에서 풀리지 않는가 — 앞에 받을 만한 말이 두 낱말 이상 없으면."""
    m = _POINTS_BACK.search(sentence)
    return m is not None and len(_heads(sentence[: m.start()])) < 2


def whose(sentence: str, allowed: Sequence[str]) -> Doubt | None:
    """ "한 조사에서는 … 다른 조사에서는 …" — 자료가 그렇게 적지 않았으면 어느 것인지 알 수 없다."""
    source = claims.squash(" ".join(allowed))
    for m in _WHOSE.finditer(sentence):
        if claims.squash(m[0]) not in source:
            return Doubt("whose", _clause_at(sentence, m[0]))
    return None


def linking(sentence: str) -> bool:
    """앞 문장을 받는 말로 시작하는가 — 앞 문장이 빠지면 무엇을 받는지 달라진다."""
    return _LINKING.match(sentence) is not None
