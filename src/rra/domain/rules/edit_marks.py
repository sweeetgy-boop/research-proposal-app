"""고친 문장의 판정 (ADR 0134·0145) — 버릴 것(`judge`)과 표시할 것(`marks`)을 가른다. 순수 함수.

- **버린다**: 허용 글(고른 문단 + 같은 칸의 글 + 그 문단의 근거 + 사용자의 요청) 어디에도 없는 수·
  기관·출처·사람 이름(법령·제품 이름과 인터넷 주소도 이것으로 본다)과, 글이 아닌 것(내부 표식·다른
  나라 글자).
- **표시한다**: 그 밖의 모두. 수·단위·짝·부정·조건·계획과 실적·기관·출처가 다른 것 가운데
  규칙이 알아보는 꼴은 **확실**하다.
  말투·표현·이음이 달라졌을 뿐인 것만 **의심**이다 — 의심은 견주는 AI 가 뜻이 같다고 하면 보이지
  않는다 (`edit_compare`). AI 는 확실한 표시를 지우지도, 문장을 버리지도 못한다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from rra.domain.rules import (
    edit_meaning,
    edit_measures,
    edit_names,
    edit_same,
    edit_swaps,
    edit_tense,
    edit_words,
    grounding,
)
from rra.domain.rules import invented_claims as claims
from rra.domain.rules.doc_refs import has_internal_id
from rra.domain.rules.foreign_script import foreign_script_chars
from rra.domain.rules.promo_stages import RESULT_NOUN_VERBS

MAX_SENTENCE = 600  # 이보다 긴 문장은 검사하지 못한다(`invented` 의 상한) — 받아들이지 않는다
MAX_ITEMS = 8  # 알림 하나에 적는 말의 수

DROP_MESSAGES: dict[str, str] = {
    "source": "원래 글에 없는 출처가 들어 있습니다.",
    "korean_number": "원래 글에 없는 수가 들어 있습니다.",
    "number": "원래 글에 없는 수가 들어 있습니다.",
    "org": "원래 글에 없는 기관·회사 이름이 들어 있습니다.",
    "person": "원래 글에 없는 사람 이름이 들어 있습니다.",
    "latin_name": "원래 글에 없는 영문 이름이 들어 있습니다.",
    "url": "원래 글에 없는 인터넷 주소가 들어 있습니다.",
    "law": "원래 글에 없는 법령·규정 이름이 들어 있습니다.",
    "foreign": "다른 나라 글자가 섞였습니다.",
    "format": "글이 아닌 표시가 섞였습니다.",
    "long_sentence": "한 문장이 너무 길어 확인하지 못했습니다.",
}
MARK_MESSAGES: dict[str, str] = {
    # 확실한 것
    "unit": "수의 단위나 주기, 부호가 원래 글과 다릅니다.",
    "bound": "이상·이하 같은 조건이 원래 글과 다릅니다.",
    "flipped": "원래 글과 반대이거나 어긋나는 말입니다.",
    "cut": "예정·부정하는 말이 잘려 나가 뜻이 달라졌습니다.",
    "superlative": "원래 글에 없는 '최초'·'제일' 같은 내세우는 말이 들어 있습니다.",
    "tech_name": "원래 글에 없는 영문 기술 이름입니다.",
    "number_lost": "원래 글에 있던 수가 없어졌습니다.",
    "bound_changed": "수에 붙은 조건(이상·이하·약 등)이 없어지거나 새로 붙었습니다.",
    "from_elsewhere": "이 문단이 아니라 같은 칸의 다른 글이나 근거 자료에 있던 말입니다.",
    "from_instruction": "입력하신 말에서 온 것입니다.",
    # 계획 → 실적은 확실하다. 앞으로 할 일을 말하는 문장 안의 "개발한 장치" 만 의심이다
    "achieved": "앞으로 할 일을 이미 한 일처럼 썼습니다.",
    "unrelated": "원래 글에 없는 내용입니다.",
    "cited": "원래 글에 없던 인용 꼴입니다. 누가 말하거나 조사한 것인지 보십시오.",
    "named": "이름처럼 읽히는 말이 원래 글에 없습니다.",
    "amount": "얼마나 많은지나 으뜸인지를 말하는 말이 원래 글에 없습니다.",
    "counted": "원래 글에 없던 차례나 세어 낸 수입니다. 맞는지 보십시오.",
    "swapped_pair": "무엇에 무엇을 하는지, 어느 때에 하는지의 짝이 원래 글과 바뀌었습니다.",
    "number_order": "수가 나오는 순서가 바뀌었습니다. 수와 대상이 맞는지 보십시오.",
    "negation_changed": "부정하는 말(않다·없다)의 수가 달라졌습니다. 뜻이 같은지 보십시오.",
    "direction_changed": "늘어난다·줄어든다의 방향이 달라졌습니다.",
    "now_to_plan": "늘 하는 일이나 정해진 일을 앞으로 할 계획처럼 썼습니다.",
    "will_lost": "'~할 것이다·~하고자 한다' 같은 앞으로의 일이라는 말이 없어졌습니다.",
    "hedge_lost": "'기대된다·할 수 있다' 같은 조심스러운 말이 없어졌습니다.",
    "done_to_plan": "이미 한 일을 지금 하거나 앞으로 할 일처럼 썼습니다.",
    "tense_unclear": "이미 한 일로 읽힐 수 있는 말이 있습니다.",
    # 의심 — 말투와 표현, 이음. (`limit_changed` 는 같은 말에 붙은 '만' 이면 확실하다)
    "limit_changed": "'만·뿐·일부' 같은 한정하는 말이 없어지거나 새로 붙었습니다.",
    "force_changed": "'해야 한다'와 '할 필요가 있다' 같은 말의 세기가 달라졌습니다.",
    "cause_added": "원래 글에 없던 까닭으로 두 일을 이었습니다.",
    "aside_added": "원래 글에 없던 목적이나 조건을 덧붙였습니다.",
    "new_words": "원래 글에 없던 말입니다. 뜻이 같은지 보십시오.",
    "swapped_words": "문장에서 이 말이 바뀌었습니다. 뜻이 같은지 보십시오.",
}


@dataclass(frozen=True)
class Source:
    """고른 문단 하나. grounds = 그 문단에 이어진 근거 자료의 글."""

    id: str
    text: str
    split_from: str | None = None
    bold: tuple[str, ...] = ()
    grounds: tuple[str, ...] = ()


@dataclass(frozen=True)
class Mark:
    """사람이 볼 것 하나. sure 가 아니면 의심이다. before·after = 나란히 볼 원문과 고친 글."""

    code: str
    sure: bool
    items: tuple[str, ...] = ()
    before: str = ""
    after: str = ""


# ── 1. 글 조각 ─────────────────────────────────────────────
_SENTENCE_END = re.compile(r"(?<=[^\d\s][.!?。])\s+")
_SPACES = re.compile(r"\s+")
LABEL = re.compile(
    r"[\[(<]\s*/?\s*(?:p|g|ctx)\d+\s*[\])>]|</?doc\b[^>]*>|\bs\d+:\w+:\d+", re.IGNORECASE
)
# 띄어쓰기 없이 이어진 글·수 — 정상 글에는 없다. 정규식이 자리마다 끝까지 훑어 느려진다
_SOLID = re.compile(r"[가-힣]{40}(?=[가-힣])|[\d,.]{40}(?=[\d,.])")
# "석 달" — 수를 읽는 공용 규칙은 "세 달" 만 안다
_OLD_THREE = re.compile(r"(?<![가-힣])(석|서|넉)(?=\s(?:달|장|대|단|마리|되|말)(?![가-힣]{2}))")


_ROUND = re.compile(
    r"(?<![가-힣\d])([십백천])(?=[만억]\s*(?:원|명|개|건|대|톤))"
)  # "백만 원" = "100만 원"
_TENS = {"십": "10", "백": "100", "천": "1000"}
_SORTS = re.compile(r"(?<![가-힣])(두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*종류")


def flat(text: str) -> str:
    return _SPACES.sub(" ", text or "").strip()


def sentences(text: str) -> list[str]:
    return list(_split(text))


@lru_cache(maxsize=64)
def _split(text: str) -> tuple[str, ...]:
    """고친 문장마다 원문을 다시 끊지 않게 — 짧은 문장이 많은 글에서 시간이 제곱으로 늘었다."""
    return tuple(s for s in _SENTENCE_END.split(flat(text)) if s)


def calm(text: str) -> str:
    """검사에 넘길 글 — 아주 긴 덩어리를 끊고 옛말 수를 맞춘다. 돌려주는 글은 바꾸지 않는다."""
    text = _OLD_THREE.sub(lambda m: "네" if m[1] == "넉" else "세", text)
    text = _ROUND.sub(lambda m: _TENS[m[1]], text)
    return _SOLID.sub(r"\g<0> ", text)


def bare(text: str) -> str:
    return claims.squash(text).rstrip(".!?。")


def nearest(sentence: str, source: str) -> str:
    """원문에서 이 문장과 겹치는 말이 가장 많은 문장. 겹치는 말이 없으면 빈 글."""
    mine = edit_words.heads(sentence)
    best, found = 0, ""
    for s in sentences(source):
        n = len(mine & edit_words.heads(s))
        if n > best:
            best, found = n, s
    return found


def has(word: str, text: str) -> bool:
    """그 말이 글에 있는가 — 띄어쓰기와 활용은 보지 않는다."""
    tight = claims.squash(text)
    return claims.squash(word) in tight or bool(
        re.match(r"[가-힣]", word) and edit_words.pairs(word[:2]) & edit_words.pairs(tight)
    )


# ── 2. 수와 이름 ───────────────────────────────────────────
def widened(texts: Iterable[str]) -> list[str]:
    """허용 글 + 같은 수의 다른 표기 — 공용 검사에 넘기는 글."""
    out = [edit_measures.plain(t) for t in texts if t]
    return [*out, *(f for t in texts if t and (f := edit_measures.number_forms(t)))]


# "구축할 계획"·"중복 구매 축소 계획" — 계획의 이름이 아니라 앞으로 하겠다는 말이다
_WILL = re.compile(r"([가-힣]+)\s+계획(?=\s*(?:이다|임|입니다|이며|이고|수립|[.,;)]|$))")
_ACTIONS = frozenset(
    (
        "강화 축소 확대 감소 교체 검토 수립 정비 개편 추진 평가 분석 조사 측정 점검 전환 "
        "설정 보완 관리 "
        "운영 시험 수집 정리 비교 도출 제시 작성 실험 진단 보급 감축 폐지 통합 조정 배치 "
        "선정 활용 단축 "
        "예측 모집 교육 공유 제안 연계 완화 신설 반영"
    ).split()
) | frozenset(RESULT_NOUN_VERBS)


def _plain_plan(text: str, source: str) -> str:
    """이름을 찾는 검사에 넘길 글 — "…할 계획이다"·"축소 계획" 을 "… 예정" 으로."""
    if "계획" not in text:
        return text
    known = edit_words.pairs(claims.squash(source))

    def swap(m: re.Match[str]) -> str:
        word = m[1]
        final = (ord(word[-1]) - 0xAC00) % 28
        action = word[-2:] in _ACTIONS or word.endswith("화")
        action = action and edit_words.pairs(word[:2]) & known
        return f"{word} 예정" if final == 8 or action or word in _ACTIONS else m[0]  # 8 = 받침 ㄹ

    return _WILL.sub(swap, text)


# 우리말로 적힌 기술 이름의 흔한 약어 — 같은 말이다
_SHORT = {"인공지능": "AI", "사물인터넷": "IoT", "폐쇄회로": "CCTV", "정보통신기술": "ICT"}


def names(texts: Sequence[str]) -> str:
    text = " ".join(texts)
    return " ".join([text, *(v for k, v in _SHORT.items() if k in text)])


def new_items(text: str, pool: Sequence[str]) -> list[str]:
    """글에 든 수·이름 가운데 pool 에 없는 것."""
    hay = claims.squash(" ".join(widened(pool))).lower()
    text, _ = _uncounted(_one_each(text, pool), pool)
    named = [
        *claims.source_phrases(text),
        *claims.korean_numbers(
            edit_measures.without_once(
                edit_measures.IDIOM.sub(" ", edit_measures.plain(text)), " ".join(pool)
            )
        ),
        *claims.org_names(text),
        *claims.person_names(text),
        *claims.latin_names(text),
        *claims.urls(text),
    ]
    found = [shown for _, shown in edit_measures.wrong(text, pool)]
    for name in named:  # "한 번" 과 "1회" 는 같은 수다
        same = edit_measures.measures(name)
        if claims.squash(name).lower() in hay or (same and edit_measures.all_known(same, pool)):
            continue
        found.append(name)
    return list(dict.fromkeys(found))[:MAX_ITEMS]


# 차례를 매기거나 원문에 늘어놓은 것을 센 수 — 지어낸 값이 아니라 말하는 방법이다
_ORDER = re.compile(
    r"(?<![\d가-힣])(?:제\s*)?[1-9]차(?=[\s,.)])(?!\s*[가-힣 ]{0,12}계획)"
    r"|(?<![가-힣])(?:첫|두|세|네|다섯)\s*번째[로의는은]?"
)
_SUM = re.compile(
    r"(?<![가-힣])(?:총|모두|합쳐|합하여|합해|전부)\s*"
    r"(?:[2-9]|두|세|네|다섯|여섯|일곱|여덟|아홉)\s*(?:개소|개|곳|회|번|차례|가지|종류|건|명|대|단계)"
    r"|(?<![가-힣\d])(?:두|세|네|2|3|4)\s*(?:가지|종류|측면)"
)
_FIRST = dict(zip(("첫", "두", "세", "네", "다섯"), range(1, 6), strict=True))


def _uncounted(text: str, pool: Sequence[str]) -> tuple[str, list[str]]:
    """(차례·센 수를 비운 글, 그 가운데 허용 글에 없던 것). 원문이 늘어놓은 것을 실제로 세어 맞을
    때만 비운다 — 맞지 않으면 그대로 두어 없는 수로 버린다."""
    tallied = frozenset().union(*(edit_swaps.tallies(t) for t in pool if t))
    everywhere = " ".join(pool)
    tight = claims.squash(everywhere)
    found: list[str] = []

    def blank(m: re.Match[str]) -> str:
        if claims.squash(m[0]) not in tight:
            found.append(m[0].strip())
        return " " * len(m[0])

    ranks = [
        _FIRST.get(m[0][: m[0].find("번째")].strip()) or int(re.sub(r"\D", "", m[0]) or 0)
        for m in _ORDER.finditer(text)
        if claims.squash(m[0]) not in tight
    ]
    if not ranks or max(ranks) <= max(tallied, default=0):
        text = _ORDER.sub(blank, text)
    if tallied:
        known = edit_measures.measures(everywhere)
        text = _SUM.sub(
            lambda m: (
                m[0]
                if (size := edit_measures.measures(m[0]))
                and (size[0].raw not in tallied or any(k.raw == size[0].raw for k in known))
                else blank(m)
            ),
            text,
        )
    return text, found


# 같은 것을 다른 단위로 적은 것 — 수를 지어낸 것이 아니라 단위가 바뀐 것이다
_KIN = ({"pct", "pp"}, {"°C", "°F"}, {"도", "°F"}, {"time", "month"}, {"원", "달러"},
        {"dB", "pct"}, {"회", "개"}, {"곳", "명"}, {"건", "명"})  # fmt: skip


def _units(text: str, pool: Sequence[str]) -> tuple[list[str], list[str]]:
    """(단위·주기·부호만 다른 수, 허용 글에 없는 수)."""
    near = [m for t in pool for m in edit_measures.measures(t or "")]
    by_text = {m.shown: m for m in edit_measures.measures(text)}
    unit, gone = [], []
    for why, shown in edit_measures.wrong(text, pool):
        m = by_text.get(shown)
        if why == "unit" and (
            m is None  # "매월" 처럼 주기만 적은 말
            or any(
                {abs(m.raw), abs(m.value)} & {abs(k.raw), abs(k.value)}
                and (
                    k.unit.lstrip("±") == m.unit.lstrip("±")
                    or edit_measures.same_unit(k.unit, m.unit)
                    or {k.unit, m.unit} in _KIN
                )
                for k in near
            )
        ):
            unit.append(shown)
        else:
            gone.append(shown)
    return unit, gone


_LATIN = re.compile(r"(?<![A-Za-z\d/])[A-Za-z][A-Za-z0-9\-]{1,}")
_WEB = re.compile(r"(?:https?://|www\.)\S+")
# 법령·규정의 이름 — 지어내면 없는 출처가 된다. "발송 계획"·"대책" 은 이름이 아닐 때가 많다
_LAW = re.compile(
    r"(?:(?:종합|기본|시행|진흥|관리)\s*계획|법|법률|법령|시행령|시행규칙|뉴딜|규정|지침|고시|훈령|로드맵)\Z"
)
_ORG = re.compile(
    r"(?:공단|공사|연구원|연구소|위원회|연맹|기구|협회|학회|대학교|대학|재단|진흥원|센터|본부|은행"
    r"|공기업|그룹|회사|㈜|\(주\)|（주）|[가-힣]{2,}[부청처국원])\Z|\A[A-Z][A-Z0-9]+\Z"
)
_FORMAL = re.compile(r"[「『《][^」』》]+[」』》]")


def _told(phrase: str, pool: Sequence[str]) -> bool:
    """그 구절의 내용 낱말이 모두 허용 글에 있는가 — "조사 결과에 따르면" ← "조사했다"."""
    found = [w for w in edit_words.WORD.findall(phrase) if w[:2] != "결과"]
    known = edit_words.pairs(claims.squash(" ".join(pool)))
    return bool(found) and all(edit_words.pairs(w[:2]) & known for w in found)


def _names(sentence: str, given: Sequence[str]) -> tuple[str | None, list[Mark]]:
    """(버릴 까닭, 이름·출처의 의심)."""
    pool = [*widened(given), names(given)]
    hay, stemmed = claims.squash(" ".join(pool)), claims.stems(" ".join(pool))
    plain = edit_measures.plain(sentence)
    cited: list[str] = []
    named: list[str] = []
    for phrase in claims.source_phrases(plain):
        if claims.stems(phrase) not in stemmed:
            if not _told(phrase, given):
                return "source", []
            cited.append(phrase)
    for phrase in edit_meaning.cited(sentence, given):
        if not _told(phrase, given):
            return "source", []
        cited.append(phrase)
    for name in claims.org_names(plain):
        if claims.squash(name) in hay or claims.stem(name) in stemmed:
            continue
        if _ORG.search(name) and not claims.is_part(name):
            return ("latin_name" if name.isascii() else "org"), []
        named.append(name)
    if reason := edit_meaning.new_names(sentence, given):
        return reason, []
    if edit_names.quoted(sentence, given):
        return "source", []
    if edit_names.lead(sentence, given) or any(
        claims.squash(x) not in hay for x in claims.person_names(plain)
    ):
        return "person", []
    low = hay.lower()
    if any(claims.squash(x).lower() not in low for x in claims.urls(plain)):
        return "url", []
    if any(x.lower() not in low for x in claims.latin_names(_WEB.sub(" ", plain))):
        return "latin_name", []
    asked = _plain_plan(plain, names(given))
    loose: list[str] = []  # 정책·계획처럼 읽히는 말 — "발송 계획" 처럼 이름이 아닐 때가 많다
    policies = [x for x in claims.policy_names(asked) if claims.squash(x) not in hay]
    for name in dict.fromkeys([*policies, *grounding.ungrounded(asked, pool)]):
        if _LAW.search(name) or _FORMAL.search(name):
            return "law", []
        if not _told(name, given) and not re.fullmatch(r"[\d.,]+", name):
            loose.append(name)
    cited += edit_names.grounds(sentence, given)
    named += edit_names.proper(sentence, given)
    out = [Mark("cited", True, tuple(dict.fromkeys(cited)))] if cited else []
    if named:
        out.append(Mark("named", True, tuple(dict.fromkeys(named))))
    if loose := [x for x in loose if x not in named]:
        out.append(Mark("named", False, tuple(dict.fromkeys(loose))))
    return None, out


# ── 3. 버릴 것 ─────────────────────────────────────────────
def _is_original(sentence: str, source: str) -> bool:
    return bare(sentence) in _originals(source)


@lru_cache(maxsize=16)
def _originals(source: str) -> frozenset[str]:
    return frozenset(bare(s) for s in (source, *_split(source)))


def _given(source: Source, cell_texts: Sequence[str], instruction: str) -> list[str]:
    allowed = _known(source, cell_texts)
    return [*allowed, instruction] if instruction else allowed


def _known(source: Source, cell_texts: Sequence[str]) -> list[str]:
    texts = [source.text, *cell_texts, *source.grounds]
    return [*texts, *_other_forms(texts)]


def _other_forms(texts: Iterable[str]) -> list[str]:
    return [f for t in texts if t for f in (edit_swaps.spelled(t), edit_same.forms(t)) if f]


def judge(
    sentence: str, source: Source, cell_texts: Sequence[str] = (), instruction: str = ""
) -> str | None:
    """받아들이지 않을 까닭(`DROP_MESSAGES` 의 key). 받아들이면 None."""
    if has_internal_id(sentence) or LABEL.search(sentence):
        return "format"
    if _is_original(sentence, source.text):
        return None  # 원문의 문장 그대로 — 일부만 같은 것은 아래 검사를 모두 지난다
    if len(sentence) > MAX_SENTENCE:
        return "long_sentence"
    sentence = calm(sentence)
    given = _given(source, cell_texts, instruction)
    if set(foreign_script_chars(sentence)) - set("".join(given)):
        return "foreign"
    reason, _ = _names(sentence, given)
    if reason:
        return reason
    text, _ = _uncounted(edit_measures.up_to_known(sentence, given), given)
    unit, gone = _units(text, given)
    if gone:
        return "number"
    for shown in unit:
        text = text.replace(shown, " ")
    text = edit_measures.without_known(
        edit_measures.IDIOM.sub(" ", edit_measures.plain(text)), given
    )
    text = _one_each(text, given)
    pool = widened(given)
    hay = claims.squash(" ".join(pool))
    # "세 종류" — 공용 검사가 모르는 단위. "한 명이" 의 "한" 은 수를 말한 것이 아닐 때가 많다
    if any(m.native and m.raw > 1 and m.unit != "pct" for m in edit_measures.measures(text)):
        return "korean_number"
    sorts = _SORTS.sub(lambda m: f"{m[1]} 가지", text)
    if sorts != text and not edit_measures.all_known(edit_measures.measures(sorts), given):
        return "korean_number"
    if any(claims.squash(x) not in hay for x in claims.korean_numbers(text)):
        return "korean_number"
    return "number" if claims.unmatched_numbers(text, pool) else None


_ONE_EACH = re.compile(r"(?<![가-힣])하나씩|(?<![가-힣\d])(?:한|1)\s?[가-힣]{1,2}씩")
# "한 달씩"·"한 명씩" 은 때와 사람을 센 것이다 — 놓아 둔 물건을 달리 센 말이 아니다
_ONE_OF = re.compile(
    r"(?<![가-힣\d])(?:한|1)\s?(?:개소|(?![달주해년월일번회차분시초명])[가-힣])(?=씩)"
)


def _one_each(text: str, given: Sequence[str]) -> str:
    """ "줄마다 하나씩" → "줄마다 한 대씩" — 달리 센 말. "씩" 이 바로 붙은 것만이다."""
    return _ONE_OF.sub("  ", text) if any(_ONE_EACH.search(t) for t in given) else text


# ── 4. 표시할 것 — 문장마다 ────────────────────────────────
def marks(
    sentence: str,
    source: Source,
    cell_texts: Sequence[str] = (),
    instruction: str = "",
    after: str = "",
) -> list[Mark]:
    """받아들인 문장 하나에서 볼 것. after = 고친 문단 전체(없으면 이 문장)."""
    if _is_original(sentence, source.text):
        return []
    sentence = calm(sentence)
    allowed = _known(source, cell_texts)
    given = _given(source, cell_texts, instruction)
    text = source.text
    out: list[Mark] = []

    def add(code: str, sure: bool, items: Iterable[str] = ()) -> None:
        out.append(Mark(code, sure, tuple(items), nearest(sentence, text), sentence))

    unit, _ = _units(_uncounted(edit_measures.up_to_known(sentence, given), given)[0], given)
    unit += [x for x in edit_swaps.recounted(sentence, given) if x not in unit]
    if unit:
        add("unit", True, unit)
    if wrong := edit_measures.flipped_bounds(
        edit_same.told(sentence),
        edit_same.told(text),
        [edit_same.told(t) for t in allowed[1:]],
    ):
        add("bound", edit_same.bound_firm(sentence, text, wrong), wrong)
    begun = edit_swaps.begun(sentence, text)
    if begun or edit_tense.achieved(sentence, text, reported=True):
        add("achieved", bool(begun) or edit_same.planned(sentence, text), begun)
    if edit_same.scheduled(sentence, text):
        add("now_to_plan", False)
    if edit_swaps.reopened(sentence, text):
        add("done_to_plan", True)
    if edit_tense.cut(sentence, text):
        add("cut", True)
    if boast := _boasts(edit_measures.up_to_known(sentence, allowed), allowed):
        add("superlative", True, boast)
    if turned := edit_same.flip(sentence, text, allowed[1:], calm(after) or sentence):
        add("flipped", turned == "sure")
    known = {w.lower() for w in _LATIN.findall(names(given))}
    latin = _LATIN.findall(_WEB.sub(" ", edit_measures.plain(sentence)))
    if tech := [w for w in latin if w.lower() not in known]:
        add("tech_name", True, dict.fromkeys(tech))
    if edit_words.unrelated(sentence, given):
        add("unrelated", False)
    for m in _names(sentence, given)[1]:
        add(m.code, m.sure, m.items)
    if much := edit_swaps.amounts(sentence, given):
        add("amount", True, much)
    if counted := _uncounted(sentence, given)[1]:  # 원문을 세어 맞은 것만 여기에 온다
        add("counted", False, dict.fromkeys(counted))
    if unclear := edit_tense.unclear(sentence, text, reported=True):
        # "개발한 장치를 시험할 계획이다" — 그 문장이 앞으로 할 일을 말하면 차례를 말한 것일 수 있다
        # 원문이 이미 효과를 말하면 "효과가 있다" 와 "효과가 나타난다" 는 같은 말일 수 있다
        firm = edit_tense.PLAN.search(sentence) is None
        firm = firm and not ("효과" in text and all("효과" in x for x in unclear))
        add("tense_unclear", firm, unclear)
    for code, found in (
        ("limit_changed", edit_meaning.limits(nearest(sentence, text), sentence)),
        ("force_changed", edit_meaning.force(nearest(sentence, text), sentence)),
        ("cause_added", edit_meaning.causes(text, sentence)),
        ("aside_added", edit_meaning.asides(text, sentence)),
    ):
        if found:
            add(code, False, found)
    return out


def _boasts(sentence: str, allowed: Sequence[str]) -> list[str]:
    hay = claims.squash(" ".join(allowed))
    found = [w for w in claims.superlatives(sentence) if w not in hay and w != "첫번째"]
    if "최대" in found and edit_same.limited(sentence, allowed):
        found.remove("최대")
    return [*found, *edit_meaning.praises(sentence, allowed)]


# ── 5. 표시할 것 — 문단으로 ────────────────────────────────
def whole_marks(
    after: str, source: Source, cell_texts: Sequence[str] = (), instruction: str = ""
) -> list[Mark]:
    """문단 전체로 견주어야 아는 것 — 없어진 수·조건, 바뀐 순서, 사라진 말."""
    before = source.text
    known = _known(source, cell_texts)
    out: list[Mark] = []

    def add(code: str, sure: bool, items: Iterable[str] = (), at: str = "", now: str = "") -> None:
        """at·now = 나란히 볼 원문과 고친 글. 하나만 알면 다른 쪽은 가장 가까운 문장이다."""
        at = at or (nearest(now, before) if now else "")
        now = now or (nearest(at, after) if at else "")
        out.append(Mark(code, sure, tuple(items), at, now))

    lost = edit_measures.lost(before, after)
    if lost := [x for x in lost if not edit_same.still_there(x, after)]:
        out.append(Mark("number_lost", True, tuple(lost), _with(lost[0], before)))
    changed = edit_measures.bound_changes(edit_same.told(before), edit_same.told(after))
    if changed := list(
        dict.fromkeys([*changed, *edit_swaps.until(edit_same.told(before), edit_same.told(after))])
    ):
        at = _with(changed[0], before)
        add(
            "bound_changed",
            edit_same.bound_firm(after, before, changed),
            changed,
            at,
            "" if at else _with(changed[0], after),
        )
    if gone := edit_same.loosened(before, after):
        at = _with(gone[0], before)
        add("bound_changed", True, gone, at)
    if limit := edit_swaps.unlimited(before, after):
        at = _with(limit[0], before)
        firm = not edit_same.turned_about(after, before)
        add("limit_changed", firm, limit, at, "" if at else _with(limit[0], after))
    if edit_swaps.swapped(before, after):
        add("swapped_pair", True, (), *_furthest(before, after))
    fresh = new_items(after, [before, *_other_forms([before])])
    given = new_items(after, known) if instruction else []
    if other := [x for x in fresh if x not in given]:
        add("from_elsewhere", True, other, now=_with(other[0], after))
    firm, value = edit_same.pairs(before, after)
    if firm == "sure" or edit_measures.reordered(before, after):
        if firm:
            add("number_order", firm == "sure", (), now=_holding(value, after))
    if turned := edit_same.negation(before, after):
        denial = next((s for s in sentences(before) if edit_meaning.NEGATION.search(s)
                       and not edit_meaning.NEGATION.search(nearest(s, after))), "")  # fmt: skip
        add(
            "negation_changed",
            turned == "sure",
            (),
            *((denial,) if denial else _furthest(before, after)),
        )
    if edit_meaning.turned(before, after):
        add("direction_changed", False, (), *_furthest(before, after))
    if edit_meaning.hedge_lost(before, after):
        at = next((s for s in sentences(before) if edit_meaning.hedge_lost(s, after)), "")
        if firm := edit_same.hedge(before, after):
            add("hedge_lost", firm == "sure", (), at)
    if edit_tense.will_lost(before, after):
        add("will_lost", True, (), *_furthest(before, after))
    if edit_tense.undone(before, after):
        now = next((s for s in sentences(after) if edit_tense.undone(before, s)), "")
        add("done_to_plan", True, (), now=now)
    return out


def _with(item: str, text: str) -> str:
    """그 말(또는 그 말의 수)이 든 문장."""
    found = next((s for s in sentences(text) if item in s), "")
    number = re.search(r"\d[\d,.]*|(?<![가-힣])[두세네]\s", item)
    if found or number is None:
        return found
    return next((s for s in sentences(text) if number[0] in s), "")


def _holding(value: tuple | None, text: str) -> str:
    """그 수가 든 문장."""
    return next(
        (
            s
            for s in sentences(text)
            if any((m.value, m.unit) == value for m in edit_measures.measures(s))
        ),
        "",
    )  # fmt: skip


def _furthest(before: str, after: str) -> tuple[str, str]:
    """(원문, 고친 글) — 고친 문장 가운데 원문과 겹치는 말의 몫이 가장 적은 것."""
    whole = {bare(s) for s in sentences(before)}
    changed = [s for s in sentences(after) if bare(s) not in whole]

    def kept(s: str) -> float:
        mine = edit_words.heads(s)
        return len(mine & edit_words.heads(nearest(s, before))) / max(len(mine), 1)

    now = min(changed, key=kept, default="")
    return (nearest(now, before) if now else ""), now


def word_marks(
    kept: Sequence[str], source: Source, cell_texts: Sequence[str] = (), instruction: str = ""
) -> tuple[list[Mark], list[list[Mark]]]:
    """(입력에서 온 말, 문장마다 새 말·바뀐 말). 말에 대한 의심은 문장에 하나다."""
    before = source.text
    known = [before, *cell_texts, *source.grounds]
    pool = [*widened(known), names(known), *_other_forms(known)]
    parts = [s for t in known for s in sentences(t)]
    after = " ".join(kept)
    given = new_items(after, known) if instruction else []
    denied = edit_meaning.negation(edit_swaps.undone(before), edit_swaps.undone(after))
    mine: list[str] = list(given)
    out: list[list[Mark]] = []
    for sentence in kept:
        if _is_original(sentence, before):
            out.append([])
            continue
        words = edit_words.new_nouns(sentence, pool, before)
        asked = [
            w for w in words if instruction and w not in edit_words.new_nouns(w, [instruction])
        ]
        mine += asked
        words = [
            w for w in words if w != "개월" and w not in asked and not any(w in x for x in mine)
        ]
        swapped = edit_words.swapped_words(sentence, parts, before)
        swapped = [w for w in dict.fromkeys(swapped) if not any(n in w for n in [*words, *mine])]
        words = [w for w in words if not edit_measures.same_cycle(w, known)]
        if denied:  # 이미 따로 알렸다
            swapped = [w for w in swapped if not edit_words.denial(w)]
        found = [*words, *swapped]
        code = "new_words" if words else "swapped_words"
        near = nearest(sentence, before)
        out.append([Mark(code, False, tuple(found), near, sentence)] if found else [])
    asked_mark = [Mark("from_instruction", True, tuple(dict.fromkeys(mine)))] if mine else []
    return asked_mark, out
