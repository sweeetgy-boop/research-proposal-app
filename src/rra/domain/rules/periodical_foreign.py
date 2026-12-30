"""외국 자료를 우리말로 옮긴 문장과 견줄 때 더 허용하는 글 (ADR 0147) — 순수 함수.

"285 cities" 를 "285개 도시" 로 옮기는 것은 지어낸 것이 아니다. 수는 자료의 것과 꼭 같아야 하고,
세는 말만 옮긴 사람이 고른다. 이것이 없으면 옳은 요약의 절반이 넘게 버려진다.
"""

from __future__ import annotations

import re

from rra.domain.rules.periodical_numbers import facts_in
from rra.domain.rules.periodical_values import in_korean, is_foreign

_COUNTERS = ("개", "건", "명", "곳", "대", "회", "가지")
# 단위가 붙은 수("30%"·"12 km"·"2027년")와 소수에는 세는 말을 붙이지 않는다
_PLAIN = re.compile(
    r"(?<![\d.,A-Za-z/-])(\d{1,3}(?:,\d{3})+|\d{1,6})(?![\d.]*\d|,\d|\s?[%°℃/]|[A-Za-z가-힣]"
    r"|\s(?:[kcmµ]?m|[kM]?Pa|[kM]?N|[kM]?W|[kM]?V|[kMG]?Hz|kg|mph|dB|s|h|t|K)\b)"
)


def allowed(text: str) -> str:
    """자료의 글과, 외국 글이면 그 수의 우리말 꼴."""
    said = in_korean(text)
    if not is_foreign(text):
        return text if said == text else f"{text}\n{said}"
    counts = dict.fromkeys(_PLAIN.findall(said))
    counted = [f"{n}{c}" for n in counts for c in _COUNTERS]
    return "\n".join([text, said, " / ".join(f.text for f in facts_in(said)), " / ".join(counted)])
