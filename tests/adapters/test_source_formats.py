"""형식마다의 까다로운 자리 (ADR 0135) — 자동 번호, 글머리표, 글상자, 수식, 차트, 변경 추적, 두 단.

지어낸 최소한의 조각만 담은 파일을 그때 만들어 읽는다.
"""

from __future__ import annotations

import re
import struct
from types import SimpleNamespace

import pytest

from rra.adapters.parsing._source_numbering import number
from rra.domain.models.source_doc import SourceDoc, SourceRead
from tests.adapters.test_source_reader import read
from tests.tools import sample_reports as samples
from tests.tools.sample_reports import content as c
from tests.tools.sample_reports import docx, hwp, hwpx

EMPTY = c.Report(title="", header="", items=(), toc=False)
BODY = "점검 기록을 모아 막힘이 잦은 자리를 가려냈다."


def rows(doc: SourceDoc) -> list[tuple]:
    return [(b.kind, b.level, b.marker, b.text) for b in doc.blocks]


@pytest.mark.parametrize(
    ("n", "style", "text"),
    [
        (3, "digit", "3"),
        (4, "roman", "IV"),
        (9, "roman_small", "ix"),
        (2, "circled", "②"),
        (3, "syllable", "다"),
        (2, "latin", "B"),
        (12, "korean", "십이"),
        (21, "hanja", "二十一"),
        (0, "digit", ""),
        (3, "none", ""),
    ],
)
def test_number_styles(n, style, text):
    assert number(n, style) == text


# ── DOCX ───────────────────────────────────────────────────
def word(body: str, **parts: str) -> SourceRead:
    files = {
        "word/document.xml": f"{docx.XML}<w:document {docx._NS}><w:body>{body}</w:body>"
        "</w:document>"
    }
    files |= {f"word/{name}.xml": text for name, text in parts.items()}
    return read("docx", docx.write(EMPTY, parts={k: v.encode() for k, v in files.items()}))


def wp(text: str, props: str = "", more: str = "") -> str:
    return f"<w:p><w:pPr>{props}</w:pPr><w:r><w:t>{text}</w:t></w:r>{more}</w:p>"


NUMBERING = (
    f'<w:numbering xmlns:w="{docx.W}"><w:abstractNum w:abstractNumId="7">'
    '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
    '<w:lvlText w:val="제 %1 장"/></w:lvl>'
    '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
    '<w:lvlText w:val="%1.%2"/></w:lvl></w:abstractNum>'
    '<w:abstractNum w:abstractNumId="8"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/>'
    '<w:lvlText w:val="\uf0b7"/></w:lvl></w:abstractNum>'
    '<w:num w:numId="1"><w:abstractNumId w:val="7"/></w:num>'
    '<w:num w:numId="2"><w:abstractNumId w:val="8"/></w:num></w:numbering>'
)


def num(ref: int, level: int) -> str:
    return f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{ref}"/></w:numPr>'


def test_docx_automatic_numbers_become_part_of_the_heading():
    """번호가 글에 없고 스타일이 붙여 주는 파일 — 화면에 보이는 번호를 다시 센다."""

    def head(level: int, text: str) -> str:
        return wp(text, f'{num(1, level)}<w:outlineLvl w:val="{level}"/>')

    body = head(0, "서론") + head(1, "목적") + head(1, "범위") + head(0, "현황") + head(1, "기록")
    found = word(body + wp("기록을 모은다", num(2, 0)), numbering=NUMBERING).doc
    assert rows(found) == [
        ("heading", 1, "", "제 1 장 서론"),
        ("heading", 2, "", "1.1 목적"),
        ("heading", 2, "", "1.2 범위"),
        ("heading", 1, "", "제 2 장 현황"),
        ("heading", 2, "", "2.1 기록"),
        ("list_item", None, "•", "기록을 모은다"),
    ]


