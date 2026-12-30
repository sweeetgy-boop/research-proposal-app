"""뜻이 같은 다른 꼴 (ADR 0148) — 순수 함수. 편집 화면만 쓴다.

알림은 뜻이 달라진 것에만 뜬다. 여기는 두 가지를 한다.

1. **같은 뜻을 한 꼴로 맞춘다**(`told`) — "8mm보다 얇으면" = "8mm 미만이면", "두 번 넘게 하지
   않는다" = "두 번까지만 한다", "넘은 일이 없었다" = "넘지 않았다", "해마다" = "1년에". 맞춘 글은
   견줄 때만 쓴다.
2. **아는 것과 어림을 가른다** — 부정하는 말의 수가 달라졌다거나 수의 차례가 바뀌었다는 것만으로는
   뜻이 달라졌는지 모른다. 원문에서 하지 않는다던 바로 그 일을 한다고 적었거나 수의 임자가 서로 바뀐
   것이 보일 때만 안다고 한다. 어림은 견주는 AI 에 묻는다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from functools import lru_cache

from rra.domain.rules import edit_meaning, edit_measures, edit_swaps, edit_tense, edit_words
from rra.domain.rules import invented_claims as claims

# ── 1. 한 꼴로 ─────────────────────────────────────────────
_NUM = r"(?<!\d)\d+(?:,\d{3})*(?:\.\d+)?"
_COUNT = r"(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)"
_VALUE = rf"(?:{_NUM}\s*[A-Za-z%°℃㎜㎝㎞㎏㎡㎥/가-힣]{{0,4}}?|{_COUNT}\s[가-힣]{{1,2}}?)"
_LIMIT = r"[가-힣]{0,6}(?:기준|한계|한도|상한|하한|목표|평균)"
_AT = rf"(?<![가-힣\d.,])({_VALUE}|{_LIMIT})"
# "8mm보다 얇으면"·"기준보다 많을 때" — 조건으로 쓴 견줌만. "70모보다 적었다" 는 두 수를 견준 말이다
_THAN = re.compile(
    rf"{_AT}보다\s*(?:더\s*)?((?:[가-힣]+[이가]\s+)?)(?:(크|큰|클|커|많|길|긴|높|넓|깊|두꺼|두껍|무거|무겁|빠르|빨|늦)"
    r"|(작|적|짧|낮|좁|얕|얇|얄|가벼|가볍|느리|느려|이르))"
    r"(?![가-힣]*(?:[었았였렸졌]|게(?=\s)))"
)
# 두 수를 견준 말 — 조건이 아니다. 방향이 바뀐 것은 `edit_meaning` 이 본다
_BESIDE = re.compile(
    r"(?<=[가-힣\d%])보다(?=\s*(?:더\s*)?(?:[가-힣]+[이가]\s+)?[가-힣]*(?:[었았였렸졌했]|게(?=\s)))"
)
_INVERT = re.compile(r"(초과|미만) [가-힣]*지\s*(?:는\s*)?(?:않|못)")
_COUNTED_TO = re.compile(rf"(?<![가-힣])({_COUNT}\s[가-힣]{{1,2}}?)까지(?=만|\s)")
_EXCEED = re.compile(r"초과(?=하[지면며여고]|한(?![가-힣])|할|하는|하였|했)")
_EXCEEDED = {"하지": "넘지", "하면": "넘으면", "하며": "넘으며", "하여": "넘어", "하고": "넘고",
             "하는": "넘는", "하였": "넘었"}  # fmt: skip
# "70kg을 넘지 않는다"·"세 번 넘게 빌리지 않는다" — 이하
_NOT_OVER = re.compile(rf"{_AT}\s*(?:[을를이가은는]\s*)?넘지\s*(?:않|못)")
_NOT_MORE = re.compile(
    rf"{_AT}\s*(?:[을를이가은는]\s*)?(?:넘게|넘어서?|초과하여|초과해)\s+"
    r"(?<![가-힣])((?:[가-힣]+\s+)?[가-힣]+?)(?:하|되)?지\s*(?:는\s*)?(?:않|못)"
)
_OR_NOT = re.compile(r"(?<![가-힣\d])넘지\s*(?:않|못)(?=으면|을|는|은)")  # "넘으면 …, 넘지 않으면"
_NEVER = re.compile(
    r"(?<![가-힣])([가-힣]+)\s+(?:일|적|사례|경우|건|바)(?:은|이|도|가|는)?\s*(?:전혀\s*)?없"
)
_EVER = re.compile(r"(?<![가-힣])([가-힣]+)\s+(?:적|사례)(?:이|가|도)?\s*있(?:었)?(?=다|음|습)")
_INSIDE = re.compile(
    rf"(?<![\d.,])({_NUM}\s*(?:[A-Za-z㎜㎝㎞㎡]{{1,4}}|주|달|개월))\s*안(?=에|으|\s)"
)
_YEARLY = re.compile(r"(?<![가-힣])(?:해마다|매년|매해|연간|(?:한|1)\s*해(?:에|\s*동안|(?=\s)))")
_HALF = re.compile(r"(?<![가-힣])반(?=으로|이다|이\s|만\s|(?:\s|$))")
_FROM_TO = re.compile(
    rf"((?:월|연|주|일|하루)\s*평균)\s*({_NUM}\s*[가-힣]{{1,2}})에서\s+({_NUM}\s*[가-힣]{{1,2}})(?=으로|로)"
)


def _bare_verb(word: str) -> str | None:
    """ "넘은"·"상한"·"용접하는" → "넘"·"상하"·"용접하" — 꾸미는 꼴의 어간. 아니면 None."""
    code = ord(word[-1]) - 0xAC00
    if not 0 <= code < 11172:
        return None
    if word[-1] in "은는" and len(word) > 1:
        return word[:-1]
    if code % 28 != 4:  # 받침 ㄴ
        return None
    return word[:-1] + {"한": "하", "된": "되"}.get(word[-1], chr(0xAC00 + code - 4))


@lru_cache(maxsize=256)
def undone(text: str) -> str:
    """ "넘은 일이 없었다"·"조사한 적이 없다" → "넘지 않았다"·"조사하지 않다" — 같은 부정이다."""

    def swap(m: re.Match[str]) -> str:
        verb = _bare_verb(m[1])
        return f"{verb}지 않" if verb else m[0]

    def did(m: re.Match[str]) -> str:
        verb = _bare_verb(m[1])
        return f"{verb}었" if verb else m[0]

    return _EVER.sub(did, _NEVER.sub(swap, text))


@lru_cache(maxsize=256)
def told(text: str) -> str:
    """조건과 부정을 한 꼴로 맞춘 글 — 조건이 바뀌었는지 볼 때만 쓴다."""
    text = undone(edit_swaps.conditions(text))
    text = _THAN.sub(lambda m: f"{m[1]} {m[2]}{'초과' if m[3] else '미만'} ", text)
    text = _INVERT.sub(lambda m: "이하이" if m[1] == "초과" else "이상이", text)
    if re.search(_NUM + r"[^\s]{0,4}보다", text):
        text = _BESIDE.sub(" 대비", text)
    text = _COUNTED_TO.sub(r"\1 이하", text)
    text = _EXCEED.sub("초과", text)
    text = re.sub(r"초과(하[지면며여고는였])", lambda m: _EXCEEDED[m[1]], text)
    text = re.sub(r"초과한(?![가-힣])", "넘은", text)
    text = _NOT_MORE.sub(r"\1 이하 \2하", text)
    text = _NOT_OVER.sub(r"\1 이하이", text)
    text = _INSIDE.sub(r"\1 이내", text)

    def last(m: re.Match[str]) -> str:
        before = [x for x in edit_measures.measures(text[: m.start()])]
        return f"{before[-1].shown} 이하이" if before else m[0]

    return _OR_NOT.sub(last, text)


def forms(text: str) -> str:
    """같은 수를 달리 적은 꼴 — 허용 글에 더한다. 없으면 빈 글."""
    out: list[str] = []
    if _YEARLY.search(text) or re.search(r"(?<![\d가-힣])1년(?:에|간|\s동안)", text):
        hits = r"(?<![\d가-힣])1년(?:에|간|\s동안)"
        whole = re.sub(hits, "1년에", _YEARLY.sub("1년에", text))
        out += [whole, whole.replace("1년에", "연간"), whole.replace("1년에", "한 해"), "1년"]
    out += [f"{m[1]} {m[3]}" for m in _FROM_TO.finditer(text)]
    return " ".join(out)


# ── 2. 없어졌다고 본 수·조건 가운데 그대로인 것 ────────────────
_KIND = re.compile(rf"\A({_COUNT}|\d+)\s*(?:가지|종류|개|명|곳|대|측면|건)\Z")


def still_there(shown: str, after: str) -> bool:
    """없어졌다고 본 수가 다른 꼴로 남았는가 — "두 가지 도료" → "두 도료", "절반" → "반"."""
    if m := _KIND.match(shown):
        return re.search(rf"(?<![가-힣\d]){m[1]}\s+[가-힣]", after) is not None
    if shown == "절반":
        return _HALF.search(after) is not None
    return re.fullmatch(r"(?:한|1)\s*해", shown) is not None and bool(
        _YEARLY.search(after) or re.search(r"(?<!\d)1년", after)
    )


# ── 3. 부정 ───────────────────────────────────────────────
_UNHELD = re.compile(r"(?<!\S)(\S+?)[이가]\s+없는\s+(\S+?)(?:은|는|이|가)?(?=\s)")
# 말하는 것이 아니라 꾸미는 말 — "히터가 없는 분기기" 와 "히터가 있는 분기기" 는 서로 다른 것이다
_ADNOMINAL = re.compile(
    r"(?<!\S)(?:\S*[가-힣](?:는지|는가|을지|을까)\S*|\S+\s+(?:있는|없는)(?=\s)|\S+(?:하|되)?지\s*(?:않|못한?)(?:는|은)?(?=\s+[가-힣]))"
)
_AFTER = re.compile(r"(?:뒤|후|다음)(?=에|\s|$)|이후")
_BEFORE = re.compile(r"(?:기|이)\s*전(?=에|\s|$)|이전")


def _denied(text: str) -> set[str]:
    return {a.key for a in edit_swaps.acts(text) if a.denied}


_WHEN_DONE = re.compile(r"(?<![가-힣])([가-힣]+)\s+(?:뒤|후|다음)(?=에|\s|$)")
_NOT_UNTIL = re.compile(r"(?<![가-힣])([가-힣]+?)기\s*(?:전|이전)에?는?\s[^.!?]*?지\s*(?:않|못|말)")


def turned_about(sentence: str, source: str) -> bool:
    """뒤집어 말해 뜻이 같은 꼴인가 — "자격이 있는 직원만 한다" = "자격이 없는 직원은 못 한다",
    "떠난 뒤에 자른다" = "떠나기 전에는 자르지 않는다"."""
    for here, there in ((sentence, source), (source, sentence)):
        if any(
            re.search(rf"{re.escape(m[1])}[이가]\s+있는\s+{re.escape(m[2])}만", there)
            for m in _UNHELD.finditer(here)
        ):
            return True
        later = {_bare_verb(m[1]) for m in _WHEN_DONE.finditer(there)}
        if any(m[1] in later for m in _NOT_UNTIL.finditer(here)):
            return True
    return False


_BESIDE_AT = re.compile(
    rf"({_NUM})\s*[^\s\d]{{0,3}}보다\s*(?:더\s*)?(?:(크|큰|클|커|컸|많|길|긴|높|넓|깊)|(작|적|짧|낮|좁|얕))"
)


def _sides(sentence: str, source: str) -> bool:
    """같은 수에 견준 방향이 바뀌었는가 — "70모보다 적었다" → "70모보다 많았다"."""
    was = {(m[1], bool(m[2])) for m in _BESIDE_AT.finditer(source)}
    now = {(m[1], bool(m[2])) for m in _BESIDE_AT.finditer(sentence)}
    negated = edit_meaning.NEGATION.search(sentence) or edit_meaning.NEGATION.search(source)
    return not negated and any((n, not up) in was and (n, up) not in was for n, up in now)


def flip(sentence: str, source: str, rest: Sequence[str], after: str) -> str:
    """반대로 말하는가 — "sure"(안다)·"doubt"(어림)·""(아니다). after = 고친 문단 전체."""
    here, there, whole = told(sentence), told(source), told(after)
    if _sides(sentence, source):
        return "sure"
    if not turned_about(sentence, source) and _described(sentence, source, after):
        return "sure"
    why = edit_meaning.flip_reason(here, there, rest)
    denies = edit_meaning.denied(here, there)
    gone = edit_swaps.vanished(here, there)
    if not (why or denies or gone):
        return ""
    if turned_about(sentence, source):
        return "doubt"
    if why in ("direction", "done"):
        why = edit_meaning.flip_reason(_ADNOMINAL.sub(" ", here), _ADNOMINAL.sub(" ", there), rest)
    if why or (
        denies and edit_meaning.denied(whole, there) and not _denied(whole) & _denied(there)
    ):
        return "sure"
    if gone and _none_of_skipped(here, there):
        return "sure"
    return "doubt"


# 꾸미는 부정 — "잠그지 않은 문"·"뚜껑이 없는 통"·"잠기지 않았는지"
_NOT_NOUN = re.compile(
    r"(?<!\S)([가-힣]+?)지\s*(?:않|못)(?:은|는|한|했던|았던|하는)\s+([가-힣]{1,12})"
)
_CANNOT = re.compile(r"(?<!\S)(?:못|안)\s+([가-힣]{1,8})\s+([가-힣]{1,12})")  # "못 연 문"
_WITHOUT = re.compile(r"(?<!\S)([가-힣]+)[이가]\s+(있|없)는\s+([가-힣]{1,12})")
_IF_NOT = re.compile(r"(?<!\S)([가-힣]+?)지\s*(?:않|못)(?:았|했|하)?(?:는지|은지|을지)")
_IF = re.compile(r"(?<!\S)([가-힣]+?)(?:는지|은지|을지|[한할된될]지)(?![가-힣]{2})")
_SUCH = re.compile(r"(?<!\S)([가-힣]{1,8})\s+([가-힣]{1,12})")


def _root(verb: str) -> str:
    """ "잠기"·"잠겼" → 같은 앞머리."""
    return "".join(edit_words.loose(c) for c in verb[:2])


def _described(sentence: str, source: str, whole: str) -> bool:
    """꾸미는 말의 부정이 뒤집혔는가 — "점검하지 않은 문" → "점검한 문", "뚜껑이 없는 통" →
    "뚜껑이 있는 통", "잠기지 않았는지" → "잠겼는지". 꾸밈을 받는 말까지 같고, 원래 말이
    고친 문단(whole) 어디에도 없을 때만 안다."""

    def denied(text: str) -> set[tuple[str, str]]:
        found = [(m[1], m[2]) for m in _NOT_NOUN.finditer(text)]
        found += [(_bare_verb(m[1]) or m[1], m[2]) for m in _CANNOT.finditer(text)]
        return {(_root(v), edit_words.head(claims.stem(n))) for v, n in found}

    def held(text: str) -> set[tuple[str, str, str]]:
        return {(edit_words.head(m[1]), m[2], edit_words.head(claims.stem(m[3])))
                for m in _WITHOUT.finditer(text)}  # fmt: skip

    def asked(text: str) -> tuple[set[str], set[str]]:
        no = {_root(m[1]) for m in _IF_NOT.finditer(text)}
        return no, {_root(m[1]) for m in _IF.finditer(_IF_NOT.sub(" ", text))}

    def such(text: str) -> set[tuple[str, str]]:
        return {(_root(verb), edit_words.head(claims.stem(m[2])))
                for m in _pairs(_CANNOT.sub(" ", text)) if (verb := _bare_verb(m[1]))}  # fmt: skip

    no_s, no_h, no_w = denied(source), denied(sentence), denied(whole)
    left, still = {v for v, _ in no_w}, {v for v, _ in such(whole)}
    if any(v not in left for v, _ in no_s & (such(sentence) - such(source))):
        return True
    if any(v not in still for v, _ in (no_h - no_s) & such(source)):
        return True
    was, now, all_now = held(source), held(sentence), held(whole)
    if any((t, "없" if o == "있" else "있", n) in was - all_now for t, o, n in now - was):
        return True
    (not_s, yes_s), (not_h, yes_h), (not_w, yes_w) = asked(source), asked(sentence), asked(whole)
    return bool((not_s - not_w - yes_s) & yes_h or (yes_s - yes_w - not_s) & not_h)


def _pairs(text: str) -> list[re.Match[str]]:
    """이웃한 두 낱말 — 겹쳐 가며."""
    return [m for i in _STARTS.finditer(text) if (m := _SUCH.match(text, i.start()))]


_STARTS = re.compile(r"(?<!\S)\S")
_NONE = re.compile(r"(?<!\S)(\S+)\s+(?:전혀\s+)?없(?=[었다음는고으])")


def _none_of_skipped(sentence: str, source: str) -> bool:
    """ "균열은 조사하지 않았다" → "균열은 없었다" — 하지 않은 일의 대상이 없다고 적었는가."""
    things = frozenset().union(*(a.about for a in edit_swaps.acts(source) if a.denied))
    return any(edit_words.head(claims.stem(m[1])) in things for m in _NONE.finditer(sentence))


def negation(before: str, after: str) -> str:
    """부정이 사라지거나 생겼는가 — "sure" 는 하지 않는다던 바로 그 일을 한다고 적은 것."""
    a, b = undone(told(before)), undone(told(after))
    if not edit_meaning.negation(a, b):
        return ""
    no_a, no_b = _acts(a, True), _acts(b, True)
    yes_a, yes_b = _acts(a, False), _acts(b, False)
    lost = {k for k in no_a.keys() - no_b.keys() if _did(k, no_a[k], yes_b, k not in yes_a)}
    made = {k for k in no_b.keys() - no_a.keys() if k in yes_a and k not in yes_b}
    if (lost or made or _named(a, b)) and not turned_about(after, before):
        return "sure"
    return "doubt"


def _acts(text: str, denied: bool) -> dict[str, frozenset[str]]:
    out: dict[str, frozenset[str]] = {}
    for a in edit_swaps.acts(text):
        if a.denied == denied:
            out[a.key] = out.get(a.key, frozenset()) | a.about
    return out


def _did(key: str, about: frozenset[str], done: dict[str, frozenset[str]], alone: bool) -> bool:
    """하지 않는다던 일을 하는가. 원문에서도 한 일이면(alone 이 아니면) 대상까지 같아야 한다."""
    if alone and key in done:
        return True
    return any(edit_words.loose(k[0]) == edit_words.loose(key[0]) and about & on
               for k, on in done.items())  # fmt: skip


_NOT_DONE = re.compile(r"([가-힣]{2,}?)(?:하|되)지\s*(?:는\s*|도\s*)?(?:않|못)")


def _named(before: str, after: str) -> bool:
    """ "점검하지 않는다" → "점검이 가능하다" — 하지 않는다던 일이 부정 없이 이름으로 나온다."""
    return any(
        not any(edit_meaning.NEGATION.search(after[m.end() : m.end() + 12]) for m in hits)
        for word in {m[1] for m in _NOT_DONE.finditer(before)}
        if (hits := list(re.finditer(rf"(?<![가-힣]){word}(?:을|를|이|가|은|는|도)\s", after)))
        and not re.search(rf"{word}(?:하|되)지", after)
    )


# ── 4. 수의 임자 ───────────────────────────────────────────
_WHOLE = re.compile(r"\A(?:중|가운데|중에서|중에)[,.]?\Z")
_RANK = re.compile(
    r"\A(?:층|호|차|단계|번째|동)|\d(?:층|호선?|차|단계|동)\Z"
)  # 수가 아니라 이름이다
_YEAR = re.compile(r"(?:19|20)\d\d년")
_FILL = frozenset("약 총 모두 최대 최소 전체 각각 평균 그 이 곧".split())
_PARTS = re.compile(r"(?<=[^\d\s])[.!?。,;](?=\s|$)|\n")


@lru_cache(maxsize=128)
def _owners(text: str) -> dict[tuple, frozenset[str]]:
    """수마다 그 임자가 되는 말. 두 수 사이의 말은 서술어까지는 앞의 수, 그 뒤는 뒤의 수의 것."""
    found = [
        m for m in edit_measures.measures(text)
        if (m.unit or m.raw > 1) and not _RANK.match(text[m.end :]) and not _RANK.search(m.shown)
        and not _YEAR.fullmatch(m.shown)
    ]  # fmt: skip
    out: dict[tuple, set[str]] = {}
    for part in _spans(text):
        inside = [m for m in found if part[0] <= m.start < part[1]]
        if not inside:
            continue
        edges = [part[0], *(m.end for m in inside)]
        gaps = [
            text[lo : (inside[i].start if i < len(inside) else part[1])]
            for i, lo in enumerate(edges)
        ]
        for i, m in enumerate(inside):
            head = _split_gap(gaps[i])[1] if i else gaps[0].split()
            tail = _split_gap(gaps[i + 1])[0] if i + 1 < len(inside) else gaps[i + 1].split()
            mine = out.setdefault((m.value, m.unit), set())
            mine |= {_owner(w) for w in (*head, *tail) if len(w) > 1}
            if i and re.match(r"\A(?:에서|부터)\s*\Z", gaps[i]):  # "4주에서 2주로" 는 한 짝이다
                mine |= out[(inside[i - 1].value, inside[i - 1].unit)]
                out[(inside[i - 1].value, inside[i - 1].unit)] |= mine
    return {k: frozenset(v - _FILL) for k, v in out.items()}


def _owner(word: str) -> str:
    if word[0].isdigit():  # "1층은"·"2023년에" — 수로 시작하는 이름
        return re.match(r"\d+[가-힣]?", word)[0]  # type: ignore[index]
    return edit_words.root(claims.stem(word))


def _spans(text: str) -> list[tuple[int, int]]:
    out, at = [], 0
    for m in _PARTS.finditer(text):
        out.append((at, m.start()))
        at = m.end()
    return [*out, (at, len(text))]


def _split_gap(gap: str) -> tuple[list[str], list[str]]:
    words = gap.split()
    cut = 0
    for i, w in enumerate(words):
        if _WHOLE.match(w) or edit_swaps.is_verb(w):
            cut = i + 1
    return words[:cut], words[cut:]


_SHIFT = re.compile(
    rf"({_NUM}|{_NUM}만)\s*[^\s\d]{{0,3}}\s*[가-힣]?에서\s+({_NUM}|{_NUM}만)\s*[^\s\d]{{0,3}}\s*[가-힣]?(?:으로|로)"
)


@lru_cache(maxsize=128)
def _leads(text: str) -> dict:
    """수 → 바로 앞에 놓인 말. 두 번 나온 수는 뺀다."""
    out: dict = {}
    for m in edit_measures.measures(text):
        words = text[max(0, m.start - 30) : m.start].split()
        if m.raw > 1 and words and words[-1][-1] not in ".!?,":
            out[m.raw] = None if m.raw in out else _owner(words[-1])
    return {k: v for k, v in out.items() if v and len(v) > 1}


def _traded(before: str, after: str) -> bool:
    """세는 단위가 다른 두 수가 앞말을 서로 바꾸었는가 — "창고 4동·울타리 9곳" → "창고 9동·울타리
    4곳"."""
    was, now = _leads(before), _leads(after)
    unit = {m.raw: m.unit for m in edit_measures.measures(before)}
    there = {v: k for k, v in was.items()}
    return any(
        (v := there.get(word)) is not None
        and v != u
        and u in was
        and unit[u] != unit[v]
        and now.get(v) == was[u] != word
        for u, word in now.items()
    )


