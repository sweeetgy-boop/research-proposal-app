"""연구보고서 한글 파일 (ADR 0138) — 차례·쪽 번호·개요·표·그림·차례 필드·표지·보안·되읽기."""

import gc
import io
import re
import time
import zipfile
import zlib
from collections import Counter
from dataclasses import replace

import pytest
from PIL import Image

from rra.adapters.parsing.source_reader import SandboxSourceReader
from rra.adapters.rendering import _report_package as package
from rra.adapters.rendering import _report_table, _report_xml
from rra.adapters.rendering.final_report_hwpx import FinalReportHwpxRenderer
from rra.application.ports.renderer import RenderRejected
from rra.domain.models.final_report import (
    Appendix,
    Chapter,
    FigureBlock,
    FinalReport,
    Front,
    Paragraph,
    Participation,
    Ref,
    Reference,
    ReportCell,
    Section,
    TableBlock,
)
from rra.domain.rules.report_layout import number
from tests.final_report_file import HC, HH, HP, File, render, report_of, toc_rows, words
from tests.final_report_sample import layout, picture, sample, sha


@pytest.fixture(scope="module")
def cfg():
    return layout()


@pytest.fixture(scope="module")
def made(cfg):
    report, images = sample(3)
    numbered = number(report, cfg)
    out = FinalReportHwpxRenderer().render(report, cfg, numbered, images)
    return report, images, numbered, out


@pytest.fixture(scope="module")
def book(made):
    return File(made[3].data)


# ── 구성과 쪽 ─────────────────────────────────────────────
def test_components_come_in_the_configured_order(cfg, book):
    titles = ["제출문", "요약문", "목차", "표목차", "그림목차", "제 1 장 서론",
              "참고문헌", "실용화 추진제안서", "연구참여 내역서", "부록 1 : 조사 양식",
              "발행인 등", "서지자료"]  # fmt: skip
    seen = [words(p) for s in book.sections for p in s.findall(f"{HP}p")
            if p.find(f".//{HP}tab") is None]  # fmt: skip
    assert [t for t in seen if t in titles] == titles


def test_order_follows_the_settings(cfg):
    parts = list(cfg.components)
    at = next(i for i, c in enumerate(parts) if c.key == "references")
    parts.insert(2, parts.pop(at))
    moved = cfg.model_copy(update={"components": tuple(parts)})
    file, _ = render(moved, report_of())
    text = "".join(words(s) for s in file.sections)
    assert text.index("참고문헌") < text.index("제출문")


def test_sections_number_pages_by_kind(cfg, book):
    shown = []
    for s in book.sections:
        num = s.find(f".//{HP}pageNum")
        start = s.find(f".//{HP}startNum").get("page")
        shown.append((num.get("pos"), num.get("formatType"), num.get("sideChar"), start))
    assert shown == [
        ("NONE", "DIGIT", "", "0"), ("NONE", "DIGIT", "", "0"),
        ("BOTTOM_CENTER", "ROMAN_SMALL", "-", "1"), ("BOTTOM_CENTER", "DIGIT", "-", "1"),
        ("NONE", "DIGIT", "", "0"),
    ]  # fmt: skip
    hidden = [s.find(f".//{HP}pageHiding") is not None for s in book.sections]
    assert hidden == [True, True, False, False, True]


def test_paper_and_margins_come_from_the_settings(cfg, book):
    for s in book.sections:
        page = s.find(f".//{HP}pagePr")
        margin = page.find(f"{HP}margin")
        mm = {k: round(int(v) * 25.4 / 7200, 1) for k, v in margin.attrib.items()}
        assert (page.get("width"), page.get("height")) == ("59528", "84189")
        assert mm == {"header": 15, "footer": 15, "gutter": 10, "left": 25, "right": 25,
                      "top": 25, "bottom": 20}  # fmt: skip


def test_every_component_chapter_and_appendix_starts_a_page(book, cfg):
    for text in (
        "요약문",
        "목차",
        "제 2 장 교육 과정 분석",
        "참고문헌",
        "연구참여 내역서",
        "서지자료",
    ):
        p = book.find(text)
        first = any(p is s.find(f"{HP}p") for s in book.sections)
        assert first or p.get("pageBreak") == "1", text
    assert book.find("1.2 장비 배치의 현황").get("pageBreak") == "0"


def test_unsupported_page_number_shape_is_rejected(cfg):
    odd = cfg.model_copy(update={"page_number": "쪽 {page}"})
    with pytest.raises(RenderRejected):
        render(odd, report_of())


