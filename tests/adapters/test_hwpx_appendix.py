"""제안서 HWPX 끝에 별첨 표 붙이기 (ADR 0116) — 생성 모드·양식 채움 모드(시험용 양식).

HWPX 를 실제로 만들고 XML 을 열어 본다: 표의 행·열·병합·열 폭 합(= 본문 폭)·칸 크기·테두리 모양·
머리 행 되풀이·정렬·새 쪽·단락/글자 모양, 붙이기 전후 본문 불변, zip 항목, 보안 F, 다시 읽기.
따로 만든 읽기(python-hwpx)로도 같은 표가 읽히는지 본다. 별첨의 내용은 지어낸 것이다.

한/글로 직접 열어 본 것이 아니다(서버에 한/글 없음) — 구조와 숫자만 본다.
"""

from __future__ import annotations

import io
import os
import re
import zipfile
from pathlib import Path

import pytest
from defusedxml import ElementTree as ET

from rra.adapters.rendering import hwpx_appendix as mod
from rra.adapters.rendering.hwpx import verify_hwpx
from rra.adapters.rendering.hwpx_appendix import AppendixRejected, HwpxAppendix
from rra.adapters.rendering.hwpx_format import Header, inspect_hwpx, is_photo_table_id
from rra.adapters.sources.alio.extract.hwpx import section_lines
from rra.application.ports import AppendixRendererPort
from rra.application.ports.renderer import RenderRejected
from rra.config_loader import forms_config
from rra.domain.models import ProposalRequest
from rra.domain.models.appendix import Appendix, Column, Heading, Note, Table
from rra.domain.rules import appendix as rules
from rra.domain.rules import proposal_values
from rra.settings import Settings
from tests.adapters.test_hwpx_figures import figure
from tests.adapters.test_hwpx_photos import CONF, files, group, make_draft, renderer
from tests.tools.make_pattern_photo import pattern_bytes

ROOT = Path(__file__).parents[2]
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
NS = {"hp": HP}
MODES = ("generate", "template")
KEEP_DIR = os.environ.get("RRA_APPENDIX_HWPX_OUT")  # 만든 파일을 남길 곳 (확인용, 없으면 안 남김)
pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


# ── 시험 자료 (지어낸 것) ──────────────────────────────────
def summary_table() -> Table:
    return Table(
        caption="(단위 : 천원)",
        columns=[
            Column(title="구분", width_mm=28),
            Column(title="세부", weight=2),
            Column(title="금액", align="right"),
            Column(title="비고", align="center"),
        ],
        rows=[
            ["묶음 가", "첫째", "1,200", "미지급"],
            ["", "둘째", "300", ""],
            ["묶음 나", "셋째\n(두 줄)", "", ""],
            ["합계", "", "1,500", ""],
        ],
        merges=[(1, 0, 2, 0), (4, 0, 4, 1)],
    )


def two_row_header() -> Table:
    return Table(
        columns=[
            Column(title="구분"),
            Column(title="금액"),
            Column(title=""),
            Column(title="비고"),
        ],
        header_rows=2,
        rows=[["", "올해", "내년", ""], ["묶음", "10", "20", "x"]],
        merges=[(0, 0, 1, 0), (0, 1, 0, 2), (0, 3, 1, 3)],
    )


def sample(title: str = "시험 산출내역(안)") -> Appendix:
    return Appendix(
        title=title,
        blocks=[
            Heading(text="가. 총괄표"),
            summary_table(),
            Note(text="※ 금액은 지어낸 값입니다."),
            Heading(text="(1) 두 줄 머리", level=2),
            two_row_header(),
        ],
    )


def base(mode: str, **kw) -> bytes:
    return renderer(mode, **kw).render(make_draft(), confirmation=CONF)


def with_figures_and_photos(mode: str) -> bytes:
    """그림 별첨("별첨 그림")과 사진 별첨("별첨 사진")이 이미 붙은 제안서."""
    jpg = pattern_bytes("checker", 800, 450)
    data, _figs, _photos = renderer(mode, figure_placement="appendix").render_with_figures(
        make_draft(),
        confirmation=CONF,
        figures=[
            (figure(fid="f:method:1", section="method", caption="시험 그림"), jpg, "image/jpeg")
        ],
        photos=[files(group("side", 2))],
    )
    return data