def pairs(before: str, after: str) -> tuple[str, tuple | None]:
    """수와 임자의 짝이 바뀌었는가 — ("sure"·"doubt"·"", 그 수). 두 수의 임자가 서로의 것에 더
    가까우면 바뀐 것이고, 저마다 제 임자에 가장 가까우면 그대로다."""
    was, now = _owners(before), _owners(after)
    both = [k for k in now if k in was]
    moves = {(m[1], m[2]) for m in _SHIFT.finditer(before)}
    turned = any((m[2], m[1]) in moves for m in _SHIFT.finditer(after))
    if turned or _traded(before, after):
        return "sure", next(iter(both), None)
    for i, u in enumerate(both):
        for v in (x for x in both[i + 1 :] if x[1] == u[1]):
            # 두 수 가운데 하나에만 붙은 말로 견준다
            mine, yours = now[u] - now[v], now[v] - now[u]
            old, other = was[u] - was[v], was[v] - was[u]
            crossed = (len(mine & other), len(yours & old))
            if min(crossed) and sum(crossed) > len(mine & old) + len(yours & other):
                return "sure", u
    for k in both:
        rival = max((len(now[k] & was[o]) for o in was if o != k), default=0)
        mine = len(now[k] & was[k])
        if rival > mine or (not rival and not mine and (now[k] or was[k])):
            return "doubt", k
    return "", None


