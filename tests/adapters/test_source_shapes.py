"""한글·워드 파일에서 값이 바뀌거나 말없이 빠지기 쉬운 모양 (ADR 0135) — 글은 모두 지어낸 것이다."""

from __future__ import annotations

import io
import struct
import zipfile

import pytest
from PIL import Image

from rra.domain.models.source_doc import SourceDoc, SourceRead
from tests.adapters.test_source_formats import BODY, EMPTY, old_hangul, wp
from tests.adapters.test_source_reader import read, why
from tests.tools import sample_reports as samples
from tests.tools.sample_reports import _han, docx, hwp, hwpx

BREAK = "<w:r><w:lastRenderedPageBreak/></w:r>"
NEXT = '<w:r><w:br w:type="page"/></w:r>'
SUPER = '<w:vertAlign w:val="superscript"/>'


def texts(doc: SourceDoc) -> list[str]:
    return [b.text for b in doc.blocks if b.text]


def told(doc: SourceDoc) -> dict[str, int]:
    return {i.code: i.count for i in doc.issues}


def picture(wide: int = 200, high: int = 100, corner: tuple = (0, 0, 60, 30)) -> bytes:
    """한 귀퉁이만 빨간 그림 — 자르고 돌린 것이 맞는지 본다."""
    made = Image.new("RGB", (wide, high), (240, 240, 240))
    made.paste((220, 20, 20), corner)
    out = io.BytesIO()
    made.save(out, "PNG")
    return out.getvalue()


def red(found: SourceRead, x: float, y: float) -> bool:
    image = next(iter(found.images.values()))
    with Image.open(io.BytesIO(image.data)) as made:
        spot = made.convert("RGB").getpixel((int(x * made.width), int(y * made.height)))
    return spot[0] > 180 and spot[1] < 90


# ── DOCX ───────────────────────────────────────────────────
def word(body: str, pages: int | None = None, **parts: str) -> SourceRead:
    space = "http://schemas.microsoft.com/office/word/2010"
    more = f'xmlns:wps="{space}/wordprocessingShape" xmlns:wpg="{space}/wordprocessingGroup"'
    more += ' xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    files = {
        "word/document.xml": f"{docx.XML}<w:document {docx._NS} {more}><w:body>{body}</w:body>"
        "</w:document>",
        "word/_rels/document.xml.rels": "<Relationships><Relationship Id='p1' Type='x/image' "
        "Target='media/p1.png'/></Relationships>",
    }
    if pages is not None:
        files["docProps/app.xml"] = f"<Properties><Pages>{pages}</Pages></Properties>"
    files |= {f"word/{name}.xml": text for name, text in parts.items()}
    made = {k: v.encode() for k, v in files.items()} | {"word/media/p1.png": picture()}
    return read("docx", docx.write(EMPTY, parts=made))


def run(text: str, props: str = "") -> str:
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def table(*lines: list[str]) -> str:
    cells = ("".join(f"<w:tc><w:tcPr/>{x}</w:tc>" for x in line) for line in lines)
    return "<w:tbl>" + "".join(f"<w:tr>{x}</w:tr>" for x in cells) + "</w:tbl>"


def drawing(inner: str = "", cx: int = 2_000_000, kind: str = "inline", props: str = "") -> str:
    inner = (
        inner or f'<pic:pic><pic:blipFill><a:blip r:embed="p1"/>{props}</pic:blipFill></pic:pic>'
    )
    return (
        f'<w:r><w:drawing><wp:{kind}><wp:extent cx="{cx}" cy="1000000"/><a:graphic>'
        f"<a:graphicData>{inner}</a:graphicData></a:graphic></wp:{kind}></w:drawing></w:r>"
    )


def test_docx_scripts_do_not_change_the_number():
    body = (
        f"<w:p>{run('농도는 10')}{run('6', SUPER)}{run(' 개, 25 m')}{run('2', SUPER)}"
        f"{run(', CO')}{run('2', SUPER.replace('superscript', 'subscript'))}"
        f"{run(', 10')}{run('-3', SUPER)}{run(', 값')}{run('주1', SUPER)}</w:p>"
    )
    assert texts(word(body).doc) == ["농도는 10⁶ 개, 25 m², CO₂, 10⁻³, 값^(주1)"]


