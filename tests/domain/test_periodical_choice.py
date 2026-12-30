"""무엇을 요약하고 먼저 싣고 내릴까, 어떤 수를 크게 찍을까 — 소식은 모두 지어낸 것이다."""

import pytest

from rra.domain.models import periodical_diagram as D
from rra.domain.models.periodical import Cover, CoverTopic, Overflow
from rra.domain.models.periodical_content import (
    AiProposal,
    Highlight,
    LeadArticle,
    NewsRow,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Measure
from rra.domain.rules import periodical_answers as answers
from rra.domain.rules import periodical_choice as choice
from rra.domain.rules import periodical_fit as fit
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_numbers as numbers
from rra.domain.rules import periodical_spans as spans
from rra.domain.rules import periodical_text as texts
from rra.domain.rules import periodical_values as values
from rra.domain.rules.periodical_drawing import draw
from rra.domain.rules.periodical_items import Chosen
from rra.domain.rules.periodical_numbers import facts_in, lost_conditions
from rra.domain.rules.periodical_prompts import found_list, item_list
from tests.periodical_ai import CFG, item
from tests.periodicals import issue


# ── 값 ───────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("제어부(200)와 센서(12, 14a)를", "제어부와 센서를"),
        ("상태를 검사한다【0012】 끝", "상태를 검사한다 끝"),
        ("앞선 연구[12]는", "앞선 연구는"),
        ("출원번호 10-2027-0001234호", "출원번호 "),
        ("그림 3과 식 (2)에서", "과 에서"),
        ("Eq. (4) shows", " shows"),
        ("승객 (1,200명)", "승객 (1,200명)"),
        ("가상 논문(2025)", "가상 논문(2025)"),
        ("온도 900 °C, 정도 30%", "온도 900 °C, 정도 30%"),
        ("길이(12m)", "길이(12m)"),
        ("표 3개", "표 3개"),
    ],
)
def test_reference_marks_are_not_numbers(text, left):
    assert values.plain(text) == left


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("기둥 80본을 고친다", True),
        ("시속은 120km다", True),
        ("20년간 쓴다", True),
        ("900 °C", True),
        ("1,200억 원", True),
        ("2027년에 연다", False),
        ("’27년 상반기", False),
        ("3단계", False),
        ("5월", False),
        ("계수는 0.33이다", False),
        ("1개", False),
        ("3D 모형", False),
    ],
)
def test_only_amounts_can_be_shown_big(text, ok):
    assert [values.showable(f.measure) for f in facts_in(text)] == [ok]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Effective January 12, 2027.", "Effective 2027년 1월 12일."),
        ("by 7 March 2027, at least 15 years", "by 2027년 3월 7일, at least 15년"),
        ("令和９年１月５日、10万人以上", "2027년1월5일、10만명以上"),
        ("’27.7월부터 새 기준을 쓴다", "2027년 7월부터 새 기준을 쓴다"),
        ("’22~’26.9 의 장애", "2022년~2026년 9월 의 장애"),
    ],
)
def test_foreign_dates_and_spans_are_read_in_korean(text, said):
    assert numbers.canonical(text) == said


def test_a_translated_number_is_known_but_a_new_one_is_not():
    text = "We used data of 285 cities over three years and found a 6% gap in 2,880 m."
    base = texts.ground([item(1, "")], CFG, {"n1": text})

    def why(said):
        return texts.claim_reason(said, base.allowed(["n1"]), (), 200)

    assert why("285개 도시의 3년 자료를 썼다") is None and why("차이는 6%였다") is None
    assert why("286개 도시의 자료를 썼다") == "number" and why("5년 자료를 썼다") == "number"
    assert why("6개 도시의 자료를 썼다") == "number"  # 단위가 붙은 수에는 세는 말을 더하지 않는다


def test_counted_things_keep_their_word():
    assert [f.text for f in facts_in("기둥 80본, 가상 12가구")] == ["80본", "12가구"]


