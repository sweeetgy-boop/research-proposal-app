"""정기 보고서의 쪽 HTML 과 도해 SVG (ADR 0147) — 지어낸 글로만."""

import re

import pytest
from defusedxml import ElementTree

from rra.adapters.rendering._periodical_look import inks
from rra.adapters.rendering._periodical_text import split_bold
from rra.adapters.rendering.periodical_svg import to_png, to_svg
from rra.application.ports.periodical_print import PeriodicalPagesPort, PrintFailed
from rra.domain.models.periodical_content import NoteBlock, Sentence
from rra.domain.models.periodical_diagram import Bar, Bars, BeforeAfter, Measure, Side
from rra.domain.rules.periodical_drawing import draw
from tests.periodical_sample import (
    CONFIG,
    FONTS,
    PAGES,
    content,
    field_sheet,
    month,
    month_sheet,
    picture,
    said,
    settings,
    sheet,
    study_sheet,
)


def body_of(page):
    return page.split("<body ", 1)[1]


@pytest.fixture(scope="module")
def html():
    return PAGES.html(sheet(), picture())


def test_the_port_and_the_four_pages(html):
    assert isinstance(PAGES, PeriodicalPagesPort)
    assert re.findall(r'<section class="p[^"]*" data-page="(\d)"', html) == ["1", "2", "3", "4"]
    assert ">주간\u00a0 제7호\u00a0 2031년\xa03월 2주<" in html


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


def test_letters_that_xml_forbids_are_dropped_everywhere():
    """줄바꿈·탭 말고 쓸 수 없는 글자가 어디에 있어도 쪽과 도해가 만들어진다."""
    bad = "가\x00나\x07다\ufffe라"
    lead = content().lead
    lead.title.text = lead.diagram.title = lead.diagram.rows[0].name = lead.body[0].text = bad
    page = body_of(PAGES.html(sheet(cover_title=bad, masthead=bad, content=content(lead=lead)),
                              picture()))  # fmt: skip
    assert page.count("가나다라") >= 5
    assert not re.search("[\x00-\x08\ufffe]", page)
    svg = to_svg(draw(lead.diagram, FONTS.width), inks(settings().palettes[0]), bad)
    ElementTree.fromstring(svg)
    assert to_png(draw(lead.diagram, FONTS.width), inks(settings().palettes[0]), FONTS)


def test_the_body_and_its_bold_words_are_escaped():
    bad = "<script>a()</script> & 굵은 <i>말</i> 끝"
    lead = content().lead
    lead.body = [Sentence(text=bad, sources=["n1"], bold=["굵은 <i>말</i>"])]
    page = body_of(PAGES.html(sheet(content=content(lead=lead)), picture()))
    assert (
        "&lt;script&gt;a()&lt;/script&gt; &amp; <b>굵은 &lt;i&gt;말&lt;/i&gt;</b>"
        " 끝\u00a0<sup>[1]</sup>" in page
    )
    assert "<script" not in page and "<i>" not in page


@pytest.mark.parametrize("bold, made", [
    (["나다"], [("가", False), ("나다", True), ("라 나다", False)]),  # 처음 나온 곳만
    (["없는 말", ""], [("가나다라 나다", False)]),
    (["나다", "다라"], [("가", False), ("나다", True), ("라 나다", False)]),  # 겹치면 앞의 것
    (["라", "가"], [("가", True), ("나다", False), ("라", True), (" 나다", False)]),
])  # fmt: skip
def test_bold_words_split_the_sentence(bold, made):
    assert list(split_bold("가나다라 나다", bold)) == made


def test_a_source_of_the_title_or_the_number_is_never_lost():
    """글이 비었거나 글이 다른 출처만 말해도 제목·큰 숫자의 번호를 찍는다."""
    rows = content().news
    rows[0].title.sources, rows[0].body = ["n1"], []
    top = content().highlights
    top[1].figure.item = "n1"  # 글은 n2 만 말한다
    lead = content().lead.model_copy(update={"figure_note": []})
    lead.figure.item = "n2"
    page = body_of(PAGES.html(
        sheet(content=content(news=rows, highlights=top, lead=lead)), picture()))  # fmt: skip
    assert "<h3>가상 열차 소식</h3><p>\u00a0<sup>[1]</sup></p>" in page
    assert "거리다.\u00a0<sup>[2]</sup>\u00a0<sup>[1]</sup>" in page
    assert "<p>\u00a0<sup>[2]</sup></p></div>" in page.split('data-slot="lead.figure"')[1]


