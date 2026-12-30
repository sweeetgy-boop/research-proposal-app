"""연구보고서 알림 문구와 출처 표기 (ADR 0138)."""

import pytest

from rra.domain.models.final_report import (
    Appendix,
    Chapter,
    FinalReport,
    Front,
    Paragraph,
    Participation,
    Ref,
    Reference,
    Researcher,
    Section,
    TableBlock,
)
from rra.domain.rules import report_notices as rn
from rra.domain.rules.report_layout import number
from tests.final_report_sample import layout, sample


def _refs() -> list[Reference]:
    return [
        Reference(id="r1", text="Zebra", source_id="e", lang="en"),
        Reference(id="r2", text="하늘", source_id="b"),
        Reference(id="r3", text="가을", source_id="a"),
        Reference(id="r4", text="  ", source_id="blank"),
        Reference(id="r5", text="나무"),
    ]


def test_reference_numbers_follow_the_printed_order():
    assert rn.reference_numbers(_refs()) == {"a": 1, "b": 3, "e": 4}


def test_citation_page_then_heading_then_number_only():
    numbers = {"a": 1, "b": 3}
    refs = [
        Ref(source="b", block="x", page=14, heading="무시"),
        Ref(source="a", block="y", heading=" 분석 방법 "),
        Ref(source="b", block="z", page=14),
        Ref(source="gone", block="z", page=2),
        Ref(source="a", block="q"),
    ]
    twice = [*refs, Ref(source="gone", block="w"), Ref(source="other", block="w")]
    assert rn.citation(refs, numbers) == rn.Citation("[3, 14쪽; 1, 분석 방법; 1]", 1)
    assert rn.citation(twice, numbers).missing == 2  # 자료 하나는 한 번만 센다
    assert rn.citation(refs[3:4], numbers) == rn.Citation("", 1)
    assert rn.citation([], numbers) == rn.Citation("", 0)


@pytest.mark.parametrize("use", [bool, str, lambda c: f"{c}", lambda c: c or "", "".join])
def test_citation_cannot_be_used_as_text(use):
    """옛 꼴로 쓰면 늘 참이라 조용히 틀린다 — 바로 오류가 난다."""
    with pytest.raises(TypeError):
        use(rn.citation([Ref(source="a", block="x")], {"a": 1}))


@pytest.mark.parametrize("code", rn.CODES)
def test_every_message_is_complete(code):
    made = rn.notice(code, 2, ["표 1.1"])
    assert "{" not in made.message and made.message.endswith((".", "1.1"))
    assert made.count == 2


def test_long_name_lists_are_shortened_but_kept():
    names = [f"칸{i}" for i in range(rn.MAX_NAMES + 3)]
    made = rn.notice("blank_fields", 0, [*names, "칸0"])
    assert made.count == len(names) and made.names == tuple(names)
    assert made.message.endswith("외 3개") and f"칸{rn.MAX_NAMES}" not in made.message
    assert len(rn.notice("unknown_fields", 0, ["가" * 500]).names[0]) == 60


def _told(report: FinalReport) -> dict[str, rn.RenderNotice]:
    cfg = layout()
    return {n.code: n for n in rn.content_notices(report, cfg, number(report, cfg))}


def _chapter(id_: str, *blocks, **more) -> Chapter:
    sections = [Section(id=f"{id_}s", title="절", blocks=list(blocks))]
    return Chapter(id=id_, title="장", sections=sections, **more)


def test_a_complete_report_has_no_content_notice():
    assert _told(sample(2)[0]) == {}


def test_unfinished_and_empty_chapters_are_told():
    text = Paragraph(id="p1", text="쓴 글")
    told = _told(
        FinalReport(
            chapters=[
                _chapter("c1", text, status="written"),
                _chapter("c2", Paragraph(id="p2", text="조금"), status="failed"),
                _chapter("c3", status="writing"),
                _chapter("c4", Paragraph(id="p4")),
                _chapter("c5", Paragraph(id="p5", needs=["number:x"])),
                Chapter(id="c6", title="{{표:zz}}"),
            ],
            appendices=[
                Appendix(id="a1", title="양식"),
                Appendix(id="a2", blocks=[TableBlock(id="t1")]),
            ],
        )
    )
    assert told["chapter_failed"].names == ("제 2 장 장", "제 3 장 장")
    assert told["chapter_empty"].names == ("제 4 장 장", "제 6 장 (없어진 표)", "부록 1 : 양식")
    assert told["needs_check"].count == 1


def test_every_place_with_a_lost_source_is_counted_once():
    ok, lost = Ref(source="u1", block="b"), Ref(source="u9", block="b")
    report = FinalReport(
        references=[Reference(id="r1", text="가", source_id="u1")],
        chapters=[
            _chapter(
                "c1",
                Paragraph(id="p1", text="“가”", quote=True, refs=[ok]),
                Paragraph(id="p2", text="“나”", quote=True, refs=[ok, lost]),
                Paragraph(id="p3", text="“다”", quote=True),
                Paragraph(id="p4", text="라", refs=[lost]),  # 인용이 아니면 적지 않는다
                Paragraph(id="p5", text=" ", quote=True),
                TableBlock(id="t1", refs=[ok, lost]),
                TableBlock(id="t2"),
            )
        ],
    )
    assert _told(report)["quote_without_source"].count == 3


def test_nameless_people_and_unknown_fields_are_told():
    front = Front(
        researchers=[
            Researcher(role="책임자", name="가나다"),
            Researcher(role="참여연구원", affiliation="예시처"),
            Researcher(rank="연구원"),
            Researcher(),
        ],
        participation=[Participation(part="조사"), Participation(name="라마바")],
        bibliographic={"old_key": " 남은 값 ", "gone": " ", "price": "비매품"},
    )
    told = _told(FinalReport(front=front))
    assert told["people_nameless"].count == 3
    assert told["unknown_fields"].names == ("남은 값",)
    assert "old_key" not in told["unknown_fields"].message
