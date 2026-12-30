"""정기 보고서의 글쓰기 — 가짜 AI 로만."""

from pathlib import Path

import pytest

from rra.application.ports.auth import BudgetExhausted
from rra.application.ports.llm import Stalled
from rra.application.ports.periodical_writer import (
    CostCapReached,
    PeriodicalWriterPort,
    Spending,
    WriteRequest,
    WriterFailed,
)
from rra.application.usecases import write_periodical as use
from rra.domain.models.periodical import FoundItem
from rra.domain.models.periodical_content import WeeklyContent
from rra.domain.rules import periodical_answers as answers
from rra.domain.rules import periodical_text as texts
from tests.periodical_ai import CALL, CFG, MONTH, WEEK, ScriptedLLM, item, writer

PROMPTS = Path(__file__).resolve().parents[2] / "src/rra/adapters/llm/prompts"
ITEMS = [
    item(1, "가상 노선의 점검 시간이 90분에서 30분으로 줄었다."),
    item(2, "시험용 차량이 시연에서 최대 120km로 달렸다."),
    item(3, "레일 마모를 사진으로 재는 방법을 다뤘다."),
]


def said(text, *ids):
    return {"text": text, "sources": list(ids)}


def highlight(n, title, body, **figure):
    return {"figure": figure, "title": said(title, f"n{n}"), "body": [said(body, f"n{n}")]}


PAGE = {
    "highlights": [
        highlight(1, "짧아진 점검", "점검 시간이 7분으로 줄었다.", word="점검"),  # 없는 수
        highlight(3, "사진으로 재는 마모", "레일 마모를 사진으로 잰다.", word="사진"),
        highlight(1, "짧아진 점검", "점검 시간이 30분으로 줄었다.", fact="n1.f2", word="점검"),
    ],
    "lead": "n1",
    "news": [{"item": "n3", "title": "사진으로 재는 마모", "body": ["레일 마모를 사진으로 잰다."]}],
}
SIDES = {
    "before": {"label": "이전", "fact": "n1.f1"},
    "after": {"label": "이후", "fact": "n1.f2"},
}
LEAD = {
    "title": said("점검 시간이 줄었다", "n1"),
    "body": [said("점검 시간이 90분에서 30분으로 줄었다.", "n1")],
    "figure": {"fact": "n1.f2", "word": "점검"},
    "figure_note": [said("30분은 점검에 드는 시간이다.", "n1")],
    "meaning": {"heading": "살펴볼 점", "sentences": [said("같은 방법을 살펴볼 만하다.", "n1")]},
    "diagrams": [
        {"kind": "bars", "title": "막대", "sources": ["n1"], "bars": [{"label": "하나뿐"}]},
        {"kind": "before_after", "title": "달라진 시간", "sources": ["n1"], **SIDES},
    ],
}


async def write(*answers, items=ITEMS, spending=None, lead=""):
    llm = ScriptedLLM(*answers)
    spending = spending or Spending()
    got = await writer(llm).write(WriteRequest(WEEK, items, lead=lead), spending=spending)
    return got, llm, spending


async def test_a_weekly_page_survives_the_checks():
    assert isinstance(writer(ScriptedLLM()), PeriodicalWriterPort)
    got, llm, spending = await write(PAGE, LEAD)
    assert isinstance(got, WeeklyContent)
    done, dropped = texts.checked(got, texts.ground(ITEMS, CFG), CFG)
    # 없는 수를 쓴 후보는 빠지고, 핵심 기사의 소식이 첫 줄이다
    assert [h.title.text for h in done.highlights[:2]] == ["짧아진 점검", "사진으로 재는 마모"]
    assert dropped == []
    assert done.lead.figure.measure.value == "30"
    # 견줄 값이 없는 막대는 건너뛰고 다음 후보를 그린다
    assert done.lead.diagram.kind == "before_after"
    assert done.lead.diagram.after.measure.text.startswith("30")
    assert spending.spent_usd == pytest.approx(2 * CALL) and len(llm.prompts) == 2