def test_the_ai_sees_codes_only_on_amounts():
    one = item(1, "2027년에 기둥 80본을 고친다.")
    shown = item_list([one], CFG, {"n1": "제어부(200)를 고친다."})
    assert "n1.f2=80본" in shown and "n1.f1=" not in shown and "2027년" in shown
    assert "(200)" not in shown
    found = Chosen(_found("news", "지어낸 특허", "제어부(200)를 고친다."), [])
    assert "(200)" not in found_list([found.item], 100)
    # 그래도 연도의 번호를 적으면 값은 비고 낱말만 남는다
    fig = answers.figure({"fact": "n1.f1", "word": "보강"}, {"n1": one}, "n1")
    assert not fig.measure.value and fig.word == "보강"


def test_a_bare_condition_says_which_box_it_is_about():
    one = item(1, "기둥 80본을 고칠 예정이다. 위험 요인 12건을 고쳤다.")
    assert one.facts[0].conditions == ["planned"]
    steps = [{"label": "살피기", "fact": "n1.f2"}, {"label": "보강", "fact": "n1.f1"}]

    def drawn(condition, rows):
        row = {"kind": "flow", "sources": ["n1"], "condition": condition, "steps": rows}
        return answers.diagrams([row], {"n1": one})[0].condition

    assert drawn("예정", steps) == "보강: 예정"
    assert drawn("추산", steps[:1]) == "살피기: 추산"
    assert drawn("추산", [{"label": "살피기"}]) == "표시한 내용: 추산"
    assert drawn("보강: 예정", steps) == "보강: 예정" and drawn("", steps) == ""


# ── 고르기 ────────────────────────────────────────────────
def _found(lane, title, text="가상 레일 이야기다.", source="a"):
    from rra.domain.models.periodical import FoundItem

    return FoundItem(source=source, lane=lane, title=title, outlet="가상 매체", text=text)


def _items(*rows):
    return [
        item(n, "지어낸 요약 12건이다.", title, lane=lane, field=field, source=source)
        for n, (lane, field, source, title) in enumerate(rows, 1)
    ]


def test_default_picks_put_news_first_and_cap_papers_and_patents():
    rows = [("patent", "track", "p", f"지어낸 특허 {n}") for n in range(9)]
    rows += [("overseas", "vehicle", "o", f"Imaginary paper {n}") for n in range(9)]
    rows += [("news", f, "m", f"지어낸 정책 {f}") for f in ("policy", "safety", "track", "signal")]
    rows += [("news", "safety", "uk", "Imaginary near miss report")]
    rows += [("news", "policy", "us", "Imaginary docket address change")] * 9
    found = _items(*rows)
    by_id = {i.id: i for i in found}
    got = [by_id[i] for i in choice.default_picks(found, CFG)]
    lanes = [i.lane for i in got]
    assert lanes[:5] == ["news"] * 5 and lanes.count("patent") == 1
    assert lanes.count("overseas") == 2 and len(got) == CFG.find.default_picks
    assert not any("docket" in i.title for i in got)
    assert any(i.source == "uk" for i in got)  # 한 자료원만 고르지 않는다


def test_without_news_the_caps_still_hold():
    found = _items(*[("patent", "track", "p", f"지어낸 특허 {n}") for n in range(9)])
    assert len(choice.default_picks(found, CFG)) == 1
    assert choice.default_picks([], CFG) == []
    blank = [i.model_copy(update={"summary": ""}) for i in found]
    assert choice.default_picks(blank, CFG) == []


def test_only_a_shortlist_is_summarized():
    found = [Chosen(_found("overseas", f"Imaginary paper {n}"), []) for n in range(50)]
    found += [Chosen(_found("news", f"지어낸 정책 {n}", source="m"), []) for n in range(5)]
    found += [Chosen(_found("news", "글이 없는 소식", ""), [])]
    got = choice.to_summarize(found, range(len(found)), CFG)
    assert len(got) == CFG.find.summarize and set(range(50, 55)) <= set(got) and 55 not in got
    assert choice.to_summarize(found, [3, 7], CFG) == [3, 7]


