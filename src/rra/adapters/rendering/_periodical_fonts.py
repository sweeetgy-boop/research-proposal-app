"""정기 보고서의 글꼴 (ADR 0147) — 묶어 둔 Noto KR 다섯 벌에서 쓰는 글자만 떼고, 글의 폭을 잰다.

쪽(HTML)·도해·한글 파일의 그림이 같은 글꼴을 쓴다. 바깥 글꼴을 부르지 않는다.
"""

from __future__ import annotations

import gzip
import io
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fontTools import subset
from fontTools.ttLib import TTFont

SANS, SERIF = "Noto Sans KR", "Noto Serif KR"
FILES: dict[tuple[str, int], str] = {
    (SANS, 400): "NotoSansKR-Regular.ttf.gz",
    (SANS, 500): "NotoSansKR-Medium.ttf.gz",
    (SANS, 700): "NotoSansKR-Bold.ttf.gz",
    (SANS, 900): "NotoSansKR-Black.ttf.gz",
    (SERIF, 900): "NotoSerifKR-Black.ttf.gz",
}


@dataclass(frozen=True)
class _Face:
    data: bytes
    glyphs: dict[int, str]
    widths: dict[str, tuple[int, int]]
    em: int


class PeriodicalFonts:
    """처음 쓸 때 한 번 읽어 둔다. 여러 스레드가 함께 써도 된다."""

    def __init__(self, folder: Path):
        self._folder = folder
        self._faces: dict[tuple[str, int], _Face] = {}
        self._lock = threading.Lock()

    def _face(self, family: str, weight: int) -> _Face:
        key = _nearest(family, weight)
        with self._lock:
            if key not in self._faces:
                data = gzip.decompress((self._folder / FILES[key]).read_bytes())
                font = TTFont(io.BytesIO(data), lazy=True)
                self._faces[key] = _Face(
                    data, font.getBestCmap(), font["hmtx"].metrics, font["head"].unitsPerEm
                )
            return self._faces[key]

    def width(self, text: str, size: float, weight: int, serif: bool = False) -> float:
        """글 한 줄의 폭. 없는 글자는 한 글자 폭으로 센다."""
        face = self._face(SERIF if serif else SANS, weight)
        total = 0
        for ch in text:
            name = face.glyphs.get(ord(ch))
            total += face.widths[name][0] if name else face.em
        return total * size / face.em

    def missing(self, text: Iterable[str]) -> list[str]:
        """글꼴에 없는 글자 — 처음 나온 차례. 다섯 벌의 글자 범위는 같다."""
        glyphs = self._face(SANS, 400).glyphs
        return [
            c for c in dict.fromkeys("".join(text)) if ord(c) not in glyphs and not c.isspace()
        ]

    def cut(self, family: str, weight: int, chars: str) -> bytes:
        """`chars` 만 남긴 TTF."""
        font: Any = TTFont(io.BytesIO(self._face(family, weight).data), lazy=True)
        options = subset.Options()
        options.layout_features = ["*"]
        options.name_IDs = ["*"]  # 그림을 그릴 때 이름(16·17)으로 굵기를 찾는다
        options.notdef_outline = True
        cutter = subset.Subsetter(options)
        cutter.populate(text=chars)
        cutter.subset(font)
        out = io.BytesIO()
        font.save(out)
        return out.getvalue()


def _nearest(family: str, weight: int) -> tuple[str, int]:
    """CSS 처럼 — 800 은 900 으로."""
    if (family, weight) in FILES:
        return family, weight
    have = sorted(w for f, w in FILES if f == family)
    return family, next((w for w in have if w >= weight), have[-1])
