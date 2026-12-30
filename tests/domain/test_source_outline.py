"""올린 자료로 목차를 짜는 규칙 (ADR 0137) — 지어낸 자료."""

from __future__ import annotations

import pytest

from rra.composition import load_settings
from rra.config_loader import feature_config
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import PlanAppendix, PlanChapter, PlanSection, ReportPlan
from rra.domain.rules import source_outline as so
from tests.tools.report_docs import doc, figure, table

CFG = feature_config(load_settings(), "final_report", FinalReportSettings).outline
A = doc(
    "표지에 적힌 이름",
    "목차",
    "1 서론 ······ 1",
    "1. 서론",
    "1.1 연구의 목적",
    "목적을 말한다.",
    "1.2 추진 방법",
    "방법을 말한다.",
    "2. 배수로",
    "2.1 해마다의 건수",
    "건수를 말한다.",
    table("배수로 막힘 건수", [["해", "건수"], ["첫째 해", "7"]]),
    "3. 결론",
    "끝을 말한다.",
    "참고문헌",
    "지어낸 책, 첫째 권",
    "부록 가. 조사표",
    "조사표의 글이다.",
)
B = doc(
    "1. 배수로",
    "1.1 자리마다의 차이",
    "차이를 말한다.",
    figure("배수로 그림"),
    "2. 난간",
    "난간을 말한다.",
)
DOCS = {"src1": A, "src2": B}
UNITS = so.all_units(DOCS, CFG)


def titles(plan: ReportPlan) -> list[tuple[str, list[str]]]:
    return [(c.title, [s.title for s in c.sections]) for c in plan.chapters]


def unit(title: str) -> str:
    return next(u.id for u in UNITS if u.title == title)


def test_units_know_what_is_not_the_body():
    roles = {u.title: u.role for u in UNITS}
    assert roles["목차"] == "skip" and roles["참고문헌"] == "reference"
    assert roles["조사표"] == "appendix" and roles["해마다의 건수"] == "body"
    assert UNITS[0].role == "skip"  # 첫 제목 앞은 표지


def test_a_file_without_headings_is_all_body():
    [one] = so.units_of("src1", doc("글만 있다.", "또 있다."), CFG)
    assert one.role == "body" and len(one.blocks) == 2


def test_long_text_without_headings_is_cut_into_units():
    many = so.units_of("src1", doc(*["글이다."] * (CFG.unit_blocks + 1)), CFG)
    assert [len(u.blocks) for u in many] == [CFG.unit_blocks, 1]


def test_rule_plan_joins_same_named_chapters_and_keeps_intro_and_conclusion():
    plan = so.rule_plan(UNITS, DOCS, CFG)
    assert titles(plan) == [
        ("서론", list(CFG.intro_sections)),
        ("배수로", ["해마다의 건수", "자리마다의 차이"]),
        ("난간", ["난간"]),
        ("결론", ["요약 및 결론"]),
    ]
    intro = plan.chapters[0].sections
    assert intro[0].units == [unit("연구의 목적")] and intro[2].units == [unit("추진 방법")]
    assert plan.chapters[-1].sections[0].units == [unit("결론")]
    assert [a.title for a in plan.appendices] == ["조사표"]
    left, objects = so.leftovers(plan, UNITS, DOCS)
    assert (left, objects) == ([], [])


def test_arrange_drops_unknown_and_repeated_sources():
    first = unit("해마다의 건수")
    plan = ReportPlan(
        chapters=[
            PlanChapter(id="", title="결론", role="conclusion", sections=[]),
            PlanChapter(
                id="",
                title="가운데",
                sections=[
                    PlanSection(id="", title="가", units=[first, "src9:b0001", first]),
                    PlanSection(id="", title="나", units=[first]),
                ],
            ),
            PlanChapter(id="", title="빈 장", sections=[PlanSection(id="", title="없음")]),
        ]
    )
    out = so.arrange(plan, UNITS, DOCS, CFG)
    assert [c.title for c in out.chapters] == ["서론", "가운데", "결론"]
    assert [s.units for s in out.chapters[1].sections] == [[first], []]
    left, objects = so.leftovers(out, UNITS, DOCS)
    assert unit("난간") in [u.id for u in left]
    assert objects == ["src2:b0005"]  # 놓을 곳 없는 그림도 말한다


