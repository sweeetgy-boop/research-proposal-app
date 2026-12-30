"""자료마다 다른 숫자 찾기 (ADR 0137)."""

from __future__ import annotations

import pytest

from rra.domain.rules import number_conflicts as nc
from tests.tools.report_docs import doc, table

HEAD = ("1. 배수로 점검", "1.1 해마다의 건수")


def find(a, b, **kw):
    return nc.find({"src1": a, "src2": b}, **kw)


def said(text: str):
    return doc(*HEAD, text)


def test_same_item_with_other_numbers():
    [c] = find(said("셋째 해의 막힘 건수는 52건이다."), said("셋째 해의 막힘 건수는 56건이다."))
    assert c.sure and [s.value for s in c.sides] == ["52건", "56건"] and c.chosen is None
    assert [s.refs[0].source for s in c.sides] == ["src1", "src2"]


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("셋째 해의 막힘 건수는 52건이다.", "셋째 해의 막힘 건수는 52건이다."),
        ("셋째 해의 막힘 건수는 약 1,200건이다.", "셋째 해의 막힘 건수는 1,234건이다."),
        ("셋째 해의 막힘 건수는 52건이다.", "둘째 해의 막힘 건수는 56건이다."),
        ("셋째 해의 막힘 건수는 52건이다.", "셋째 해의 막힘 비율은 56%이다."),
        ("조사한 거리는 1.2 km이다.", "조사한 거리는 1,200 m이다."),
    ],
)
def test_not_a_conflict(a, b):
    assert find(said(a), said(b)) == []


def test_one_file_alone_never_conflicts():
    a = doc(*HEAD, "막힘 건수는 52건이다.", "막힘 건수는 56건이다.")
    assert nc.find({"src1": a}) == []


def test_repeated_words_of_other_chapters_are_other_items():
    a = doc(
        "1. 배수로", "셋째 해의 건수는 52건이다.", "2. 난간", "셋째 해의 건수는 63건이다."
    )  # fmt: skip
    b = doc(
        "1. 배수로", "셋째 해의 건수는 52건이다.", "2. 난간", "셋째 해의 건수는 63건이다."
    )  # fmt: skip
    assert find(a, b) == []


def test_a_year_on_one_side_only_is_not_sure():
    [c] = find(
        said("2024년 조사에서 막힘 건수는 52건이다."), said("조사에서 막힘 건수는 56건이다.")
    )
    assert c.sure is False


def test_cells_with_the_same_title_row_and_column():
    def t(n):
        return doc(*HEAD, table("막힘 건수", [["해", "건수"], ["첫째 해", n], ["둘째 해", "7"]]))

    [c] = find(t("73"), t("75"))
    assert c.sure and "첫째 해" in c.item and [s.value for s in c.sides] == ["73", "75"]
    assert find(t("73"), t("73")) == []


def test_choices_survive_only_when_the_item_is_the_same():
    a, b = said("셋째 해의 막힘 건수는 52건이다."), said("셋째 해의 막힘 건수는 56건이다.")
    old = [c.model_copy(update={"chosen": "52건"}) for c in find(a, b)]
    assert nc.keep_choices(find(a, b), old)[0].chosen == "52건"
    other = find(a, said("셋째 해의 막힘 건수는 57건이다."))
    assert nc.keep_choices(other, old)[0].chosen is None


def test_involved_needs_the_source_and_the_value():
    [c] = find(said("셋째 해의 막힘 건수는 52건이다."), said("셋째 해의 막힘 건수는 56건이다."))
    here = [("src1", "b0003")]
    assert nc.involved("셋째 해는 52건이다.", here, [c]) == ([c.id], [])
    assert nc.involved("셋째 해는 줄었다.", here, [c]) == ([], [])
    assert nc.involved("셋째 해는 52건이다.", [("src1", "b0001")], [c]) == ([], [])
    chosen = c.model_copy(update={"chosen": "56건"})
    assert nc.involved("셋째 해는 52건이다.", here, [chosen]) == ([], [c.id])
    assert nc.involved("셋째 해는 56건이다.", here, [chosen]) == ([], [])
    unsure = c.model_copy(update={"sure": False})
    assert nc.involved("셋째 해는 52건이다.", here, [unsure]) == ([], [])


def test_limit():
    a = doc(*HEAD, *[f"{x} 자리의 막힘 건수는 5{i}건이다." for i, x in enumerate("가나다")])
    b = doc(*HEAD, *[f"{x} 자리의 막힘 건수는 9{i}건이다." for i, x in enumerate("가나다")])
    assert len(find(a, b, limit=2)) == 2


def test_a_number_keeps_its_id_when_sources_come_and_go():
    a = doc("1. 배수로", "셋째 해의 막힘 건수는 52건이다.")
    b = doc("1. 배수로", "셋째 해의 막힘 건수는 56건이다.")
    more = (
        doc("1. 난간", "첫해의 난간 교체 건수는 7건이다."),
        doc("1. 난간", "첫해의 난간 교체 건수는 9건이다."),
    )
    [one] = nc.find({"src1": a, "src2": b})
    many = nc.find({"src3": more[0], "src4": more[1], "src5": b, "src6": a})
    assert len(many) == 2 and len({c.id for c in many}) == 2
    assert [c.id for c in many if c.item == one.item] == [one.id]
    assert many[0].id != one.id  # 차례가 바뀌어도 같다