def test_docx_script_from_a_character_style():
    style = (
        f'<w:styles xmlns:w="{docx.W}"><w:style w:type="character" w:styleId="Up">'
        f'<w:name w:val="up"/><w:rPr>{SUPER}</w:rPr></w:style></w:styles>'
    )
    body = f"<w:p>{run('10')}{run('6', '<w:rStyle w:val="Up"/>')}</w:p>"
    assert texts(word(body, styles=style).doc) == ["10⁶"]


def test_docx_signs_written_as_symbols():
    def sign(font: str, code: str) -> str:
        return f'<w:r><w:sym w:font="{font}" w:char="{code}"/></w:r>'

    body = (
        f"<w:p>{run('오차 10 ')}{sign('Symbol', 'F0B1')}{run(' 2, ')}{sign('Symbol', 'F02D')}"
        f"{run('5.1, 값 ')}{sign('Mystery', 'F0AA')}{run(' 7')}</w:p>"
        f"<w:p>{run('표 3')}<w:r><w:noBreakHyphen/></w:r>{run('1 의 값')}</w:p>"
    )
    found = word(body).doc
    assert texts(found) == ["오차 10 ± 2, −5.1, 값 〔기호〕 7", "표 3-1 의 값"]
    assert told(found) == {"unknown_symbol": 1}


def test_docx_unknown_wrappers_are_opened():
    ruby = (
        f"<w:r><w:ruby><w:rt>{run('읽는 법')}</w:rt><w:rubyBase>{run('본디 글')}</w:rubyBase>"
        "</w:ruby></w:r>"
    )
    body = f'<w:p>{run("앞 ")}<w:bdo w:val="ltr">{run("42건 ")}</w:bdo>{ruby}</w:p>'
    body += '<w:altChunk r:id="p1"/>'
    found = word(body).doc
    assert texts(found) == ["앞 42건 본디 글"] and told(found) == {"embedded_part": 1}


def test_docx_text_hidden_by_a_style_is_left_out_and_told():
    hide = "<w:rPr><w:vanish/></w:rPr>"
    style = (
        f'<w:styles xmlns:w="{docx.W}"><w:style w:type="paragraph" w:styleId="A">{hide}</w:style>'
        '<w:style w:type="paragraph" w:styleId="B"><w:basedOn w:val="A"/></w:style></w:styles>'
    )
    found = word(wp(BODY) + wp("숨은 글 777건", '<w:pStyle w:val="B"/>'), styles=style).doc
    assert texts(found) == [BODY] and told(found) == {"hidden_text": 1}


def test_docx_group_keeps_both_the_picture_and_the_text():
    box = f"<wps:wsp><wps:txbx><w:txbxContent>{wp('상자 글 12건')}</w:txbxContent>"
    box += "</wps:txbx></wps:wsp>"
    pic = '<pic:pic><pic:blipFill><a:blip r:embed="p1"/></pic:blipFill></pic:pic>'
    found = word(f"<w:p>{drawing(f'<wpg:wgp>{pic}{box}</wpg:wgp>')}</w:p>{wp(BODY)}").doc
    assert [b.kind for b in found.blocks] == ["paragraph", "figure", "paragraph"]
    assert found.blocks[0].text == "상자 글 12건"


def test_docx_tiny_pictures_are_decoration():
    found = word(f"{wp(BODY)}<w:p>{drawing(cx=100_000)}</w:p><w:p>{drawing()}</w:p>")
    assert [b.kind for b in found.doc.blocks] == ["paragraph", "figure"]


def test_docx_picture_is_shown_as_the_document_shows_it():
    whole = word(f"<w:p>{drawing()}</w:p>{wp(BODY)}")
    cut = word(f"<w:p>{drawing(props='<a:srcRect l="50000"/>')}</w:p>{wp(BODY)}")
    assert red(whole, 0.1, 0.1) and not red(cut, 0.1, 0.1)
    assert next(iter(cut.images.values())).width == 100
    turned = (
        '<pic:pic><pic:blipFill><a:blip r:embed="p1"/></pic:blipFill>'
        '<pic:spPr><a:xfrm rot="5400000"/></pic:spPr></pic:pic>'
    )
    found = word(f"<w:p>{drawing(turned)}</w:p>{wp(BODY)}")
    image = next(iter(found.images.values()))
    assert (image.width, image.height) == (100, 200) and red(found, 0.9, 0.1)