def test_colours_come_only_from_the_chosen_palette():
    css = (CONFIG / "periodicals/pages.css").read_text("utf-8")
    assert not re.search(r"#(?!fff\b)[0-9a-fA-F]{3,6}\b|rgba?\(\d", css)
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
    BeforeAfter(before=_side("전", "64"), after=_side("후", "37")),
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


# ── 월간 ─────────────────────────────────────────────────
@pytest.fixture(scope="module")
def monthly():
    return body_of(PAGES.html(month_sheet(), picture()))


def test_the_month_has_eight_pages_and_the_named_slots(monthly):
    pages = re.findall(r'<section class="p[^"]*" data-page="(\d)"', monthly)
    assert pages == [str(n) for n in range(1, 9)]
    slots = set(re.findall(r'data-slot="([^"]+)"', monthly))
    assert slots == {
        "cover.title", "cover.subtitle", *(f"highlights.m{n}" for n in range(5)), "flow",
        *(f"flow.{d}" for d in ("2031-01-01", "2031-01-06", "2031-01-13", "2031-01-20",
                                "2031-01-27")),
        "deep.title", "deep.body", *(f"deep.stages.s{n}" for n in (1, 2, 3, 4)), "deep.diagram1",
        "deep.diagram2", "deep.dark", "deep.notes.a1", "deep.notes.a2", "news.r1", "news.r2",
        "insights", "proposals.p1", "proposals.p2", "proposals.p3", "sources", "notes",
    }  # fmt: skip


def test_the_flow_counts_the_weeks_of_its_month(monthly):
    weeks = re.findall(r'<div class="se">(\d)주</div>', monthly)
    assert weeks == ["1", "2", "3", "4", "5"]
    assert "<b>1일</b>" in monthly and "<b>27일</b>" in monthly
    assert "1. 1.~1. 5." in monthly and "1. 27.~1. 31." in monthly  # 그 달의 날만


def test_the_comparison_goes_into_the_dark_box_with_its_condition(monthly):
    dark = monthly.split('<div class="dark box">')[1].split('<div class="asides">')[0]
    assert "다시 재 본 값" in dark and "지어낸 비교 · 시연 결과" in dark
    assert settings().palettes[1].dark_accent in dark
    assert "최댓값" in monthly.split('<div class="dark box">')[0]


def test_only_unchecked_ideas_are_marked_as_from_ai(monthly):
    assert monthly.count("AI 제안") == 2  # 시사점과 과제 제안 하나
    done = month_sheet(month(insights_checked=True))
    assert body_of(PAGES.html(done, picture())).count("AI 제안") == 1
    assert "제안은 지어낸 의견이다." in monthly


def test_news_are_grouped_by_field_in_the_configured_order(monthly):
    fields = re.findall(r'<div class="group"><div class="field">([^<]+)', monthly)
    assert fields == ["차량", "궤도·토목"]


def test_a_week_without_news_says_so(monthly):
    assert "지어낸 소식 없음" not in monthly
    made = month()
    made.flow.weeks[1].lines, made.flow.weeks[2].lines[0].text.text = [], "  "
    page = body_of(PAGES.html(month_sheet(made), picture()))
    assert page.count('<div class="none">지어낸 소식 없음</div>') == 1
    assert "<b>13일</b>" not in page  # 글이 빈 줄은 날짜만 남지 않는다


def test_an_empty_month_is_still_eight_pages():
    empty = body_of(PAGES.html(month_sheet(type(month())(), sources=[], notes=[]), picture()))
    assert empty.count('<section class="p') == 8 and 'class="dark box"' not in empty


def test_a_month_without_a_dark_piece_or_notes_draws_no_empty_box():
    made = month()
    made.deep.dark, made.deep.notes = NoteBlock(id="dark"), []
    made.deep.diagrams = made.deep.diagrams[:1]
    page = body_of(PAGES.html(month_sheet(made), picture()))
    back = page.split('data-page="5"')[1].split('data-page="6"')[0]
    assert 'data-slot="deep.dark"' not in back and "<h3></h3>" not in back


