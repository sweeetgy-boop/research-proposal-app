"""수를 잇지도 깎지도 않고, 뺀 것은 알린다 (ADR 0135 의 원칙 셋) — 한 모양에 시험 하나.

섞인 모양은 `test_source_numbers.py` 가 무작위로 만들어 본다. 글은 모두 지어낸 것이다.
"""

from __future__ import annotations

import random

import pytest

from rra.adapters.parsing import _source_pdf as geo
from rra.adapters.parsing import source_pdf
from tests.adapters.test_source_formats import BODY, old_hangul, wp
from tests.adapters.test_source_pdf_shapes import LONG, Paper, cells
from tests.adapters.test_source_shapes import (
    PIC,
    SUPER,
    drawing,
    hx,
    para,
    picture,
    run,
    t,
    table,
    texts,
    told,
    word,
)  # fmt: skip
from tests.tools.sample_reports import docx, hwp


# ── PDF: 줄·문단 ───────────────────────────────────────────
@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("막힘이 나온 역은 모두 12.", "5개 역에서는 고친 뒤에도 막힘이 다시 나왔다."),
        ("조사 기간: 2023. 5.", "7개 역을 골라 살폈다."),
        ("1.", "2024년 고장 실적을 정리하면 다음과 같다"),
        ("범위는 3 -", "5 이다"),
    ],
)
def test_numbers_of_two_paragraphs_stay_apart(first, second):
    paper = Paper()
    paper.body()
    paper.lines(300, [first, second])
    assert texts(paper.read().doc)[1:] == [first, second]


def test_notes_that_end_with_a_year_stay_apart():
    paper = Paper()
    paper.body()
    paper.page.draw_line((71, 700), (200, 700))
    paper.lines(715, [f"{n} 자료: 지어낸 통계연보 {2022 + n}" for n in (1, 2, 3)], 71, 8.5, 12)
    notes = [a.text for a in paper.read().doc.asides if a.kind == "footnote"]
    assert notes == [f"{n} 자료: 지어낸 통계연보 {2022 + n}" for n in (1, 2, 3)]


def test_dates_in_one_cell_stay_apart():
    paper = Paper()
    paper.body()
    paper.grid(260, [["기간", "값"], ["2024. 3.\n2024. 5.", "10"]], wide=60, high=40)
    found = paper.read()
    assert cells(found) == [[["기간", "값"], ["2024. 3.\n2024. 5.", "10"]]]


def test_joined_number_is_always_told():
    """줄 끝의 빈칸을 남기는 파일이어도, 이은 수는 알린다."""
    paper = Paper()
    paper.lines(120, LONG * 3)
    paper.lines(240, [LONG[0][:-1] + " 모두 1,234,", "567건이었다."])
    found = paper.read().doc
    assert "1,234,567건" in " ".join(texts(found)) and told(found)["split_number"] == 1


@pytest.mark.parametrize(("spaced", "cut"), [(0, False), (1, False), (2, True), (5, True)])
def test_line_ends_are_word_ends_unless_the_file_keeps_spaces(spaced, cut):
    """줄 열하나(이음 열)에서 빈칸을 남긴 줄이 다섯에 하나는 되어야 빈칸을 남기는 파일이다."""
    paper = Paper()
    line = LONG[0].strip()
    paper.lines(120, [line + (" " if n < spaced else "") for n in range(11)])
    text = " ".join(texts(paper.read().doc))
    assert (line[-3:] + line[:3] in text) is cut


def test_number_that_goes_on_in_a_line_set_further_in():
    paper = Paper()
    paper.lines(120, [LONG[0] + "모두 1,234,"])
    paper.text(100, 140, "567건이었다.")
    found = paper.read().doc
    assert texts(found) == [LONG[0] + "모두 1,234,567건이었다."]
    assert told(found) == {"split_number": 1}


