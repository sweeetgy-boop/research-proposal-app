"""우리말로 옮기고 원어를 붙인 이름 — "린다우대학교(Lindau University)" (ADR 0147). 순수 함수.

괄호가 붙은 낱말은 공용 검사(`invented_claims`)가 기관 이름으로 읽지 못해 그냥 지나간다. 그래서
여기서 따로 본다. **풀어 주는 검사가 아니라 더하는 검사다** — 원어 없이 우리말 이름만 쓴 문장은 공용
검사가 전처럼 버린다. 옮긴 소리가 맞는지는 알 수 없다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from rra.domain.rules import invented_claims as claims

_PAIR = re.compile(r"((?:[가-힣]+ ){0,2}[가-힣]{2,})\s?[(（]([^()（）\n]{1,120})[)）]")
BRACKET = re.compile(r"([가-힣])[(（][^()（）\n]*[)）]")  # 이름에 붙은 괄호
# 우리말 이름의 끝말 → 원어에 있어야 하는 갈래 말. 긴 끝말이 먼저. 표에 없는 끝말은 짝을 모른다
_KINDS = (
    ("대학교 대학", "University College Polytechnic School Universität Université Universidad"),
    ("연구원 연구소 기술원 과학원", "Institute Institution Research Laboratory Laboratories"),
    ("센터", "Center Centre"),
    ("위원회", "Commission Committee Board Council"),
    ("협회 학회 연맹", "Association Society Federation Union Institution"),
    ("기구", "Organization Organisation Agency"),
    ("재단", "Foundation Trust"),
    ("은행", "Bank"),
    ("그룹", "Group"),
    ("공사 공단 회사", "Corporation Company Authority Agency"),
    ("청 처 국", "Administration Agency Authority Office Bureau Board Service"),
    ("부", "Ministry Department"),
)
_SMALL = {"of", "for", "and", "the", "in", "on", "at", "de", "di", "der", "für", "&"}


def _said(original: str, source: str) -> bool:
    """원어가 자료에 글자 그대로, 낱말째 있는가."""
    words = r"\s+".join(map(re.escape, original.split()))
    return re.search(rf"(?<![\w-]){words}(?![\w-])", source) is not None


def _of_kind(name: str, original: str) -> bool:
    """두 낱말 이상의 고유한 이름이고, 갈래 말이 우리말의 끝말과 짝이 맞는가."""
    words = original.split()
    if len(words) < 2 or not all(w in _SMALL or w[0].isupper() for w in words):
        return False
    kinds = next((k for ends, k in _KINDS if name.endswith(tuple(ends.split()))), "")
    return bool(set(kinds.split()) & set(words))


def invented(text: str, sources: Sequence[str]) -> str | None:
    """원어를 붙인 이름을 믿을 수 없는 까닭(`invented_claims` 의 갈래 이름). `sources` 는 그 문장이
    가리킨 소식의 글뿐이다. 기관·법·계획의 이름과 "최초" 같은 말만 본다."""
    hay = "\n".join(sources)
    for name, original in _PAIR.findall(text):
        why = claims.invented(name, sources)
        if why in ("policy_name", "superlative"):
            return why
        original = original.split(",")[0].strip()
        if claims.is_part(name) and original[:1].islower():  # "접합부(joint)" 는 부위다
            continue
        if why == "org" and not (_said(original, hay) and _of_kind(name, original)):
            return why
    return None


def joined(text: str) -> str:
    """이름과 괄호 사이의 빈칸을 뺀 글 — 빈칸이 있으면 공용 검사가 이름만 떼어 읽는다. `invented`
    를 지난 글에만 쓴다."""
    return _PAIR.sub(r"\1(\2)", text)
