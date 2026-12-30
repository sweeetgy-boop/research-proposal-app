"""월간호의 글쓰기 — 가짜 AI 로만, 글은 모두 지어낸 것이다."""

from datetime import date

import pytest

from rra.application.ports.llm import Stalled
from rra.application.ports.periodical_writer import (
    PeriodicalWriterPort,
    Spending,
    WriteRequest,
    WriterFailed,
)
from rra.application.usecases import write_monthly as use
from rra.domain.models.periodical import Cover, MonthPlan, SourceDate, Suggestion
from rra.domain.models.periodical_content import MonthlyContent
from rra.domain.rules import periodical_month_parts as parts
from rra.domain.rules import periodical_text as texts
from tests.periodical_ai import CALL, CFG, MONTH, ScriptedLLM, item, monthly_writer


def on(n, day, text, **update):
    when = SourceDate(raw=f"2027-01-{day:02}", value=date(2027, 1, day), precision="day")
    return item(n, text, f"지어낸 {'가나다라마바'[n]} 소식", published=when, **update)


ITEMS = [
    on(1, 5, "가상 노선의 점검 시간이 90분에서 35분으로 줄었다."),
    on(2, 13, "시험용 차량이 시연에서 최대 130km로 달렸다.", field="vehicle"),
    on(3, 20, "레일 마모를 사진으로 재는 방법을 다뤘다. 다만 비가 오면 재기 어렵다."),
    on(4, 21, "가상 역의 승강장 문을 새로 달았다.", field="safety"),
]
TEXTS = {i.id: i.summary for i in ITEMS}
PLAN = MonthPlan(
    highlights=[
        Suggestion(id="h1", title="빨라진 시험 차량", items=["n2"]),
        Suggestion(id="h2", title="짧아진 점검", items=["n1"]),
    ],
    topics=[Suggestion(id="d1", title="점검을 사람 대신 기계가", items=["n1", "n3"])],
    picks=["h1", "h2"],
    topic="d1",
)


def said(text, *ids, **more):
    return {"text": text, "sources": list(ids), **more}


GLANCE = {
    "highlights": [
        {"pick": "h2", "figure": {"fact": "n1.f2", "word": "점검"},
         "title": said("짧아진 점검", "n1"), "body": [said("점검 시간이 35분으로 줄었다.", "n1")]},
        {"pick": "h1", "figure": {"fact": "", "word": "차량"},
         "title": said("달린 시험 차량", "n2"),
         "body": [said("시험용 차량이 시연에서 달렸다.", "n2")]},
    ]
}  # fmt: skip
STAGES = {
    "titles": [said("점검은 기계가, 판단은 사람이", "n1")],
    "body": [said("가상 노선의 점검 시간이 줄었다.", "n1", bold="점검 시간")],
    "stages": [
        {"name": "재기", "note": "사진으로 잰다",
         "cases": [{"name": "레일", **said("레일 마모를 사진으로 재는 방법을 다뤘다.", "n3")}]},
    ],
}  # fmt: skip
SIDES = {"before": {"label": "이전", "fact": "n1.f1"}, "after": {"label": "이후", "fact": "n1.f2"}}
STEPS = [{"label": "찍기", "note": "사진"}, {"label": "재기", "note": "마모"}]
FIGURES = {
    "diagrams": [
        {"kind": "flow", "title": "재는 차례", "sources": ["n3"], "steps": STEPS},
        {"kind": "before_after", "title": "달라진 시간", "sources": ["n1"], **SIDES},
    ],
    "dark": {"title": said("줄어든 시간", "n1"), "body": [said("점검 시간이 줄었다.", "n1")]},
    "notes": [
        {"title": said("비 오는 날의 한계", "n3"), "body": [said("비가 오면 재기 어렵다.", "n3")],
         "limit": True},
    ],
}  # fmt: skip
FLOW = {
    "lead": [said("점검과 차량의 소식이 있었다.", "n1", "n2")],
    "weeks": [
        {"week": "w1", "lines": [{"item": "n1", "text": "점검 시간 단축", "strong": True}]},
        {"week": "w2", "lines": [{"item": "n2", "text": "시험용 차량 시연"}]},
        {"week": "w3", "lines": [{"item": "n4", "text": "가상 역의 새 승강장 문 설치"},
                                 {"item": "n3", "text": "사진으로 레일 마모 재기"}]},
    ],
}  # fmt: skip
NEWS = {
    "news": [
        {"item": "n2", "title": "달린 시험 차량", "body": ["시험용 차량이 시연에서 달렸다."]},
        {"item": "n4", "title": "새 승강장 문", "body": ["가상 역의 승강장 문을 새로 달았다."]},
    ]
}
IDEAS = {
    "insights": [said("사진으로 재는 방법을 살펴볼 만하다.", "n3", bold="사진으로")],
    "proposals": [
        {"title": "사진으로 마모를 재는 방법", "basis": [said("레일 마모를 사진으로 쟀다.", "n3")],
         "work": "여러 노선에서 재 본다.", "use": "점검에 쓴다."},
    ],
}  # fmt: skip
ALL = (GLANCE, STAGES, FIGURES, FLOW, NEWS, IDEAS)