def test_docx_wrappers_and_tracked_changes():
    body = (
        f"<w:sdt><w:sdtContent>{wp(BODY)}</w:sdtContent></w:sdt>"
        "<w:p><w:r><w:t>남은 글 </w:t></w:r><w:ins><w:r><w:t>더한 글</w:t></w:r></w:ins>"
        "<w:del><w:r><w:delText>지운 글</w:delText></w:r></w:del>"
        "<w:r><w:rPr><w:vanish/></w:rPr><w:t>숨긴 글</w:t></w:r></w:p>"
    )
    assert [b.text for b in word(body).doc.blocks] == [BODY, "남은 글 더한 글"]


def test_docx_toc_field_is_toc_even_without_dots():
    begin = '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
    begin += "<w:r><w:instrText>TOC</w:instrText></w:r>"
    end = '<w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'
    body = f"<w:p>{begin}<w:r><w:t>여는 말 3</w:t></w:r></w:p>{wp('맺는 말 9')}{end}{wp(BODY)}"
    found = word(body).doc
    assert [a.text for a in found.asides if a.kind == "toc"] == ["여는 말 3", "맺는 말 9"]
    assert [b.text for b in found.blocks] == [BODY]


def test_docx_things_that_cannot_be_moved_are_reported():
    math = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
    chart = 'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"'
    group = 'xmlns:g="urn:g"'
    body = (
        wp(BODY)
        + f"<w:p><w:r><w:t>값은 </w:t></w:r><m:oMath {math}><m:r/></m:oMath></w:p>"
        + f"<w:p><w:r><w:drawing><c:chart {chart}/></w:drawing></w:r></w:p>"
        + wp("[그림 1] 해마다의 건수")
        + f"<w:p><w:r><w:drawing><g:wgp {group}/></w:drawing></w:r></w:p>"
        + wp("[그림 2] 흐름")
        + '<w:p><w:r><w:drawing><a:blip r:link="nowhere"/></w:drawing></w:r></w:p>'
        + "<w:p><w:r><w:object/></w:r></w:p>"
    )
    found = word(body).doc
    assert [(x.reason, x.name) for x in found.lost] == [
        ("chart", "[그림 1] 해마다의 건수"),
        ("drawing", "[그림 2] 흐름"),
        ("linked", ""),
        ("embedded_object", ""),
    ]
    assert [(i.code, i.count) for i in found.issues] == [("equation", 1)]
    assert found.blocks[1].text == "값은 〔수식〕"


def test_docx_text_box_is_read_once():
    """같은 글상자를 두 가지로 적은 것(새 꼴·옛 꼴)은 한 번만."""
    box = f"<w:txbxContent>{wp('상자 안의 글')}</w:txbxContent>"
    twice = f"<x:AlternateContent xmlns:x='urn:x'><x:Choice><w:drawing>{box}</w:drawing></x:Choice>"
    twice += f"<x:Fallback><w:pict>{box}</w:pict></x:Fallback></x:AlternateContent>"
    found = word(f"{wp(BODY)}<w:p><w:r>{twice}</w:r></w:p>").doc
    assert [b.text for b in found.blocks] == [BODY, "상자 안의 글"]


# ── HWPX ───────────────────────────────────────────────────
HEADER = (
    f"{hwpx.XML}<hh:head {hwpx._NS}><hh:numberings><hh:numbering id='1'>"
    "<hh:paraHead level='1' start='1' numFormat='DIGIT'>제 ^1 장</hh:paraHead>"
    "<hh:paraHead level='2' start='1' numFormat='DIGIT'>^1.^2</hh:paraHead></hh:numbering>"
    "</hh:numberings><hh:bullets><hh:bullet id='3' char='□'/></hh:bullets>"
    "<hh:charPr id='0' height='1100'/>"
    "<hh:paraPr id='0'/><hh:paraPr id='1'><hh:heading type='OUTLINE' idRef='0' level='0'/>"
    "</hh:paraPr><hh:paraPr id='2'><hh:heading type='OUTLINE' idRef='0' level='1'/></hh:paraPr>"
    "<hh:paraPr id='3'><hh:heading type='BULLET' idRef='3' level='0'/></hh:paraPr>"
    "<hh:style id='0' name='바탕글' engName='Normal'/><hh:style id='1' name='개요 2' engName=''/>"
    "</hh:head>"
)


