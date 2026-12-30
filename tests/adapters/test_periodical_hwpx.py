"""정기 보고서의 고쳐 쓰기용 한글 파일 (ADR 0147)."""

import io
import zipfile

import pytest
from defusedxml import ElementTree
from PIL import Image

from rra.adapters.rendering.periodical_hwpx import PeriodicalHwpx, cover_picture
from rra.application.ports.periodical_print import PeriodicalHwpxPort, PrintFailed
from tests.periodical_sample import FONTS, content, month_sheet, picture, sheet

HWPX = PeriodicalHwpx(FONTS)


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
    for word in ("이번 주 한눈에", "300 km", "보이지 않는 틈을 찾는다", "[1, 2]", "AI 제안",
                 "이번 주 확인된 자료 없음", "가상신문, 지어낸 기사", "읽기 전에"):  # fmt: skip
        assert word in texts[1], word


def test_markup_in_the_text_stays_text():
    lead = content().lead
    lead.body[0].text = "<hp:run>&\x07"
    texts, _ = read(HWPX.render(sheet(content=content(lead=lead)), picture()))
    assert "<hp:run>&" in texts[1] and "\x07" not in texts[1]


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
    for word in ("이달의 핵심 다섯 가지", "한 달의 흐름", "12/30", "1. 단계 1", "다시 재 본 값",
                 "분야별 소식", "근거: 근거 글. [1]", "1. 지어낸 과제 1 (AI 제안)"):  # fmt: skip
        assert word in texts[1], word