MORE = [*ITEMS, *(item(n, f"가상 설비 {n}번째 이야기를 다뤘다.") for n in range(4, 11))]


async def test_news_is_what_the_front_pages_did_not_say():
    """핵심 기사와 한눈에 실린 소식은 다시 싣지 않고, 건수와 글자 수를 지킨다. 답에 없는 소식은
    저장된 요약으로 채운다."""
    long = {"item": "n4", "title": "긴 소식", "body": ["가" * 100 + "다.", "나" * 100 + "다."]}
    got, _, _ = await write({**PAGE, "news": [long]}, LEAD, items=MORE)
    assert [r.title.sources for r in got.news] == [["n2"], ["n4"], ["n5"], ["n6"], ["n7"]]
    assert len(got.news) == CFG.weekly.news
    assert got.news[0].body[0].text == ITEMS[1].summary
    assert [len(s.text) for s in got.news[1].body] == [102]


async def test_a_drawing_with_an_invented_claim_gives_way_to_the_next():
    bad = {**LEAD["diagrams"][1], "title": "세계 최초로 줄인 시간"}
    flow = {"kind": "flow", "title": "점검의 차례", "sources": ["n1"],
            "steps": [{"label": "이전", "fact": "n1.f1"}, {"label": "이후"}]}  # fmt: skip
    flow["condition"] = "가상 방향: 계획"  # 조건 말을 계획의 이름으로 읽지 않는다
    got, _, _ = await write(PAGE, {**LEAD, "diagrams": [bad, flow]})
    assert got.lead.diagram.kind == "flow"


async def test_the_first_title_that_fits_two_lines_and_the_checks_is_used():
    names = ("점검 시간이 길던 가상의 선로를, 아주 짧게 살피는 새 방법으로 모두 바꾼다",
             "길던 점검, 7분에 끝낸다", "길던 점검, 짧게 끝낸다")  # fmt: skip
    got, _, _ = await write(PAGE, {**LEAD, "titles": [said(t, "n1") for t in names]})
    assert got.lead.title.text == "길던 점검,\n짧게 끝낸다"


async def test_topics_are_asked_once_more_when_the_lead_has_none():
    def told(*rows):
        keys = ("title", "items")
        return {"topics": [dict(zip(keys, (t, [i]), strict=True)) for t, i in rows]}

    ask = dict(n=3, palettes=CFG.palettes)
    long, short = ("글자 수를 훌쩍 넘기는 제목", "n1"), ("짧은 점검", "n1")
    llm = ScriptedLLM(told(long, ("시험 차량", "n2")), told(short))
    got = await writer(llm).topics(WEEK, ITEMS, spending=Spending(), **ask)
    assert [t.title for t in got] == ["짧은 점검", "시험 차량"] and use.SHORTER in llm.prompts[1]
    llm = ScriptedLLM(told(long, ("시험 차량", "n2")), "엉뚱한 답", "엉뚱한 답")
    got = await writer(llm).topics(WEEK, ITEMS, spending=Spending(), **ask)
    assert [t.title for t in got] == ["시험 차량"]


async def test_a_row_that_fails_the_check_is_filled_or_left_out():
    more = [*ITEMS, item(4, "가상 설비를 다뤘다.", title="架空の設備")]
    row = {"title": "7배 빨라진 점검", "body": ["설비를 다뤘다."]}
    bad = [{**row, "item": n} for n in ("n2", "n4")]
    got, _, _ = await write({**PAGE, "news": bad}, LEAD, items=more)
    assert [(r.title.sources, r.title.text) for r in got.news] == [(["n2"], ITEMS[1].title)]
    assert got.news[0].body[0].text == "설비를 다뤘다."


