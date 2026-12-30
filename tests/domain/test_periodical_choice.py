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
from rra.domain.rules import periodical_plans as plans
from rra.domain.rules import periodical_prompts as prompts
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
        ("온도 640 °C, 정도 45%", "온도 640 °C, 정도 45%"),
        ("길이(12m)", "길이(12m)"),
        ("표 5개", "표 5개"),
    ],
)
def test_reference_marks_are_not_numbers(text, left):
    assert values.plain(text) == left


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("말뚝 36본을 고친다", True),
        ("시속은 120km다", True),
        ("20년간 쓴다", True),
        ("640 °C", True),
        ("1,200억 원", True),
        ("2033년에 연다", False),
        ("’33년 상반기", False),
        ("5단계", False),
        ("10월", False),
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
        ("Effective March 9, 2033.", "Effective 2033년 3월 9일."),
        ("by 4 June 2033, at least 21 years", "by 2033년 6월 4일, at least 21년"),
        ("令和３年２月５日、７万人以上", "2021년2월5일、7만명以上"),
        ("’33.10월부터 새 기준을 쓴다", "2033년 10월부터 새 기준을 쓴다"),
        ("’13~’17.2 의 장애", "2013년~2017년 2월 의 장애"),
    ],
)
def test_foreign_dates_and_spans_are_read_in_korean(text, said):
    assert numbers.canonical(text) == said


def test_a_translated_number_is_known_but_a_new_one_is_not():
    text = "We used data of 417 villages over six years and found a 8% gap in 1,350 m."
    base = texts.ground([item(1, "")], CFG, {"n1": text})

    def why(said):
        return texts.claim_reason(said, base.allowed(["n1"]), (), 200)

    assert why("417개 마을의 6년 자료를 썼다") is None and why("차이는 8%였다") is None
    assert why("418개 마을의 자료를 썼다") == "number" and why("5년 자료를 썼다") == "number"
    assert why("8개 마을의 자료를 썼다") == "number"  # 단위가 붙은 수에는 세는 말을 더하지 않는다


def test_counted_things_keep_their_word():
    assert [f.text for f in facts_in("말뚝 36본, 가상 12가구")] == ["36본", "12가구"]


def test_the_ai_sees_codes_only_on_amounts():
    one = item(1, "2033년에 말뚝 36본을 고친다.")
    shown = item_list([one], CFG, {"n1": "제어부(200)를 고친다."})
    assert "n1.f2=36본" in shown and "n1.f1=" not in shown and "2033년" in shown
    assert "(200)" not in shown
    found = Chosen(_found("news", "지어낸 특허", "제어부(200)를 고친다."), [])
    assert "(200)" not in found_list([found.item], 100)
    # 그래도 연도의 번호를 적으면 값은 비고 낱말만 남는다
    fig = answers.figure({"fact": "n1.f1", "word": "보강"}, {"n1": one}, "n1")
    assert not fig.measure.value and fig.word == "보강"


def test_a_bare_condition_says_which_box_it_is_about():
    one = item(1, "말뚝 36본을 고칠 예정이다. 위험 요인 12건을 고쳤다.")
    assert one.facts[0].conditions == ["planned"]
    steps = [{"label": "살피기", "fact": "n1.f2"}, {"label": "보강", "fact": "n1.f1"}]

    def drawn(condition, rows):
        row = {"kind": "flow", "sources": ["n1"], "condition": condition, "steps": rows}
        return answers.diagrams([row], {"n1": one})[0].condition

    assert drawn("예정", steps) == "보강: 예정"
    assert drawn("추산", steps[:1]) == "살피기: 추산"
    assert drawn("추산", [{"label": "살피기"}]) == "추산 기준"
    assert drawn("발표", [{"label": "살피기"}]) == "해당 기관 발표"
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
    found = facts_in("at around 55 mph (88 km/h), nearly 40 trains", conditions=CFG.conditions)
    assert [(f.text, f.conditions) for f in found[:2]] == [
        ("55 mph", ["about"]),
        ("시속 88km", ["about"]),
    ]
    assert found[2].conditions == ["about"]
    # 바꿔 적은 것이 아닌 괄호의 비율에는 옮기지 않는다
    found = facts_in("약 35건(47%)", conditions=CFG.conditions)
    assert found[1].conditions == []


