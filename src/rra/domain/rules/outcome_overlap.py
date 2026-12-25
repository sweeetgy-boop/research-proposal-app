"""다른 종류에 겹쳐 나온 같은 성과 (ADR 0122) — 순수 함수. 특허·논문은 여기에 오지 않는다.

`same_outcome(a, b)` 는 두 이름이 **같은 성과물**인가를 본다. 종류가 다르므로 비슷하기만 한 것은
남긴다 — 다음 차이만 봐주고, 나머지 낱말이 **차례까지 모두 같아야** 같은 성과다:

- 꼬리: 안·(안)·초안·개정·제정, 문서 이름 뒤의 신설·보완·작성 …
- 띄어쓰기("유휴공간"·"유휴 공간")·문장부호·조사·이어 주는 말("위한"·"및")
- 뜻을 바꾸지 않는 앞말("철도역사"·"역사", 설정 `loose_prefixes`)

낱말 하나라도 더 붙으면("점검 작업 매뉴얼"과 "점검 작업 안전 매뉴얼") 다른 성과다.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from itertools import zip_longest

from rra.domain.models.outcomes import AcrossKindsRule
from rra.domain.rules.outcome_facts import base_of, words_of

_LINKS: frozenset[str] = frozenset("위한 위해 통한 따른 관한 의한 등 또는".split())
# 이름 끝에서 떼는 말 — 산출물이 아니라 그 상태를 가리킨다
_DRAFT_TAILS: frozenset[str] = frozenset("안 초안 시안 개정 제정 제 제개정".split())
# 문서 이름("… 기준 보완") 뒤에서만 떼는 말 — "승강장 조명 개선"의 개선은 성과 자체다
_WORK_TAILS: frozenset[str] = frozenset("신설 보완 개선 마련 수립 작성".split())
# 앞말과 붙어 기관 이름이 되는 말 — "철도공사"는 "공사"가 아니다
_ORG_TAILS: tuple[str, ...] = ("공사", "공단", "연구원", "협회", "학회")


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


def _plain(words: Sequence[str], loose: Collection[str]) -> str:
    """조사와 뜻을 바꾸지 않는 앞말을 떼고 이어 붙인 글("철도역사의 냉방"·"철도 역사 냉방" →
    "역사냉방"). 앞말을 떼면 한 글자만 남거나 기관 이름이던 말은 그대로 둔다."""
    out: list[str] = []
    for word, after in zip_longest(words, words[1:], fillvalue=""):
        base = base_of(word)
        if base in loose and not after.startswith(_ORG_TAILS):
            continue
        rests = (base[len(p) :] for p in loose if base.startswith(p))
        out.append(next((r for r in rests if len(r) >= 2 and not r.startswith(_ORG_TAILS)), base))
    return "".join(out)


def same_outcome(a: str, b: str, rule: AcrossKindsRule, *, doc_words: Collection[str] = ()) -> bool:
    """두 이름이 같은 성과물인가(순서를 바꿔 물어도 같다). `doc_words` 는 문서를 가리키는 낱말."""
    wa, wb = _core(a, doc_words), _core(b, doc_words)
    if not wa or not wb:
        return False
    if "".join(wa) == "".join(wb):  # "고속 선로" = "고속선로" — 조사처럼 보이는 끝 글자를 떼기 전
        return True
    pa, pb = _plain(wa, rule.loose_prefixes), _plain(wb, rule.loose_prefixes)
    return bool(pa) and pa == pb
