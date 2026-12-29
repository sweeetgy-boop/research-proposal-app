"""그림·사진 파일에서 픽셀 말고 다른 것을 지운다 (ADR 0128) — 밖으로 보내기 직전의 마지막 거름.

파일을 다시 인코딩하지 않고(화질 그대로) 남길 조각만 골라 옮긴다: PNG 는 그리는 데 필요한 조각,
JPEG 는 응용 조각(APPn — EXIF·XMP·ICC …)과 설명(COM)을 뺀 나머지. 끝 표식 뒤에 붙은 것도 버린다.
"""

from __future__ import annotations

PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8"
_PNG_KEEP = frozenset(
    {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND", b"gAMA", b"cHRM", b"sRGB", b"sBIT", b"pHYs"}
)
_SOS, _COM, _APP0, _APP14 = 0xDA, 0xFE, 0xE0, 0xEE


def strip_metadata(data: bytes) -> bytes:
    """PNG·JPEG 만. 그 밖의 형식이거나 깨졌으면 ValueError — 못 거른 파일은 보내지 않는다."""
    if data.startswith(PNG):
        return _png(data)
    if data.startswith(JPEG):
        return _jpeg(data)
    raise ValueError("PNG·JPEG 가 아닙니다.")


def _png(data: bytes) -> bytes:
    out, at = [PNG], len(PNG)
    while at + 12 <= len(data):
        size = int.from_bytes(data[at : at + 4], "big")
        kind, end = data[at + 4 : at + 8], at + 12 + size
        if end > len(data):
            break
        if kind in _PNG_KEEP:
            out.append(data[at:end])
        if kind == b"IEND":
            return b"".join(out)
        at = end
    raise ValueError("PNG 가 끝까지 있지 않습니다.")


def _jpeg(data: bytes) -> bytes:
    out, at = [JPEG], len(JPEG)
    while at + 4 <= len(data) and data[at] == 0xFF:
        code = data[at + 1]
        if code == 0xFF:  # 채움
            at += 1
            continue
        if code == 0xD9:
            break
        end = at + 2 + int.from_bytes(data[at + 2 : at + 4], "big")
        if end > len(data) or end < at + 4:
            break
        if not _dropped(code, data[at + 4 : end]):
            out.append(data[at:end])
        at = end
        if code == _SOS:
            at = _scan_end(data, end)
            out.append(data[end:at])
            if data[at : at + 2] == b"\xff\xd9":
                return b"".join([*out, b"\xff\xd9"])
    raise ValueError("JPEG 가 끝까지 있지 않습니다.")


def _dropped(code: int, body: bytes) -> bool:
    if code == _APP14 and body.startswith(b"Adobe"):  # 색 변환 표시 — 없으면 색이 달라진다
        return False
    if code == _APP0 and body.startswith(b"JFIF\x00"):
        return len(body) != 14  # 미리보기가 붙지 않은 것만
    return code == _COM or 0xE0 <= code <= 0xEF


def _scan_end(data: bytes, at: int) -> int:
    """압축된 픽셀이 끝나는 자리 — 다음 표식(다시 시작 표식·채움 0 은 픽셀의 일부)."""
    while True:
        at = data.find(b"\xff", at)
        if at < 0 or at + 1 >= len(data):
            raise ValueError("JPEG 가 끝까지 있지 않습니다.")
        if data[at + 1] == 0 or 0xD0 <= data[at + 1] <= 0xD7:
            at += 2
        elif data[at + 1] == 0xFF:
            at += 1
        else:
            return at
