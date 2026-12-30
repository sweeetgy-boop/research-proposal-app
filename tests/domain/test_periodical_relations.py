"""자료의 짜임을 바꾸지 않았는가 — 글은 모두 지어낸 것이다."""

from rra.domain.models.periodical import Overflow
from rra.domain.models.periodical_content import (
    BigFigure,
    Highlight,
    LeadArticle,
    NewsRow,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Measure
from rra.domain.rules import periodical_fit as fit
from rra.domain.rules import periodical_relations as relations

SOURCE = (
    "□ 최근 가상 장애 300건 중 120건은 부품 노후로 분석됐다.\n"
    "□ 가상공사는 점검 인력을 늘리는 대책을 추진할 계획이다.\n"
    "□ 가상 터널은 조명이 어두워서 승객 민원이 많았다.\n"
    "□ 담당 국장은 “낡은 승강장이 마을 사이를 갈라놓아 주민 이동에 불편을 준다”고 말했다."
)


def test_two_facts_the_source_never_joined():
    joined = "장애 300건 중 120건이 부품 노후가 원인이어서 점검 인력을 늘리는 대책을 추진한다."
    assert relations.joins(joined, SOURCE) == "원인이어서"
    assert not relations.joins("가상 터널은 조명이 어두워서 승객 민원이 많다.", SOURCE)
    for fine in ("안전을 위해서 점검 인력을 늘리는 대책을 추진한다.", "이어서 대책을 추진한다."):
        assert not relations.joins(fine, SOURCE)
    # 우리말이 아닌 자료는 낱말로 견줄 수 없다
    assert not relations.joins(joined, "The fictional train failed 300 times.")


def test_words_of_a_person_are_not_told_as_facts():
    said = "낡은 승강장이 마을 사이를 갈라놓아 주민 이동에 불편을 준다."
    assert relations.speaks_for_itself(said, SOURCE)
    told = "가상공사는 낡은 승강장이 마을 사이를 갈라놓아 주민 이동에 불편을 준다고 설명했다."
    assert not relations.speaks_for_itself(told, SOURCE)
    assert not relations.speaks_for_itself("가상 터널은 조명이 어두워 민원이 많았다.", SOURCE)


BIG = BigFigure(item="n1", measure=Measure(value="2.5조", unit="원"))


def row(*body, by="ai", word="", title="낡은 역을 고치기로"):
    figure = BIG.model_copy(update={"word": word})
    said = [Sentence(text=t, sources=["n1"], by=by) for t in body]
    return Highlight(
        id="h1", figure=figure, title=Sentence(text=title, sources=["n1"], by=by), body=said
    )


def test_a_big_number_the_text_never_mentions_becomes_a_word():
    def shown(h):
        got = relations.word_instead(WeeklyContent(highlights=[h]), {"n1": "정책"})
        return got.highlights[0].figure

    assert shown(row("총사업비는 2.5조원이다.")).measure == BIG.measure
    assert shown(row("낡은 역이 많다.", title="2.5조 원으로 역을 고치기로")).measure == BIG.measure
    bare = shown(row("낡은 역이 많다."))
    assert (bare.measure.value, bare.word) == ("", "정책")
    assert shown(row("낡은 역이 많다.", word="역 보수")).word == "역 보수"
    assert shown(row("낡은 역이 많다.", by="person")).measure == BIG.measure


def test_the_sentence_with_the_number_is_the_one_that_stays():
    h = row("낡은 역이 많다.", "총사업비는 2.5조원이다.")
    assert [s.text for s in fit.short_highlight(h, 5).body] == ["총사업비는 2.5조원이다."]
    lead = LeadArticle(figure=BIG, body=h.body)
    assert relations.body_for(lead) == h.body[1:]
    assert relations.body_for(lead.model_copy(update={"figure": BigFigure()})) == h.body[:1]
    assert relations.unsaid([h]) == [] and relations.unsaid([row("낡은 역이 많다.")])


def test_only_what_ai_wrote_is_doubted():
    text = "장애 300건 중 120건이 부품 노후가 원인이어서 점검 인력을 늘리는 대책을 추진한다."

    def page(by):
        said = [Sentence(text=text, sources=["n1"], by=by)]
        news = NewsRow(id="r1", lane="news", title=Sentence(text="대책"), body=said)
        return WeeklyContent(news=[news])

    assert relations.unjoined(page("ai"), {"n1": SOURCE}) == [("분야별 소식", "원인이어서", text)]
    assert relations.unjoined(page("person"), {"n1": SOURCE}) == []


def test_small_repairs_need_no_second_answer():
    body = [
        Sentence(text="이에 가상공사는 역을 고칠 계획이다.", sources=["n1"], by="ai"),
        Sentence(text="총사업비는 2.5조원이다.", sources=["n1"], by="ai", bold=["총사업비"]),
        Sentence(text="이에 사람이 쓴 글이다.", sources=["n1"], by="person"),
    ]
    page = WeeklyContent(lead=LeadArticle(figure=BIG, body=body))
    got = relations.settled(page, {"n1": SOURCE}).lead
    assert got.body[0].text == "가상공사는 역을 고칠 계획이다." and got.body[1:] == body[1:]
    assert [(s.text, s.bold) for s in got.figure_note] == [("총사업비는 2.5조원이다.", [])]
    # 자료가 이은 것은 그대로 둔다
    linked = relations.settled(page, {"n1": SOURCE + " 이에 가상공사는 역을 고친다."})
    assert linked.lead.body[0] == body[0]


def lead_of(body, note, by="ai"):
    def said(rows, by="ai"):
        return [Sentence(text=t, sources=["n1"], by=by) for t in rows]

    return WeeklyContent(
        lead=LeadArticle(figure=BIG, body=said(body), figure_note=said(note, by=by))
    )


READ = {"n1": "총사업비 2.5조 원으로 역 14곳을 2034년까지 고칠 계획이다."}


def test_the_note_under_the_big_number_says_that_number():
    def shown(*args, **more):
        lead = relations.settled(lead_of(*args, **more), READ).lead
        return lead.figure.measure.text.replace(" ", ""), [s.text for s in lead.figure_note]

    cost, sites = "총사업비는 2.5조원이다.", "고칠 역은 14곳이다."
    assert shown([sites], [cost]) == ("2.5조원", [cost])
    assert shown([sites, cost], [sites]) == ("2.5조원", [cost])  # 본문에 그 수를 말하는 문장
    assert shown(["역을 고친다."], [sites]) == ("14곳", [sites])  # 설명이 말하는 다른 수
    assert shown([sites], []) == ("14곳", [sites])
    assert shown(["2034년까지 고칠 계획이다."], ["역을 고친다."]) == ("", [])  # 해는 아니다
    assert shown(["역 15곳을 고친다."], []) == ("", [])  # 자료에 없는 수
    assert shown([sites, cost], [sites], by="person") == ("2.5조원", [sites])


def test_cutting_the_note_keeps_the_sentence_with_the_number():
    page = lead_of(["하나."], ["총사업비는 2.5조원이다.", "역 14곳을 고친다."])
    less = fit.lighter(page, [Overflow(slot="lead.figure", by_px=9)])
    assert [s.text for s in less.lead.figure_note] == ["총사업비는 2.5조원이다."]
    turned = lead_of(["하나."], ["역 14곳을 고친다.", "총사업비는 2.5조원이다."])
    less = fit.lighter(turned, [Overflow(slot="lead.figure", by_px=9)])
    assert [s.text for s in less.lead.figure_note] == ["총사업비는 2.5조원이다."]
