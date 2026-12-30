"""지어낸 보고서 → HWPX. XML 을 직접 쓴다."""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

from tests.tools.sample_reports import _han
from tests.tools.sample_reports._han import HanP
from tests.tools.sample_reports.content import F, Report, T, picture

_NS = (
    'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
    'xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
    'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core" '
    'xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head" '
    'xmlns:opf="http://www.idpf.org/2007/opf/"'
)
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_LOOKS = sorted(_han.SIZES)  # charPr id = 이 목록에서의 자리


def _header() -> str:
    chars = "".join(
        f'<hh:charPr id="{n}" height="{int(_han.SIZES[k] * 100)}"/>' for n, k in enumerate(_LOOKS)
    )
    outline = "".join(
        f'<hh:paraPr id="{n}"><hh:heading type="OUTLINE" idRef="0" level="{n - 1}"/></hh:paraPr>'
        for n in (1, 2, 3)
    )
    return (
        f'{XML}<hh:head {_NS} version="1.4" secCnt="1"><hh:refList><hh:charProperties>{chars}'
        '</hh:charProperties><hh:paraProperties><hh:paraPr id="0"><hh:heading type="NONE" '
        f'idRef="0" level="0"/></hh:paraPr>{outline}</hh:paraProperties><hh:styles><hh:style '
        'id="0" type="PARA" name="바탕글" engName="Normal" paraPrIDRef="0" charPrIDRef="0"/>'
        "</hh:styles></hh:refList></hh:head>"
    )


def _setup(columns: int) -> str:
    m = _han.MARGIN
    sides = " ".join(f'{k}="{v}"' for k, v in m.items())
    return (
        f'<hp:run charPrIDRef="0"><hp:secPr outlineShapeIDRef="1"><hp:startNum pageStartsOn='
        f'"BOTH" page="0"/><hp:pagePr landscape="WIDELY" width="{_han.WIDE}" height="{_han.HIGH}">'
        f'<hp:margin gutter="0" {sides}/></hp:pagePr></hp:secPr><hp:ctrl><hp:colPr '
        f'type="NEWSPAPER" colCount="{columns}"/></hp:ctrl></hp:run>'
    )


def _simple(text: str) -> str:
    run = f'<hp:run charPrIDRef="0"><hp:t>{escape(text)}</hp:t></hp:run>'
    return f'<hp:p paraPrIDRef="0" styleIDRef="0">{run}</hp:p>'


def _sub(inner: str) -> str:
    return f"<hp:subList>{inner}</hp:subList>"


def _placed(para: HanP, side: str) -> str:
    unit = _simple(para.item.unit) if isinstance(para.item, T) and para.item.unit else ""
    return (
        f'<hp:sz width="{_han.BODY_WIDTH}" height="{para.height}"/><hp:pos treatAsChar="1"/>'
        f'<hp:caption side="{side}">{_sub(_simple(para.item.caption) + unit)}</hp:caption>'
    )


def _table(para: HanP) -> str:
    item: T = para.item
    rows: dict[int, list[str]] = {n: [] for n in range(len(item.rows))}
    for r, c, rs, cs, text in item.cells():
        rows[r].append(
            f'<hp:tc>{_sub(_simple(text))}<hp:cellAddr colAddr="{c}" rowAddr="{r}"/>'
            f'<hp:cellSpan colSpan="{cs}" rowSpan="{rs}"/></hp:tc>'
        )
    body = "".join(f"<hp:tr>{''.join(cells)}</hp:tr>" for cells in rows.values())
    return f"<hp:tbl>{_placed(para, 'TOP')}{body}</hp:tbl>"


def _para(para: HanP, number: int, images: dict[str, bytes], first: str) -> str:
    inner = ""
    if isinstance(para.item, T):
        inner = _table(para)
    elif isinstance(para.item, F):
        name = f"image{len(images) + 1}"
        images[name] = picture(para.item)
        inner = f'<hp:pic>{_placed(para, "BOTTOM")}<hc:img binaryItemIDRef="{name}"/></hp:pic>'
    text = f"<hp:t>{escape(para.text)}</hp:t>" if para.text else ""
    if para.toc:
        text = f"<hp:t>{escape(para.text)}<hp:tab/>{para.toc}</hp:t>"
    if para.note:
        text += (
            f'<hp:ctrl><hp:footNote number="1">{_sub(_simple(para.note))}</hp:footNote></hp:ctrl>'
        )
    look = _LOOKS.index(para.look)
    segs = "".join(
        f'<hp:lineseg textpos="{at}" vertpos="{top}" vertsize="{high}" textheight="{high}" '
        f'horzpos="0" horzsize="{_han.BODY_WIDTH}" flags="393216"/>'
        for at, top, high in para.lines
    )
    return (
        f'<hp:p id="{number}" paraPrIDRef="{para.level}" styleIDRef="0" '
        f'pageBreak="{int(para.new_page)}">{first}<hp:run charPrIDRef="{look}">{text}{inner}'
        f"</hp:run><hp:linesegarray>{segs}</hp:linesegarray></hp:p>"
    )


def write(
    report: Report, *, columns: int = 1, layout: bool = True, parts: dict[str, bytes] | None = None
) -> bytes:
    """layout=False 면 줄 배치 기록 없이 쓴다(다른 프로그램이 만든 파일처럼)."""
    images: dict[str, bytes] = {}
    head = (
        f'<hp:run charPrIDRef="0"><hp:ctrl><hp:header applyPageType="BOTH">'
        f"{_sub(_simple(report.header))}</hp:header></hp:ctrl></hp:run>"
    )
    body = []
    for n, para in enumerate(_han.paragraphs(report)):
        if not layout:
            para.lines = []
        body.append(_para(para, n, images, _setup(columns) + head if n == 0 else ""))
    items = "".join(
        f'<opf:item id="{n}" href="BinData/{n}.png" media-type="image/png"/>' for n in images
    )
    files = {
        "version.xml": f'{XML}<v application="sample"/>',
        "Contents/header.xml": _header(),
        "Contents/section0.xml": f"{XML}<hs:sec {_NS}>{''.join(body)}</hs:sec>",
        "Contents/content.hpf": f"{XML}<opf:package {_NS}><opf:manifest>{items}</opf:manifest>"
        "</opf:package>",
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(zipfile.ZipInfo("mimetype"), b"application/hwp+zip")
        for name, text in files.items():
            zf.writestr(name, (parts or {}).get(name) or text)
        for name, data in images.items():
            zf.writestr(f"BinData/{name}.png", data)
        for name, data in (parts or {}).items():
            if name not in files:
                zf.writestr(name, data)
    return out.getvalue()
