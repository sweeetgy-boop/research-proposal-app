"""시험용 무늬 그림 만들기 (현황 사진, ADR 0086) — 실제 사진을 쓰지 않는다.

잘린 범위·회전을 눈으로 알 수 있는 무늬만 코드로 그린다.
- stripes: 세로 줄무늬 (왼쪽 → 오른쪽으로 색이 바뀐다 — 가로로 어디를 잘랐는지 보인다)
- checker: 바둑판 + 왼쪽 위 빨간 모서리 (회전·뒤집힘이 보인다)
- bands: 가로 색 띠 (위 → 아래로 색이 바뀐다 — 세로로 어디를 잘랐는지 보인다)

    python -m tests.tools.make_pattern_photo stripes 1600 900 out.jpg
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

COLORS = [
    (220, 40, 40),
    (240, 150, 30),
    (240, 220, 40),
    (60, 170, 70),
    (40, 120, 220),
    (110, 60, 180),
    (30, 30, 30),
    (200, 200, 200),
]


def pattern(kind: str, width: int, height: int):  # noqa: ANN201 — PIL.Image
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    if kind == "stripes":
        n = len(COLORS)
        for i in range(n):
            x0, x1 = round(width * i / n), round(width * (i + 1) / n)
            draw.rectangle([x0, 0, x1 - 1, height - 1], fill=COLORS[i])
    elif kind == "bands":
        n = len(COLORS)
        for i in range(n):
            y0, y1 = round(height * i / n), round(height * (i + 1) / n)
            draw.rectangle([0, y0, width - 1, y1 - 1], fill=COLORS[i])
    elif kind == "checker":
        step = max(8, min(width, height) // 8)
        for y in range(0, height, step):
            for x in range(0, width, step):
                if (x // step + y // step) % 2 == 0:
                    draw.rectangle([x, y, x + step - 1, y + step - 1], fill=(40, 40, 40))
        draw.rectangle([0, 0, step * 2 - 1, step * 2 - 1], fill=(220, 40, 40))
    else:
        raise ValueError(f"모르는 무늬: {kind}")
    return img


def pattern_bytes(kind: str, width: int, height: int, *, fmt: str = "JPEG") -> bytes:
    out = io.BytesIO()
    image = pattern(kind, width, height)
    if fmt == "JPEG":
        image.save(out, format="JPEG", quality=92)
    else:
        image.save(out, format=fmt)
    return out.getvalue()


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__)
        return 2
    kind, w, h, path = argv
    fmt = "PNG" if path.lower().endswith(".png") else "JPEG"
    Path(path).write_bytes(pattern_bytes(kind, int(w), int(h), fmt=fmt))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