def hp(text: str, shape: int = 0, more: str = "", style: int = 0) -> str:
    return (
        f"<hp:p paraPrIDRef='{shape}' styleIDRef='{style}'><hp:run charPrIDRef='0'>"
        f"<hp:t>{text}</hp:t>{more}</hp:run></hp:p>"
    )


def hangul(body: str) -> SourceDoc:
    setup = "<hp:p><hp:run><hp:secPr outlineShapeIDRef='1'/></hp:run></hp:p>"
    section = f"{hwpx.XML}<hs:sec {hwpx._NS}>{setup}{body}</hs:sec>"
    parts = {"Contents/header.xml": HEADER, "Contents/section0.xml": section}
    return read("hwpx", hwpx.write(EMPTY, parts={k: v.encode() for k, v in parts.items()})).doc


def test_hwpx_outline_numbers_bullets_and_styles():
    found = hangul(
        hp("서론", 1) + hp("목적", 2) + hp("범위", 2) + hp("현황", 1) + hp("기록", 2)
        + hp("모은 것", 3) + hp("스타일로 단 제목", style=1) + hp(BODY)
    )  # fmt: skip
    assert rows(found) == [
        ("heading", 1, "", "제 1 장 서론"),
        ("heading", 2, "", "1.1 목적"),
        ("heading", 2, "", "1.2 범위"),
        ("heading", 1, "", "제 2 장 현황"),
        ("heading", 2, "", "2.1 기록"),
        ("list_item", None, "□", "모은 것"),
        ("heading", 2, "", "스타일로 단 제목"),
        ("paragraph", None, "", BODY),
    ]


def test_hwpx_deleted_text_is_left_out():
    mark = "남은<hp:deleteBegin/>지운 글<hp:deleteEnd/> 글<hp:lineBreak/>다음 줄"
    assert hangul(hp(mark)).blocks[0].text == "남은 글 다음 줄"


def test_hwpx_text_in_a_box_knows_its_page():
    """상자(1×1 표)로 두른 글은 본문으로 풀린다 — 그때도 쪽을 안다."""
    report = c.Report(title="", header="", items=(c.P(BODY), c.T("", ((BODY,),))), toc=False)
    for fmt in ("hwpx", "hwp"):
        blocks = read(fmt, samples.write(fmt, report)).doc.blocks
        assert [(b.kind, b.page) for b in blocks] == [("paragraph", 2)] * 2  # 1쪽은 표지


def test_hwpx_objects():
    named = "<hp:caption side='BOTTOM'><hp:subList>{}</hp:subList></hp:caption>"
    group = f"<hp:container>{named.format(hp('[그림 1] 흐름'))}<hp:rect/></hp:container>"
    inside = f"<hp:subList>{hp('상자 안의 글')}</hp:subList>"
    box = f"<hp:rect><hp:drawText>{inside}</hp:drawText></hp:rect>"
    found = hangul(
        hp(BODY, more="<hp:equation/>")
        + hp("", more=group)
        + hp("", more="<hp:ole/>")
        + hp("", more="<hp:pic><hc:img binaryItemIDRef='none'/></hp:pic>")
        + hp("", more=box)
        + hp("", more="<hp:line/>")
    )
    assert [(x.reason, x.name) for x in found.lost] == [
        ("drawing", "[그림 1] 흐름"),
        ("embedded_object", ""),
        ("linked", ""),
    ]
    assert found.blocks[0].text.endswith("〔수식〕") and found.blocks[-1].text == "상자 안의 글"
    assert [i.code for i in found.issues] == ["equation"]


# ── HWP ────────────────────────────────────────────────────
def old_hangul(*paras: bytes, info: bytes = b"") -> SourceDoc:
    text, controls = hwp._setup(1, 1)
    controls = bytearray(controls)
    struct.pack_into("<H", controls, 4 + 18, 1)  # 구역의 개요 번호 모양 = 1번
    first = hwp._para(0, text, controls=bytes(controls))
    return read("hwp", hwp.write(EMPTY, body=first + b"".join(paras), info=info)).doc


