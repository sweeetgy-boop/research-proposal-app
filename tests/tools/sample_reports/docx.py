"""지어낸 보고서 → DOCX. XML 을 직접 쓴다."""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

from tests.tools.sample_reports.content import Break, F, H, L, P, Report, T, picture

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS = (
    f'xmlns:w="{W}" xmlns:r="{R}" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"'
)
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
SIZES = {1: 20, 2: 15, 3: 13}
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'


def _para(text: str, *, style: str = "", props: str = "", size: float = 0, extra: str = "") -> str:
    ps = f'<w:pStyle w:val="{style}"/>' if style else ""
    rp = f'<w:rPr><w:sz w:val="{int(size * 2)}"/></w:rPr>' if size else ""
    run = f'<w:r>{rp}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'
    return f"<w:p><w:pPr>{ps}{props}</w:pPr>{run}{extra}</w:p>"


def _table(item: T) -> str:
    cols = len(item.rows[0])
    tops = {(r, c): (rs, cs) for r, c, rs, cs, _ in item.cells()}
    below = {
        (r + i, c): cs for (r, c), (rs, cs) in tops.items() for i in range(1, rs)
    }  # 아래로 이어지는 칸
    grid = "".join('<w:gridCol w:w="2000"/>' for _ in range(cols))
    rows = []
    for r, row in enumerate(item.rows):
        cells = []
        for c, text in enumerate(row):
            if (r, c) in tops:
                rs, cs = tops[(r, c)]
                merge = '<w:vMerge w:val="restart"/>' if rs > 1 else ""
            elif (r, c) in below:
                cs, merge, text = below[(r, c)], "<w:vMerge/>", ""
            else:
                continue
            span = f'<w:gridSpan w:val="{cs}"/>' if cs > 1 else ""
            cells.append(f"<w:tc><w:tcPr>{span}{merge}</w:tcPr>{_para(text)}</w:tc>")
        rows.append(f"<w:tr>{''.join(cells)}</w:tr>")
    return f"<w:tbl><w:tblPr/><w:tblGrid>{grid}</w:tblGrid>{''.join(rows)}</w:tbl>"


def _figure(rid: str, item: F) -> str:
    cx, cy = item.size[0] * 7000, item.size[1] * 7000
    return (
        f'<w:p><w:r><w:drawing><wp:inline><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="1" '
        'name="g"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/'
        '2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="g"/><pic:cNvPicPr/>'
        f'</pic:nvPicPr><pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/>'
        f'</a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" '
        f'cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )


def _styles(styled: bool) -> str:
    heads = "".join(
        f'<w:style w:type="paragraph" w:styleId="H{n}"><w:name w:val="heading {n}"/>'
        f'<w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="{n - 1}"/></w:pPr>'
        f'<w:rPr><w:sz w:val="{size * 2}"/></w:rPr></w:style>'
        for n, size in SIZES.items()
    )
    return (
        f'{XML}<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr><w:sz w:val="22"/>'
        "</w:rPr></w:rPrDefault></w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
        f"</w:style>{heads if styled else ''}</w:styles>"
    )


def write(
    report: Report,
    *,
    page_marks: bool = True,
    pages_off: int = 0,
    parts: dict[str, bytes] | None = None,
) -> bytes:
    """page_marks: 워드처럼 쪽이 바뀐 자리와 전체 쪽 수를 적는다. pages_off 는 그 수를 어긋나게."""
    links = [
        ("styles", f"{_REL}/styles", "styles.xml"),
        ("foot", f"{_REL}/footnotes", "footnotes.xml"),
    ]
    links += [("head", f"{_REL}/header", "header1.xml")]
    images: dict[str, bytes] = {}
    notes: list[str] = []
    turn = '<w:r><w:br w:type="page"/></w:r>'
    rendered = "<w:r><w:lastRenderedPageBreak/></w:r>" if page_marks else ""
    pages = 1
    body = [_para(report.title, size=24)]
    if report.toc:
        body.append(_para("목   차", size=20))
        for n, item in enumerate(i for i in report.items if isinstance(i, H)):
            line = f"<w:r><w:tab/><w:t>{n // 4 + 1}</w:t></w:r>"
            body.append(_para(item.text, extra=line))
    body.append(f"<w:p>{turn}</w:p>")
    fresh = True  # 다음 문단이 새 쪽에서 시작한다
    for item in report.items:
        if isinstance(item, Break):
            body.append(f"<w:p>{turn}</w:p>")
            fresh = True
            continue
        if isinstance(item, H):
            kind = {"style": f"H{item.level}"} if report.styled else {"size": SIZES[item.level]}
            made = _para(item.text, **kind)
        elif isinstance(item, P):
            mark = ""
            if item.note:
                notes.append(item.note)
                mark = f'<w:r><w:footnoteReference w:id="{len(notes)}"/></w:r>'
            made = _para(item.text, extra=mark)
        elif isinstance(item, L):
            made = _para(f"{item.marker} {item.text}")
        elif isinstance(item, T):
            unit = _para(item.unit) if item.unit else ""
            made = _para(item.caption) + unit + _table(item)
        else:
            rid = f"img{len(images) + 1}"
            images[f"media/{rid}.png"] = picture(item)
            links.append((rid, f"{_REL}/image", f"media/{rid}.png"))
            made = _figure(rid, item) + _para(item.caption)
        if fresh:
            pages += 1
            made = made.replace("</w:pPr>", f"</w:pPr>{rendered}", 1)
            fresh = False
        body.append(made)
    footnotes = "".join(
        f'<w:footnote w:id="{n}">{_para(text)}</w:footnote>' for n, text in enumerate(notes, 1)
    )
    relations = "".join(
        f'<Relationship Id="{i}" Type="{t}" Target="{path}"/>' for i, t, path in links
    )
    files = {
        "[Content_Types].xml": f'{XML}<Types xmlns="{_TYPES}"><Default Extension="xml" '
        'ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
        'relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": f'{XML}<Relationships xmlns="{_PACKAGE}"><Relationship Id="r1" '
        f'Type="{_REL}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": f"{XML}<w:document {_NS}><w:body>{''.join(body)}</w:body>"
        "</w:document>",
        "word/styles.xml": _styles(report.styled),
        "word/footnotes.xml": f'{XML}<w:footnotes xmlns:w="{W}">{footnotes}</w:footnotes>',
        "word/header1.xml": f'{XML}<w:hdr xmlns:w="{W}">{_para(report.header)}</w:hdr>',
        "word/_rels/document.xml.rels": f'{XML}<Relationships xmlns="{_PACKAGE}">{relations}'
        "</Relationships>",
        "docProps/app.xml": f'{XML}<Properties xmlns="http://schemas.openxmlformats.org/'
        f'officeDocument/2006/extended-properties"><Pages>{pages + pages_off}</Pages></Properties>',
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in files.items():
            zf.writestr(name, (parts or {}).pop(name, None) or text)
        for name, data in images.items():
            zf.writestr(f"word/{name}", (parts or {}).pop(f"word/{name}", data))
        for name, data in (parts or {}).items():
            zf.writestr(name, data)
    return out.getvalue()