def test_number_that_may_be_cut_by_the_end_of_a_page():
    paper = Paper()
    paper.lines(720, [LONG[0], LONG[1][:-6] + " 19"])
    paper.new()
    paper.lines(100, ["92. 다음 줄은 목록처럼 보인다", *LONG])
    found = paper.read().doc
    assert "19 " in " ".join(texts(found)) and told(found)["split_number"] == 1


def draw(paper: Paper, y: float, *parts: tuple[str, float, float], x: float = 71) -> None:
    """(글, 크기, 올린 만큼) 을 이어 쓴다."""
    for text, size, up in parts:
        x = paper.text(x, y - up, text, size)


def test_note_mark_is_taken_out_by_its_place():
    paper = Paper()
    paper.body()
    draw(
        paper, 300, ("오차는 10", 11, 0), ("-2", 6.5, 4.5), (" 이고 총량은 10", 11, 0),
        ("12", 6.5, 4.5), (" 이며 조사", 11, 0), ("2", 6.5, 4.5), (" 결과이다", 11, 0),
    )  # fmt: skip
    paper.page.draw_line((71, 700), (200, 700))
    paper.lines(715, ["1 첫째 각주의 글이다", "2 둘째 각주의 글이다"], 71, 8.5, 12)
    assert texts(paper.read().doc)[1] == "오차는 10⁻² 이고 총량은 10¹² 이며 조사 결과이다"


def test_exponent_longer_than_its_base():
    paper = Paper()
    paper.body()
    draw(paper, 300, ("10", 11, 0), ("-12", 6.5, 4.5))
    assert "10⁻¹²" in texts(paper.read().doc)[1]
    letter = {"font": "body", "flags": 0}
    spans = [
        {**letter, "text": "10", "size": 11, "origin": (0, 100), "bbox": (0, 90, 12, 102)},
        {**letter, "text": "-12", "size": 6.5, "origin": (12, 95), "bbox": (12, 89, 22, 96)},
    ]
    line = geo.read_line({"spans": spans}, 0, 595, 842)
    assert (line.text, line.size, line.base) == ("10⁻¹²", 11, 100)  # 글자가 많은 쪽이 첨자다


@pytest.mark.parametrize(("big", "small"), [(24, 10), (24, 13), (20, 14)])
def test_small_number_beside_a_big_one_is_not_a_script(big, small):
    paper = Paper()
    paper.body()
    draw(paper, 300, ("고장 87", big, 0), ("2024", small, 8))
    found = paper.read().doc
    text = " ".join(texts(found)[1:])
    assert "87 2024" in text and "²" not in text and told(found)["split_number"] == 1


@pytest.mark.parametrize(("words", "script"), [("a" * 12, True), ("a" * 13, False)])
def test_long_raised_words_are_not_a_script(words, script):
    """따로 놓인 작은 글이 열두 자를 넘으면 첨자가 아니라 곁에 적은 글이다."""
    main = geo.Line("막힘 x", (0, 100, 30, 111), 11, False, 109.0, tail=(11, 109.0))
    small = geo.Line(words, (30, 98, 60, 105), 6.5, False, 104.5, head=(6.5, 104.5))
    assert len(geo.attach_scripts([main, small])) == 2 - script


def test_first_line_of_the_body_is_not_a_header():
    paper = Paper()
    for n in range(6):
        if n:
            paper.new()
        paper.text(300, 60, "지어낸 보고서 머리", 9)
        paper.text(71, 95, f"합계 1,{200 + n * 37}")
        paper.body()
    found = paper.read().doc
    assert [x for x in texts(found) if x.startswith("합계")] == [
        f"합계 1,{200 + n * 37}" for n in range(6)
    ]
    assert {a.text for a in found.asides} == {"지어낸 보고서 머리"}


# ── PDF: 칸·겹친 글·선 없는 표 ─────────────────────────────
def test_number_wider_than_its_cell_stays_whole():
    paper = Paper()
    paper.body()
    paper.grid(260, [["금액", "비율"], ["1,234,567,890", "3.2"], ["2,345", "4.5"]], wide=52)
    found = paper.read()
    assert cells(found) == [[["금액", "비율"], ["1,234,567,890", "3.2"], ["2,345", "4.5"]]]
    assert told(found.doc) == {"cell_overflow": 1}