def test_field_is_guessed_from_the_search_words():
    assert choice.guess_field("침목과 레일", "", CFG) == "track"
    assert choice.guess_field("아무 말", "", CFG) == ""


def _h(n, source):
    return Highlight(id=f"h{n}", title=Sentence(text="제목", sources=[source]))


def test_highlights_come_from_different_lanes_first():
    found = _items(("news", "track", "a", "하나"), ("news", "track", "a", "둘"),
                   ("news", "safety", "a", "셋"), ("overseas", "vehicle", "a", "넷"))  # fmt: skip
    rows = [_h(n, f"n{n}") for n in range(1, 5)]
    got = choice.spread(rows, {i.id: i for i in found})
    assert [h.id for h in got] == ["h1", "h4", "h3", "h2"]


# ── 내리기 ────────────────────────────────────────────────
def _s(text, source="n1"):
    return Sentence(text=text, sources=[source])


def _row(n, lane):
    return NewsRow(id=f"r{n}", lane=lane, title=_s("제목", f"n{n}"), body=[_s("글", f"n{n}")])


def test_the_last_news_goes_first_but_a_lane_stays():
    rows = [_row(1, "news"), _row(2, "news"), _row(3, "patent")]
    assert [r.id for r in fit.without_last(rows)] == ["r1", "r3"]
    assert [r.id for r in fit.fewest(rows, 1)] == ["r1"]
    assert fit.fewest(rows, 5) == rows
    # 뉴스는 절반까지 지킨다
    rows = [_row(1, "news"), _row(2, "news"), _row(3, "overseas"), _row(4, "patent")]
    assert [r.id for r in fit.without_last(rows, {"news"})] == ["r1", "r2", "r3"]
    assert [r.id for r in fit.fewest(rows, 2, {"news"})] == ["r1", "r3"]
    assert [r.id for r in fit.fewest(rows, 1, {"news"})] == ["r1"]


def test_lighter_only_touches_the_page_that_overflowed():
    lead = LeadArticle(
        title=_s("제목"),
        body=[_s("하나"), _s("둘"), _s("셋")],
        meaning=AiProposal(id="meaning", sentences=[_s("넷"), _s("다섯")]),
    )
    top = [_h(1, "n1").model_copy(update={"body": [_s("하나"), _s("둘")]})]
    made = WeeklyContent(highlights=top, lead=lead, news=[_row(1, "news"), _row(2, "news")])

    def over(*slots):
        return fit.lighter(made, [Overflow(slot=s) for s in slots])

    assert len(over("sources").news) == 1 and over("news.r2").lead == lead
    assert len(over("highlights.h1").highlights[0].body) == 1
    less = over("lead.meaning")
    assert len(less.lead.body) == 2 and less.news == made.news
    assert len(fit.lighter(less, [Overflow(slot="page.3")]).lead.meaning.sentences) == 1
    assert over("cover.title") is None and over("lead.diagram") is None


def test_items_that_are_not_printed_go_back_to_the_candidates():
    made = WeeklyContent(
        highlights=[_h(1, "n2")], lead=LeadArticle(title=_s("제목", "n3")), news=[_row(4, "news")]
    )
    one = issue(items=[item(n, "가상 이야기다.") for n in range(1, 6)], content=made,
                picks=["n1", "n2", "n3", "n4", "n5"])  # fmt: skip
    assert fit.printed_picks(one, made) == ["n2", "n3", "n4"]
    assert [i.id for i in fit.cover_items(one)] == ["n3", "n2"]
    bare = one.model_copy(update={"content": None, "lead": "n4"})
    assert [i.id for i in fit.cover_items(bare)][0] == "n4"


def test_measure_of_a_plain_word_is_not_big():
    assert not values.showable(Measure(value="절반", unit=""))


