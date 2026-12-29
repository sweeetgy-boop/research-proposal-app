"""고른 문단을 AI 로 고친 글의 검사와 차이 (ADR 0134) — 순수 함수.

원칙: 고친 글은 **원래 글의 말만** 다시 쓴 것이어야 한다. 허용 글은 고른 문단의 원문 + 같은 칸의 글
+ 그 문단에 이어진 근거 자료다. 문서의 다른 칸은 흐름을 보라고 줄 뿐 허용 글이 아니다. 사용자가 직접
적은 요청에 든 수·이름은 사용자가 준 자료로 보되 어디서 왔는지 알린다.

- **버린다**(`judge`): 허용 글에 없는 주장(`invented_claims`), 계획이 실적으로 바뀐 말투(`achieved`
  — 그 문단의 원문하고만 견준다), 원문과 이어지지 않는 문장(`unrelated`), 다른 나라 글자·내부 번호.
- **알린다**(`notices`): 사라진 수·바뀐 조건(이상/이하)·부정이 생기거나 사라짐·늘고 줄어드는 방향·
  조심스러운 말이 사라짐·다른 문단이나 근거에서 온 수와 이름·원문에 없던 말. 규칙으로 잡히는 만큼만.
- 원문에 그대로 있는 문장은 늘 통과한다.
- 문단은 나눌 수 있지만 합치지 않는다 — 합치면 사라진 문단의 근거가 끊긴다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from rra.domain.models.document import Chunk
from rra.domain.models.edit_doc import EditAllow, EditParagraph, RewriteAction
from rra.domain.models.edit_rewrite import (
    DiffPart,
    DroppedSentence,
    PassageChange,
    RewriteNotice,
)
from rra.domain.rules import edit_map, emphasis, trust
from rra.domain.rules import invented_claims as claims
from rra.domain.rules import numbers as num_rules
from rra.domain.rules.doc_refs import has_internal_id
from rra.domain.rules.foreign_script import foreign_script_chars
from rra.domain.rules.llm_output import clean_sentence
from rra.domain.rules.promo_stages import RESULT_NOUN_VERBS

MAX_SENTENCE = 600  # 이보다 긴 문장은 검사하지 못한다(`invented` 의 상한) — 받아들이지 않는다
MAX_ITEMS = 8  # 알림 하나에 적는 말의 수

DROP_MESSAGES: dict[str, str] = {
    "source": "원래 글에 없는 출처가 들어 있습니다.",
    "korean_number": "원래 글에 없는 수가 들어 있습니다.",
    "number": "원래 글에 없는 수이거나 단위가 바뀌었습니다.",
    "org": "원래 글에 없는 기관·회사 이름이 들어 있습니다.",
    "person": "원래 글에 없는 사람 이름이 들어 있습니다.",
    "latin_name": "원래 글에 없는 영문 이름이 들어 있습니다.",
    "url": "원래 글에 없는 인터넷 주소가 들어 있습니다.",
    "policy_name": "원래 글에 없는 정책·법령·사업 이름이 들어 있습니다.",
    "superlative": "원래 글에 없는 '최초'·'유일' 같은 내세우는 말이 들어 있습니다.",
    "achieved": "앞으로 할 일을 이미 한 일처럼 썼습니다.",
    "unrelated": "원래 글에 없는 내용입니다.",
    "foreign": "다른 나라 글자가 섞였습니다.",
    "format": "글이 아닌 표시가 섞였습니다.",
    "long_sentence": "한 문장이 너무 길어 확인하지 못했습니다.",
}
NOTICE_MESSAGES: dict[str, str] = {
    "sentence_dropped": "받아들이지 않은 문장을 뺀 글입니다. 빠진 내용이 없는지 보십시오.",
    "number_lost": "원래 글에 있던 수가 없어졌습니다.",
    "number_order": "수가 나오는 순서가 바뀌었습니다. 수와 대상이 맞는지 보십시오.",
    "bound_changed": "수에 붙은 조건(이상·이하 등)이 달라졌습니다.",
    "negation_changed": "부정하는 말(않다·없다)의 수가 달라졌습니다. 뜻이 같은지 보십시오.",
    "direction_changed": "늘어난다·줄어든다의 방향이 달라졌습니다.",
    "hedge_lost": "'기대된다·할 수 있다' 같은 조심스러운 말이 없어졌습니다.",
    "done_to_plan": "이미 한 일을 앞으로 할 일처럼 썼습니다.",
    "tense_unclear": "이미 한 일로 읽힐 수 있는 말이 있습니다.",
    "from_elsewhere": "이 문단이 아니라 같은 칸의 다른 글이나 근거 자료에 있던 말입니다.",
    "from_instruction": "입력하신 말에서 온 것입니다.",
    "new_words": "원래 글에 없던 말입니다.",
    "split_grounds": "나뉜 문단에는 근거 표시가 이어지지 않을 수 있습니다.",
    "length_off": "글 길이가 고른 방식과 다릅니다.",
    "too_long": "고친 글이 이 칸에 넣을 수 있는 길이를 넘어 원래 글을 둡니다.",
    "too_many": "나뉜 문단이 이 칸에 넣을 수 있는 수를 넘어 원래 글을 둡니다.",
    "not_answered": "이 문단은 고친 글을 받지 못했습니다.",
    "planned_line": "앱이 넣은 예상 성과 줄이라 고치지 않습니다.",
}
NONE_SAME = "고칠 것이 없습니다. 원래 글을 그대로 둡니다."
NONE_DROPPED = (
    "고친 글에 원래 글에 없는 내용이 있어 받아들이지 않았습니다. 원래 글을 그대로 둡니다."
)
NONE_OTHER = "받아들일 수 있는 고친 글이 없습니다. 원래 글을 그대로 둡니다."


@dataclass(frozen=True)
class Source:
    """고른 문단 하나. grounds = 그 문단에 이어진 근거 자료의 글."""

    id: str
    text: str
    split_from: str | None = None
    bold: tuple[str, ...] = ()
    grounds: tuple[str, ...] = ()


# ── 1. 글 조각 ─────────────────────────────────────────────
_SENTENCE_END = re.compile(r"(?<=[^\d\s][.!?。])\s+")
_SPACES = re.compile(r"\s+")
_MARKER = re.compile(r"^(?:[○●•◦▪■□·*\-–]|\d{1,2}[.)]|[가-하][.)]|[①-⑳])\s+")
_LABEL = re.compile(
    r"[\[(<]\s*/?\s*(?:p|g|ctx)\d+\s*[\])>]|</?doc\b[^>]*>|\bs\d+:\w+:\d+", re.IGNORECASE
)


def flat(text: str) -> str:
    return _SPACES.sub(" ", text or "").strip()


def sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_END.split(flat(text)) if s]


def clean_piece(text: str, source: str) -> str:
    """AI 가 쓴 문단 하나 → 기호 없는 한 줄. 앱이 붙인 표식과 머리표(원래 글에 없던 것)를 뗀다."""
    out = flat(clean_sentence(_LABEL.sub(" ", text)))
    if _MARKER.match(out) and not _MARKER.match(flat(source)):
        out = _MARKER.sub("", out, count=1)
    return out


# ── 2. 수와 이름 ───────────────────────────────────────────
_NATIVE = dict(zip("한 두 세 네 다섯 여섯 일곱 여덟 아홉 열".split(), range(1, 11), strict=True))
_NATIVE_UNIT = r"(?:배|건|회|개소|개|명|대|곳|가지|번|차례)"
_NATIVE_FORM = re.compile(rf"(?<![가-힣])({'|'.join(_NATIVE)})\s*({_NATIVE_UNIT})")
_DIGIT_FORM = re.compile(rf"(?<![\d.,])(\d{{1,2}})\s*({_NATIVE_UNIT})")
_NAMES = {v: k for k, v in _NATIVE.items()}
# 같은 것을 세는 말끼리 — "다섯 곳" 을 "다섯 개 역" 으로 써도 같은 수다
_SAME_UNITS = (("곳", "개소", "개"), ("회", "번", "차례"), ("건", "개"))
_IDIOM = re.compile(r"한\s*번에|한\s*번\s*더|다시\s*한\s*번")  # 수를 센 말이 아니다


def number_forms(text: str) -> str:
    """같은 수의 다른 표기 — "두 곳" 이 있으면 "2곳"·"두 개", "3대" 가 있으면 "세 대"."""
    found = [(_NATIVE[m[1]], m[2]) for m in _NATIVE_FORM.finditer(text)]
    found += [(int(m[1]), m[2]) for m in _DIGIT_FORM.finditer(text)]
    out: list[str] = []
    for n, unit in found:
        units = {unit, *(u for group in _SAME_UNITS if unit in group for u in group)}
        for u in sorted(units):
            out.append(f"{n}{u}")
            if n in _NAMES:
                out.append(f"{_NAMES[n]} {u}")
    return " ".join(out)


# 수치 대조가 단위로 보지 않는 시간·횟수 말 — "30분" 이 "30초" 가 되는 것을 본다
_COUNTED = re.compile(
    r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(초|분|시간|일|주|개월|달|년|회|번|차례|건|명|곳|개소|개|대|배)"
    r"(?![가-힣]*\d)"
)


def swapped_units(text: str, pool: Sequence[str]) -> list[str]:
    """허용 글에 있는 수인데 그 단위로는 없는 것."""
    text = tidy_numbers(text)
    known = [(m[1], m[2]) for t in _widened(pool) for m in _COUNTED.finditer(t)]
    seen = {n for n, _ in known}
    return [
        m[0] for m in _COUNTED.finditer(text) if m[1] in seen and (m[1], m[2]) not in set(known)
    ]


_COMMA = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_UNIT_GAP = re.compile(r"(?<=\d)\s+(?=(?:[a-zA-Z]{1,4}(?![A-Za-z])|%))")


def tidy_numbers(text: str) -> str:
    """수의 표기만 맞춘 글 — "1,200종"·"65 dB" 와 "1200종"·"65dB" 를 같게 본다."""
    return _UNIT_GAP.sub("", _COMMA.sub("", text))


def _widened(texts: Iterable[str]) -> list[str]:
    out = [tidy_numbers(t) for t in texts if t]
    return [*out, *(f for t in out if (f := number_forms(t)))]


def new_items(text: str, pool: Sequence[str]) -> list[str]:
    """글에 든 수·이름 가운데 pool 에 없는 것."""
    pool = _widened(pool)
    hay = claims.squash(" ".join(pool)).lower()
    named = [
        *claims.source_phrases(text),
        *claims.korean_numbers(text),
        *claims.org_names(text),
        *claims.person_names(text),
        *claims.latin_names(text),
        *claims.urls(text),
        *claims.policy_names(text),
    ]
    text = tidy_numbers(text)
    found = [*claims.unmatched_numbers(text, pool), *swapped_units(text, pool)]
    found += [n for n in named if claims.squash(n).lower() not in hay]
    return list(dict.fromkeys(found))[:MAX_ITEMS]


def lost_numbers(before: str, after: str) -> list[str]:
    before = tidy_numbers(before)
    kept = _widened([after])
    out = claims.unmatched_numbers(before, kept)
    hay = claims.squash(" ".join(kept))
    out += [n for n in claims.korean_numbers(before) if claims.squash(n) not in hay]
    # "두 곳" 과 "2곳" 처럼 표기만 바뀐 것은 뺀다
    forms = claims.squash(number_forms(after))
    units = {m[1]: m[0] for m in _COUNTED.finditer(before)}  # "30" → "30분"
    out = [units.get(n, n) for n in dict.fromkeys(out) if claims.squash(n) not in forms]
    return out[:MAX_ITEMS]


def _reordered(before: str, after: str) -> bool:
    a = [c for _, c in num_rules.numbers(before)]
    b = [c for _, c in num_rules.numbers(after)]
    both = {c for c in a if a.count(c) == 1 and b.count(c) == 1}
    return [c for c in a if c in both] != [c for c in b if c in both]


# ── 3. 계획 → 실적 ─────────────────────────────────────────
_VERBS = "|".join(sorted(RESULT_NOUN_VERBS, key=len, reverse=True))
_PAST = re.compile(
    r"([가-힣]*?)(하였|했|되었|됐|었|았|였|겼|졌|렸|쳤|냈|났|켰|췄|뤘|꿨|눴|웠|왔|갔|섰|봤|줬|렀|셨)"
    r"(?=다|음|고|으며|던|습|으나|지만|는데|기에|을)"
)
_NOUN_DONE = re.compile(rf"({_VERBS})\s*(함|됨)(?=\s*(?:[.,;)]|$)|\s+(?:및|그리고))")
_ONGOING = re.compile(rf"({_VERBS})\s*(?:(?:하고|되고)\s*있|중(?:이다|임|입니다|이며|에\s*있))")
_DONE_WORD = re.compile(
    r"(완료|완수|달성|성공|획득)"
    r"(?!\s*[을를이가은는]?\s*(?:목표|계획|예정|추진|위해|위한|위하|후|뒤|시|여부|하|할|한|함|해|했|될|되|된"
    r"|됨|됐|도|율|률|기준|조건|까지|일|가능|못))"
)
# "구축할 계획"·"구축 계획" — 정책·계획의 이름이 아니라 앞으로 하겠다는 말이다
_WILL = re.compile(rf"(?:([가-힣])|({_VERBS}))\s+계획(?=\s*(?:이다|임|입니다|이며|이고|[.,;)]|$))")
_FINISHED = re.compile(r"(?<![가-힣])이미(?![가-힣])|마친|마침(?!내)|마치고|끝낸|끝냄|끝난")
_ADNOMINAL = re.compile(rf"({_VERBS})\s*(?:된|한)(?=\s+(?!뒤|후|다음|경우|상태|때))")
_PLAN = re.compile(r"예정|계획|목표|하고자|할\s*것|추진")
# 이룬 물건·상태를 뜻하는 말 — "구축된다" 를 "구축됨" 으로 줄이면 이미 지은 것으로 읽힌다
_BUILD = frozenset("구축 개발 완료 완성 달성 제작 설치 구현 성공 보급 도입 마련 종료".split())


def _done(text: str) -> bool:
    """이미 한 일을 적은 글인가."""
    return any(p.search(text) for p in (_PAST, _NOUN_DONE, _DONE_WORD, _FINISHED))


def _same_done(stem: str, source: str) -> bool:
    """원문도 그 말을 지난 일로 썼는가. 원문이 다른 말로 적은 지난 일("마쳤다" → "완료했다")도 받되,
    그 말이 원문에 앞으로 할 일로 있으면 아니다."""
    if any(m[1] == stem for m in _PAST.finditer(source)):
        return True
    tight = claims.squash(source)
    if stem and re.search(re.escape(stem) + r"(?:함(?!께)|됨|완료(?![하할되될]|예정|계획))", tight):
        return True
    if not _done(source):
        return False
    return not (len(stem) >= 2 and stem in tight)


def achieved(sentence: str, source: str) -> bool:
    """앞으로 할 일(원문)을 이미 했거나 하고 있는 일로 썼는가. 원문은 그 문단의 글만 본다 — 옆
    문단의 "구축했다" 가 이 문단의 "구축한다" 를 허락하지 않는다."""
    if any(not _same_done(m[1], source) for m in _PAST.finditer(sentence)):
        return True
    tight = claims.squash(source)
    for m in _NOUN_DONE.finditer(sentence):
        stem, end = m[1], m[2]
        if _same_done(stem, source):
            continue
        if (
            end == "됨"
            and stem not in _BUILD
            and re.search(rf"{stem}(?:된다|됩니다|되고|되는)", tight)
        ):
            continue  # "확인된다" → "확인됨"
        return True
    for m in _ONGOING.finditer(sentence):
        if not re.search(rf"{m[1]}(?:하고있|되고있|중)", tight) and not _same_done(m[1], source):
            return True
    for m in _DONE_WORD.finditer(sentence):
        if m[1] not in source and not (m[1] == "완료" and _done(source)):
            return True
        if m[1] in source and not _DONE_WORD.search(source) and not _done(source):
            return True  # "완료할 계획" → "완료"
    return _FINISHED.search(sentence) is not None and not _done(source)


def _tense_unclear(text: str, source: str) -> list[str]:
    tight = claims.squash(source)
    return [
        m[0]
        for m in _ADNOMINAL.finditer(text)
        if m[1] in tight
        and not re.search(rf"{m[1]}(?:된(?!다)|한(?!다))", tight)
        and not _same_done(m[1], source)
    ]


def _plain_plan(text: str) -> str:
    """이름을 찾는 검사에 넘길 글 — "…할 계획이다" 를 "…할 예정이다" 로."""

    def swap(m: re.Match[str]) -> str:
        final = (ord(m[1]) - 0xAC00) % 28 if m[1] else 8
        return f"{m[1] or m[2]} 예정" if final == 8 else m[0]  # 8 = 받침 ㄹ

    return _WILL.sub(swap, text)


# ── 4. 원문에 없던 말 ──────────────────────────────────────
_WORD = re.compile(r"[가-힣]{2,}|[A-Za-z][A-Za-z0-9\-]+")
_TAILS = tuple(
    sorted(
        (
            "하도록 하여야 하여 하고 하는 하며 한다 하기 해서 하면 하지 하게 할 한 함 된다 되는 "
            "되어 되도록 되고 되며 된 될 됨 시킨다 시키는 시켜 시킬 적인 적으로 이다 이며 이고 "
            "임 입니다 합니다 됩니다 으로써 으로 로써"
        ).split(),
        key=len,
        reverse=True,
    )
)
# 고쳐 쓰는 데 흔히 드는 말 — 새 내용으로 보지 않는다
_FILLER = frozenset(
    (
        "않음 없음 않은 않아 없어 "
        "지금 대상 합니 입니 됩니 없으 못한 쓰던 쓰지 쓸 줄인 줄어 낮추 모은 어느 언제 자주 "
        "통해 통하 통한 위해 위한 위하 대해 대한 대하 관한 관해 따라 따른 따르 의해 의한 인해 "
        "인한 또한 또는 그리고 그러나 이에 이를 이러한 이와 이는 이때 그에 함께 같은 같이 보다 "
        "더욱 특히 우선 먼저 다음 이후 이전 즉시 현재 앞으로 향후 각각 모두 모든 전체 여러 다양 "
        "해당 관련 기존 이루 이뤄 있는 있다 있도 있음 있으 있습 없는 없이 하는 한다 하여 하고 "
        "되는 된다 되어 않는 않도 과정 방식 방법 방안 경우 부분 측면 바탕 기반 중심 내용 사항 "
        "상황 상태 결과 목적 목표 필요 가능 중요 주요 구체 효과 효율 적극 지속 체계 원활 신속 "
        "정확 명확 분명 직접 실제 충분 적절 추진 수행 실시 진행 마련 활용 이용 사용 적용 제공 "
        "확보 개선 향상 강화 지원 도모 기여 예정 계획 하고자 것으 것이 것을 것은 것임 점을 점이 "
        "때문 만큼 정도 이상 이하 통합 작업 업무 연구 과제 본 연구는 나타 보이 보여 만들 만든 "
        "만드 줄이 줄여 높이 높여 늘리 늘려 돕는 도움 나누 나눠 살펴 알아 찾아 찾는 쓰는 쓰이 "
        "쓴다 갖추 갖춘 두고 두는 맞는 맞게 맞추 않고 않으 어렵 어려 쉽게 쉬운 빠르 빠른 빨리"
    ).split()
)


def _stem(word: str) -> str:
    word = claims.stem(word)
    for tail in _TAILS:
        if word.endswith(tail) and len(word) - len(tail) >= 2:
            return word[: -len(tail)]
    return word


def _words(text: str) -> list[str]:
    out = [_stem(w) for w in _WORD.findall(text)]
    return [w for w in out if len(w) >= 2 and w not in _FILLER and w[:2] not in _FILLER]


_VOWELS = {6: 20, 9: 8, 14: 13}  # ㅕ→ㅣ, ㅘ→ㅗ, ㅝ→ㅜ — "막혀·막힌·막히" 를 같은 말로


def _loose(ch: str) -> str:
    """활용에 따라 바뀌는 끝소리를 뗀 글자."""
    at = ord(ch) - 0xAC00
    if not 0 <= at < 11172:
        return ch.lower()
    lead, vowel = at // 588, at % 588 // 28
    return chr(0xAC00 + lead * 588 + _VOWELS.get(vowel, vowel) * 28)


def _pairs(text: str) -> set[tuple[str, str]]:
    return {(a.lower(), _loose(b)) for a, b in zip(text, text[1:], strict=False)}


def new_words(text: str, pool: Sequence[str]) -> list[str]:
    """내용 낱말 가운데 앞 두 글자가 pool 의 어디에도 없는 것 (띄어쓰기·활용 무시)."""
    known = _pairs(claims.squash(" ".join(pool)))
    return list(dict.fromkeys(w for w in _words(text) if not _pairs(w[:2]) & known))


UNRELATED_WORDS = 4  # 내용 낱말이 이만큼은 있어야 "이어지지 않는 문장" 으로 본다
UNRELATED_SHARE = 0.7


def unrelated(text: str, pool: Sequence[str]) -> bool:
    words = set(_words(text))
    return (
        len(words) >= UNRELATED_WORDS and len(new_words(text, pool)) >= len(words) * UNRELATED_SHARE
    )


# 흔한 기술 이름(LiDAR·YOLO …)도 원문에 없으면 새 내용이다. 단위는 수치 대조가 본다.
_LATIN = re.compile(r"(?<![A-Za-z\d])[A-Za-z][A-Za-z0-9\-]{2,}")
_WEB = re.compile(r"(?:https?://|www\.)\S+")


# ── 5. 문장 하나의 판정 ────────────────────────────────────
def judge(
    sentence: str, source: Source, cell_texts: Sequence[str] = (), instruction: str = ""
) -> str | None:
    """받아들이지 않을 까닭(`DROP_MESSAGES` 의 key). 받아들이면 None."""
    if has_internal_id(sentence) or _LABEL.search(sentence):
        return "format"
    if claims.squash(sentence).rstrip(".") in claims.squash(source.text):
        return None  # 원문 그대로
    if len(sentence) > MAX_SENTENCE:
        return "long_sentence"
    allowed = [source.text, *cell_texts, *source.grounds]
    given = [*allowed, instruction] if instruction else allowed
    if set(foreign_script_chars(sentence)) - set("".join(given)):
        return "foreign"
    if achieved(sentence, source.text):
        return "achieved"
    # 수·이름은 사용자가 준 것을 받지만 '최초'·'유일' 은 사용자가 시켜도 자료가 있어야 한다
    hay = claims.squash(" ".join(allowed))
    if any(w not in hay for w in claims.superlatives(sentence)):
        return "superlative"
    latin = {w.lower() for w in _LATIN.findall(" ".join(given))}
    if any(w.lower() not in latin for w in _LATIN.findall(_WEB.sub(" ", sentence))):
        return "latin_name"
    if reason := claims.invented(
        _plain_plan(_IDIOM.sub(" ", tidy_numbers(sentence))), _widened(given)
    ):
        return reason
    if swapped_units(sentence, given):
        return "number"
    return "unrelated" if unrelated(sentence, given) else None


# ── 6. 뜻이 바뀌었는지 ─────────────────────────────────────
_NEGATION = re.compile(
    r"지\s*(?:않|못|아니|말)|않(?=[는은을고으아])|없(?=[다는음이을고으어])|못\s*(?=하|한|했|해)|불가|불필요"
    r"|아니(?=[다며라고])|아닌|(?<![가-힣])안\s+(?=되|된|하|한)"
)
_UP = re.compile(r"증가|늘[리려어린]|높[이여아인]|상승|향상|확대|강화")
_DOWN = re.compile(r"감소|줄[이여어인]|낮[추춰아춘]|하락|저하|축소|완화|단축|절감")
_HEDGE = re.compile(r"수\s*있|기대|예상|추정|가능성|전망|우려|것으로\s*보")
_BOUND = re.compile(
    r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:[가-힣]{1,3}?|%|[A-Za-z]{1,4})?\s*(이상|이하|초과|미만|이내)"
)


def _bounds(text: str) -> dict[str, str]:
    return {m[1].replace(",", ""): m[2] for m in _BOUND.finditer(text)}


def _bound_changes(before: str, after: str) -> list[str]:
    a, b = _bounds(before), _bounds(after)
    here = {m.replace(",", "") for m in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", after)}
    there = {m.replace(",", "") for m in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", before)}
    return [
        f"{n} {a.get(n, '')}".strip() + " → " + f"{n} {b.get(n, '')}".strip()
        for n in dict.fromkeys([*a, *b])
        if n in here and n in there and a.get(n) != b.get(n)
    ]


def _turned(before: str, after: str) -> bool:
    up, down = bool(_UP.search(before)), bool(_DOWN.search(before))
    return (up and not down and bool(_DOWN.search(after))) or (
        down and not up and bool(_UP.search(after))
    )


def _notice(code: str, items: Iterable[str] = ()) -> RewriteNotice:
    return RewriteNotice(code=code, message=NOTICE_MESSAGES[code], items=list(items)[:MAX_ITEMS])


def notices(
    after: str, source: Source, cell_texts: Sequence[str] = (), instruction: str = ""
) -> list[RewriteNotice]:
    """받아들인 글에서 사람이 볼 것 — 문단 전체로 견준다."""
    before = source.text
    out: list[RewriteNotice] = []
    if lost := lost_numbers(before, after):
        out.append(_notice("number_lost", lost))
    if _reordered(before, after):
        out.append(_notice("number_order"))
    if changed := _bound_changes(before, after):
        out.append(_notice("bound_changed", changed))
    if len(_NEGATION.findall(before)) != len(_NEGATION.findall(after)):
        out.append(_notice("negation_changed"))
    if _turned(before, after):
        out.append(_notice("direction_changed"))
    if _HEDGE.search(before) and not _HEDGE.search(after):
        out.append(_notice("hedge_lost"))
    if _done(before) and not _PLAN.search(before) and _PLAN.search(after):
        out.append(_notice("done_to_plan"))
    if unclear := _tense_unclear(after, before):
        out.append(_notice("tense_unclear", unclear))
    if fresh := new_items(after, [before]):
        known = [before, *cell_texts, *source.grounds]
        mine = new_items(after, known) if instruction else []
        other = [x for x in fresh if x not in mine]
        if mine:
            out.append(_notice("from_instruction", mine))
        if other:
            out.append(_notice("from_elsewhere", other))
    if words := new_words(after, [before, *cell_texts, *source.grounds, instruction]):
        out.append(_notice("new_words", words))
    return out


# ── 7. 차이 ───────────────────────────────────────────────
_TOKEN = re.compile(r"\s+|\S+")


def diff(before: str, after: str) -> list[DiffPart]:
    """낱말 단위 차이. same + del 을 이으면 before, same + add 를 이으면 after 다."""
    a, b = _TOKEN.findall(before), _TOKEN.findall(after)
    steps: list[tuple[str, str]] = []  # (빠진 글, 들어온 글) — 같으면 ("", "") 대신 아래 same
    out: list[DiffPart] = []

    def flush() -> None:
        gone, come = "".join(x for x, _ in steps), "".join(y for _, y in steps)
        steps.clear()
        if gone:
            out.append(DiffPart(op="del", text=gone))
        if come:
            out.append(DiffPart(op="add", text=come))

    codes = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    for n, (op, i1, i2, j1, j2) in enumerate(codes):
        old, new = "".join(a[i1:i2]), "".join(b[j1:j2])
        if op != "equal":
            steps.append((old, new))
        elif not old.strip() and 0 < n < len(codes) - 1:
            steps.append((old, old))  # 바뀐 말 사이의 빈칸 — 조각나지 않게 함께 묶는다
        else:
            flush()
            out.append(DiffPart(op="same", text=old))
    flush()
    return out


# ── 8. AI 의 답 → 후보 ─────────────────────────────────────
def label(index: int) -> str:
    return f"p{index + 1}"


def parse(data: Any, count: int) -> dict[int, list[str]] | None:
    """`{"paragraphs": [{"ref": "p1", "texts": ["…"]}]}` → {고른 문단 순서: 글들}. 꼴이 다르면 None.
    모르는 표식은 버리고, 같은 표식이 또 오면 처음 것만 쓴다."""
    rows = data.get("paragraphs") if isinstance(data, Mapping) else None
    if not isinstance(rows, list):
        return None
    refs = {label(i): i for i in range(count)}
    out: dict[int, list[str]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        at, texts = refs.get(str(row.get("ref"))), row.get("texts")
        if isinstance(texts, str):
            texts = [texts]
        if at is None or at in out or not isinstance(texts, list):
            continue
        if all(isinstance(t, str) for t in texts):
            out[at] = [t for t in texts if t.strip()]
    return out or None


@dataclass
class Assessed:
    changes: list[PassageChange] = field(default_factory=list)
    retry: list[str] = field(default_factory=list)  # 다시 시킬 때 덧붙일 말 (길이·문단 수)


def assess(
    answer: Mapping[int, Sequence[str]],
    sources: Sequence[Source],
    originals: Sequence[EditParagraph],
    *,
    allow: EditAllow,
    action: RewriteAction,
    room: int,
    max_pieces: int,
    mark: str,
    cell_texts: Sequence[str] = (),
    instruction: str = "",
) -> Assessed:
    """검사를 지난 후보. room = 그 자리에 둘 수 있는 문단 수, mark = 새 문단 번호에 넣을 값."""
    out = Assessed()
    pieces = {i: [p for t in texts if (p := clean_piece(t, sources[i].text))]
              for i, texts in answer.items()}  # fmt: skip
    crowded = sum(len(pieces.get(i) or [""]) for i in range(len(sources))) > room
    if crowded:
        out.retry.append(f"문단은 모두 합해 {room}개까지입니다. 나누지 마십시오.")
    for i, (src, original) in enumerate(zip(sources, originals, strict=True)):
        texts = pieces.get(i)
        change = PassageChange(
            id=src.id,
            before=src.text,
            blocks=[original],
            diff=diff(src.text, src.text),
        )
        out.changes.append(change)
        if not texts:
            change.notices.append(_notice("not_answered"))
            continue
        if len(texts) > max_pieces or (crowded and len(texts) > 1):
            if not crowded:
                out.retry.append(f"{label(i)}: 한 문단은 {max_pieces}개까지만 나눌 수 있습니다.")
            change.notices.append(_notice("too_many"))
            continue
        longest = max(allow.max_chars, len(src.text))
        if any(len(t) > longest for t in texts):
            out.retry.append(f"{label(i)}: 한 문단은 {longest}자까지입니다. 더 짧게 쓰십시오.")
            change.notices.append(_notice("too_long"))
            continue
        ratio = sum(map(len, texts)) / max(len(src.text), 1)
        off = not action.min_ratio <= ratio <= action.max_ratio
        if off:
            low, high = int(len(src.text) * action.min_ratio), int(len(src.text) * action.max_ratio)
            out.retry.append(f"{label(i)}: 글자 수를 {low}~{high}자로 맞추십시오.")
        kept: list[str] = []
        for text in texts:
            good: list[str] = []
            for s in sentences(text):
                reason = judge(s, src, cell_texts, instruction)
                if reason is None:
                    good.append(s)
                else:
                    change.dropped.append(
                        DroppedSentence(text=s, reason=reason, message=DROP_MESSAGES[reason])
                    )
            if good:
                kept.append(" ".join(good))
        if not kept:
            continue
        if [flat(src.text)] == kept:
            change.state = "same"
            continue
        change.state = "changed"
        change.blocks = _blocks(kept, src, allow, f"{mark}{i}")
        change.diff = diff(src.text, "\n".join(kept))
        if change.dropped:
            change.notices.append(_notice("sentence_dropped"))
        change.notices += notices(" ".join(kept), src, cell_texts, instruction)
        if len(kept) > 1 and src.grounds:
            change.notices.append(_notice("split_grounds"))
        if off:
            change.notices.append(_notice("length_off"))
    return out


def _blocks(texts: Sequence[str], src: Source, allow: EditAllow, mark: str) -> list[EditParagraph]:
    """첫 문단이 원래 번호를 잇고 나머지는 새 번호 + `from`. 굵게 한 말은 남아 있으면 잇는다."""
    out: list[EditParagraph] = []
    for n, text in enumerate(texts):
        bold = emphasis.carry(src.bold, text) if allow.bold else []
        first = n == 0
        out.append(
            EditParagraph(
                id=src.id if first else f"n:ai{mark}-{n}",
                runs=edit_map.runs_of(text, bold),
                split_from=src.split_from if first else (src.split_from or src.id),
            )
        )
    return out


def summary(changes: Sequence[PassageChange]) -> tuple[str, str]:
    """(status, 화면에 보일 말)."""
    if any(c.state == "changed" for c in changes):
        return "ok", ""
    if any(c.dropped for c in changes):
        return "none", NONE_DROPPED
    return "none", NONE_SAME if all(c.state == "same" for c in changes) else NONE_OTHER


# ── 9. AI 에게 보내는 글 ───────────────────────────────────
def _doc(id_: str, text: str) -> str:
    return trust.wrap_untrusted([Chunk(chunk_id=id_, doc_id=id_, ordinal=0, text=text)])


def build_prompt(
    sources: Sequence[Source],
    *,
    title: str,
    action: RewriteAction,
    allow: EditAllow,
    room: int,
    max_pieces: int,
    cell_texts: Sequence[str] = (),
    context: Sequence[tuple[str, str]] = (),
    ground_chars: int = 1500,
    instruction: str = "",
) -> str:
    """문서의 글·근거 자료는 비신뢰 구획(`<doc>`) 안에만, 사용자의 요청은 구획 밖의 한 줄."""
    parts = [f"[요청] {action.label} — {flat(action.prompt)}"]
    if instruction:
        parts.append(f'[사용자의 요청] "{trust.escape_untrusted(flat(instruction))}"')
    parts += [
        f"[칸 이름] {trust.escape_untrusted(flat(title))}",
        trust.UNTRUSTED_NOTICE,
        "[고칠 문단]",
        *(_doc(label(i), s.text) for i, s in enumerate(sources)),
    ]
    if rest := "\n".join(t for t in cell_texts if t):
        parts += ["[같은 칸의 다른 글 — 고치지 않는다]", _doc("cell", rest)]
    grounds = [(i, g) for i, s in enumerate(sources) for g in s.grounds if g and ground_chars]
    if grounds:
        parts.append("[문단에 이어진 근거 자료 — 그 문단의 사실을 확인할 때만 쓴다]")
        parts += [f"{label(i)} 의 근거\n{_doc(f'g{n + 1}', g[:ground_chars])}"
                  for n, (i, g) in enumerate(grounds)]  # fmt: skip
    if context:
        parts.append("[문서의 다른 칸 — 흐름만 본다. 여기의 수·이름·사실을 옮기지 않는다]")
        parts += [_doc(f"ctx{n + 1}", f"{t}\n{body}") for n, (t, body) in enumerate(context)]
    pieces = min(max_pieces, room - len(sources) + 1)
    split = "나누지 않는다" if pieces <= 1 else f"문단 하나를 {pieces}개까지 나눌 수 있다"
    low, high = int(action.min_ratio * 100), int(action.max_ratio * 100)
    parts += [
        f"[길이] 문단마다 원래 글자 수의 {low}~{high}%, 한 문단 {allow.max_chars}자까지. {split}. "
        "문단을 합치지 않는다.",
        "[출력] 지시한 모양의 JSON 객체 하나.",
    ]
    return "\n\n".join(parts)
