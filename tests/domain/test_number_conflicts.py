"""자료마다 다른 숫자 찾기 (ADR 0137)."""

from __future__ import annotations

import random

import pytest

from rra.domain.models.final_report import Chapter, FinalReport, Paragraph, Ref, Section
from rra.domain.models.final_report_work import ReportWork
from rra.domain.rules import number_conflicts as nc
from rra.domain.rules import number_marks
from tests.tools.report_docs import doc, table

HEAD = ("1. 배수로 점검", "1.1 해마다의 건수")


def find(a, b, **kw):
    return nc.find({"src1": a, "src2": b}, **kw)


def said(text: str):
    return doc(*HEAD, text)


def said2(*texts: str):
    return doc(*HEAD, *texts)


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


def test_inside_one_file():
    """같은 자리의 분명한 항목은 다른 숫자, 짧은 항목이나 다른 자리의 것은 확실하지 않다."""
    [c] = nc.find(
        {"src1": said2("셋째 해의 막힘 건수는 52건이다.", "셋째 해의 막힘 건수는 56건이다.")}
    )
    assert c.sure and [r.source for s in c.sides for r in s.refs] == ["src1", "src1"]
    [c] = nc.find({"src1": said2("막힘 건수는 52건이다.", "막힘 건수는 56건이다.")})
    assert not c.sure
    far = doc(*HEAD, "셋째 해 막힘 건수는 52건이다.", "2. 맺음", "셋째 해 막힘 건수는 56건이다.")
    [c] = nc.find({"src1": far})
    assert not c.sure
    # 한 문단 안의 두 수는 앞뒤를 견준 것이기 쉽다
    assert nc.find({"src1": said("막힘 건수는 52건이다. 막힘 건수는 30건이다.")}) == []


@pytest.mark.parametrize(
    ("a", "b", "values"),
    [
        ("셋째 해에 막힘이 52건 발생했다.", "셋째 해에 막힘이 56건 발생했다.", ["52건", "56건"]),
        ("배수로 47곳에서 막힘이 생겼다.", "배수로 52곳에서 막힘이 생겼다.", ["47곳", "52곳"]),
        ("막힘 건수: 52건", "막힘 건수: 56건", ["52건", "56건"]),
        ("접착력은 12.4MPa이다.", "접착력은 14.2MPa이다.", ["12.4MPa", "14.2MPa"]),
    ],
)
def test_other_ways_of_saying_a_number(a, b, values):
    [c] = find(said(a), said(b))
    assert [s.value for s in c.sides] == values


@pytest.mark.parametrize(
    "text",
    [
        "교체 전 막힘 건수는 52건, 교체 후 막힘 건수는 30건이다.",
        "2024년 막힘 건수는 52건이고 2025년 막힘 건수는 56건이다.",
        "막힘은 312곳 가운데 47곳이고 부식은 9곳이다.",
        "새 방식의 비용은 18.5% 낮았고 옛 방식의 비용은 3% 높았다.",
    ],
)
def test_the_same_text_twice_is_never_a_conflict(text):
    assert find(said(text), said(text)) == []


def test_a_cell_and_the_text_that_tells_it():
    grid = table("연도별 막힘", [["해", "막힘(건)", "부식(건)"], ["첫째 해", "41", "9"]])
    cells = doc(*HEAD, grid)
    [c] = find(cells, said("첫째 해의 막힘은 56건이다."))
    assert c.sure and [s.value for s in c.sides] == ["41", "56건"]
    assert find(cells, said("첫째 해의 막힘은 41건이다.")) == []
    assert find(cells, said("첫째 해의 부식은 9건이다.")) == []
    assert find(cells, said("첫째 해의 교체는 30건이다.")) == []  # 표에 없는 항목
    assert find(cells, said("첫째 해의 막힘은 56%이다.")) == []  # 다른 단위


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
    assert nc.doubt("셋째 해는 52건이다.", here, [unsure]) == ["unsure_number"]
    assert nc.doubt("셋째 해는 줄었다.", here, [unsure]) == []


def test_over_the_limit_is_told_and_marked():
    a = doc(*HEAD, *[f"{x} 자리의 막힘 건수는 5{i}건이다." for i, x in enumerate("가나다")])
    b = doc(*HEAD, *[f"{x} 자리의 막힘 건수는 9{i}건이다." for i, x in enumerate("가나다")])
    found = find(a, b)
    assert len(found) == 3
    last = found[2]
    here = [("src1", last.sides[0].refs[0].block)]
    text = f"막힘 건수는 {last.sides[0].value}이다."
    shown = nc.arrange(found, [], 2)
    assert [c.hidden for c in shown] == [False, False, True] and shown[2].id == last.id
    assert nc.involved(text, here, shown) == ([], [])  # 막지 않고
    assert nc.doubt(text, here, shown) == ["hidden_number"]  # 표시한다
    # 본문이 쓴 숫자가 먼저다
    assert nc.arrange(found, [(text, here)], 2)[0].id == last.id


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


