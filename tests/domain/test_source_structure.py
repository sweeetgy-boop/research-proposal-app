"""중간 모양 → 본문 조각 (ADR 0135) — 제목 단계·목차·상자·제목 잇기·못 옮긴 것."""

from __future__ import annotations

from rra.domain.models.source_doc import SourceImage
from rra.domain.models.source_raw import (
    RawAside,
    RawCell,
    RawFigure,
    RawPara,
    RawSource,
    RawTable,
    StructureSettings,
)
from rra.domain.rules import source_structure as structure

CFG = StructureSettings()
BODY = "점검 기록을 모아 막힘이 잦은 자리를 가려낸 뒤 순서를 다시 정하였다."


def P(text: str, **more) -> RawPara:  # noqa: N802
    return RawPara(text=text, **{"size": 11.0, **more})


def box(key: int, *rows: tuple[str, ...]) -> RawTable:
    cells = [
        RawCell(r, c, 1, 1, [P(text)]) for r, row in enumerate(rows) for c, text in enumerate(row)
    ]
    return RawTable(key=key, cells=cells)


def doc(*items, **more):
    return structure.assemble(RawSource(items=list(items), **more), "hwpx", CFG)


def heads(found) -> list[tuple[int | None, str]]:
    return [(b.level, b.text) for b in found.blocks if b.kind == "heading"]


def kinds(found) -> list[str]:
    return [b.kind for b in found.blocks]


def test_cells_on_the_same_spot_each_get_their_own():
    """같은 자리라고 적힌 칸이 여럿이어도 글은 하나도 버리지 않는다."""
    cells = [RawCell(0, 0, 1, 1, [P(text)]) for text in ("12", "34", "56")]
    cells.append(RawCell(1, 0, 1, 3, [P("78")]))
    (table,) = [b.table for b in doc(P(BODY), RawTable(key=1, cells=cells)).blocks if b.table]
    assert [(c.row, c.col, c.text) for c in table.cells] == [
        (0, 0, "12"),
        (0, 1, "34"),
        (0, 2, "56"),
        (1, 0, "78"),
    ]


# ── 제목 ───────────────────────────────────────────────────
def test_stated_level_wins_over_shape():
    found = doc(P("점검 순서", level=2, basis="style"), P(BODY))
    assert heads(found) == [(2, "점검 순서")]
    assert found.blocks[0].basis[0] == "style"


def test_levels_from_numbering_and_path():
    found = doc(
        P("제 1 장 서론", size=20.0),
        P("1.1 연구 목적", size=15.0),
        P(BODY),
        P("제 2 장 현황", size=20.0),
        P("2.1 기록", size=15.0),
        P("2.1.1 해마다의 건수", size=13.0),
        P(BODY),
    )
    assert [level for level, _ in heads(found)] == [1, 2, 1, 2, 3]
    assert found.blocks[2].path == ["제 1 장 서론", "1.1 연구 목적"]
    assert found.blocks[-1].path == ["제 2 장 현황", "2.1 기록", "2.1.1 해마다의 건수"]


def test_numbers_in_sentences_and_lists_are_not_headings():
    found = doc(
        P("제 1 장 서론", size=20.0),
        P("1. 기록을 모은다"),
        P("2. 순서를 정한다"),
        P("2.5 배 늘어난 건수"),
        P("제 1 장에서 정한 순서를 따른다."),
    )
    assert heads(found) == [(1, "제 1 장 서론")]
    assert kinds(found)[1:3] == ["list_item", "list_item"]


def test_number_of_another_chapter_is_not_a_heading():
    """2장 바로 뒤의 "5.1 …" 은 절 번호가 아니라 값이다."""
    found = doc(
        P("제 2 장 현황", size=20.0), P("5.1 채널 음향 장비의 위치"), P("2.1 기록"), P(BODY)
    )
    assert heads(found) == [(1, "제 2 장 현황"), (2, "2.1 기록")]


def test_big_cover_text_is_the_title_not_a_heading():
    found = doc(P("배수로 점검 방법 연구", size=24.0), P("제 1 장 서론", size=20.0), P(BODY))
    assert found.title == "배수로 점검 방법 연구"
    assert heads(found) == [(1, "제 1 장 서론")]


def test_chapter_split_over_two_lines_is_joined():
    found = doc(P("제 1 장", size=20.0), P("서론", size=20.0), P(BODY))
    assert heads(found) == [(1, "제 1 장 서론")]


def test_heading_that_happens_to_end_like_a_sentence():
    assert heads(doc(P("달라지는 바다", level=1, basis="style"), P(BODY))) == [(1, "달라지는 바다")]
    assert heads(doc(P("순서를 정하였다.", level=1, basis="style"), P(BODY))) == []


def test_known_names_without_numbers_are_headings():
    found = doc(P("제 1 장 서론", size=20.0), P(BODY), P("참고문헌"), P("- 지어낸 기록집"))
    assert heads(found)[-1] == (1, "참고문헌")


