"""별첨 모델·규칙 (ADR 0116) — 글 정리, 상한, 병합 검증, 열 폭, 본문 항목 제목 거르기.

시험 자료는 지어낸 것이다. 별첨이 무엇에 관한 표인지는 이 틀이 모른다.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from rra.domain.models import appendix as model
from rra.domain.models.appendix import Appendix, Column, Heading, Note, Table
from rra.domain.rules import appendix as rules
from rra.domain.rules import proposal_values


def table(rows=None, merges=(), cols=3, **kw) -> Table:
    columns = [Column(title=f"열{i + 1}") for i in range(cols)]
    rows = rows if rows is not None else [[f"r{r}c{c}" for c in range(cols)] for r in range(2)]
    return Table(columns=columns, rows=rows, merges=list(merges), **kw)


# ── 글 정리 ───────────────────────────────────────────────
def test_clean_text_drops_control_marks_and_emphasis_but_keeps_the_words():
    dirty = "가\x00나\x0b\ue000굵게\ue001 **강조** 다\u200b라\ufeff\u202e"
    assert rules.clean_text(dirty, limit=100) == "가나굵게 강조 다라"
    assert rules.clean_text("  여러   칸\t사이  ", limit=100) == "여러 칸 사이"
    assert rules.clean_text(None, limit=10) == ""
    assert rules.clean_text('<&"> 그대로', limit=100) == '<&"> 그대로'  # escape 는 넣는 자리에서


def test_clean_text_single_line_joins_lines_and_multiline_keeps_them():
    assert rules.clean_text("한 줄\r\n두 줄\r세 줄", limit=100) == "한 줄 두 줄 세 줄"
    got = rules.clean_text(" 한 줄 \n\n 두 줄 ", limit=100, multiline=True, max_lines=3)
    assert got == "한 줄\n두 줄"


def test_clean_text_never_truncates():
    with pytest.raises(ValueError, match="너무 깁니다"):
        rules.clean_text("가" * 11, limit=10)
    assert rules.clean_text("가" * 10, limit=10) == "가" * 10  # 경계값
    with pytest.raises(ValueError, match="줄까지"):
        rules.clean_text("a\nb\nc", limit=10, multiline=True, max_lines=2)
    with pytest.raises(ValueError, match="문자열"):
        rules.clean_text(1200, limit=10)  # 숫자를 알아서 글로 바꾸지 않는다


def test_every_text_of_an_appendix_is_cleaned_on_the_way_in():
    a = Appendix(
        title="시험 **산출**내역(안)\x01",
        blocks=[
            Heading(text="가. \ue000총괄표\ue001"),
            Note(text="※ 추정\x07액"),
            Table(
                caption="(단위 : **천원**)",
                columns=[Column(title="비\x00목"), Column(title="금액", align="right")],
                rows=[["인건\ue000비", "1,200\x1f"]],
            ),
        ],
    )
    heading, note, tbl = a.blocks
    assert a.title == "시험 산출내역(안)"
    assert (heading.text, note.text, tbl.caption) == ("가. 총괄표", "※ 추정액", "(단위 : 천원)")
    assert tbl.grid == [("비목", "금액"), ("인건비", "1,200")]
    dumped = repr(a.model_dump())
    assert not any(ch in dumped for ch in ("\\x0", "\\ue00", "**"))


def test_models_are_frozen_and_refuse_unknown_fields():
    a = Appendix(title="시험 별첨", blocks=[Note(text="※ 주석")])
    with pytest.raises(ValidationError):
        a.title = "바꿈"
    with pytest.raises(ValidationError):
        Appendix(title="시험", extra="x")
    with pytest.raises(ValidationError):
        Column(title="열", colour="red")


def test_blocks_parse_from_plain_data_by_kind():
    a = Appendix.model_validate(
        {
            "title": "시험 별첨",
            "blocks": [
                {"kind": "heading", "text": "가. 표", "level": 2},
                {"kind": "note", "text": "※ 주석"},
                {"kind": "table", "columns": [{"title": "열"}], "rows": [["값"]]},
            ],
        }
    )
    assert [type(b).__name__ for b in a.blocks] == ["Heading", "Note", "Table"]
    assert Appendix.model_validate(a.model_dump()) == a  # 다시 읽어도 같다


# ── 상한 ─────────────────────────────────────────────────
def test_caps_on_titles_cells_rows_columns_and_tables():
    with pytest.raises(ValidationError):
        Appendix(title="")
    with pytest.raises(ValidationError):
        Appendix(title="가" * (model.MAX_TITLE_CHARS + 1))
    Appendix(title="가" * model.MAX_TITLE_CHARS)
    with pytest.raises(ValidationError):
        Heading(text="")
    with pytest.raises(ValidationError):
        Heading(text="가" * (model.MAX_HEADING_CHARS + 1))
    with pytest.raises(ValidationError):
        Heading(text="가. 표", level=3)
    with pytest.raises(ValidationError):
        Note(text="  ")
    with pytest.raises(ValidationError):
        table(rows=[["가" * (model.MAX_CELL_CHARS + 1), "", ""]])
    table(rows=[["가" * model.MAX_CELL_CHARS, "", ""]])
    with pytest.raises(ValidationError):
        table(rows=[["\n".join("줄" for _ in range(model.MAX_CELL_LINES + 1)), "", ""]])
    with pytest.raises(ValidationError):
        table(cols=model.MAX_COLUMNS + 1, rows=[])
    table(cols=model.MAX_COLUMNS, rows=[])
    with pytest.raises(ValidationError):
        Table(columns=[])
    with pytest.raises(ValidationError):
        table(cols=1, rows=[["x"]] * (model.MAX_ROWS + 1))
    one = table(cols=1, rows=[["x"]] * model.MAX_ROWS)
    with pytest.raises(ValidationError, match="표는"):
        Appendix(title="시험", blocks=[table(rows=[])] * (model.MAX_TABLES + 1))
    with pytest.raises(ValidationError, match="칸은"):  # 표마다는 상한 안이어도 합계가 넘는다
        Appendix(title="시험", blocks=[table(cols=12, rows=[[""] * 12] * 100)] * 6)
    assert one.cell_count == model.MAX_ROWS + 1


def test_rows_must_match_the_columns_and_header_rows():
    with pytest.raises(ValidationError, match="칸 수"):
        table(rows=[["a", "b"]])
    with pytest.raises(ValidationError):
        table(rows=["abc"])
    with pytest.raises(ValidationError, match="머리 행"):
        table(rows=[], header_rows=2)
    assert table(rows=[["", "x", "y"]], header_rows=2).header_rows == 2
    with pytest.raises(ValidationError):
        table(header_rows=3)
    assert table(rows=[]).grid == [("열1", "열2", "열3")]  # 빈 표 — 열 제목 행만
    with pytest.raises(ValidationError):
        Column(title="열", width_mm=0)
    with pytest.raises(ValidationError):
        Column(title="열", weight=0)
    with pytest.raises(ValidationError):
        Column(title="열", align="justify")


# ── 병합 ─────────────────────────────────────────────────
def test_merges_are_normalized_and_checked():
    assert table().merges == ()
    ok = table(rows=[["a", "b", ""], ["", "e", "f"]], merges=[(1, 1, 1, 2), (1, 0, 2, 0)])
    assert ok.merges == ((1, 0, 2, 0), (1, 1, 1, 2))  # 위·왼쪽부터
    anchors, covered = rules.spans(ok.merges)
    assert anchors == {(1, 0): (2, 1), (1, 1): (1, 2)}
    assert covered == {(2, 0), (1, 2)}


@pytest.mark.parametrize(
    ("merges", "why"),
    [
        ([(0, 0, 0, 3)], "표 밖"),
        ([(3, 0, 3, 1)], "표 밖"),
        ([(-1, 0, 0, 0)], "표 밖"),
        ([(1, 1, 0, 1)], "표 밖"),  # 끝이 시작보다 앞
        ([(1, 1, 1, 1)], "두 칸"),
        ([(0, 0, 1, 0)], "머리 행"),  # 머리 행(0)과 본문 행(1)을 함께
        ([(1, 0, 1, 1), (1, 1, 2, 1)], "겹칩니다"),
        ([(1, 0, 2, 1)], None),  # 2×2 — 허용 (2번 행에 열3 칸이 시작한다)
    ],
)
def test_bad_merges_are_refused(merges, why):
    rows = [["a", "", ""], ["", "", "f"]]
    if why is None:
        assert table(rows=rows, merges=merges).merges == tuple(merges)
        return
    with pytest.raises(ValidationError, match=why):
        table(rows=rows, merges=merges)


def test_merge_must_not_leave_a_row_where_no_cell_starts():
    rows = [["a", "b", ""], ["", "", ""]]
    with pytest.raises(ValidationError, match="시작하지 않는 행"):  # 2번 행 전체가 덮인다
        table(rows=rows, merges=[(1, 0, 2, 0), (1, 1, 2, 2)])


def test_merge_must_not_swallow_text_or_leave_an_empty_column():
    with pytest.raises(ValidationError, match="글이 있습니다"):
        table(rows=[["a", "b", "c"], ["d", "e", "f"]], merges=[(1, 0, 1, 1)])
    with pytest.raises(ValidationError, match="시작하지 않는 열"):
        Table(
            columns=[Column(title="가"), Column(title="")],
            rows=[["a", ""], ["b", ""]],
            merges=[(0, 0, 0, 1), (1, 0, 1, 1), (2, 0, 2, 1)],
        )
    with pytest.raises(ValidationError):  # 모델이 꼴부터 거른다
        table(merges=[(1, 0, 1)])
    blank = lambda r, c: True  # noqa: E731
    with pytest.raises(ValueError, match="정수 네 개"):  # 규칙 함수만 써도 같은 검사
        rules.check_merges(3, 3, 1, [(1, 0, 1)], blank)
    with pytest.raises(ValueError, match="정수 네 개"):
        rules.check_merges(3, 3, 1, [(1, 0, 1, True)], blank)


def test_two_row_header_may_merge_inside_the_header_only():
    t = Table(
        columns=[
            Column(title="구분"),
            Column(title="금액"),
            Column(title=""),
            Column(title="비고"),
        ],
        header_rows=2,
        rows=[["", "가", "나", ""], ["x", "1", "2", ""]],
        merges=[(0, 0, 1, 0), (0, 1, 0, 2), (0, 3, 1, 3)],
    )
    assert len(t.merges) == 3
    with pytest.raises(ValidationError, match="머리 행"):
        Table(
            columns=[Column(title="구분"), Column(title="금액")],
            header_rows=2,
            rows=[["", "가"], ["", "1"]],
            merges=[(1, 0, 2, 0)],
        )


# ── 열 폭 ────────────────────────────────────────────────
def test_column_widths_sum_to_the_table_width_exactly():
    for total in (42520, 45356, 30001):
        for cols in ([(None, 1)] * 3, [(30, 1), (None, 2), (None, 1)], [(None, 1)] * 12):
            widths = rules.column_widths(total, cols)
            assert sum(widths) == total and min(widths) >= rules.MIN_COLUMN_WIDTH


def test_fixed_columns_keep_their_width_and_weights_share_the_rest():
    widths = rules.column_widths(42520, [(30, 1), (None, 3), (None, 1)])
    assert widths[0] == round(30 * rules.HWPUNIT_PER_MM) == 8504
    assert widths[1] > widths[2] * 2 and sum(widths) == 42520
    # 고정 폭만 — 바라는 폭의 비율대로 표 폭에 맞춘다
    a, b = rules.column_widths(42520, [(30, 1), (60, 1)])
    assert a + b == 42520 and b > a * 1.5
    # 고정 폭의 합이 표 폭을 넘으면 같은 배율로 줄인다 (표가 본문 폭을 넘지 않는다)
    wide = rules.column_widths(42520, [(120, 1), (120, 1), (None, 1)])
    assert sum(wide) == 42520 and wide[0] == wide[1] and wide[2] >= rules.MIN_COLUMN_WIDTH


def test_column_widths_refuse_what_cannot_fit():
    with pytest.raises(ValueError, match="너무 많습니다"):
        rules.column_widths(rules.MIN_COLUMN_WIDTH * 3 - 1, [(None, 1)] * 3)
    assert (
        rules.column_widths(rules.MIN_COLUMN_WIDTH * 3, [(None, 1)] * 3)
        == [rules.MIN_COLUMN_WIDTH] * 3
    )
    with pytest.raises(ValueError, match="열이 없습니다"):
        rules.column_widths(1000, [])


# ── 본문 항목 제목 ─────────────────────────────────────────
BODY_HEADS = [alias for _key, aliases in proposal_values.HEADINGS for alias in aliases]


@pytest.mark.parametrize("alias", BODY_HEADS)
def test_every_body_item_title_is_refused_in_headings_captions_and_column_titles(alias):
    for text in (alias, f"{alias}:", f"가. {alias}", f"2. {alias} (추정액)"):
        assert rules.body_heading_key(text) is not None, text
        with pytest.raises(ValidationError, match="본문 항목 제목"):
            Heading(text=text)
        with pytest.raises(ValidationError, match="본문 항목 제목"):
            Column(title=text)
        with pytest.raises(ValidationError, match="본문 항목 제목"):
            Table(columns=[Column(title="열")], caption=text)
    with pytest.raises(ValidationError, match="본문 항목 제목"):  # 두 줄 머리의 둘째 줄
        Table(columns=[Column(title="열")], header_rows=2, rows=[[alias]])


@pytest.mark.parametrize(
    "text",
    [
        "가. 총괄표",
        "나. 소요명세서",
        "(1) 내부인건비(미지급)",
        "성명",  # 본문 읽기를 멈추게 할 뿐인 머리글 — 괜찮다
        "직급",
        "기대효과",
        "연구목적에 맞춘 장비 목록",  # 제목 뒤에 글이 이어진다 — 제목 줄이 아니다
        "※ 소요예산",  # ※ 줄은 올린 제안서 읽기가 건너뛴다
    ],
)
def test_ordinary_headings_pass(text):
    assert rules.body_heading_key(text) is None
    assert Heading(text=text).text == text


def test_title_cannot_read_as_a_body_title_because_it_follows_the_appendix_word():
    # 문서에는 "별첨  <제목>" 한 줄로 들어간다 — 줄의 처음이 본문 항목 제목일 수 없다
    a = Appendix(title="소요예산")
    assert rules.body_heading_key(f"별첨  {a.title}") is None
    assert rules.body_heading_key(f"별첨 2  {a.title}") is None
