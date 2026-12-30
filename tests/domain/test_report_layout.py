"""연구보고서의 구성·번호 규칙과 설정 (ADR 0137)."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from rra.domain.models.final_report import (
    Appendix,
    Chapter,
    FigureBlock,
    FinalReport,
    Front,
    Paragraph,
    Reference,
    Researcher,
    Section,
    TableBlock,
)
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.rules import report_layout as layout

CONFIG = Path(__file__).parents[2] / "config" / "final_report.yaml"


@pytest.fixture(scope="module")
def raw() -> dict:
    return yaml.safe_load(CONFIG.read_text("utf-8"))


@pytest.fixture(scope="module")
def cfg(raw) -> FinalReportSettings:
    return FinalReportSettings.model_validate(raw)


def _section(i: int, level: int, *blocks) -> Section:
    return Section(id=f"s{i}", title=f"제목{i}", level=level, blocks=list(blocks))


def _report() -> FinalReport:
    pointer = Paragraph(id="p1", text="{{표:t2}} 와 {{그림:f1}}")
    return FinalReport(
        chapters=[
            Chapter(id="c1", title="서론", sections=[_section(1, 1, pointer)]),
            Chapter(
                id="c2",
                title="분석",
                sections=[
                    _section(2, 1, TableBlock(id="t1", title="가"), TableBlock(id="t2")),
                    _section(3, 2, FigureBlock(id="f1", title="나")),
                    _section(4, 3),
                    _section(5, 3),
                    _section(6, 4),
                    _section(7, 5),
                    _section(8, 1, TableBlock(id="t3", title="다")),
                    _section(9, 2),
                ],
            ),
        ],
        appendices=[
            Appendix(id="a1", title="설문지", blocks=[TableBlock(id="t4", title="문항")]),
            Appendix(id="a2", title="자료"),
        ],
    )


def test_headings_follow_the_regulation_shapes(cfg):
    n = layout.number(_report(), cfg.layout)
    got = [n.headings[i] for i in ["c1", "s1", "c2", *(f"s{i}" for i in range(2, 10))]]
    assert got == [
        "제 1 장 서론", "1.1 제목1", "제 2 장 분석", "2.1 제목2", "2.1.1 제목3", "가. 제목4",
        "나. 제목5", "1) 제목6", "① 제목7", "2.2 제목8", "2.2.1 제목9",
    ]  # fmt: skip
    assert n.headings["a2"] == "부록 2 : 자료"


def test_objects_are_counted_in_each_chapter_and_each_kind(cfg):
    n = layout.number(_report(), cfg.layout)
    assert {k: n.numbers[k] for k in ("t1", "t2", "f1", "t3", "t4")} == {
        "t1": "2.1", "t2": "2.2", "f1": "2.1", "t3": "2.3", "t4": "부록 1.1",
    }  # fmt: skip
    assert n.captions["t1"] == "< 표 2.1 >  가"
    assert n.captions["t2"] == "< 표 2.2 >"  # 제목이 없으면 번호만
    assert [x.text for x in n.figures] == ["그림 2.1  나"]
    assert [x.id for x in n.tables] == ["t1", "t2", "t3", "t4"]


def test_pointers_become_numbers_and_missing_ones_are_told(cfg):
    report = _report()
    n = layout.number(report, cfg.layout)
    assert n.text(report.chapters[0].sections[0].blocks[0].text) == "표 2.2 와 그림 2.1"
    assert n.broken == ()
    report.chapters[1].sections[0].blocks.pop()  # 표 t2 를 뺐다
    report.practical.append(Paragraph(id="p9", text="{{표:f1}}"))  # 그림을 표라고 가리켰다
    n = layout.number(report, cfg.layout)
    assert n.text("{{표:t2}}") == "(없어진 표)"
    assert [(b.paragraph, b.target, b.word) for b in n.broken] == [
        ("p1", "t2", "표"), ("p9", "f1", "표"),
    ]  # fmt: skip


def test_pointers_in_cells_and_notes_are_seen(cfg):
    table = TableBlock(id="t1", rows=[[{"text": "{{그림:f7}}"}]], notes=["{{표:t8}}"])
    report = FinalReport(chapters=[Chapter(id="c1", title="가", sections=[_section(1, 1, table)])])
    assert {b.target for b in layout.number(report, cfg.layout).broken} == {"f7", "t8"}


def test_skipped_levels_never_make_a_zero(cfg):
    chapter = Chapter(
        id="c1", title="가", sections=[_section(i, n) for i, n in enumerate([3, 3, 1, 4, 2])]
    )  # noqa: E501
    n = layout.number(FinalReport(chapters=[chapter]), cfg.layout)
    assert [n.numbers[f"s{i}"] for i in range(5)] == ["1.1", "1.2", "1.3", "1.3.1", "1.3.2"]


def test_contents_follow_the_component_order(cfg, raw):
    n = layout.number(_report(), cfg.layout)
    ids = [x.id for x in n.toc]
    assert ids[:6] == ["submission", "summary", "toc", "table_list", "figure_list", "c1"]
    assert ids[-4:] == ["references", "a1", "a2", "bibliographic"]
    assert "practical" not in ids and "body" not in ids
    # 구성을 더하고 옮기는 것은 설정 한 줄이다
    import copy

    changed = copy.deepcopy(raw)
    extra = {"key": "thanks", "title": "감사의 글", "body": "fields", "in_toc": True}
    changed["layout"]["components"].insert(3, extra)
    changed["layout"]["captions"]["number"] = "{chapter}-{n}"
    new = layout.number(_report(), FinalReportSettings.model_validate(changed).layout)
    assert [x.text for x in new.toc[:3]] == ["제출문", "감사의 글", "요약문"]
    assert new.captions["t1"] == "< 표 2-1 >  가"


def test_the_fourteen_components_are_in_the_regulation_order(cfg):
    assert [c.key for c in cfg.layout.components] == [
        "cover", "inner_cover", "submission", "summary", "toc", "table_list", "figure_list",
        "body", "references", "practical", "participation", "appendices", "colophon",
        "bibliographic",
    ]  # fmt: skip
    by = {c.key: c for c in cfg.layout.components}
    assert (by["submission"].page_numbers, by["body"].page_numbers) == ("roman", "arabic")
    assert by["submission"].restart_numbers and by["body"].restart_numbers
    assert cfg.layout.page.text_width_mm == 150
    assert cfg.enabled is False


def test_page_labels(cfg):
    assert layout.page_label(4, "roman", cfg.layout) == "- iv -"
    assert layout.page_label(1, "arabic", cfg.layout) == "- 1 -"
    assert layout.page_label(1, "none", cfg.layout) == ""
    assert [layout.roman(n) for n in (9, 14, 40, 99)] == ["ix", "xiv", "xl", "xcix"]


def test_sequences_go_past_the_first_row():
    assert [layout.sequence(n, "hangul") for n in (1, 14, 15)] == ["가", "하", "거"]
    assert [layout.sequence(n, "circled") for n in (1, 20, 21, 36, 51)] == list("①⑳㉑㊱") + ["51"]


def test_korean_references_come_first():
    refs = [
        Reference(id="r1", text="Zeta, Title", lang="en"),
        Reference(id="r2", text="나 연구원, 제목"),
        Reference(id="r3", text="alpha, Title", lang="en"),
        Reference(id="r4", text="가 연구원, 제목"),
        Reference(id="r5", text="  "),
    ]
    assert [r.id for r in layout.ordered_references(refs)] == ["r4", "r2", "r3", "r1"]


def test_bibliographic_uses_typed_values_first(cfg):
    report = FinalReport.model_validate(
        {
            "front": {
                "title": "지어낸 과제",
                "researchers": [{"name": "아무개", "affiliation": "가 연구실"}, {"name": ""}],
                "bibliographic": {"period": "직접 적음", "price": "비매품"},
                "period": "2026",
            },
            "summary": {"result": [{"id": "p1", "text": "첫째"}, {"id": "p2", "text": "둘째"}]},
        }
    )
    rows = {k: v for k, _, v in layout.bibliographic(report, cfg.layout)}
    assert rows["title_ko"] == "지어낸 과제"
    assert rows["period"] == "직접 적음" and rows["price"] == "비매품"
    assert rows["researchers"] == "아무개(가 연구실)"
    assert rows["abstract_ko"] == "첫째\n둘째"
    assert rows["sponsor"] == ""  # 모르는 칸은 빈칸


def test_bibliographic_labels_carry_the_number(cfg):
    labels = [label for _, label, _ in layout.bibliographic(FinalReport(), cfg.layout)]
    assert labels[0] == "(1) 출판물 고유번호" and labels[-1] == "(18) 가격"
    assert labels[3:6] == ["(4) 제목/부제(한글)", "(4) 제목/부제(영문)", "(5) 연구기간"]
    assert labels[12:14] == ["(12) 초록(한글)", "(12) 초록(영문)"]


def test_bibliographic_rows_lose_no_field(cfg):
    every = [f.key for f in cfg.layout.bibliographic]
    rows = layout.bibliographic_rows(cfg.layout)
    assert [k for row in rows for k in row] == every
    assert [len(r) for r in rows] == [3, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 4]
    extra = cfg.layout.bibliographic[0].model_copy(update={"key": "extra"})
    more = cfg.layout.model_copy(update={"bibliographic": (*cfg.layout.bibliographic, extra)})
    assert layout.bibliographic_rows(more)[-1] == ("extra",)


def test_rows_with_an_unknown_or_repeated_field_are_refused(raw):
    import copy

    for row in (["nope"], ["price"], []):
        bad = copy.deepcopy(raw)
        bad["layout"]["bibliographic_rows"].append(row)
        with pytest.raises(ValidationError):
            FinalReportSettings.model_validate(bad)


def test_submission_lines(cfg):
    part = cfg.layout.component("submission")
    report = FinalReport.model_validate(
        {
            "front": {
                "submit_date": "2030. 1. 2.",
                "organization": "예시기관",
                "researchers": [
                    {"role": "책임자", "affiliation": "가 처", "rank": "연구원", "name": "나다"},
                    {"affiliation": "라 처", "name": "{label}"},
                    {},
                ],
                "advisors": [{"organization": "예시대학교", "name": "마바"}],
            }
        }
    )
    lines = layout.field_lines(report, part)
    assert [(x.text, x.align) for x in lines] == [
        ("2030. 1. 2.", "center"),
        ("연구수행기관 : 예시기관", None),
        ("책임자 : 가 처 연구원 나다", None),
        ("연구수행자 : 라 처 {label}", None),
        ("자문 : 예시대학교 마바", None),
    ]
    assert not any(x.blank for x in lines)
    empty = layout.field_lines(FinalReport(), part)
    assert [x.blank for x in empty] == ["제출일자", "연구수행기관", "연구수행자", "자문"]
    assert [x.text for x in empty] == ["", "연구수행기관 :", "연구수행자 :", "자문 :"]


def test_item_titles_and_the_number_box(cfg):
    parts = cfg.layout
    assert layout.item_titles(parts.component("summary"))[:2] == ["1. 연구제목", "2. 연구기간"]
    assert layout.item_titles(parts.component("colophon"))[0] == "발행인"
    report = FinalReport.model_validate(
        {"report_kind": "interim", "front": {"registration_no": "12-3"}}
    )
    box = layout.number_box(report, parts.cover)
    assert [(x.text, x.boxed, x.blank) for x in box] == [
        ("발간등록번호", False, ""),
        ("등록번호 12-3", True, ""),
        ("분류번호", True, "분류번호"),
        ("Interim Report", False, ""),
    ]


def test_pointers_in_titles_front_and_references_are_seen(cfg):
    report = FinalReport.model_validate(
        {
            "front": {
                "title": "{{표:z1}}",
                "researchers": [{"name": "{{표:z2}}"}],
                "bibliographic": {"price": "{{그림:z3}}"},
            },
            "chapters": [
                {"id": "c1", "title": "{{표:z4}}", "sections": [{"id": "s1", "title": "{{표:z5}}"}]}
            ],
            "appendices": [{"id": "a1", "title": "{{표:z6}}"}],
            "references": [{"id": "r1", "text": "{{표:z7}}"}],
        }
    )
    broken = layout.number(report, cfg.layout).broken
    assert sorted(b.target for b in broken) == [f"z{i}" for i in range(1, 8)]
    assert {b.paragraph for b in broken} == {"front", "c1", "s1", "a1", "r1"}


def test_depths_follow_the_headings(cfg):
    n = layout.number(_report(), cfg.layout)
    assert {x.id: x.depth for x in n.toc if x.id in n.depths} == n.depths
    assert n.depths["c1"] == n.depths["a1"] == 0


def test_duplicate_ids_are_found():
    report = _report()
    assert layout.duplicate_ids(report) == []
    report.practical.append(Paragraph(id="p1"))
    report.appendices[1].blocks.append(FigureBlock(id="c1"))
    assert layout.duplicate_ids(report) == ["c1", "p1"]


def test_layout_refuses_repeated_or_missing_parts(raw):
    import copy

    for change in ("twice", "no_body"):
        bad = copy.deepcopy(raw)
        parts = bad["layout"]["components"]
        if change == "twice":
            parts.append(parts[0])
        else:
            parts[:] = [p for p in parts if p["body"] != "chapters"]
        with pytest.raises(ValidationError):
            FinalReportSettings.model_validate(bad)


def test_bad_ids_and_images_are_refused():
    for bad in ("", "P1", "a b", "../x"):
        with pytest.raises(ValidationError):
            Paragraph(id=bad)
    with pytest.raises(ValidationError):
        FigureBlock(id="f1", image="../../etc")


def test_a_line_with_only_a_role_stays_with_its_name_left_blank():
    people = [Researcher(role="실무책임자"), Researcher(), Researcher(name="가나")]
    front = Front(researchers=people)
    assert layout._people(FinalReport(front=front), "front.researchers") == [
        ("실무책임자", ""),
        ("", "가나"),
    ]
    assert layout._people(FinalReport(), "front.title") is None