async def write(*answers, plan=PLAN, items=ITEMS, spending=None, cfg=CFG):
    llm, told = ScriptedLLM(*answers), []
    request = WriteRequest(MONTH, items, texts=TEXTS, plan=plan, tell=told.append)
    spending = spending or Spending()
    got = await monthly_writer(llm, cfg).write(request, spending=spending)
    return got, llm, told


async def test_a_month_survives_the_checks_part_by_part():
    assert isinstance(monthly_writer(ScriptedLLM()), PeriodicalWriterPort)
    spending = Spending()
    got, llm, told = await write(*ALL, spending=spending)
    assert isinstance(got, MonthlyContent) and all(parts.written(got).values()) and told == []
    done, dropped = texts.checked(got, texts.ground(ITEMS, CFG, TEXTS), CFG)
    assert dropped == [] and parts.written(done) == parts.written(got)
    assert len(llm.prompts) == 6 and spending.spent_usd == pytest.approx(6 * CALL)
    # 심층 주제의 소식이 첫 줄이고 강조한다
    assert [h.title.sources for h in got.highlights] == [["n1"], ["n2"]] and got.accent == "h1"
    assert [d.kind for d in got.deep.diagrams] == ["flow", "before_after"]
    assert got.deep.notes[0].limit and got.deep.field == "track"
    lines = [[x.text.sources[0] for x in w.lines] for w in got.flow.weeks]
    assert lines == [["n1"], ["n2"], ["n3", "n4"], []]  # 날짜 차례
    assert [r.title.sources for r in got.news] == [["n4"], ["n2"]]  # 새 소식이 먼저다


async def test_one_failed_part_leaves_the_others():
    got, _, told = await write(GLANCE, STAGES, FIGURES, Stalled("늦다"), NEWS, IDEAS)
    assert [p for p, have in parts.written(got).items() if not have] == [parts.FLOW]
    assert len(told) == 1 and parts.FLOW in told[0]
    got, llm, told = await write(GLANCE, "글", "글", FLOW, NEWS, IDEAS)
    empty = [p for p, have in parts.written(got).items() if not have]
    assert empty == [parts.STAGES, parts.FIGURES] and len(llm.prompts) == 6  # 뒤쪽은 묻지 않는다
    assert parts.STAGES in told[0] and parts.FIGURES in told[0]


async def test_nothing_written_at_all_is_a_failure():
    with pytest.raises(WriterFailed):
        await write(*[Stalled("늦다")] * 6)


async def test_the_cost_cap_stops_the_later_parts():
    spending = Spending(limit_usd=1.5 * CALL)
    got, llm, told = await write(*ALL, spending=spending)
    assert len(llm.prompts) == 2 and got.highlights and got.deep.body
    assert "상한" in told[0] and parts.IDEAS in told[0]


async def test_what_the_answer_missed_is_filled_from_what_is_stored():
    wrong = {**GLANCE["highlights"][0], "body": [said("점검 시간이 7분으로 줄었다.", "n1")]}
    glance = {"highlights": [wrong]}
    flow = {"lead": [], "weeks": FLOW["weeks"][:1]}
    news = {"news": NEWS["news"][:1]}
    got, llm, _ = await write(glance, glance, STAGES, FIGURES, flow, flow, news, IDEAS)
    assert "빠진 줄이 있다: h1" in llm.prompts[1] and "빠진 줄이 있다: w2, w3" in llm.prompts[5]
    assert [h.title.text for h in got.highlights] == ["짧아진 점검", "빨라진 시험 차량"]
    assert "7분" not in got.model_dump_json()
    assert [len(w.lines) for w in got.flow.weeks] == [1, 1, 2, 0]
    assert [r.title.sources for r in got.news] == [["n4"], ["n2"]]


async def test_a_limit_in_the_sources_is_asked_for_once_more():
    bare = {**FIGURES, "notes": [{**FIGURES["notes"][0], "limit": False}]}
    got, llm, _ = await write(GLANCE, STAGES, bare, FIGURES, FLOW, NEWS, IDEAS)
    assert use.NO_LIMIT in llm.prompts[3] and got.deep.notes[0].limit


