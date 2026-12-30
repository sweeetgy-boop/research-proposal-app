"""PDF 에서 값이 바뀌거나 말없이 빠지기 쉬운 모양 (ADR 0135) — 글은 모두 지어낸 것이다.

PyMuPDF 판에 따라 결과가 달라지지 않아야 한다(잠금·운영·개발 판이 서로 다르다).
"""

from __future__ import annotations

import io

import pytest
from PIL import Image

from rra.domain.models.source_doc import SourceRead
from tests.adapters.test_source_reader import read, why
from tests.adapters.test_source_shapes import picture, red, texts, told
from tests.tools.sample_reports.pdf import FONT_FILE

LONG = (
    "점검 기록을 모아 막힘이 잦은 자리를 가려내고 그 까닭을 하나씩 따져 보았으며 그 결과를 ",
    "표로 정리하여 다음 장에서 다루고 이어지는 절에서는 고친 뒤의 변화를 견주어 보기로 한다. ",
)


class Paper:
    """글꼴 하나로 자리를 정해 쓰는 PDF."""

    def __init__(self, *sizes: tuple[int, int]):
        import pymupdf

        self.mu = pymupdf
        self.doc = pymupdf.open()
        self.face = pymupdf.Font(fontfile=str(FONT_FILE))
        for size in sizes or ((595, 842),):
            self.new(*size)

    def new(self, wide: int = 595, high: int = 842) -> Paper:
        self.page = self.doc.new_page(width=wide, height=high)
        self.page.insert_font(fontname="body", fontfile=str(FONT_FILE))
        return self

    def text(self, x: float, y: float, text: str, size: float = 11, **more) -> float:
        self.page.insert_text((x, y), text, fontname="body", fontsize=size, **more)
        return x + self.face.text_length(text, size)

    def lines(self, y: float, lines, x: float = 71, size: float = 11, step: float = 20) -> float:
        for line in lines:
            self.text(x, y, line, size)
            y += step
        return y

    def body(self, y: float = 120, times: int = 3) -> float:
        return self.lines(y, LONG * times)

    def grid(self, y: float, rows, x: float = 71, wide: float = 100, high: float = 22) -> float:
        for r, row in enumerate(rows):
            for k, text in enumerate(row):
                box = self.mu.Rect(
                    x + k * wide, y + r * high, x + (k + 1) * wide, y + (r + 1) * high
                )
                self.page.draw_rect(box, width=0.6)
                for n, line in enumerate(text.split("\n")):
                    self.text(box.x0 + 5, box.y0 + 15 + 13 * n, line, 10)
        return y + len(rows) * high

    def grid_up(self, x: float, y: float, rows, wide: float = 100, high: float = 22) -> None:
        """옆으로 눕혀 넣은 표 — 글이 아래에서 위로 간다."""
        for r, row in enumerate(rows):
            for k, text in enumerate(row):
                box = self.mu.Rect(
                    x + r * high, y - (k + 1) * wide, x + (r + 1) * high, y - k * wide
                )
                self.page.draw_rect(box, width=0.6)
                self.text(box.x0 + 15, box.y1 - 5, text, 10, rotate=90)

    def image(self, box, data: bytes, **more) -> None:
        self.page.insert_image(self.mu.Rect(*box), stream=data, **more)

    def read(self) -> SourceRead:
        return read("pdf", self.data())

    def data(self) -> bytes:
        return self.doc.tobytes(deflate=True)


def cells(found: SourceRead) -> list[list[list[str]]]:
    out = []
    for block in found.doc.blocks:
        if block.table:
            made = [[""] * block.table.cols for _ in range(block.table.rows)]
            for cell in block.table.cells:
                made[cell.row][cell.col] = cell.text
            out.append(made)
    return out


def kinds(found: SourceRead) -> list[str]:
    return [b.kind for b in found.doc.blocks]