def shape_record(kind: int, level: int, ref: int) -> bytes:
    data = struct.pack("<I", kind << 23 | level << 25).ljust(30, b"\0") + struct.pack("<H", ref)
    return hwp.record("shape", 1, data.ljust(54, b"\0"))


def test_hwp_outline_numbers_and_bullets():
    heads = ["제 ^1 장", "^1.^2", "", "", "", "", ""]
    numbering = b"".join(b"\0" * 12 + hwp._word(t) for t in heads) + struct.pack("<H", 0)
    numbering += struct.pack("<7I", *[1] * 7)
    # 문단 모양 4 = 개요 1수준, 5 = 개요 2수준, 6 = 글머리표
    info = hwp.record("numbering", 1, numbering)
    info += hwp.record("bullet", 1, b"\0" * 12 + "□".encode("utf-16-le"))
    info += shape_record(1, 0, 0) + shape_record(1, 1, 0) + shape_record(3, 0, 1)
    texts = [("서론", 4), ("목적", 5), ("범위", 5), ("현황", 4), ("기록", 5), ("모은 것", 6)]
    found = old_hangul(*(hwp._para(0, hwp._utf(t), shape=s) for t, s in texts), info=info)
    assert rows(found) == [
        ("heading", 1, "", "제 1 장 서론"),
        ("heading", 2, "", "1.1 목적"),
        ("heading", 2, "", "1.2 범위"),
        ("heading", 1, "", "제 2 장 현황"),
        ("heading", 2, "", "2.1 기록"),
        ("list_item", None, "□", "모은 것"),
    ]


def test_hwp_objects():
    def holder(name: str, inner: bytes = b"") -> bytes:
        head = hwp.record("ctrl", 1, hwp._object("gso ", 20000, 9000))
        body = hwp.record("component", 2, hwp._ctrl(name) * 2 + b"\0" * 40) + inner
        return hwp._para(0, hwp._inline(11, "gso "), controls=head + body)

    inside = hwp.record("list", 3, struct.pack("<HHI", 1, 0, 0)) + hwp._para(
        3, hwp._utf("상자 안의 글")
    )
    equation = hwp._para(
        0,
        hwp._utf("값은 ") + hwp._inline(11, "eqed"),
        controls=hwp.record("ctrl", 1, hwp._ctrl("eqed") + b"\0" * 40),
    )
    found = old_hangul(
        hwp._para(0, hwp._utf(BODY)),
        equation,
        holder("$con"),
        holder("$ole"),
        holder("$rec", inside),
        holder("$lin"),
    )
    assert [x.reason for x in found.lost] == ["drawing", "embedded_object"]
    texts = [b.text for b in found.blocks if b.kind == "paragraph"]
    assert texts == [BODY, "값은 〔수식〕", "상자 안의 글"]
    assert [i.code for i in found.issues] == ["equation"]


# ── PDF ────────────────────────────────────────────────────
def pdf(draw) -> SourceDoc:
    import pymupdf

    doc = pymupdf.open()
    draw(doc, pymupdf)
    return read("pdf", doc.tobytes()).doc


def test_pdf_two_columns_are_read_one_after_the_other():
    def draw(doc, _):
        page = doc.new_page()
        for n in range(12):
            for x, text in ((60, f"왼쪽 {n} 줄이고 꽉 찬"), (320, f"오른쪽 {n} 줄이고 꽉 찬")):
                page.insert_text((x, 100 + 18 * n), f"{text} 글이다", fontname="korea")

    text = " ".join(b.text for b in pdf(draw).blocks)
    assert text.index("왼쪽 11") < text.index("오른쪽 0")