# ── 항목을 말하는 여러 꼴 ─────────────────────────────────────
@pytest.mark.parametrize(
    ("a", "b", "values"),
    [
        (
            "진동 기준은 4.5mm/s이다.",
            "진동 관리 기준을 5.0mm/s로 정하였다.",
            ["4.5mm/s", "5.0mm/s"],
        ),
        ("필터는 6주마다 교체한다.", "필터의 교체 주기는 8주이다.", ["6주", "8주"]),
        ("손잡이 높이 90cm를 권한다.", "손잡이 높이를 110cm로 정하였다.", ["90cm", "110cm"]),
        ("손잡이 높이는 90cm이다.", "손잡이는 바닥에서 높이 110cm에 단다.", ["90cm", "110cm"]),
    ],
)
def test_values_set_or_measured(a, b, values):
    [c] = find(said(a), said(b))
    assert [s.value for s in c.sides] == values


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("시험 온도는 20도이다.", "보관 온도는 25도이다."),
        ("동쪽 문 높이는 200cm이고 서쪽 문 높이는 210cm이다.", "문 높이는 205cm이다."),
    ],
)
def test_two_things_with_a_common_word_are_not_one(a, b):
    assert find(said(a), said(b)) == []


def test_every_source_is_shown():
    nine, eleven = (said(f"고장 건수는 {n}건이다.") for n in (9, 11))
    [c] = nc.find({"src1": nine, "src2": eleven, "src3": eleven})
    assert [(s.value, [r.source for r in s.refs]) for s in c.sides] == [
        ("9건", ["src1"]),
        ("11건", ["src2", "src3"]),
    ]


def test_the_side_not_chosen_leaves_with_what_was_said_of_it():
    a = said("셋째 해의 막힘 건수는 52건이다. 막힘은 비 온 뒤에 늘었다.")
    b = said("셋째 해의 막힘 건수는 56건이다. 현장에서 센 것이다.")
    [c] = find(a, b)
    chosen = [c.model_copy(update={"chosen": "56건"})]
    [mine], [other] = ([(r.source, r.block) for r in s.refs] for s in c.sides)
    assert nc.blocks_of(chosen, [c.id]) == ([other], {mine})
    left = nc.without_lost(
        "셋째 해의 막힘 건수는 52건이다. 막힘은 비 온 뒤에 늘었다.", mine, chosen
    )
    assert left == "막힘은 비 온 뒤에 늘었다."
    whole = "셋째 해의 막힘 건수는 56건이다. 현장에서 센 것이다."
    assert nc.without_lost(whole, other, chosen) == whole
    assert nc.without_lost(whole, other, [c]) == whole  # 고르기 전에는 빼지 않는다


@pytest.mark.parametrize(
    ("text", "value", "want"),
    [
        ("물이 고인 9곳을 고쳤다.", "9곳", True),
        ("물이 고인 비율은 9%다.", "9곳", False),
        ("민원은 9건이었다.", "9곳", False),
        ("물이 고인 9개소를 고쳤다.", "9곳", True),
        ("막힘 건수는 52건이다.", "52", True),  # 표의 칸에는 단위가 없다
        ("거리는 1,200m다.", "1.2km", True),
    ],
)
def test_the_unit_must_be_the_same_too(text, value, want):
    assert nc.has(text, value) is want


# 같은 대상을 여러 자리에서 말하는 글 — 이름을 다 적은 것과 줄여 적은 것
TOLD = [
    "배수로가 막힌 역은 {n}곳이다.",
    "조사한 역 18곳 가운데 배수로가 막힌 역은 {n}곳이었다.",
    "배수로가 막힌 역 {n}곳에서 물이 고였다.",
    "배수로가 막힌 역은 모두 {n}곳으로 나타났다.",
]


def test_no_place_of_the_other_number_stays_silent():
    """같은 대상의 자리가 여럿일 때 — 하나를 고르면 고르지 않은 값을 옮긴 문장은 모두 표시된다."""
    found = 0
    for seed in range(300):
        rng = random.Random(seed)
        lines = {
            "src1": [t.format(n=11) for t in rng.sample(TOLD, rng.randint(1, 4))],
            "src2": [t.format(n=9) for t in rng.sample(TOLD, rng.randint(1, 4))],
        }
        docs = {s: said2(*told) for s, told in lines.items()}
        conflicts = nc.find(docs)
        if not conflicts:
            continue
        found += 1
        chosen = rng.choice(["9곳", "11곳"])
        picked = [
            c.model_copy(update={"chosen": chosen})
            for c in conflicts
            if chosen in [s.value for s in c.sides]
        ]
        paragraphs = [
            Paragraph(id=f"{s}-{b.id}", text=b.text, refs=[Ref(source=s, block=b.id)])
            for s, d in docs.items()
            for b in d.blocks
            if b.kind == "paragraph"
        ]
        rng.shuffle(paragraphs)
        section = Section(id="s1", blocks=paragraphs)
        before = FinalReport(chapters=[Chapter(id="c1", sections=[section])])
        was = ReportWork(number_conflicts=conflicts)
        now = ReportWork(number_conflicts=picked)
        after, _ = number_marks.mark(before, before, was, now)
        for p in after.chapters[0].sections[0].blocks:
            assert bool(p.checks) is (not nc.has(p.text, chosen)), (seed, p.text)
    assert found > 250


def test_a_repeated_place_joins_the_item_it_repeats():
    """표가 글의 값들을 다시 말하면 새 항목이 아니라 그 항목의 자리다 — 자리를 잃으면 표를 근거로 쓴
    문장에 표시가 붙지 않는다."""

    def one(n: int):
        rows = [["해", "막힘 건수"], ["셋째 해", str(n)]]
        told = table("해마다의 막힘 건수(건)", rows)
        return doc("1. 배수로", f"셋째 해의 막힘 건수는 {n}건이다.", told)

    docs = {"src1": one(52), "src2": one(56)}
    [found] = nc.find(docs)
    places = {(r.source, r.block) for s in found.sides for r in s.refs}
    assert places == {
        (k, b.id) for k, d in docs.items() for b in d.blocks if b.kind in ("paragraph", "table")
    }
