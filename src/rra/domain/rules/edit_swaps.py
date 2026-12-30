"""고친 글의 짝 — 무엇에 무엇을 하는가, 세는 단위, 때, 늘어놓은 것의 수 (ADR 0145). 순수 함수.

낱말이 모두 원래 글에 있어도 짝이 바뀌면 다른 사실이다. 연구보고서와 함께 쓰는 모듈(`edit_measures`·
`edit_meaning`·`edit_tense`)을 고치지 않고 편집 화면만 더 보는 것을 여기에 둔다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

from rra.domain.rules import edit_measures, edit_tense, edit_words
from rra.domain.rules import invented_claims as claims

_SENTENCE = re.compile(r"(?<=[^\d\s][.!?。])\s+|\n+")

# ── 1. 하는 일과 그 대상 ───────────────────────────────────
_VERB = re.compile(
    r"(?:(?:하|되|시키)?(?:고|며|지만|으나)|(?:하|되)여|해|돼"
    r"|(?:한|된|합니|됩니|습니|었|았|였|했|됐|는)?다|[함됨음])[.,]?\Z"
)
_NOT_VERB = frozenset(
    "그리고 그러나 하지만 다음 처음 보다 마다 및 다 또 사고 창고 재고 보고 신고 참고 경고 "
    "광고 모두다".split()
)
_DENIED = re.compile(r"(\S+)지(?:는|도)?\s+(?:않|못)[가-힣]*([.,]?)")


# "A가 B보다" ↔ "B가 A보다"
_THAN = re.compile(r"(?<!\S)(\S+?)(?:이|가|은|는)\s+(\S+?)보다(?!\S)")


@dataclass(frozen=True)
class Act:
    key: str
    denied: bool
    about: frozenset[str]  # 그 일 앞에 놓인 말들
    topic: str = ""  # 그 가운데 "~은·~가" 가 붙은 첫 말


def _key(token: str) -> str:
    """활용을 뗀 일의 이름 — "켜고"·"켠다", "바꾸고"·"바꾼다"·"바꿨다" 가 같다."""
    stem = _VERB.sub("", token) or token[:1]
    return edit_words.loose(stem) if len(stem) == 1 else stem[0] + edit_words.loose(stem[1])


def _is_act(word: str, about: Sequence[str]) -> bool:
    if word == "재고":  # "낮에 재고" 는 재는 일이고 "재고 5개" 는 물건이다
        return bool(about) and re.search(r"(?:에|을|를|로)\Z", about[-1]) is not None
    return word not in _NOT_VERB


def is_verb(word: str) -> bool:
    """이어지거나 끝맺은 일의 꼴인가 — "살펴"·"보고"(광고·창고는 아니다)."""
    bare = word.rstrip(".,")
    linked = _VERB.search(word) or re.search(r"[가-힣][아어여펴려쳐]\Z", bare)
    return bare not in _NOT_VERB and bool(linked)


@lru_cache(maxsize=256)
def acts(text: str) -> tuple[Act, ...]:
    out: list[Act] = []
    for sentence in _SENTENCE.split(text):
        about: list[str] = []
        for token in _DENIED.sub(r"\1지않\2", sentence).split():
            bare = token.rstrip(".,")
            if bare.endswith("지않"):
                out.append(Act(_key(bare[:-2] + "고"), True, _heads(about), _topic(about)))
                about = []
            elif _VERB.search(token) and len(bare) >= 2 and _is_act(bare, about):
                out.append(Act(_key(bare), False, _heads(about), _topic(about)))
                about = []
            else:
                about.append(token)
    return tuple(out)


def _heads(tokens: Sequence[str]) -> frozenset[str]:
    return frozenset(edit_words.head(claims.stem(t)) for t in tokens if re.match(r"[가-힣\d]", t))


def _topic(tokens: Sequence[str]) -> str:
    found = (t for t in tokens if re.search(r"[가-힣]{2,}(?:은|는|이|가)\Z", t))
    return edit_words.head(claims.stem(next(found, ""))) if tokens else ""


def _crossed(was: dict, now: dict) -> bool:
    """같은 이름 둘에 딸린 말이 서로 바뀌었는가."""
    both = [k for k in was if k in now]
    for i, u in enumerate(both):
        for v in both[i + 1 :]:
            kept = len(now[u] & was[u]) + len(now[v] & was[v])
            if len(now[u] & was[v]) + len(now[v] & was[u]) > kept:
                return True
    return False


def swapped(before: str, after: str) -> bool:
    """두 일의 대상·조건이 서로 바뀌었는가 — "넘으면 끊고 아래면 켠다" → "넘으면 켜고 "
    "아래면 끊는다".
    일과 대상이 함께 자리를 옮긴 것은 같은 말이다."""

    pairs = {(m[1], m[2]) for m in _THAN.finditer(before)}
    if any((m[2], m[1]) in pairs for m in _THAN.finditer(after)):
        return True

    def once(rows: list[tuple]) -> dict:
        found: dict = {}
        for name, words in rows:
            found.setdefault(name, []).append(words)
        return {k: v[0] for k, v in found.items() if k and len(v) == 1}

    def verbs(text: str) -> dict:
        return once([((a.key, a.denied), a.about) for a in acts(text)])

    def topics(text: str) -> dict:  # "소음은 낮에 재고 진동은 밤에 잰다" — 같은 일을 두 번 말한 글
        return once(
            [
                (a.topic, (a.about - {a.topic}) | {f"{a.key} {a.denied}"})
                for a in acts(text)
                if a.topic
            ]
        )

    return _crossed(verbs(before), verbs(after)) or _crossed(topics(before), topics(after))


# "균열은 조사하지 않았다" → "균열은 없었다" — 하지 않은 것과 없는 것은 다르다
_UNDONE = re.compile(r"([가-힣]{2,}?)(?:하|되)?지\s*(?:는\s*)?(?:않|못)")
_NONE = re.compile(r"(?<![가-힣])없(?=[었다음는고으])")


_NEVER = re.compile(r"([가-힣]{2,})(한|된)\s+적(?:은|이|도)?\s+없")


def undone(text: str) -> str:
    """ "조사한 적이 없다" 를 "조사하지 않다" 꼴로 — 같은 부정이다."""
    return _NEVER.sub(lambda m: f"{m[1]}{'하' if m[2] == '한' else '되'}지 않", text)


def vanished(sentence: str, source: str) -> bool:
    """원문은 하지 않았다고 했을 뿐인데 없다고 썼는가. "조사가 없었다" 는 같다."""
    skipped = [m[1] for m in _UNDONE.finditer(source)]
    none = _NONE.search(sentence)
    if none is None or not skipped or _NONE.search(source):
        return False
    return not any(w in sentence[: none.start()] for w in skipped)


# ── 2. 때 ─────────────────────────────────────────────────
_DOING = re.compile(
    r"([가-힣]{2,}?)(?:하고|되고|고)\s*있|([가-힣]{2,})\s*중(?=이다|이며|임|입니다|인\s"
    r"|[.,;)]|\s*$)"
)
_NOW = re.compile(r"[가-힣]다[.]?\Z")


def begun(sentence: str, source: str) -> list[str]:
    """앞으로 할 일("시험할 계획")을 하고 있는 일("시험 중")로 썼는가."""
    src = edit_tense.clauses(source, True)
    out = []
    for m in _DOING.finditer(sentence):
        word = m[1] or m[2]
        having = [c for c in src if word in c.tight or edit_words.head(word) in c.heads]
        if having and all(c.tense == "plan" for c in having):
            out.append(m[0].strip())
    for c in edit_tense.clauses(sentence, True):
        # "작년에 벽을 칠했다. 올해는 바닥을 칠할 예정이다" → "올해는 바닥을 칠했다"
        if c.tense == "done" and edit_tense.nearest(c.text, src) == {"plan"}:
            last = c.text.split()[-1]
            if any(t[0] == last[0] for p in src if p.tense == "plan" for t in p.text.split()):
                out.append(last)
    return list(dict.fromkeys(out))


def reopened(sentence: str, source: str) -> list[str]:
    """이미 한 일("바꾸었다")을 지금 하는 일("바꾼다")로 썼는가."""

    def finals(text: str) -> list[str]:
        return [t for s in _SENTENCE.split(text) if (t := s.split()[-1:] and s.split()[-1])]

    def told(token: str) -> bool:
        return _NOW.search(token) is not None and not edit_tense.is_past(token)

    past = {_key(t.rstrip(".")) for t in source.split() if edit_tense.is_past(t)}
    present = {_key(t.rstrip(".")) for t in source.split() if told(t)}
    return [t for t in finals(sentence) if told(t) and _key(t.rstrip(".")) in past - present]


# ── 3. 세는 단위 ───────────────────────────────────────────
_COUNTS = frozenset("곳 개 건 종".split())
_SITE = re.compile(
    r"역(?![할량시])|노선|구간|기관|지점|현장|시설|부서|대학|건물|지역|도시|정거장|승강장"
    r"|기지|사업소|사업장"
    r"|지사|본부|터널|교량|출입구|입구|출구|통로|장소|거점|매장|점포|병원|학교|공장|센터|곳|군데"
)


def recounted(sentence: str, pool: Sequence[str]) -> list[str]:
    """수는 같은데 세는 것이 달라졌는가 — "1,150개" → "1,150곳", "200건" → "200개". "다섯 곳" 과
    "다섯 개 역" 은 같다."""
    given = [(m, t) for t in pool for m in edit_measures.measures(t)]
    out = []
    for m in edit_measures.measures(sentence):
        near = [(k, t) for k, t in given if k.raw == m.raw and k.unit in _COUNTS]
        if m.unit not in _COUNTS or not near or any(k.unit == m.unit for k, _ in near):
            continue
        if not any(
            {k.unit, m.unit} == {"곳", "개"}
            and (_at_site(t, k) if k.unit == "개" else _at_site(sentence, m))
            for k, t in near
        ):
            out.append(m.shown)
    return out


_LOOSE = re.compile(r"(?:모두|총|약|각각|합쳐|전체|나머지)\Z")


def _at_site(text: str, m: edit_measures.Measure) -> bool:
    """**세는 것**이 장소인가 — 바로 뒤에 이어진 이름("5개 역")이거나 바로 앞의 말("지점 5개")이다.
    가까이에 장소 말이 있다는 것만으로는 아니다("승강장 조명 1,150개")."""
    after = re.match(r"(?:의)?\s+([가-힣]+)", text[m.end : m.end + 20])
    if after and _SITE.search(claims.stem(after[1])):
        return True
    words = [w for w in text[max(0, m.start - 30) : m.start].split() if not _LOOSE.search(w)]
    if not words or re.search(r"(?:에|에서|로)\Z|[.,]\Z", words[-1]):
        return False
    last = claims.stem(words[-1])
    return any(s.end() == len(last) for s in _SITE.finditer(last))


_WORDS = dict(zip("두 세 네 다섯 여섯 일곱 여덟 아홉 열".split(), range(2, 11), strict=True))
_SPELLED = re.compile(rf"(?<![가-힣])({'|'.join(_WORDS)})\s+([가-힣]{{1,8}})")


def spelled(text: str) -> str:
    """단위 없이 센 말의 다른 표기 — "두 역" 이 있으면 "두 곳"·"2개 역" 도 있는 수다."""
    out: list[str] = []
    for m in _SPELLED.finditer(text):
        if edit_measures.measures(m[0]):
            continue
        units = ("곳", "개소", "개") if _SITE.match(m[2]) else ("개", "명", "대")
        out += [f"{n} {u}" for u in units for n in (m[1], _WORDS[m[1]])]
    return ", ".join(out)


# ── 4. 늘어놓은 것의 수 ─────────────────────────────────────
_JOINED = re.compile(r"[가-힣\d)][과와]\Z|,\Z|\A(?:및|그리고)\Z")
_NOT_JOIN = re.compile(r"(?:결과|효과|초과|통과|경과|성과|부과|투과|여과|사과|학과)\Z")
_GAP = 3  # 이은 말 사이에 놓일 수 있는 말의 수
_SHARE = re.compile(r"각각|각\s|씩")


@lru_cache(maxsize=256)
def tallies(text: str) -> frozenset[Fraction]:
    """원문이 늘어놓은 것을 센 값 — "봄과 가을" 은 2, "상행 두 번, 하행 세 번" 은 5."""
    out: set[Fraction] = set()
    for sentence in _SENTENCE.split(text):
        words = sentence.split()
        runs: list[int] = []
        last = None
        for i, w in enumerate(words[:-1]):
            inside = len(re.findall(r"[가-힣\d][·ㆍ/](?=[가-힣])", w))
            joins = inside + bool(_JOINED.search(w) and not _NOT_JOIN.search(w))
            if not joins:
                continue
            if last is not None and i - last <= _GAP:
                runs[-1] += joins
            else:
                runs.append(joins)
            last = i
        listed = {Fraction(n + 1) for n in runs}
        steps = sum(1 for a in acts(sentence))
        found = [m for m in edit_measures.measures(sentence) if m.unit]
        out |= listed | ({Fraction(steps)} if steps > 1 else set())
        for unit in {m.unit for m in found}:
            same = [m.raw for m in found if m.unit == unit]
            if len(same) > 1:
                out.add(sum(same, Fraction(0)))
        if _SHARE.search(sentence):
            out |= {n * m.raw for n in listed for m in found}
    return frozenset(out)


# ── 5. 조건의 꼴 ───────────────────────────────────────────
_NUM = r"\d+(?:,\d{3})*(?:\.\d+)?"
_VALUE = rf"{_NUM}\s*[A-Za-z%°℃㎜㎝㎞㎏㎡㎥/가-힣]{{0,4}}?"
_DEGREE = re.compile(rf"({_NUM})\s*(?:℃|°C)")
_SIDE = re.compile(rf"({_VALUE})\s*(위|아래|밑)(?=로|에|이|면|\s|[.,]|$)")
_THAN_IT = re.compile(
    r"그보다\s*(?:더\s*)?(?:(크|큰|클|많|길|긴|높|넓|깊|빠)|(?=작|적|짧|낮|좁|얕|느))"
)


def conditions(text: str) -> str:
    """조건을 한 꼴로 — "5도 아래" → "5도 미만", "그보다 크면" → "(앞의 수) 초과 …"."""
    text = _DEGREE.sub(r"\1도", text)
    text = _SIDE.sub(lambda m: f"{m[1]} {'초과' if m[2] == '위' else '미만'} ", text)

    def it(m: re.Match[str]) -> str:
        before = [x for x in edit_measures.measures(text) if x.end <= m.start()]
        if not before:
            return m[0]
        return f"{before[-1].shown} {'초과 ' + m[1] if m[1] else '미만 '}"

    return _THAN_IT.sub(it, text)


_UNTIL = re.compile(r"[가-힣]{0,2}?\s*까지")  # "5권까지" — 모르는 단위
_FROM = re.compile(r"부터|에서|~")
_HELD_BEFORE = re.compile(r"최대|한도|상한|능력|용량|많아야|길어야|~\s*$")
# 앞의 두 조각이 겹쳐 되돌아가며 맞춘다 — 수 바로 뒤 짧은 조각(14자)에만 쓰고 긴 글에는 쓰지 않는다
_HELD_AFTER = re.compile(
    r"[가-힣]{0,2}?\s*(?:까지|이하|이내|미만|내(?=[에로\s])|안(?=[에으\s])|말(?![가-힣])|이\s*한도"
    r"|[가-힣]*\s*(?:한도|목표|완료|이전|전에|넘지|못))"
)


def until(before: str, after: str) -> list[str]:
    """ "200건까지"·"2029년까지" 의 끝이 사라지거나 새로 붙었는가. "3월부터 5월까지" 는 "
    "범위라 뺀다."""

    def ends(text: str) -> tuple[dict, dict]:
        held, free = {}, {}
        for m in edit_measures.measures(text):
            head, tail = text[max(0, m.start - 14) : m.start], text[m.end : m.end + 14]
            key = (m.value, m.unit)
            if _UNTIL.match(tail):
                if not _FROM.search(head):
                    held[key] = f"{m.shown}까지"
            elif not (_HELD_BEFORE.search(head + m.shown) or _HELD_AFTER.match(tail)):
                free[key] = m.shown
        return held, free

    (held_a, free_a), (held_b, free_b) = ends(before), ends(after)
    out = [v for k, v in held_a.items() if k in free_b and k not in held_b]
    return out + [v for k, v in held_b.items() if k in free_a and k not in held_a]