# ── 제목과 본문의 모양 ────────────────────────────────────
@pytest.mark.parametrize(
    ("text", "level", "size", "bold", "align"),
    [
        ("제출문", 1, 2000, True, "CENTER"),
        ("제 1 장 서론", 1, 2000, True, "CENTER"),
        ("1.1 교육 과정의 현황", 2, 1500, True, "LEFT"),
        ("1.1.1 교육 과정 살펴본 범위", 3, 1300, True, "LEFT"),
        ("가. 교육 과정 항목", 4, 1100, False, "LEFT"),
        ("1) 교육 과정 주기", 5, 1100, False, "LEFT"),
        ("① 교육 과정 예외", 6, 1100, False, "LEFT"),
        ("부록 1 : 조사 양식", 1, 1500, True, "LEFT"),
        ("발행인 등", 0, 2000, True, "CENTER"),
        ("부록", 0, 2000, True, "CENTER"),
        ("요약문", 1, 2000, True, "CENTER"),
        ("목차", 1, 2000, True, "CENTER"),
        ("표목차", 1, 2000, True, "CENTER"),
        ("그림목차", 1, 2000, True, "CENTER"),
        ("참고문헌", 1, 2000, True, "CENTER"),
        ("실용화 추진제안서", 0, 2000, True, "CENTER"),
        ("연구참여 내역서", 0, 2000, True, "CENTER"),
        ("서지자료", 1, 2000, True, "CENTER"),
        # 제출문 12pt · 요약문의 항 15pt · 그 밖 11pt
        ("2030년 12월 31일", 0, 1200, False, "CENTER"),
        ("연구수행기관 : 예시기관", 0, 1200, False, "LEFT"),
        ("연구과제책임자 : 예시연구처 연구원 가나다", 0, 1200, False, "LEFT"),
        ("자문 : 예시대학교 사아자", 0, 1200, False, "LEFT"),
        ("1. 연구제목", 0, 1500, True, "LEFT"),
        ("5. 연구결과", 0, 1500, True, "LEFT"),
        ("가상역 점검 기록을 잇는 방법", 0, 1100, False, "LEFT"),
        ("< 표 1.1 >  교육 과정 예시", 0, 1100, False, "CENTER"),
        ("< 그림 1.1 >  교육 과정 흐름", 0, 1100, False, "CENTER"),
        ("자료 : [1, 12쪽]", 0, 1100, False, "LEFT"),
        ("1. 지어낸 자료집, 예시기관, 2028", 0, 1100, False, "LEFT"),
        ("연구원", 0, 1100, False, "CENTER"),
        ("(1) 출판물 고유번호", 0, 1100, False, "LEFT"),
    ],
)
def test_heading_shapes(book, text, level, size, bold, align):
    p = book.find(text)
    char = book.char(p)
    para = book.paras[p.get("paraPrIDRef")]
    assert book.outline(p) == level
    assert (char.get("height"), char.find(f"{HH}bold") is not None) == (str(size), bold)
    assert para.find(f"{HH}align").get("horizontal") == align
    assert book.spacing(p) == "180"
    heading = level > 0 or bold  # 제목만 다음 단락과 붙는다
    assert para.find(f"{HH}breakSetting").get("keepWithNext") == str(int(heading))
    if level:
        assert book.styles[p.get("styleIDRef")].get("engName") == f"Outline {level}"


def test_outline_numbers_are_not_printed_twice(book):
    heads = list(book.header.iter(f"{HH}paraHead"))
    assert heads and not any(h.text for h in heads)


def test_body_paragraph_font_spacing_and_bold(book, cfg):
    p = next(p for p in book.all("p") if words(p).startswith("가상역 구간의 교육 과정"))
    assert book.outline(p) == 0 and p.get("styleIDRef") == "1"
    assert (book.char(p).get("height"), book.spacing(p)) == ("1100", "180")
    heavy = [words(r) for r in p.findall(f"{HP}run")
             if book.chars[r.get("charPrIDRef")].find(f"{HH}bold") is not None]  # fmt: skip
    assert heavy == ["교육 과정"]
    fonts = [f.get("face") for f in book.header.find(f".//{HH}fontface")]
    assert fonts[0] == cfg.font and cfg.cover.title_font in fonts
    assert not any(n.lower().endswith((".ttf", ".otf")) for n in book.names)


def test_settings_change_the_file(cfg):
    other = cfg.model_copy(update={
        "font": "바탕", "line_spacing_percent": 150,
        "body": cfg.body.model_copy(update={"size_pt": 13}),
    })  # fmt: skip
    file, _ = render(other, report_of(Paragraph(id="p1", text="본문 글")))
    p = file.find("본문 글")
    assert (file.char(p).get("height"), file.spacing(p)) == ("1300", "150")
    assert file.header.find(f".//{HH}font").get("face") == "바탕"


def test_header_references_and_counts_are_consistent(book):
    for s in book.sections:
        for e in s.iter():
            assert e.get("paraPrIDRef", "0") in book.paras
            assert e.get("charPrIDRef", "0") in book.chars
            assert e.get("styleIDRef", "0") in book.styles
    fills = {b.get("id") for b in book.header.iter(f"{HH}borderFill")}
    assert {e.get("borderFillIDRef") for s in book.sections for e in s.iter()
            if e.get("borderFillIDRef")} <= fills  # fmt: skip
    for group in ("borderFills", "charProperties", "paraProperties", "styles"):
        node = book.header.find(f".//{HH}{group}")
        assert int(node.get("itemCnt")) == len(node)
    assert int(book.header.get("secCnt")) == len(book.sections)


# ── 차례 ──────────────────────────────────────────────────
def test_toc_is_a_field_with_every_line_and_links_to_headings(made, book):
    numbered = made[2]
    begins = [b for b in book.all("fieldBegin") if b.get("type") == "TABLEOFCONTENTS"]
    commands = ["".join(b.itertext()) for b in begins]
    assert [re.search(r"ContentsMake:uint:(\d+)", c)[1] for c in commands] == ["17", "2", "4"]
    assert "ContentsLevel:int:5" in commands[0]
    assert [b.get("dirty") for b in begins] == ["1", "0", "0"]
    ends = {e.get("beginIDRef") for e in book.all("fieldEnd")}
    assert {b.get("id") for b in book.all("fieldBegin")} == ends
    rows = toc_rows(book.sections[2])
    wanted = [*numbered.toc, *numbered.tables, *numbered.figures]
    assert [t for t, _ in rows] == [numbered.text(x.text) for x in wanted]
    by_id = {p.get("id"): p for p in book.all("p")}
    links = [b for b in book.all("fieldBegin") if b.get("type") == "HYPERLINK"]
    assert len(links) == len(numbered.toc)
    for link, line in zip(links, numbered.toc, strict=True):
        target = re.search(r"\?#(\d+);", "".join(link.itertext()))[1]
        assert words(by_id[target]) == line.text


