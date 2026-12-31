"""기관의 정식 이름 (ADR 0150) — 줄여 쓰면 다른 기관과 헷갈리는 이름. 순수 함수.

설정 `proper_names` 의 줄임말을 AI 글에서는 정식 이름으로 바꾸고, 사람이 쓴 글이면 알리기만 한다.
기사의 원래 제목은 바꾸지 않는다. 더 긴 낱말의 한 토막("철도연구원" 속의 "철도연")은 줄임말이
아니다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from typing import Any

from pydantic import BaseModel

# 줄임말 뒤에 붙을 수 있는 조사. "도"는 뺀다 — "철도연도"
_JOSA = r"(?:은|는|이|가|을|를|의|과|와|에|에서|에게|으로|이나|까지|부터|만)?(?![가-힣])"


@lru_cache(maxsize=8)
def _pattern(shorts: tuple[str, ...]) -> re.Pattern[str]:
    every = "|".join(re.escape(s) for s in sorted(shorts, key=len, reverse=True))
    return re.compile(rf"(?<![가-힣])(?:{every})(?={_JOSA})")


def shortened(text: str, names: Mapping[str, Sequence[str]]) -> list[tuple[str, str]]:
    """글에 있는 줄임말 — [(줄임말, 정식 이름)]."""
    out: list[tuple[str, str]] = []
    for full, shorts in names.items():
        if shorts:
            out += [(m[0], full) for m in _pattern(tuple(shorts)).finditer(text)]
    return list(dict.fromkeys(out))


def proper(text: str, names: Mapping[str, Sequence[str]]) -> str:
    for full, shorts in names.items():
        if shorts:
            text = _pattern(tuple(shorts)).sub(full, text)
    return text


def in_full[M: BaseModel](model: M, names: Mapping[str, Sequence[str]]) -> M:
    """모든 글의 줄임말을 정식 이름으로. 바꿀 것이 없으면 받은 것 그대로."""

    def swap(x: Any) -> Any:
        if isinstance(x, str):
            return proper(x, names)
        if isinstance(x, dict):
            return {k: swap(v) for k, v in x.items()}
        return [swap(v) for v in x] if isinstance(x, list) else x

    was = model.model_dump(mode="json")
    now = swap(was)
    return model if now == was else type(model).model_validate(now)


def notices(texts: Iterable[tuple[str, str]], names: Mapping[str, Sequence[str]]) -> list[str]:
    """담당자에게 알릴 말 — `texts` 는 (자리의 화면 이름, 글)."""
    return list(
        dict.fromkeys(
            f"{where}: ‘{short}’은(는) 정식 이름 ‘{full}’으로 적어 주십시오."
            for where, text in texts
            for short, full in shortened(text, names)
        )
    )