# ── 수 ─────────────────────────────────────────────────────
def test_scripts_do_not_change_the_number():
    paper = Paper()
    paper.body()
    x = paper.text(71, 300, "농도는 10")
    x = paper.text(x, 295, "6", 6.5)
    x = paper.text(x, 300, " 개이고 물은 H")
    x = paper.text(x, 302, "2", 6.5)
    x = paper.text(x, 300, "O, 속도는 10")
    x = paper.text(x, 295, "-3", 6.5)
    paper.text(x, 300, " 이다.")
    assert "농도는 10⁶ 개이고 물은 H₂O, 속도는 10⁻³ 이다." in texts(paper.read().doc)[-1]


def test_script_in_a_cell():
    paper = Paper()
    paper.body()
    paper.grid(260, [["항목", "값"], ["농도", "10"]])
    paper.text(71 + 100 + 5 + paper.face.text_length("10", 10), 260 + 22 + 11, "6", 6)
    assert cells(paper.read()) == [[["항목", "값"], ["농도", "10⁶"]]]


@pytest.mark.parametrize("noted", [True, False])
def test_note_mark_leaves_the_body_only_when_the_note_is_there(noted):
    paper = Paper()
    paper.body(120, 6)
    x = paper.text(71, 400, "고장은 34건")
    x = paper.text(x, 395, "1)", 6.5)
    x = paper.text(x, 400, " 이고 넓이는 25 m")
    x = paper.text(x, 395, "2", 6.5)
    paper.text(x, 400, " 이다.")
    if noted:
        paper.text(71, 700, "1) 지어낸 값이다.", 8)
        paper.text(71, 712, "2) 이 번호는 본문의 넓이와 관계가 없다.", 8)
    found = paper.read().doc
    line = next(x for x in texts(found) if "고장은" in x)
    assert ("34건 이고" if noted else "34건¹⁾ 이고") in line and "25 m² 이다" in line
    assert len([a for a in found.asides if a.kind == "footnote"]) == 2 * noted


def test_number_cut_by_the_end_of_a_line():
    paper = Paper()
    paper.lines(
        150,
        [
            "전체 고장 건수는 해마다 줄어 마지막 해에는 앞선 해보다 크게 낮은 수준인 약 1,234,",
            "567건이었고 줄어든 비율은 앞의 해와 견주어 볼 때 가장 큰 폭으로 나타난 것이었고 3.",
            "2%였으며 고친 뒤의 변화를 견주어 보면 다음 해에도 같은 흐름이 이어질 것으로 보았다.",
        ],
    )
    paper.grid(
        260, [["연도", "값"], ["2023", "1,234,\n567"], ["2024", "-12.\n5"]], high=40, wide=48
    )
    found = paper.read()
    # "-12." 과 "5" 는 한 수인지 알 수 없어 갈라 둔다
    assert "약 1,234,567건" in texts(found.doc)[0] and "것이었고 3.2%였으며" in texts(found.doc)[0]
    assert cells(found) == [[["연도", "값"], ["2023", "1,234,567"], ["2024", "-12.\n5"]]]
    assert told(found.doc)["split_number"] >= 3


def test_words_cut_by_the_end_of_a_line_when_the_file_keeps_spaces():
    """줄 끝의 빈칸을 남기는 파일이면, 빈칸 없이 끝난 줄은 낱말 가운데다."""
    paper = Paper()
    first, second = LONG[0], LONG[1].replace("보기로 한다. ", "보기로 하였고 ")
    paper.lines(150, [first, second, first, second, first + "정", "리하였다."])
    assert texts(paper.read().doc)[0].endswith("그 결과를 정리하였다.")


# ── 방향 ───────────────────────────────────────────────────
def test_table_laid_on_its_side():
    paper = Paper()
    paper.body()
    paper.new()
    paper.text(100, 700, "<표 4-1> 노선별 건수", rotate=90)
    paper.grid_up(110, 700, [["노선", "건수"], ["1", "1,034"], ["2", "5,078"]])
    paper.new().body()
    found = paper.read()
    assert cells(found) == [[["노선", "건수"], ["1", "1,034"], ["2", "5,078"]]]
    assert [(b.kind, b.page) for b in found.doc.blocks][1:3] == [("caption", 2), ("table", 2)]
    assert not found.doc.lost and not found.doc.issues