def test_command_length_is_written_as_hancom_counts_it(book):
    for b in book.all("fieldBegin"):
        found = re.search(r"TableOfContents:set:(\d+):(.*)", "".join(b.itertext()))
        if found:
            assert int(found[1]) == len(found[2]) - 1


def test_toc_pages_roman_then_arabic(book):
    rows = dict(toc_rows(book.sections[2]))
    assert (rows["제출문"], rows["요약문"], rows["목차"]) == ("i", "ii", "iii")
    assert (rows["제 1 장 서론"], rows["1.1 교육 과정의 현황"]) == ("1", "1")
    assert int(rows["제 2 장 교육 과정 분석"]) > 1
    assert int(rows["표 2.1  장비 배치 예시"]) >= int(rows["제 2 장 교육 과정 분석"])
    assert rows["서지자료"] == ""
    numbers = [int(v) for v in rows.values() if v.isdigit()]
    assert max(numbers) < 60


def test_pages_that_cannot_be_estimated_stay_blank(cfg, monkeypatch):
    monkeypatch.setattr(package, "pages", lambda data: None)
    file, told = render(cfg, report_of(TableBlock(id="t1", rows=[[ReportCell(text="a")]])))
    assert {p for _, p in toc_rows(file.sections[2])} == {""}
    assert "pages_unknown" in told and "pages_estimated" not in told


# ── 표 ────────────────────────────────────────────────────
def test_table_flows_repeats_head_and_keeps_merges(book):
    tbl = next(t for t in book.all("tbl") if words(t).startswith("< 표 1.1 >"))
    assert (tbl.get("pageBreak"), tbl.get("repeatHeader")) == ("CELL", "1")
    assert tbl.find(f"{HP}pos").get("treatAsChar") == "0"
    caption = tbl.find(f"{HP}caption")
    assert (caption.get("side"), words(caption)) == ("TOP", "< 표 1.1 >  교육 과정 예시")
    rows = tbl.findall(f"{HP}tr")
    assert int(tbl.get("rowCnt")) == len(rows)
    spans = [
        [(c.find(f"{HP}cellSpan").get("rowSpan"), c.find(f"{HP}cellSpan").get("colSpan"),
          c.get("header")) for c in r] for r in rows[:3]
    ]  # fmt: skip
    assert spans == [
        [("2", "1", "1"), ("1", "2", "1"), ("2", "1", "1")],
        [("1", "1", "1"), ("1", "1", "1")],
        [("1", "1", "0")] * 4,
    ]
    lines = rows[2][3].findall(f".//{HP}p")
    assert [words(p) for p in lines] == ["예시 값", "(지어냄)"]


def test_table_widths_fill_the_body(cfg, book):
    total = round(cfg.page.text_width_mm * 7200 / 25.4)
    for tbl in book.all("tbl"):
        assert abs(int(tbl.find(f"{HP}sz").get("width")) - total) <= 1
        covered = Counter()
        for c in tbl.iter(f"{HP}tc"):
            at, span = c.find(f"{HP}cellAddr"), c.find(f"{HP}cellSpan")
            for r in range(int(span.get("rowSpan"))):
                for k in range(int(span.get("colSpan"))):
                    covered[int(at.get("rowAddr")) + r, int(at.get("colAddr")) + k] += 1
        assert set(covered.values()) == {1}
        assert len(covered) == int(tbl.get("rowCnt")) * int(tbl.get("colCnt"))


@pytest.mark.parametrize(
    ("rows", "shape", "fixed", "head"),
    [
        ([["a", "b"], ["c", "d"]], (2, 2), False, 0),
        ([["a", "b"], ["c"]], (2, 2), True, 0),  # 모자란 줄
        ([[("a", 1, 3)], ["b", "c"]], (2, 3), True, 0),
        ([[("a", 9, 1), "b"], ["c"]], (2, 2), True, 0),  # 아래로 넘친 칸
        ([["a", ("b", 2, 1), "x"], [("c", 1, 3)]], (2, 3), True, 0),  # 겹친 칸
        ([[("a", 2, 1), ("b", 2, 1)], [], ["c", "d"]], (2, 2), False, 0),  # 시작하는 칸이 없는 줄
        ([["H1", "H2"], ["c", "d"]], (2, 2), False, 1),
        ([["H1", "H2"], ["H3", "H4"]], (2, 2), False, 0),  # 모두 머리
        ([[("H1", 2, 1), "H2"], ["c"]], (2, 2), False, 0),  # 머리 칸이 본문까지 내려온다
        ([["H1", "b"], ["c", "d"]], (2, 2), False, 0),  # 머리 열
    ],
)
def test_grid(rows, shape, fixed, head):
    made = [
        [ReportCell(text=c[0], rowspan=c[1], colspan=c[2], header=c[0][0] == "H")
         if isinstance(c, tuple) else ReportCell(text=c, header=c[0] == "H") for c in row]
        for row in rows
    ]  # fmt: skip
    grid = _report_table.place(made)
    assert ((grid.rows, grid.cols), grid.fixed, grid.head_rows) == (shape, fixed, head)
    seen = Counter((p.row + r, p.col + c) for p in grid.cells for r in range(p.row_span)
                   for c in range(p.col_span))  # fmt: skip
    assert seen == Counter((r, c) for r in range(grid.rows) for c in range(grid.cols))
    wanted = [c[0] if isinstance(c, tuple) else c for row in rows for c in row]
    assert [p.cell.text for p in grid.cells if p.cell.text] == wanted