def test_docx_list_that_starts_again():
    numbers = (
        f'<w:numbering xmlns:w="{docx.W}"><w:abstractNum w:abstractNumId="7"><w:lvl w:ilvl="0">'
        '<w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1)"/></w:lvl>'
        '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="7"/></w:num><w:num '
        'w:numId="2"><w:abstractNumId w:val="7"/><w:lvlOverride w:ilvl="0"><w:startOverride '
        'w:val="1"/></w:lvlOverride></w:num></w:numbering>'
    )

    def item(ref: int) -> str:
        return wp("값", f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{ref}"/></w:numPr>')

    found = word(item(1) + item(1) + wp(BODY) + item(2) + item(2), numbering=numbers).doc
    assert [b.marker for b in found.blocks if b.kind == "list_item"] == ["1)", "2)", "1)", "2)"]


def test_docx_columns_skipped_at_the_start_of_a_row():
    grid = table([wp("가"), wp("나"), wp("다")], [wp("라"), wp("마")])
    late = grid[: grid.rindex("<w:tr>") + 6] + '<w:trPr><w:gridBefore w:val="1"/></w:trPr>'
    late += grid[grid.rindex("<w:tr>") + 6 :]
    cells = next(b.table for b in word(late).doc.blocks if b.table).cells
    assert {(x.row, x.col, x.text) for x in cells if x.row} == {(1, 1, "라"), (1, 2, "마")}


# 쪽 — 확실하지 않으면 적지 않는다
def test_docx_table_that_starts_on_a_new_page():
    first = f"<w:p>{BREAK}{run('연도')}</w:p>"
    body = (
        wp(BODY) + wp("표 1. 건수") + table([first, wp("건수")], [wp("2024"), wp("12")]) + wp(BODY)
    )
    found = word(body, pages=2).doc
    assert [(b.kind, b.page) for b in found.blocks] == [
        ("paragraph", 1),
        ("caption", 1),
        ("table", 2),
        ("paragraph", 2),
    ]


def test_docx_figure_before_the_page_turns():
    body = f"{wp(BODY)}<w:p>{drawing()}{run('뒤 글이 이어지고 ')}{BREAK}{run('다음 쪽')}</w:p>"
    found = word(body, pages=2).doc
    assert [(b.kind, b.page, b.page_end) for b in found.blocks][1:] == [
        ("figure", 1, 1),
        ("paragraph", 1, 2),
    ]


def test_docx_floating_picture_does_not_claim_a_page():
    found = word(f"{wp(BODY)}<w:p>{drawing(kind='anchor')}{run('곁의 글')}</w:p>", pages=1).doc
    assert [(b.kind, b.page) for b in found.blocks if b.kind == "figure"] == [("figure", None)]


@pytest.mark.parametrize(
    "body",
    [
        "".join(wp(BODY, more=NEXT) for _ in range(4)),  # 쪽 나눔이 넷인데 한 쪽이라고 한다
        "".join(wp(BODY) for _ in range(150)),  # 한 쪽에 들어갈 수 없는 글
        "".join(wp(BODY, "<w:pageBreakBefore/>") for _ in range(4)),
    ],
)
def test_docx_page_count_that_cannot_be_true(body):
    found = word(body, pages=1).doc
    assert found.page_count is None and {b.page for b in found.blocks} == {None}


def test_docx_row_that_turns_the_page_twice():
    """줄 하나가 쪽을 넘으면 칸마다 표시가 있다 — 그대로 세면 쪽이 둘씩 는다."""
    split = f"<w:p>{run('앞')}{BREAK}{run('뒤')}</w:p>"
    found = word(wp(BODY) + table([split, split], [wp("a"), wp("b")]) + wp(BODY), pages=3).doc
    assert found.page_count is None and {b.page for b in found.blocks} == {None}


# ── HWPX ───────────────────────────────────────────────────
def hx(body: str, header: str = "", media: bytes = b"") -> SourceRead:
    parts = {"Contents/section0.xml": f"{hwpx.XML}<hs:sec {hwpx._NS}>{body}</hs:sec>".encode()}
    if header:
        parts["Contents/header.xml"] = header.encode()
    if media:
        item = '<opf:item id="i1" href="BinData/i1.png" media-type="image/png"/>'
        parts["Contents/content.hpf"] = (
            f"{hwpx.XML}<opf:package {hwpx._NS}><opf:manifest>{item}</opf:manifest></opf:package>"
        ).encode()
        parts["BinData/i1.png"] = media
    return read("hwpx", hwpx.write(EMPTY, parts=parts))


def para(*runs: str, looks: tuple[int, ...] = (), tail: str = "", props: str = "") -> str:
    looks = looks or (0,) * len(runs)
    inner = "".join(
        f'<hp:run charPrIDRef="{k}">{r}</hp:run>' for r, k in zip(runs, looks, strict=True)
    )
    return f'<hp:p paraPrIDRef="0" styleIDRef="0" {props}>{inner}{tail}</hp:p>'


def t(text: str) -> str:
    return f"<hp:t>{text}</hp:t>"


def test_hwpx_scripts_and_hyphens():
    plain = '<hh:charPr id="1" height="1100"/>'
    header = hwpx._header()
    at = header.index("</hh:charProperties>")
    looks = "".join(
        plain.replace('"1"', f'"{n}"', 1).replace("/>", f"><hh:{kind}/></hh:charPr>")
        for n, kind in ((21, "supscript"), (22, "subscript"))
    )
    header = header[:at] + looks + header[at:]
    first = para(t("10"), t("6"), t(" 개, CO"), t("2"), looks=(0, 21, 0, 22))
    found = hx(first + para(t("표 3<hp:hyphen/>1 의 값은 <hp:hyphen/>5.2")), header).doc
    assert texts(found) == ["10⁶ 개, CO₂", "표 3-1 의 값은 -5.2"]


def test_hwpx_deletion_over_runs_and_paragraphs():
    begin, end = '<hp:deleteBegin TcId="1"/>', '<hp:deleteEnd TcId="1"/>'
    grid = "<hp:tbl><hp:tr><hp:tc><hp:subList><hp:p><hp:run><hp:t>지운 표</hp:t></hp:run></hp:p>"
    grid += "</hp:subList></hp:tc></hp:tr></hp:tbl>"
    body = para(t(f"남은 글 {begin}지운 앞"), t(f"지운 뒤 9건{end}다시 남은 글"))
    body += para(t(f"첫 문단{begin}지움")) + para(t("지운 문단") + grid) + para(t(f"끝{end}마지막"))
    assert texts(hx(body).doc) == ["남은 글 다시 남은 글", "첫 문단", "마지막"]


def test_hwpx_deletion_without_an_end_stops_at_the_paragraph():
    body = para(t('앞<hp:deleteBegin TcId="1"/>지움')) + para(t("다음 문단은 남는다"))
    assert texts(hx(body).doc) == ["앞", "다음 문단은 남는다"]


PIC = (
    '<hp:pic><hp:sz width="9000" height="5000"/><hp:pos treatAsChar="1"/>{}'
    '<hc:img binaryItemIDRef="i1"/></hp:pic>'
)


def test_hwpx_group_keeps_every_part():
    box = f"<hp:rect><hp:drawText><hp:subList>{para(t('도형 안 12건'))}</hp:subList></hp:drawText>"
    group = f"<hp:container>{PIC.format('')}<hp:container>{box}</hp:rect></hp:container>"
    found = hx(para(t(BODY) + group + "</hp:container>"), media=picture()).doc
    assert [b.kind for b in found.blocks] == ["paragraph", "paragraph", "figure"]
    assert texts(found) == [BODY, "도형 안 12건"]


def test_hwpx_small_things_with_text():
    body = para(
        t("값 ") + "<hp:edit><hp:text>33</hp:text></hp:edit>" + t(", ")
        + "<hp:dutmal><hp:mainText>본디 글</hp:mainText><hp:subText>위</hp:subText></hp:dutmal>"
        + '<hp:compose composeText="7"/>'
    ) + para(t(BODY) + '<hp:video><hp:sz width="9000" height="5000"/></hp:video>')  # fmt: skip
    found = hx(body).doc
    assert texts(found) == ["값 33, 본디 글7", BODY]
    assert [x.reason for x in found.lost] == ["embedded_object"]


def test_hwpx_picture_is_shown_as_the_document_shows_it():
    size = '<hp:imgDim dimwidth="20000" dimheight="10000"/>'
    cut = size + '<hp:imgClip left="10000" top="0" right="20000" bottom="10000"/>'
    found = hx(para(t(BODY) + PIC.format(cut)), media=picture())
    assert next(iter(found.images.values())).width == 100 and not red(found, 0.1, 0.1)
    turned = hx(para(t(BODY) + PIC.format('<hp:rotationInfo angle="90"/>')), media=picture())
    assert next(iter(turned.images.values())).height == 200 and red(turned, 0.9, 0.1)


def laid(text: str, *lines: tuple[int, int, int], first: str = "", props: str = "") -> str:
    segs = "".join(
        f'<hp:lineseg textpos="{a}" vertpos="{v}" vertsize="1100" horzsize="{w}"/>'
        for a, v, w in lines
    )
    return para(t(text), tail=f"<hp:linesegarray>{segs}</hp:linesegarray>", props=props).replace(
        "<hp:run", first + "<hp:run", 1
    )


WIDE = _han.BODY_WIDTH


def test_hwpx_line_split_around_a_picture_is_one_line():
    low = _han.BODY_HEIGHT
    body = laid(BODY, (0, 0, WIDE), first=hwpx._setup(1))
    body += laid(BODY * 2, (0, low - 3000, 20000), (15, low - 3000, 18000), (30, low - 1300, WIDE))
    found = hx(body + laid(BODY, (0, 0, WIDE))).doc
    assert [b.page for b in found.blocks] == [1, 1, 2] and found.page_count == 2


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('pageStartsOn="BOTH"', 'pageStartsOn="ODD"'),  # 빈 쪽이 끼어 셀 수 없다
        ('landscape="WIDELY"', 'landscape="NARROWLY"'),  # 눕힌 종이 — 본문 높이가 다르다
    ],
)
def test_hwpx_paper_that_changes_the_count(old, new):
    """세운 A4 로 알고 세면 앞쪽이 차지 않았는데 넘어간 것이 된다."""
    turned = new.startswith("land")
    size = f'width="{_han.WIDE}" height="{_han.HIGH}"'
    setup = hwpx._setup(1).replace(old, new)
    assert size in setup and new in setup
    low = _han.WIDE - (_han.HIGH - _han.BODY_HEIGHT) if turned else _han.BODY_HEIGHT
    body = laid(BODY, (0, 0, WIDE), first=setup) + laid(BODY, (0, low - 1200, WIDE))
    found = hx(body + laid(BODY, (0, 0, WIDE))).doc
    assert [b.page for b in found.blocks] == ([1, 1, 2] if turned else [None] * 3)


