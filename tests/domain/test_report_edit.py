"""사람이 고친 연구보고서 받기와 앱이 바꾸기 (ADR 0137)."""

from __future__ import annotations

import pytest

from rra.composition import load_settings
from rra.config_loader import feature_config
from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import PlanChapter, PlanSection, ReportPlan
from rra.domain.rules import report_edit

CFG = feature_config(load_settings(), "final_report", FinalReportSettings)
REF = {"source": "src1", "block": "b0001", "page": 3, "heading": None}
NOW = FinalReport.model_validate(
    {
        "front": {"title": "지어낸 제목", "period": "한 해"},
        "front_refs": {"period": [REF]},
        "chapters": [
            {"id": "c1", "title": "서론", "status": "written", "sections": [
                {"id": "s1", "title": "가", "blocks": [
                    {"kind": "paragraph", "id": "p1", "text": "“옮긴 글”이다.", "refs": [REF],
                     "quote": True, "bold": ["옮긴"]},
                    {"kind": "paragraph", "id": "p2", "text": "", "refs": [REF],
                     "needs": ["number:n1"]},
                    {"kind": "table", "id": "t1", "title": "표", "refs": [REF],
                     "rows": [[{"text": "7", "colspan": 2}]]},
                    {"kind": "figure", "id": "f1", "title": "그림", "refs": [REF],
                     "image": "a" * 64, "width_mm": 10, "height_mm": 10},
                ]},
            ]},
            {"id": "c2", "title": "결론", "status": "written", "sections": []},
        ],
        "references": [{"id": "r1", "text": "지어낸 책", "source_id": "src1"}],
    }
)  # fmt: skip


def edited(change) -> FinalReport:
    data = NOW.model_dump(mode="json")
    change(data["chapters"][0]["sections"][0]["blocks"], data)
    return report_edit.guard(NOW, data, CFG)


def first(report: FinalReport):
    return report.chapters[0].sections[0].blocks


def test_nothing_changed_is_nothing_changed():
    assert edited(lambda b, d: None) == NOW


def test_changed_text_becomes_the_users_but_keeps_where_it_came_from():
    p = first(edited(lambda b, d: b[0].update(text="내가 고친 글이다.", refs=[], origin="ai")))[0]
    assert (p.origin, p.quote, p.bold) == ("user", False, [])
    assert p.refs == first(NOW)[0].refs


def test_sources_cannot_be_forged():
    fake = {"source": "src9", "block": "b0009", "page": 1, "heading": None}

    def change(b, d):
        b[0]["refs"] = [fake]
        new = {"kind": "paragraph", "id": "mine", "text": "새 글", "refs": [fake], "quote": True}
        b.append({**new, "origin": "source", "needs": ["number:n1"]})
        d["front_refs"] = {"title": [fake]}
        d["references"].append({"id": "r9", "text": "새 책", "source_id": "src9"})

    out = edited(change)
    mine = first(out)[-1]
    assert first(out)[0].refs == first(NOW)[0].refs
    assert (mine.refs, mine.quote, mine.origin, mine.needs) == ([], False, "user", [])
    assert out.front_refs == NOW.front_refs and out.references[-1].source_id is None


def test_writing_into_an_empty_place_settles_it():
    p = first(edited(lambda b, d: b[1].update(text="52건이다.")))[1]
    assert p.needs == [] and p.origin == "user"
    p = first(edited(lambda b, d: b[1].update(needs=[])))[1]
    assert p.needs == ["number:n1"]


def test_a_front_value_the_user_changed_is_not_from_the_source_any_more():
    assert edited(lambda b, d: d["front"].update(period="두 해")).front_refs == {}


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (lambda b, d: b[2]["rows"][0].append({"text": "8"}), "줄과 칸"),
        (lambda b, d: b[2]["rows"][0][0].update(colspan=1), "줄과 칸"),
        (lambda b, d: b[3].update(id="f2"), "올린 자료에서만"),
        (lambda b, d: b.append(dict(b[0])), "같은 번호"),
        (lambda b, d: b[0].update(text="가" * 100_000), "자까지"),
        (lambda b, d: d["chapters"].pop(0), "첫 장"),
        (lambda b, d: d["chapters"].pop(), "마지막 장"),
        (lambda b, d: d["chapters"].clear(), "첫 장"),
        (lambda b, d: b[0].update(kind="비밀"), "."),
        (lambda b, d: d.update(zz=1), "."),
    ],
)
def test_refused(change, words):
    with pytest.raises(report_edit.EditRejected, match=words) as caught:
        edited(change)
    assert "비밀" not in str(caught.value)


def test_a_figure_keeps_its_picture():
    f = first(edited(lambda b, d: b[3].update(image="b" * 64, width_mm=999, title="새 제목")))[3]
    assert (f.image, f.width_mm, f.title) == ("a" * 64, 10, "새 제목")


def test_chapters_need_an_outline_first():
    with pytest.raises(report_edit.EditRejected, match="목차"):
        report_edit.guard(FinalReport(), NOW.model_dump(mode="json"), CFG)


def plan(units=("src1:b0001",)) -> ReportPlan:
    return ReportPlan(
        chapters=[
            PlanChapter(
                id="c1", title="서론", sections=[PlanSection(id="s1", title="가", units=units)]
            ),
            PlanChapter(id="c2", title="결론"),
        ]
    )


def test_a_new_outline_keeps_text_and_asks_to_rewrite_only_changed_chapters():
    same = report_edit.follow_plan(NOW, plan(), plan())
    assert [c.status for c in same.chapters] == ["written", "written"]
    other = report_edit.follow_plan(NOW, plan(("src1:b0002",)), plan())
    assert [c.status for c in other.chapters] == ["planned", "written"]
    assert first(other) == first(NOW)