async def test_the_chosen_lead_wins():
    got, llm, _ = await write(
        PAGE, {**LEAD, "title": said("달리는 차, 어디서 멈추나", "n2")}, items=MORE, lead="n2"
    )
    assert "n2 로 정했다" in llm.prompts[0] and "[핵심 기사의 소식] n2" in llm.prompts[1]
    assert "n2" not in [r.title.sources[0] for r in got.news]
    assert got.lead.title.text == "달리는 차,\n어디서 멈추나"  # 큰 제목은 두 줄


async def test_cover_topics_start_with_the_lead_and_never_share_an_item():
    def topic(title, *ids):
        return {"title": title, "subtitle": "", "reason": "", "items": list(ids)}

    llm = ScriptedLLM({"topics": [
        topic("시험 차량", "n2"), topic("글자 수를 훌쩍 넘기는 제목", "n1"),
        topic("짧은 점검", "n1"),
        topic("밤의 점검", "n1"), topic("사진과 레일", "n3"), topic("다시 시험", "n2"),
    ]})  # fmt: skip
    got = await writer(llm).topics(WEEK, ITEMS, n=3, palettes=CFG.palettes, spending=Spending())
    assert [t.title for t in got] == ["짧은 점검", "시험 차량", "사진과 레일"]


async def test_asks_again_once_and_checks_the_cap_before_each_ask():
    got, llm, spending = await write("엉뚱한 답", PAGE, LEAD)
    assert use.AGAIN in llm.prompts[1] and spending.spent_usd == pytest.approx(3 * CALL)
    llm = ScriptedLLM("엉뚱한 답", PAGE)
    spending = Spending(limit_usd=CALL / 2)
    with pytest.raises(CostCapReached):  # 다시 묻기 전에도 본다
        await writer(llm).write(WriteRequest(WEEK, ITEMS), spending=spending)
    assert len(llm.prompts) == 1 and spending.spent_usd == pytest.approx(CALL)
    with pytest.raises(WriterFailed, match="읽지 못했습니다"):
        await write("엉뚱한 답", "또 엉뚱한 답")


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (BudgetExhausted("비밀"), use.WHY["budget"]),
        (Stalled("비밀"), use.WHY["timeout"]),
        (RuntimeError("비밀"), use.FAILED),
    ],
)
async def test_failures_say_why_without_the_detail(error, text, caplog):
    spending = Spending()
    with pytest.raises(WriterFailed) as e:
        await write(error, spending=spending)
    assert str(e.value) == text and "비밀" not in caplog.text
    assert spending.spent_usd > 0  # 실패한 호출의 비용도 센다


async def test_no_ai_and_no_items():
    with pytest.raises(WriterFailed, match="연결되지"):
        await writer(None).write(WriteRequest(WEEK, ITEMS), spending=Spending())
    with pytest.raises(WriterFailed, match="바탕이 될 소식"):
        await writer(ScriptedLLM()).write(WriteRequest(WEEK, []), spending=Spending())


async def test_monthly_writing_is_not_here_yet():
    llm = ScriptedLLM()
    with pytest.raises(WriterFailed, match="준비 중"):
        await writer(llm).write(WriteRequest(MONTH, ITEMS), spending=Spending())
    assert llm.prompts == []


async def test_summaries_keep_the_order_and_mark_the_missing():
    found = [FoundItem(source="fake", lane="news", title=t, text="글") for t in "가나다"]
    llm = ScriptedLLM(
        {"items": [{"id": "s3", "summary": "셋.", "field": "track", "related": True},
                   {"id": "s1", "summary": "", "related": False}]}
    )  # fmt: skip
    got = await writer(llm).summarize(found, spending=Spending())
    assert got[1] is None and got[2].summary == "셋." and got[0].related is False
    assert await writer(ScriptedLLM()).summarize([], spending=Spending()) == []