async def test_a_trial_named_at_the_head_of_an_english_sentence_binds_the_month_too():
    text = "In laboratory tests, the imagined pads lasted 40 days."
    pads = on(2, 13, text, field="vehicle")
    items = [ITEMS[0], pads, *ITEMS[2:]]

    def glance(body):
        first, second = GLANCE["highlights"]
        return {"highlights": [first, {**second, "body": [said(body, "n2")]}]}

    bare, whole = "가상 패드는 40일을 버텼다.", "가상 패드는 실험실 시험에서 40일을 버텼다."
    flow = {**FLOW, "weeks": [FLOW["weeks"][0], FLOW["weeks"][2]]}
    news = {"news": [{"item": "n2", "title": "가상 패드", "body": [whole]}, NEWS["news"][1]]}
    texts_ = TEXTS | {"n2": text}
    llm = ScriptedLLM(glance(bare), glance(whole), STAGES, FIGURES, flow, flow, news, news, IDEAS)
    request = WriteRequest(MONTH, items, texts=texts_, plan=PLAN)
    got = await monthly_writer(llm).write(request, spending=Spending())
    assert bare in llm.prompts[1] and "시험" in llm.prompts[1]
    assert got.highlights[1].body[0].text == whole
    # 그래도 빠지면 확정 전 점검이 막는다
    got.highlights[1].body[0].text = bare
    problems = texts.recheck(got, Cover(), texts.ground(items, CFG, texts_), CFG)
    assert [p.quote for p in problems if p.code == "condition"] == [bare]


async def test_a_better_answer_without_a_drawing_keeps_the_first_drawing():
    fast = {"title": said("달린 차량", "n2"), "body": [said("차량이 130km로 달렸다.", "n2")]}
    bare = {**FIGURES, "dark": fast, "notes": [{**FIGURES["notes"][0], "limit": False}]}
    undrawn = {**FIGURES, "diagrams": []}
    got, _, _ = await write(GLANCE, STAGES, bare, undrawn, FLOW, NEWS, IDEAS)
    assert got.deep.notes[0].limit and got.deep.dark.title.text == "줄어든 시간"  # 나아진 답
    assert [d.kind for d in got.deep.diagrams] == ["flow", "before_after"]


async def test_when_every_title_is_turned_down_the_chosen_topic_is_the_title():
    stages = {**STAGES, "titles": [said("점검은 7분, 판단은 사람이", "n1")]}
    got, _, _ = await write(GLANCE, stages, *ALL[2:])
    assert "".join(got.deep.title.text.split()) == "점검을사람대신기계가"
    assert got.deep.title.sources == ["n1", "n3"]


async def test_the_topic_must_still_be_among_the_items():
    with pytest.raises(WriterFailed, match="심층 주제"):
        await write(*ALL, items=ITEMS[1:2] + ITEMS[3:])
    with pytest.raises(WriterFailed, match="심층 주제"):
        await write(*ALL, plan=None)


async def test_a_topic_left_out_of_a_full_glance_is_told():
    own = CFG.monthly.model_copy(update={"highlights": 1})
    plan = PLAN.model_copy(update={"picks": ["h1"]})
    glance = {"highlights": GLANCE["highlights"][1:]}
    cfg = CFG.model_copy(update={"monthly": own})
    got, _, told = await write(glance, *ALL[1:], plan=plan, cfg=cfg)
    assert told == [use.TOPIC_LEFT_OUT] and [h.title.sources for h in got.highlights] == [["n2"]]


# ── 길이와 말투 ───────────────────────────────────────────
async def test_what_would_not_fit_is_asked_for_once_more():
    long = {**GLANCE["highlights"][0], "title": said("가상 노선의 점검을 짧게 하는 " * 2, "n1")}
    glance = {"highlights": [long, GLANCE["highlights"][1]]}
    got, llm, _ = await write(glance, glance, *ALL[1:])
    assert "h2 의 제목" in llm.prompts[1]
    assert got.highlights[0].title.text == "짧아진 점검"  # 그래도 길면 고른 핵심의 제목
    basis = [said("레일 마모를 사진으로 쟀다. " * 5, "n3"), said("레일 마모를 다뤘다.", "n3")]
    ideas = {**IDEAS, "proposals": [{**IDEAS["proposals"][0], "basis": basis}]}
    got, llm, _ = await write(*ALL[:5], ideas, ideas)
    assert "p1 의 근거" in llm.prompts[6] and len(got.proposals[0].basis) == 1