def test_hwpx_later_section_that_starts_on_an_odd_page():
    odd = hwpx._setup(1).replace('pageStartsOn="BOTH"', 'pageStartsOn="ODD"')
    full = laid(BODY, (0, 0, WIDE), first=hwpx._setup(1))
    full += laid(BODY, (0, _han.BODY_HEIGHT - 1200, WIDE))
    assert [b.page for b in hx(full + laid(BODY, (0, 0, WIDE))).doc.blocks] == [1, 1, 2]
    found = hx(full + laid(BODY, (0, 0, WIDE), first=odd)).doc
    assert [b.page for b in found.blocks] == [1, 1, None]


def test_page_turned_before_the_page_was_full():
    body = laid(BODY, (0, 0, WIDE), first=hwpx._setup(1)) + laid(BODY, (0, 9000, WIDE))
    assert {b.page for b in hx(body + laid(BODY, (0, 0, WIDE))).doc.blocks[2:]} == {None}


def test_object_taller_than_the_page_ends_the_count():
    tall = f'<hp:pic><hp:sz width="9000" height="{_han.BODY_HEIGHT + 10}"/>'
    tall += '<hp:pos treatAsChar="1"/><hc:img binaryItemIDRef="i1"/></hp:pic>'
    body = laid(BODY, (0, 0, WIDE), first=hwpx._setup(1))
    body += laid(BODY, (0, 2000, WIDE)).replace("</hp:t>", f"</hp:t>{tall}", 1)
    found = hx(body + laid(BODY, (0, 4000, WIDE)), media=picture()).doc
    assert [b.page for b in found.blocks] == [1, None, None, None]