def test_pdf_ruled_paper_is_not_a_table():
    """눈금선만 있고 글이 칸에 거의 없는 것은 표가 아니다 — 글은 남는다."""

    def draw(doc, mu):
        page = doc.new_page()
        for r in range(10):
            for k in range(6):
                x, y = 60 + 70 * k, 100 + 40 * r
                page.draw_rect(mu.Rect(x, y, x + 70, y + 40))
        page.insert_text((64, 120), "한 칸 글", fontname="korea")

    found = pdf(draw)
    assert not any(b.kind == "table" for b in found.blocks)
    assert "한 칸 글" in " ".join(b.text for b in found.blocks)


def test_pdf_text_over_a_background_picture_stays_in_the_body():
    back = c.picture(c.F("", size=(300, 300)))

    def draw(doc, mu):
        page = doc.new_page()
        page.insert_image(mu.Rect(50, 80, 545, 700), stream=back)
        for k in range(30):
            page.insert_text((72, 110 + 18 * k), f"{k}번째 줄 — {BODY}", fontname="korea")

    text = " ".join(b.text for b in pdf(draw).blocks)
    assert all(f"{k}번째 줄" in text for k in range(30))


def test_pdf_repeated_logo_is_not_a_figure():
    logo = c.picture(c.F("", size=(120, 60)))

    def draw(doc, mu):
        for n in range(6):
            page = doc.new_page()
            page.insert_image(mu.Rect(60, 30, 120, 60), stream=logo)
            for k in range(8):
                page.insert_text((72, 200 + 20 * k), f"{n}쪽 {k}번째 줄의 글", fontname="korea")

    assert not any(b.kind == "figure" for b in pdf(draw).blocks)


def test_pdf_pages_that_share_one_resource_list_keep_their_figures():
    """모든 쪽이 자원 목록 하나를 함께 쓰는 PDF — 한 번 나온 그림이 상표로 보이면 안 된다."""
    import pymupdf

    doc = pymupdf.open()
    for n in range(5):
        page = doc.new_page()
        page.insert_text((72, 100), f"{n}번째 쪽 — {BODY}", fontname="korea")
        page.insert_image(
            pymupdf.Rect(100, 200, 300, 300), stream=c.picture(c.F("", seed=n, size=(200, 100)))
        )
    names = {"XObject": "", "Font": ""}
    for n, page in enumerate(doc):  # 이름을 쪽마다 다르게 — PyMuPDF 판에 따라 모두 같기도 하다
        for kind in names:
            found = doc.xref_get_key(page.xref, f"Resources/{kind}")[1]
            name, ref = re.search(r"/(\S+) (\d+ 0 R)", found).groups()
            names[kind] += f"/{kind}{n} {ref}"
            for xref in page.get_contents():
                stream = doc.xref_stream(xref).replace(
                    f"/{name} ".encode(), f"/{kind}{n} ".encode()
                )
                doc.update_stream(xref, stream)
    owner = doc.get_new_xref()
    doc.update_object(owner, f"<</XObject<<{names['XObject']}>>/Font<<{names['Font']}>>>>")
    for page in doc:
        doc.xref_set_key(page.xref, "Resources", f"{owner} 0 R")
    data = doc.tobytes()
    again = pymupdf.open(stream=data, filetype="pdf")
    assert all(len(p.get_images()) >= 3 for p in again)  # 목록에는 여러 쪽의 것이 다 보인다
    placed = sum(len(p.get_image_info()) for p in again)
    figures = [b for b in read("pdf", data).doc.blocks if b.kind == "figure"]
    assert len(figures) == placed == 5


def test_pdf_tables_are_skipped_when_time_runs_out(monkeypatch):
    from rra.adapters.parsing import source_pdf

    late = SimpleNamespace(monotonic=lambda: 1e12)
    monkeypatch.setattr(source_pdf, "time", late)

    found = read("pdf", samples.write("pdf", samples.small())).doc
    issue = next(i for i in found.issues if i.code == "tables_skipped")
    assert issue.pages == [3, 4]
    assert "막힘" in " ".join(b.text for b in found.blocks)
    assert ("table", "not_found") in [(x.kind, x.reason) for x in found.lost]