def test_odd_tables_are_told_and_lose_no_text(cfg):
    wide = [[ReportCell(text=f"w{i}") for i in range(70)]]
    file, told = render(cfg, report_of(
        TableBlock(id="t1", title="모자람", rows=[[ReportCell(text="a"), ReportCell(text="b")],
                                               [ReportCell(text="c")]]),
        TableBlock(id="t2", title="넓음", rows=wide),
        TableBlock(id="t3", title="빈 표"),
        TableBlock(id="t4", title="많은 칸", rows=[[ReportCell(text=f"x{i}") for i in range(50)]]),
    ))  # fmt: skip
    assert told["table_shape"].names == ("표 1.1",)
    assert told["table_too_wide"].names == ("표 1.2",)
    assert "표 1.3" in told["blank_fields"].names
    text = " ".join(words(p) for p in file.all("p"))
    assert all(f"w{i}" in text and f"x{i % 50}" in text for i in range(70))
    assert "< 표 1.3 >  빈 표" in text


# ── 그림 ──────────────────────────────────────────────────
def test_figure_is_one_with_its_caption_and_fits(cfg, book, made):
    _, images, numbered, _ = made
    pics = book.all("pic")
    assert len(pics) == len(numbered.figures)
    wide, high = (round(x * 7200 / 25.4) for x in (cfg.page.text_width_mm, cfg.page.text_height_mm))
    for pic, line in zip(pics, numbered.figures, strict=True):
        assert pic.find(f"{HP}pos").get("treatAsChar") == "1"
        caption = pic.find(f"{HP}caption")
        assert (caption.get("side"), words(caption)) == ("BOTTOM", numbered.captions[line.id])
        size = pic.find(f"{HP}sz")
        assert int(size.get("width")) <= wide and int(size.get("height")) < high
    size = pics[0].find(f"{HP}sz")
    assert round(int(size.get("width")) * 25.4 / 7200) == 130
    tall = pics[-1].find(f"{HP}sz")  # 100 × 300 mm — 쪽보다 길어 비율대로 줄였다
    assert int(tall.get("height")) / int(tall.get("width")) == pytest.approx(3, abs=0.01)


def test_pictures_are_registered_once_and_lose_their_metadata(cfg):
    out = io.BytesIO()
    exif = Image.Exif()
    exif[0x010E] = "SECRETNOTE"
    Image.new("RGB", (400, 100), "red").save(out, "JPEG", exif=exif)
    data = out.getvalue()
    assert b"SECRETNOTE" in data
    blocks = [FigureBlock(id=f"f{i}", title="같은 그림", image=sha(data)) for i in (1, 2)]
    file, _ = render(cfg, report_of(*blocks), {sha(data): data})
    kept = [n for n in file.names if n.startswith("BinData/")]
    assert kept == ["BinData/BIN0001.jpg"]
    assert b"SECRETNOTE" not in file.zip.read(kept[0])
    assert {i.get("binaryItemIDRef") for i in file.sections[3].iter(f"{HC}img")} == {"BIN0001"}
    hpf = file.zip.read("Contents/content.hpf").decode()
    assert 'href="BinData/BIN0001.jpg" media-type="image/jpeg"' in hpf


@pytest.mark.parametrize("data", [b"", b"GIF89a....", b"\x89PNG\r\n\x1a\nbroken", b"<svg/>"])
def test_unreadable_picture_leaves_its_title(cfg, data):
    block = FigureBlock(id="f1", title="못 여는 그림", image="a" * 64)
    file, told = render(cfg, report_of(block), {"a" * 64: data})
    assert told["figure_missing"].names == ("그림 1.1",)
    assert file.find("< 그림 1.1 >  못 여는 그림") is not None
    assert not file.all("pic") and not any("BinData" in n for n in file.names)


# ── 글·출처·빈칸 ──────────────────────────────────────────
def test_quotes_and_objects_carry_their_source(cfg):
    ref = Ref(source="u1", block="b", page=3)
    lost = Ref(source="u9", block="b", page=3)
    file, told = render(cfg, report_of(
        Paragraph(id="p1", text="“옮긴 글”", quote=True, refs=[ref]),
        Paragraph(id="p2", text="다시 쓴 글", refs=[ref]),
        Paragraph(id="p3", text="“모르는 글”", quote=True, refs=[lost]),
        TableBlock(id="t1", rows=[[ReportCell(text="a")]], notes=["주 : {{표:t1}} 참고"],
                   refs=[ref]),
        references=[Reference(id="r2", text="나"), Reference(id="r1", text="다", source_id="u1")],
    ))  # fmt: skip
    for text in ("“옮긴 글” [2, 3쪽]", "다시 쓴 글", "“모르는 글”", "주 : 표 1.1 참고",
                 "자료 : [2, 3쪽]", "1. 나", "2. 다"):  # fmt: skip
        assert file.find(text) is not None
    assert told["quote_without_source"].count == 1