async def test_the_lines_of_the_flow_end_in_a_noun_and_may_carry_the_day_it_happened():
    texts_ = TEXTS | {"n2": "1월 14일 시험용 차량이 시연에서 달렸다."}

    def flow(text, day):
        week = {"week": "w2", "lines": [{"item": "n2", "text": text, "day": day, "strong": True}]}
        first = {"week": "w1", "lines": [{**FLOW["weeks"][0]["lines"][0], "day": "2027-01-06"}]}
        third = {"week": "w3", "lines": [{**FLOW["weeks"][2]["lines"][0], "strong": True}]}
        return {**FLOW, "weeks": [first, week, third]}

    verb, noun = flow("시험용 차량이 달렸다", ""), flow("시험용 차량 시연", "2027-01-14")
    llm = ScriptedLLM(GLANCE, STAGES, FIGURES, verb, noun, NEWS, IDEAS)
    request = WriteRequest(MONTH, ITEMS, texts=texts_, plan=PLAN, written_on=date(2027, 1, 20))
    got = await monthly_writer(llm).write(request, spending=Spending())
    assert "“시험용 차량이 달렸다”" in llm.prompts[4]
    assert all("[쓰는 날] 2027-01-20" in p for p in llm.prompts)
    first, second, third, _ = (w.lines[0] for w in [*got.flow.weeks[:3], got.flow.weeks[0]])
    assert (second.day, second.happened) == (date(2027, 1, 14), True)
    assert (first.day, first.happened) == (None, False)  # 자료에 없는 날
    # 굵은 줄은 온 달에 둘 — 심층 주제와 핵심의 소식부터
    assert [x.strong for x in (first, second, third)] == [True, True, False]


async def test_a_short_piece_left_with_only_a_title_is_asked_for_again():
    body = [said("모두 99곳에서 쟀다.", "n3")]
    empty = {"title": said("지어낸 한계", "n3"), "body": body, "limit": True}
    bad = {**FIGURES, "notes": [empty]}
    _, llm, _ = await write(GLANCE, STAGES, bad, FIGURES, FLOW, NEWS, IDEAS)
    assert "짧은 글 ‘지어낸 한계’" in llm.prompts[3]


async def test_the_sources_are_trimmed_before_writing():
    own = CFG.monthly.model_copy(update={"sources": 5})
    more = [on(5, 22, "가상 역을 고쳤다.", field="safety")]
    items = [*ITEMS, *more, on(4, 23, "가상 문을 고쳤다.", field="safety").model_copy(
        update={"id": "n6"})]  # fmt: skip
    _, llm, told = await write(*ALL, items=items, cfg=CFG.model_copy(update={"monthly": own}))
    assert told == [use.FEWER_ITEMS.format(all=6, n=5)]
    assert not any("가상 문을 고쳤다" in p for p in llm.prompts)


async def test_the_dark_box_needs_two_values_and_bars_take_every_number():
    empty = {
        "before": {"label": "이전", "fact": "", "lines": ["점검 시간"]},
        "after": {"label": "이후", "fact": "", "lines": ["줄었다"]},
    }
    diagrams = [FIGURES["diagrams"][0], {**FIGURES["diagrams"][1], **empty}]
    got, _, _ = await write(GLANCE, STAGES, {**FIGURES, "diagrams": diagrams}, *ALL[3:])
    assert [d.kind for d in got.deep.diagrams] == ["flow"]


# ── 모자란 묶음만 ─────────────────────────────────────────
async def test_only_the_asked_parts_are_written_beside_what_is_there():
    have, _, _ = await write(*ALL)
    llm = ScriptedLLM(FIGURES, NEWS)
    asked = [parts.FIGURES, parts.NEWS]
    request = WriteRequest(MONTH, ITEMS, texts=TEXTS, plan=PLAN, parts=asked, have=have)
    got = await monthly_writer(llm).write(request, spending=Spending())
    assert len(llm.prompts) == 2
    assert [p for p, yes in parts.written(got).items() if yes] == asked
    assert parts.joined(have, got, asked) == have


async def test_no_more_ideas_than_the_setting_are_taken():
    one = IDEAS["proposals"][0]
    many = [{**one, "title": f"사진으로 재는 방법 {x}"} for x in "가나다라마"]
    got, _, _ = await write(*ALL[:5], {**IDEAS, "proposals": many})
    assert len(got.proposals) == CFG.monthly.proposals == 3


async def test_a_highlight_names_only_the_items_it_stands_on():
    more = {**GLANCE["highlights"][0], "body": [said("점검 시간이 줄었다.", "n1", "n2")]}
    got, _, _ = await write({"highlights": [more, GLANCE["highlights"][1]]}, *ALL[1:])
    assert got.highlights[0].body[0].sources == ["n1"]


