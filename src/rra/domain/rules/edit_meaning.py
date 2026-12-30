"""뜻이 거꾸로 되었거나 없던 주장이 붙었는가 (ADR 0134) — 순수 함수.

`flipped` 는 같은 대상의 방향이 반대로 된 것("환기량을 "
"늘린다" → "환기량을 줄인다"), 하지 않는다던 일을
한다고 쓴 것, 맞짝 말이 바뀐 것(상반기 → 하반기)을 찾는다. 대상까지 같을 때만 뒤집힘으로 보고,
나머지는 알림(`negation`·`turned`·`hedge_lost`)으로 남긴다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from functools import lru_cache

from rra.domain.rules import edit_measures, edit_words
from rra.domain.rules import invented_claims as claims

# ── 1. 방향 ───────────────────────────────────────────────
# (갈래, 올라가는 쪽, 내려가는 쪽). 앞이 맞으면 그 갈래다.
_SCALES: tuple[tuple[str, str, str], ...] = (
    (
        "amount",
        r"늘[리려어린립릴었]|늘(?=[고며])|높이|높여|높인|높일|높임|높아지|높아져|높아진"
        r"|증가|증대|증원|상승|확대|커지|커져|커진|길어지|많아지",
        r"줄[이여어인일임었였]|줄(?=[고며])|낮추|낮춰|낮춘|낮출|낮춤|낮아지|낮아져|낮아진"
        r"|감소|감축|하락|축소|절감|저감|단축|작아지|짧아지|적어지",
    ),
    ("force", r"강화", r"완화|약화"),
    ("better", r"개선|향상|호전", r"악화|저하|나빠"),
    (
        "high",
        r"높다|높은|높아|높고|높음|높으|높습|높게",
        r"낮다|낮은|낮아|낮고|낮음|낮으|낮습|낮게|저조",
    ),
    (
        "long",
        r"길다|길고|긴(?![가-힣])|길어|길며|김(?![가-힣])|깁니|오래|오랜|장시간",
        r"짧|잠깐|금방|단시간",
    ),
    ("open", r"열(?=[어고면며리려린림릴지])|열었|연다|여는(?![가-힣])|엽니|개방", r"닫|폐쇄"),
    ("danger", r"위험(?=[하한할해])", r"안전(?=[하한할해])"),
    ("enough", r"충분", r"부족|모자라"),
    ("strong", r"강(?=[하한할해])", r"약(?=[하한할해])"),
    ("price", r"비싸|비싼", r"싸다|싸고|싸며|싼(?![가-힣])|저렴"),
    ("often", r"자주|잦|빈번", r"가끔|드물|드문|이따금"),
    (
        "stop",
        r"멈추|멈춘|멈춤|멈출|멈춰|중단|정지",
        r"계속(?:한다|합니다|하고|하며|함|된다|됩니다|됨|한(?![가-힣]))|재개",
    ),
    (
        "big",
        r"크다|크고|큰|커(?![가-힣])|큼|크며|큽니|커서|크므",
        r"작다|작고|작은|작아|작음|작으|작습|적다|적고|적은|적어|적음",
    ),
    ("many", r"많", r"적다|적고|적은|적어|적음|적으|적습|드물"),
    ("fast", r"빠르|빨라|빠름|빠른|빨리", r"느리|느려|느림|느린|더디|늦"),
    ("wide", r"넓", r"좁"),
    ("like", r"좋아하|좋아한|선호", r"꺼리|꺼려|꺼린|싫어|기피"),
    ("full", r"가득|꽉", r"비어|비었|빈(?![가-힣])"),
    ("wet", r"젖", r"마른|말라|건조"),
    ("thick", r"두껍|두꺼", r"얇"),
    ("deep", r"깊", r"얕"),
    ("heavy", r"무겁|무거", r"가볍|가벼"),
    ("bright", r"밝", r"어둡|어두"),
    ("hot", r"뜨겁|뜨거", r"차갑|차가"),
    ("easy", r"쉽|쉬[운워]|용이", r"어렵|어려|곤란"),
    ("good", r"좋", r"나쁘|나쁨|나쁜|나빠"),
    ("exist", r"있", r"없"),
    ("possible", r"가능", r"불가"),
)
_SCALE_AT = [(n, re.compile(rf"\A(?:{u})"), re.compile(rf"\A(?:{d})")) for n, u, d in _SCALES]
_ADVERB = frozenset(
    "더 더욱 크게 많이 점점 점차 연 매우 아주 가장 상당히 대폭 꾸준히 다소 훨씬 계속".split()
)
_AIM = re.compile(
    r"(?:기\s*위|고자|도록|려고|려면|어야|아야|여야|해야|[가-힣]\s*필요|[할릴일출]\s*수)"
)
_DENY = re.compile(
    r"\A[가-힣]{0,3}지\s*(?:는\s*|도\s*)?(?:않|못|말|아니)|\A[가-힣]{0,2}\s*(?:금지|불가)"
    r"|\A[가-힣]?\s*대신"
)
_NOT_OBJECT = frozenset(
    "수 것 바 때 데 줄 점 등 및 이 그 이를 이는 이에 경우 때문 위해 있어".split()
)


def _object(words: list[str], at: int) -> str:
    """그 말의 대상 — 바로 앞의 말(부사는 건너뛴다)."""
    for w in reversed(words[max(0, at - 3) : at]):
        bare = claims.stem(w)
        if w in _ADVERB or bare in _ADVERB:
            continue
        return "" if bare in _NOT_OBJECT or (len(bare) < 2 and bare == w) else bare
    return ""


@lru_cache(maxsize=256)
def _directions(text: str) -> list[tuple[str, str, int, bool]]:
    """(대상, 갈래, 방향, '~하기 위해' 같은 바람인가)."""
    out = []
    for clause in re.split(r"[.!?;,]\s+|\n", text):
        words = clause.split()
        for i, w in enumerate(words):
            tail = " ".join(words[i : i + 3])
            for name, up, down in _SCALE_AT:
                sign = 1 if up.match(w) else -1 if down.match(w) else 0
                if not sign:
                    continue
                things = [_object(words, i)]
                if (ord(w[-1]) - 0xAC00) % 28 == 4 and i + 1 < len(words):  # "더 얇은 옷자락"
                    things.append(claims.stem(words[i + 1]))
                after = re.sub(r"\A(?:불가|[가-힣]{1,2})", "", tail)
                if name not in ("exist", "possible") and _DENY.match(after):
                    sign = -sign
                aim = _AIM.search(tail) is not None
                out += [(o, name, sign, aim) for o in things if o and o not in _NOT_OBJECT]
    return out


def poles(text: str) -> set[tuple[str, int]]:
    """글에 든 방향 — (갈래, 방향). 대상을 보지 않는다. 짧은 구절끼리 견줄 때 쓴다."""
    words = text.split()
    out = set()
    for i, w in enumerate(words):
        after = re.sub(r"\A(?:불가|[가-힣]{1,2})", "", " ".join(words[i : i + 3]))
        for name, up, down in _SCALE_AT:
            sign = 1 if up.match(w) else -1 if down.match(w) else 0
            if sign:
                denied = name not in ("exist", "possible") and _DENY.match(after)
                out.add((name, -sign if denied else sign))
    return out


def opposed(a: str, b: str) -> bool:
    """맞짝 말이 서로 바뀌었는가 — "오전" ↔ "오후"."""
    pairs = [*_OPPOSITES, *((y, x) for x, y in _OPPOSITES)]
    return any(x in a and y in b and y not in a and x not in b for x, y in pairs)


def _same_thing(a: str, b: str) -> bool:
    return a == b or a.endswith(b) or b.endswith(a)


# ── 2. 부정 ───────────────────────────────────────────────
_NOT_DO = re.compile(r"([가-힣]{2,}?)\s*(?:하|되)지\s*(?:는\s*|도\s*)?(?:않|아니|못|말)")
_BAN = re.compile(r"([가-힣]{2,})\s*(?:금지|불가)")
_NEGATIVE = r"지\s*(?:는\s*|도\s*)?(?:않|아니|못|말)|금지|불가|제외|불허|중단"
NEGATION = re.compile(
    r"지\s*(?:는\s*|도\s*)?(?:않|못|아니|말)|않(?=[는은을고으아음습])|없|못\s*(?=하|한|했"
    r"|해)|불가|불필요|금지|제외"
    r"|아니(?=[다며라고])|아닌|(?<![가-힣])안\s+(?=되|된|하|한)|어렵|어려[운워움]|곤란|불허"
    r"|부재|미(?=흡|비)"
)
_DO = r"(?:하(?!지)|되(?!지)|한|된|할|될|함|됨|해|했|됐|합|됩)"

# ── 3. 맞짝 말 ────────────────────────────────────────────
_OPPOSITES = [
    tuple(p.split("/"))
    for p in (
        "상반기/하반기 오전/오후 주간/야간 낮/밤 평일/휴일 평일/주말 상행/하행 내부/외부 "
        "실내/실외 국내/국외 "
        "국내/해외 상부/하부 좌측/우측 여름/겨울 여름철/겨울철 봄/가을 유선/무선 정기/수시 "
        "의무/자율 필수/선택 "
        "수동/자동 입구/출구 승차/하차 도착/출발 지상/지하 최대/최소 찬성/반대 허용/금지 "
        "포함/제외 직영/위탁 "
        "상승/하강 수입/지출 초과/미달 이전/이후 사전/사후 직접/간접 단기/장기 성공/실패 "
        "시작/종료 켜/끄 켜/꺼 가동/정지 먼저/나중 앞쪽/뒤쪽 앞면/뒷면 앞부분/뒷부분 앞문/뒷문 "
        "앞칸/뒤칸 앞에/뒤에 앞의/뒤의 앞바퀴/뒷바퀴 왼쪽/오른쪽 위쪽/아래쪽 전방/후방 전반/후반 "
        "유인/무인 유료/무료 유상/무상 유해/무해"
    ).split()
]
# 할 수 있다·없다 — (말, 할 수 있는가)
_CAN = (
    (re.compile(r"([가-힣]+)\s+수(?:가|는|도)?\s*있"), True),
    (re.compile(r"([가-힣]+)\s+수(?:가|는|도)?\s*없"), False),
    (re.compile(r"([가-힣]+)기(?:가|는|도|에)?\s*(?:쉽|쉬[운워]|용이)"), True),
    (re.compile(r"([가-힣]+)기(?:가|는|도|에)?\s*(?:어렵|어려|힘들|곤란)"), False),
    (re.compile(r"([가-힣]+)지\s*못"), False),
)
_THAN = re.compile(r"([가-힣]+)보다\s+(?:더\s+)?([가-힣]+)")


_YEARS = {
    "작년": -1,
    "지난해": -1,
    "전년": -1,
    "재작년": -2,
    "올해": 0,
    "금년": 0,
    "내년": 1,
    "후년": 2,
}


# ── 전·후 ─────────────────────────────────────────────────
_WHEN = re.compile(r"(전|직전|이전|후|직후|이후|뒤|다음)(?:에|에는|에도|에야|의|까지|부터)?[.,]?\Z")
# "전 구간"·"전 직원" 의 "전" 은 모두라는 말이다
_WHOLE = re.compile(r"구간|직원|역|노선|차량|과정|설비|부서|기간|시설|호선|공정|분야")


def _orders(text: str) -> list[tuple[str, bool, frozenset[str]]]:
    """(기준이 되는 말, 그보다 앞인가, 그때 하는 일의 말들)."""
    out = []
    for part in re.split(r"[.!?;]\s+|\n", text):
        words = part.split()
        for i, w in enumerate(words[1:], 1):
            m = _WHEN.match(w)
            if not m or (w == "전" and i + 1 < len(words) and _WHOLE.match(words[i + 1])):
                continue
            prev = words[i - 1]
            if m[1] == "다음" and (ord(prev[-1]) - 0xAC00) % 28 != 4:
                continue
            act = frozenset(_act(x) for x in words[i + 1 :])
            out.append((_act(prev), m[1].endswith("전"), act))
    return out


def _act(word: str) -> str:
    """활용을 뗀 앞머리 — "넣은"·"넣는다" 가 같다."""
    bare = re.sub(r"[.,]\Z", "", word)
    return edit_words.root(re.sub(r"(?<=[가-힣])(?:은|는다|는|을|를|기|고|다)\Z", "", bare))


_ALONE = re.compile(r"(?=(?<!\S)(\S+) (전|후|뒤) (\S+))")


def _order_flipped(sentence: str, source: str) -> bool:
    """전과 후가 바뀌었는가 — 같은 일의 전 ↔ 후, 또는 두 일의 차례가 서로 바뀜. "출발하기 전에
    점검한다" 와 "점검한 뒤 출발한다" 는 같은 말이다."""
    for m in _ALONE.finditer(sentence):  # "작업 전 구간" → "작업 후 구간" — 앞뒤 말이 그대로다
        turned = ("후", "뒤") if m[2] == "전" else ("전",)
        if any(f"{m[1]} {w} {m[3]}" in source for w in turned):
            return True
    was = _orders(source)
    for key, before, act in _orders(sentence):
        same = [b for k, b, _ in was if k == key]
        if same and before not in same:
            return True
        if not same and any(
            b == before and k in act and key in rest and k != key for k, b, rest in was
        ):
            return True
    return False