def test_number_that_spills_over_the_left_line_of_its_cell():
    paper = Paper()
    paper.body()
    paper.grid(260, [["", "금액"], ["", ""]], wide=60)
    paper.text(186 - paper.face.text_length("1,234,567,890", 10), 297, "1,234,567,890", 10)
    found = paper.read()
    assert cells(found) == [[["", "금액"], ["", "1,234,567,890"]]]
    assert told(found.doc) == {"cell_overflow": 1}


def test_numbers_that_almost_touch_across_a_line_stay_in_their_cells():
    paper = Paper()
    paper.body()
    paper.grid(260, [["가", "나"], ["", ""]], wide=60)
    paper.text(130.2 - paper.face.text_length("1,234", 10), 297, "1,234", 10)
    paper.text(131.7, 297, "5,678", 10)
    assert cells(paper.read()) == [[["가", "나"], ["1,234", "5,678"]]]
    # 파일이 두 수를 한 줄로 적었어도 — 빈칸 없이 자리만 벌어져 있다
    chars = [{"c": c, "bbox": (5 * n + 2 * (n > 2), 0, 5 * n + 5 + 2 * (n > 2), 10)}
             for n, c in enumerate("123456")]  # fmt: skip
    line = {"dir": (1, 0), "spans": [{"size": 10, "chars": chars}]}
    boxes = [((0, 0, 16, 10), []), ((16, 0, 32, 10), [])]
    parts, over = source_pdf._split(line, [((0, 0, 32, 10), boxes)])
    assert ["".join(c["c"] for s in p["spans"] for c in s["chars"]) for p in parts.values()] == [
        "123",
        "456",
    ]
    assert over == 0


@pytest.mark.parametrize("shift", [0.0, 0.3])
def test_text_printed_twice_is_read_once(shift):
    paper = Paper()
    paper.body()
    for n in range(3):
        paper.text(71 + n * shift, 300 + n * shift, "막힘 1,234건이다")
    paper.grid(400, [["연도", "건수"], ["2023", "1,234"]])
    for n in range(2):
        paper.text(176 + n * shift, 437, "1,234", 10)
    found = paper.read()
    assert texts(found.doc)[1] == "막힘 1,234건이다"
    assert cells(found) == [[["연도", "건수"], ["2023", "1,234"]]]


def test_text_that_really_repeats_is_kept():
    paper = Paper()
    paper.body()
    paper.text(71, 300, "11 11 1,111 111 11")
    paper.lines(320, ["5,555건", "5,555건"], step=16)
    paper.grid(400, [["11", "11", "11"], ["11", "11", "11"]], wide=20, high=22)
    found = paper.read()
    assert "11 11 1,111 111 11" in " ".join(texts(found.doc))
    assert " ".join(texts(found.doc)).count("5,555건") == 2
    assert cells(found) == [[["11"] * 3] * 2]


@pytest.mark.parametrize("times", [1, 3])
def test_long_table_without_lines_is_read_row_by_row(times):
    paper = Paper()
    paper.body(times=times)
    for n in range(12):  # 본문이 많은 쪽이든 표뿐인 쪽이든 같다
        paper.text(90, 300 + n * 18, f"노선 {n + 1}호 막힘")
        paper.text(380, 300 + n * 18, f"{n * 137 % 900 + 100}건 증가")
    found = paper.read().doc
    assert texts(found)[1:] == [
        f"노선 {n + 1}호 막힘 {n * 137 % 900 + 100}건 증가" for n in range(12)
    ]
    assert [(x.kind, x.reason, x.page) for x in found.lost] == [("table", "not_found", 1)]