def test_text_going_up_and_down_is_read():
    paper = Paper()
    paper.body()
    paper.new()
    for n, line in enumerate(LONG):
        paper.text(200 + 20 * n, 700, line, rotate=90)
    paper.new()
    for n, line in enumerate(LONG):
        paper.text(400 - 20 * n, 100, line, rotate=270)
    want = "".join(LONG).strip()
    assert [(b.text, b.page) for b in paper.read().doc.blocks][1:] == [(want, 2), (want, 3)]


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_page_shown_turned(turn):
    """보여 줄 때 돌리는 쪽 — 글자는 파일에 적힌 방향으로 읽으면 된다."""
    paper = Paper()
    y = paper.body()
    paper.grid(y, [["연도", "건수"], ["2024", "12"]])
    plain = [(b.kind, b.text) for b in paper.read().doc.blocks]
    paper.page.set_rotation(turn)
    again = paper.read()
    assert [(b.kind, b.text) for b in again.doc.blocks] == plain
    assert cells(again) == [[["연도", "건수"], ["2024", "12"]]]


def test_slanted_text_is_told():
    paper = Paper()
    paper.body()
    spot = paper.mu.Point(200, 500)
    paper.text(200, 500, "비스듬한 글 9건", 20, morph=(spot, paper.mu.Matrix(30)))
    found = paper.read().doc
    assert "비스듬한" not in " ".join(texts(found)) and told(found) == {"tilted_text": 1}


# ── 머리말 ─────────────────────────────────────────────────
def test_chapter_names_at_the_top_are_not_a_header():
    paper = Paper()
    for n, name in enumerate(("서론", "현황", "분석", "결론"), 1):
        if n > 1:
            paper.new()
        paper.text(240, 95, f"제 {n} 장 {name}", 20)
        paper.body(200)
    found = paper.read().doc
    heads = [b.text for b in found.blocks if b.kind == "heading"]
    assert heads == ["제 1 장 서론", "제 2 장 현황", "제 3 장 분석", "제 4 장 결론"]


def test_small_print_at_the_bottom_is_not_a_note():
    paper = Paper()
    paper.body(120, 6)
    paper.text(71, 600, "12 개 역사에서 막힘 34건이 나왔다", 9)
    paper.text(71, 614, "3 개 역사는 결과가 없었다", 9)
    found = paper.read().doc
    assert not found.asides and "12 개 역사에서" in " ".join(texts(found))


# ── 표 ─────────────────────────────────────────────────────
HEAD = ["연도", "건수"]


def two_pages(first, second, y: float = 600, wide: float = 100) -> SourceRead:
    paper = Paper()
    paper.body(120, 5)
    paper.grid(y, first)
    paper.new()
    y = paper.grid(80, second, wide=wide)
    paper.body(y + 30, 14)  # 본문이 쪽 아래까지 간다
    return paper.read()


def test_unrelated_tables_on_two_pages_stay_apart():
    found = two_pages([HEAD, ["2023", "11"]], [["부위", "길이"], ["가", "3.5"]], y=400)
    assert len(cells(found)) == 2
    found = two_pages([HEAD, ["2023", "11"]], [["부위", "길이"], ["가", "3.5"]], y=640)
    assert len(cells(found)) == 2  # 앞 표가 끝까지 찼어도 새 머리 행이다


def test_table_that_goes_on():
    full = [HEAD, *([str(2000 + n), str(n)] for n in range(8))]
    rest = [["2008", "8"], ["2009", "9"]]
    assert cells(two_pages(full, rest, y=540)) == [full + rest]
    assert cells(two_pages(full, [HEAD, *rest], y=540)) == [full + rest]  # 되풀이된 머리 행
    assert len(cells(two_pages(full, rest, y=540, wide=140))) == 2  # 세로줄이 다르다


