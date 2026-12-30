"""월간호의 쪽 묶음·답 읽기·쪽 맞추기 (ADR 0147). 글은 모두 지어낸 것이다."""

from datetime import date

import pytest

from rra.domain.models.periodical import MonthPlan, Overflow, SourceDate, Suggestion
from rra.domain.models.periodical_content import MonthlyContent, NoteBlock, Sentence
from rra.domain.models.periodical_diagram import Bar, Bars, Measure
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_month_answers as answers
from rra.domain.rules import periodical_month_fit as fit
from rra.domain.rules import periodical_month_parts as parts
from rra.domain.rules import periodical_plans, periodical_relations, periodical_spans
from rra.domain.rules import periodical_text as texts
from tests import periodical_full_month as full
from tests.periodical_ai import CFG, MONTH, item
from tests.periodical_sample import month


def pick(name, *items):
    return Suggestion(id=name, title=f"지어낸 {name}", items=list(items))


def on(n, day, text="가상 노선을 점검했다.", **update):
    when = SourceDate(raw=str(day), value=day, precision="day")
    return item(n, text, published=when, **update)


# ── 핵심과 심층 주제 ─────────────────────────────────────
PLAN = MonthPlan(
    highlights=[pick("h1", "n1"), pick("h2", "n2"), pick("h3", "n3", "n4")],
    topics=[pick("d1", "n4", "n3"), pick("d2", "n9")],
)


def chosen(topic, *picks):
    return PLAN.model_copy(update={"topic": topic, "picks": list(picks)})


def test_the_deep_topic_is_the_first_line_of_the_glance():
    rows, inside = parts.glance(chosen("d1", "h1", "h3"), 5)
    assert [r.id for r in rows] == ["h3", "h1"] and inside
    # 고른 핵심에 없으면 자리가 있을 때만 넣고, 담당자가 고른 것은 빼지 않는다
    rows, inside = parts.glance(chosen("d2", "h1", "h2"), 3)
    assert [r.id for r in rows] == ["d2", "h1", "h2"] and inside
    rows, inside = parts.glance(chosen("d2", "h1", "h2"), 2)
    assert [r.id for r in rows] == ["h1", "h2"] and not inside


def test_the_default_picks_hold_the_first_topic():
    assert parts.default_picks(PLAN, 1) == ["h3"]
    assert parts.default_picks(PLAN, 5) == ["h3", "h1", "h2"]
    assert parts.default_picks(PLAN.model_copy(update={"topics": []}), 2) == ["h1", "h2"]


def test_a_plan_forgets_what_is_not_picked_any_more():
    left = parts.known_only(chosen("d1", "h1"), {"n1": 0, "n3": 0})
    assert [(r.id, r.items) for r in left.highlights] == [("h1", ["n1"]), ("h3", ["n3"])]
    assert [t.id for t in left.topics] == ["d1"]
    assert parts.chosen_topic(parts.known_only(chosen("d2"), {"n1": 0})) is None


# ── 묶음마다의 바탕 ───────────────────────────────────────
def test_what_each_page_is_written_from():
    items = [item(n, "글", field="safety" if n == 2 else "track") for n in range(1, 6)]
    assert [i.id for i in parts.deep_items(pick("d1", "n4"), items, 3)] == ["n4", "n1", "n3"]
    both = pick("d1", "n4", "n3")
    assert [i.id for i in parts.deep_items(both, items, 1)] == ["n4", "n3"]  # 주제의 것은 다
    rows = parts.news_items(items, first=["n5"], deep=["n4"], per_field=2)
    assert [i.id for i in rows] == ["n1", "n2", "n3"]  # 새 소식이 먼저다
    rows = parts.news_items(items, first=["n1", "n5"], deep=["n4"], per_field=2)
    assert [i.id for i in rows] == ["n2", "n3", "n1"]


def test_items_go_to_the_week_they_came_out_in():
    unsure = on(3, date(2027, 1, 12)).model_copy(
        update={"published": SourceDate(raw="2027-01", value=date(2027, 1, 1), precision="month")}
    )
    weeks = parts.by_week(MONTH, [on(1, date(2027, 1, 10)), on(2, date(2027, 1, 11)), unsure])
    assert list(weeks) == ["w1", "w2", "w3", "w4", "w5"]
    assert [[i.id for i in rows] for _, rows in weeks.values()] == [[], ["n1"], ["n2"], [], []]