# ── 부정하는 앞가지 ────────────────────────────────────────
_PREFIXED = re.compile(r"(?<![가-힣])[부불미비무]([가-힣]{2,})")


def _prefix_flipped(sentence: str, source: str, pool: str) -> bool:
    """ "정확하다" ↔ "부정확하다", "완료" ↔ "미완료". "이수하지 않은" → "미이수" 는 같은 말이다."""
    for here, there in ((sentence, source), (source, sentence)):
        for m in _PREFIXED.finditer(here):
            rest = re.sub(r"(?<=[가-힣]{2})(?:하|한|할|함|해|히|적|자).*\Z", "", claims.stem(m[1]))
            if len(rest) < 2 or _has(m[0][0] + rest, there):
                continue
            if here is sentence and _has(m[0][0] + rest, pool):
                continue
            bare = [x for x in re.finditer(rf"(?<![가-힣]){rest}[^.,]{{0,8}}", there)]
            if bare and not any(NEGATION.search(x[0]) for x in bare) and not _has(rest, here):
                return True
    return False


def _years(text: str) -> set[int]:
    return {n for w, n in _YEARS.items() if _has(w, text)}


def _abilities(text: str) -> set[tuple[str, bool]]:
    out = set()
    for pattern, can in _CAN:
        for m in pattern.finditer(text):
            verb = re.sub(r"(?<=[가-힣])을\Z", "", m[1])  # "찾을 수" → "찾"
            verb = verb[:-1] + edit_words.loose(verb[-1])
            out.add((re.sub(r"(?<=[가-힣]{2})[하되]\Z", "", verb), can))
    return out


