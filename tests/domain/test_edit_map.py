"""저장된 글 ↔ 중립 문서 (ADR 0132). 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import gc
import time

import pytest

from rra.domain.models.draft import Section, Sentence
from rra.domain.models.edit_doc import (
    EditAllow,
    EditCell,
    EditChoice,
    EditFigure,
    EditHeading,
    EditList,
    EditParagraph,
    EditRow,
    EditRun,
    EditTable,
)
from rra.domain.models.form import FormSection
from rra.domain.rules import edit_map, emphasis
from rra.domain.rules.edit_map import CellNotEditable, CellRejected, apply_to_sections
from rra.domain.rules.versions import Piece, section_from_pieces

A = "배수로가 막혀 노반이 내려앉는 일이 되풀이되고 있다."
B = "점검은 분기마다 사람이 눈으로 하고 있어 늦게 발견된다."
C = "현장에서는 임시로 자갈을 채워 넣고 있다."


def sentence(text, *evidence, origin="llm", bold=()):
    return Sentence(text=text, evidence=list(evidence), origin=origin, bold=list(bold))


def base():
    return [
        Section(
            key="purpose",
            sentences=[
                sentence(A, "d1", "d2", bold=["노반이 내려앉는"]),
                sentence(B, "d3"),
                sentence(C),
            ],
        ),
        Section(key="method", sentences=[sentence("배수 상태를 자동으로 살핀다.", "d4")]),
    ]


def cells_of(sections, version=3, *, bold=True, shape="lines", **allow):
    shown = emphasis.shown_all(sections)
    return {
        s.key: EditCell(
            key=s.key,
            title=s.key,
            shape=shape,
            allow=EditAllow(bold=bold, **allow),
            blocks=edit_map.section_blocks(s, version, shown[s.key], line=shape == "line"),
        )
        for s in sections
    }


def para(id_, *parts, split=None):
    runs = [EditRun(text=p) if isinstance(p, str) else EditRun(text=p[0], bold=True) for p in parts]
    return EditParagraph(id=id_, runs=runs, split_from=split)


def edit(sections, patches, **kw):
    return edit_map.apply_to_sections(sections, 3, cells_of(sections, **kw), patches)


# ── 왕복 ─────────────────────────────────────────────────
def test_untouched_cells_come_back_as_the_same_objects():
    sections = base()
    cells = cells_of(sections)
    done = edit(sections, {k: c.blocks for k, c in cells.items()})
    assert all(a is b for a, b in zip(done.sections, sections, strict=True))
    assert done.cells == {} and done.notices == []


def test_untouched_cells_stay_byte_equal_when_another_is_edited():
    sections = base()
    before = sections[1].model_dump_json()
    done = edit(sections, {"purpose": [para("s3:purpose:0", "새로 쓴 글이다.")]})
    assert done.sections[1] is sections[1]
    assert done.sections[1].model_dump_json() == before
    assert list(done.cells) == ["purpose"]


def test_untouched_paragraphs_in_an_edited_cell_stay_the_same_objects():
    sections = base()
    blocks = cells_of(sections)["purpose"].blocks
    blocks[1] = para("s3:purpose:1", "점검은 달마다 하고 있다.")
    got = edit(sections, {"purpose": blocks}).sections[0].sentences
    assert got[0] is sections[0].sentences[0] and got[2] is sections[0].sentences[2]
    assert got[1].evidence == ["d3"] and got[1].origin == "proposer_edit"


def test_converting_the_result_again_gives_the_same_result():
    sections = base()
    patch = {"purpose": [para("s3:purpose:0", "노반이 ", ["크게 내려앉는"], " 일이 되풀이된다.")]}
    once = edit(sections, patch)
    again = edit(sections, once.cells)
    assert again.sections == once.sections and again.cells == once.cells


def test_how_the_editor_splits_runs_does_not_matter():
    sections = base()
    first = para("s3:purpose:0", A[:3], A[3:8], ["노반이 "], ["내려앉는"], A[16:])
    assert edit_map.plain(first.runs) == A
    blocks = [first, *cells_of(sections)["purpose"].blocks[1:]]
    assert edit(sections, {"purpose": blocks}).sections[0] is sections[0]


# ── 나눔 · 합침 · 순서 ─────────────────────────────────────
def test_split_keeps_evidence_on_both_pieces():
    s = base()[0]
    head, tail = A[:9], A[10:]
    out = section_from_pieces(s, [Piece(head, 0), Piece(tail, 0, split=True), Piece(B, 1)])
    assert [x.evidence for x in out.sentences] == [["d1", "d2"], ["d1", "d2"], ["d3"]]
    assert out.sentences[1].origin == "proposer_edit"


def test_split_piece_with_new_words_is_the_proposers():
    out = section_from_pieces(
        base()[0], [Piece(A, 0), Piece("전혀 다른 새 글이다.", 0, split=True)]
    )
    assert out.sentences[1].evidence == [] and out.sentences[1].origin == "proposer_input"


def test_merged_paragraph_collects_evidence_of_both():
    out = section_from_pieces(base()[0], [Piece(f"{A} {B}", 0), Piece(C, 2)])
    assert out.sentences[0].evidence == ["d1", "d2", "d3"]
    assert out.sentences[1] is not None and out.sentences[1].evidence == []


def test_deleted_paragraph_does_not_leave_its_evidence_behind():
    out = section_from_pieces(base()[0], [Piece(B, 1)])
    assert [s.evidence for s in out.sentences] == [["d3"]]


def test_reorder_moves_the_stored_sentences():
    s = base()[0]
    out = section_from_pieces(s, [Piece(C, 2), Piece(A, 0), Piece(B, 1)])
    assert out.sentences == [s.sentences[2], s.sentences[0], s.sentences[1]]
    assert out.sentences[1] is s.sentences[0]


def test_unknown_id_with_the_same_text_keeps_evidence():
    out = section_from_pieces(base()[0], [Piece(B), Piece("새 글이다.")])
    assert out.sentences[0].evidence == ["d3"]
    assert out.sentences[1].origin == "proposer_input"


def test_duplicate_id_is_a_split_not_a_second_original():
    sections = base()
    blocks = [para("s3:purpose:0", A[:9]), para("s3:purpose:0", A[10:])]
    done = edit(sections, {"purpose": blocks})
    assert [s.evidence for s in done.sections[0].sentences] == [["d1", "d2"]] * 2
    ids = [b.id for b in done.cells["purpose"]]
    assert len(set(ids)) == 2


def test_paragraph_from_another_cell_is_new_text():
    done = edit(base(), {"method": [para("s3:purpose:1", B)]})
    got = done.sections[1].sentences[0]
    assert got.evidence == [] and got.origin == "proposer_input"


def test_old_version_ids_are_not_trusted():
    assert edit_map.parse_id("s2:purpose:0", 3, "purpose") is None
    assert edit_map.parse_id("s3:purpose:0", 3, "purpose") == 0
    assert edit_map.parse_id("s3:method:0", 3, "purpose") is None
    assert edit_map.parse_id("n:abc", 3, "purpose") is None


def test_line_break_makes_paragraphs_and_empty_ones_go_away():
    done = edit(
        base(), {"method": [para("s3:method:0", "하나를 한다.\n\n둘을 한다."), para("n:1", " ")]}
    )
    assert [s.text for s in done.sections[1].sentences] == ["하나를 한다.", "둘을 한다."]


def test_line_cell_becomes_one_paragraph():
    sections = [Section(key="title", sentences=[sentence("배수 관리"), sentence("연구")])]
    cells = cells_of(sections, shape="line", bold=False)
    assert [edit_map.plain(b.runs) for b in cells["title"].blocks] == ["배수 관리 연구"]
    same = edit_map.apply_to_sections(sections, 3, cells, {"title": cells["title"].blocks})
    assert same.sections[0] is sections[0]
    done = edit_map.apply_to_sections(
        sections, 3, cells, {"title": [para("s3:title:0", "배수로\n점검 연구")]}
    )
    assert [s.text for s in done.sections[0].sentences] == ["배수로 점검 연구"]


def test_empty_cell_can_be_filled_and_filled_cell_emptied():
    sections = [Section(key="purpose", sentences=[]), *base()[1:]]
    done = edit(sections, {"purpose": [para("n:1", "처음 쓴 글이다.")], "method": []})
    assert done.sections[0].sentences[0].origin == "proposer_input"
    assert done.sections[1].sentences == []


# ── 꾸밈 ─────────────────────────────────────────────────
def test_headings_lists_tables_become_paragraphs_with_notice():
    blocks = [
        EditHeading(id="n:h", runs=[EditRun(text="붙여 넣은 제목")]),
        EditList(id="n:l", items=[[EditRun(text="첫째")], [EditRun(text="둘째")]]),
        EditTable(id="n:t", rows=[EditRow(cells={"a": "가", "b": "나"})]),
    ]
    done = edit(base(), {"method": blocks})
    assert [s.text for s in done.sections[1].sentences] == [
        "붙여 넣은 제목",
        "첫째",
        "둘째",
        "가 나",
    ]
    assert [n.code for n in done.notices] == ["block_changed"] * 3


def test_figures_and_locked_text_are_ignored():
    sections, cells = base(), cells_of(base())
    app = EditParagraph(id="r:0", runs=[EditRun(text="덧붙인 글")], locked=True)
    cells["method"].blocks.append(app)
    blocks = [EditFigure(id="g:f1"), *cells["method"].blocks]
    done = apply_to_sections(sections, 3, cells, {"method": blocks})
    assert done.sections[1] is sections[1]
    done = apply_to_sections(sections, 3, cells, {"method": [para("n:1", "고친 글이다."), app]})
    assert [s.text for s in done.sections[1].sentences] == ["고친 글이다."]


def test_locked_mark_from_the_screen_is_not_trusted():
    fake = EditParagraph(id="n:1", runs=[EditRun(text="잠긴 척한 글")], locked=True)
    done = edit(base(), {"method": [fake]})
    assert [s.text for s in done.sections[1].sentences] == ["잠긴 척한 글"]
    assert not done.cells["method"][0].locked
    cell = cells_of(base())["method"].model_copy(update={"state": "fixed", "reason": "볼 수만"})
    with pytest.raises(CellNotEditable):
        edit_map.check_patches({"method": cell}, {"method": [*cell.blocks, fake]})


def test_text_already_over_the_limit_does_not_block_other_edits():
    long = "가" * 21_000
    sections = [Section(key="method", sentences=[Sentence(text=t) for t in (long, "둘", "셋")])]
    blocks = [para("s3:method:0", long), para("s3:method:1", "고침"), para("s3:method:2", "셋")]
    small = {"max_chars": 30, "max_blocks": 2}
    done = edit(sections, {"method": blocks}, **small)
    assert [s.text for s in done.sections[0].sentences] == [long, "고침", "셋"]
    with pytest.raises(CellRejected, match="너무 깁니다"):
        edit(sections, {"method": [para("s3:method:0", long + "나"), *blocks[1:]]}, **small)
    with pytest.raises(CellRejected, match="문단은 3개까지|문단은 2개까지"):
        edit(sections, {"method": [*blocks, para("n:1", "넷")]}, **small)


def test_cleaned_text_is_told():
    done = edit(base(), {"method": [para("n:1", "x**2 + y**2 = r**2 이다"), para("n:2", "a  b ")]})
    told = [(n.code, n.block, n.text) for n in done.notices]
    assert told == [("text_cleaned", "n:1", done.sections[1].sentences[0].text)]
    assert "**" not in told[0][2]


def test_words_that_were_already_there_are_not_a_merge():
    short, long = "점검 비용을 크게 절감함", "현장 시험으로 점검 비용을 크게 절감함을 확인함"
    rows = [Sentence(text=short, evidence=["A"]), Sentence(text=long, evidence=["B"])]
    sections = [Section(key="method", sentences=rows)]
    done = edit(sections, {"method": [para("s3:method:1", "두 번의 " + long)]})
    assert done.sections[0].sentences[0].evidence == ["B"]
    done = edit(sections, {"method": [para("s3:method:1", f"{long} {short}")]})  # 정말 합쳤다
    assert done.sections[0].sentences[0].evidence == ["B", "A"]


def test_short_sentence_found_by_chance_gives_no_evidence():
    rows = [Sentence(text="비용 절감.", evidence=["A"]), Sentence(text="시험한다.", evidence=["B"])]
    done = edit(
        [Section(key="method", sentences=rows)],
        {"method": [para("s3:method:1", "시험으로 비용 절감 효과를 본다.")]},
    )
    assert done.sections[0].sentences[0].evidence == ["B"]


@pytest.mark.parametrize(
    ("short", "kept"), [("비용을 줄인다1.", False), ("비용을 줄인다123.", True)]
)
def test_merge_of_a_short_sentence_is_told(short, kept):
    """견줄 글이 10자부터 근거를 잇는다(끝 마침표는 빼고 센다). 못 이으면 알린다."""
    assert len(short.rstrip(".")) == (10 if kept else 8)
    rows = [sentence("현장에서 시험한다.", "B"), sentence(short, "A")]
    whole = [para("s3:method:0", f"현장에서 시험한다. {short}")]
    done = edit([Section(key="method", sentences=rows)], {"method": whole})
    assert done.sections[0].sentences[0].evidence == (["B", "A"] if kept else ["B"])
    told = [(n.code, n.block, n.text) for n in done.notices]
    assert told == ([] if kept else [("evidence_dropped", "s3:method:0", short)])


def test_nine_letters_are_still_too_short_to_carry_evidence():
    rows = [sentence("현장에서 시험한다.", "B"), sentence("비용을 줄인다12", "A")]
    whole = [para("s3:method:0", "현장에서 시험한다. 비용을 줄인다12")]
    done = edit([Section(key="method", sentences=rows)], {"method": whole})
    assert done.sections[0].sentences[0].evidence == ["B"]


def test_nothing_is_told_when_no_evidence_was_lost():
    def notices(rows, text):
        cells = {"method": [para("s3:method:0", text)]}
        return edit([Section(key="method", sentences=rows)], cells).notices

    a = sentence("현장에서 시험한다.", "B")
    assert notices([a, sentence("짧은 글.")], "현장에서 시험한다. 짧은 글.") == []  # 근거 없던 글
    assert notices([a, sentence("짧은 글.", "B")], "현장에서 시험한다. 짧은 글.") == []  # 같은 근거
    assert notices([a, sentence("짧은 글.", "A")], "현장에서 시험한다. 다름.") == []  # 지운 것


# ── 크기 — 정리·변환보다 먼저 본다 ───────────────────────────
@pytest.mark.parametrize(
    "blocks",
    [
        [para("n:1", "*" * 5000)],
        [para("n:1", "가\n" * 5000)],
        [para(f"n:{i}", "가") for i in range(500)],
        [EditList(id="n:l", items=[[EditRun(text="가")]] * 500)],
    ],
)
@pytest.mark.parametrize("shape", ["line", "lines"])
def test_size_is_checked_before_cleaning(monkeypatch, blocks, shape):
    sections = base()
    cells = cells_of(sections, shape=shape, max_chars=300, max_blocks=100)

    def never(*a, **kw):
        raise AssertionError("상한을 보기 전에 정리했다")

    monkeypatch.setattr(edit_map, "clean_sentence", never)
    with pytest.raises(CellRejected, match="너무 깁니다|100개까지"):
        apply_to_sections(sections, 3, cells, {"method": blocks})


def test_blank_lines_and_marks_do_not_count_against_the_limit():
    text = "\n" * 5000 + "**가나다라** 마바사 아자차카\n \n\n끝"
    done = edit(base(), {"method": [para("n:1", text)]}, max_blocks=2, max_chars=14)
    assert [s.text for s in done.sections[1].sentences] == ["가나다라 마바사 아자차카", "끝"]


def test_paragraph_numbers_stay_unique_when_ids_repeat():
    flat = edit_map.flatten(
        cells_of(base())["method"],
        [para("n:1", "가\n나"), para("n:1", "다\n라"), para("n:1:1", "마")],
    )
    ids = [p.id for p in flat.paragraphs]
    assert ids[0] == "n:1" and len(set(ids)) == 5


def quickest(work):
    """세 번 가운데 가장 빠른 CPU 시간 — 재는 동안 메모리 정리가 끼면 값이 몇 배로 튄다."""
    best = 9e9
    gc.collect()
    gc.disable()
    try:
        for _ in range(3):
            start = time.process_time()
            work()
            best = min(best, time.process_time() - start)
    finally:
        gc.enable()
    return best


# 절대 시간 대신 크기를 4배로 늘렸을 때의 비율 — 비례하면 4배, 제곱이면 16배다. 가운데서 가른다
def in_proportion(small, large):
    return large < 9 * small + 0.1


@pytest.mark.parametrize(
    "fill", ["*" * 4000, "가\n" + "\n" * 3998, "가 ** " * 800, "(출처: a:b," * 400]
)
def test_largest_cell_takes_time_in_proportion(fill):
    """상한까지 채운 칸(4,000자 × 200문단)."""
    sections = base()
    cells = cells_of(sections, max_chars=4000, max_blocks=200)

    def seconds(n):
        blocks = [para(f"n:{i}", fill) for i in range(n)]
        return quickest(lambda: apply_to_sections(sections, 3, cells, {"method": blocks}))

    assert in_proportion(seconds(50), seconds(200))


def test_numbering_many_lines_takes_time_in_proportion():
    cell = cells_of(base(), shape="line", max_chars=20_000)["method"]

    def seconds(n):
        block = para("n:1", "가\n" * n)
        return quickest(lambda: edit_map.flatten(cell, [block]))

    assert in_proportion(seconds(4_000), seconds(16_000))


def test_choice_block_in_a_text_cell_is_rejected():
    with pytest.raises(CellRejected):
        edit(base(), {"method": [EditChoice(id="n:c")]})


def test_too_long_text_is_refused_not_cut():
    with pytest.raises(CellRejected, match="너무 깁니다"):
        edit(base(), {"method": [para("n:1", "가" * 31)]}, max_chars=30)
    with pytest.raises(CellRejected, match="2개까지"):
        edit(base(), {"method": [para(f"n:{i}", f"글 {i}") for i in range(3)]}, max_blocks=2)


# ── 굵게 ─────────────────────────────────────────────────
def test_person_bold_is_kept_and_text_is_same():
    blocks = [para("s3:method:0", "배수 상태를 ", ["자동으로"], " 살핀다.")]
    done = edit(base(), {"method": blocks})
    got = done.sections[1].sentences[0]
    assert got.bold == ["자동으로"] and got.evidence == ["d4"] and got.origin == "llm"
    assert done.notices == []
    assert emphasis.shown_all(done.sections)["method"] == [["자동으로"]]


def test_removing_bold_is_saved():
    done = edit(
        base(), {"purpose": [para("s3:purpose:0", A), *cells_of(base())["purpose"].blocks[1:]]}
    )
    assert done.sections[0].sentences[0].bold == []


@pytest.mark.parametrize(
    ("parts", "code"),
    [
        (["그 ", ["일"], " 하나만 살핀다고 적은 글이다."], "bold_too_short"),
        ([["배수로 상태를 자동으로 살핀다"], "."], "bold_whole"),
        ([["가" * 41], " " + "나" * 80], "bold_too_long"),
        (["점검 주기와 ", ["점검"], " 방법을 함께 바꾸려고 한다."], "bold_not_first"),
        (
            [["배수"], " 상태와 ", ["점검"], " 주기와 ", ["현장"], " 기록을 한 번에 모아 살핀다."],
            "bold_paragraph_limit",
        ),
        (["다시 ", ["노반이 내려앉는"], " 일을 막으려고 배수 상태를 살핀다."], "bold_repeated"),
    ],
)
def test_dropped_bold_says_why(parts, code):
    done = edit(base(), {"method": [para("s3:method:0", *parts)]})
    assert [n.code for n in done.notices] == [code]
    assert done.notices[0].message and done.notices[0].cell == "method"
    # 저장한 것과 나가는 것이 같다 — 화면·한글 파일에서 다르게 보일 일이 없다
    shown = emphasis.shown_all(done.sections)
    assert [s.bold for s in done.sections[1].sentences] == shown["method"]


def test_bold_lost_in_another_cell_is_reported():
    """앞 칸에서 같은 말을 먼저 굵게 하면 뒤 칸의 굵게가 풀린다 — 뒤 칸도 알린다."""
    sections = base()
    sections[1] = Section(
        key="method",
        sentences=[sentence("현장에서 자동으로 배수 상태를 살핀다.", bold=["자동으로"])],
    )
    blocks = cells_of(sections)["purpose"].blocks
    blocks[1] = para("s3:purpose:1", "사람이 하던 점검을 ", ["자동으로"], " 바꾸어 빨리 알아낸다.")
    done = edit(sections, {"purpose": blocks})
    assert [(n.code, n.cell, n.block) for n in done.notices] == [
        ("bold_repeated", "method", "s3:method:0")
    ]
    assert done.sections[1] is sections[1]  # 저장값은 그대로


def test_bold_in_a_plain_cell_is_dropped_with_notice():
    done = edit(
        base(), {"method": [para("s3:method:0", "새로 ", ["고쳐 쓴"], " 글이다.")]}, bold=False
    )
    assert done.sections[1].sentences[0].bold == []
    assert [n.code for n in done.notices] == ["bold_not_allowed"]


def test_app_sentences_are_not_bold():
    sections = [Section(key="overlap_review", sentences=[sentence(B, origin="app")])]
    blocks = [para("s3:overlap_review:0", B[:4], [B[4:7]], B[7:])]
    done = edit(sections, {"overlap_review": blocks})
    assert [n.code for n in done.notices] == ["bold_app_text"]
    assert done.sections[0] is sections[0]


# ── 칸 검사 ───────────────────────────────────────────────
def test_check_patches():
    cells = cells_of(base())
    cells["method"] = cells["method"].model_copy(update={"state": "fixed", "reason": "까닭"})
    same = list(cells["method"].blocks)
    assert edit_map.check_patches(cells, {"method": same}) == {}
    from rra.domain.models.edit_doc import CellState

    cells["method"] = cells["method"].model_copy(update={"state": CellState.FIXED})
    assert edit_map.check_patches(cells, {"method": same}) == {}
    with pytest.raises(CellNotEditable, match="까닭"):
        edit_map.check_patches(cells, {"method": [para("n:1", "바꾼 글")]})
    with pytest.raises(CellRejected):
        edit_map.check_patches(cells, {"nope": []})


# ── 서식 값 ───────────────────────────────────────────────
def form(kind, **kw):
    return FormSection.model_validate({"key": "cell", "title": "칸", "kind": kind, **kw})


COLUMNS = [{"key": "name", "title": "이름"}, {"key": "note", "title": "비고"}]


def value_edit(section, value, blocks, **allow):
    cell = EditCell(
        key="cell",
        title="칸",
        allow=EditAllow(**allow),
        blocks=edit_map.value_blocks(section, value, 1),
    )
    return edit_map.apply_to_values({"cell": section}, 1, {"cell": cell}, {"cell": blocks})


@pytest.mark.parametrize(
    ("section", "value"),
    [
        (form("text"), "한 줄"),
        (form("text"), ""),
        (form("paragraphs"), ["첫 문단", "둘째 문단"]),
        (form("paragraphs"), []),
        (form("table", columns=COLUMNS), [{"name": "가", "note": "나"}, {"name": "다"}]),
        (form("table", columns=COLUMNS), []),
        (
            form(
                "table",
                columns=COLUMNS,
                rows=[{"key": "a", "title": "ㄱ"}, {"key": "b", "title": "ㄴ"}],
            ),
            [{}, {"name": "가"}],
        ),
        (
            form("choice", options=[{"key": "x", "label": "엑스"}, {"key": "y", "label": "와이"}]),
            ["y"],
        ),
    ],
)
def test_untouched_values_are_not_rewritten(section, value):
    blocks = edit_map.value_blocks(section, value, 1)
    done = value_edit(section, value, blocks)
    assert done.values == {} and done.cells == {}


def table(rows, id_="s1:cell:0"):
    return EditTable(id=id_, rows=[EditRow(key=k, cells=c) for k, c in rows])


def test_table_rows_added_and_blank_rows_dropped():
    section = form("table", columns=COLUMNS)
    done = value_edit(
        section,
        [{"name": "가"}],
        [table([("r0", {"name": "가"}), ("", {"name": " "}), ("", {"note": "새"})])],
    )
    assert done.values["cell"] == [{"name": "가"}, {"note": "새"}]
    assert len(done.cells["cell"][0].rows) == 2


def test_fixed_rows_go_by_key_not_position():
    section = form(
        "table", columns=COLUMNS, rows=[{"key": "a", "title": "ㄱ"}, {"key": "b", "title": "ㄴ"}]
    )
    done = value_edit(
        section,
        [{"name": "가"}, {"name": "나"}],
        [table([("b", {"name": "나2"}), ("a", {"name": "가"})])],
    )
    assert done.values["cell"] == [{"name": "가"}, {"name": "나2"}]
    with pytest.raises(CellRejected, match="행이 정해진"):
        value_edit(section, [], [table([("c", {"name": "x"})])])


def test_table_limits():
    section = form("table", columns=COLUMNS)
    with pytest.raises(CellRejected, match="열이"):
        value_edit(section, [], [table([("", {"zzz": "x"})])])
    with pytest.raises(CellRejected, match="2개까지"):
        value_edit(section, [], [table([("", {"name": "x"})] * 3)], max_blocks=2)
    with pytest.raises(CellRejected, match="너무 깁니다"):
        value_edit(section, [], [table([("", {"name": "가" * 9})])], max_chars=8)
    with pytest.raises(CellRejected):
        value_edit(section, [], [para("n:1", "글")])


def test_choice_values():
    section = form("choice", options=[{"key": "x", "label": "엑스"}, {"key": "y", "label": "와이"}])
    assert value_edit(section, [], [EditChoice(id="n:1", selected=["y"])]).values == {"cell": ["y"]}
    with pytest.raises(CellRejected, match="하나만"):
        value_edit(section, [], [EditChoice(id="n:1", selected=["x", "y"])])
    with pytest.raises(CellRejected, match="없는 선택지"):
        value_edit(section, [], [EditChoice(id="n:1", selected=["z"])])


def test_text_values_and_bold_notice():
    done = value_edit(
        form("paragraphs"), ["옛 글"], [para("s1:cell:0", "고친 ", ["글"]), para("n:1", "")]
    )
    assert done.values == {"cell": ["고친 글"]}
    assert [n.code for n in done.notices] == ["bold_not_allowed"]