def test_caption_belongs_to_the_nearer_table():
    paper = Paper()
    paper.body()
    y = paper.grid(260, [HEAD, ["2023", "11"]])
    paper.text(100, y + 14, "<표 1> 첫 표의 제목")
    paper.grid(y + 50, [["부위", "길이"], ["가", "3"]])
    found = paper.read().doc
    one, two = (b for b in found.blocks if b.table)
    assert one.caption and not two.caption


# ── 두 단 ──────────────────────────────────────────────────
def test_two_columns_with_things_across():
    paper = Paper()
    for side, x in (("왼쪽", 60), ("오른쪽", 320)):
        for top, name in ((120, "위"), (480, "아래")):
            for n in range(11):
                paper.text(x, top + 18 * n, f"{name} {side} 단의 {n}번째 줄이고 이어진다")
    paper.text(100, 400, "2. 두 단을 모두 가로지르는 아주 긴 절의 제목이 여기에 놓였다", 15)
    paper.grid(420, [["가로", "지르는", "넓은", "표 12"]], x=60, wide=118)
    found = paper.read()
    whole = " ".join(b.text or "표" for b in found.doc.blocks)
    order = [
        "위 왼쪽 단의 0", "위 왼쪽 단의 10", "위 오른쪽 단의 0", "위 오른쪽 단의 10",
        "두 단을 모두",
        "표", "아래 왼쪽 단의 0", "아래 왼쪽 단의 10", "아래 오른쪽 단의 0",
    ]  # fmt: skip
    at = [whole.index(x) for x in order if x != "표"]
    assert at == sorted(at) and kinds(found).count("table") == 1


def test_contents_with_page_numbers_far_right_is_not_two_columns():
    paper = Paper()
    for n in range(14):
        paper.text(71, 150 + 24 * n, f"{n + 1}. 지어낸 절의 이름")
        paper.text(500, 150 + 24 * n, str(n + 1))
    found = paper.read().doc
    whole = " ".join([*texts(found), *(a.text for a in found.asides)])
    assert not found.lost  # 선 없는 표가 아니다
    assert "지어낸 절의 이름 1 " in whole and whole.endswith("지어낸 절의 이름 14")


# ── 읽을 수 없는 쪽 ────────────────────────────────────────
def letter(seed: int, wide: int = 24, high: int = 24) -> bytes:
    made = Image.effect_noise((wide, high), 60 + seed % 7).convert("L")
    out = io.BytesIO()
    made.save(out, "PNG")
    return out.getvalue()


def letters(paper: Paper, rows: int, wide: float = 11, top: float = 100) -> None:
    """글자 하나하나가 작은 그림인 쪽 — 한/글이 만든 PDF 에 있는 모양."""
    for r in range(rows):
        for k in range(int(440 / (wide + 1))):
            x, y = 72 + (wide + 1) * k, top + 20 * r
            paper.image((x, y, x + wide, y + 11), letter(r * 50 + k))


def test_text_made_of_small_pictures_is_refused():
    paper = Paper()
    letters(paper, 20)
    for _ in range(2):
        letters(paper.new(), 20)
    assert why("pdf", paper.data()) == "scanned"


def test_lines_made_of_pictures_are_refused_too():
    """글자가 아니라 한 줄·한 구절이 그림 한 장인 것 — 14pt 를 넘어 그림으로 셀 수 있다."""
    paper = Paper()
    for page in range(3):
        if page:
            paper.new()
        for r in range(26):
            y = 90 + 25 * r
            paper.image((72, y, 520, y + 18), letter(r + 40 * page, 200, 9))
    assert why("pdf", paper.data()) == "scanned"