def _has(word: str, text: str) -> bool:
    return re.search(rf"(?<![가-힣]){word}", text) is not None


# 얼마나 많은가 — 한쪽을 다른 쪽으로 바꾸면 다른 사실이다
_MOST = re.compile(r"대부분|대다수|과반|태반|상당수|전부|(?<![가-힣])모두(?![가-힣])")
_SOME = re.compile(r"(?<![가-힣])(?:일부|소수|극소수)")
_ON_OFF = (r"켜|켠|켤|켭|가동|작동", r"꺼|끄|끈|끌|끕|정지|멈")


@lru_cache(maxsize=256)
def _effects(text: str) -> list[tuple[edit_measures.Measure, str, int]]:
    """수마다 그 뒤에 처음 나오는 방향 — "1.2m 이상이면 켜지고, 0.5m 미만이면 꺼진다"."""
    found = edit_measures.measures(text)
    out = []
    for i, m in enumerate(found):
        end = found[i + 1].start if i + 1 < len(found) else len(text)
        for w in re.split(r"[.!?]\s", text[m.end : end])[0].split():
            scales = [("on", re.compile(_ON_OFF[0]), re.compile(_ON_OFF[1])), *_SCALE_AT]
            hit = next(((n, 1 if u.match(w) else -1) for n, u, d in scales
                        if u.match(w) or d.match(w)), None)  # fmt: skip
            if hit and hit[0] not in ("exist", "possible"):
                out.append((m, *hit))
                break
    return out