# ── 분야마다 한 쪽 ───────────────────────────────────────
def _numbers(html):
    return re.findall(r'class="b ([a-z ]+)"', html)


def test_field_pages_follow_the_front_and_the_sources_come_last():
    week, month_ = (PAGES.html(field_sheet(k), picture()) for k in ("weekly", "monthly"))
    assert _numbers(week)[-4:] == ["fields", "fields", "fields", "list roomy"]
    order = ("fields.policy.summary", 'data-slot="proposals', 'data-slot="sources"')
    places = [month_.index(x) for x in order]
    assert places == sorted(places)  # 분야 → 시사점과 과제 제안 → 출처
    assert _numbers(month_)[-1] == "list roomy" and _numbers(month_).count("fields") == 3
    assert "→ 3쪽" in week and "자료 없음" in week and "찾은 곳" in week
    for part in ("summary", "figure", "main", "diagram", "others.o1", "elsewhere", "meaning"):
        assert f'data-slot="fields.track.{part}"' in week


def test_an_empty_field_prints_no_empty_boxes():
    page = PAGES.html(field_sheet(), picture()).split("fields.policy.summary")[1]
    page = page.split("</section>")[0]
    assert "card" not in page and "our box" not in page and 'class="line"' not in page


@pytest.mark.parametrize(("count", "made"), [
    (8, ["list roomy"]), (32, ["list tight"]), (38, ["list tight close"]),
    (60, ["list tight", "list tight"]),
])  # fmt: skip
def test_many_sources_are_set_tighter_and_then_go_to_a_second_page(count, made):
    html = PAGES.html(field_sheet("monthly", count), picture())
    assert [x for x in _numbers(html) if x.startswith("list")] == made
    assert html.count("지어낸 기사") == count
    assert "읽기 전에" in html.rsplit("<section", 1)[1]


# ── 연구 칸과 쪽 아래 출처 (ADR 0150) ─────────────────────
def test_studies_stand_abroad_on_the_left_and_home_on_the_right():
    html = PAGES.html(study_sheet("monthly"), picture())
    box = html.split('<div class="studies', 1)[1].split('class="feet"', 1)[0]
    assert box.index("해외 최신 논문") < box.index("국내 연구")
    alone = study_sheet("monthly")
    home = {k: v.model_copy(update={"side": "home"}) for k, v in alone.studies.items()}
    html = PAGES.html(alone.model_copy(update={"studies": home}), picture())
    assert "studies box alone" in html and "해외 최신 논문" not in html


def test_only_the_new_shape_has_a_foot_and_its_own_name():
    for made in (field_sheet("weekly"), field_sheet("monthly"), sheet(), month_sheet()):
        body = PAGES.html(made, picture()).split("<body", 1)[1]
        assert not re.search(r"feet|studied|studies|class=\"frame", body)
    body = PAGES.html(study_sheet(), picture()).split("<body", 1)[1]
    assert " studied" in body and body.count('class="feet"') == len(study_sheet().feet)


def test_a_long_source_list_uses_the_closest_lines_on_both_pages():
    """촘촘한 모양으로도 두 쪽에 안 들면 줄 사이를 더 좁힌다. 한 건도 빠지지 않는다."""
    from rra.adapters.rendering._periodical_sources import SourceLines

    css = (CONFIG / "periodicals/pages.css").read_text(encoding="utf-8")
    lines = SourceLines(PAGES._fonts, css)
    short = [f"가상일보, 지어낸 제목 {n}, 2026. 12. 1." for n in range(90)]
    seen = {form: sizes for form, sizes in (lines.split(short[:n], "안내") for n in range(2, 90))}
    assert "tight close" in seen
    assert all(sum(lines.split(short[:n], "안내")[1]) == n for n in range(2, 90))


def test_the_foot_of_a_page_reads_down_and_a_full_page_is_closer():
    from rra.adapters.rendering import _periodical_html as html
    from rra.domain.models.periodical_sheet import SheetFoot

    def page(n):
        rows = [SheetFoot(number=i, text="가상일보") for i in range(1, n + 1)]
        return html.page(field_sheet().model_copy(update={"feet": {4: rows}}), 4, "글")

    assert " full" not in page(html.FULL - 1) and " full" in page(html.FULL)