async def test_a_blanked_summary_is_asked_once_more_and_a_bad_tail_is_cut():
    found = [
        FoundItem(source="a", lane="news", title=f"지어낸 {n}", text="점검이 30분으로 줄었다.")
        for n in range(2)
    ]
    good, bad = "점검 시간이 30분으로 줄었다.", "점검 시간이 7분으로 줄었다."

    def told(*said):
        return {"items": [{"id": f"s{n}", "summary": x} for n, x in enumerate(said, 1)]}

    llm = ScriptedLLM(told(f"{good} {bad}", bad), told(good))
    got = await writer(llm).summarize(found, spending=Spending())
    assert [x.summary for x in got] == [good, good]
    assert use.SAFER in llm.prompts[1] and "지어낸 0" not in llm.prompts[1]
    llm = ScriptedLLM(told(good, bad), "엉뚱한 답", "엉뚱한 답")
    got = await writer(llm).summarize(found, spending=Spending())
    assert [x.summary for x in got] == [good, ""]  # 다시 묻지 못해도 앞의 것은 남는다


async def test_topics_and_plan_survive_the_checks():
    row = {"title": "밤의 점검", "subtitle": "짧아진 점검", "reason": "이유.", "items": ["n1"]}
    long = {**row, "title": "글자 수를 훌쩍 넘기는 표지 제목"}
    llm = ScriptedLLM(
        {"topics": [long, {**row, "palette": "teal"}]},
        {"highlights": [row], "topics": [{**row, "items": ["n1", "n3"]}]},
    )
    base, spending = texts.ground(ITEMS, CFG), Spending()
    use_it = writer(llm)
    topics = await use_it.topics(WEEK, ITEMS, n=3, palettes=CFG.palettes, spending=spending)
    kept = texts.usable_topics(topics, base, CFG, "weekly")
    assert [(t.title, t.palette) for t in kept] == [("밤의 점검", "teal")]
    plan = await use_it.plan(MONTH, ITEMS, highlights=5, topics=3, spending=spending)
    plan = texts.usable_plan(plan, base, CFG)
    assert plan.picks == ["h1"] and plan.topics[0].items == ["n1", "n3"]
    assert "핵심 7개, 심층 주제 5개" in llm.prompts[1]
    # 표지 제목의 상한은 호의 종류마다 다르다
    assert f"제목 {CFG.cover_title_chars('weekly')}자까지" in llm.prompts[0]
    assert all(c.label in llm.prompts[0] for c in CFG.conditions)


async def test_a_total_without_its_period_is_asked_once_more():
    text = "최근(’11~’14.2) 가상 장애는 총 300건이다. 점검에 약 35분이 들었다."
    one = item(1, text, title="가상 장애 집계")
    bare = {**LEAD, "body": [said("최근 가상 장애가 300건 났다.", "n1")], "diagrams": [],
            "figure": {}, "figure_note": []}  # fmt: skip
    steps = [{"label": "살핀다"}, {"label": "고친다"}]
    flow = {"kind": "flow", "title": "점검의 차례", "sources": ["n1"], "steps": steps}
    whole = "2011년부터 2014년 2월까지 가상 장애가 300건 났다."
    full = {**bare, "body": [said(whole, "n1")], "diagrams": [flow]}
    page = {"highlights": [highlight(1, "가상 장애를 줄인다", "점검에 약 35분이 들었다.")]}

    async def run(*answers):
        llm = ScriptedLLM(*answers)
        request = WriteRequest(WEEK, [one], texts={"n1": text})
        return await writer(llm).write(request, spending=Spending()), llm.prompts

    got, prompts = await run(page, bare, full)
    assert got.lead.body[0].text == whole and got.lead.diagram.kind == "flow"
    assert "집계 기간 2011년~2014년 2월" in prompts[1] and use.MISSED in prompts[2]
    assert "‘300건’" in prompts[2] and use.NO_DRAWING in prompts[2]
    # 다시 물어도 나아지지 않거나 답이 없으면 앞의 것을 쓴다
    for later in ([bare], ["엉뚱한 답", "엉뚱한 답"]):
        got, _ = await run(page, bare, *later)
        assert got.lead.body[0].text == "최근 가상 장애가 300건 났다."
    # 빠진 조건도 같은 길로 다시 묻는다
    lost = {"highlights": [highlight(1, "가상 장애를 줄인다", "점검에 35분이 들었다.")]}
    got, prompts = await run(lost, page, full)
    assert "약" in got.highlights[0].body[0].text and "‘약’" in prompts[1]


