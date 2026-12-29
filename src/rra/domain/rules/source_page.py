"""쪽의 위아래에 되풀이되는 글 — 머리말·꼬리말·쪽번호 (ADR 0135).

PDF 에는 "머리말"이라는 표시가 없다. 여러 쪽의 같은 자리(세로 자리·글자 크기)에 있는 글이 되풀이되면
머리말·꼬리말로 본다. 장마다 글이 바뀌는 머리말도 그 자리가 되풀이되는 자리면 함께 뺀다.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from rra.domain.rules.source_text import is_page_number

MIN_PAGES = 3  # 이보다 적은 쪽에서 되풀이되면 우연일 수 있다
MIN_SHARE = 0.4  # 자리가 되풀이되는 자리로 보이려면 이만큼의 쪽에 있어야 한다


@dataclass(frozen=True, slots=True)
class MarginLine:
    """쪽의 맨 위·맨 아래 띠에 있는 줄."""

    page: int
    line: int  # 그 쪽에서 몇 번째 줄인지 (부르는 쪽의 번호)
    text: str
    top: bool  # 위쪽 띠인가
    place: float  # 위쪽 띠는 쪽 위에서, 아래쪽 띠는 쪽 아래에서 잰 거리(pt)
    size: float


def _same(text: str) -> str:
    return re.sub(r"\d+", "#", "".join(text.split()))


def running(lines: Sequence[MarginLine], pages: int) -> dict[tuple[int, int], str]:
    """(쪽, 줄) → header·footer·page_number."""
    out: dict[tuple[int, int], str] = {}
    slots: dict[tuple[bool, int, int], list[MarginLine]] = defaultdict(list)
    for line in lines:
        if is_page_number(line.text):
            out[(line.page, line.line)] = "page_number"
        else:
            slots[(line.top, round(line.place / 3), round(line.size))].append(line)
    for (top, _, _), found in slots.items():
        texts = Counter(_same(x.text) for x in found)
        often = {t for t, n in texts.items() if n >= MIN_PAGES}
        if not often:
            continue
        share = len({x.page for x in found}) / max(pages, 1)
        repeated = sum(texts[t] for t in often) / len(found)
        whole = share >= MIN_SHARE and repeated >= 0.5  # 이 자리는 머리말 자리다
        for line in found:
            if whole or _same(line.text) in often:
                out[(line.page, line.line)] = "header" if top else "footer"
    return out
