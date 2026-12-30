"""HWPX 파일 묶음 (ADR 0138) — 구역 XML·그림을 빈 문서의 뼈대에 담고, 쪽을 어림한다.

뼈대(스타일 이름·설정 파일)와 쪽 어림만 python-hwpx 를 쓴다. 만든 XML 은 모두 defusedxml 로 다시
읽어 넣은 글이 하나도 빠지거나 바뀌지 않았는지 본다(보안 F). 같은 입력이면 같은 바이트다.
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache

import defusedxml.ElementTree as DET

from rra.application.ports.renderer import RenderRejected

log = logging.getLogger(__name__)
_FIXED_TIME = (2020, 1, 1, 0, 0, 0)  # 파일에 만든 시각을 남기지 않는다
_HEADER, _SECTION = "Contents/header.xml", "Contents/section0.xml"
_HPF, _RDF = "Contents/content.hpf", "META-INF/container.rdf"
_PREVIEW = "Preview/PrvText.txt"
_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


@lru_cache(maxsize=1)
def _skeleton() -> tuple[tuple[str, bytes], ...]:
    from hwpx.document import HwpxDocument

    with zipfile.ZipFile(io.BytesIO(HwpxDocument.new().to_bytes())) as archive:
        return tuple((i.filename, archive.read(i.filename)) for i in archive.infolist())


def blank_header() -> str:
    return dict(_skeleton())[_HEADER].decode("utf-8")


def _put(text: str, before: str, new: str) -> str:
    if text.count(before) != 1:
        raise RuntimeError("빈 문서의 짜임이 예상과 다릅니다.")
    return text.replace(before, new + before)


def _hpf(text: str, sections: int, images: Mapping[str, tuple[str, bytes]]) -> str:
    more = range(1, sections)
    items = "".join(
        f'<opf:item id="section{i}" href="Contents/section{i}.xml" media-type="application/xml"/>'
        for i in more
    ) + "".join(
        f'<opf:item id="{name}" href="BinData/{name}.{ext}" '
        f'media-type="image/{"jpeg" if ext == "jpg" else ext}" isEmbeded="1"/>'
        for name, (ext, _) in images.items()
    )
    spine = "".join(f'<opf:itemref idref="section{i}" linear="yes"/>' for i in more)
    text = re.sub(
        r'(<opf:meta name="(?:Created|Modified)Date" content="text">)[^<]*',
        r"\g<1>2020-01-01T00:00:00Z",
        text,
    )
    return _put(_put(text, "</opf:manifest>", items), "</opf:spine>", spine)


def _rdf(text: str, sections: int) -> str:
    pkg = "http://www.hancom.co.kr/hwpml/2016/meta/pkg#"
    more = "".join(
        f'<rdf:Description rdf:about=""><ns0:hasPart xmlns:ns0="{pkg}" '
        f'rdf:resource="Contents/section{i}.xml"/></rdf:Description>'
        f'<rdf:Description rdf:about="Contents/section{i}.xml"><rdf:type '
        f'rdf:resource="{pkg}SectionFile"/></rdf:Description>'
        for i in range(1, sections)
    )
    return _put(text, "</rdf:RDF>", more)


def build(header: str, sections: Sequence[str], images: Mapping[str, tuple[str, bytes]],
          preview: str = "") -> bytes:  # fmt: skip
    """`sections` 는 구역마다 단락 XML 을 이어 붙인 것, `images` 는 이름 → (확장자, 바이트)."""
    parts = dict(_skeleton())
    opening = re.match(rb".*?<hs:sec\b[^>]*>", parts[_SECTION], re.S)
    if opening is None:
        raise RuntimeError("빈 문서의 짜임이 예상과 다릅니다.")
    head = opening[0].decode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:

        def put(name: str, data: bytes) -> None:
            info = zipfile.ZipInfo(name, _FIXED_TIME)
            stored = name == "mimetype"
            info.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
            archive.writestr(info, data)

        for name, data in parts.items():
            if name == _HEADER:
                put(name, header.encode("utf-8"))
            elif name == _SECTION:
                for i, body in enumerate(sections):
                    put(f"Contents/section{i}.xml", f"{head}{body}</hs:sec>".encode())
            elif name == _HPF:
                put(name, _hpf(data.decode("utf-8"), len(sections), images).encode("utf-8"))
            elif name == _RDF:
                put(name, _rdf(data.decode("utf-8"), len(sections)).encode("utf-8"))
            elif name == _PREVIEW:
                put(name, preview.encode("utf-8"))
            else:
                put(name, data)
        for name, (ext, data) in images.items():
            put(f"BinData/{name}.{ext}", data)
    return out.getvalue()


def _shown(node: object) -> str:
    """`<hp:t>` 하나의 글 — 강제 줄바꿈은 "\\n"."""
    out = [node.text or ""]  # type: ignore[attr-defined]
    for child in node:  # type: ignore[attr-defined]
        out.append("\n" if child.tag == f"{_HP}lineBreak" else "")
        out.append(child.tail or "")
    return "".join(out)


def verify(data: bytes, texts: Iterable[str]) -> None:
    """모든 XML 을 다시 읽고, 넣은 글이 그대로 있는지 본다. 다르면 내보내지 않는다."""
    found: Counter[str] = Counter()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if not name.endswith((".xml", ".hpf", ".rdf")):
                    continue
                root = DET.fromstring(archive.read(name))
                if name.startswith("Contents/section"):
                    found.update(_shown(t) for t in root.iter(f"{_HP}t"))
    except Exception as exc:  # noqa: BLE001 — defusedxml·zip: 까닭의 종류만 남긴다
        raise RenderRejected(
            f"만든 한글 파일을 다시 읽지 못했습니다 ({type(exc).__name__})."
        ) from exc
    if +found != Counter(texts):
        raise RenderRejected("만든 한글 파일의 글이 보고서와 다릅니다.")


def pages(data: bytes) -> list[int] | None:
    """본문 단락마다 놓인 쪽(1부터, 구역을 이어서). 어림하지 못하면 None."""
    from hwpx.layout.pages import estimate_pages

    try:
        found = estimate_pages(data)
    except Exception as exc:  # noqa: BLE001 — 어림은 없어도 된다
        log.warning("report.pages_failed", extra={"error": type(exc).__name__})
        return None
    if found.pages is None or found.unsupported:
        log.warning("report.pages_unsupported", extra={"count": len(found.unsupported)})
        return None
    out: list[int] = []
    for lines in found.lines:
        out.append(lines[0].page if lines else (out[-1] if out else 1))
    return out