def test_references_korean_then_english(book):
    texts = [words(p) for p in book.sections[3].findall(f"{HP}p")]
    at = texts.index("참고문헌")
    assert texts[at + 1 : at + 3] == [
        "1. 지어낸 자료집, 예시기관, 2028",
        "2. Sample, A Made-up Handbook, 2029",
    ]


def test_empty_report_keeps_every_place_blank(cfg):
    file, told = render(cfg, FinalReport())
    text = "\n".join(words(p) for p in file.all("p"))
    for part in cfg.components:
        if part.body not in ("cover", "inner_cover"):
            assert part.title in text
    assert "연구원참여내역비고" in "".join(text.split())
    blank = told["blank_fields"].names
    for name in (
        "제목",
        "등록번호",
        "제출일자",
        "연구수행기관",
        "연구수행자",
        "자문",
        "연구목적",
        "참고문헌",
        "발행일",
        "(16) 총면수",
    ):
        assert name in blank
    assert set(told["fixed_text"].names) == {"제출문", "발행인 등"}


def test_configured_notes_are_printed_in_every_component(cfg):
    parts = tuple(c.model_copy(update={"notes": (f"{c.key} 문구",)}) for c in cfg.components)
    changed = cfg.model_copy(update={"components": parts})
    full, _ = sample(1)
    for report in (FinalReport(), full):
        file, told = render(changed, report)
        assert "fixed_text" not in told
        for part in parts:
            assert file.find(f"{part.key} 문구") is not None, part.key
    # 늘 적는 글이 있어도 첫 장은 그 쪽에서 이어진다
    assert file.find("제 1 장 서론").get("pageBreak") == "0"


def test_bibliographic_numbers_and_extra_field(cfg):
    fields = (*cfg.bibliographic, cfg.bibliographic[0].model_copy(
        update={"key": "extra", "label": "더한 칸", "source": ""}))  # fmt: skip
    front = Front(title="가", bibliographic={"extra": "값", "period": "적은 기간"})
    file, _ = render(cfg.model_copy(update={"bibliographic": fields}), FinalReport(front=front))
    cells = [[words(p) for p in c.iter(f"{HP}p")] for c in file.all("tbl")[-1].iter(f"{HP}tc")]
    heads = [c[0] for c in cells]
    assert ["(4) 제목/부제(한글)", "가"] in cells and ["(5) 연구기간", "적은 기간"] in cells
    assert "(4) 제목/부제(영문)" in heads and "(18) 가격" in heads
    assert cells[-1] == ["(19) 더한 칸", "값"]
    assert len(heads) == len(fields)


# ── 규정과 견본의 자리 ─────────────────────────────────────
def cells_of(table) -> list[dict]:
    return [
        {
            "at": tuple(int(c.find(f"{HP}cellAddr").get(k)) for k in ("rowAddr", "colAddr")),
            "text": [words(p) for p in c.iter(f"{HP}p")],
            "cell": c,
        }
        for c in table.iter(f"{HP}tc")
    ]


def edges(file: File, cell) -> set[str]:
    found = next(b for b in file.header.iter(f"{HH}borderFill")
                 if b.get("id") == cell.get("borderFillIDRef"))  # fmt: skip
    return {found.find(f"{HH}{side}Border").get("type")
            for side in ("left", "right", "top", "bottom")}  # fmt: skip


def test_appendices_come_under_their_own_title(cfg):
    two = [Appendix(id=f"a{i}", title=f"양식 {i}", blocks=[Paragraph(id=f"p{i}", text="글")])
           for i in (1, 2)]  # fmt: skip
    file, _ = render(cfg, FinalReport(appendices=two))
    rows = file.sections[3].findall(f"{HP}p")
    at = next(i for i, p in enumerate(rows) if words(p) == "부록")
    assert [(words(p), p.get("pageBreak")) for p in rows[at : at + 5]] == [
        ("부록", "1"), ("부록 1 : 양식 1", "0"), ("글", "0"), ("부록 2 : 양식 2", "1"),
        ("글", "0"),
    ]  # fmt: skip
    contents = [t for t, _ in toc_rows(file.sections[2])]
    assert contents[-3:] == ["부록 1 : 양식 1", "부록 2 : 양식 2", "서지자료"]


def test_submission_names_the_organization_or_tells(cfg):
    file, told = render(cfg, FinalReport(front=Front(organization="예시기관")))
    assert file.find("연구수행기관 : 예시기관") is not None
    assert "연구수행기관" not in told["blank_fields"].names
    file, told = render(cfg, FinalReport())
    assert file.find("연구수행기관 :") is not None
    assert {"연구수행기관", "발행처", "인쇄처"} <= set(told["blank_fields"].names)


def test_number_box_of_the_last_page_has_four_lines(cfg):
    front = Front(registration_no="12-3")
    file, _ = render(cfg, FinalReport(front=front, report_kind="interim"))
    box = cells_of(file.sections[4].find(f".//{HP}tbl"))
    assert [c["text"] for c in box] == [["발간등록번호"], ["등록번호 12-3"], ["분류번호"],
                                        ["Interim Report"]]  # fmt: skip
    assert [edges(file, c["cell"]) for c in box] == [{"NONE"}, {"SOLID"}, {"SOLID"}, {"NONE"}]