def test_hwpx_impossible_spans_do_not_make_a_giant_table():
    cell = "<hp:tc><hp:subList>{}</hp:subList><hp:cellAddr colAddr='0' rowAddr='0'/>"
    cell += "<hp:cellSpan colSpan='1' rowSpan='{}'/></hp:tc>"
    grid = cell.format(para(t("칸1")), 999_999_999) + cell.format(para(t("칸2")), 1)
    found = hx(para(t(BODY) + f"<hp:tbl><hp:tr>{grid}</hp:tr></hp:tbl>")).doc
    made = next(b.table for b in found.blocks if b.table)
    assert made.rows <= 2 and sorted(x.text for x in made.cells) == ["칸1", "칸2"]
    assert told(found) == {"table_shape": 1}


def test_archive_with_two_parts_of_one_name():
    out = io.BytesIO(hwpx.write(samples.small()))
    with pytest.warns(UserWarning), zipfile.ZipFile(out, "a") as zf:
        zf.writestr("Contents/section0.xml", "<a/>")
    assert why("hwpx", out.getvalue()) == "unsafe"


# ── HWP ────────────────────────────────────────────────────
def pieces(text: str, *spans: tuple[int, int]) -> bytes:
    made = hwp._para(0, hwp._utf(text))
    old = hwp.record("chars", 1, struct.pack("<II", 0, 0))
    assert old in made
    new = b"".join(struct.pack("<II", *s) for s in spans)
    return made.replace(old, hwp.record("chars", 1, new))