def read(data: bytes) -> tuple[str, str, list[str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return (
            zf.read("Contents/section0.xml").decode("utf-8"),
            zf.read("Contents/header.xml").decode("utf-8"),
            zf.namelist(),
        )


def fragment(before: bytes, after: bytes) -> str:
    """붙은 조각 — 앞부분이 글자 하나까지 같은지도 여기서 본다."""
    old, new = read(before)[0], read(after)[0]
    cut = old.rindex("</hs:sec>")
    assert new.startswith(old[:cut]) and new.endswith("</hs:sec>")
    return new[cut : -len("</hs:sec>")]


def tables(frag: str):
    root = ET.fromstring(f'<r xmlns:hp="{HP}">{frag}</r>')
    return root, root.findall(".//hp:tbl", NS)


def cells(tbl) -> dict[tuple[int, int], dict]:
    out = {}
    for tc in tbl.iter(f"{{{HP}}}tc"):
        addr, span = tc.find("hp:cellAddr", NS), tc.find("hp:cellSpan", NS)
        size = tc.find("hp:cellSz", NS)
        paras = tc.findall("hp:subList/hp:p", NS)
        out[(int(addr.get("rowAddr")), int(addr.get("colAddr")))] = {
            "span": (int(span.get("rowSpan")), int(span.get("colSpan"))),
            "width": int(size.get("width")),
            "height": int(size.get("height")),
            "header": tc.get("header"),
            "border": tc.get("borderFillIDRef"),
            "lines": ["".join(t.text or "" for t in p.iter(f"{{{HP}}}t")) for p in paras],
            "para": [p.get("paraPrIDRef") for p in paras],
            "char": [r.get("charPrIDRef") for p in paras for r in p.findall("hp:run", NS)],
        }
    return out


def assert_flowing(tbl) -> None:
    """흐르는 표 — 글자처럼 취급한 표는 한/글이 쪽에서 나누지 않아 `pageBreak`·`repeatHeader` 가
    듣지 않는다. 자리를 차지하고(글이 옆·위로 오지 않음) 문단에 붙고 서로 겹치지 않는다."""
    pos = tbl.find("hp:pos", NS)
    assert pos.get("treatAsChar") == "0"
    assert (tbl.get("pageBreak"), tbl.get("repeatHeader")) == ("CELL", "1")
    assert tbl.get("textWrap") == "TOP_AND_BOTTOM"
    assert (pos.get("vertRelTo"), pos.get("horzRelTo")) == ("PARA", "PARA")
    assert (pos.get("vertAlign"), pos.get("horzAlign")) == ("TOP", "LEFT")
    assert (pos.get("vertOffset"), pos.get("horzOffset")) == ("0", "0")
    assert (pos.get("flowWithText"), pos.get("allowOverlap")) == ("1", "0")
    assert (pos.get("holdAnchorAndSO"), pos.get("affectLSpacing")) == ("0", "0")


def keep(name: str, data: bytes) -> None:
    if KEEP_DIR:
        Path(KEEP_DIR).mkdir(parents=True, exist_ok=True)
        (Path(KEEP_DIR) / name).write_bytes(data)


@pytest.fixture(scope="module")
def spec():
    return forms_config(Settings(_env_file=None, config_dir=ROOT / "config"))["bylaw_annex02"]


# ── 틀 ───────────────────────────────────────────────────
def test_adapter_is_the_port_and_empty_input_returns_the_same_bytes():
    adapter = HwpxAppendix()
    assert isinstance(adapter, AppendixRendererPort)
    data = base("generate")
    assert adapter.attach(data, []) is data  # 붙일 것이 없으면 받은 바이트 그대로
    assert adapter.attach(b"not a zip", []) == b"not a zip"


@pytest.mark.parametrize("mode", MODES)
def test_appendix_starts_on_a_new_page_at_the_very_end(mode):
    data = base(mode)
    out = HwpxAppendix().attach(data, [sample()])
    keep(f"appendix_{mode}.hwpx", out)
    verify_hwpx(out)
    frag = fragment(data, out)
    root, _tbls = tables(frag)
    top = [p for p in root.findall("hp:p", NS)]
    first = top[0]
    assert first.get("pageBreak") == "1" and "".join(first.itertext()) == "별첨  시험 산출내역(안)"
    assert [p.get("pageBreak") for p in top].count("1") == 1  # 새 쪽은 별첨 제목에서만
    texts = ["".join(p.itertext()) for p in top if not p.findall(".//hp:tbl", NS)]
    texts = [t for t in texts if t]
    assert texts == [
        "별첨  시험 산출내역(안)",
        "가. 총괄표",
        "(단위 : 천원)",
        "※ 금액은 지어낸 값입니다.",
        "(1) 두 줄 머리",
    ]
    # 본문의 마지막 단락 뒤에 온다 — 별첨 뒤에는 아무것도 없다
    section = read(out)[0]
    assert section.endswith(frag + "</hs:sec>")


@pytest.mark.parametrize("mode", MODES)
def test_table_structure_rows_columns_merges_widths_and_borders(mode):
    data = base(mode)
    out = HwpxAppendix().attach(data, [sample()])
    frag = fragment(data, out)
    section, header_xml, _names = read(out)
    header = Header(header_xml)
    _root, (tbl, second) = tables(frag)
    body = mod.body_width([section])
    page = re.search(r'<hp:pagePr\b[^>]*\bwidth="(\d+)"', section)
    margin = re.search(r'<hp:margin\b[^>]*\bleft="(\d+)" right="(\d+)"', section)
    assert body == int(page.group(1)) - int(margin.group(1)) - int(margin.group(2))

    # 표 속성 — 칸 단위 쪽 나눔, 머리 행 되풀이, 흐르는 표, 바깥 여백 0
    assert (tbl.get("rowCnt"), tbl.get("colCnt")) == ("5", "4")
    assert (tbl.get("pageBreak"), tbl.get("repeatHeader")) == ("CELL", "1")
    assert_flowing(tbl)
    assert_flowing(second)
    assert {tbl.find("hp:outMargin", NS).get(k) for k in ("left", "right", "top", "bottom")} == {
        "0"
    }
    assert int(tbl.get("id")) == mod.APPENDIX_TABLE_ID_BASE + 1
    assert int(second.get("id")) == mod.APPENDIX_TABLE_ID_BASE + 2
    assert not is_photo_table_id(tbl.get("id"))  # 사진 표로 잘못 읽히지 않는다
    assert mod.is_appendix_table_id(tbl.get("id")) and not mod.is_appendix_table_id("x")
    assert not mod.is_appendix_table_id(mod.APPENDIX_TABLE_ID_BASE)
    assert int(second.get("zOrder")) == int(tbl.get("zOrder")) + 1
    assert int(tbl.get("zOrder")) > max(
        (int(z) for z in re.findall(r'zOrder="(\d+)"', read(data)[0])), default=0
    )

    grid = cells(tbl)
    # 병합: 덮인 칸은 없고, 왼쪽 위 칸이 줄·칸 수와 합친 크기를 갖는다
    assert sorted(grid) == sorted(
        (r, c) for r in range(5) for c in range(4) if (r, c) not in {(2, 0), (4, 1)}
    )
    assert grid[(1, 0)]["span"] == (2, 1) and grid[(4, 0)]["span"] == (1, 2)
    widths = [grid[(0, c)]["width"] for c in range(4)]
    assert sum(widths) == body == int(tbl.find("hp:sz", NS).get("width"))  # 본문 폭에 꼭 맞는다
    assert widths[0] == round(28 * rules.HWPUNIT_PER_MM)  # 고정 폭(mm)
    assert widths[1] > widths[2] and abs(widths[2] - widths[3]) <= 3  # 비율 2 : 1 : 1
    assert grid[(4, 0)]["width"] == widths[0] + widths[1]
    assert all(
        grid[(r, c)]["width"] == widths[c] for (r, c) in grid if grid[(r, c)]["span"][1] == 1
    )
    heights = [grid[(r, 3)]["height"] for r in range(5)]
    assert grid[(1, 0)]["height"] == heights[1] + heights[2]
    assert int(tbl.find("hp:sz", NS).get("height")) == sum(heights)
    assert heights[3] > heights[1]  # 두 줄 칸이 있는 행이 더 높다
    for (r, _c), cell in grid.items():
        assert all(cell["height"] > 0 for _ in [0]) and (cell["header"] == "1") == (r == 0)

    # 테두리: 모든 칸 네 변 실선, 머리 행만 옅은 음영
    fills = {
        m.group(1): m.group(0)
        for m in re.finditer(
            r'<hh:borderFill id="(\d+)"[^>]*>.*?</hh:borderFill>', header_xml, re.S
        )
    }
    plain, shaded = grid[(1, 1)]["border"], grid[(0, 0)]["border"]
    assert plain != shaded and tbl.get("borderFillIDRef") == plain
    for bf in (plain, shaded):
        for side in ("left", "right", "top", "bottom"):
            assert f'<hh:{side}Border type="SOLID" width="0.12 mm" color="#000000"/>' in fills[bf]
    assert "fillBrush" not in fills[plain] and f'faceColor="{mod.HEAD_FILL}"' in fills[shaded]
    assert {c["border"] for (r, _), c in grid.items() if r > 0} == {plain}
    assert {c["border"] for (r, _), c in grid.items() if r == 0} == {shaded}
    count = int(re.search(r'<hh:borderFills itemCnt="(\d+)"', header_xml).group(1))
    assert count == len(fills)

    # 정렬: 머리 행 가운데, 본문은 열의 정렬 (숫자 열 오른쪽)
    assert {header.shape(p).align for p in grid[(0, 2)]["para"]} == {"CENTER"}
    assert header.shape(grid[(1, 1)]["para"][0]).align == "LEFT"
    assert header.shape(grid[(1, 2)]["para"][0]).align == "RIGHT"
    assert header.shape(grid[(1, 3)]["para"][0]).align == "CENTER"
    # 글: 줄바꿈은 칸 안의 단락으로
    assert grid[(3, 1)]["lines"] == ["셋째", "(두 줄)"] and grid[(1, 2)]["lines"] == ["1,200"]
    assert grid[(2, 3)]["lines"] == [""]  # 빈칸은 빈 단락 하나
    assert {header.height(c) for cell in grid.values() for c in cell["char"]} == {1000}  # 표 10pt

    # 두 줄 머리: 둘째 줄도 머리 칸(음영·되풀이), 머리 안에서만 병합
    g2 = cells(second)
    assert {rc for rc, c in g2.items() if c["header"] == "1"} == {
        (0, 0),
        (0, 1),
        (0, 3),
        (1, 1),
        (1, 2),
    }
    assert g2[(0, 0)]["span"] == (2, 1) and g2[(0, 1)]["span"] == (1, 2)
    assert g2[(1, 1)]["border"] == shaded and g2[(2, 0)]["border"] == plain


@pytest.mark.parametrize("mode", MODES)
def test_an_independent_reader_sees_the_same_tables(mode):
    """python-hwpx(따로 만든 읽기)로 다시 열어도 같은 격자·병합·글이 나오고 문서 검사를 지난다."""
    from hwpx.document import HwpxDocument

    out = HwpxAppendix().attach(base(mode), [sample()])
    doc = HwpxDocument.open(out)
    found = [t for p in doc.paragraphs for t in p.tables][-2:]
    first, second = found
    assert (first.row_count, first.column_count) == (5, 4)
    spans = {e.anchor: e.span for e in first.iter_grid()}
    assert spans[(1, 0)] == (2, 1) and spans[(4, 0)] == (1, 2) and spans[(0, 0)] == (1, 1)
    assert first.cell(1, 2).text == "1,200" and first.cell(4, 0).text == "합계"
    assert (second.row_count, second.column_count) == (3, 4)
    assert {e.anchor: e.span for e in second.iter_grid()}[(0, 1)] == (1, 2)
    validate = getattr(doc, "validate", None)
    if validate is not None:
        assert not list(getattr(validate(), "issues", ()))


@pytest.mark.parametrize("mode", MODES)
def test_shapes_are_explicit_and_do_not_inherit_the_previous_paragraph(mode):
    data = base(mode)
    out = HwpxAppendix().attach(data, [sample()])
    frag = fragment(data, out)
    header_xml = read(out)[1]
    header = Header(header_xml)
    root, _ = tables(frag)
    top = root.findall("hp:p", NS)

    def shape_of(text: str):
        p = next(p for p in top if "".join(p.itertext()) == text and not p.findall(".//hp:tbl", NS))
        run = p.find("hp:run", NS)
        return p.get("paraPrIDRef"), run.get("charPrIDRef"), p.get("styleIDRef")

    title = shape_of("별첨  시험 산출내역(안)")
    h1, h2 = shape_of("가. 총괄표"), shape_of("(1) 두 줄 머리")
    note, caption = shape_of("※ 금액은 지어낸 값입니다."), shape_of("(단위 : 천원)")
    assert {s[2] for s in (title, h1, h2, note, caption)} == {"0"}  # 바탕글 — 모양은 따로 명시
    assert (header.shape(title[0]).align, header.height(title[1]), header.bold(title[1])) == (
        "CENTER",
        1200,
        True,
    )
    assert (header.shape(h1[0]).align, header.height(h1[1]), header.bold(h1[1])) == (
        "LEFT",
        1100,
        True,
    )
    assert (header.height(h2[1]), header.bold(h2[1])) == (1000, True)
    assert (header.height(note[1]), header.bold(note[1])) == (900, False)
    assert header.shape(caption[0]).align == "RIGHT"
    ids = set(re.findall(r'paraPrIDRef="(\d+)"', frag))
    for pid in ids:  # 여백·들여쓰기 0, 제목 번호·쪽 나눔 없음, 줄 간격은 퍼센트
        xml = header.paras[pid]
        assert set(re.findall(r'<hc:(?:intent|left|right|prev|next) value="(-?\d+)"', xml)) == {"0"}
        assert '<hh:heading type="NONE" idRef="0" level="0"/>' in xml
        assert 'pageBreakBefore="0"' in xml and 'keepLines="0"' in xml
        assert set(re.findall(r'<hh:lineSpacing type="([A-Z_]+)"', xml)) == {"PERCENT"}
    keep_next = {pid for pid in ids if 'keepWithNext="1"' in header.paras[pid]}
    assert {title[0], h1[0], caption[0]} <= keep_next and note[0] not in keep_next
    for cid in set(re.findall(r'charPrIDRef="(\d+)"', frag)):  # 검정·꾸밈 없음
        xml = header.chars[cid]
        assert 'textColor="#000000"' in xml and "<hh:italic/>" not in xml
        assert '<hh:underline type="NONE"' in xml and '<hh:strikeout shape="NONE"' in xml
    # header 는 더하기만: 있던 모양은 그대로, 개수는 맞게 늘었다
    old_header = read(data)[1]
    for m in re.finditer(r"<hh:(paraPr|charPr|borderFill) id=\"\d+\".*?</hh:\1>", old_header, re.S):
        assert m.group(0) in header_xml
    for name, tag in (("paraProperties", "paraPr"), ("charProperties", "charPr")):
        count = int(re.search(rf'<hh:{name} itemCnt="(\d+)"', header_xml).group(1))
        assert count == len(re.findall(rf"<hh:{tag} ", header_xml))


def test_previous_paragraph_shape_is_not_inherited_even_when_it_is_a_big_centered_one():
    """본문 마지막 단락이 가운데·큰 글자여도(양식의 "…귀하" 꼴) 별첨은 그 모양을 쓰지 않는다."""
    data = base("template")
    section, header_xml, _ = read(data)
    header = Header(header_xml)
    big = header.para("0", left=0, intent=0, align="CENTER")
    big_char = header.char("0", height=1600, bold=True)
    tail = (
        f'<hp:p id="1" paraPrIDRef="{big}" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">'
        f'<hp:run charPrIDRef="{big_char}"><hp:t>시험기관장 귀하</hp:t></hp:run></hp:p>'
    )
    cut = section.rindex("</hs:sec>")
    patched = _replace(
        data,
        {
            "Contents/section0.xml": section[:cut] + tail + section[cut:],
            "Contents/header.xml": header.render(),
        },
    )
    out = HwpxAppendix().attach(patched, [sample()])
    frag = fragment(patched, out)
    assert big not in set(re.findall(r'paraPrIDRef="(\d+)"', frag))
    assert big_char not in set(re.findall(r'charPrIDRef="(\d+)"', frag))


def test_shapes_are_cleaned_even_when_every_base_shape_is_messy():
    """문서의 모든 단락·글자 모양이 여백·제목 번호·쪽 나눔·고정 줄 간격·색·기울임·밑줄을 갖고 있어도
    별첨이 쓰는 모양은 그것을 물려받지 않는다 (바탕에서 바꾸는 값을 빠짐없이 명시한다)."""
    data = base("template")
    section, header_xml, _ = read(data)

    def messy_para(m: re.Match[str]) -> str:
        xml = m.group(0)
        xml = re.sub(r'(<hc:(?:left|right|prev|next) value=")-?\d+"', r'\g<1>1750"', xml)
        xml = re.sub(r'(<hc:intent value=")-?\d+"', r'\g<1>-900"', xml)
        xml = re.sub(
            r"<hh:heading\b[^>]*/>", '<hh:heading type="OUTLINE" idRef="1" level="2"/>', xml
        )
        for name in ("widowOrphan", "keepWithNext", "keepLines", "pageBreakBefore"):
            xml = re.sub(rf'(\b{name}=")[^"]*"', r'\g<1>1"', xml)
        return re.sub(
            r'(<hh:lineSpacing type=")[A-Z_]+(" value=")\d+"', r'\g<1>FIXED\g<2>2400"', xml
        )

    def messy_char(m: re.Match[str]) -> str:
        xml = m.group(0)
        xml = re.sub(r'textColor="[^"]*"', 'textColor="#FF0000"', xml, count=1)
        xml = re.sub(r'shadeColor="[^"]*"', 'shadeColor="#FFFF00"', xml, count=1)
        xml = re.sub(r'(<hh:underline type=")[A-Z_]+"', r'\g<1>BOTTOM"', xml)
        xml = re.sub(r'(<hh:strikeout shape=")[A-Z_]+"', r'\g<1>SOLID"', xml)
        if "<hh:bold/>" not in xml:
            xml = xml.replace("<hh:underline", "<hh:italic/><hh:bold/><hh:underline", 1)
        return xml

    messy = re.sub(r'<hh:paraPr id="\d+".*?</hh:paraPr>', messy_para, header_xml, flags=re.S)
    messy = re.sub(r'<hh:charPr id="\d+".*?</hh:charPr>', messy_char, messy, flags=re.S)
    assert messy != header_xml and "<hh:italic/>" in messy and 'type="FIXED"' in messy
    patched = _replace(data, {"Contents/header.xml": messy})
    verify_hwpx(patched)
    out = HwpxAppendix().attach(patched, [sample()])
    frag = fragment(patched, out)
    header = Header(read(out)[1])
    para_ids = set(re.findall(r'paraPrIDRef="(\d+)"', frag))
    char_ids = set(re.findall(r'charPrIDRef="(\d+)"', frag))
    assert para_ids and char_ids
    for pid in para_ids:
        xml = header.paras[pid]
        assert set(re.findall(r'<hc:(?:intent|left|right|prev|next) value="(-?\d+)"', xml)) == {"0"}
        assert '<hh:heading type="NONE" idRef="0" level="0"/>' in xml
        assert 'pageBreakBefore="0"' in xml and 'keepLines="0"' in xml and 'widowOrphan="0"' in xml
        assert set(re.findall(r'<hh:lineSpacing type="([A-Z_]+)" value="(\d+)"', xml)) <= {
            ("PERCENT", "160"),
            ("PERCENT", "130"),
            ("PERCENT", "100"),
        }
    for cid in char_ids:
        xml = header.chars[cid]
        assert 'textColor="#000000"' in xml and 'shadeColor="none"' in xml
        assert "<hh:italic/>" not in xml
        assert '<hh:underline type="NONE"' in xml and '<hh:strikeout shape="NONE"' in xml
    sizes = {(header.height(c), header.bold(c)) for c in char_ids}
    assert sizes == {(1200, True), (1100, True), (1000, True), (1000, False), (900, False)}
    # 있던(지저분한) 모양은 건드리지 않았다
    for m in re.finditer(r'<hh:(paraPr|charPr) id="\d+".*?</hh:\1>', messy, re.S):
        assert m.group(0) in read(out)[1]


def _replace(data: bytes, new: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            body = new[info.filename].encode("utf-8") if info.filename in new else zin.read(info)
            fresh = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            fresh.compress_type = info.compress_type
            zout.writestr(fresh, body)
    return buf.getvalue()


# ── 본문 불변 ─────────────────────────────────────────────
@pytest.mark.parametrize("mode", MODES)
def test_everything_before_the_appendix_is_byte_identical(mode):
    data = base(mode)
    out = HwpxAppendix().attach(data, [sample()])
    with zipfile.ZipFile(io.BytesIO(data)) as a, zipfile.ZipFile(io.BytesIO(out)) as b:
        assert a.namelist() == b.namelist()  # 항목 목록·순서 그대로
        assert [i.compress_type for i in a.infolist()] == [i.compress_type for i in b.infolist()]
        assert b.infolist()[0].filename == "mimetype" and b.infolist()[0].compress_type == 0
        for name in a.namelist():
            if name not in ("Contents/section0.xml", "Contents/header.xml"):
                assert a.read(name) == b.read(name), name
    fragment(data, out)  # 섹션은 끝 태그 앞까지 글자 하나까지 같다
    # 서식 점검이 보는 본문 단락의 단계·모양도 그대로다 (별첨이 본문 판정을 바꾸지 않는다)
    before, after = inspect_hwpx(data), inspect_hwpx(out)
    assert after[: len(before)] == before
    mod.check_only_appended(data, out)


@pytest.mark.parametrize("mode", MODES)
def test_attaches_after_figure_and_photo_appendices_and_leaves_them_alone(mode):
    data = with_figures_and_photos(mode)
    section = read(data)[0]
    assert "별첨 그림" in section and "별첨 사진" in section and "BinData" in "".join(read(data)[2])
    out = HwpxAppendix().attach(data, [sample()])
    keep(f"appendix_with_figures_{mode}.hwpx", out)
    verify_hwpx(out)
    frag = fragment(data, out)
    new = read(out)[0]
    # 머리 단락 순서: "별첨 그림" → "별첨 사진" → 이 별첨 (본문의 "(별첨 … 참조)" 줄은 따로다)
    assert (
        new.index(">별첨 그림<") < new.index(">별첨 사진<") < new.index(">별첨  시험 산출내역(안)<")
    )
    # 그림·사진은 그대로: 그림 수·사진 표·번호·BinData
    assert new.count("<hp:pic") == section.count("<hp:pic") and "<hp:pic" not in frag
    assert re.findall(r"(?:그림|사진) \d+\. [^<]*", new) == re.findall(
        r"(?:그림|사진) \d+\. [^<]*", section
    )
    with zipfile.ZipFile(io.BytesIO(data)) as a, zipfile.ZipFile(io.BytesIO(out)) as b:
        bins = [n for n in a.namelist() if n.startswith("BinData/")]
        assert bins and all(a.read(n) == b.read(n) for n in bins)
        assert a.read("Contents/content.hpf") == b.read("Contents/content.hpf")
    ids = [int(i) for i in re.findall(r'<hp:tbl id="(\d+)"', new)]
    assert sum(1 for i in ids if is_photo_table_id(i)) == 1
    assert sum(1 for i in ids if mod.is_appendix_table_id(i)) == 2


def test_render_results_do_not_change_because_an_appendix_will_follow():
    """렌더 결과(서식 점검 보고·쪽 채우기·그림 크기)는 별첨을 붙이기 전에 정해진다 — 붙여도 같다."""
    r = renderer("template")
    jpg = pattern_bytes("checker", 800, 450)
    kwargs = {
        "confirmation": CONF,
        "figures": [(figure(fid="f:method:1", section="method"), jpg, "image/jpeg")],
        "photos": [files(group("side", 2))],
    }
    data, figs, photos = r.render_with_figures(make_draft(), **kwargs)
    fmt, layout = dict(r.last_format), r.last_layout
    out = HwpxAppendix().attach(data, [sample()])
    assert (r.last_format, r.last_layout) == (fmt, layout)  # 붙이기는 렌더러를 건드리지 않는다
    again, figs2, photos2 = r.render_with_figures(make_draft(), **kwargs)
    assert [f.model_dump() for f in figs] == [f.model_dump() for f in figs2]
    assert [p.model_dump() for p in photos] == [p.model_dump() for p in photos2]
    sizes = re.findall(r'<hp:curSz width="\d+" height="\d+"', read(data)[0])
    assert sizes and re.findall(r'<hp:curSz width="\d+" height="\d+"', read(out)[0]) == sizes
    del again


# ── 여러 별첨·빈 표·긴 표 ──────────────────────────────────
@pytest.mark.parametrize("mode", MODES)
def test_several_appendices_are_numbered_and_each_starts_a_page(mode):
    data = base(mode)
    items = [sample("첫째 별첨"), Appendix(title="둘째 별첨", blocks=[Note(text="※ 표 없음")])]
    out = HwpxAppendix().attach(data, items)
    frag = fragment(data, out)
    root, tbls = tables(frag)
    titles = ["".join(p.itertext()) for p in root.findall("hp:p", NS) if p.get("pageBreak") == "1"]
    assert titles == ["별첨 1  첫째 별첨", "별첨 2  둘째 별첨"]
    assert [int(t.get("id")) - mod.APPENDIX_TABLE_ID_BASE for t in tbls] == [1, 2]
    one = HwpxAppendix().attach(data, items[:1])
    assert "별첨  첫째 별첨" in fragment(data, one)  # 하나면 번호 없이
    with pytest.raises(AppendixRejected, match="개까지"):
        HwpxAppendix(max_appendices=1).attach(data, items)
    six = [Appendix(title=f"별첨 {n}") for n in range(6)]
    with pytest.raises(AppendixRejected):
        HwpxAppendix().attach(data, six)


def test_title_only_empty_table_and_hundred_rows():
    data = base("generate")
    bare = HwpxAppendix().attach(data, [Appendix(title="제목만")])
    assert tables(fragment(data, bare))[1] == []
    empty = Table(columns=[Column(title="가"), Column(title="나")], rows=[])
    long = Table(
        columns=[Column(title="번호", width_mm=20, align="center"), Column(title="내용")],
        rows=[[str(n), f"지어낸 내용 {n}"] for n in range(1, 101)],
    )
    out = HwpxAppendix().attach(data, [Appendix(title="긴 표", blocks=[empty, long])])
    verify_hwpx(out)
    _root, (first, second) = tables(fragment(data, out))
    assert (first.get("rowCnt"), len(cells(first))) == ("1", 2)  # 빈 표 — 열 제목 행만
    assert second.get("rowCnt") == "101" and second.get("repeatHeader") == "1"
    assert_flowing(second)  # 쪽을 넘으면 칸 단위로 나뉘고 머리 행이 되풀이된다
    grid = cells(second)
    assert len(grid) == 202 and grid[(100, 1)]["lines"] == ["지어낸 내용 100"]
    assert [rc for rc, c in grid.items() if c["header"] == "1"] == [(0, 0), (0, 1)]
    rows = second.findall("hp:tr", NS)
    assert len(rows) == 101 and all(len(r.findall("hp:tc", NS)) == 2 for r in rows)


@pytest.mark.parametrize("mode", MODES)
def test_long_tables_are_not_cut_at_the_page_end(mode):
    """따로 만든 배치 어림(python-hwpx)이 "쪽 끝에서 잘릴 표" 로 꼽는 별첨 표가 없다."""
    from hwpx.document import HwpxDocument

    rows = [[str(n), f"지어낸 내용 {n}"] for n in range(1, 121)]
    long = Table(columns=[Column(title="번호"), Column(title="내용")], rows=rows)
    out = HwpxAppendix().attach(base(mode), [Appendix(title="긴 표", blocks=[long, long])])
    doc = HwpxDocument.open(out)
    fix = getattr(getattr(doc, "tables", None), "fix_page_overflow", None)
    if fix is None:
        pytest.skip("이 python-hwpx 판에는 쪽 넘침 검사가 없다")
    assert not [t for t in fix() if mod.is_appendix_table_id(t.element.get("id"))]


def test_flowing_tables_keep_their_place_between_the_paragraphs():
    """흐르는 표는 붙은 단락의 자리에 놓인다 — 표마다 글 없는 단락 하나에 혼자 붙고, 그 앞은 표 설명
    (다음 단락과 함께), 그 뒤는 빈 단락이라 이어지는 표·주석과 겹치거나 차례가 바뀌지 않는다."""
    data = base("template")
    t = Table(caption="(단위 : 천원)", columns=[Column(title="가")], rows=[["1"]])
    bare = Table(columns=[Column(title="나")], rows=[["2"]])
    blocks = [Heading(text="가. 표 셋"), t, t, bare, Note(text="※ 끝")]
    out = HwpxAppendix().attach(data, [Appendix(title="이어지는 표", blocks=blocks)])
    header = Header(read(out)[1])
    root, tbls = tables(fragment(data, out))
    for one in tbls:
        assert_flowing(one)
    top = root.findall("hp:p", NS)
    kinds = []
    for p in top:
        n = len(p.findall(".//hp:tbl", NS))
        if n:
            assert n == 1 and len(p.findall("hp:run", NS)) == 1  # 표 하나, 다른 글 없음
            assert not p.findall("hp:run/hp:t", NS)
        kinds.append("표" if n else "".join(p.itertext()))
    caption = "(단위 : 천원)"
    assert kinds == [
        "별첨  이어지는 표", "", "가. 표 셋", caption, "표", "", caption, "표", "", "표", "", "※ 끝"
    ]  # fmt: skip
    for p, kind in zip(top, kinds, strict=True):
        keeps = 'keepWithNext="1"' in header.paras[p.get("paraPrIDRef")]
        assert keeps == (kind == caption or kind.startswith(("별첨", "가.")))


def test_long_cell_text_makes_the_row_taller_and_is_never_cut():
    data = base("generate")
    text = "지어낸 긴 글 " * 60  # 420자
    t = Table(columns=[Column(title="짧음", width_mm=20), Column(title="김")], rows=[["x", text]])
    out = HwpxAppendix().attach(data, [Appendix(title="긴 글", blocks=[t])])
    grid = cells(tables(fragment(data, out))[1][0])
    assert grid[(1, 1)]["lines"] == [text.strip()]
    assert grid[(1, 1)]["height"] > 5 * grid[(0, 1)]["height"]
    assert grid[(1, 0)]["height"] == grid[(1, 1)]["height"]  # 같은 행은 같은 높이


def test_too_many_columns_for_the_page_are_refused_not_squeezed(monkeypatch):
    data = base("generate")
    monkeypatch.setattr(mod, "body_width", lambda _sections: rules.MIN_COLUMN_WIDTH * 3 - 1)
    with pytest.raises(AppendixRejected, match="열 폭"):
        HwpxAppendix().attach(data, [Appendix(title="좁은 쪽", blocks=[summary_table()])])


# ── 보안 F ───────────────────────────────────────────────
HOSTILE = "<script>&\"'> ]]> </hp:t></hp:run> &amp; &#x41; {{title}} \ue000굵게\ue001 **별표**"


@pytest.mark.parametrize("mode", MODES)
def test_hostile_text_is_escaped_and_round_trips(mode):
    data = base(mode)
    a = Appendix(
        title=f"시험 {HOSTILE}"[:80],
        blocks=[
            Heading(text=f"가. {HOSTILE}"),
            Note(text=f"※ {HOSTILE}"),
            Table(
                caption=HOSTILE,
                columns=[Column(title=HOSTILE[:60]), Column(title="값")],
                rows=[[HOSTILE, "\x00\x07제어\x1f문자\ufffe"]],
            ),
        ],
    )
    out = HwpxAppendix().attach(data, [a])
    verify_hwpx(out)
    frag = fragment(data, out)
    assert "<script>" not in frag and "\ue000" not in frag and "**" not in frag
    assert not re.search("[\x00-\x08\x0b\x0c\x0e-\x1f]", frag)
    clean = "<script>&\"'> ]]> </hp:t></hp:run> &amp; &#x41; {{title}} 굵게 별표"
    root, (tbl,) = tables(frag)
    grid = cells(tbl)
    assert grid[(1, 0)]["lines"] == [clean] and grid[(1, 1)]["lines"] == ["제어문자"]
    assert grid[(0, 0)]["lines"] == [clean[:60].strip()]
    assert len(root.findall(".//hp:tbl", NS)) == 1  # 글이 구조가 되지 않았다
    lines = [ln for ln in section_lines(read(out)[0].encode("utf-8")) if "굵게" in ln]
    assert f"가. {clean}" in lines and f"※ {clean}" in lines


def test_text_that_skipped_validation_is_cleaned_again_by_the_adapter():
    """검증을 건너뛰고 만든 값(model_construct)이 와도 정리·상한을 다시 지난다."""
    data = base("generate")
    dirty = Appendix.model_construct(
        title="건너뛴 \ue000제목\ue001",
        blocks=(Note.model_construct(kind="note", text="※ **주석**\x00"),),
    )
    frag = fragment(data, HwpxAppendix().attach(data, [dirty]))
    assert "별첨  건너뛴 제목" in frag and "※ 주석" in frag and "\ue000" not in frag
    too_long = Appendix.model_construct(title="가" * 500, blocks=())
    with pytest.raises(AppendixRejected, match="꼴"):
        HwpxAppendix().attach(data, [too_long])
    with pytest.raises(AppendixRejected, match="꼴"):
        HwpxAppendix().attach(data, [object()])  # type: ignore[list-item]
    body_title = Appendix.model_construct(
        title="시험", blocks=(Heading.model_construct(kind="heading", text="소요예산", level=1),)
    )
    with pytest.raises(AppendixRejected, match="꼴"):
        HwpxAppendix().attach(data, [body_title])


def test_the_one_text_gate_escapes_and_strips():
    assert mod._t('a<b&c>"\ue000d\ue001\x00') == 'a&lt;b&amp;c&gt;"d'
    src = Path(mod.__file__).read_text(encoding="utf-8")
    # 글이 XML 에 들어가는 자리는 `_t` 하나뿐이다 — <hp:t> 를 만드는 곳이 한 군데
    assert src.count("<hp:t>{") == 1 and "<hp:t>{_t(text)}</hp:t>" in src


def test_broken_inputs_are_refused_with_a_render_rejection():
    adapter, item = HwpxAppendix(), [sample()]
    data = base("generate")
    section, header_xml, _ = read(data)
    cases = {
        "zip 아님": b"PK\x03\x04 not really",
        "섹션 없음": _drop(data, "Contents/section0.xml"),
        "header 없음": _drop(data, "Contents/header.xml"),
        "끝 태그 없음": _replace(data, {"Contents/section0.xml": section.replace("</hs:sec>", "")}),
        "테두리 목록 없음": _replace(
            data, {"Contents/header.xml": header_xml.replace("</hh:borderFills>", "")}
        ),
    }
    for name, broken in cases.items():
        with pytest.raises(RenderRejected):
            adapter.attach(broken, item)
        assert name
    assert issubclass(AppendixRejected, RenderRejected)


def _drop(data: bytes, name: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            if info.filename != name:
                zout.writestr(info, zin.read(info))
    return buf.getvalue()


def test_check_only_appended_catches_a_changed_body_or_a_dropped_entry():
    data = base("generate")
    out = HwpxAppendix().attach(data, [sample()])
    section, header_xml, _ = read(out)
    with pytest.raises(AppendixRejected, match="본문"):
        mod.check_only_appended(
            data,
            _replace(out, {"Contents/section0.xml": section.replace("제안부서", "제안 부서", 1)}),
        )
    with pytest.raises(AppendixRejected, match="항목 목록"):
        mod.check_only_appended(data, _drop(out, "settings.xml"))
    with pytest.raises(AppendixRejected, match="무관한 항목"):
        mod.check_only_appended(data, _replace(out, {"settings.xml": "<x/>"}))
    with pytest.raises(AppendixRejected, match="기존 모양"):
        mod.check_only_appended(
            data,
            _replace(
                out,
                {"Contents/header.xml": header_xml.replace('height="1000"', 'height="1001"', 1)},
            ),
        )


def test_attach_is_deterministic():
    data = base("template")
    assert HwpxAppendix().attach(data, [sample()]) == HwpxAppendix().attach(data, [sample()])


def test_last_section_gets_the_appendix_when_there_are_several():
    data = base("generate")
    section = read(data)[0]
    second = section[: section.index(">", section.index("<hs:sec")) + 1] + (
        '<hp:p id="9" paraPrIDRef="0" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">'
        '<hp:run charPrIDRef="0"><hp:t>둘째 구역</hp:t></hp:run></hp:p></hs:sec>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            zout.writestr(info, zin.read(info))
        zout.writestr("Contents/section1.xml", second)
    two = buf.getvalue()
    out = HwpxAppendix().attach(two, [sample()])
    with zipfile.ZipFile(io.BytesIO(out)) as zf:
        assert zf.read("Contents/section0.xml").decode() == section  # 앞 구역은 그대로
        last = zf.read("Contents/section1.xml").decode()
    assert "별첨  시험 산출내역(안)" in last and last.index("둘째 구역") < last.index("별첨  ")
    # 둘째 구역에 쪽 정의가 없으면 앞 구역의 본문 폭을 쓴다
    assert f'<hp:sz width="{mod.body_width([section])}"' in last


def test_table_width_follows_the_last_section_when_widths_differ():
    """별첨은 마지막 구역에 들어간다 — 구역마다 쪽 폭이 다르면 마지막 구역의 본문 폭을 쓴다."""
    data = base("generate")
    section = read(data)[0]
    page = re.search(r'<hp:pagePr\b[^>]*\bwidth="(\d+)"', section)
    wide = int(page.group(1)) + 20_000
    last = section[: page.start(1)] + str(wide) + section[page.end(1) :]
    first_width, last_width = mod.body_width([section]), mod.body_width([last])
    assert last_width == first_width + 20_000
    assert mod.body_width([section, last]) == last_width
    assert mod.body_width([last, section]) == first_width
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            zout.writestr(info, zin.read(info))
        zout.writestr("Contents/section1.xml", last)
    out = HwpxAppendix().attach(buf.getvalue(), [sample()])
    with zipfile.ZipFile(io.BytesIO(out)) as zf:
        got = zf.read("Contents/section1.xml").decode()
    _root, tbls = tables(got[last.rindex("</hs:sec>") : -len("</hs:sec>")])
    assert len(tbls) == 2
    for tbl in tbls:
        assert int(tbl.find("hp:sz", NS).get("width")) == last_width


# ── 다시 올린 제안서 읽기 ──────────────────────────────────
def read_back(data: bytes, spec) -> proposal_values.LinesRead:
    return proposal_values.read_lines(spec, section_lines(read(data)[0].encode("utf-8")))


def filled_draft():
    draft = make_draft()
    request = ProposalRequest(
        current_state="현황",
        root_cause="원인",
        limitation="한계",
        goal="목표",
        department="시험연구처",
    )
    return draft.model_copy(update={"request": request})


@pytest.mark.parametrize("mode", MODES)
def test_reuploaded_proposal_reads_the_same_with_and_without_the_appendix(mode, spec):
    data = renderer(mode).render(filled_draft(), confirmation=CONF)
    out = HwpxAppendix().attach(data, [sample(), sample("둘째 시험 별첨")])
    before, after = read_back(data, spec), read_back(out, spec)
    assert after.values == before.values
    assert (after.not_found, after.unclear) == (before.not_found, before.unclear)
    assert "시험 산출내역" not in repr(after.values) and "미지급" not in repr(after.values)


@pytest.mark.parametrize("mode", MODES)
def test_user_text_in_cells_that_looks_like_a_body_title_does_not_reach_the_body(mode, spec):
    """칸 글(사용자가 넣을 수 있다)이 본문 항목 제목 꼴이어도, 본문에 그 항목이 이미 있으면 읽히지
    않는다(같은 제목은 처음 것만). 본문에 없는 항목 제목이면 읽힐 수 있다 — 아래 시험."""
    present = [
        "연구목적: 지어낸 목적",
        "소요예산",
        "특이사항: 지어낸 특이사항",
        "연구 방법: 지어낸 방법",
    ]
    t = Table(columns=[Column(title="산출근거")], rows=[[line] for line in present])
    data = renderer(mode).render(filled_draft(), confirmation=CONF)
    out = HwpxAppendix().attach(data, [Appendix(title="시험", blocks=[t])])
    assert read_back(out, spec).values == read_back(data, spec).values


def test_known_gap_a_body_title_missing_from_the_body_can_be_opened_by_a_cell(spec):
    """생성 모드 문서에는 "전략과제" 제목 줄이 없다 — 칸 글이 그 꼴이면 그 항목으로 읽힌다.
    (머리글·표 설명·열 제목은 모델이 막는다. 칸 글은 사용자 글이라 막지 않는다 — ADR 0116.)"""
    t = Table(columns=[Column(title="산출근거")], rows=[["전략과제: 지어낸 과제"]])
    data = renderer("generate").render(filled_draft(), confirmation=CONF)
    out = HwpxAppendix().attach(data, [Appendix(title="시험", blocks=[t])])
    assert read_back(data, spec).values.get("strategy_task") in ("", None)
    assert read_back(out, spec).values.get("strategy_task") == "지어낸 과제"


@pytest.mark.xfail(
    strict=True,
    reason="생성 모드 + 제안부서 빈칸: 마지막 줄 '제안부서:' 뒤의 첫 별첨 줄이 제안부서로 읽힌다 "
    "(그림 별첨 '별첨 그림' 도 같다 — proposal_values 를 고쳐야 한다, ADR 0116 '남은 문제')",
)
def test_known_gap_generate_mode_blank_department_takes_the_first_appendix_line(spec):
    data = renderer("generate").render(make_draft(), confirmation=CONF)  # 제안부서 없음
    out = HwpxAppendix().attach(data, [sample()])
    assert read_back(out, spec).values == read_back(data, spec).values


def test_template_mode_blank_department_is_not_affected(spec):
    data = renderer("template").render(make_draft(), confirmation=CONF)
    out = HwpxAppendix().attach(data, [sample()])
    assert read_back(out, spec).values == read_back(data, spec).values