def test_end_of_two_columns_with_a_short_right_side():
    """오른쪽 단이 몇 줄뿐이어도 단의 너비를 채운 글이면 두 단이다."""
    paper = Paper()
    line = "점검 기록을 모아 막힌 자리를 가려 본다 "
    paper.lines(120, [f"{line}{n}" for n in range(100, 120)], 60, 10)
    paper.lines(120, [f"{line}{n}" for n in range(120, 126)], 310, 10)
    text = " ".join(texts(paper.read().doc))
    assert [text.index(str(n)) for n in range(100, 126)] == sorted(
        text.index(str(n)) for n in range(100, 126)
    )


def test_small_picture_between_numbers():
    paper = Paper()
    paper.body()
    x = paper.text(71, 300, "값은 12")
    paper.image((x, 291, x + 9, 300), picture())
    paper.text(x + 9, 300, "34 이다")
    found = paper.read().doc
    assert texts(found)[1] == "값은 12 34 이다" and told(found) == {"small_pictures": 1}


# ── PDF: 글자가 있는데 스캔으로 보지 않는다 ────────────────
def test_pages_of_scattered_dots_are_not_outlined_letters():
    made = random.Random(3)
    paper = Paper()
    for n in range(4):
        if n:
            paper.new()
        paper.text(71, 120, f"부록 {n + 1} 흩어진 점", 14)
        for _ in range(300):
            spot = 80 + made.random() * 430, 150 + made.random() * 550
            paper.page.draw_circle(spot, 2.2, fill=(0, 0, 1), color=None, width=0)
        paper.text(71, 740, "가로축은 연도이고 세로축은 막힌 건수이다")
    found = paper.read().doc
    assert sum(b.kind == "figure" for b in found.blocks) == 4 and not told(found)


def test_album_of_photos_with_short_words():
    paper = Paper()
    for n in range(4):
        if n:
            paper.new()
        for top, words in ((100, f"현장 전경 {n}"), (440, f"배수로 {n}")):
            paper.image((60, top, 535, top + 317), picture(300 + n, 200))
            paper.text(200, top + 330, words)
    paper.new()
    paper.body()
    found = paper.read().doc
    assert sum(b.kind == "figure" for b in found.blocks) == 8
    assert {f"현장 전경 {n}" for n in range(4)} <= set(texts(found))


# ── DOCX ───────────────────────────────────────────────────
FOLD = '<mc:AlternateContent><mc:Choice Requires="x">{0}</mc:Choice><mc:Fallback>{0}</mc:Fallback>'


def between(*middle: str) -> str:
    return f"<w:p>{run('값은 12')}{''.join(middle)}{run('34 이다')}</w:p>"


@pytest.mark.parametrize("size", [90_000, 1_700_000])
def test_docx_picture_between_numbers(size):
    found = word(wp(BODY) + between(drawing(cx=size).replace('cy="1000000"', f'cy="{size}"'))).doc
    assert texts(found) == [BODY, "값은 12 34 이다"]
    small = size < 100_000
    assert told(found) == ({"small_pictures": 1} if small else {})
    assert sum(b.kind == "figure" for b in found.blocks) == (not small)


@pytest.mark.parametrize("kind", ["page", "column", "textWrapping"])
def test_docx_breaks_between_numbers(kind):
    found = word(between(f'<w:r><w:br w:type="{kind}"/></w:r>')).doc
    assert " ".join(texts(found)).split() == ["값은", "12", "34", "이다"]


def test_docx_deleted_and_hidden_text_between_numbers():
    gone = "<w:del><w:r><w:delText>9</w:delText></w:r></w:del>"
    found = word(between(gone) + between(run("9", "<w:vanish/>"))).doc
    assert texts(found) == ["값은 12 34 이다"] * 2
    assert told(found) == {"split_number": 2, "hidden_text": 1}


def test_docx_text_under_a_merged_cell_is_told():
    def cell(merge: str, inner: str) -> str:
        return f"<w:tc><w:tcPr>{merge}</w:tcPr>{inner}</w:tc>"

    first = cell('<w:vMerge w:val="restart"/>', wp("가")) + cell("", wp("1"))
    for under, more in ((wp("숨은 99"), {"hidden_text": 1}), ("<w:p/>", {})):
        second = cell("<w:vMerge/>", under) + cell("", wp("2"))
        found = word(f"<w:tbl><w:tr>{first}</w:tr><w:tr>{second}</w:tr></w:tbl>{wp(BODY)}").doc
        assert told(found) == more