def test_a_note_on_limits_is_never_the_one_left_out():
    rows = [NoteBlock(id=f"b{n}", limit=n == 3) for n in (1, 2, 3)]
    assert [n.id for n in parts.best_notes(rows, 2)] == ["b1", "b3"]
    assert parts.says_limits(["n1"], {"n1": "The method, However, failed."}, ["however"])
    assert not parts.says_limits(["n1"], {"n2": "however"}, ["however"])


# ── 비어 버린 묶음 ────────────────────────────────────────
def test_an_empty_part_keeps_what_was_written_before():
    old = month(4, hand_edited=True)
    new = old.model_copy(update={"highlights": [], "news": [], "hand_edited": False})
    done, kept, empty = parts.filled(new, old)
    assert done.highlights == old.highlights and done.news == old.news and done.hand_edited
    assert (kept, empty) == ([parts.GLANCE, parts.NEWS], [])
    assert parts.filled(old, None) == (old, [], [])
    assert parts.filled(new, None)[1:] == ([], [parts.GLANCE, parts.NEWS])


def test_the_two_deep_pages_are_never_mixed():
    old = month(4)
    front = old.deep.model_copy(update={"title": Sentence(), "body": []})
    done, kept, empty = parts.filled(old.model_copy(update={"deep": front}), old)
    assert done.deep == old.deep and kept == [parts.STAGES, parts.FIGURES] and not empty
    bare = old.deep.model_copy(update={"diagrams": [], "notes": [], "dark": NoteBlock(id="dark")})
    done, kept, empty = parts.filled(old.model_copy(update={"deep": bare}), old)
    assert done.deep == old.deep and kept == [parts.STAGES, parts.FIGURES] and not empty
    # 주제가 바뀌었으면 옛 뒤쪽을 붙이지 않는다 — 비워 두고 이어 쓴다
    other = bare.model_copy(update={"about": "다른 주제"})
    done, kept, empty = parts.filled(old.model_copy(update={"deep": other}), old)
    assert done.deep == other and (kept, empty) == ([], [parts.FIGURES])


# ── 답 읽기 ──────────────────────────────────────────────
def test_a_line_may_only_name_its_own_items():
    items = {f"n{n}": item(n, "가상 노선.") for n in (1, 2)}
    row = {
        "title": {"text": "제목", "sources": ["n2"]},
        "body": [{"text": "글.", "sources": ["n2"]}],
    }
    got = answers.highlights(
        [{"pick": "h1", **row}, {"pick": "h2", **row}, {"pick": "h9", **row}, "글"],
        [pick("h1", "n1"), pick("h2", "n2")], items,
    )  # fmt: skip
    assert list(got) == ["h2"]
    first, second = date(2027, 1, 4), date(2027, 1, 11)
    weeks = {"w1": (first, {"n1": items["n1"]}), "w2": (second, {"n2": items["n2"]})}
    lines = [{"item": "n1", "text": "하나", "strong": True}, {"item": "n2", "text": "다른 주"}]
    rows = [{"week": "w1", "lines": lines * 2}, {"week": "w8", "lines": lines}]
    got = answers.flow_lines(rows, weeks)
    assert [x.text.text for x in got[first]] == ["하나"] and got[second] == []


@pytest.mark.parametrize("junk", [None, "글", 3, [1, "가"], {"a": 1}, [{"name": 3, "cases": "가"}]])
def test_a_broken_answer_is_an_empty_one(junk):
    assert answers.stages(junk) == answers.notes(junk) == answers.proposals(junk) == []
    assert answers.highlights(junk, [], {}) == answers.flow_lines(junk, {}) == {}
    assert not answers.note(junk, "dark").body


# ── 쪽 맞추기 ─────────────────────────────────────────────
def over(*slots):
    return [Overflow(slot=s) for s in slots]


def test_every_page_of_a_month_can_be_made_shorter():
    whole = month(5)
    pages = {n: over(f"page.{n}") for n in range(3, 9)}
    pages[8] = over("sources")
    for n, slots in pages.items():
        content, steps = whole, 0
        while (less := fit.lighter(content, slots)) is not None:
            content, steps = less, steps + 1
            assert steps < 60, n
        assert (steps > 0) == (n != 8), n  # 소식이 모두 다른 글에도 쓰여 출처는 줄지 않는다
        assert all(parts.written(content).values()), n
        assert bool(fit.lowered(whole, content)) == (steps > 0)
        assert (fit.restored(whole, content, slots) == whole) == (n != 8 or not steps)
        assert fit.restored(whole, content, []) == content
    assert fit.lighter(whole, over("deep.diagram1", "cover.title")) is None