# ── 5. 때와 세기 ───────────────────────────────────────────
_UNTENSED = re.compile(r"[음함됨임]\s*[.]?\s*$")


def planned(sentence: str, source: str) -> bool:
    """이미 한 일로 적은 것이 원문의 앞으로 할 일인 것을 아는가 — 원문에 지난 일이 아예 없거나, 고친
    문장의 지난 일이 원문에서 하지 않은 일로만 나온다. 아니면 어림이다."""
    src = edit_tense.clauses(source, True)
    done = [c for c in src if c.tense == "done"]
    if not done:
        return True
    plans = frozenset().union(*(c.heads for c in src if c.tense != "done"))
    past = frozenset().union(*(c.heads for c in done))
    for c in edit_tense.clauses(sentence, True):
        if c.tense == "done" and c.heads:
            # "측정하지 않음" 처럼 때를 적지 않은 맺음은 지난 일일 수 있다
            shared = [
                (len(c.heads & x.heads), x.tense == "done" or _UNTENSED.search(x.text) is not None)
                for x in src
            ]
            most = max(n for n, _ in shared)
            if most > 1 and not any(d for n, d in shared if n == most):
                return True
            last = edit_words.heads(" ".join(c.text.split()[-2:]))
            if last & plans and not last & past:
                return True
    return False