def _swapped(sentence: str, source: str) -> bool:
    """수에 따르는 동작이 서로 바뀌었는가."""
    was = _effects(source)
    for m, scale, sign in _effects(sentence):
        signs = {
            s
            for k, n, s in was
            if n == scale and k.value == m.value and edit_measures.same_unit(k.unit, m.unit)
        }
        if signs == {-sign} and any(n == scale and s == sign for _, n, s in was):
            return True
    return False


def flipped(sentence: str, source: str, rest: Sequence[str] = ()) -> bool:
    """같은 대상을 반대로 말하는가."""
    return bool(flip_reason(sentence, source, rest))


def flip_reason(sentence: str, source: str, rest: Sequence[str] = ()) -> str:
    """반대로 말한다고 본 까닭(없으면 빈 글) — 편집 화면은 까닭에 따라 확실한지를 가린다."""
    was = _directions(source)
    now = _directions(sentence)
    for obj, scale, sign, aim in now:
        mine = [(s, a) for o, n, s, a in was if n == scale and _same_thing(o, obj)]
        if not mine or any(s == sign for s, _ in mine):
            continue
        if any(n == scale and s != sign and _same_thing(o, obj) for o, n, s, _ in now):
            continue  # 두 쪽을 다 말하는 문장
        if aim and not any(a for _, a in mine):
            continue  # "낮다" 를 "높이기 위해" 로 풀어 쓴 것
        return "direction"
    did = _BAN.sub(
        " ", re.sub(r"[가-힣]+지\s*(?:는\s*|도\s*)?(?:않|아니|못|말)[가-힣]*", " ", source)
    )
    for pattern in (_NOT_DO, _BAN):
        for m in pattern.finditer(source):
            stem = claims.stem(m[1])
            if len(stem) < 2 or re.search(rf"{stem}\s*{_DO}", did):
                continue
            for hit in re.finditer(rf"{stem}(?:을|를|이|가)?\s*{_DO}", sentence):
                if not re.search(_NEGATIVE, sentence[hit.start() : hit.end() + 10]):
                    return "done"
    here, there = _years(sentence), _years(source)
    if there and here - there - _years(" ".join(rest)) and not here & there:
        return "year"
    for a, b in ((_MOST, _SOME), (_SOME, _MOST)):
        if a.search(sentence) and b.search(source) and not a.search(source):
            if not b.search(sentence):
                return "most"
    if _swapped(sentence, source) or _order_flipped(sentence, source):
        return "effect" if _swapped(sentence, source) else "order"
    if _prefix_flipped(sentence, source, " ".join([source, *rest])):
        return "prefix"
    affirmed = claims.squash(did)
    for m in _NOT_DO.finditer(sentence):  # "점검한다" → "점검하지 않는다"
        stem = claims.stem(m[1])
        if len(stem) >= 2 and re.search(
            rf"{stem}(?:한다|합니다|함(?![가-힣])|하고|하며|하여|해)", affirmed
        ):
            ends = re.match(r"[는은]?\s*(?:다|습니다|음)?\s*[.!]?\s*\Z", sentence[m.end() :])
            if ends and not any(claims.stem(n[1]) == stem for n in _NOT_DO.finditer(source)):
                return "denied"
    could, can = _abilities(source), _abilities(sentence)
    if any((v, not yes) in could and not {(v, yes)} & could for v, yes in can):
        if not any((v, not yes) in can for v, yes in can):
            return "able"
    pool = " ".join([source, *rest])
    for a, b in _OPPOSITES:
        for here, there in ((a, b), (b, a)):
            if (
                _has(here, sentence)
                and not _has(here, pool)
                and _has(there, source)
                and not _has(there, sentence)
            ):
                return "opposite"
    compared = {(claims.stem(a), claims.stem(b)) for a, b in _THAN.findall(source)}
    turned = any((claims.stem(b), claims.stem(a)) in compared for a, b in _THAN.findall(sentence))
    return "than" if turned else ""