async def test_a_drawing_uses_the_numbers_worth_comparing():
    text = "최근(’11~’14.2) 가상 장애 250건 중 110건(44%)은 먼지, 70건(28%)은 오배선이었다."
    one = item(1, text, title="가상 장애의 원인")
    steps = [{"label": "살핀다"}, {"label": "고친다"}]
    flow = {"kind": "flow", "title": "점검의 차례", "sources": ["n1"], "steps": steps}
    rows = [
        {"label": "먼지", "measure": {"value": "44", "unit": "%"}},
        {"label": "오배선", "measure": {"value": "28", "unit": "%"}},
    ]
    bars = {"kind": "bars", "title": "원인", "sources": ["n1"], "bars": rows}
    bars["caption"] = "2011년부터 2014년 2월까지 센 가상 장애의 원인"
    lead = {**LEAD, "body": [said("가상 장애의 원인을 살핀다.", "n1")], "figure": {}}
    lead["figure_note"] = []
    page = {"highlights": [highlight(1, "가상 장애를 줄인다", "가상 장애의 원인을 살핀다.")]}
    llm = ScriptedLLM(page, {**lead, "diagrams": [flow]}, {**lead, "diagrams": [flow, bars]})
    request = WriteRequest(WEEK, [one], texts={"n1": text})
    got = await writer(llm).write(request, spending=Spending())
    assert "[견줄 수] n1.f6=44%, n1.f8=28%" in llm.prompts[1]
    assert "bars 후보가 없다" in llm.prompts[2]
    assert got.lead.diagram.kind == "bars"


async def test_the_lead_is_the_first_line_at_a_glance():
    rows = [highlight(2, "달리는 시험 차", "시험용 차량이 시연에서 최대 120km로 달렸다."),
            highlight(1, "짧아진 점검", "점검 시간이 30분으로 줄었다.")]  # fmt: skip
    got, _, _ = await write({**PAGE, "highlights": rows}, LEAD)
    assert [h.title.sources for h in got.highlights] == [["n1"], ["n2"]]
    # AI 가 그 줄을 쓰지 않으면 기사의 제목과 첫 문장으로 채운다
    got, _, _ = await write({**PAGE, "highlights": rows[:1]}, LEAD)
    title, body = got.highlights[0].title.text, got.highlights[0].body[0].text
    assert (title, body) == (LEAD["title"]["text"], LEAD["body"][0]["text"])


async def test_a_title_that_hides_a_plan_is_asked_once_more():
    text = "가상공사는 승강장 불편을 덜 과제를 추진한다."
    one = item(1, text)
    page = {"highlights": [highlight(1, "승강장 불편을 줄인다", text)]}
    good = {"highlights": [highlight(1, "승강장 불편을 줄이기로 했다", text)]}
    lead = {**LEAD, "title": said("승강장 불편을, 줄이기로 했다", "n1"), "figure": {},
            "body": [said(text, "n1")], "figure_note": []}  # fmt: skip
    lead["diagrams"] = [{"kind": "flow", "title": "차례", "sources": ["n1"],
                         "steps": [{"label": "살핀다"}, {"label": "고친다"}]}]  # fmt: skip
    llm = ScriptedLLM(page, good, lead)
    request = WriteRequest(WEEK, [one], texts={"n1": text})
    got = await writer(llm).write(request, spending=Spending())
    assert "계획·예정인 일이다" in llm.prompts[1] and "추진" in got.highlights[0].body[0].text
    assert got.highlights[0].title.text == "승강장 불편을 줄이기로 했다"