def test_bibliographic_table_keeps_the_sample_rows(cfg):
    file, _ = render(cfg, FinalReport())
    rows: dict[int, int] = {}
    for c in cells_of(file.all("tbl")[-1]):
        rows[c["at"][0]] = rows.get(c["at"][0], 0) + 1
    assert list(rows.values()) == [3, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 4]


def test_participation_table(cfg):
    front = Front(participation=[Participation(name="가나다", part="조사\n정리", note="예시 비고")])
    file, _ = render(cfg, FinalReport(front=front))
    table = next(t for t in file.all("tbl") if "참여내역" in words(t))
    assert [c["text"] for c in cells_of(table)] == [
        ["연구원"], ["참여내역"], ["비고"], ["가나다"], ["조사", "정리"], ["예시 비고"],
    ]  # fmt: skip


def test_contents_have_dot_leaders_and_indents(book, cfg):
    tabs = list(book.sections[2].iter(f"{HP}tab"))
    assert tabs and {(t.get("leader"), t.get("type")) for t in tabs} == {("3", "2")}
    left = {}
    for p in book.sections[2].findall(f"{HP}p"):
        for tab in (t for t in p.iter(f"{HP}t") if t.find(f"{HP}tab") is not None):
            shape = book.paras[p.get("paraPrIDRef")]
            left.setdefault(tab.text.split()[0], int(next(shape.iter(f"{HC}left")).get("value")))
    assert left["제출문"] == left["제"] == 0
    assert [round(left[k] * 25.4 / 7200) for k in ("1.1", "1.1.1", "가.", "1)", "①")] == [
        4, 8, 12, 16, 20,
    ]  # fmt: skip


def test_references_hang_under_the_text(book):
    shape = book.paras[book.find("1. 지어낸 자료집, 예시기관, 2028").get("paraPrIDRef")]
    margin = {k: int(next(shape.iter(f"{HC}{k}")).get("value")) for k in ("left", "intent")}
    assert margin == {"left": 2200, "intent": -2200}


def test_cells_keep_their_alignment_and_sit_in_the_middle(cfg):
    row = [ReportCell(text=a, align=a) for a in ("left", "center", "right", "justify")]
    file, _ = render(cfg, report_of(TableBlock(id="t1", rows=[row])))
    for align, shown in (("left", "LEFT"), ("center", "CENTER"), ("right", "RIGHT"),
                         ("justify", "LEFT")):  # fmt: skip
        shape = file.paras[file.find(align).get("paraPrIDRef")]
        assert shape.find(f"{HH}align").get("horizontal") == shown
    table = next(t for t in file.all("tbl") if "justify" in words(t))
    assert {c.find(f"{HP}subList").get("vertAlign") for c in table.iter(f"{HP}tc")} == {"CENTER"}
    caption = table.find(f"{HP}caption/{HP}subList")
    assert caption.get("vertAlign") == "TOP"


def test_narrow_columns_give_up_their_margins(cfg):
    def margin(cols: int) -> int:
        row = [ReportCell(text="1") for _ in range(cols)]
        file, _ = render(cfg, report_of(TableBlock(id="t1", rows=[row])))
        table = next(t for t in file.all("tbl") if t.get("colCnt") == str(cols))
        return int(table.find(f"{HP}inMargin").get("left"))

    assert margin(5) == 510
    assert 28 <= margin(50) <= 42520 // 50 // 8


def test_only_shrunk_figures_are_counted(cfg):
    data = picture(1)
    images = {sha(data): data}
    blocks = [FigureBlock(id=f"f{i}", image=sha(data), width_mm=w, height_mm=h)
              for i, (w, h) in enumerate(((100, 50), (400, 200), (100, 900), (0, 0)))]  # fmt: skip
    _, told = render(cfg, report_of(*blocks), images)
    assert told["figure_shrunk"].count == 2
    _, told = render(cfg, report_of(blocks[0]), images)
    assert "figure_shrunk" not in told


def test_layout_values_are_read_from_the_settings(cfg):
    changed = cfg.model_copy(update={
        "tables": cfg.tables.model_copy(update={"max_columns": 2, "head_color": "#123456"}),
        "spacing": cfg.spacing.model_copy(update={"heading_before": 3, "toc_indent_mm": 7}),
        "captions": cfg.captions.model_copy(update={"source_line": "출처 {source}"}),
        "bibliographic_label": "{n}) {label}",
        "figure_height_ratio": 0.1,
    })  # fmt: skip
    data = picture(1)
    ref = Ref(source="u1", block="b", page=3)
    file, told = render(changed, report_of(
        TableBlock(id="t1", rows=[[ReportCell(text=x) for x in "가나다"]]),
        TableBlock(id="t2", rows=[[ReportCell(text="머리", header=True)], [ReportCell(text="b")]],
                   refs=[ref]),
        FigureBlock(id="f1", image=sha(data)),
        references=[Reference(id="r1", text="가", source_id="u1")],
    ), {sha(data): data})  # fmt: skip
    assert told["table_too_wide"].names == ("표 1.1",) and file.find("가 | 나 | 다") is not None
    assert file.find("출처 [1, 3쪽]") is not None and file.find("1) 출판물 고유번호") is not None
    assert "#123456" in {b.get("faceColor") for b in file.header.iter(f"{HC}winBrush")}
    title = file.paras[file.find("요약문").get("paraPrIDRef")]
    assert int(next(title.iter(f"{HC}prev")).get("value")) == 6000
    height = int(file.all("pic")[0].find(f"{HP}sz").get("height"))
    assert height * 25.4 / 7200 <= cfg.page.text_height_mm * 0.1 + 0.1


