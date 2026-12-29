"""지어낸 보고서 → HWP 5.0. 레코드를 직접 쓴다(공개된 형식 설명의 필요한 칸만)."""

from __future__ import annotations

import struct
import zlib

from tests.tools.sample_reports import _cfb, _han
from tests.tools.sample_reports._han import HanP
from tests.tools.sample_reports.content import F, Report, T, picture

_LOOKS = sorted(_han.SIZES)
TAGS = {
    "bin": 18,
    "char": 21,
    "numbering": 23,
    "bullet": 24,
    "shape": 25,
    "style": 26,
    "para": 66,
    "text": 67,
    "chars": 68,
    "lines": 69,
    "ctrl": 71,
    "list": 72,
    "page": 73,
    "component": 76,
    "table": 77,
    "picture": 85,
}


def record(tag: str, level: int, data: bytes) -> bytes:
    size = len(data)
    if size < 0xFFF:
        return struct.pack("<I", TAGS[tag] | level << 10 | size << 20) + data
    return struct.pack("<II", TAGS[tag] | level << 10 | 0xFFF << 20, size) + data


def _word(text: str) -> bytes:
    return struct.pack("<H", len(text)) + text.encode("utf-16-le")


def _ctrl(name: str) -> bytes:
    return name.encode("ascii")[::-1]


def _inline(code: int, name: str) -> bytes:
    """글 속의 컨트롤 자리 — 8글자."""
    return struct.pack("<H", code) + _ctrl(name) + b"\0" * 8 + struct.pack("<H", code)


def _doc_info(images: int) -> bytes:
    out = b"".join(
        record("bin", 1, struct.pack("<HH", 1, n + 1) + _word("png")) for n in range(images)
    )
    for key in _LOOKS:
        out += record("char", 1, b"\0" * 42 + struct.pack("<iI", int(_han.SIZES[key] * 100), 0))
    for level in range(4):  # 0 없음, 1~3 개요 수준
        flags = (1 << 23 | (level - 1) << 25) if level else 0
        out += record("shape", 1, struct.pack("<I", flags) + b"\0" * 50)
    out += record("style", 1, _word("바탕글") + _word("Normal") + b"\0" * 8)
    return out