# ── 6. 한정과 정도 ─────────────────────────────────────────
_ONLY = re.compile(r"([가-힣\d]*[가-힣])만(?:으로|을|은|이|의)?(?=[\s,.]|$)")
_NOT_ONLY = re.compile(r"(?:지|까지|[미불다그비자오십백천수몇])\Z")
_AMOUNT = re.compile(
    r"상당수|대다수|대부분|과반|태반|(?<![가-힣])가장\s+[가-힣]+|(?<![가-힣])전국(?![가-힣]{2})"
)


def unlimited(before: str, after: str) -> list[str]:
    """같은 말에 붙은 "만" 이 떨어지거나 새로 붙었는가 — "주말에만" ↔ "주말에"."""
    out = []
    for here, there in ((before, after), (after, before)):
        for m in _ONLY.finditer(here):
            word = m[1]
            if len(word) < 2 or _NOT_ONLY.search(word):
                continue
            stem = re.escape(word)
            spots = list(re.finditer(rf"(?<![가-힣]){stem}(\S{{0,3}})", there))
            if spots and not any(re.match(r"(?:으?로|에|에서)?(?:만|뿐|밖)", s[1]) for s in spots):
                out.append(m[0])
    return list(dict.fromkeys(out))


def amounts(sentence: str, pool: Sequence[str]) -> list[str]:
    """얼마나 많은지·으뜸인지를 말하는 말 가운데 허용 글에 없는 것."""
    tight = claims.squash(" ".join(pool))
    return [m[0] for m in _AMOUNT.finditer(sentence) if claims.squash(m[0][:3]) not in tight]
