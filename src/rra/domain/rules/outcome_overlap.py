"""다른 종류에 겹쳐 나온 같은 성과 (ADR 0122) — 순수 함수. 특허·논문은 여기에 오지 않는다.

`same_outcome(a, b)` 는 두 이름이 **같은 성과물**인가를 본다. 종류가 다르므로 비슷하기만 한 것은
남기고, 다음이 모두 맞을 때만 같다고 한다:

1. 꼬리(안·(안)·초안·개정·제정, 문서 이름 뒤의 신설·보완·작성 …)를 뗀 **끝말이 같다** —
   "분석 방법"과 "분석 프로그램", "측정 장치"와 "측정 장치 시제품"은 다른 성과다.
2. 다른 낱말이 **한쪽에만** 있다. 양쪽에 있으면("상행 …"과 "하행 …") 바꿔 쓴 것이라 다른 성과다.
3. 한쪽에만 있는 말이 적다 — 낱말 겹침 비율이 `word_overlap` 이상. 숫자가 든 말이면 다른 성과다.

띄어쓰기 차이("유휴공간"·"유휴 공간")와 뜻을 바꾸지 않는 앞말("철도역사"·"역사", 설정
`loose_prefixes`)은 같은 낱말로 본다.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from rra.domain.models.outcomes import AcrossKindsRule
from rra.domain.rules.outcome_facts import base_of, words_of

_LINKS: frozenset[str] = frozenset("위한 위해 통한 따른 관한 의한 등 또는".split())
# 이름 끝에서 떼는 말 — 산출물이 아니라 그 상태를 가리킨다
_DRAFT_TAILS: frozenset[str] = frozenset("안 초안 시안 개정 제정 제 제개정".split())
# 문서 이름("… 기준 보완") 뒤에서만 떼는 말 — "승강장 조명 개선"의 개선은 성과 자체다
_WORK_TAILS: frozenset[str] = frozenset("신설 보완 개선 마련 수립 작성".split())


def _core(title: str, doc_words: Collection[str]) -> list[str]:
    """이름의 낱말 — 이어 주는 말과 꼬리를 뗀 것. 모두 꼬리면 있는 그대로."""
    words = [w for w in words_of(title) if w not in _LINKS]
    out = list(words)
    while out:
        last = out[-1]
        if last in _DRAFT_TAILS or (
            last in _WORK_TAILS and len(out) > 1 and out[-2].endswith(tuple(doc_words))
        ):
            out.pop()
        elif len(last) > 2 and last.endswith("안"):
            out[-1] = last[:-1]
        else:
            break
    return out or words


def _split_like(words: Sequence[str], other: Sequence[str]) -> list[str]:
    """붙여 쓴 낱말을 상대가 띄어 쓴 대로 나눈다("유휴공간" → 유휴, 공간)."""
    runs = {
        "".join(other[i:j]): list(other[i:j])
        for i in range(len(other))
        for j in range(i + 2, len(other) + 1)
    }
    return [part for w in words for part in runs.get(w, [w])]


def _plain(word: str, loose: Sequence[str]) -> str:
    """조사와 뜻을 바꾸지 않는 앞말을 뗀 낱말("철도역사의" → "역사"). 한 글자만 남으면 둔다."""
    base = base_of(word)
    rests = (base[len(p) :] for p in loose if base.startswith(p))
    return next((r for r in rests if len(r) >= 2), base)


def same_outcome(a: str, b: str, rule: AcrossKindsRule, *, doc_words: Collection[str] = ()) -> bool:
    """두 이름이 같은 성과물인가(순서를 바꿔 물어도 같다). `doc_words` 는 문서를 가리키는 낱말."""
    wa, wb = _core(a, doc_words), _core(b, doc_words)
    if not wa or not wb:
        return False
    if "".join(wa) == "".join(wb):
        return True
    wa, wb = _split_like(wa, wb), _split_like(wb, wa)
    wa = [_plain(w, rule.loose_prefixes) for w in wa]
    wb = [_plain(w, rule.loose_prefixes) for w in wb]
    if wa[-1] != wb[-1]:
        return False
    sa, sb = set(wa), set(wb)
    if sa - sb and sb - sa:
        return False
    extra = sa ^ sb
    if any(ch.isdigit() for w in extra for ch in w):
        return False
    if extra <= set(rule.loose_prefixes):
        return True
    return 2 * len(sa & sb) / (len(sa) + len(sb)) >= rule.word_overlap
