"""정기 보고서의 고쳐 쓰기용 한글 파일 (ADR 0147)."""

import io
import zipfile

import pytest
from defusedxml import ElementTree
from PIL import Image

from rra.adapters.rendering.periodical_hwpx import PeriodicalHwpx, cover_picture
from rra.application.ports.periodical_print import PeriodicalHwpxPort, PrintFailed
from rra.domain.models.periodical_content import Sentence
from tests.periodical_sample import FONTS, content, month, month_sheet, picture, sheet

HWPX = PeriodicalHwpx(FONTS)
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"


def read(data):
    """(구역마다 글, 그림 이름 → 바이트)"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = sorted(n for n in z.namelist() if n.startswith("Contents/section"))
        roots = [ElementTree.fromstring(z.read(n)) for n in names]
        images = {n: z.read(n) for n in z.namelist() if n.startswith("BinData/")}
    return ["".join(r.itertext()) for r in roots], images


@pytest.fixture(scope="module")
def made():
    return read(HWPX.render(sheet(), picture()))


def test_the_cover_is_one_picture_and_the_inside_is_text(made):
    texts, images = made
    assert isinstance(HWPX, PeriodicalHwpxPort)
    assert len(texts) == 2 and not texts[0].strip()
    assert len(images) == 2  # 표지와 도해
    for word in ("이번 주 한눈에", "300km", "보이지 않는 틈을 찾는다", "[1, 2]", "AI 제안",
                 "이번 주 확인된 자료 없음", "가상신문, 지어낸 기사", "읽기 전에"):  # fmt: skip
        assert word in texts[1], word


def test_markup_in_the_text_stays_text():
    lead = content().lead
    lead.body[0].text = "<hp:run>&\x07"
    texts, _ = read(HWPX.render(sheet(content=content(lead=lead)), picture()))
    assert "<hp:run>&" in texts[1] and "\x07" not in texts[1]


def test_the_big_number_has_its_source_even_without_a_note():
    lead = content().lead.model_copy(update={"figure_note": []})
    lead.figure.item = "n2"
    texts, _ = read(HWPX.render(sheet(content=content(lead=lead)), picture()))
    assert "42개 [2]" in texts[1]


def test_news_without_a_body_keeps_its_source():
    rows = content().news
    rows[0].title.sources, rows[0].body = ["n2"], []
    texts, _ = read(HWPX.render(sheet(content=content(news=rows)), picture()))
    assert "가상 열차 소식[2]" in texts[1]


def test_letters_that_xml_forbids_do_not_stop_the_file():
    bad = "가\x00나\x07다\ufffe라"
    lead = content().lead
    lead.title.text = lead.diagram.title = lead.diagram.rows[0].name = bad
    made = sheet(cover_title=bad, cover_subtitle=bad, department=bad, content=content(lead=lead))
    texts, images = read(HWPX.render(made, picture()))
    assert texts[1].count("가나다라") == 2 and len(images) == 2


def test_bold_words_are_bold_in_text_and_in_tables():
    rows, lead = content().news, content().lead
    rows[1].body = [Sentence(text="표의 <굵은> 말이다.", sources=["n2"], bold=["<굵은>"])]
    lead.body = [Sentence(text="글의 굵은 말이다.", sources=["n1"], bold=["굵은 말"])]
    data = HWPX.render(sheet(content=content(news=rows, lead=lead)), picture())
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        header = ElementTree.fromstring(z.read("Contents/header.xml"))
        inside = ElementTree.fromstring(z.read("Contents/section1.xml"))
    heavy = {c.get("id") for c in header.iter(f"{HH}charPr") if c.find(f"{HH}bold") is not None}
    runs = {"".join(r.itertext()): r.get("charPrIDRef") in heavy for r in inside.iter(f"{HP}run")}
    assert runs["<굵은>"] and runs["굵은 말"]
    assert not runs["표의 "] and not runs["이다."]


def test_a_report_without_a_diagram_or_news_is_still_made():
    lead = content().lead.model_copy(update={"diagram": None})
    bare = sheet(content=content(lead=lead, news=[]), gaps=[], sources=[], notes=[])
    texts, images = read(HWPX.render(bare, picture("PNG")))
    assert len(images) == 1 and "분야별 소식" in texts[1]


@pytest.mark.parametrize("size", [(300, 424), (400, 300), (100, 900)])
def test_the_cover_fills_a4_whatever_the_picture_is(size):
    with Image.open(io.BytesIO(cover_picture(sheet(), picture(size=size), FONTS))) as art:
        assert art.width / art.height == pytest.approx(210 / 297, abs=0.001)
        assert not art.getexif()


def test_a_broken_cover_is_told_in_plain_words():
    with pytest.raises(PrintFailed, match="표지 그림"):
        HWPX.render(sheet(), b"GIF89a")


def test_the_month_has_every_part():
    texts, images = read(HWPX.render(month_sheet(), picture()))
    assert len(images) == 3  # 표지, 막대, 비교
    for word in ("이달의 핵심 다섯 가지", "한 달의 흐름", "1. 1.~1. 5.", "1. 단계 1",
                 "다시 재 본 값",
                 "분야별 소식", "근거: 근거 글. [1]", "1. 지어낸 과제 1 (AI 제안)"):  # fmt: skip
        assert word in texts[1], word


def test_a_week_without_news_stays_in_the_table():
    made = month()
    made.flow.weeks[1].lines = []
    texts, _ = read(HWPX.render(month_sheet(made), picture()))
    assert "2주1. 6.~1. 12.지어낸 소식 없음3주" in texts[1]
