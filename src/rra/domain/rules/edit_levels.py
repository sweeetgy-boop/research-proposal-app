"""고친 글의 알림을 두 단계로 가른다 (ADR 0148) — 순수 함수. 단계는 여기서만 정한다.

- **경고**(`warn`): 뜻이 바뀌었거나 바뀌었을 수 있다 — 대상, 수, 단위, 조건, 부정, 때(예정·규칙·
  완료), 할 일, 기관, 출처. 없던 장비·장소·방법·조직·자료·횟수·때가 끼어든 것도 여기다.
- **옅은 표시**(`faint`): 꾸밈말이 더해지거나 빠졌거나 결만 달라졌다. 원문과 고친 구절을 나란히
  보인다.

견주는 AI 는 **무엇이 바뀌었는지**(갈래)만 답한다. 갈래의 단계는 이 표가 정하고, 규칙이 더 무겁게
볼 까닭을 알면(`weigh`) 경고를 택한다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from rra.domain.models.edit_rewrite import NoticeLevel
from rra.domain.rules import edit_meaning, edit_measures, edit_names, edit_swaps, edit_words
from rra.domain.rules import invented_claims as claims

# 갈래 → 화면 문구. 지시문(`edit_compare.md`)의 갈래와 같다
WARN_KINDS: dict[str, str] = {
    "target": "누가·무엇이나 하는 일의 대상이 원래 글과 다를 수 있습니다.",
    "new": "원래 글에 없는 내용이 더해졌을 수 있습니다.",
    "source": "기관이나 출처가 원래 글과 다를 수 있습니다.",
    "part": "일부인지 전체인지, '만' 같은 한정이 걸리는 범위가 원래 글과 다를 수 있습니다.",
    "pair": "수와 그 대상의 짝이 원래 글과 다를 수 있습니다.",
    "converse": "말의 방향이 원래 글과 거꾸로일 수 있습니다.",
    "bound": "조건(이상·이하, 때, 경우)이 원래 글과 다를 수 있습니다.",
    "negation": "부정하는 말이 원래 글과 다를 수 있습니다.",
    "unit": "단위나 기준이 원래 글과 다를 수 있습니다.",
    "cause": "원래 글은 까닭이라고 하지 않았는데 까닭으로 이었을 수 있습니다.",
    "refer": "“이는”·“이러한” 같은 말이 원래 글과 다른 것을 가리킬 수 있습니다.",
    "force": "늘 하는 일·해야 하는 일·권하는 일·계획한 일·이미 한 일이 원래 글과 다를 수 있습니다.",
    "lost": "원래 글에 있던 조건·대상·내용이 빠졌을 수 있습니다.",
}
FAINT_KINDS: dict[str, str] = {
    "decor": "원래 글에 없던 꾸밈말이 더해졌습니다.",
    "omitted": "원래 글에 있던 말이 빠졌습니다.",
    "nuance": "뜻은 비슷하지만 말의 결이 다릅니다.",
}
KINDS = {**WARN_KINDS, **FAINT_KINDS}
# 뜻이 아니라 글의 모양이나 어디서 온 말인지를 알리는 것
_FAINT_CODES = frozenset({"from_instruction", "split_grounds", "length_off"})
# AI 가 "같다" 고 콕 집어 답해야 지워지는 갈래 — 답이 없으면 남는다
CONFIRMED = frozenset({"negation", "pair", "bound", "unit", "force", "converse", "part"})


def level_of(code: str) -> NoticeLevel:
    """알림의 단계. 모르는 갈래는 경고다."""
    faint = code in _FAINT_CODES or code.removeprefix("ai_") in FAINT_KINDS
    return "faint" if faint else "warn"


# 빠지면 뜻이 달라지는 말 — 한정·조건·단서
_CLAUSE = re.compile(
    r"[가-힣](?:으?면|거든)(?=[\s,]|$)|(?:때|경우)(?:에|에만|에는|는|만)?(?=[\s,]|$)|(?<![가-힣])(?:다만|단)(?=[\s,])"
    r"|[가-힣](?:만|뿐|까지|부터|마다)(?=[\s,.은을이의]|$)|(?<![가-힣])(?:일부|모든|모두|전체|대부분)"
)


# 자리 말 — 언제·어떤 때인지를 말한다. 같은 자리를 가리키는 말끼리 한 이름으로 묶는다
_TAIL = r"(?:에|에는|에도|에만|에야|의|까지|부터|마다|로|이면)?(?=[\s,.]|$)"
_PLACES = tuple(
    (name, re.compile(rf"(?<=[가-힣\d])\s?(?:{words}){_TAIL}"))
    for name, words in (
        ("after", r"이후|직후|(?<=[은ㄴ가-힣]\s)(?:뒤|후|다음)|(?<=[가-힣]{2})후"),
        ("before", r"이전|직전|(?<=기\s)전|(?<=기)전"),
        ("when", r"(?<=\s)(?:때|시|경우)|(?<=[가-힣]{2})시"),
        ("while", r"동안|(?<=\s)(?:중|사이)"),
    )
)
_HOURS = re.compile(
    r"(?<![가-힣])(?:새벽|아침|점심|저녁|한밤|한낮|밤|낮|오전|오후|야간|주간|심야|평일|주말|휴일|봄|여름|가을|겨울|봄철"
    rf"|여름철|가을철|겨울철|상반기|하반기|올해|내년|작년|지난해|오늘|어제|내일|연초|연말|월초|월말){_TAIL}"
)
_FINDING = re.compile(
    r"(?:조사|분석|시험|측정|실험|검토|설문|연구|평가|점검|통계|자료|보고서?)\s*(?:결과|에\s*따)"
)
_GROW = re.compile(r"(?<![가-힣])키[우운워울웠]")
_ON = re.compile(r"[가-힣]{2}(?:[을를]|에게|께|한테)(?=\s|$)|[가-힣]{3}[이가](?=\s|$)")
_DENIES = re.compile(r"(?<!그치)(?<!머물)(?<!머무르)지\s*(?:는\s*|도\s*)?(?:않|못)")


def _whens(text: str) -> set[str]:
    return {name for name, pattern in _PLACES if pattern.search(text)}


def _bodies(text: str) -> set[str]:
    """기관·단체·출처를 말하는 구절."""
    named = [*claims.org_names(text), *claims.source_phrases(text), *edit_names.proper(text, [])]
    named += [*edit_names.grounds(text, []), *(m[0] for m in _FINDING.finditer(text))]
    return {claims.squash(claims.stem(x)) for x in named}


def _conditional(text: str) -> bool:
    return bool(_CLAUSE.search(text) or _whens(text) or _HOURS.search(text))


def _reversed(mine: str, theirs: str) -> bool:
    """방향이나 맞짝 말이 거꾸로인가 — "줄인다" → "키운다", "오전" → "오후"."""
    a, b = (edit_meaning.poles(_GROW.sub("늘리", x)) for x in (mine, theirs))
    turned = {(n, -s) for n, s in b if (n, s) not in a}
    return bool(a & turned) or edit_meaning.opposed(mine, theirs)


def weigh(
    kind: str,
    mine: str,
    theirs: str,
    sentence: str,
    before: str,
    pool: Sequence[str],
    doubted: Sequence[str] = (),
) -> str:
    """AI 가 옅게 본 갈래를 규칙으로 다시 본다. mine·theirs = 고친 구절·원문 구절, before = 고른
    문단, pool = 허용 글, doubted = 규칙이 바뀐 말이라고 의심한 말. 돌려주는 것은 갈래다."""
    if kind == "omitted":
        return "lost" if _needed(theirs) else kind
    if kind == "decor":
        if _bodies(mine) - _bodies(theirs):
            return "source"
        return "new" if brings_fact(mine, sentence, before, pool) else kind
    if kind == "nuance":
        return _turned(mine, theirs) or (
            "target" if any(touches(w, mine) for w in doubted) else kind
        )
    return kind


def touches(word: str, quote: str) -> bool:
    """규칙이 의심한 말과 AI 가 짚은 구절이 같은 자리인가."""
    a, b = claims.squash(word), claims.squash(quote)
    return bool(a and b) and (
        a in b or b in a or bool(edit_words.heads(a) & edit_words.heads(quote))
    )


def _needed(theirs: str) -> bool:
    """빠지면 뜻이 달라지는 말인가 — 조건·때·부정·수·기관·출처, 일과 그 대상."""
    return bool(
        _conditional(theirs)
        or edit_meaning.NEGATION.search(theirs)
        or edit_measures.measures(theirs)
        or _bodies(theirs)
        or _ON.search(theirs)
        or any(edit_swaps.is_verb(w) for w in theirs.split())
        or edit_meaning.causes("", theirs)
    )


def _turned(mine: str, theirs: str) -> str:
    """결만 다르다고 한 두 구절이 실제로는 무엇이 달라졌는가. 없으면 빈 글."""
    if not theirs or not mine:
        return ""
    if _changed_fact(mine, theirs):
        return "force" if edit_meaning.NEGATION.search(mine + theirs) is None else "negation"
    if _reversed(mine, theirs):
        return "converse"
    if edit_meaning.limits(f"{theirs} ", f"{mine} "):  # 구절 끝의 "만" 도 본다
        return "part"
    if _whens(mine) != _whens(theirs) or set(_HOURS.findall(mine)) != set(_HOURS.findall(theirs)):
        return "bound"
    if _bodies(mine) != _bodies(theirs):
        return "source"
    if [m for m in edit_measures.measures(mine) if not edit_measures.all_known([m], [theirs])]:
        return "unit"
    return ""


def brings_fact(mine: str, sentence: str, before: str, pool: Sequence[str]) -> bool:
    """더한 말에 새 이름씨나 수·까닭·부정이 들었는가 — 꾸밈말이 아니라 새 사실이다. 원문의 말을 이어
    풀어 쓴 "측정은" → "측정 작업은" 은 아니다."""
    if _conditional(mine) or _DENIES.search(mine):
        return True
    fresh = edit_words.new_nouns(sentence, pool, before)
    if any(w in mine or mine in w for w in fresh):
        return True
    return bool(
        [m for m in edit_measures.measures(mine) if not edit_measures.all_known([m], pool)]
        or edit_meaning.causes(before, mine)
        or edit_meaning.asides(before, mine)
        or claims.latin_names(mine)
    )


def _changed_fact(mine: str, theirs: str) -> bool:
    """결만 다르다고 한 두 구절에서 부정이나 할 일의 세기가 달라졌는가."""
    if not theirs or not mine:
        return False
    denied = [bool(edit_meaning.NEGATION.search(x)) for x in (mine, theirs)]
    return denied[0] != denied[1] or bool(edit_meaning.force(theirs, mine))