def negation(before: str, after: str) -> bool:
    """부정하는 말이 줄었거나, 원문에서 하던 일을 하지 않는다고 썼는가."""
    if len(NEGATION.findall(before)) > len(NEGATION.findall(after)):
        return True
    known = claims.squash(before)
    denied = {m[1] for m in _NOT_DO.finditer(before)}
    for m in re.finditer(r"([가-힣]{2,}?)(?:하|되)?지\s*(?:않(?!은)|아니|못(?!한\s)|말)", after):
        stem = m[1]
        if stem in known and stem not in denied and not re.search(rf"{stem}(?:하|되)?지", known):
            return True
    return False


_UP = re.compile(r"증가|늘[리려어린]|높[이여인]|상승|향상|확대|강화")
_DOWN = re.compile(r"감소|줄[이여어인]|낮[추춰춘]|하락|저하|축소|완화|단축|절감")
_KEPT = re.compile(r"[가-힣]+지\s*(?:않|못|말)[가-힣]*")  # "줄이지 않는다" 는 방향이 아니다
_HEDGE = re.compile(r"수\s*있(?!는)|기대|예상|추정|가능성|전망|우려|것으로\s*보|듯")


_CAPACITY = re.compile(
    r"\d[^.!?,]{0,15}\s수\s*있"
)  # "120대를 세울 수 있다" 는 어림이 아니라 용량이다


