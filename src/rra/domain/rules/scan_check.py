"""스캔본 판정 — 글자를 읽을 수 없는 쪽 (ADR 0135).

쪽마다 **글자로 읽힌 양**과 **그림·도형이 덮은 자리**를 견준다. 읽을 수 없는 쪽은 여러 모양이다:
종이를 통째로 옮긴 그림(띠로 나뉘기도 한다), 글자 하나·한 줄이 작은 그림 조각인 것(한/글이 만든
PDF 에 있다), 글자를 윤곽선으로 바꾼 것, 글꼴 정보가 빠져 무슨 글자인지 알 수 없는 것. 그림 위에
투명하게 깔린 글(기계가 읽은 것)과 머리말은 읽은 글로 세지 않는다. 글자도 그림도 없는 쪽은 그냥
빈 쪽이다.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Sequence
from typing import Literal

from rra.domain.models.source_raw import PageStat, StructureSettings

Verdict = Literal["ok", "partial", "whole", "blank"]
Box = tuple[float, float, float, float]

GRID = 6.0  # 덮은 자리를 재는 눈금(pt)
CHAR_AREA = 200.0  # 본문 글자 하나가 차지하는 자리(pt²) — 11pt, 줄 간격 180%
PIECE_SIDE = 30.0  # 짧은 변이 이보다 작은 그림은 조각이다
MIN_PIECES = 10  # 한 쪽에 조각이 이만큼은 있어야 글자 조각으로 본다
GLYPH_SIDE = 20.0  # 글자 윤곽선 토막의 크기
MIN_GLYPHS = 150


def count_text(text: str) -> tuple[int, int]:
    """(읽을 수 있는 글자 수, 알 수 없는 글자 수). 빈칸·제어 문자는 세지 않는다."""
    legible = broken = 0
    for ch in text:
        if ch.isspace():
            continue
        kind = unicodedata.category(ch)
        if ch == "\ufffd" or kind in ("Co", "Cn", "Cs"):
            broken += 1
        elif kind != "Cc":
            legible += 1
    return legible, broken


def covered(boxes: Iterable[Box], width: float, height: float, grow: float = 0.0) -> float:
    """상자들이 덮은 쪽의 비율(겹친 곳은 한 번). grow 만큼 넓혀 잰다."""
    cols, rows = max(1, int(width / GRID)), max(1, int(height / GRID))
    lines = [0] * rows
    for x0, y0, x1, y1 in boxes:
        a = min(cols, max(0, round((x0 - grow) / GRID)))
        b = min(cols, max(0, round((x1 + grow) / GRID)))
        top = min(rows, max(0, round((y0 - grow) / GRID)))
        low = min(rows, max(0, round((y1 + grow) / GRID)))
        if b > a:
            mask = ((1 << (b - a)) - 1) << a
            for n in range(top, low):
                lines[n] |= mask
    return sum(x.bit_count() for x in lines) / (cols * rows)


def unread_chars(
    pieces: Sequence[Box], glyphs: Sequence[Box], width: float, height: float
) -> float:
    """글자로 보이는 조각(작은 그림·글자 윤곽선)이 덮은 자리에 들어갈 글자 수."""
    found = [*(pieces if len(pieces) >= MIN_PIECES else ())]
    found += glyphs if len(glyphs) >= MIN_GLYPHS else ()
    return covered(found, width, height, 4.0) * width * height / CHAR_AREA if found else 0.0


def unreadable_page(page: PageStat, cfg: StructureSettings) -> bool:
    if page.broken >= cfg.min_page_chars and page.broken > page.legible:
        return True
    body = page.legible if page.body is None else page.body
    if page.picture >= cfg.min_picture_share and body < cfg.min_page_chars and not page.captioned:
        return True
    return page.unread >= cfg.min_unread_chars and page.unread > page.legible


def partly_unreadable(page: PageStat, cfg: StructureSettings) -> bool:
    """읽힌 글이 더 많지만 몇 줄은 그림으로 보이는 쪽 — 읽되 알린다."""
    return page.unread >= cfg.min_unread_chars and page.unread > 0.1 * page.legible


def judge(pages: Sequence[PageStat], cfg: StructureSettings) -> tuple[Verdict, list[int]]:
    """쪽 목록 → (판정, 알릴 쪽 번호). `blank` 는 글도 그림도 없는 파일."""
    bad = [n for n, page in enumerate(pages, 1) if unreadable_page(page, cfg)]
    told = [n for n, page in enumerate(pages, 1) if n in bad or partly_unreadable(page, cfg)]
    filled = [p for p in pages if p.legible or p.broken or p.picture > 0 or p.unread]
    if not told:
        return ("ok" if any(p.legible for p in pages) else "blank"), []
    if len(bad) / len(filled) >= cfg.whole_scan_ratio:
        return "whole", bad
    return "partial", told


def judge_whole(text: str, pictures: int, cfg: StructureSettings) -> Verdict:
    """쪽을 모르는 형식 — 글 전체와 그림 수로 본다. 그림 하나에 글이 몇 자 안 되면 스캔본이다."""
    legible, broken = count_text(text)
    if broken > legible and broken >= cfg.min_page_chars:
        return "whole"
    if pictures and legible < cfg.min_page_chars * pictures:
        # 그림이 한두 장뿐인 짧은 글은 스캔본이라고 하지 않는다 — 글이 아예 없을 때만
        return "whole" if legible < cfg.min_page_chars or pictures >= 3 else "ok"
    return "ok" if legible else "blank"
