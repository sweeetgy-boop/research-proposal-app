"""보고서 파일 → `SourceDoc` (ADR 0135). 샌드박스 자식 프로세스에서만 import 된다.

    python -I -m rra.adapters.sources._worker source_doc <limits-json>  < 파일

형식은 **내용으로** 가린다(확장자는 견주기만 한다). 형식별 어댑터(`source_{hwpx,hwp,pdf,docx}`)가
중간 모양을 만들고, 판정 규칙(`domain/rules/source_structure`)까지 이 자식 안에서 돌린다 — 올린
파일이 만드는 계산은 모두 시간·메모리 상한 아래에 있다.

    limits["extra"] = {"expected": 확장자가 말하는 형식, "structure": 판정 설정(JSON), 상한…}
    → {"doc": SourceDoc(JSON), "images": {번호: {media_type, width, height, b64}}}
    | {"rejected": 까닭 코드, "actual": 내용으로 본 형식}
"""

from __future__ import annotations

import base64
import importlib
import io
import re
import xml.etree.ElementTree as ET  # noqa: S405 — ParseError 이름만 쓴다 (읽기는 defusedxml)
import zipfile
import zlib
from typing import Any

from rra.adapters.parsing._source_common import Context, Opened, Rejected
from rra.adapters.sources.alio.extract import hwp as hwp_base
from rra.adapters.sources.alio.extract import hwpx as hwpx_base

READERS = {
    "hwpx": "rra.adapters.parsing.source_hwpx",
    "hwp": "rra.adapters.parsing.source_hwp",
    "pdf": "rra.adapters.parsing.source_pdf",
    "docx": "rra.adapters.parsing.source_docx",
}
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_OLD_HWP = b"HWP Document File V"  # 한글 97 까지 — OLE 가 아니다


def sniff(data: bytes) -> str:
    """내용으로 본 형식. 다루지 않는 것이면 Rejected."""
    if not data:
        raise Rejected("empty")
    if b"%PDF-" in data[:1024]:
        return "pdf"
    if data.startswith(_OLD_HWP):
        raise Rejected("old_format")
    if data.startswith(_OLE):
        return _sniff_ole(data)
    if data.startswith(b"PK"):
        return _sniff_zip(data)
    raise Rejected("unsupported")


def _sniff_ole(data: bytes) -> str:
    import olefile

    try:
        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            if ole.exists("FileHeader"):
                return "hwp"
            if ole.exists("EncryptedPackage"):  # 암호를 건 DOCX 는 OLE 안에 들어간다
                raise Rejected("encrypted", "docx")
            raise Rejected("old_format" if ole.exists("WordDocument") else "unsupported")
    except OSError:
        raise Rejected("damaged") from None


def _sniff_zip(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
    if "Contents/header.xml" in names or any(
        re.match(r"^Contents/section\d+\.xml$", n) for n in names
    ):
        return "hwpx"
    if "word/document.xml" in names or (
        "[Content_Types].xml" in names and any(n.startswith("word/") for n in names)
    ):
        return "docx"
    raise Rejected("unsupported")


def extract(data: bytes, limits: dict[str, Any]) -> dict[str, Any]:
    try:
        return _extract(data, limits)
    except Rejected as exc:
        return {"rejected": exc.code, "actual": exc.actual}


# 판정 이름 → 까닭 코드. 자식 밖으로 예외 메시지를 내보내지 않는다
_REASONS: tuple[tuple[type[BaseException] | tuple[type[BaseException], ...], str], ...] = (
    (hwpx_base.UnsafeArchive, "unsafe"),
    ((hwpx_base.ArchiveTooLarge, hwp_base.SectionTooLarge, zipfile.LargeZipFile), "too_large"),
    (
        (
            zipfile.BadZipFile,
            hwpx_base.NotHwpx,
            hwp_base.NotHwp,
            ET.ParseError,
            zlib.error,
            OSError,
            EOFError,
            UnicodeError,
            NotImplementedError,
        ),
        "damaged",
    ),
)


def _open(fmt: str, data: bytes, ctx: Context) -> Opened:
    from defusedxml.common import DefusedXmlException

    try:
        return importlib.import_module(READERS[fmt]).read(data, ctx)
    except (Rejected, MemoryError):
        raise
    except DefusedXmlException:
        raise Rejected("unsafe") from None
    except RecursionError:
        raise Rejected("unsafe") from None
    except Exception as exc:
        for kinds, code in _REASONS:
            if isinstance(exc, kinds):
                raise Rejected(code) from None
        raise


def _extract(data: bytes, limits: dict[str, Any]) -> dict[str, Any]:
    extra = limits.get("extra") or {}
    try:
        actual = sniff(data)
    except zipfile.BadZipFile:
        raise Rejected("damaged") from None
    if extra.get("expected") and extra["expected"] != actual:
        raise Rejected("mismatch", actual)

    from rra.domain.models.source_doc import ReadIssue, SourceDoc
    from rra.domain.models.source_raw import StructureSettings
    from rra.domain.rules import scan_check, source_messages, source_structure

    ctx = Context(limits)
    opened = _open(actual, data, ctx)
    cfg = StructureSettings.model_validate(extra.get("structure") or {})
    raw = opened.raw
    pages: list[int] = []
    if raw.pages:
        verdict, pages = scan_check.judge(raw.pages, cfg)
    doc: SourceDoc = source_structure.assemble(raw, actual, cfg)  # type: ignore[arg-type]
    text, pictures = source_structure.bulk(doc)
    if not raw.pages:
        verdict = scan_check.judge_whole(text, pictures, cfg)
    if verdict == "whole":
        raise Rejected("scanned")
    if verdict == "blank":
        raise Rejected("no_text")
    if not scan_check.count_text(text)[0]:  # 쪽번호나 머리말만 읽혔다 — 그림뿐인 파일
        doc.issues.insert(0, ReadIssue(code="no_body", message=source_messages.issue("no_body")))
    if pages:
        text = source_messages.issue("scanned_pages", pages=pages)
        issue = ReadIssue(code="scanned_pages", message=text, pages=pages, count=len(pages))
        doc.issues.insert(0, issue)

    from rra.adapters.parsing._source_images import ImageBox

    images = source_structure.attach_images(doc, ImageBox(opened.load, ctx, extra))
    return {
        "doc": doc.model_dump(mode="json", exclude_defaults=True),
        "images": {
            number: {
                "media_type": image.media_type,
                "width": image.width,
                "height": image.height,
                "b64": base64.b64encode(image.data).decode("ascii"),
            }
            for number, image in images.items()
        },
    }