def test_paragraphs_made_of_pictures_are_refused_too():
    paper = Paper()
    for page in range(3):
        if page:
            paper.new()
        for r in range(12):
            y = 90 + 52 * r
            paper.image((72, y, 400, y + 38), letter(r + 40 * page, 200, 20))
    assert why("pdf", paper.data()) == "scanned"


def test_some_pages_made_of_small_pictures_are_told():
    paper = Paper()
    paper.body()
    letters(paper.new(), 20)
    paper.new().body()
    paper.new().body()
    found = paper.read().doc
    issue = next(i for i in found.issues if i.code == "scanned_pages")
    assert issue.pages == [2] and "figure" not in {b.kind for b in found.blocks}


def test_a_few_lines_of_small_pictures_are_told():
    paper = Paper()
    paper.body(120, 4)
    letters(paper, 5, top=500)
    found = paper.read().doc
    assert "scanned_pages" in told(found) and len(texts(found)) >= 1


def test_small_pieces_with_a_title_are_one_figure():
    paper = Paper()
    paper.body()
    for r in range(6):
        for k in range(10):
            paper.image((150 + 25 * k, 300 + 25 * r, 175 + 25 * k, 325 + 25 * r), letter(r * 9 + k))
    paper.text(200, 470, "[그림 1] 조각으로 저장된 그림")
    found = paper.read()
    assert kinds(found).count("figure") == 1 and "scanned_pages" not in told(found.doc)


def test_small_pictures_left_out_are_counted():
    paper = Paper()
    paper.body(120, 10)
    for n in range(9):
        paper.image((80 + 50 * n, 600, 98 + 50 * n, 618), letter(n))
    assert told(paper.read().doc) == {"small_pictures": 9}


def strips(paper: Paper) -> None:
    for n in range(20):
        paper.image((0, 42.1 * n, 595, 42.1 * (n + 1)), letter(n, 60, 4))


def test_scan_stored_in_strips():
    paper = Paper()
    paper.body()
    strips(paper.new())
    paper.text(71, 50, "디지털로 찍은 머리말 — 지어낸 시설 점검 기록 보고서", 9)
    paper.new().body()
    issue = next(i for i in paper.read().doc.issues if i.code == "scanned_pages")
    assert issue.pages == [2]


def test_hidden_text_over_a_scan_is_not_text():
    paper = Paper()
    for page in range(2):
        if page:
            paper.new()
        paper.image((0, 0, 595, 842), picture(300, 420))
        for n in range(8):
            paper.text(71, 150 + 20 * n, "잘못 읽힌 글 l,234건 전체 건수", render_mode=3)
    assert why("pdf", paper.data()) == "scanned"


def test_hidden_text_on_a_normal_page_is_told():
    paper = Paper()
    paper.body()
    paper.text(71, 400, "보이지 않는 글 999건", render_mode=3)
    found = paper.read().doc
    assert "999" not in " ".join(texts(found)) and told(found) == {"hidden_text": 1}


@pytest.mark.parametrize("together", [True, False])
def test_letters_turned_into_outlines(together):
    paper = Paper()
    paper.body()
    paper.new()
    shape = paper.page.new_shape()
    for y in range(80, 760, 14):
        for x in range(70, 520, 9):
            shape.draw_bezier((x, y), (x + 3, y - 8), (x + 6, y + 2), (x + 7, y - 6))
        if not together:
            shape.finish(color=None, fill=(0, 0, 0))
    if together:
        shape.finish(color=None, fill=(0, 0, 0))
    shape.commit()
    paper.new().body()
    issue = next(i for i in paper.read().doc.issues if i.code == "scanned_pages")
    assert issue.pages == [2]


# ── 그림 ───────────────────────────────────────────────────
def test_backdrop_is_not_a_figure():
    paper = Paper()
    paper.image((0, 0, 595, 842), picture(300, 420))
    paper.body(120, 6)
    found = paper.read()
    assert kinds(found) == ["paragraph"] * len(kinds(found)) and not found.images