async def test_a_drawing_stays_when_the_second_answer_has_none():
    text = "가상공사는 점검 시간을 90분에서 30분으로 줄일 계획이다. 가상 설비도 바꿀 예정이다."
    one = item(1, text)
    line = "점검 시간을 90분에서 30분으로 줄일 계획이다."
    lead = {**LEAD, "title": said("점검 시간을 줄인다", "n1"), "body": [said(line, "n1")],
            "figure": {}, "figure_note": [], "meaning": {}}  # fmt: skip
    drawn = {"kind": "flow", "title": "차례", "sources": ["n1"],
             "steps": [{"label": "점검"}, {"label": "설비"}]}  # fmt: skip
    page = {"highlights": [highlight(1, "점검 시간을 줄일 계획", line)], "lead": "n1"}
    # 제목 때문에 다시 물었더니 제목은 고치고 도해를 빠뜨렸다
    bold = {**lead, "body": [said("점검 시간을 30분으로 줄인다.", "n1")], "diagrams": [drawn]}
    fine = {**lead, "title": said("점검 시간을 줄일 계획", "n1"), "diagrams": []}
    got = await writer(ScriptedLLM(page, bold, fine)).write(
        WriteRequest(WEEK, [one], texts={"n1": text}), spending=Spending()
    )
    assert got.lead.title.text.replace("\n", " ") == "점검 시간을 줄일 계획"
    assert got.lead.diagram.kind == "flow"


async def test_a_big_number_must_be_told_and_a_speaker_kept():
    text = ("가상공사는 역 고치기에 30억 원을 쓴다. 담당 국장은 “낡은 승강장이 마을 사이를 갈라놓아"
            " 주민 이동에 불편을 준다”고 말했다.")  # fmt: skip
    one = item(1, text)
    won = next(f"n1.f{n}" for n, f in enumerate(one.facts, 1) if "30억" in f.text)
    bare = highlight(1, "낡은 역", "낡은 승강장이 마을 사이를 갈라놓아 주민 이동에 불편을 준다.",
                     fact=won, word="역 보수")  # fmt: skip
    told = highlight(1, "낡은 역", "가상공사는 역 고치기에 30억 원을 쓴다.", fact=won)
    lead = {**LEAD, "title": said("낡은 역을, 고친다", "n1"), "body": told["body"],
            "figure": {}, "figure_note": [], "meaning": {}, "diagrams": [
                {"kind": "flow", "title": "차례", "sources": ["n1"],
                 "steps": [{"label": "역"}, {"label": "승강장"}]}]}  # fmt: skip
    llm = ScriptedLLM({"highlights": [bare]}, {"highlights": [told]}, lead)
    got = await writer(llm).write(
        WriteRequest(WEEK, [one], texts={"n1": text}), spending=Spending()
    )
    assert "무엇인지 말하지 않는다" in llm.prompts[1] and "누군가의 설명" in llm.prompts[1]
    assert "30억" in got.highlights[0].body[0].text and got.highlights[0].figure.measure.value


async def test_the_note_under_the_big_number_is_asked_again():
    text = "가상공사는 역 고치기에 30억 원을 쓴다. 고칠 역은 14곳이다."
    one = item(1, text)
    won = next(f"n1.f{n}" for n, f in enumerate(one.facts, 1) if "30억" in f.text)
    cost, sites = "역 고치기에 30억 원을 쓴다.", "고칠 역은 14곳이다."
    lead = {**LEAD, "title": said("낡은 역을, 고친다", "n1"), "body": [said(sites, "n1")],
            "figure": {"fact": won}, "figure_note": [said(sites, "n1")], "meaning": {},
            "diagrams": [{"kind": "flow", "title": "차례", "sources": ["n1"],
                          "steps": [{"label": "역"}, {"label": "승강장"}]}]}  # fmt: skip
    llm = ScriptedLLM({"highlights": [highlight(1, "낡은 역", sites)]}, lead,
                      {**lead, "figure_note": [said(cost, "n1")]})  # fmt: skip
    got = await writer(llm).write(
        WriteRequest(WEEK, [one], texts={"n1": text}), spending=Spending()
    )
    assert "`figure_note` 가 이 수를 말하지 않는다" in llm.prompts[2]
    assert [s.text for s in got.lead.figure_note] == [cost]


