"""보내기 직전의 메타데이터 지우기 (ADR 0128) — 픽셀은 그대로, 글은 하나도 남지 않는다."""

from __future__ import annotations

import io

import pytest
from PIL import Image, PngImagePlugin

from rra.adapters.rendering.image_clean import strip_metadata

MARK = b"ZQHIDDENK"
XMP = b"<x:xmpmeta xmlns:x='adobe:ns:meta/'>" + MARK + b"</x:xmpmeta>"


def picture(mode: str = "RGB") -> Image.Image:
    img = Image.effect_noise((64, 48), 60).convert(mode)
    img.paste(Image.new(mode, (20, 20)), (3, 3))
    return img


def png(mode: str = "RGB") -> bytes:
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", MARK.decode())
    info.add_itxt("XML:com.adobe.xmp", XMP.decode())
    info.add_text("zip", MARK.decode(), zip=True)
    exif = Image.Exif()
    exif[0x010E] = MARK.decode()
    out = io.BytesIO()
    picture(mode).save(out, "PNG", pnginfo=info, exif=exif, dpi=(200, 200))
    return out.getvalue() + MARK


def jpg(**kw) -> bytes:
    exif = Image.Exif()
    exif[0x010E] = MARK.decode()
    out = io.BytesIO()
    picture(kw.pop("mode", "RGB")).save(
        out, "JPEG", comment=MARK, exif=exif, icc_profile=b"icc" + MARK, **kw
    )
    raw = out.getvalue()
    app1 = b"http://ns.adobe.com/xap/1.0/\x00" + XMP
    app1 = b"\xff\xe1" + (len(app1) + 2).to_bytes(2, "big") + app1
    return raw[:2] + app1 + raw[2:] + MARK


@pytest.mark.parametrize(
    "data",
    [
        png(),
        png("RGBA"),
        png("P"),
        jpg(),
        jpg(progressive=True),
        jpg(mode="L"),
        jpg(mode="CMYK"),
        jpg(restart_marker_blocks=2),
    ],
    ids=["png", "rgba", "palette", "jpg", "progressive", "gray", "cmyk", "restart"],
)
def test_only_the_pixels_stay(data):
    assert data.count(MARK) >= 3
    clean = strip_metadata(data)
    assert MARK not in clean and b"adobe:ns" not in clean and b"zTXt" not in clean
    with Image.open(io.BytesIO(data)) as a, Image.open(io.BytesIO(clean)) as b:
        assert (a.mode, a.size, a.tobytes()) == (b.mode, b.size, b.tobytes())
        assert not set(b.info) & {"comment", "exif", "icc_profile", "xmp", "Comment"}
    assert strip_metadata(clean) == clean


@pytest.mark.parametrize("data", [b"", b"GIF89a", png()[:200], jpg()[:300], b"\xff\xd8\xff"])
def test_what_cannot_be_cleaned_is_refused(data):
    with pytest.raises(ValueError, match="PNG|JPEG"):
        strip_metadata(data)