def test_a_file_of_pictures_only_is_told():
    """그림이 쪽을 다 덮지 않고 쪽번호만 읽힌다."""
    paper = Paper((595, 842), (595, 842), (595, 842))
    for n, page in enumerate(paper.doc, 1):
        paper.page = page
        paper.image((150, 300, 350, 400), picture(200, 100, (0, 0, 30 * n, 30)))
        page.insert_font(fontname="body", fontfile=str(FONT_FILE))
        paper.text(290, 810, f"- {n} -", 9)
    found = paper.read()
    assert "no_body" in told(found.doc) and "글자를 찾지 못했습니다" in found.doc.issues[0].message
    assert set(kinds(found)) == {"figure"}


def test_figure_over_a_backdrop_is_kept():
    paper = Paper()
    paper.image((0, 0, 595, 842), picture(300, 420))
    paper.body()
    paper.image((150, 300, 350, 400), picture())
    found = paper.read()
    assert kinds(found).count("figure") == 1 and next(iter(found.images.values())).width == 200


def test_picture_inside_a_table_is_kept():
    paper = Paper()
    paper.body()
    paper.grid(260, [["부위", "모습"], ["가", ""]], high=80)
    paper.image((180, 345, 260, 415), picture())
    found = paper.read()
    assert "table" in kinds(found) and kinds(found).count("figure") == 1


def test_small_bar_chart_without_a_title():
    paper = Paper()
    paper.body()
    for k, high in enumerate((60, 90, 40, 120, 70)):
        box = paper.mu.Rect(120 + k * 50, 500 - high, 150 + k * 50, 500)
        paper.page.draw_rect(box, fill=(0, 0, 1), color=(0, 0, 1))
    paper.body(560)
    assert kinds(paper.read()).count("figure") == 1


@pytest.mark.parametrize(("turn", "x", "y"), [(0, 0.1, 0.1), (90, 0.1, 0.9), (180, 0.9, 0.9)])
def test_turned_picture_looks_as_on_the_page(turn, x, y):
    paper = Paper()
    paper.body()
    box = (150, 300, 250, 500) if turn == 90 else (150, 300, 350, 400)
    paper.image(box, picture(), rotate=turn)
    assert red(paper.read(), x, y)


def test_figure_on_a_page_laid_on_its_side():
    """옆으로 눕힌 쪽의 그림은 그 쪽을 읽는 방향으로 바로 세운다."""
    paper = Paper()
    paper.body()
    paper.new()
    paper.text(100, 700, "[그림 2] 눕혀 넣은 그림", rotate=90)
    paper.text(60, 700, "눕힌 쪽의 설명 글이다", rotate=90)
    paper.image((120, 300, 220, 500), picture(), rotate=90)
    found = paper.read()
    figure = next(b for b in found.doc.blocks if b.kind == "figure")
    assert figure.caption and figure.figure.width > figure.figure.height
    assert red(found, 0.1, 0.1)


def test_one_broken_picture_does_not_lose_the_file():
    paper = Paper()
    paper.body()
    out = io.BytesIO()
    Image.effect_noise((600, 400), 90).convert("RGB").save(out, "JPEG")
    paper.image((100, 300, 400, 500), out.getvalue())
    xref = paper.page.get_images()[0][0]
    paper.doc.update_stream(xref, out.getvalue()[: out.tell() // 2], compress=False, new=False)
    paper.doc.xref_set_key(xref, "Filter", "/DCTDecode")
    found = paper.read().doc
    assert texts(found) and [x.reason for x in found.lost] == ["damaged"]


def test_very_large_page_is_drawn_smaller():
    paper = Paper((6000, 6000))
    paper.body()
    for k in range(9):
        paper.page.draw_rect(paper.mu.Rect(500 + 20 * k, 500, 510 + 20 * k, 4500), fill=(0, 0, 1))
    found = paper.read()
    assert not found.doc.lost and len(found.images) == 1