def turned(before: str, after: str) -> bool:
    before, after = _KEPT.sub(" ", before), _KEPT.sub(" ", after)
    up, down = bool(_UP.search(before)), bool(_DOWN.search(before))
    return (up and not down and bool(_DOWN.search(after))) or (
        down and not up and bool(_UP.search(after))
    )


def hedge_lost(before: str, after: str) -> bool:
    before = _CAPACITY.sub(" ", before)
    return _HEDGE.search(before) is not None and _HEDGE.search(after) is None


# ── 4. 새로 붙은 주장 ──────────────────────────────────────
_STUDY = (
    r"(?:선행\s*연구|연구들|논문|보고서|문헌|백서|통계|설문|조사|전문가들?|학계|언론"
    r"|여러\s*연구|많은\s*연구)"
)
_CITED = re.compile(
    rf"[가-힣]*{_STUDY}[가-힣]{{0,3}}\s+[^.]{{0,40}}?"
    r"(?:입증|뒷받침|지적|밝[혀히]|보고[된되]|드러|알려|주장|권고|증명|나타났)"
    rf"|{_STUDY}\s*결과[가도]\s*(?:있|나왔)|알려져\s*있|널리\s*알려"
)
_PRAISE = re.compile(
    r"(?:국내|세계|업계|전국|아시아)(?:에서)?\s*(?:제일|으뜸|처음|최상|선두|정상급|일류)"
    r"|(?:국내|세계|업계|전국|아시아)(?:에서도?)?\s*가장|으뜸|독보|손꼽|타의\s*추종"
    r"|세계적|일류|압도적|획기적|비할\s*데|견줄\s*데"
)
# "철도시설기준에 따라" — 이름이 있는 기준·지침
_BY_RULE = re.compile(
    r"([가-힣]{2,}(?:기준|지침|규정|규칙|규격|고시|훈령|조례|표준))[에을를]?\s*(?:따라|따른"
    r"|따르|의해|의거|근거|맞춰|맞추|준하)"
)
_BODIES = (
    "국토부 산업부 과기부 환경부 행안부 고용부 노동부 교육부 기재부 복지부 국방부 감사원 "
    "코레일 기상청 "
    "소방청 경찰청 조달청 특허청 통계청 유네스코 국회"
).split()
_GROUPS = re.compile(r"[가-힣]{2,}(?:연합회|협회|학회|협의회|조합|재단|진흥원|공단)")
_ALIAS = {"코레일": "한국철도공사", "국토부": "국토교통부", "노동부": "고용노동부"}
_SURNAME = (
    "김이박최정강조윤장임한오서신권황안송류유전홍고문양손배백허남심노"
    "하곽성차주우구민진지엄채원천방공현함변염여추도소석선설마길"
)
_TITLED = re.compile(
    rf"(?<![가-힣])([{_SURNAME}][가-힣]{{2}})\s*(?:팀장|과장|부장|차장|실장|소장|처장"
    rf"|본부장|원장|센터장|대리|사원|"
    r"주임|기사|위원|대표|사장|이사|교수|박사|연구원|선임|책임|수석|기관사|역장|교관|강사"
    r"|감독|씨)(?![가-힣]{2})"
)
_NOT_NAME = re.compile(r"(?:팀|부|과|소|단|실|반|처|역|장|국|원|의|는|은|가|이|별|용)\Z")


