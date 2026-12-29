"""스캔본 판정 — 글자를 읽을 수 없는 쪽 (ADR 0135).

쪽마다 읽을 수 있는 글자 수와 그림이 덮은 넓이만 본다. 글자가 거의 없고 그림이 쪽을 덮으면 "글자를
읽을 수 없는 쪽"이다. 글자는 있는데 무슨 글자인지 알 수 없는 쪽(글꼴 정보가 빠진 PDF)도 같다. 글자도
그림도 없는 쪽은 그냥 빈 쪽이라 세지 않는다.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from typing import Literal

from rra.domain.models.source_raw import PageStat, StructureSettings

Verdict = Literal["ok", "partial", "whole", "blank"]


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


def unreadable_page(page: PageStat, cfg: StructureSettings) -> bool:
    if page.broken >= cfg.min_page_chars and page.broken > page.legible:
        return True
    return page.legible < cfg.min_page_chars and page.picture >= cfg.min_picture_share


def judge(pages: Sequence[PageStat], cfg: StructureSettings) -> tuple[Verdict, list[int]]:
    """쪽 목록 → (판정, 읽을 수 없는 쪽 번호). `blank` 는 글도 그림도 없는 파일."""
    bad = [n for n, page in enumerate(pages, 1) if unreadable_page(page, cfg)]
    filled = [p for p in pages if p.legible or p.broken or p.picture > 0]
    if not bad:
        return ("ok" if any(p.legible for p in pages) else "blank"), []
    if len(bad) / len(filled) >= cfg.whole_scan_ratio:
        return "whole", bad
    return "partial", bad


def judge_whole(text: str, pictures: int, cfg: StructureSettings) -> Verdict:
    """쪽을 모르는 형식 — 글 전체와 그림 수로 본다. 그림 하나에 글이 몇 자 안 되면 스캔본이다."""
    legible, broken = count_text(text)
    if broken > legible and broken >= cfg.min_page_chars:
        return "whole"
    if pictures and legible < cfg.min_page_chars * pictures:
        # 그림이 한두 장뿐인 짧은 글은 스캔본이라고 하지 않는다 — 글이 아예 없을 때만
        return "whole" if legible < cfg.min_page_chars or pictures >= 3 else "ok"
    return "ok" if legible else "blank"