@pytest.mark.parametrize(
    ("first", "second", "kept"),
    [(["가"], ["나", "다"], ["가"]), (["가"], ["나"], ["가"]), (["가", "나"], ["다"], ["다"])],
)
async def test_the_second_answer_is_used_only_when_it_is_better(first, second, kept):
    """적힌 것마다 흠 하나로 친다."""
    llm = ScriptedLLM({"rows": first}, {"rows": second})
    got = await writer(llm)._ask(llm, "", "", lambda x: x["rows"], Spending(), list)
    assert got == kept and len(llm.prompts) == 2


async def test_a_far_too_deep_answer_is_only_a_bad_answer():
    deep = '{"items":' + "[" * 100_000 + "]" * 100_000 + "}"
    nested = '{"diagrams":[' + '{"a":' * 3000 + "1" + "}" * 3000 + "]}"
    found = [FoundItem(source="fake", lane="news", title="제목", text="점검 시간이 줄었다.")]
    with pytest.raises(WriterFailed):
        await writer(ScriptedLLM(deep, deep)).summarize(found, spending=Spending())
    llm = ScriptedLLM(nested, nested)
    with pytest.raises(WriterFailed):
        await writer(llm)._ask(
            llm, "", "", lambda said: answers.diagrams(said["diagrams"], {}) or None, Spending()
        )


async def test_an_answer_with_broken_letters_is_asked_again():
    found = [FoundItem(source="fake", lane="news", title="제목", text="점검 시간이 줄었다.")]
    row = '{"items": [{"id": "s1", "summary": "점검이 %s짧아졌다."}]}'
    llm = ScriptedLLM(row % "\\ud83d", row % "")
    got = await writer(llm).summarize(found, spending=Spending())
    assert got[0].summary == "점검이 짧아졌다." and use.AGAIN in llm.prompts[1]


@pytest.mark.parametrize(
    "low, high, words", [(4, 6, "4~6문장"), (3, 4, "3~4문장"), (4, 4, "본문 4문장")]
)
async def test_the_lead_is_asked_for_the_sentences_in_the_settings(low, high, words):
    size = CFG.weekly.lead_sentences.model_copy(update={"min": low, "max": high})
    cfg = CFG.model_copy(
        update={"weekly": CFG.weekly.model_copy(update={"lead_sentences": size})}
    )
    llm = ScriptedLLM(PAGE, LEAD)
    await writer(llm, cfg).write(WriteRequest(WEEK, ITEMS), spending=Spending())
    assert words in llm.prompts[1] and "문장\n" not in llm.prompts[0].split("[소식]")[0]


def test_the_lead_size_is_not_written_into_the_instructions():
    text = (PROMPTS / "periodical_lead.md").read_text(encoding="utf-8")
    row = next(x for x in text.splitlines() if x.startswith("- `body`"))
    assert "[길이]" in row and "네 문장" not in row and "여섯 문장" not in row


def test_a_backward_sentence_range_is_refused():
    with pytest.raises(ValueError):
        type(CFG.weekly.lead_sentences)(min=5, max=4)


async def test_only_the_broken_row_is_lost_when_the_second_answer_is_broken_too():
    found = [FoundItem(source="fake", lane="news", title=f"제목 {n}", text="점검 시간이 줄었다.")
             for n in "가나"]  # fmt: skip
    bad = '{"items": [{"id": "s1", "summary": "점검이 \\ud83d짧아졌다."}, '
    bad += '{"id": "s2", "summary": "점검이 짧아졌다."}]}'
    got = await writer(ScriptedLLM(bad, bad, bad, bad)).summarize(found, spending=Spending())
    assert got[0] is None and got[1].summary == "점검이 짧아졌다."