_PARTNER = re.compile(
    r"(?:협력사|협력\s*업체|업체|제조사|회사|기업|기관)인\s+([가-힣A-Za-z0-9]{2,}?)"
    r"(?=[과와의이가은는을를에,]|\s|$)"
)
_DENIED = re.compile(r"(\S+)\s+([가-힣]{1,6})지\s*(?:는\s*|도\s*)?(?:않(?!도록|게)|못)")


def _stem(word: str) -> str:
    """끝 글자의 받침을 뗀다 — "들린"·"들리" 를 같은 줄기로."""
    code = ord(word[-1]) - 0xAC00
    return word[:-1] + chr(0xAC00 + code - code % 28) if 0 <= code < 11172 else word


def denied(sentence: str, source: str) -> bool:
    """같은 말에 붙은 부정이 떨어지거나 새로 붙었는가 — "다시 쓰지 않고" → "다시 쓴다". 앞말까지
    같고 한쪽은 부정만, 다른 쪽은 긍정만 할 때다."""

    if re.search(r"대신|밖에", source + sentence):  # "높이는 대신" = "높이지 않고"
        return False

    def told(text: str) -> tuple[set, set]:
        no = {(edit_words.head(m[1]), _stem(m[2])) for m in _DENIED.finditer(text)}
        plain = _DENIED.sub(" ", text)
        yes = set()
        words = plain.split()
        for a, b in zip(words, words[1:], strict=False):
            b = re.sub(r"[^가-힣]", "", b)
            yes |= {(edit_words.head(a), _stem(b[:n])) for n in range(1, len(b))}
        return no, yes

    no_a, yes_a = told(source)
    no_b, yes_b = told(sentence)
    lost = {x for x in no_a if x in yes_b and x not in no_b and x not in yes_a}
    made = {x for x in no_b if x in yes_a and x not in no_a and x not in yes_b}
    return bool(lost or made)


def cited(sentence: str, pool: Sequence[str]) -> list[str]:
    """허용 글에 없는 인용 꼴 가운데 공용 검사(`invented_claims`)가 보지 않는 것 — 출처가 되는 말만.
    그 말이 허용 글에 있으면 돌려준다: 버릴지는 부르는 쪽이 정한다."""
    tight = claims.squash(" ".join(pool))
    out = []
    for m in _CITED.finditer(sentence):
        if claims.squash(m[0]) not in tight:
            study = re.search(_STUDY, m[0])
            out.append(study[0] if study else m[0])
    return out


def praises(sentence: str, pool: Sequence[str]) -> list[str]:
    tight = claims.squash(" ".join(pool))
    return [m[0] for m in _PRAISE.finditer(sentence) if claims.squash(m[0]) not in tight]


