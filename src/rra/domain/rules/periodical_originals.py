"""우리말로 옮기고 원어를 붙인 이름 — "발렌스크(Valensk)" (ADR 0147). 순수 함수.

처음 한 번만 원어를 붙이므로, 그 뒤로는 우리말 이름만 나온다. 원어가 자료에 있으면 그 우리말
이름도 자료에 있는 것으로 본다. 옮긴 소리가 맞는지는 알 수 없다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

_PAIR = re.compile(r"((?:[가-힣]+ ){0,2}[가-힣]{2,})\s?\(([A-Za-z][^()\n]{1,80})\)")


def _tight(text: str) -> str:
    return re.sub(r"\s", "", text).lower()


def known(text: str, sources: Iterable[str]) -> list[str]:
    """`text` 에 원어와 함께 적힌 우리말 이름 가운데 그 원어가 자료에 있는 것."""
    hay = _tight("\n".join(sources))
    out: list[str] = []
    for name, original in _PAIR.findall(text):
        if _tight(original) in hay:
            words = name.split()
            out += ["".join(words[n:]) for n in range(len(words))]
    return list(dict.fromkeys(out))
