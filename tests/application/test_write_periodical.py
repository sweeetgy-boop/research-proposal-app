"""정기 보고서의 글쓰기 — 가짜 AI 로만."""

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
from rra.domain.rules import periodical_text as texts
from tests.periodical_ai import CALL, CFG, MONTH, WEEK, ScriptedLLM, item, writer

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
        highlight(1, "짧아진 점검", "점검 시간이 7분으로 줄었다.", fact="n1.f2"),  # 없는 수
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
    "figure_note": [said("점검에 드는 시간이다.", "n1")],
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
    # 없는 수를 쓴 후보는 뒤로 밀려 예비가 빈자리를 채운다
    assert [h.title.text for h in done.highlights[:2]] == ["사진으로 재는 마모", "짧아진 점검"]
    assert dropped == [("highlights.h1", "number")]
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