def test_numbers_know_the_period_they_were_counted_in():
    text = "* 최근(`11~`14.2) 가상 장애 총 250건 중 110건(44%)은 먼지\n예산은 30억 원이다."
    assert [(m.text.replace(" ", ""), p) for m, p in spans.periods_of(text)] == [
        (n, "2011년~2014년 2월") for n in ("250건", "110건", "44%")
    ]
    assert spans.periods_of("3월 9일 5곳을 열었다. 2033년에 30곳을 연다") == []
    assert spans.says_period("6년간 300건") and not spans.says_period("최근 300건")


def test_numbers_worth_comparing_are_found():
    total = "* 최근(`11~`14.2) 가상 장애 총 250건 중 110건(44%)은 먼지, 70건(28%)은 오배선"
    assert spans.comparable(total) == ("2011년~2014년 2월", ["44%", "28%"])
    yearly = "가상 장애는 2013년 95건, 2014년 82건, 2015년 71건이다."
    assert spans.comparable(yearly) == ("해마다", ["2013년 95건", "2014년 82건", "2015년 71건"])
    assert spans.comparable("5개 갈래 17개 할 일에 2033년 30억 원을 쓴다.") == ("", [])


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
    known = "최근(’11~’14.2) 가상 장애 300건. 가상 설비는 2014년 도입할 예정이다."
    facts = facts_in(known, conditions=CFG.conditions)

    def lost(text):
        return lost_conditions(text, facts, CFG.conditions)

    assert lost("2011년부터 2014년 2월까지 가상 장애가 300건 났다.") == []
    assert lost("가상 설비를 2014년 도입했다.")


def test_a_plan_shows_in_the_title():
    body = ["가상공사는 승강장 불편을 덜기 위해 가상 과제를 추진한다."]
    assert plans.hides_plan("승강장 불편을 줄인다", body, "")
    for fine in ("승강장 불편을 줄이기로 했다", "승강장 불편을 줄일 계획", "승강장 불편 개선"):
        assert not plans.hides_plan(fine, body, "")
    # 본문이 빠뜨려도 자료의 그 문장에서 안다
    source = "가상공사는 자료를 냈다.\n가상 터널의 낡은 조명을 내년에 바꿀 예정이다."
    assert plans.hides_plan("터널의 낡은 조명을 바꾼다", ["조명을 새것으로 바꾼다."], source)
    # 이미 한 일은 다른 문장에 계획이 있어도 그대로 둔다
    mixed = ["점검 시간이 30분으로 줄었다.", "내년에 다른 노선으로 넓힐 계획이다."]
    assert not plans.hides_plan("점검 시간이 줄었다", mixed, "")


def line(n, *ids, by="ai"):
    said = [Sentence(text=f"글{n}", sources=list(ids), by=by)]
    return Highlight(id=f"h{n}", title=Sentence(text=f"제목{n}", sources=list(ids)), body=said)


def test_lines_a_person_wrote_stay_when_the_lead_changes():
    lead = LeadArticle(title=Sentence(text="새 핵심", sources=["n2"]))
    old = WeeklyContent(highlights=[line(1, "n1"), line(2, "n3", by="person"), line(3, "n4")])
    news = [NewsRow(id="r1", lane="news", title=Sentence(text="소식", sources=["n3"]))]
    new = WeeklyContent(
        lead=lead, highlights=[line(1, "n2"), line(2, "n5"), line(3, "n6")], news=news
    )
    got, kept = fit.with_own_lines(new, old)
    assert [h.title.sources[0] for h in got.highlights] == ["n2", "n3", "n5"] and kept == 1
    assert [h.id for h in got.highlights] == ["h1", "h2", "h3"]
    assert got.news == [] and got.hand_edited
    plain = old.model_copy(update={"highlights": [line(1, "n1")]})
    assert fit.with_own_lines(new, plain) == (new, 0)


