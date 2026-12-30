"""인용 표시와 출처 점검 (ADR 0137)."""

from __future__ import annotations

from rra.domain.models.final_report import Chapter, FinalReport, Paragraph, Ref, Section
from rra.domain.rules import citation_check as cc
from tests.tools.report_docs import doc

SOURCE = "같은 자리에서 되풀이되는 막힘은 한 번 고친 뒤에도 석 달 안에 다시 나타났다."
REF = [Ref(source="src1", block="b0001")]


def report(*paragraphs: Paragraph) -> FinalReport:
    return FinalReport(
        chapters=[Chapter(id="c1", sections=[Section(id="s1", blocks=list(paragraphs))])]
    )


def test_a_copied_run_is_quoted_on_word_edges():
    text, quoted = cc.mark_quotes(f"조사에 따르면 {SOURCE[:-1]}고 적었다.", [SOURCE], 25)
    assert quoted and text.startswith("조사에 따르면 “같은 자리에서")
    inside = text[text.index("“") + 1 : text.index("”")]
    assert inside in SOURCE and not inside.endswith("나타났")


def test_short_overlap_is_not_a_quote_and_spacing_does_not_hide_one():
    assert cc.mark_quotes("같은 자리에서 되풀이되는 일이다.", [SOURCE], 25)[1] is False
    assert cc.mark_quotes(SOURCE.replace("한 번", "한번"), [SOURCE], 25)[1] is True


def test_a_quote_never_runs_over_the_end_of_a_sentence():
    second = "두 번째로 고친 자리에서는 이듬해 봄까지 막힘이 다시 나타나지 않았다."
    text, quoted = cc.mark_quotes(f"{SOURCE} {second}", [f"{SOURCE} {second}"], 25)
    assert quoted and text == f"“{SOURCE[:-1]}”. “{second[:-1]}”."
    # 뒤 문장이 짧으면 앞 문장만 묶는다
    text, _ = cc.mark_quotes(f"{SOURCE} 봄이었다.", [f"{SOURCE} 봄이었다."], 25)
    assert text == f"“{SOURCE[:-1]}”. 봄이었다."


def test_the_check_names_unsourced_and_copied_paragraphs_only():
    found = cc.report_check(
        report(
            Paragraph(id="p1", text="출처가 없다.", origin="user"),
            Paragraph(id="p2", text=SOURCE, refs=REF, origin="user"),
            Paragraph(id="p3", text=f"“{SOURCE}”", refs=REF),
            Paragraph(id="p4", text=SOURCE, refs=REF, origin="source"),
            Paragraph(id="p5", text="", needs=["number:n1"]),
        ),
        {"src1": doc(SOURCE)},
        25,
    )
    assert found.paragraphs == 4
    assert [u.paragraph for u in found.unsourced] == ["p1"]
    assert [c.paragraph for c in found.copied] == ["p2"]


def test_confirmed_values_need_no_source():
    said = {"summary": {"title": [{"id": "p1", "text": "제목"}]}}
    r = FinalReport.model_validate({**said, "front": {"title": "제목"}})
    assert cc.report_check(r, {}, 25).unsourced == ()
    r = FinalReport.model_validate({**said, "front": {"title": "다른 제목"}})
    assert [u.paragraph for u in cc.report_check(r, {}, 25).unsourced] == ["p1"]