_PLANNED = re.compile(
    r"(?:예정|계획)(?=이다|임|입니다|이며|이고|[.,\s]|$)|[가-힣]고자\s*(?:한다|함|합니다)"
)
_AHEAD = re.compile(r"예정|계획|목표|고자|추진|차년도|내년|다음\s*해|향후|앞으로|[가-힣]\s*것")
# 정해진 일이라는 표시 — 조건("겹치면")·때마다("10분마다"·"야간에는")
_SETTLED = re.compile(
    r"[가-힣](?:으?면)(?=[\s,])|(?:때|경우)(?:에|에는|는)?(?=[\s,])|(?:[분초일주달년번]|시간|개월)마다|(?<![가-힣])매(?:일|주|월|년|번)"
    r"|(?<![가-힣])(?:하루|주|월|연|한\s*달)에?\s*(?:\d|한|두|세)|늘\s|항상|(?:야간|주간|평일|주말|휴일)에는"
)


def scheduled(sentence: str, source: str) -> bool:
    """늘 하는 일·정해진 일("겹치면 먼저 쓴다")을 앞으로 할 계획("쓸 예정")으로 적었는가. "장치를
    만든다" 를 "만들 계획이다" 로 적은 것은 같은 말이다."""
    at = 0
    for m in _PLANNED.finditer(sentence):
        part, at = sentence[at : m.start()], m.end()
        mine = edit_words.heads(part)
        near = max(edit_tense.sentences(source), key=lambda s: len(mine & edit_words.heads(s)))
        if mine & edit_words.heads(near) and _SETTLED.search(near) and not _AHEAD.search(near):
            return True
    return False


