"""정기 보고서의 글꼴 만들기 — `config/periodicals/fonts/` (ADR 0147).

원본(OFL-1.1, github.com/google/fonts): ofl/notosanskr/NotoSansKR[wght].ttf · ofl/notoserifkr/NotoSerifKR[wght].ttf
    .venv/bin/python tools/build_periodical_fonts.py <NotoSansKR 파일> <NotoSerifKR 파일>
남기는 글자: 한글 음절 전체·자모·라틴·기호·원문자·단위 + KS X 1001 한자 4,888자.
TrueType 윤곽이라 PDF 에 글자로 들어간다(OTF 는 조각 글꼴이 된다). gzip 으로 둔 것은 표준 라이브러리만으로
바로 풀기 위해서다 — woff2 는 2 MB 쯤 작지만 푸는 데 글꼴마다 3~7초가 걸린다.
"""

from __future__ import annotations

import gzip
import io
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

OUT = Path(__file__).resolve().parents[1] / "config/periodicals/fonts"
RANGES = (
    "0020-024F,0370-03FF,1E00-1EFF,2000-206F,2070-209F,20A0-20BF,2100-214F,2150-218F,2190-21FF,2200-22FF,"
    "2460-24FF,2500-25FF,2600-26FF,3000-303F,3130-318F,3200-33FF,AC00-D7A3,FF00-FFEF"
)
FACES = (("Sans", "Regular", 400), ("Sans", "Medium", 500), ("Sans", "Bold", 700), ("Sans", "Black", 900),
         ("Serif", "Black", 900))  # fmt: skip


def characters() -> list[int]:
    out = []
    for part in RANGES.split(","):
        first, last = (int(x, 16) for x in part.split("-"))
        out += range(first, last + 1)
    for high in range(0xCA, 0xFE):  # KS X 1001 한자
        for low in range(0xA1, 0xFF):
            out.append(ord(bytes([high, low]).decode("euc-kr")))
    return out


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 1
    sources = dict(zip(("Sans", "Serif"), sys.argv[1:], strict=True))
    OUT.mkdir(parents=True, exist_ok=True)
    for family, style, weight in FACES:
        font = instancer.instantiateVariableFont(
            TTFont(sources[family]), {"wght": weight}, updateFontNames=True
        )
        options = subset.Options()
        options.layout_features = ["*"]
        options.name_IDs = ["*"]
        cutter = subset.Subsetter(options)
        cutter.populate(unicodes=characters())
        cutter.subset(font)
        raw = io.BytesIO()
        font.save(raw)
        path = OUT / f"Noto{family}KR-{style}.ttf.gz"
        path.write_bytes(gzip.compress(raw.getvalue(), 9, mtime=0))
        print(path.name, path.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
