"""현황 사진 올리기 규칙 (ADR 0086) — 내용으로 형식 판별, 저장 크기, 올리기 제한, 보관함 정리."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from rra.domain.rules import photo_intake as intake
from rra.domain.rules.photo_intake import PhotoSettings

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
GB = 1024**3


def ftyp(major: bytes, *compatible: bytes) -> bytes:
    body = b"ftyp" + major + b"\x00\x00\x00\x00" + b"".join(compatible)
    return (len(body) + 4).to_bytes(4, "big") + body + b"\x00" * 32


def test_format_is_read_from_the_content_not_the_name():
    assert intake.sniff(b"\xff\xd8\xff\xe0\x00\x10JFIF") == "jpeg"
    assert intake.sniff(b"\xff\xd8\xff\xe1\x00\x10Exif") == "jpeg"
    assert intake.sniff(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") == "png"
    assert intake.sniff(ftyp(b"heic", b"mif1", b"heic")) == "heic"  # 아이폰
    assert intake.sniff(ftyp(b"mif1", b"mif1", b"heic", b"miaf")) == "heic"
    assert intake.sniff(ftyp(b"heix", b"mif1")) == "heic"


@pytest.mark.parametrize(
    "head",
    [
        b"",
        b"hello, this file is only named photo.jpg",
        b"%PDF-1.7\n",
        b"PK\x03\x04",  # zip(hwpx·docx)
        b"GIF89a",
        b"RIFF\x00\x00\x00\x00WEBPVP8 ",
        b"<svg xmlns='http://www.w3.org/2000/svg'>",
        b"<html><script>alert(1)</script>",
        b"MZ\x90\x00",
        ftyp(b"avif", b"mif1", b"miaf"),  # AVIF 는 받지 않는다
        ftyp(b"mif1", b"mif1", b"avif"),
        ftyp(b"isom", b"mp42"),  # 동영상
        ftyp(b"qt  "),
        b"\x00\x00\x00\x18ftyp",  # 잘린 머리
    ],
)
def test_anything_else_is_refused(head):
    assert intake.sniff(head) is None


def test_stored_size_shrinks_the_long_side_and_never_enlarges():
    assert intake.stored_size(4032, 3024, 2000) == (2000, 1500)
    assert intake.stored_size(3024, 4032, 2000) == (1500, 2000)  # 세로 사진
    assert intake.stored_size(8064, 6048, 2000) == (2000, 1500)  # 아주 큰 사진
    assert intake.stored_size(1200, 900, 2000) == (1200, 900)
    assert intake.stored_size(2000, 1, 2000) == (2000, 1)
    assert intake.stored_size(20000, 3, 2000) == (2000, 1)
    with pytest.raises(ValueError):
        intake.stored_size(0, 100, 2000)


def test_defaults_match_the_owner_requirements():
    s = PhotoSettings()
    assert s.max_upload_mb == 10 and s.max_upload_bytes == 10 * 1024 * 1024
    assert s.max_side_px == 2000
    assert s.formats == ("jpeg", "png", "heic")
    assert s.staging_hours == 72
    assert s.default_section == "tech_importance" and s.default_section in s.sections
    assert (s.hwpx.max_height_share, s.hwpx.min_scale, s.hwpx.dpi) == (0.85, 0.7, 200)
    assert (
        PhotoSettings.model_validate({"staging_hours": 24, "hwpx": {"min_scale": 0.8}}).hwpx.dpi
        == 200
    )
    assert "얼굴" in intake.PRIVACY_NOTICE and "차량번호" in intake.PRIVACY_NOTICE


def refusal(**kw):
    args = {"size": 1024, "recent": [], "now": NOW, "staged": 0, "free_bytes": 50 * GB}
    args.update(kw)
    return intake.upload_refusal(PhotoSettings(), **args)


def test_an_ordinary_upload_is_accepted():
    assert refusal() is None
    assert refusal(free_bytes=None) is None  # 디스크 여유를 모르면 막지 않는다


def test_upload_is_refused_for_size_rate_disk_and_staging_limits():
    assert refusal(size=10 * 1024 * 1024 + 1).code == "photo_too_large"
    assert refusal(size=10 * 1024 * 1024) is None
    burst = [NOW - timedelta(minutes=1)] * 30
    assert refusal(recent=burst).code == "photo_rate"
    assert refusal(recent=[NOW - timedelta(minutes=11)] * 30) is None  # 창 밖
    assert refusal(recent=[NOW - timedelta(hours=2)] * 200).code == "photo_rate"  # 하루 상한
    assert refusal(free_bytes=4 * GB).code == "photo_disk"
    assert refusal(staged=40).code == "photo_staging_full"
    off = intake.upload_refusal(
        PhotoSettings(enabled=False), size=1, recent=[], now=NOW, staged=0, free_bytes=None
    )
    assert off.code == "photos_off"


def test_problems_carry_status_and_plain_korean_text():
    p = refusal(size=11 * 1024 * 1024)
    assert (p.status, p.detail) == (413, "사진 한 장은 10MB 까지 올릴 수 있습니다.")
    assert refusal(free_bytes=0).status == 507
    assert intake.problem("photo_type").status == 415
    assert intake.caption_problem([1, 3]).detail == "사진 설명을 적어 주세요 (사진 1, 3)."
    for code in intake.PROBLEM_CODES:  # 화면 문구에 내부 코드·영문 설정 이름이 없다
        detail = intake.problem(code, max_mb="10", numbers="1").detail
        assert code not in detail and "_" not in detail and "yaml" not in detail
        assert "run" not in detail.lower() and "Argon" not in detail


def test_staged_photos_expire_after_the_configured_hours():
    s = PhotoSettings()
    uploaded = NOW - timedelta(hours=71, minutes=59)
    assert not intake.staging_expired(uploaded, NOW, s)
    assert intake.staging_expired(NOW - timedelta(hours=72), NOW, s)
    assert intake.staging_expires_at(uploaded, s) == uploaded + timedelta(hours=72)
