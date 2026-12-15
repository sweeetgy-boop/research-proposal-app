"""현황 사진 격리 올리기 (ADR 0086, 계약 4절) — 실제 격리 자식 프로세스로 다시 인코딩한다.

시험 사진은 모두 코드로 만든 무늬 그림이다(실제 사진 없음). 확인하는 것:
- EXIF 회전(6) 이 픽셀에 반영되고 저장본에는 EXIF(GPS 포함)가 남지 않는다.
- 아이폰 HEIC(pillow-heif 로 만든 HEIC + 회전 6 세로 사진) → JPG 저장, 세로.
- 아주 큰 사진(8000×6000, 10MB 넘음) → 긴 변 2,000px.
- 이름만 .jpg 인 글자 파일 → 형식 판별에서 거절(유스케이스 시험), 깨진 JPG·픽셀 폭탄 →
photo_unreadable.
"""

from __future__ import annotations

import io
import os
import tempfile
import time

import pytest
from PIL import Image

from rra.adapters.photos.intake import SandboxPhotoIntake, heic_available
from rra.application.ports.photos import PhotoRejected
from rra.domain.rules.photo_intake import PhotoSettings

HALF_BLUE = (0, 0, 255)
HALF_RED = (255, 0, 0)


def halves(w: int, h: int) -> Image.Image:
    """왼쪽 절반 파랑·오른쪽 절반 빨강 — 회전 방향을 눈으로(픽셀로) 알 수 있다."""
    im = Image.new("RGB", (w, h), HALF_RED)
    im.paste(Image.new("RGB", (w // 2, h), HALF_BLUE), (0, 0))
    return im


def gps_exif(orientation: int = 6) -> Image.Exif:
    exif = Image.Exif()
    exif[0x0112] = orientation
    exif[0x010F] = "TestMaker"  # 기기 제조사
    gps = exif.get_ifd(0x8825)
    gps[1] = "N"
    gps[2] = (37.0, 33.0, 0.0)
    gps[3] = "E"
    gps[4] = (126.0, 58.0, 0.0)
    return exif


def to_bytes(im: Image.Image, fmt: str, **kw) -> bytes:
    buf = io.BytesIO()
    im.save(buf, fmt, **kw)
    return buf.getvalue()


async def run(data: bytes, source: str, **settings) -> object:
    intake = SandboxPhotoIntake(PhotoSettings(**settings))
    with tempfile.TemporaryFile() as f:
        f.write(data)
        f.flush()
        os.lseek(f.fileno(), 0, os.SEEK_SET)
        return await intake.process(f.fileno(), source)


def near(a, b, tol=40) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True))


async def test_jpeg_rotation_applied_and_exif_gps_removed():
    src = to_bytes(halves(600, 400), "JPEG", exif=gps_exif(6), quality=95)
    assert Image.open(io.BytesIO(src)).getexif().get_ifd(0x8825)  # 원본에는 GPS 가 있다
    out = await run(src, "jpeg")
    assert out.format == "jpeg" and out.source_format == "jpeg"
    assert (out.width, out.height) == (400, 600)  # 회전 6 → 세로
    im = Image.open(io.BytesIO(out.data))
    assert im.size == (400, 600)
    exif = im.getexif()
    assert len(exif) == 0 and not exif.get_ifd(0x8825)  # EXIF·GPS 없음
    assert "exif" not in im.info and "icc_profile" not in im.info
    assert b"Exif" not in out.data[:4096] and b"TestMaker" not in out.data
    # 회전 6 = 시계 방향 90° — 원래 왼쪽(파랑)이 위로 간다
    rgb = im.convert("RGB")
    assert near(rgb.getpixel((200, 50)), HALF_BLUE)
    assert near(rgb.getpixel((200, 550)), HALF_RED)


@pytest.mark.skipif(not heic_available(), reason="pillow-heif 없음")
async def test_iphone_style_heic_portrait_becomes_jpeg():
    from pillow_heif import register_heif_opener

    register_heif_opener()
    exif = gps_exif(6)
    src = to_bytes(halves(800, 600), "HEIF", exif=exif.tobytes(), quality=90)
    assert src[4:12] == b"ftypheic"
    out = await run(src, "heic")
    assert out.format == "jpeg" and out.source_format == "heic"
    assert out.height > out.width  # 세로 사진
    im = Image.open(io.BytesIO(out.data))
    assert im.format == "JPEG" and len(im.getexif()) == 0
    assert b"TestMaker" not in out.data


async def test_heic_without_decoder_is_refused_as_heic_unavailable():
    intake = SandboxPhotoIntake(PhotoSettings(), heic=False)
    with tempfile.TemporaryFile() as f, pytest.raises(PhotoRejected) as err:
        await intake.process(f.fileno(), "heic")
    assert err.value.code == "photo_heic_unavailable"


async def test_huge_photo_is_shrunk_to_long_side_2000():
    noise = Image.frombytes("RGB", (8000, 6000), os.urandom(8000 * 6000 * 3))
    src = to_bytes(noise, "JPEG", quality=92)
    assert len(src) > 10 * 1024 * 1024  # 10MB 넘는 사진
    started = time.monotonic()
    out = await run(src, "jpeg", max_upload_mb=50)
    elapsed = time.monotonic() - started
    assert (out.width, out.height) == (2000, 1500)
    assert len(out.data) < len(src) / 4
    assert elapsed < 20  # 격리 자식 제한(20초) 안


async def test_pixel_bomb_is_refused_before_decoding():
    bomb = to_bytes(Image.new("L", (9000, 9000), 0), "PNG")  # 8,100만 화소, 파일은 작다
    assert len(bomb) < 1024 * 1024
    with pytest.raises(PhotoRejected) as err:
        await run(bomb, "png")
    assert err.value.code == "photo_unreadable"


async def test_broken_jpeg_is_unreadable():
    src = to_bytes(halves(400, 300), "JPEG")[:200]
    with pytest.raises(PhotoRejected) as err:
        await run(src, "jpeg")
    assert err.value.code == "photo_unreadable"


async def test_wrong_declared_format_is_unreadable():
    """판별한 형식으로만 연다 — PNG 바이트를 jpeg 로 넘기면 열지 않는다."""
    src = to_bytes(halves(400, 300), "PNG")
    with pytest.raises(PhotoRejected) as err:
        await run(src, "jpeg")
    assert err.value.code == "photo_unreadable"


async def test_png_alpha_goes_on_white_and_stays_png():
    im = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (100, 200), (0, 0, 255, 255)), (0, 0))
    out = await run(to_bytes(im, "PNG"), "png")
    assert out.format == "png"
    got = Image.open(io.BytesIO(out.data))
    assert got.mode == "RGB"
    assert near(got.getpixel((250, 100)), (255, 255, 255), 2)  # 투명 → 흰 바탕
    assert near(got.getpixel((50, 100)), HALF_BLUE, 2)


async def test_big_png_is_stored_as_jpeg():
    noise = Image.frombytes("RGB", (1500, 1500), os.urandom(1500 * 1500 * 3))
    out = await run(to_bytes(noise, "PNG"), "png", png_max_kb=512)
    assert out.format == "jpeg" and out.source_format == "png"
    assert out.data[:3] == b"\xff\xd8\xff"


async def test_child_result_is_rechecked_by_parent():
    intake = SandboxPhotoIntake(PhotoSettings())
    import base64

    fake = {
        "format": "jpeg",
        "width": 10,
        "height": 10,
        "b64": base64.b64encode(b"%PDF-1.7").decode(),
    }
    with pytest.raises(PhotoRejected):
        intake.verify(fake, "jpeg")
    too_big = {
        "format": "jpeg",
        "width": 4000,
        "height": 10,
        "b64": base64.b64encode(b"\xff\xd8\xff\xe0").decode(),
    }
    with pytest.raises(PhotoRejected):
        intake.verify(too_big, "jpeg")