def look(flags: int) -> bytes:
    return hwp.record("char", 1, b"\0" * 42 + struct.pack("<iI", 1100, flags))


def test_hwp_scripts():
    n = len(hwp._LOOKS)
    found = old_hangul(
        pieces("농도 106 개, CO2 값", (0, 0), (5, n), (6, 0), (12, n + 1), (13, 0)),
        info=look(1 << 15) + look(1 << 16),
    )
    assert texts(found) == ["농도 10⁶ 개, CO₂ 값"]


def test_hwp_hyphen_character():
    text = hwp._utf("표 3") + struct.pack("<H", 24) + hwp._utf("1, ") + struct.pack("<H", 24)
    assert texts(old_hangul(hwp._para(0, text + hwp._utf("5.2")))) == ["표 3-1, -5.2"]


def test_hwp_numbering_that_starts_later():
    heads = ["제 ^1 장", "", "", "", "", "", ""]
    numbering = b"".join(b"\0" * 12 + hwp._word(x) for x in heads) + struct.pack("<H", 0)
    numbering += struct.pack("<7I", 4, *[1] * 6)
    shape = struct.pack("<I", 1 << 23).ljust(54, b"\0")
    info = hwp.record("numbering", 1, numbering) + hwp.record("shape", 1, shape)
    found = old_hangul(hwp._para(0, hwp._utf("현황"), shape=4), info=info)
    assert texts(found) == ["제 4 장 현황"]


@pytest.mark.parametrize("damage", ["length", "cut", "deflate"])
def test_hwp_damaged_body_is_told(damage):
    one, two = (hwp._para(0, hwp._utf(x)) for x in ("첫 문단 글 하나", "둘째 문단 12건"))
    if damage == "length":  # 레코드 하나의 길이가 남은 것보다 길다
        data = hwp.write(EMPTY, body=one + struct.pack("<I", 66 | 0xFFE << 20) + two)
    elif damage == "cut":
        data = hwp.write(EMPTY, body=(one + two)[: len(one) + 30])
    else:
        data = _short_stream(one + two)
    found = read("hwp", data).doc
    assert texts(found)[0] == "첫 문단 글 하나" and "damaged_part" in told(found)


def _short_stream(body: bytes) -> bytes:
    """압축이 끝나기 전에 끊긴 본문."""
    import zlib

    class Cut:
        DEFLATED = zlib.DEFLATED

        @staticmethod
        def compressobj(*_):
            made = zlib.compressobj(0, zlib.DEFLATED, -15)

            class One:
                compress = staticmethod(made.compress)

                @staticmethod
                def flush():
                    return made.flush(zlib.Z_SYNC_FLUSH)

            return One()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(hwp, "zlib", Cut)
        return hwp.write(EMPTY, body=body)


