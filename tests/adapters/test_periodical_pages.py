"""정기 보고서의 쪽 HTML 과 도해 SVG (ADR 0147) — 지어낸 글로만."""

import re

import pytest

from rra.adapters.rendering._periodical_look import inks
from rra.adapters.rendering.periodical_svg import to_png, to_svg
from rra.application.ports.periodical_print import PeriodicalPagesPort, PrintFailed
from rra.domain.models.periodical_diagram import Bar, Bars, BeforeAfter, Measure, Side
from rra.domain.rules.periodical_drawing import draw
from tests.periodical_sample import CONFIG, FONTS, PAGES, content, picture, said, settings, sheet


def body_of(page):
    return page.split("<body>", 1)[1]


@pytest.fixture(scope="module")
def html():
    return PAGES.html(sheet(), picture())


def test_the_port_and_the_four_pages(html):
    assert isinstance(PAGES, PeriodicalPagesPort)
    assert re.findall(r'<section class="p[^"]*" data-page="(\d)"', html) == ["1", "2", "3", "4"]
    assert "주간 · 제7호 · 2031년 3월 2주" in html


def test_nothing_outside_the_file_is_called(html):
    assert "default-src 'none'" in html and "<script" not in html
    assert set(re.findall(r"url\((\w+):", html)) == {"data"}
    assert not re.search(r"""(?:src|href)=["'](?!https?://)""", html)


def test_every_sentence_has_its_number_and_links_are_web_only(html):
    body = body_of(html)
    assert "지어낸 노선" in body and "<sup>[1, 2]</sup>" in body
    assert 'href="https://example.com/a?b=1&amp;c=2"' in body
    assert "javascript:" not in body and "Imaginary Journal" in body


def test_slots_are_named_as_the_port_says(html):
    slots = set(re.findall(r'data-slot="([^"]+)"', body_of(html)))
    assert slots == {
        "cover.title", "cover.subtitle", "highlights.h1", "highlights.h2", "highlights.h3",
        "lead.title", "lead.body", "lead.diagram", "lead.figure", "lead.meaning", "news.r1",
        "news.r2", "sources", "notes",
    }  # fmt: skip


def test_an_unchecked_proposal_says_it_is_from_ai(html):
    assert "AI 제안" in body_of(html)
    checked = content()
    checked.lead.meaning.checked = True
    assert "AI 제안" not in body_of(PAGES.html(sheet(content=checked), picture()))


def test_an_empty_lane_is_said_not_filled(html):
    assert "이번 주 확인된 자료 없음" in body_of(html)


def test_the_chosen_highlight_is_the_strong_one(html):
    strong = re.findall(r'data-slot="highlights\.(\w+)"><div class="big strong', html)
    assert strong == ["h2"]


def test_text_cannot_become_markup():
    bad = '<img src=x onerror="a()">&'
    lead = content().lead.model_copy(update={"title": said(bad, "n1")})
    lead.diagram.rows[0].name = bad
    page = body_of(PAGES.html(sheet(cover_title=bad, content=content(lead=lead)), picture()))
    assert "<img" not in page and page.count("&lt;img") >= 2


def test_colours_come_only_from_the_chosen_palette():
    assert not re.search(r"#(?!fff\b)[0-9a-fA-F]{3,6}\b",
                         (CONFIG / "periodicals/pages.css").read_text("utf-8"))  # fmt: skip
    for palette in settings().palettes:
        page = PAGES.html(sheet(palette=palette), picture())
        assert f"--accent:{palette.accent};" in page
        assert f'fill="{palette.accent_text}"' in page  # 도해의 작은 글


def test_the_strip_place_is_a_value():
    strip = settings().weekly.strip.model_copy(update={"x": 0.25, "y": 0.75})
    assert "--strip:25.0% 75.0%" in PAGES.html(sheet(strip=strip), picture())


def test_letters_the_fonts_lack_are_listed():
    assert PAGES.missing(sheet()) == []
    assert PAGES.missing(sheet(cover_subtitle="그림글자 🚆")) == ["🚆"]


def test_a_broken_cover_is_told_in_plain_words():
    with pytest.raises(PrintFailed, match="표지 그림"):
        PAGES.html(sheet(), b"not a picture")


def _side(label, value):
    return Side(label=label, measure=Measure(value=value, unit="%"))


@pytest.mark.parametrize("diagram", [
    BeforeAfter(before=_side("전", "99"), after=_side("후", "81")),
    Bars(bars=[Bar(label="하나", note="작은 글", measure=Measure(value="3", unit="%"))]),
])  # fmt: skip
def test_diagrams_become_a_safe_svg_and_a_png(diagram):
    palette = settings().palettes[0]
    made = draw(diagram, FONTS.width)
    svg = to_svg(made, inks(palette), '제목 "<x>"')
    assert "<x>" not in svg and "<script" not in svg
    png = to_png(made, inks(palette), FONTS)
    assert png.startswith(b"\x89PNG") and len(png) > 1000


def test_the_dark_box_uses_the_light_letters():
    palette = settings().palettes[0]
    dark = inks(palette, dark=True)
    assert dark["ink"] == palette.on_dark and dark["accent_text"] == palette.dark_accent
    assert set(dark) == set(inks(palette))