# ── 목차 ───────────────────────────────────────────────────
def test_toc_is_kept_out_of_the_body_and_confirms_headings():
    found = doc(
        P("목 차", size=16.0),
        P("점검 순서 ......... 3"),
        P("맺는 글 ......... 9"),
        P("점검 순서"),
        P(BODY),
    )
    assert [a.kind for a in found.asides] == ["toc"] * 3
    assert heads(found) == [(1, "점검 순서")]
    assert found.blocks[0].basis == ["toc"]


# ── 표 ─────────────────────────────────────────────────────
def test_single_cell_box_is_unwrapped_but_a_captioned_one_stays():
    plain = RawTable(key=1, cells=[RawCell(0, 0, 1, 1, [P(BODY)])])
    assert kinds(doc(plain)) == ["paragraph"]
    named = RawTable(key=1, cells=[RawCell(0, 0, 1, 1, [P(BODY)])])
    assert kinds(doc(P("<표 1> 요약"), named)) == ["caption", "table"]


def test_picture_grid_becomes_figures_with_their_captions():
    grid = RawTable(
        key=9,
        cells=[
            RawCell(0, 0, 1, 1, [RawFigure(1, image="a")]),
            RawCell(0, 1, 1, 1, [RawFigure(2, image="b")]),
            RawCell(1, 0, 1, 1, [P("[그림 1] 앞")]),
            RawCell(1, 1, 1, 1, [P("[그림 2] 뒤")]),
        ],
    )
    found = doc(grid)
    assert kinds(found) == ["figure", "caption", "figure", "caption"]
    assert [b.targets for b in found.blocks if b.kind == "caption"] == [["b0001"], ["b0003"]]


def test_nested_table_is_written_as_text_and_reported():
    outer = box(1, ("안쪽", ""), ("값", "3"))
    outer.cells[1].items = [box(2, ("가", "나"), ("다", "라"))]
    found = doc(outer)
    assert found.blocks[0].table.cells[1].text == "가 | 나\n다 | 라"
    assert [(i.code, i.count) for i in found.issues] == [("nested_table", 1)]


# ── 제목 잇기 ──────────────────────────────────────────────
def test_captions_reach_over_unit_lines():
    found = doc(P("<표 1> 건수"), P("(단위: 건)"), box(1, ("해", "값"), ("첫째", "3")))
    assert found.blocks[0].targets == ["b0003"]
    assert found.blocks[2].caption == "b0001"


def test_captions_follow_the_habit_of_the_document():
    """표 제목을 아래에 다는 문서 — 사이에 낀 제목이 다음 표에 잘못 붙지 않는다."""
    rows = (("해", "값"), ("첫째", "3"))
    found = doc(box(1, *rows), P("표 1. 앞"), box(2, *rows), P("표 2. 뒤"))
    assert [b.targets for b in found.blocks if b.kind == "caption"] == [["b0001"], ["b0003"]]


def test_caption_without_its_table_is_reported_as_lost():
    found = doc(P("제 1 장 서론", size=20.0), P("<표 7> 사라진 표"), P(BODY))
    assert [(x.kind, x.reason, x.name, x.block, x.path) for x in found.lost] == [
        ("table", "not_found", "<표 7> 사라진 표", "b0002", ["제 1 장 서론"])
    ]


# ── 그림 ───────────────────────────────────────────────────
def test_images_attach_in_order_and_failures_are_reported():
    found = doc(
        RawFigure(1, image="one"),
        P("[그림 1] 앞"),
        RawFigure(2, image="two"),
        P("[그림 2] 뒤"),
        RawFigure(3, lost="chart"),
        P("[그림 3] 차트"),
    )
    asked = []

    def load(name):
        asked.append(name)
        if name == "two":
            return "", None, "over_budget"
        return "i001", SourceImage(media_type="image/png", width=4, height=3, data=b"x"), ""

    images = structure.attach_images(found, load)
    assert asked == ["one", "two"] and list(images) == ["i001"]
    first = found.blocks[0].figure
    assert (first.image, first.width, first.height) == ("i001", 4, 3)
    assert [(x.reason, x.name) for x in found.lost] == [
        ("over_budget", "[그림 2] 뒤"),
        ("chart", "[그림 3] 차트"),
    ]
    assert structure.consistent(found, images)
    assert not structure.consistent(found, {})  # 그림 번호가 가리키는 것이 없다


def test_consistent_rejects_dangling_numbers():
    found = doc(P("<표 1> 건수"), box(1, ("해", "값"), ("첫째", "3")))
    assert structure.consistent(found, {})
    found.blocks[0].targets = ["b0099"]
    assert not structure.consistent(found, {})


def test_asides_and_truncation():
    found = doc(
        P(BODY),
        P(BODY),
        asides=[RawAside(kind="footnote", text="지어낸 자료", near=1)],
        truncated=True,
    )
    note = found.asides[0]
    assert (note.kind, note.text, note.near) == ("footnote", "지어낸 자료", "b0002")
    assert [i.code for i in found.issues] == ["truncated"]


def test_same_input_gives_the_same_numbers():
    def make():
        return doc(P("제 1 장 서론", size=20.0), P(BODY), box(1, ("해", "값"), ("첫째", "3")))

    assert make() == make()
    assert [b.id for b in make().blocks] == ["b0001", "b0002", "b0003"]