_CAN = re.compile(r"(?<![가-힣])([가-힣]+)\s수(?:가|는|도)?\s*있(?!는)")
_SEEMS = re.compile(r"로\s*보[인이]|추정|예상|전망")


def hedge(before: str, after: str) -> str:
    """조심스러운 말이 사라졌는가. 그 일을 다른 말로 적었으면("볼 수 있다" → "돕는다") 어림이다."""
    if _SEEMS.search(before) and _SEEMS.search(after):
        return ""
    can = [m[1] for m in _CAN.finditer(before)]
    rest = _CAN.sub(" ", before)
    if not can or edit_meaning.hedge_lost(rest, after):
        return "sure"
    keys = {edit_words.head(w) if len(w) > 1 else edit_words.loose(w) for w in can}
    here = {k for a in edit_swaps.acts(after) for k in (a.key, a.key[:1])}
    return "sure" if keys & here else "doubt"


def limited(sentence: str, pool: Sequence[str]) -> bool:
    """ "한 사람의 최대 짐은 9kg" — 허용 글에 "9kg까지"·"9kg 이하" 로 적힌 한도인가."""
    ends = {m.value for t in pool for m in edit_measures.measures(t)
            if re.match(r"[가-힣]{0,2}?\s*(?:까지|이하|이내)", t[m.end : m.end + 8])}  # fmt: skip
    return any(m.value in ends for m in edit_measures.measures(sentence))