# ── 말없이 사라지는 것이 없다 ──────────────────────────────
def test_headings_left_out_of_the_contents_are_not_outlined(cfg):
    parts = tuple(c.model_copy(update={"in_toc": c.body not in ("chapters", "appendices")})
                  if c.in_toc else c for c in cfg.components)  # fmt: skip
    report, images = sample(1)
    file, _ = render(cfg.model_copy(update={"components": parts}), report, images)
    sizes = {"제 1 장 서론": "2000", "1.1 교육 과정의 현황": "1500",
             "1.1.1 교육 과정 살펴본 범위": "1300", "부록 1 : 조사 양식": "1500"}  # fmt: skip
    for text, size in sizes.items():
        p = file.find(text)
        assert file.outline(p) == 0 and file.char(p).get("height") == size
    assert "제 1 장 서론" not in [t for t, _ in toc_rows(file.sections[2])]
    assert file.outline(file.find("요약문")) == 1


@pytest.mark.parametrize("kind", ["JPEG", "PNG"])
def test_a_picture_cut_short_is_left_out_and_told(cfg, kind):
    from random import Random

    noise = Image.frombytes("RGB", (300, 200), Random(1).randbytes(300 * 200 * 3))
    out = io.BytesIO()
    noise.save(out, kind)
    whole = out.getvalue()
    end = b"\xff\xd9" if kind == "JPEG" else whole[-12:]
    half = whole[: len(whole) // 2]
    cases = ((whole, True), (half, False), (half + end, False), (whole[:-2000] + end, False))
    for data, fine in cases:
        file, told = render(cfg, report_of(FigureBlock(id="f1", image=sha(data))),
                            {sha(data): data})  # fmt: skip
        assert len(file.all("pic")) == fine and ("figure_missing" in told) is not fine


def test_a_png_whose_pixels_stop_early_is_left_out(cfg):
    """조각의 검사값은 모두 맞아도 화소까지 읽으면 드러난다."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        size, check = len(body), zlib.crc32(kind + body)
        return size.to_bytes(4, "big") + kind + body + check.to_bytes(4, "big")

    whole = picture(1)
    pixels = zlib.compress(b"\0" * (900 * 3 + 1) * 480)
    data = whole[:33] + chunk(b"IDAT", pixels[: len(pixels) // 2]) + chunk(b"IEND", b"")
    file, told = render(cfg, report_of(FigureBlock(id="f1", image=sha(data))), {sha(data): data})
    assert not file.all("pic") and told["figure_missing"].count == 1


def test_progressive_and_gray_pictures_are_kept(cfg):
    for mode, more in (("RGB", {"progressive": True}), ("L", {}), ("CMYK", {})):
        out = io.BytesIO()
        Image.effect_noise((120, 90), 80).convert(mode).save(out, "JPEG", **more)
        data = out.getvalue()
        file, _ = render(cfg, report_of(FigureBlock(id="f1", image=sha(data))), {sha(data): data})
        assert len(file.all("pic")) == 1, mode


def test_text_is_never_cut_however_long(cfg):
    text = "긴 글 " * 260_000 + "끝"
    file, _ = render(cfg, FinalReport(practical=[Paragraph(id="p1", text=text)]))
    assert not file.all("lineBreak")  # 쪽을 어림하려고 나눈 줄은 내보내는 파일에 없다


@pytest.mark.parametrize("kind", ["words", "one_word", "cell", "bold"])
def test_long_text_takes_time_in_proportion(cfg, kind):
    """8 배 길면 8 배쯤 걸린다 — 길이의 제곱이면 64 배다."""

    def took(n: int) -> float:
        text = "가" * n if kind == "one_word" else "긴 문단 " * (n // 5)
        if kind == "cell":
            report = report_of(TableBlock(id="t1", rows=[[ReportCell(text=text)]]))
        else:
            bold = ["문단 긴"] if kind == "bold" else []
            report = report_of(Paragraph(id="p1", text=text, bold=bold))
        numbered = number(report, cfg)
        best = []
        for _ in range(2):
            start = time.perf_counter()
            FinalReportHwpxRenderer().render(report, cfg, numbered, {})
            best.append(time.perf_counter() - start)
        return min(best)

    took(100)
    gc.disable()
    try:
        assert took(160_000) < 24 * took(20_000)
    finally:
        gc.enable()


# ── 보안과 되읽기 ─────────────────────────────────────────
def test_hostile_text_stays_text(cfg):
    bad = "</hp:t><hp:script/>&xxe; <![CDATA[x]]> \"' \x00\x0b\ud800끝"
    clean = "</hp:t><hp:script/>&xxe; <![CDATA[x]]> \"' "  # 세로 탭은 줄바꿈이 된다
    cell = ReportCell(text=bad)
    file, _ = render(cfg, FinalReport(
        front=Front(title=bad, department=bad, bibliographic={"address": bad}),
        chapters=[Chapter(id="c1", title=bad, sections=[Section(id="s1", title=bad, blocks=[
            Paragraph(id="p1", text=bad, bold=["끝", "</hp:t>"]),
            TableBlock(id="t1", title=bad, rows=[[cell]], notes=[bad]),
            FigureBlock(id="f1", title=bad)])])],
        appendices=[Appendix(id="a1", title=bad)],
        references=[Reference(id="r1", text=bad)],
    ))  # fmt: skip
    assert not file.all("script")
    text = "\n".join(words(p) for p in file.all("p"))
    assert text.count(clean) >= 12
    assert not re.search("[\x00\x0b\ud800]", text)


def test_line_breaks_and_tabs(cfg):
    file, _ = render(
        cfg, report_of(Paragraph(id="p1", text="첫 줄\r\n둘째\t줄\u2028셋째\v넷째\f끝"))
    )
    p = next(p for p in file.all("p") if words(p).startswith("첫 줄"))
    assert len(p.findall(f".//{HP}lineBreak")) == 4 and "둘째 줄" in words(p)
    assert p.find(f".//{HP}tab") is None


def test_numbers_that_do_not_match_the_report_are_rejected(cfg):
    report = report_of(TableBlock(id="t1"))
    right = number(report, cfg)
    renamed = report.model_copy(deep=True)
    renamed.chapters[0].sections[0].id = "other"
    extra = replace(right, toc=(*right.toc, right.toc[-1]))
    for wrong in (number(renamed, cfg), extra, replace(right, captions={})):
        with pytest.raises(RenderRejected):
            FinalReportHwpxRenderer().render(report, cfg, wrong, {})


def test_file_that_lost_text_is_not_returned(made):
    data = made[3].data
    with pytest.raises(RenderRejected):
        package.verify(data, ["다른 글"])
    with pytest.raises(RenderRejected):
        package.verify(b"not a zip", [])


def test_file_carries_no_clock(made, book):
    assert {i.date_time for i in book.zip.infolist()} == {(2020, 1, 1, 0, 0, 0)}
    hpf = book.zip.read("Contents/content.hpf").decode()
    assert set(re.findall(r"20\d\d-\d\d-\d\dT", hpf)) == {"2020-01-01T"}
    assert book.names[0] == "mimetype"
    assert book.zip.getinfo("mimetype").compress_type == zipfile.ZIP_STORED


def test_library_opens_the_file_without_issues(made):
    from hwpx.tools.package_validator import validate_package
    from hwpx.tools.validator import validate_document

    assert validate_package(made[3].data).issues == ()
    assert validate_document(made[3].data).issues == ()


def _squeeze(text: str) -> str:
    return "".join(text.split())


async def test_reader_gets_back_every_text_table_figure_and_number(made):
    """화면의 글 = 파일의 글 — 올린 보고서를 읽는 기능(ADR 0135)으로 되읽어 차례까지 견준다."""
    report, images, numbered, out = made
    read = await SandboxSourceReader().read("a.hwpx", out.data)
    assert not read.doc.lost and not read.doc.issues
    wanted: list[tuple] = []

    def expect(blocks):
        for b in blocks:
            if isinstance(b, Paragraph):
                wanted.append(("text", _squeeze(numbered.text(b.text))))
                continue
            caption = ("text", _squeeze(numbered.captions[b.id]))
            if isinstance(b, TableBlock):
                cells = [(c.rowspan, c.colspan, c.text) for row in b.rows for c in row]
                wanted.extend([caption, ("table", cells)])
            else:
                wanted.extend([("figure", Image.open(io.BytesIO(images[b.image])).size), caption])
            wanted.extend(("text", _squeeze(n)) for n in b.notes)

    for chapter in report.chapters:
        wanted.append(("text", _squeeze(numbered.headings[chapter.id])))
        for section in chapter.sections:
            wanted.append(("text", _squeeze(numbered.headings[section.id])))
            expect(section.blocks)
    for appendix in report.appendices:
        wanted.append(("text", _squeeze(numbered.headings[appendix.id])))
        expect(appendix.blocks)

    got: list[tuple] = []
    for b in read.doc.blocks:
        if b.table is not None:
            got.append(("table", [(c.row_span, c.col_span, c.text) for c in b.table.cells]))
        elif b.figure is not None:
            got.append(("figure", (b.figure.width, b.figure.height)))
        else:
            text = re.sub(r"\s\[\d+, \d+쪽\]$", "", f"{b.marker} {b.text}")
            got.append(("text", _squeeze(text)))
    rest = iter(got)
    for item in wanted:  # 차례대로 모두 있다
        assert any(item == g for g in rest), item
    assert len(read.images) == len(images)
    assert sum(k == "figure" for k, _ in got) == len(numbered.figures)
    toc = _squeeze(" ".join(a.text for a in read.doc.asides if a.kind == "toc"))
    for line in (*numbered.toc, *numbered.tables, *numbered.figures):
        assert _squeeze(numbered.text(line.text)) in toc


def test_picture_helper_is_deterministic():
    assert picture(1) == picture(1)


def test_every_row_of_a_table_too_wide_to_draw_is_written(cfg):
    columns = cfg.tables.max_columns + 1
    rows = [[ReportCell(text=f"{row}{n}") for n in range(columns)] for row in "가나"]
    rows[1][0] = ReportCell(text="두 줄\n글")
    file, told = render(cfg, report_of(TableBlock(id="t1", title="넓음", rows=rows)))
    lines = [words(p) for p in file.all("p") if " | " in words(p)]
    assert len(lines) == 2 and lines[1].startswith("두 줄 글 | 나1 | ")
    assert lines[1].endswith(f"나{columns - 1}") and "table_too_wide" in told


def test_very_long_text_is_not_cut():
    text = "가\x00\t나\x0b" * 60_000
    assert _report_xml.clean(text) == "가 나\n" * 60_000