def new_names(sentence: str, pool: Sequence[str]) -> str | None:
    """허용 글에 없는 기관·사람·기준 이름 — 공용 검사가 보지 않는 꼴."""
    text = " ".join(pool)
    tight = claims.squash(text)
    for m in _BY_RULE.finditer(sentence):
        if m[1] not in tight:
            return "law"
    if any(m[0] not in tight for m in _GROUPS.finditer(sentence)):
        return "org"
    for name in _BODIES:
        if _has(name, sentence) and name not in tight and _ALIAS.get(name, name) not in tight:
            return "org"
    if any(m[1] not in tight for m in _PARTNER.finditer(sentence)):
        return "org"
    for m in _TITLED.finditer(sentence):
        if m[1] not in tight and not _NOT_NAME.search(m[1]):
            return "person"
    return None


# ── 5. 뜻의 폭과 이음 — 의심일 뿐이다(견주는 AI 가 가린다) ───────────
_LIMIT = re.compile(
    r"(?<=까지)만|(?<=[가-힣])(?<![미지불다그비자오십백천수몇])만(?:으로|(?=[\s을이은의,.]))|(?<=[가-힣])뿐|(?<=[가-힣])밖에|(?<![가-힣])오직"
    r"|(?<![가-힣])(?:일부|주로|대체로|대부분|모든|모두|전체)(?![가-힣]{2})|에\s*(?:한해|한하|한정)"
)
_MUST = re.compile(r"[가-힣]야\s*(?:한다|합니다|함|하[며고는]|할)|의무|필수|반드시")
_SHOULD = re.compile(
    r"필요(?=\s*(?:가|성|하|함|[.,]|$))|바람직|권장|권고|좋겠|것이\s*좋|검토(?=\s*(?:한다|할|가|[.,]|$))"
)
_BECAUSE = re.compile(
    r"[가-힣]+(?:므로|기에|느라)(?=[\s,])|때문(?=[에이])|따라서|그래서|그러므로|이로\s*인해|로\s*인[해하한]"
    r"|덕분|탓(?=[에이])|그\s*결과|이에\s*따라|그에\s*따라|에\s*기인"
)
_ASIDE = re.compile(
    r"[가-힣]+(?:으면서도|면서도|않으면서|않고도)|[가-힣]+\s*없이|[가-힣]+\s*(?:위해|위하여|위한)|[가-힣]{2,}도록"
)


def limits(before: str, after: str) -> list[str]:
    """한정하는 말이 사라지거나 생겼는가 — 가장 가까운 원문 문장과 견준다."""
    if not before:
        return []

    def kinds(text: str) -> dict[str, str]:
        out = {}
        for m in _LIMIT.finditer(text):
            word = m[0]
            some = word in ("일부", "주로", "대체로", "대부분")
            whole = word in ("모든", "모두", "전체")
            out["some" if some else "all" if whole else "only"] = word
        return out

    a, b = kinds(before), kinds(after)
    return [w for k, w in {**a, **b}.items() if (k in a) != (k in b) and k != "all"]


def force(before: str, after: str) -> list[str]:
    """권하는 말과 해야 한다는 말이 서로 바뀌었는가."""
    must, should = _MUST.search(before), _SHOULD.search(before)
    now_must, now_should = _MUST.search(after), _SHOULD.search(after)
    if now_must and not must:
        return [now_must[0]]
    return [now_should[0]] if must and now_should and not now_must and not should else []


def causes(before: str, after: str) -> list[str]:
    """까닭으로 잇는 말이 새로 생겼는가."""
    return [] if _BECAUSE.search(before) else [m[0] for m in _BECAUSE.finditer(after)][:2]


def asides(before: str, after: str) -> list[str]:
    """목적·조건을 덧붙이는 말("~을 위해"·"~지 않으면서도")이 새로 생겼는가. 같은 앞말이 원문의
    목적이면("줄이고자" → "줄이기 위해") 아니다."""
    aims = _ASIDE.search(before) or re.search(r"고자|려고|려는", before)
    if aims:
        return []
    return [m[0] for m in _ASIDE.finditer(after)][:2]