def test_a_changed_lead_is_told_until_it_is_written_again():
    text = WeeklyContent(
        lead=LeadArticle(title=Sentence(text="핵심", sources=["n1"])), highlights=[line(1, "n2")]
    )
    now = issue(content=text)
    assert any("첫 줄에 없습니다" in t for t in flow.advice(now, CFG))
    assert any("바뀌었습니다" in t for t in flow.advice(now.model_copy(update={"lead": "n2"}), CFG))


def test_numbers_to_compare_are_shown_even_late_in_a_long_text():
    early = " ".join(f"가상 역 {n}곳을 고쳤다." for n in range(1, 41))
    text = early + " 최근(2013~2015) 가상 장애 250건 중 110건(44%)은 먼지, 70건(28%)은 오배선이다."
    long = item(1, text)
    shown = item_list([long], CFG, {"n1": text})
    line = next(x for x in shown.splitlines() if x.startswith("수:"))
    assert "=44%" in line and "=28%" in line and f"수 {len(long.facts) - CFG.ai.facts}개는" in line
    code = next(c for c in line.split(" / ") if "=44%" in c).split("=")[0].split()[-1]
    assert long.facts[int(code.split(".f")[1]) - 1].text == "44%"  # 번호는 자료의 차례 그대로
    # 견줄 수로 부탁하는 것은 모두 번호와 함께 실려 있다
    codes = prompts.codes_of(long, spans.comparable(text)[1])
    assert len(codes) == 2 and all(c in line for c in codes)
    assert prompts.codes_of(long, ["98%"]) == []


def test_shares_in_one_paragraph_come_before_other_numbers():
    early = " ".join(f"가상 역 {n}곳을 고쳤다." for n in range(1, 41))
    text = early + "\n가상 장애의 원인은 노후 45%, 조작 35%다."
    line = item_list([item(1, text)], CFG, {"n1": text})
    assert "=45%" in line and "=35%" in line


def test_a_small_note_never_costs_the_whole_drawing():
    text = "가상 역의 보강 공사를 내년에 시작할 계획이다. 시험을 거쳐 문을 열 예정이다."
    base = texts.ground([item(1, text)], CFG)
    steps = [D.FlowStep(label="보강 공사"), D.FlowStep(label="시험", note="가상혁신 종합계획 반영")]
    said = "보강 공사: 계획 / 시험: 예정"
    flow_ = D.Flow(title="차례", sources=["n1"], steps=steps, condition=said)
    got = texts.ai_diagram(flow_, base, CFG)
    assert [s.note for s in got.steps] == ["", ""] and got.condition == flow_.condition
    got = texts.ai_diagram(flow_.model_copy(update={"caption": "7배 빠른 공사"}), base, CFG)
    assert got.caption == ""
    listed = flow_.model_copy(update={"condition": said.replace(" /", ",")})
    assert texts.ai_diagram(listed, base, CFG) is not None
    # 이름과 조건은 비울 수 없다 — 지어냈으면 도해를 쓰지 않는다
    bad = [D.FlowStep(label="보강 공사"), D.FlowStep(label="가상혁신 종합계획")]
    assert texts.ai_diagram(flow_.model_copy(update={"steps": bad}), base, CFG) is None
    said = flow_.model_copy(update={"condition": "보강 공사: 계획 / 가상혁신 종합계획 기준"})
    assert texts.ai_diagram(said, base, CFG) is None


def test_the_same_condition_is_said_once():
    one = item(1, "가 역 6km, 나 역 3km 를 고칠 계획이다.")

    def drawn(condition):
        rows = [{"label": "가 역", "fact": "n1.f1"}, {"label": "나 역", "fact": "n1.f2"}]
        row = {"kind": "bars", "title": "길이", "sources": ["n1"], "bars": rows}
        return answers.diagrams([{**row, "condition": condition}], {"n1": one})[0]

    whole = drawn("가 역: 계획 / 나 역: 계획")
    assert whole.condition == "모두 계획"
    assert texts.ai_diagram(whole, texts.ground([one], CFG), CFG) is not None
    assert drawn("가 역: 계획 / 나 역: 예정").condition == "가 역: 계획 / 나 역: 예정"
    assert drawn("가 역: 계획").condition == "가 역: 계획"
