"""받은 표지 그림을 A4 비율로 자르고 다시 인코딩한다 (ADR 0147).

픽셀만 새 파일로 옮기므로 받은 파일의 메타데이터는 남지 않는다. 화소에 든 보이지 않는
표시(SynthID)는 그대로다.
"""

from __future__ import annotations

import io

from PIL import Image

A4 = (210, 297)
MAX_PIXELS = 40_000_000
MIN_SIDE = 800  # 이보다 작으면 종이에서 흐려 쓸 수 없다
QUALITY = 92


def a4_jpeg(data: bytes) -> tuple[bytes, int, int]:
    """(JPEG, 너비, 높이). 쓸 수 없는 그림이면 ValueError."""
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as opened:
            if opened.width * opened.height > MAX_PIXELS or min(opened.size) < MIN_SIDE:
                raise ValueError("그림의 크기가 맞지 않습니다.")
            image = opened.convert("RGB")
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("그림을 읽을 수 없습니다.") from exc
    width = min(image.width, round(image.height * A4[0] / A4[1]))
    height = min(image.height, round(width * A4[1] / A4[0]))
    left, top = (image.width - width) // 2, (image.height - height) // 2
    out = io.BytesIO()
    # 새 그림에 붙여 넣는다 — 잘라 낸 그림은 원본의 정보(info)를 물려받는다
    clean = Image.new("RGB", (width, height))
    clean.paste(image, (-left, -top))
    clean.save(out, "JPEG", quality=QUALITY, optimize=True)
    return out.getvalue(), width, height