def test_docx_raised_by_position():
    raised = '<w:position w:val="8"/><w:sz w:val="14"/>'
    found = word(f"<w:p>{run('농도 10')}{run('6', raised)}{run(' 개')}</w:p>").doc
    assert texts(found) == ["농도 10⁶ 개"]


def test_docx_only_one_of_two_versions_is_read():
    end = "</mc:AlternateContent>"
    inline = f"<w:p>{run('앞 ')}{FOLD.format(run('1,234건'))}{end}{run(' 뒤')}</w:p>"
    assert texts(word(inline + FOLD.format(wp("덩이 77건")) + end).doc) == [
        "앞 1,234건 뒤",
        "덩이 77건",
    ]


def test_docx_notes_are_read_like_the_body():
    note = (
        f"<w:p>{run('각주 값은 10')}{run('6', SUPER)}<w:r><w:t> </w:t><w:noBreakHyphen/></w:r>"
        f"{run('5.2')}{run('숨은 9', '<w:vanish/>')}<w:r><w:tab/></w:r>{run('77')}</w:p>"
    )
    for kind in ("footnote", "endnote"):
        part = (
            f'<w:{kind}s xmlns:w="{docx.W}"><w:{kind} w:id="2">{note}{table([wp("칸 5")])}'
            f"</w:{kind}></w:{kind}s>"
        )
        body = f'<w:p>{run("고장")}<w:r><w:{kind}Reference w:id="2"/></w:r>{run("이다")}</w:p>'
        found = word(body, **{f"{kind}s": part}).doc
        assert texts(found) == ["고장이다"]
        (aside,) = found.asides
        assert aside.text.split() == ["각주", "값은", "10⁶", "-5.2", "77", "칸", "5"]
        assert told(found) == {"hidden_text": 1}


# ── HWPX·HWP ───────────────────────────────────────────────
@pytest.mark.parametrize("wide", [1200, 9000])
def test_hwpx_picture_between_numbers(wide):
    pic = PIC.format("").replace('width="9000" height="5000"', f'width="{wide}" height="{wide}"')
    found = hx(para(t(BODY)) + para(t("값은 12") + pic + t("34 이다")), media=picture()).doc
    assert texts(found) == [BODY, "값은 12 34 이다"]
    assert told(found) == ({"small_pictures": 1} if wide == 1200 else {})


def test_hwpx_deletions_inside_one_another():
    def mark(kind: str, n: int) -> str:
        return f'<hp:delete{kind} Id="{n}" TcId="{n}"/>'

    text = f"가{mark('Begin', 1)}나{mark('Begin', 2)}다{mark('End', 2)}라{mark('End', 1)}마"
    assert texts(hx(para(t(text))).doc) == ["가마"]


def test_hwpx_shapes_in_a_group_are_told():
    shapes = "<hp:rect/><hp:ellipse/></hp:container>"
    for inside, lost, more in (("", ["drawing"], {}), (PIC.format(""), [], {"loose_shapes": 1})):
        group = f"<hp:container>{inside}{shapes}"
        body = para(t("값은 12") + group + t("34 이다")) + para(t(BODY))
        found = hx(body, media=picture()).doc
        assert texts(found) == ["값은 12 34 이다", BODY]
        assert [x.reason for x in found.lost] == lost and told(found) == more


def test_hwp_shape_between_numbers():
    shape = hwp.record("ctrl", 1, hwp._object("gso ", 1000, 1000))
    text = hwp._utf("값은 12") + hwp._inline(11, "gso ") + hwp._utf("34 이다")
    found = old_hangul(hwp._para(0, text, controls=shape), hwp._para(0, hwp._utf(BODY)))
    assert texts(found) == ["값은 12 34 이다", BODY]