_HARDLY = re.compile(r"(?<![가-힣])거의(?=\s+(?:[가-힣]+\s+)?(?:없|[가-힣]+지\s*(?:않|못)))")
_FEW = re.compile(r"거의|드물|드문|좀처럼|대부분|대체로|적었|적다|적은")
_MOST = re.compile(rf"(?<![가-힣])최대\s*((?:{_NUM}|{_COUNT})\s?[가-힣A-Za-z%℃㎏])")
_TOPPED = re.compile(
    r"[가-힣A-Za-z]{0,2}?\s*(?:[을를이가은는]\s*)?(?:까지|이하|이내|한도|넘|초과|안)"
)
_BESIDES = re.compile(
    r"\s*(?:[을를이가은는]\s*)?(?:보다|대비|에\s*비|넘|초과|미만|이상|이하|못|밑|웃|아래|위|안)"
)


def loosened(before: str, after: str) -> list[str]:
    """견주거나 어림한 말이 사라지고 수만 남았는가 — "34명보다 많았다" → "34명이었다", "최대 세
    알" → "세 알", "거의 없었다" → "없었다"."""
    out: list[str] = []

    def plain(value: str, kept: re.Pattern[str]) -> bool:
        """고친 글에 그 값이 있는데 어디에도 견주는 말이 붙지 않았는가."""
        hits = list(re.finditer(rf"(?<![가-힣\d.,]){re.escape(value.strip())}(?!\d)", after))
        return bool(hits) and not any(kept.match(after, m.end()) for m in hits)

    for m in _BESIDE_AT.finditer(before):
        value = before[m.start() : m.end()].split("보다")[0]
        # "사과는 8개로 배 15개보다 적었다" 는 두 수를 다 적으면 견줌이 남는다 — 수가 하나일 때만
        unit = [x.unit for x in edit_measures.measures(value)]
        home = next((s for s in edit_tense.sentences(before) if value in s), before)
        lone = sum(x.unit in unit for x in edit_measures.measures(home)) == 1
        if lone and plain(value, _BESIDES):
            out.append(f"{value}보다")
    if "최대" not in after:
        out += [m[0] for m in _MOST.finditer(before) if plain(m[1], _TOPPED)]
    if _HARDLY.search(before) and not _FEW.search(after) and edit_meaning.NEGATION.search(after):
        out.append("거의")
    return list(dict.fromkeys(out))


def bound_firm(sentence: str, source: str, shown: Sequence[str]) -> bool:
    """조건이 바뀐 것을 아는가. 두 글이 모두 부정을 쓰고 방향만 거꾸로면("넘은 것은 없었다" ↔
    "넘지 않았다") 같은 말일 수 있다 — 어림이다. 이상 ↔ 초과 는 부정으로 같아지지 않는다."""
    if not edit_meaning.NEGATION.search(sentence):
        return True
    there = {(b.kind, b.anchor) for b in edit_measures.bounds(told(source))}
    mine = [b for b in edit_measures.bounds(told(sentence)) if b.shown in shown]
    if mine and all((b.kind, b.anchor) in there for b in mine):
        return False  # 조건은 그대로이고 딸린 말만 달라 보인다("넘으면 넘어가지 않고 고친다")
    if not edit_meaning.NEGATION.search(source):
        return True
    was = {k for k, _ in there}
    now = {b.kind for b in edit_measures.bounds(told(sentence))}
    side = {"gt": 0, "le": 0, "ge": 1, "lt": 1}
    kinds = {side[k] for k in was | now if k in side}
    return len(kinds) != 1 or any("약" in x or "까지" in x for x in shown)