def test_a_converted_number_keeps_the_condition():
    found = facts_in("at around 62 mph (100 km/h), nearly 40 trains", conditions=CFG.conditions)
    assert [(f.text, f.conditions) for f in found[:2]] == [
        ("62 mph", ["about"]),
        ("시속 100km", ["about"]),
    ]
    assert found[2].conditions == ["about"]
    # 바꿔 적은 것이 아닌 괄호의 비율에는 옮기지 않는다
    found = facts_in("약 40건(54%)", conditions=CFG.conditions)
    assert found[1].conditions == []


def test_numbers_know_the_period_they_were_counted_in():
    text = "* 최근(`21~`26.9) 가상 장애 총 300건 중 120건(40%)은 노후화\n예산은 30억 원이다."
    assert [(m.text.replace(" ", ""), p) for m, p in spans.periods_of(text)] == [
        (n, "2021년~2026년 9월") for n in ("300건", "120건", "40%")
    ]
    assert spans.periods_of("1월 12일 2곳을 열었다. 2027년에 30곳을 연다") == []
    assert spans.says_period("5년간 300건") and not spans.says_period("최근 300건")


def test_numbers_worth_comparing_are_found():
    total = "* 최근(`21~`26.9) 가상 장애 총 300건 중 120건(40%)은 노후화, 60건(20%)은 실수"
    assert spans.comparable(total) == ("2021년~2026년 9월", ["40%", "20%"])
    yearly = "가상 장애는 2023년 120건, 2024년 90건, 2025년 70건이다."
    assert spans.comparable(yearly) == ("해마다", ["2023년 120건", "2024년 90건", "2025년 70건"])
    assert spans.comparable("3개 분야 11개 과제에 2027년 30억 원을 쓴다.") == ("", [])


def test_drawings_with_something_to_compare_come_first():
    def pair(value):
        side = {"label": "가", "measure": {"value": value, "unit": "분"}, "lines": ["나"]}
        return D.BeforeAfter(before=side, after=side)

    bars = D.Bars(bars=[{"label": "가", "measure": {"value": "3", "unit": "건"}}] * 2)
    kinds = [pair(""), D.Flow(steps=[{"label": "가"}] * 2), bars, pair("3")]
    assert [answers.plainness(d) for d in kinds] == [2, 1, 0, 0]


def test_a_comparison_in_words_still_shows_two_boxes_and_an_arrow():
    side = {"label": "주기 점검", "lines": ["정한 날마다"]}
    drawn = draw(D.BeforeAfter(before=side, after=side), lambda s, size, *_: len(s) * size)
    kinds = [type(x).__name__ for x in drawn.shapes]
    assert kinds.count("Box") == 4 and kinds.count("Head") == 1


def test_a_suggested_cover_title_waits_for_a_person():
    topic = CoverTopic(id="t1", title="밤의 점검", subtitle="부제", items=["n1"])
    cover = Cover(topics=[topic], title="밤의 점검", subtitle="부제")
    assert flow.title_suggested(cover)
    assert not flow.title_suggested(cover.model_copy(update={"topic": "t1"}))
    assert not flow.title_suggested(cover.model_copy(update={"title": "손으로 쓴 제목"}))
    assert not flow.title_suggested(Cover())
    waiting = issue(cover=cover.model_copy(update={"image": "default"}))
    assert "cover_suggested" in {p.code for p in flow.fix_problems(waiting, CFG)}


def test_the_years_of_a_counted_period_do_not_borrow_a_plan():
    known = "최근(’21~’26.9) 가상 장애 300건. 가상 설비는 2026년 도입할 예정이다."
    facts = facts_in(known, conditions=CFG.conditions)

    def lost(text):
        return lost_conditions(text, facts, CFG.conditions)

    assert lost("2021년부터 2026년 9월까지 가상 장애가 300건 났다.") == []
    assert lost("가상 설비를 2026년 도입했다.")