async def test_the_lead_of_a_week_always_has_a_line_of_its_own():
    items = [i.model_copy(update={"weight": 2}) if i.id == "n4" else i for i in ITEMS]
    short = {**FLOW, "weeks": [*FLOW["weeks"][:2], {"week": "w3", "lines": [
        {"item": "n3", "text": "사진으로 레일 마모 재기", "strong": True}]}]}  # fmt: skip
    got, llm, _ = await write(GLANCE, STAGES, FIGURES, short, short, NEWS, IDEAS, items=items)
    assert "w3 에 n4" in llm.prompts[4] and "w3 의 소식이 더 있다" in llm.prompts[4]
    assert "무게: 그 주의 핵심 소식" in llm.prompts[3]
    assert [x.text.sources for x in got.flow.weeks[2].lines] == [["n3"], ["n4"]]
    # 한 줄만 실을 수 있어도 핵심 기사가 남는다
    own = CFG.monthly.model_copy(update={"week_lines": 1, "week_lines_least": 1})
    cfg = CFG.model_copy(update={"monthly": own})
    got, _, _ = await write(
        GLANCE, STAGES, FIGURES, short, short, NEWS, IDEAS, items=items, cfg=cfg
    )
    assert [x.text.sources for x in got.flow.weeks[2].lines] == [["n4"]]


async def test_two_values_in_the_dark_box_are_drawn_big():
    text = "가상 노선의 점검 시간이 80분에서 35분으로 줄었다."
    texts_ = {**TEXTS, "n1": text}
    items = [on(1, 6, text), *ITEMS[1:]]
    bare = {**FIGURES, "diagrams": FIGURES["diagrams"][:1],
            "dark": {"title": said("줄어든 시간", "n1"), "body": [said(text, "n1")]}}  # fmt: skip
    llm = ScriptedLLM(GLANCE, STAGES, bare, bare, FLOW, NEWS, IDEAS)
    request = WriteRequest(MONTH, items, texts=texts_, plan=PLAN, tell=[].append)
    got = await monthly_writer(llm, CFG).write(request, spending=Spending())
    assert "n1: 80분 → 35분" in llm.prompts[2] and "before_after 가 없다" in llm.prompts[3]
    dark = got.deep.diagrams[-1]
    assert (dark.kind, dark.before.measure.text, dark.after.measure.text) == (
        "before_after", "80 분", "35 분")  # fmt: skip


async def test_a_width_told_wrong_is_asked_again():
    text = "가상 노선의 점검 시간이 80분에서 35분으로 줄었다."
    wrong = {"highlights": [{**GLANCE["highlights"][0], "title": said("점검 35분 단축", "n1")},
                            GLANCE["highlights"][1]]}  # fmt: skip
    llm = ScriptedLLM(wrong, *ALL)
    request = WriteRequest(
        MONTH, [on(1, 6, text), *ITEMS[1:]], texts={**TEXTS, "n1": text}, plan=PLAN,
        tell=[].append,
    )  # fmt: skip
    await monthly_writer(llm, CFG).write(request, spending=Spending())
    assert "줄거나 늘어난 폭이 아니라" in llm.prompts[1]


async def test_the_plan_sees_the_leads_of_every_week_at_once():
    row = {"title": "점검", "reason": "까닭.", "items": ["n1"]}
    llm = ScriptedLLM({"highlights": [row], "topics": [row]})
    items = [i.model_copy(update={"weight": 2 * (i.id in ("n1", "n4"))}) for i in ITEMS]
    await monthly_writer(llm).plan(MONTH, items, highlights=5, topics=3, spending=Spending())
    assert f"[주마다의 핵심 소식]\n- 1주 n1: {items[0].title}\n- 3주 n4:" in llm.prompts[0]


async def test_a_lead_filled_into_the_flow_is_a_short_name():
    said = "가상부는 제3차 가상망 구축계획을 마련해 25일 고시할 예정이라고 밝혔다."
    lead = on(4, 21, said, field="safety")
    lead = lead.model_copy(update={"title": "길이 도시를 잇는다", "weight": 2})
    short = {**FLOW, "weeks": FLOW["weeks"][:2]}
    request = WriteRequest(
        MONTH, [*ITEMS[:3], lead], texts={**TEXTS, "n4": said}, plan=PLAN, tell=[].append
    )
    llm = ScriptedLLM(GLANCE, STAGES, FIGURES, short, short, NEWS, IDEAS)
    got = await monthly_writer(llm).write(request, spending=Spending())
    assert "제3차 가상망 구축계획 고시 예정" in [x.text.text for x in got.flow.weeks[2].lines]