def test_five_weeks_of_long_lines_lose_the_plain_last_line_of_that_week():
    whole = month(5)
    week = whole.flow.weeks[2]
    less = fit.lighter(whole, over(f"flow.{week.start}"))
    assert [len(w.lines) for w in less.flow.weeks] == [4, 4, 3, 4, 4]
    assert less.flow.weeks[2].lines == week.lines[:3]
    name = layout.slots(whole)[f"flow.{week.start}"]
    assert fit.lowered(whole, less) == [f"{name} 1건"]


def test_a_limit_is_kept_to_the_end():
    long = [Sentence(text=f"지어낸 글 {n}이다.", sources=["n1"]) for n in range(3)]
    notes = [NoteBlock(id="a1", body=long, limit=True), NoteBlock(id="a2", body=long)]
    whole = month(4)
    content = whole.model_copy(update={"deep": whole.deep.model_copy(update={"notes": notes})})
    content = fit.lighter(content, over("page.5"))
    assert [len(n.body) for n in content.deep.notes] == [3, 2]
    while less := fit.lighter(content, over("page.5")):
        content = less
    assert [n.id for n in content.deep.notes] == ["a1"]
    # 한계를 말하는 글이 맨 뒤에 있어도 앞의 것이 내려간다
    notes = [NoteBlock(id="a2", body=long[:1]), NoteBlock(id="a1", body=long[:1], limit=True)]
    content = whole.model_copy(update={"deep": whole.deep.model_copy(update={"notes": notes})})
    while less := fit.lighter(content, over("page.5")):
        content = less
    assert [n.id for n in content.deep.notes] == ["a1"]


# ── 주간과 같은 규칙이 월간의 글도 본다 ───────────────────────
def test_the_weekly_checks_read_the_monthly_pages_too():
    read = {
        "n1": "가상 공사는 내년에 낡은 침목을 모두 바꿀 계획이다. 2011~2014년 고장은 250건이다.",
        "n2": "가상 기관은 “새 장치가 고장 난 곳을 더 빨리 찾아 정비 시간을 줄인다”라고 밝혔다.",
    }
    whole = month(4)
    line = whole.flow.weeks[0].lines[0]
    line.text = Sentence(text="가상 공사가 낡은 침목을 모두 바꿨다", sources=["n1"])
    whole.deep.body = [
        Sentence(text="고장은 모두 250건이다.", sources=["n1"]),
        Sentence(text="새 장치가 고장 난 곳을 빨리 찾아 정비 시간을 줄인다.", sources=["n2"]),
    ]
    assert isinstance(whole, MonthlyContent)
    assert ("한 달의 흐름", line.text.text) in periodical_plans.missing(whole, read)
    assert ("심층 주제", "250건", "2011~2014년") in periodical_spans.missing(whole, read)
    assert [w for w, _ in periodical_relations.unattributed(whole, read)] == ["심층 주제"]
    # 흐름표의 줄, 시사점, 과제 제안의 근거에서도 집계 기간이 빠지면 안다
    bare = [Sentence(text="고장은 모두 250건이다.", sources=["n1"])]
    whole = month(4, insights=bare)
    whole.flow.weeks[0].lines[0].text = Sentence(text="고장 250건 집계", sources=["n1"])
    whole.proposals[0].basis = bare
    where = {at for at, *_ in periodical_spans.missing(whole, read)}
    assert where == {"한 달의 흐름", "시사점", "과제 제안"}


def test_only_what_is_missing_is_written_and_the_rest_stays():
    plan, old = chosen("d1", "h1"), month(4)
    old.deep.about = "지어낸 d1"
    assert parts.to_write(old, plan) == [] and parts.to_write(None, plan) == []
    bare = old.model_copy(update={"news": [], "deep": old.deep.model_copy(update={
        "diagrams": [], "notes": [], "dark": NoteBlock(id="dark")})})  # fmt: skip
    assert parts.to_write(bare, plan) == [parts.FIGURES, parts.NEWS]
    new = parts.only(month(5), parts.to_write(bare, plan))
    done = parts.joined(bare, new, parts.to_write(bare, plan))
    assert done.news == new.news and done.deep.diagrams == new.deep.diagrams
    assert done.deep.stages == bare.deep.stages and done.deep.about == "지어낸 d1"
    assert done.flow == bare.flow and done.highlights == bare.highlights
    # 이번에도 받지 못한 것은 그대로 둔다
    assert parts.joined(bare, MonthlyContent(), [parts.NEWS, parts.STAGES]) == bare
    # 주제가 바뀌면 심층 두 쪽을 함께 새로 쓴다. 무엇으로 썼는지 모르는 옛 글은 묻지 않는다
    assert parts.to_write(old, chosen("d2")) == [parts.STAGES, parts.FIGURES]
    old.deep.about = ""
    assert parts.to_write(old, chosen("d2")) == []


