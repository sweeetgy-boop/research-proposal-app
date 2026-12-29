"""쪽의 위아래에 되풀이되는 글 — 머리말·꼬리말·쪽번호 (ADR 0135).

PDF 에는 "머리말"이라는 표시가 없다. 여러 쪽의 같은 자리(세로 자리·글자 크기)에 있는 글이 되풀이되면
머리말·꼬리말로 본다. 그 자리에 있어도 되풀이되지 않는 줄은 본문의 첫 줄일 수 있으므로 본문에 둔다.

글 안의 수가 다르면 다른 글이다("제 1 장"·"제 2 장" 은 되풀이가 아니다). 글의 처음이나 끝에 붙은
수는 쪽을 따라 하나씩 늘 때만 쪽번호로 보고 떼어 견준다("합계 1,237" 의 "237" 은 쪽번호가 아니다).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from rra.domain.rules.source_text import (
    caption,
    is_page_number,
    numbering,
    page_number_value,
    states_page_number,
)

MIN_PAGES = 3  # 이보다 적은 쪽에서 되풀이되면 우연일 수 있다
MIN_SHARE = 0.4  # 자리가 되풀이되는 자리로 보이려면 이만큼의 쪽에 있어야 한다
_EDGE_NUMBER = re.compile(r"^(\d{1,4})(?![\d.,])|(?<![\d.,])(\d{1,4})(?:쪽|페이지|/\d{1,4})?$")
_NUMBERED = re.compile(r"^[<\[(〈《【「［＜〔]?(?:부록|별첨|별지|붙임|첨부|표|그림|사진|제)\d")


@dataclass(frozen=True, slots=True)
class MarginLine:
    """쪽의 맨 위·맨 아래 띠에 있는 줄."""

    page: int
    line: int  # 부르는 쪽의 번호 (그 쪽에서 하나뿐인 것)
    text: str
    top: bool  # 위쪽 띠인가
    place: float  # 위쪽 띠는 쪽 위에서, 아래쪽 띠는 쪽 아래에서 잰 거리(pt)
    size: float


type _Key = tuple[str, int | None]


def _keys(line: MarginLine) -> list[_Key]:
    """되풀이를 견줄 글 — 적힌 그대로와, 쪽번호일 수 있는 수를 뗀 것(그 수와 쪽의 차이를 함께)."""
    flat = "".join(line.text.split())
    out: list[_Key] = [(flat, None)]
    if _NUMBERED.match(flat) or numbering(line.text) or caption(line.text):
        return out  # 번호가 뜻인 줄(제목·표 제목)
    for m in _EDGE_NUMBER.finditer(flat):
        rest = flat[: m.start()] + "#" + flat[m.end() :]
        if len(rest) > 1:
            out.append((rest, int(m[1] or m[2]) - line.page))
    return out


def _page_numbers(lines: Sequence[MarginLine]) -> set[tuple[int, int]]:
    """쪽번호인 줄. 꾸밈이 있거나("- 3 -"·"3쪽"), 두 쪽 넘게 쪽을 따라 늘거나, 맨 바깥에 있으면서 그
    쪽의 차례와 같은 수."""
    found = [x for x in lines if is_page_number(x.text)]
    steps: dict[tuple[bool, int], set[int]] = defaultdict(set)
    for line in found:
        steps[(line.top, page_number_value(line.text) - line.page)].add(line.page)
    edge: dict[tuple[int, bool], float] = {}
    for line in lines:
        key = (line.page, line.top)
        edge[key] = min(edge.get(key, line.place), line.place)
    out = set()
    for line in found:
        step = page_number_value(line.text) - line.page
        outer = line.place <= edge[(line.page, line.top)]
        if (
            states_page_number(line.text)
            or len(steps[(line.top, step)]) >= 2
            or (step == 0 and outer)
        ):
            out.add((line.page, line.line))
    return out


def running(lines: Sequence[MarginLine], pages: int) -> dict[tuple[int, int], str]:
    """(쪽, 줄) → header·footer·page_number."""
    numbers = _page_numbers(lines)
    out: dict[tuple[int, int], str] = dict.fromkeys(numbers, "page_number")
    slots: dict[tuple[bool, int, int], list[MarginLine]] = defaultdict(list)
    for line in lines:
        if (line.page, line.line) not in numbers:
            slots[(line.top, round(line.place / 3), round(line.size))].append(line)
    for (top, _, _), found in slots.items():
        pages_of: dict[_Key, set[int]] = defaultdict(set)
        for line in found:
            for key in _keys(line):
                pages_of[key].add(line.page)
        most = max(map(len, pages_of.values()), default=0)
        share = len({x.page for x in found}) / max(pages, 1)
        # 장마다 바뀌는 머리말 — 늘 글이 있는 자리면 두 번만 되풀이되어도 머리말이다
        enough = 2 if most >= MIN_PAGES and share >= MIN_SHARE else MIN_PAGES
        for line in found:
            if any(len(pages_of[key]) >= enough for key in _keys(line)):
                out[(line.page, line.line)] = "header" if top else "footer"
    return out