def test_hwp_tracked_changes_are_told():
    hwp_tags = {**hwp.TAGS, "track": 96}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(hwp, "TAGS", hwp_tags)
        info = hwp.record("track", 1, b"\0" * 8)
    assert told(old_hangul(hwp._para(0, hwp._utf(BODY)), info=info)) == {"tracked_changes": 1}


def test_hwp_group_keeps_every_part():
    head = hwp.record("ctrl", 1, hwp._object("gso ", 20000, 9000))
    inside = hwp.record("list", 4, struct.pack("<HHI", 1, 0, 0)) + hwp._para(
        4, hwp._utf("상자 안 12건")
    )
    parts = hwp.record("component", 2, hwp._ctrl("$con") * 2 + b"\0" * 40)
    parts += hwp.record("component", 3, hwp._ctrl("$pic") * 2 + b"\0" * 40)
    cut = b"\0" * 44 + struct.pack("<ii", 500, 0) + b"\0" * 19  # 왼쪽을 잘라 넣은 그림
    parts += hwp.record("picture", 4, cut + struct.pack("<H", 1) + b"\0" * 8)
    parts += hwp.record("component", 3, hwp._ctrl("$rec") * 2 + b"\0" * 40) + inside
    found = old_hangul(
        hwp._para(0, hwp._inline(11, "gso "), controls=head + parts),
        hwp._para(0, hwp._utf(BODY)),
    )
    assert texts(found) == ["상자 안 12건", BODY]
    assert len(found.lost) == 1  # 그림 파일이 없다 — 있던 자리는 남는다
    assert told(found) == {"cropped_picture": 1}


@pytest.mark.parametrize(("wide", "more"), [(20000, "loose_shapes"), (1200, "small_pictures")])
def test_hwp_things_left_out_are_told(wide, more):
    """묶음 안의 글 없는 도형과, 글 사이의 작은 그림."""
    parts = hwp.record("ctrl", 1, hwp._object("gso ", wide, wide))
    parts += hwp.record("component", 2, hwp._ctrl("$con") * 2 + b"\0" * 40)
    parts += hwp.record("component", 3, hwp._ctrl("$pic") * 2 + b"\0" * 40)
    parts += hwp.record("picture", 4, b"\0" * 71 + struct.pack("<H", 1) + b"\0" * 8)
    parts += hwp.record("component", 3, hwp._ctrl("$rec") * 2 + b"\0" * 40)
    text = hwp._utf("값은 12") + hwp._inline(11, "gso ") + hwp._utf("34 이다")
    found = old_hangul(hwp._para(0, text, controls=parts), hwp._para(0, hwp._utf(BODY)))
    assert texts(found) == ["값은 12 34 이다", BODY] and told(found)[more] == 1


@pytest.mark.parametrize("turned", [False, True])
def test_hwp_landscape_paper(turned):
    text, controls = hwp._setup(1, 1)
    if turned:
        page = struct.pack("<II", _han.WIDE, _han.HIGH)
        at = controls.index(page) + 36
        controls = controls[:at] + struct.pack("<I", 1) + controls[at + 4 :]
    low = _han.WIDE - (_han.HIGH - _han.BODY_HEIGHT)
    first = hwp._para(0, text + hwp._utf(BODY), controls=controls, lines=[(0, 0, 1100)])
    more = [hwp._para(0, hwp._utf(BODY), lines=[(0, top, 1100)]) for top in (low - 1200, 0)]
    found = read("hwp", hwp.write(EMPTY, body=first + b"".join(more), pages_off=1)).doc
    # 세운 종이라면 앞쪽이 차지 않았는데 넘어간 것이다
    assert [b.page for b in found.blocks] == ([1, 1, 2] if turned else [None] * 3)


# ── 그림 ───────────────────────────────────────────────────
def test_photo_cut_short_is_damaged():
    noise = Image.effect_noise((600, 400), 90).convert("RGB")
    out = io.BytesIO()
    noise.save(out, "JPEG")
    found = hx(para(t(BODY) + PIC.format("")), media=out.getvalue()[: out.tell() // 2])
    assert [x.reason for x in found.doc.lost] == ["damaged"] and not found.images