def test_topics_with_numbers_to_put_side_by_side_come_first():
    said = ("가상 역을 고쳤다.", "가상 문은 20%, 창은 30%, 벽은 4%다.", "길은 20분, 창은 30분이다.")
    items = {f"n{n}": item(n, text) for n, text in enumerate(said, 1)}
    plan = MonthPlan(topics=[pick("d1", "n1"), pick("d2", "n3"), pick("d3", "n2")])
    assert [t.id for t in parts.topics_in_order(plan, items, {"news"}).topics] == ["d3", "d2", "d1"]
    # 연구와 정책이 함께 있는 주제가 수보다 먼저다
    items["n4"] = item(4, "가상 논문이다.", lane="overseas")
    mixed = plan.model_copy(update={"topics": [*plan.topics, pick("d4", "n1", "n4")]})
    assert parts.topics_in_order(mixed, items, {"news"}).topics[0].id == "d4"


def test_the_first_topic_is_always_among_the_highlights():
    assert parts.with_first_topic(PLAN) == PLAN
    lone = PLAN.model_copy(update={"topics": [pick("d1", "n9")]})
    got = parts.with_first_topic(lone)
    assert [(h.id, h.items) for h in got.highlights][0] == ("h4", ["n9"])
    assert parts.default_picks(got, 2) == ["h4", "h1"]


# ── 확정 전 점검에서 알리는 것 ────────────────────────────
def told(content, count=18):
    return " ".join(flow.advice(full.issue(content, count=count), CFG))


def test_what_is_wrong_with_a_month_is_told_before_it_is_fixed():
    whole = full.content()
    clean = told(whole)
    assert not any(t in clean for t in ("막대가 그려지지", "과제 제안이", "요약과 거의 같은"))
    bars = whole.deep.diagrams[0]
    bars.bars[0].measure = Measure(value="3", unit="곳")
    assert "막대가 그려지지 않습니다" in told(whole)
    whole.proposals = [whole.proposals[0].model_copy(update={"id": f"p{n}"}) for n in range(1, 5)]
    assert "3건보다 많은 4건" in told(whole)
    issue = full.issue(whole)
    issue.items[0].summary = whole.deep.body[0].text
    said = " ".join(flow.advice(issue, CFG))
    assert "저장된 요약과 거의 같은 글" in said and "심층 주제" in said


def test_a_field_used_only_in_the_deep_pages_is_not_called_empty():
    whole = full.content()
    rows = [r for r in whole.news if r.field != whole.deep.field]
    whole.news = rows
    issue = full.issue(whole)
    label = next(f.label for f in CFG.fields if f.id == whole.deep.field)
    notes = " ".join(layout.sheet(issue, CFG).notes)
    assert label not in notes


def test_bars_that_cannot_be_drawn_are_never_kept_from_an_answer():
    def kept(text, *rows):
        base = texts.ground([item(1, text)], CFG, {"n1": text})
        made = Bars(title="가상 문과 창", sources=["n1"], bars=[
            Bar(label=n, measure=Measure(value=v, unit=u)) for n, v, u in rows])  # fmt: skip
        return texts.ai_diagram(made, base, CFG) is not None

    assert kept("가상 문은 20%, 가상 창은 30%이다.", ("문", "20", "%"), ("창", "30", "%"))
    more = "가상 문은 20명 이상, 가상 창은 30명 이상이다."
    assert not kept(more, ("문", "20", "명 이상"), ("창", "30", "명 이상"))
    # 만·억이 다르게 붙어도 바탕 단위가 같으면 견준다
    large = "가상 부지는 50만㎡, 가상 광장은 5,000㎡이다."
    assert kept(large, ("부지", "50만", "㎡"), ("광장", "5,000", "㎡"))
    assert kept(large, ("부지", "50", "만㎡"), ("광장", "5,000", "㎡"))