def _para(
    level: int,
    text: bytes,
    *,
    look: int = 0,
    outline: int = 0,
    page_break: bool = False,
    shape: int | None = None,
    lines: list[tuple[int, int, int]] | None = None,
    controls: bytes = b"",
) -> bytes:
    body = text + struct.pack("<H", 13)
    flags, ref = 4 if page_break else 0, outline if shape is None else shape
    head = struct.pack("<IIHBBHHHI", len(body) // 2, 0, ref, 0, flags, 1, 0, 1, 0)
    segs = b"".join(
        struct.pack("<IiiiiiiiI", at, top, high, high, high, 0, 0, _han.BODY_WIDTH, 393216)
        for at, top, high in lines or []
    )
    return (
        record("para", level, head)
        + record("text", level + 1, body)
        + record("chars", level + 1, struct.pack("<II", 0, look))
        + (record("lines", level + 1, segs) if segs else b"")
        + controls
    )


def _utf(text: str) -> bytes:
    return text.encode("utf-16-le")


def _object(name: str, wide: int, high: int) -> bytes:
    """공통 개체 속성 — 글자처럼 취급."""
    return _ctrl(name) + struct.pack("<IiiII", 1, 0, 0, wide, high) + b"\0" * 22


def _caption(level: int, text: str, side: int) -> bytes:
    head = struct.pack("<HHI", 1, 0, 0) + struct.pack("<IIHI", side, 0, 0, 0)
    return record("list", level, head) + _para(level, _utf(text))


def _table(level: int, para: HanP) -> bytes:
    item: T = para.item
    out = record("ctrl", level, _object("tbl ", _han.BODY_WIDTH, para.height))
    out += _caption(level + 1, item.caption, 2)
    rows, cols = len(item.rows), len(item.rows[0])
    out += record("table", level + 1, struct.pack("<IHH", 0, rows, cols) + b"\0" * 16)
    for r, c, rs, cs, text in item.cells():
        cell = struct.pack("<HHI", 1, 0, 0) + struct.pack("<HHHHII", c, r, cs, rs, 5000, _han.ROW)
        out += record("list", level + 1, cell + b"\0" * 12) + _para(level + 1, _utf(text))
    return out


def _picture(level: int, para: HanP, number: int) -> bytes:
    item: F = para.item
    out = record("ctrl", level, _object("gso ", item.size[0] * 60, item.size[1] * 60))
    out += _caption(level + 1, item.caption, 3)
    out += record("component", level + 1, _ctrl("$pic") * 2 + b"\0" * 40)
    return out + record("picture", level + 2, b"\0" * 71 + struct.pack("<H", number) + b"\0" * 8)


def _note(level: int, name: str, text: str) -> bytes:
    return (
        record("ctrl", level, _ctrl(name) + b"\0" * 8)
        + record("list", level + 1, struct.pack("<HHI", 1, 0, 0) + b"\0" * 8)
        + _para(level + 1, _utf(text))
    )


def _setup(level: int, columns: int) -> tuple[bytes, bytes]:
    """구역·단 정의 — (글 속의 자리, 컨트롤)."""
    m = _han.MARGIN
    page = struct.pack(
        "<9II",
        _han.WIDE,
        _han.HIGH,
        m["left"],
        m["right"],
        m["top"],
        m["bottom"],
        m["header"],
        m["footer"],
        0,
        0,
    )
    controls = record("ctrl", level, _ctrl("secd") + b"\0" * 24) + record("page", level + 1, page)
    controls += record("ctrl", level, _ctrl("cold") + struct.pack("<H", columns << 2) + b"\0" * 10)
    return _inline(2, "secd") + _inline(2, "cold"), controls


def _summary(pages: int) -> bytes:
    """문서 요약 정보 — 쪽 수 하나만."""
    section = struct.pack("<II", 24, 1) + struct.pack("<II", 14, 16) + struct.pack("<II", 3, pages)
    head = struct.pack("<HHI16sI", 0xFFFE, 0, 0, b"", 1)
    return head + struct.pack("<16sI", b"\x01" * 16, 48) + section


def write(
    report: Report,
    *,
    columns: int = 1,
    layout: bool = True,
    pages_off: int = 0,
    flags: int = 1,
    body: bytes | None = None,
    info: bytes = b"",
) -> bytes:
    """pages_off 는 요약 정보의 쪽 수를 어긋나게, flags 는 문서 속성(1 압축·2 암호·4 배포용).
    body·info 는 본문을 바꾸고 문서 정보에 레코드를 더한다."""
    images: list[bytes] = []
    out, paras = b"", _han.paragraphs(report)
    for n, para in enumerate(paras):
        text, controls = b"", b""
        if n == 0:
            text, controls = _setup(1, columns)
            text += _inline(16, "head")
            controls += _note(1, "head", report.header)
        text += _utf(para.text)
        if para.toc:
            text += struct.pack("<8H", 9, *[0] * 6, 9) + _utf(para.toc)
        if para.note:
            text += _inline(17, "fn  ")
            controls += _note(1, "fn  ", para.note)
        if isinstance(para.item, T):
            text += _inline(11, "tbl ")
            controls += _table(1, para)
        elif isinstance(para.item, F):
            images.append(picture(para.item))
            text += _inline(11, "gso ")
            controls += _picture(1, para, len(images))
        out += _para(
            0,
            text,
            look=_LOOKS.index(para.look),
            outline=para.level,
            page_break=para.new_page,
            lines=para.lines if layout else None,
            controls=controls,
        )

    def pack(data: bytes) -> bytes:
        if not flags & 1:
            return data
        squeeze = zlib.compressobj(6, zlib.DEFLATED, -15)
        return squeeze.compress(data) + squeeze.flush()

    header = b"HWP Document File".ljust(32, b"\0") + struct.pack("<II", 0x05010001, flags)
    streams = {
        "FileHeader": header.ljust(256, b"\0"),
        "DocInfo": pack(_doc_info(len(images)) + info),
        "BodyText/Section0": pack(out if body is None else body),
        "\x05HwpSummaryInformation": _summary(paras[-1].page + pages_off),
    }
    for n, data in enumerate(images, 1):
        streams[f"BinData/BIN{n:04X}.png"] = pack(data)
    return _cfb.build(streams)
