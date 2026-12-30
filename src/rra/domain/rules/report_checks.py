"""연구보고서 문장을 원문과 견주기 (ADR 0137) — 순수 함수.

`report_writing.sentence_problem` 은 자료에 **없는 것**(수·이름·출처·결과)을 적은 문장을 버린다.
여기는 자료에 **있는 것을 다르게** 적었을지 모르는 문장을 찾는다 — 버리지 않고 "원문과 견주어
보십시오" 로 표시해 사람이 정한다. 규칙으로 뜻을 다 알 수는 없으므로 확인하지 못한 것도 표시한다.

- 수는 단위·조건(이상·이하)까지 글자 그대로 견주고, 그 수가 말하는 대상이 원문과 같은지 본다.
- 부정하는 말(않다·없다·어렵다·아니다)은 부정한 말까지 글자 그대로 견준다. 원문의 같은 자리에 있던
  부정이 빠진 것도 찾는다.
- 견줌(보다·비해)의 두 대상, 범위(모두·에도·만), 정한 것과 실제, 계획과 실적, 원문에 없던 말을 본다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

from rra.domain.rules import edit_meaning, edit_measures, edit_tense, edit_words
from rra.domain.rules import invented_claims as claims

LOOK = "원문과 견주어 보십시오."
DOUBTS: dict[str, str] = {
    "number": "수나 단위를 원문과 다르게 적었습니다.",
    "pair": "수와 그 대상의 짝이 원문과 다를 수 있습니다.",
    "bound": "수에 붙은 조건(이상·이하 등)이 원문과 다릅니다.",
    "negation": "부정하는 말(않다·없다·어렵다)이 원문과 다릅니다.",
    "reversed": "원문과 반대로 읽힐 수 있습니다.",
    "compare": "무엇을 무엇과 견주었는지 원문과 다를 수 있습니다.",
    "scope": "범위를 말하는 말(모두·에도·만 등)이 원문에 없습니다.",
    "rule": "정한 것과 실제로 한 것이 원문과 다를 수 있습니다.",
    "tense": "이미 한 일인지 앞으로 할 일인지 원문과 다를 수 있습니다.",
    "new_word": "원문에 없는 말이 있습니다.",
    "far": "원문의 말과 많이 다릅니다.",
    "mixed": "서로 다른 자리의 내용을 한 문장으로 이었습니다.",
    "subject": "무엇에 대한 말인지 원문과 다를 수 있습니다.",
    "said": "원문에 없는 풀이말로 맺었습니다.",
    "orphan": "바로 앞 문장이 빠져 무엇을 말하는지 달라졌을 수 있습니다.",
    "unsure_number": "자료마다 숫자가 다를 수 있는 항목입니다.",
    "hidden_number": "자료마다 숫자가 다른데 목록에 다 보이지 못한 항목입니다.",
}
MAX_REASONS = 2


def reason(codes: Sequence[str]) -> str:
    """화면에 보일 까닭 — "원문과 견주어 보십시오. …"."""
    return " ".join([LOOK, *(DOUBTS[c] for c in dict.fromkeys(codes))][: MAX_REASONS + 1])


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
def _head(token: str) -> str:
    """활용·조사를 뗀 견줌 말. "A구간"·"B구간" 은 다른 말이다."""
    if re.match(r"[A-Za-z0-9]", token):
        return claims.stem(token).lower()
    return edit_words.head(claims.stem(token))


def _heads(text: str) -> list[str]:
    return [
        _head(t)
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
    clause: str


_BOUND = re.compile(
    r"\s*(?:인\s*)?(이상|이하|미만|초과|이내|까지|내외|안팎|[을를]?\s*(?:넘|밑돌|웃돌))"
)
_CHANGE = re.compile(
    r"\s*(?:더\s*)?(?:높|낮|늘[어었리렸]|줄[어었이인였]|많[았은다이]|적[었은다게]|작[았은다]"
    r"|크[다고며게]|컸|증가|감소|절감|저감|상승|하락|길[었고다]|짧|빨라|빨랐|빠르|느리)"
)
_BASE = re.compile(
    r"([A-Za-z0-9가-힣]{2,20}?)(?:의|\s*가운데|\s*중)\s*(?:약|평균|모두|전체|각각)?\s*\Z"
)
_WHEN = re.compile(r"\s*(마다|뒤|후|전(?![가-힣])|만에|동안|안에)")
_WHOLE = re.compile(r"\s*(?:가운데|중(?![가-힣]))")
_LEAD = re.compile(r"(?:약|대략|거의|최대|최소)\s*\Z")
# "두 번 하도록 정하였다" — 정한 것이지 실제로 한 것이 아니다
_RULE = re.compile(
    r"도록|추정|예상|해야|하여야|[가-힣]아야|정[하한해했]|정하여|규정|기준|계획|예정|목표|필요|권장"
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
    found = [m for m in edit_measures.measures(text) if m.start < m.end]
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
                _head(found_base[1]) if (found_base := _BASE.search(text, a, m.start)) else "",
                _WHOLE.match(text, m.end) is not None,
                when[1].replace("후", "뒤") if (when := _WHEN.match(text, m.end)) else "",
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
    other = max((len(n.tail & t.tail) for t in found if t.key != n.key), default=0)
    return other >= own + 2


def _could_swap(a: _Number, b: _Number) -> bool:
    """단위가 같은 다른 수 — 단위가 다르면 바뀐 짝은 글자부터 다르다("68명"·"45%")."""
    return a.key != b.key and edit_measures.same_unit(a.key[1], b.key[1])


_DAYS = re.compile(r"(?<![가-힣])(하루|이틀|사흘|나흘|닷새|엿새|이레|열흘|보름)")


def _other_days(sentence: str, source: str) -> bool:
    """날수를 다른 말로 적었는가 — "이틀을 쉬면" 을 "하루를 쉬면" 으로."""
    there = set(_DAYS.findall(source))
    return bool(there) and bool(set(_DAYS.findall(sentence)) - there)


def _number_doubts(sentence: str, allowed: Sequence[str]) -> list[str]:
    mine = _numbers(sentence)
    if not mine:
        return []
    theirs = [n for s in _sentences(allowed) for n in _numbers(s)]
    # 표는 줄 이름과 칸 이름이 멀리 있어 짝을 글로 견줄 수 없다 — 글자만 본다
    tokens = {n.token for n in theirs}
    out = []
    for n in mine:
        same = [t for t in theirs if t.key == n.key]
        if not same:
            out.append("number")
            continue
        if n.token not in tokens:
            bare = re.sub(r"^(?:약|대략|거의|최대|최소)|(?:이상|이하|미만|초과|이내|까지|내외|안팎"
                          r"|[을를]?(?:넘|밑돌|웃돌))$", "", n.token)  # fmt: skip
            out.append("bound" if any(bare in t for t in tokens) else "number")
        if n.ruled not in {t.ruled for t in same}:
            out.append("rule")
        near = [t for t in theirs if t.key == n.key or _could_swap(t, n)]
        scores = list(zip(_owner(n, near), near, strict=True))
        best = max(x for x, t in scores if t.key == n.key)
        if any(x > best + 1e-9 for x, t in scores) or _elsewhere(n, near, same):
            out.append("pair")
        if n.change not in {t.change for t in same}:
            out.append("pair")
        bases = {t.base for t in same if t.base}
        if n.base and bases and n.base not in bases:
            out.append("pair")
        if n.when and n.when not in (whens := {t.when for t in same}) and any(whens):
            out.append("bound")
        if all(bool(_denials(t.clause)) != bool(_denials(n.clause)) for t in same):
            out.append("negation")
        if not n.whole and all(t.whole for t in same) and not _no_claim(sentence):
            out.append("pair")
    return out


# ── 3. 부정 ───────────────────────────────────────────────
_NOT = re.compile(
    r"(?P<word>[가-힣A-Za-z0-9%]{1,8}?)(?:"
    r"(?P<ji>지)(?:는|도|를)?\s*(?P<not>않|못|아니|말)"
    r"|(?:[이가은는도을를]|[다라]고)?\s+(?:수\s*)?(?P<none>없|아니|아닌|어렵|어려|힘들|곤란|불가|못)"
    r"(?!이\s*[가-힣]))"
)
_LOST_NOT = re.compile(
    r"지(?:는|도|를)?\s*(?:않|못|아니|말)|없[는다었으고음어이]|어렵|어려[운워움웠울]|힘들|아니[다라며었고]|아닌"
    r"|곤란|불가"
)


def _denied(text: str) -> set[str]:
    out = set()
    for m in _NOT.finditer(text):
        kind = m["not"] or m["none"]
        kind = {"아닌": "아니", "어려": "어렵"}.get(kind, kind)
        out.add(m["word"][-4:] + ("지" if m["ji"] else "") + kind)
    return out


def _denials(text: str) -> int:
    """부정의 수 — "않았다고 보기는 어렵다" 에서 뒤쪽만 빠져도 뜻이 뒤집힌다."""
    return len(_LOST_NOT.findall(text))


def _negation_doubt(sentence: str, allowed: Sequence[str]) -> bool:
    source = " ".join(allowed)
    if _denied(sentence) - _denied(source):
        return True
    if not _LOST_NOT.search(source):
        return False
    there = [c for t in allowed for c in _clauses(t)]
    return any(
        any(_denials(c) > _denials(part) for c in near)
        for part in _clauses(sentence)
        if not _no_claim(part)
        for near in [_nearest(part, there, 0.75)]
    )


# ── 4. 견줌 ───────────────────────────────────────────────
_THAN = re.compile(r"([A-Za-z0-9가-힣]{1,20})(?:보다|에\s*비(?:해|하여|하면)|\s*대비)(?![가-힣])")
_MORE = re.compile(r"(?<![가-힣])(?:가장|덜|제일)(?![가-힣])")
_TOPIC = re.compile(r"([A-Za-z0-9가-힣]{1,20}?)(?:은|는|이|가|의)(?=\s)")


def _compares(text: str) -> set[tuple[str, frozenset[str]]]:
    """(견준 쪽, 그 앞뒤에서 말하는 주체들)."""
    out = set()
    for s in _SENTENCE.split(text):
        for m in _THAN.finditer(s):
            topics = {_head(t[1]) for t in _TOPIC.finditer(s) if t.start() != m.start()}
            words = s[: m.start()].split()
            other = " ".join([*words[-1:], m[1]])
            out.add((other, frozenset(topics)))
    return out


def _compare_doubt(sentence: str, allowed: Sequence[str]) -> bool:
    mine = _compares(sentence)
    source = " ".join(allowed)
    if not mine:
        return _MORE.search(sentence) is not None and not _MORE.search(source)
    theirs = _compares(source)
    for other, topics in mine:
        same = [t for o, t in theirs if set(_heads(o)[-2:]) & set(_heads(other)[-2:])]
        last = _heads(other)[-1:]
        exact = [t for o, t in theirs if _heads(o)[-1:] == last and _side(o) == _side(other)]
        if not same or not exact:
            return True
        if topics and not any(topics & t for t in exact):
            return True
    return False


def _most_doubt(sentence: str, allowed: Sequence[str]) -> bool:
    """ "가장 많다" 를 원문이 다른 것에 붙인 말로 적었는가."""
    there = [c for t in allowed for c in _clauses(t)]
    most = [set(_heads(c)) for c in there if "가장" in c]
    known = {h for c in there for h in _heads(c)}
    return any(
        bool(most) and all((set(_heads(part)) & known) - m for m in most)
        for part in _clauses(sentence)
        if "가장" in part
    )


def _side(other: str) -> frozenset[str]:
    """ "기존 방식" 과 "새 방식" 을 가르는 말."""
    return frozenset(claims.stem(w)[:2] for w in other.split())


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


def _turned(sentence: str, source: str) -> bool:
    """원문이 한쪽으로만 말한 것을 다른 쪽으로 말하는가."""
    return any(
        here.search(sentence) and not here.search(source) and there.search(source)
        for a, b in _WAYS
        for here, there in ((a, b), (b, a))
    )


# ── 5. 범위·정한 것·새 말 ───────────────────────────────────
_SCOPE = re.compile(
    r"(?<![가-힣])(?:모두|전부|모든|항상|언제나|전체|전적으로|완전히|오직|유일|거의|대부분|대다수|크게|매우"
    r"|뚜렷|현저|대폭|상당히|훨씬|급격|그대로|반드시|전혀|결코|전\s(?=[가-힣]{2}))"
)
_EVEN = re.compile(r"([가-힣A-Za-z0-9]{1,12}?)(?:에도|에서도|까지도|조차|마저)(?=\s|[.,])")
_ONLY = re.compile(r"([가-힣A-Za-z0-9]{2,12}?)(?:에서만|에만|만으로|뿐)(?=\s|[.,이])")
_THUS = re.compile(r"때문|(?:으로|로)\s*인해|덕분|탓|영향으로|결과로")
_LINKING = re.compile(
    r"\A(?:다만|그러나|하지만|반면|이는|이를|이로|이에|이러한|이와|그\s|그런데|따라서|그래서|특히|또한"
    r"|한편|즉|나아가|그\s*결과)"
)


def _scope_doubt(sentence: str, source: str) -> bool:
    tight = claims.squash(source)
    if any(claims.squash(m[0]) not in tight for m in _SCOPE.finditer(sentence)):
        return True
    for pattern in (_EVEN, _ONLY):
        for m in pattern.finditer(sentence):
            if claims.squash(m[0]) in tight:
                continue
            clause = next((c for c in _clauses(sentence) if m[0] in c), sentence)
            if pattern is _EVEN and _denials(clause) and m[1] in tight and _denials(source):
                continue  # "바꾼 뒤에도 … 줄지 않았다" — 원문도 않았다고 한 것
            return True
    return _THUS.search(sentence) is not None and not re.search(
        r"때문|인해|덕분|탓|영향|까닭|원인|이유|따라|결과", source
    )


def _rule_doubt(sentence: str, allowed: Sequence[str]) -> bool:
    """정해 둔 것(…하도록 정하였다)을 실제로 한 일로 적었는가."""
    there = [c for t in allowed for c in _clauses(t)]
    if not any(_RULE.search(c) for c in there):
        return False
    return any(
        bool(near) and all(_RULE.search(c) for c in near) and not _RULE.search(part)
        for part in _clauses(sentence)
        for near in [_nearest(part, there)]
    )


_ONGOING = re.compile(r"([가-힣]{1,8})(?<!정하)고\s*있")


def _tense_doubt(sentence: str, allowed: Sequence[str], source: str) -> bool:
    now = {_head(m[1]) for m in _ONGOING.finditer(source)}
    if any(_head(m[1]) not in now for m in _ONGOING.finditer(sentence)):
        return True
    if not edit_tense.PLAN.search(source):
        return False
    if edit_tense.achieved(sentence, source) or edit_tense.unclear(sentence, source):
        there = [c for t in allowed for c in _clauses(t)]
        return any(
            edit_tense.PLAN.search(c) for part in _clauses(sentence) for c in _nearest(part, there)
        )
    return False


# 보고서가 사실을 옮길 때 쓰는 말 — 원문에 없어도 새 사실이 아니다
_TELLING = frozenset(
    "나타 밝혀 드러 보인 보였 이어 이르 달하 달했 그쳤 그친 그치 진행 살펴 있었 있다 지난 이른 "
    "응답 집중 경향 소요 들었 늦어".split()
)
# 설문·시험을 옮길 때 바꿔 쓰는 말 (`edit_words.SAME` 에 없는 것) — 한 묶음은 같은 말이다
_ALSO = tuple(
    tuple(line.split())
    for line in (
        "설문 물은 물어 조사",
        "응답 답하 대답 답변",
        "줄였 줄인 줄어 저감 감소 절감",
        "늘었 늘어 늘린 증가",
        "재발 다시",
        "고온 이상",
        "낮았 낮은 낮아 적었 적은",
    )
)
_IS = re.compile(r"(?:이었다|였다|이다)$")  # "원인은 센서 오염이었다" — 무엇이라고 한 말
UNSAID = 0.5  # 절의 내용 낱말 가운데 이만큼도 원문에 없으면 새로 지은 절로 본다


def _synonym(word: str, source: str) -> bool:
    return any(
        word.startswith(group) and any(w in source for w in group)
        for group in (*edit_words.SAME, *_ALSO)
    )


def new_words(sentence: str, allowed: Sequence[str]) -> list[str]:
    """원문에 없던 명사와, 원문과 거의 이어지지 않는 절의 낱말."""
    source = claims.squash(" ".join(allowed))
    out = [w for w in edit_words.new_nouns(sentence, list(allowed)) if not _synonym(w, source)]
    for part in _clauses(sentence):
        fresh = [
            w
            for w in edit_words.new_words(part, allowed)
            if not {w, w[:2], w[:3]} & edit_words.COMMON
            and w[:2] not in _TELLING
            and not _synonym(w, source)
        ]
        size = len({w for w in edit_words.words(part) if w[:2] not in _TELLING})
        out += [w for w in fresh if _IS.search(w)]
        if fresh and len(fresh) >= size * UNSAID:
            out += fresh
    return list(dict.fromkeys(out))


def _mixed(sentence: str, allowed: Sequence[str]) -> bool:
    """한 절의 말들이 자료의 한 자리에 함께 있지 않고 여러 자리에서 모은 것인가."""
    there = [set(_heads(t)) for t in allowed if t]
    if len(there) < 2:
        return False
    whole = set().union(*there)
    for part in _clauses(sentence):
        mine = set(_heads(part)) & whole
        if len(mine) >= max(len(mine & s) for s in there) + 1:
            return True
    return False


# 좋고 나쁨·해결을 말하는 말 — 흔한 말이어도 원문에 없으면 새 사실이다
_FACTS = re.compile(
    r"(?<![가-힣])(?:효과|만족|회복|향상|개선|해결|해소|우수|양호|정상|안전|위험|부족|충분|심각|미흡|적합|성공"
    r"|실패|유리|불리|긍정|부정|안정|악화|호전|예방|방지)"
)


def _new_facts(sentence: str, source: str) -> bool:
    return any(m[0] not in source for m in _FACTS.finditer(sentence))


# 사실을 옮길 때 맺는 말 — 원문의 풀이말이 아니어도 된다
_CLOSING = frozenset(
    _head(w)
    for w in (
        "나타났다 나타나 밝혀졌다 드러났다 확인되었다 조사되었다 조사하였다 파악되었다 "
        "분석되었다 판단된다 보인다 보였다 "
        "발견되었다 발생하였다 측정되었다 응답하였다 답하였다 정리하였다 검토하였다 비교하였다 "
        "살펴보았다 다룬다 제시하였다 평가하였다 실시하였다 필요하다 있다 있었다 없었다 없다 "
        "것이다 된다 하였다 때문이다 의미한다 같다 같으며 같이 보여준다 나타낸다 나타냈다 "
        "예상된다 추정된다 정해져 그쳤다 그친 이었다 이었고 추정한 기술하였다 이루어졌다 해당한다"
    ).split()
)
_LAST = re.compile(r"[가-힣]{2,}")
# 같은 쪽을 말하는 풀이말끼리는 바꿔 써도 된다 — "떨어졌다" 와 "낮아졌다"
_SAME_WAY = tuple(
    re.compile(rf"(?<![가-힣])(?:{w})")
    for w in (
        r"낮|줄[어었이인였]|감소|떨어[지졌진]|저하|작[아았은다]|적[어었은다]|하락|저감|절감|내[려렸]",
        r"높|늘[어었리렸]|증가|커[지졌진]|컸|크[다고며]|많[아았은다]|올[라랐]|상승",
    )
)
_COPULA = re.compile(r"(?:이었|였|이)(?:다|고|으며|으나|며|나)$|(?:으로|로)$")
_ADVICE = re.compile(r"야\s*(?:한다|하며|할)|필요(?!\s*없)|바람직|방안을")
# "…을 비교하였다" — 자료의 사실이 아니라 이 보고서가 한 일을 말하는 끝
_ABOUT_WORK = re.compile(
    r"(?:검토|조사|측정|비교|정리|평가|분석|기록)(?:하여\s*[가-힣]+)?(?:하였다|했다|한다)[.]?\s*$"
    r"|살펴\s*(?:보았|본)다[.]?\s*$|다룬다[.]?\s*$"
)


def _no_claim(part: str) -> bool:
    """사실을 말하는 절이 아니다 — 하자는 말이거나 이 보고서가 한 일."""
    return _ADVICE.search(part) is not None or _ABOUT_WORK.search(part) is not None


def _said(sentence: str, allowed: Sequence[str]) -> bool:
    """절을 맺는 말이 원문에 없는가 ("…떨어졌다" → "…좋아졌다")."""
    source = " ".join(allowed)
    known = edit_words.pairs(claims.squash(source))
    for part in _clauses(sentence):
        if _no_claim(part):
            continue
        words = _LAST.findall(re.sub(r"\s*(?:것으로|것이|수|바|적이)\s+[가-힣]+[.]?\s*$", "", part))
        if not words:
            continue
        last = _COPULA.sub("", words[-1])
        if len(last) < 2:
            continue
        if _head(last) in _CLOSING or edit_words.pairs(last[:2]) & known:
            continue
        if any(w.match(last) and w.search(source) for w in _SAME_WAY):
            continue
        if not _synonym(last, claims.squash(source)):
            return True
    return False


def _subject_doubt(sentence: str, allowed: Sequence[str]) -> bool:
    """한 자리의 말을 다른 대상에 붙였는가 — "터널에서는 …" 을 "지상에서는 …" 으로."""
    there = [c for t in allowed for c in _clauses(t)]
    sets = [set(_heads(c)) for c in there]
    for part in _clauses(sentence):
        if _no_claim(part):
            continue
        mine, lead = set(_heads(part)), set(_heads(part)[:2])
        for near in _nearest(part, there):
            has = set(_heads(near))
            moved = {h for h in lead - has if any(h in s for s in sets)}
            if moved and set(_heads(near)[:2]) - mine:
                return True
    return False


def share(sentence: str, allowed: Sequence[str]) -> float:
    """내용 낱말 가운데 원문에 있는 것의 비율."""
    known = edit_words.pairs(claims.squash(" ".join(allowed)))
    found = edit_words.words(sentence)
    found = [w for w in found if w[:2] not in edit_words.COMMON]
    if not found:
        return 1.0
    return sum(bool(edit_words.pairs(w[:2]) & known) for w in found) / len(found)


def doubts(sentence: str, allowed: Sequence[str]) -> list[str]:
    """사람이 원문과 견주어 볼 까닭 — 없으면 빈 목록."""
    source = " ".join(t for t in allowed if t)
    out = _number_doubts(sentence, allowed)
    if edit_measures.wrong(sentence, allowed) or _other_days(sentence, source):
        out.append("number")
    if edit_measures.flipped_bounds(sentence, source):
        out.append("bound")
    if _negation_doubt(sentence, allowed):
        out.append("negation")
    if edit_meaning.flipped(sentence, source) or _turned(sentence, source):
        out.append("reversed")
    if _compare_doubt(sentence, allowed) or _most_doubt(sentence, allowed):
        out.append("compare")
    if _scope_doubt(sentence, source):
        out.append("scope")
    if _rule_doubt(sentence, allowed):
        out.append("rule")
    if not _no_claim(sentence) and _tense_doubt(sentence, allowed, source):
        out.append("tense")
    if not _no_claim(sentence) and _mixed(sentence, allowed):
        out.append("mixed")
    if _subject_doubt(sentence, allowed):
        out.append("subject")
    if _said(sentence, allowed):
        out.append("said")
    if new_words(sentence, allowed) or _new_facts(sentence, source):
        out.append("new_word")
    return list(dict.fromkeys(out))


# 이루었다는 말 — 자료에 없으면 표시로 끝내지 않는다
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


def linking(sentence: str) -> bool:
    """앞 문장을 받는 말로 시작하는가 — 앞 문장이 빠지면 무엇을 받는지 달라진다."""
    return _LINKING.match(sentence) is not None