def test_leftovers_do_not_name_the_cover_or_the_references():
    empty = so.arrange(ReportPlan(), UNITS, DOCS, CFG)
    left, _ = so.leftovers(empty, UNITS, DOCS)
    assert {u.role for u in left} <= {"body", "appendix"}


def ok_plan() -> ReportPlan:
    return so.rule_plan(UNITS, DOCS, CFG)


def broken(change) -> ReportPlan:
    plan = ok_plan().model_copy(deep=True)
    change(plan)
    return plan


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (lambda p: p.chapters.pop(0), "첫 장"),
        (lambda p: p.chapters.pop(), "마지막 장"),
        (lambda p: p.chapters[0].sections.reverse(), "차례"),
        (lambda p: p.chapters[1].sections[0].units.append("src9:b0001"), "없는 자료"),
        (lambda p: p.chapters[1].sections[0].objects.append("src1:b0003"), "없는 표·그림"),
        (lambda p: p.chapters[2].sections[0].units.append(unit("해마다의 건수")), "두 곳"),
        (lambda p: setattr(p.chapters[1], "title", " "), "빈 장"),
        (lambda p: setattr(p.chapters[1].sections[0], "title", ""), "빈 절"),
        (lambda p: setattr(p.chapters[1], "id", "c1"), "겹칩니다"),
        (lambda p: setattr(p.chapters[1], "title", "가" * 500), "자까지"),
        (lambda p: p.appendices.append(PlanAppendix(id="", title="", units=["x"])), "없는 자료"),
        (lambda p: p.chapters.extend([p.chapters[1]] * 100), "까지"),
    ],
)
def test_the_users_outline_is_refused_with_a_reason(change, words):
    with pytest.raises(so.PlanRejected, match=words):
        so.check(broken(change), UNITS, DOCS, CFG)


def test_the_users_outline_keeps_its_ids_and_order():
    plan = ok_plan().model_copy(deep=True)
    plan.chapters[1], plan.chapters[2] = plan.chapters[2], plan.chapters[1]
    out = so.check(plan, UNITS, DOCS, CFG)
    assert [c.id for c in out.chapters] == [c.id for c in plan.chapters]
    assert out.by == "user"


def test_objects_follow_their_unit_unless_moved():
    plan = ok_plan().model_copy(deep=True)
    spots = so.placed(plan, UNITS, DOCS)
    sid = plan.chapters[1].sections[0].id
    [key] = spots[sid].objects
    plan.chapters[2].sections[0].objects.append(key)
    moved = so.placed(so.check(plan, UNITS, DOCS, CFG), UNITS, DOCS)
    assert moved[sid].objects == ()
    assert key in moved[plan.chapters[2].sections[0].id].objects


# ── 번호는 되쓰지 않는다 ───────────────────────────────────────
def test_new_lines_get_numbers_never_used_before():
    plan = ok_plan().model_copy(deep=True)
    plan.chapters[1].id = plan.chapters[1].sections[0].id = ""
    out = so.check(plan, UNITS, DOCS, CFG, {"c": 40, "s": 70})
    assert (out.chapters[1].id, out.chapters[1].sections[0].id) == ("c41", "s71")


def test_a_renewed_plan_keeps_only_numbers_of_the_same_lines():
    before = ok_plan()
    other = before.model_copy(deep=True)
    other.chapters[1].sections[0].units.reverse()
    other.chapters[1].sections[0].units.append(other.chapters[2].sections[0].units.pop())
    out = so.renewed(other, before, so.last_parts({}, so.plan_ids(before)))
    assert out.chapters[0] == before.chapters[0]
    assert out.chapters[1].sections[0].id not in so.plan_ids(before)
    assert out.chapters[2].sections[0].id not in so.plan_ids(before)


def test_too_many_proposed_chapters_are_cut_and_told():
    cfg = CFG.model_copy(update={"max_chapters": 3})
    body = [
        PlanChapter(id="", title=t, sections=[PlanSection(id="", title=t, units=[unit(u)])])
        for t, u in (("가", "해마다의 건수"), ("나", "난간"))
    ]
    out = so.arrange(ReportPlan(chapters=body), UNITS, DOCS, cfg)
    assert [c.title for c in out.chapters] == ["서론", "가", "결론"]
    assert unit("난간") in [u.id for u in so.leftovers(out, UNITS, DOCS)[0]]


def test_lines_of_a_dropped_source_go():
    out = so.without_sources(ok_plan(), {"src1"})
    assert "src2:" not in out.model_dump_json() and "src1:" in out.model_dump_json()
