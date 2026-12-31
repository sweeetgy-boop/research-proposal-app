"""월간호의 흐름 — 주간호 모으기부터 다시 쓰기까지, 가짜로 (ADR 0147)."""

from datetime import date

import pytest

from rra.adapters.fake.periodicals import FakePeriodicalSource, FakePeriodicalWriter
from rra.application.ports.periodical_print import Printed
from rra.application.services import periodical_fit as service
from rra.application.services.periodical_desk import PeriodicalRejected, Step, _doubts
from rra.domain.models.periodical import Fact, Overflow, SourceFailure, SourceFind
from rra.domain.models.periodical_content import (
    DeepArticle,
    FieldPage,
    Lowered,
    MonthlyContent,
    NewsRow,
    Sentence,
)
from rra.domain.models.periodical_diagram import Measure
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_month_parts as parts
from rra.domain.rules import periodical_text as texts
from tests import periodical_full_month as full
from tests import periodicals as T
from tests.periodical_sample import month as month_content
from tests.periodicals import shape  # noqa: F401

pytestmark = pytest.mark.usefixtures("shape")

DAY = date(2027, 1, 5)


async def gathered(d, choice="find"):
    i, _ = d.open(T.OWNER, "monthly", DAY)
    weeks = [w.model_copy(update={"choice": choice}) for w in d.week_choices(i)]
    i = d.choose_weeks(T.OWNER, i.id, base_version=i.version, weeks=weeks)
    job = await d.do(T.OWNER, i.id, Step("find"))
    assert job.status == "done", job.message
    return d.get(i.id)


async def fixed_week(d, day=DAY):
    i = await T.ready(d, "weekly", day)
    return await d.fix(T.OWNER, i.id, base_version=i.version)


async def test_refilled_weeks_bring_only_their_default_picks():
    cfg = T.settings()
    cfg = cfg.model_copy(update={"find": cfg.find.model_copy(update={"default_picks": 1})})
    d = T.desk(settings=cfg)
    i = await gathered(d)
    # 종전 모양은 주마다 많아야 하나, 새 모양은 그 주의 분야마다 많아야 하나
    each = len(cfg.field_pages.fields) if T.new_shape() else 1
    assert len(i.items) > len(i.picks) > 0 and len(i.picks) <= len(i.weeks) * each
    # 담당자가 뺀 소식은 다시 찾아도 돌아오지 않는다
    out = i.picks[0]
    other = [x.id for x in i.items if x.id not in i.picks][:1]
    i = d.pick(T.OWNER, i.id, base_version=i.version, picks=[*i.picks[1:], *other], lead="")
    await d.do(T.OWNER, i.id, Step("find"))
    assert out not in d.get(i.id).picks


async def test_the_picks_of_a_fixed_week_all_come_and_an_open_draft_is_only_told():
    d = T.desk()
    week = await fixed_week(d)
    draft, _ = d.open(T.OWNER, "weekly", date(2027, 1, 13))
    i = await gathered(d, "skip")
    assert len(i.items) == len(i.picks) == len(week.picks)
    assert [m.issue for m in i.made_from] == [week.id]
    assert d.unfixed_weeks(i.period) == {draft.id}
    # 종이: 재료가 된 주간호와 모으지 않은 주를 밝히고 "소식 없음" 이라 하지 않는다
    sheet = layout.sheet(i, d.settings)
    said = " ".join(sheet.notes)
    assert "제1호" in said and "자료를 모으지 않은 주: 1주·3주·4주·5주" in said
    words = d.settings.wording
    starts = [w.start for w in i.weeks]
    assert [sheet.empty_line(s) for s in starts] == [words.skipped_week] * 4
    assert sheet.empty_line(week.period.start) == words.unlisted_week


async def test_an_empty_week_is_only_said_after_looking():
    d = T.desk(sources={})
    week = month.week_ids(T.issue("monthly").period)
    i = await gathered(d)
    sheet = layout.sheet(i, d.settings)
    assert {sheet.empty_line(p.start) for p in week.values()} == {d.settings.wording.empty_week}


class TopicLast(FakePeriodicalWriter):
    """심층 주제를 말하는 핵심을 맨 뒤에 낸다."""

    async def plan(self, *args, **more):
        got = await super().plan(*args, **more)
        last = got.topics[0].items[0]
        rows = sorted(got.highlights, key=lambda h: last in h.items)
        return got.model_copy(update={"highlights": rows})


async def test_the_default_plan_opens_with_the_first_topic():
    d = T.desk(writer=TopicLast())
    i = await gathered(d)
    await d.do(T.OWNER, i.id, Step("plan"))
    plan = d.get(i.id).plan
    assert len(plan.highlights) > 1 and plan.picks[0] != plan.highlights[0].id
    first = next(h for h in plan.highlights if h.id == plan.picks[0])
    assert set(first.items) & set(plan.topics[0].items)


def implied(page):
    """시사점의 글 — 다시 쓴 뒤에는 확인을 다시 받으므로 확인 표시는 보지 않는다."""
    if not page.implications:
        return []
    return [r.model_dump(exclude={"checked"}) for r in page.implications.rows]


def no_news(page):
    """분야의 소식이 빈 글 — 종전 모양은 한 묶음이, 새 모양은 글이 있는 첫 분야의 쪽이 빈다."""
    first = next((p for p in page.field_pages if p.title.text), None)
    if first is None:
        return {"news": []}
    bare = FieldPage(field=first.field, label=first.label)
    return {"field_pages": [bare if p is first else p for p in page.field_pages]}


class Partly(FakePeriodicalWriter):
    """둘째부터는 분야별 소식(새 모양은 첫 분야의 쪽)과 심층 주제를 쓰지 못한다."""

    wrote = 0

    async def write(self, request, *, spending):
        got = await super().write(request, spending=spending)
        self.wrote += 1
        if got.kind != "monthly" or self.wrote == 1:
            return got
        request.tell("쓰지 못한 묶음이 있습니다.")
        deep = got.deep.model_copy(update={"title": Sentence(), "body": []})
        return got.model_copy(update={**no_news(got), "deep": deep})


async def test_writing_again_keeps_the_part_that_failed():
    d = T.desk(writer=Partly())
    i = await T.ready(d, "monthly")
    job = await d.do(T.OWNER, i.id, Step("write"))
    after = d.get(i.id).content
    assert after.news == i.content.news and after.deep == i.content.deep
    pages = [p for p in i.content.field_pages if p.title.text]
    assert [p for p in after.field_pages if p.title.text] == pages
    name = parts.field_part(pages[0].label) if pages else parts.NEWS
    told = " ".join(job.notices)
    assert "쓰지 못한 묶음" in told and "앞의 글을 그대로" in told and name in told


class Without(FakePeriodicalWriter):
    """처음부터 그 칸을 쓰지 못한다."""

    def __init__(self, **blank):
        self.blank = blank

    async def write(self, request, *, spending):
        got = await super().write(request, spending=spending)
        return got.model_copy(update=no_news(got) if "news" in self.blank else self.blank)


@pytest.mark.parametrize(
    ("blank", "status"),
    [({"deep": DeepArticle()}, "failed"), ({"highlights": []}, "failed"), ({"news": []}, "done")],
)
async def test_a_first_month_needs_its_topic_and_glance(blank, status):
    """주간과 같은 함수로 거의 빈 글을 거절한다. 그 밖의 묶음이 비면 남기고 알린다."""
    d = T.desk(writer=Without(**blank))
    i = await gathered(d)
    await d.do(T.OWNER, i.id, Step("plan"))
    i = d.get(i.id)
    chosen = {"picks": i.plan.picks, "topic": i.plan.topics[0].id}
    d.choose_plan(T.OWNER, i.id, base_version=i.version, **chosen)
    job = await d.do(T.OWNER, i.id, Step("write"))
    assert job.status == status and (d.get(i.id).content is not None) == (status == "done")
    if status == "failed":
        assert "심층 주제나 이달의 핵심" in job.message and "저장된 글은 그대로" in job.message
    else:
        assert any("글이 없는 묶음" in t and ("분야" in t) for t in job.notices)


async def test_a_month_too_long_for_its_pages_says_what_came_down():
    d = T.desk()
    whole = await T.ready(d, "monthly")
    plain = [i.model_copy(update={"weight": 0}) for i in whole.items]
    whole = whole.model_copy(update={"items": plain})
    lines = [n for n, w in enumerate(whole.content.flow.weeks) if w.lines]
    row = whole.content.flow.weeks[lines[0]]
    row.lines = [row.lines[0].model_copy(update={"strong": n == 2}) for n in range(3)]
    name = f"flow.{row.start}"

    def printer(least):
        async def measure(issue):
            now = issue.content.flow.weeks[lines[0]].lines
            return Printed(b"", (Overflow(slot=name),) if len(now) > least else ())

        return measure

    done, told = await service.fitted(whole, printer(1))
    (left,) = done.content.flow.weeks[lines[0]].lines
    assert left.strong and done.picks == whole.picks
    assert any("한 달의 흐름 1주" in t and "2건" in t for t in told)
    # 덜어도 넘치면 온전한 글을 그대로 둔다 — 확정 전 점검이 칸을 알린다
    done, told = await service.fitted(whole, printer(0))
    assert done.content == whole.content and told == []


def test_a_swapped_name_in_a_monthly_drawing_is_told():
    made = month_content(4)
    bars = made.deep.diagrams[0]
    bars.sources = ["n1"]
    bars.bars[0].label, bars.bars[1].label = "가상 노선", "지어낸 구간"
    right = {"n1": "가상 노선은 48%, 지어낸 구간은 24%였다."}
    wrong = {"n1": "가상 노선은 24%, 지어낸 구간은 48%였다."}
    assert not any("도해" in t for t in _doubts(made, right))
    assert sum("도해" in t for t in _doubts(made, wrong)) == 2


async def test_room_left_after_cutting_is_filled_again():
    """사례 한 줄은 글 한 문장보다 크다 — 상자를 줄이고 남은 자리에 앞서 던 문장이 돌아온다."""

    async def measure(i):
        deep = i.content.deep
        a, b, c, d = (len(s.cases) for s in deep.stages)
        high = 45 * len(deep.body) + 70 * (max(a, b) + max(c, d))
        over = [Overflow(slot="page.4", by_px=high - 435)] if high > 435 else []
        return Printed(pdf=b"", overflows=tuple(over))

    done, told = await service.fitted(full.issue(), measure)
    assert [len(s.cases) for s in done.content.deep.stages] == [2, 2, 2, 2]
    assert len(done.content.deep.body) == 3 and "심층 주제 글 1문장" in " ".join(told)


# ── 모자란 묶음만 이어 쓰기 ───────────────────────────────
class Counting(FakePeriodicalWriter):
    """처음에는 뒤의 묶음을 쓰지 못한다. 무엇을 물었는지 센다."""

    def __init__(self, *missing):
        self.missing, self.asked = missing, []

    async def write(self, request, *, spending):
        self.asked.append(list(request.parts))
        spending.add(0.3)
        got = await super().write(request, spending=spending)
        every = parts.names_of(got) if got.kind == "monthly" else parts.PARTS
        have = [p for p in request.parts or every if p not in self.missing]
        self.missing = ()
        return parts.only(got, have) if got.kind == "monthly" else got


@T.plain  # 새 모양은 아래의 분야 묶음 시험이 본다
async def test_writing_on_fills_only_what_is_missing_and_counts_its_cost():
    writer = Counting(parts.NEWS, parts.IDEAS)
    d = T.desk(writer=writer)
    i = await gathered(d)
    await d.do(T.OWNER, i.id, Step("plan"))
    i = d.get(i.id)
    i = d.choose_plan(
        T.OWNER, i.id, base_version=i.version, picks=i.plan.picks, topic=i.plan.topics[0].id
    )
    await d.do(T.OWNER, i.id, Step("write"))
    first = d.get(i.id)
    assert parts.to_write(first.content, first.plan) == [parts.NEWS, parts.IDEAS]
    # 그사이 사람이 고친 글도 그대로 남는다
    mine = first.content.model_copy(deep=True)
    mine.flow.lead[0].text = "가상 노선의 이야기가 이어진 달이다."
    now = d.edit(T.OWNER, i.id, base_version=first.version, content=mine)
    job = await d.do(T.OWNER, i.id, Step("write", fill=True))
    assert job.status == "done", job.message
    after = d.get(i.id)
    assert writer.asked == [[], [parts.NEWS, parts.IDEAS]]
    assert after.content.news and after.content.proposals and after.content.hand_edited
    assert after.content.flow == now.content.flow and after.content.deep == now.content.deep
    assert after.text_cost_usd == pytest.approx(first.text_cost_usd + 0.3, abs=0.02)
    with pytest.raises(PeriodicalRejected) as no:
        d.start(T.OWNER, i.id, Step("write", fill=True))
    assert no.value.code == "nothing_left"


async def test_nothing_new_leaves_the_month_as_it_was():
    missing = FIRST_FIELD if T.new_shape() else parts.NEWS
    writer = Counting(missing)
    d = T.desk(writer=writer)
    i = await gathered(d)
    await d.do(T.OWNER, i.id, Step("plan"))
    i = d.get(i.id)
    d.choose_plan(
        T.OWNER, i.id, base_version=i.version, picks=i.plan.picks, topic=i.plan.topics[0].id
    )
    await d.do(T.OWNER, i.id, Step("write"))
    before, writer.missing = d.get(i.id), (missing,)
    job = await d.do(T.OWNER, i.id, Step("write", fill=True))
    assert job.status == "failed" and d.get(i.id).content == before.content


async def test_the_deep_pages_of_another_topic_stop_the_fixing_until_they_are_written():
    d = T.desk(writer=(writer := Counting()))
    i = await T.ready(d, "monthly")
    other = next(t for t in i.plan.topics if t.id != i.plan.topic)
    i = d.choose_plan(T.OWNER, i.id, base_version=i.version, picks=i.plan.picks, topic=other.id)
    assert ("other_topic", "deep.title") in {(p.code, p.slot) for p in flow.text_problems(i)}
    mine = i.content.model_copy(deep=True)
    mine.flow.lead[0].text = "가상 노선의 이야기가 이어진 달이다."
    i = d.edit(T.OWNER, i.id, base_version=i.version, content=mine)
    with pytest.raises(PeriodicalRejected) as no:
        d.start(T.OWNER, i.id, Step("write", fill=True))
    assert no.value.code == "hand_written"
    await d.do(T.OWNER, i.id, Step("write", fill=True, replace=True))
    after = d.get(i.id)
    assert writer.asked[-1] == [parts.STAGES, parts.FIGURES]
    assert after.content.deep.about == other.title
    # 다른 쪽에서 고친 글과 시사점은 남는다
    assert after.content.flow == i.content.flow and after.content.insights == i.content.insights
    assert implied(after.content) == implied(i.content)
    assert "other_topic" not in {p.code for p in flow.text_problems(after)}


# ── 재료로 쓴 주간호가 바뀌면 ─────────────────────────────
async def test_a_week_that_changed_after_it_was_gathered_is_told_until_it_is_settled():
    d = T.desk()
    week = await fixed_week(d)
    i = await gathered(d, "skip")
    assert d.changed_weeks(i) == {}
    week = d.reopen(T.OWNER, week.id, base_version=week.version)
    assert "다시 고치는 중" in d.changed_weeks(i)[week.id]
    assert any("바뀌었습니다" in t and "1판" in t for t in d.advice(i))
    i = d.keep_weeks(T.OWNER, i.id, base_version=i.version, issues=[week.id])
    assert d.changed_weeks(i) == {} and i.made_from[0].edition == 1
    with pytest.raises(PeriodicalRejected):
        d.keep_weeks(T.OWNER, i.id, base_version=i.version, issues=[week.id])
    # 그대로 두기로 한 뒤에 또 바뀌면 다시 알린다
    await d.fix(T.OWNER, week.id, base_version=week.version)
    assert "새 판(2판)" in d.changed_weeks(i)[week.id]
    await d.do(T.OWNER, i.id, Step("find"))
    i = d.get(i.id)
    assert d.changed_weeks(i) == {} and i.made_from[0].edition == 2


# ── 쪽에 맞추느라 내린 글 ─────────────────────────────────
@T.plain  # 시사점 목록은 종전 모양의 칸이다
async def test_what_came_down_is_kept_and_put_back_by_hand():
    d = T.desk()
    i = await T.ready(d, "monthly")
    whole = i.model_copy(update={"content": full.content(), "items": full.items(18)})

    async def measure(issue):
        over = len(issue.content.insights) > 1
        return Printed(b"", (Overflow(slot="page.7"),) if over else ())

    done, told = await service.fitted(whole, measure)
    assert done.lowered and "[고치기]" in told[0]
    base = {"content": done.content, "lowered": done.lowered, "items": whole.items}
    i = d._save(i, T.OWNER, **base, picks=[x.id for x in whole.items])
    piece = next(x for x in i.lowered if x.slot == "insights")
    after = d.put_back(T.OWNER, i.id, piece.id, base_version=i.version)
    assert len(after.content.insights) == len(i.content.insights) + 1
    assert piece.id not in {x.id for x in after.lowered}
    with pytest.raises(PeriodicalRejected):
        d.put_back(T.OWNER, i.id, piece.id, base_version=after.version)


# ── 시사점도 담당자가 확인한다 ────────────────────────────
@T.plain  # 새 모양의 시사점 확인은 test_periodical_implied 가 본다
async def test_the_findings_need_a_check_even_after_a_hand():
    d = T.desk()
    i = await T.ready(d, "monthly")
    i = d.confirm(T.OWNER, i.id, "insights", base_version=i.version, checked=False)
    waiting = [(p.code, p.slot) for p in flow.text_problems(i)]
    assert waiting == [("unchecked", "insights")]
    mine = i.content.model_copy(deep=True)
    mine.flow.lead[0].text = "가상 노선의 이야기가 이어진 달이다."
    i = d.edit(T.OWNER, i.id, base_version=i.version, content=mine)
    assert not i.content.insights_checked  # 다른 글을 고친 것은 확인이 아니다
    mine = i.content.model_copy(deep=True)
    mine.insights[0].text = "가상 노선의 차례를 살펴볼 만하다."
    i = d.edit(T.OWNER, i.id, base_version=i.version, content=mine)
    assert not i.content.insights_checked  # 저장은 확인이 아니다
    assert [(p.code, p.slot) for p in flow.text_problems(i)] == waiting
    said = " ".join(layout.sheet(i, d.settings).notes)
    assert "‘시사점’은 AI 제안입니다. 담당자 확인 전입니다." in said and "확인한 것" not in said
    i = d.confirm(T.OWNER, i.id, "insights", base_version=i.version, checked=True)
    assert flow.text_problems(i) == []
    assert "담당자가 확인한 것" in " ".join(layout.sheet(i, d.settings).notes)
    mine = i.content.model_copy(deep=True)
    mine.insights[0].text = "가상 노선의 차례를 다시 볼 만하다."
    i = d.edit(T.OWNER, i.id, base_version=i.version, content=mine)
    assert not i.content.insights_checked  # 고치면 풀린다


async def test_a_month_never_compared_says_so():
    d = T.desk()
    i = await T.ready(d, "monthly")
    assert flow.NOT_COMPARED in d.advice(i)
    assert flow.NOT_COMPARED not in d.advice(await T.ready(d, "weekly"))


class ForgetsLeads(FakePeriodicalWriter):
    """핵심 후보에서 앞의 소식 둘을 빠뜨리고, 심층 주제도 후보에 없는 소식으로 낸다."""

    async def plan(self, *args, **more):
        got = await super().plan(*args, **more)
        rows = got.highlights[-1:]
        return got.model_copy(update={"highlights": rows})


async def test_the_lead_of_a_fixed_week_is_in_the_month():
    d = T.desk(writer=ForgetsLeads())
    week = await fixed_week(d)
    lead = next(i for i in week.items if i.id in week.content.lead.title.sources)
    i = await gathered(d, "skip")
    (own,) = [x for x in i.items if x.weight == 2]
    assert own.url == lead.url
    await d.do(T.OWNER, i.id, Step("plan"))
    plan = d.get(i.id).plan
    first = next(h for h in plan.highlights if h.id == plan.picks[0])
    assert own.id in {x for h in plan.highlights if h.id in plan.picks for x in h.items}
    assert set(plan.topics[0].items) & set(first.items)  # 심층 주제도 핵심에 있다


async def test_the_pages_are_fitted_without_losing_a_lead():
    d = T.desk()
    whole = await T.ready(d, "monthly")
    at = next(n for n, w in enumerate(whole.content.flow.weeks) if w.lines)
    row = whole.content.flow.weeks[at]
    ids = [i.id for i in whole.items[:3]]
    one = row.lines[0]
    row.lines = [
        one.model_copy(update={"strong": n == 0, "text": Sentence(text=f"줄 {n}", sources=[x])})
        for n, x in enumerate(ids)
    ]
    items = [i.model_copy(update={"weight": 2 * (i.id == ids[2])}) for i in whole.items]

    async def measure(issue):
        now = issue.content.flow.weeks[at].lines
        return Printed(b"", (Overflow(slot=f"flow.{row.start}"),) if len(now) > 1 else ())

    done, _ = await service.fitted(whole.model_copy(update={"items": items}), measure)
    assert [x.text.sources for x in done.content.flow.weeks[at].lines] == [[ids[2]]]


async def test_a_lost_width_or_time_is_told_after_writing():
    content = MonthlyContent(
        news=[NewsRow(id="r1", lane="news", title=Sentence(text="시간 30분 단축", sources=["n1"]))]
    )
    told = _doubts(content, {"n1": "가상 구간의 시간이 80분에서 30분으로 줄었다."})
    assert len(told) == 1 and "달라진 폭이 아니라" in told[0] and "30분" in told[0]


async def test_every_week_looked_up_has_a_lead_before_the_plan_is_made():
    seen = {}

    class Watching(FakePeriodicalWriter):
        async def plan(self, period, items, **more):
            seen.update({i.id: i.weight for i in items})
            return await super().plan(period, items, **more)

    d = T.desk(writer=Watching())
    i = await gathered(d)
    await d.do(T.OWNER, i.id, Step("plan"))
    leads = {i for i, weight in seen.items() if weight == 2}
    assert len(leads) == len(i.weeks) > 1
    assert {x.id for x in d.get(i.id).items if x.weight == 2} == leads  # 저장된다


async def test_a_line_put_back_keeps_the_day_it_happened():
    d = T.desk()
    i = await T.ready(d, "monthly")
    page = i.content.model_copy(deep=True)
    week = next(w for w in page.flow.weeks if w.lines)
    line = week.lines[0].model_copy(update={"happened": True, "day": week.end})
    week.lines = week.lines[1:]
    down = Lowered(id="l1", slot=f"flow.{week.start.isoformat()}", line=line)
    i = d._save(i, T.OWNER, content=page, lowered=[down])
    after = d.put_back(T.OWNER, i.id, "l1", base_version=i.version)
    back = next(w for w in after.content.flow.weeks if w.start == week.start).lines[0]
    assert (back.day, back.happened) == (week.end, True)


FIRST_FIELD = parts.field_part("정책")


@pytest.mark.parametrize("shape", ["새 모양"], indirect=True)
async def test_writing_on_fills_only_the_missing_field_and_counts_its_cost():
    """분야마다 한 쪽인 호 — 빠진 분야만 묻고, 사람이 고친 글과 연구·시사점은 그대로다."""
    d = T.desk(writer=(writer := Counting(FIRST_FIELD)))
    first = await T.ready(d, "monthly")
    assert parts.to_write(first.content, first.plan, {"policy"}) == [FIRST_FIELD]
    mine = first.content.model_copy(deep=True)
    mine.flow.lead[0].text = "가상 노선의 이야기가 이어진 달이다."
    now = d.edit(T.OWNER, first.id, base_version=first.version, content=mine)
    job = await d.do(T.OWNER, first.id, Step("write", fill=True))
    assert job.status == "done", job.message
    after = d.get(first.id)
    assert writer.asked == [[], [FIRST_FIELD]] and after.content.hand_edited
    was, got = now.content, after.content
    assert (got.flow, got.deep, implied(got)) == (was.flow, was.deep, implied(was))
    assert [p for p in got.field_pages if p.field != "policy"] == [
        p for p in was.field_pages if p.field != "policy"
    ]
    assert next(p for p in got.field_pages if p.field == "policy").title.text
    assert after.text_cost_usd >= first.text_cost_usd + 0.3


class HalfIdeas(FakePeriodicalWriter):
    """처음에는 시사점만 쓴다."""

    missing = "proposals"

    async def write(self, request, *, spending):
        got = await super().write(request, spending=spending)
        return got.model_copy(update={self.missing: []})


@T.plain  # 과제 제안은 종전 모양에만 있다
async def test_missing_proposals_alone_can_be_written_on():
    d = T.desk(writer=(writer := HalfIdeas()))
    i = await T.ready(d, "monthly")
    assert i.content.insights and not i.content.proposals
    assert parts.to_write(i.content, i.plan) == [parts.IDEAS]
    mine = i.content.model_copy(deep=True)
    mine.insights[0].text = "가상 노선의 차례를 살펴볼 만하다."
    i = d.edit(T.OWNER, i.id, base_version=i.version, content=mine)
    writer.missing = "insights"  # 이번에는 모자란 쪽만
    await d.do(T.OWNER, i.id, Step("write", fill=True, replace=True))
    after = d.get(i.id).content
    assert after.proposals and after.insights == i.content.insights


# ── 끝나지 않은 달 ────────────────────────────────────────
async def test_a_month_made_on_its_last_day_says_until_when_it_is():
    now, today = ["2027-01-31T00:30:00+00:00"], [date(2027, 1, 31)]
    d = T.desk(clock=lambda: now[0], today=lambda: today[0])
    rows = d.periods("monthly")
    assert [p.start for p, _ in rows[:2]] == [date(2026, 12, 1), date(2027, 1, 1)]
    i = await T.ready(d, "monthly")
    said = "1월 31일 오전 기준"
    sheet = layout.sheet(i, d.settings)
    assert said in sheet.range_label and any(said in n for n in sheet.notes)
    now[0] = "2027-01-31T06:00:00+00:00"
    i = d.set_as_of(T.OWNER, i.id, base_version=i.version, on=True)
    assert "오후 기준" in layout.range_of(i)
    with pytest.raises(PeriodicalRejected):  # 아직 끝나지 않았다
        d.set_as_of(T.OWNER, i.id, base_version=i.version, on=False)
    i = await d.fix(T.OWNER, i.id, base_version=i.version)
    # 달이 끝난 뒤 다시 열어 자료를 찾으면 2판이 되고 표시가 지워진다
    now[0], today[0] = "2027-02-03T00:00:00+00:00", date(2027, 2, 3)
    i = d.reopen(T.OWNER, i.id, base_version=i.version)
    assert i.as_of
    assert (await d.do(T.OWNER, i.id, Step("find"))).status == "done"
    i = d.get(i.id)
    sheet = layout.sheet(i, d.settings)
    assert not i.as_of and "기준" not in sheet.range_label
    assert not any("기준으로 만들" in n for n in sheet.notes)


@pytest.mark.parametrize("today", [date(2027, 1, 30), date(2027, 1, 4)])
def test_a_month_is_not_made_before_its_last_day(today):
    d = T.desk(today=lambda: today)
    assert all(p.end < today for p, _ in d.periods("monthly"))
    with pytest.raises(PeriodicalRejected):
        d.open(T.OWNER, "monthly", DAY)


def test_an_ended_month_has_no_hour_on_it():
    d = T.desk()
    i, _ = d.open(T.OWNER, "monthly", DAY)
    assert not i.as_of
    i = d.set_as_of(T.OWNER, i.id, base_version=i.version, on=True)
    assert "2월 1일 오전 기준" in layout.range_of(i)
    assert not d.set_as_of(T.OWNER, i.id, base_version=i.version, on=False).as_of


async def test_a_day_a_person_wrote_stands_when_the_item_tells_it():
    d = T.desk()
    i = await T.ready(d, "monthly")
    body = i.content.model_copy(deep=True)
    n = next(n for n, w in enumerate(body.flow.weeks) if w.lines)
    line = body.flow.weeks[n].lines[0]
    line.day, line.happened = body.flow.weeks[n].end, True
    with pytest.raises(texts.TextRejected) as e:
        d.edit(T.OWNER, i.id, base_version=i.version, content=body)
    assert [p.code for p in e.value.problems] == ["event_day"]
    # 다른 주에 일어난 일은 그 주에 싣는다
    item = next(x for x in i.items if x.id == line.text.sources[0])
    day = date(2027, 1, 30)
    told = Fact(text="1월 30일", measure=Measure(value="1월 30일"))
    items = [x.model_copy(update={"facts": [*x.facts, told]}) if x.id == item.id else x
             for x in i.items]  # fmt: skip
    i = d.store.save(i.model_copy(update={"items": items}), base_version=i.version)
    line.day = day
    body.flow.weeks[n].lines.remove(line)
    wrong = body.model_copy(deep=True)
    wrong.flow.weeks[1].lines.insert(0, line)
    if n != 1:
        with pytest.raises(texts.TextRejected):
            d.edit(T.OWNER, i.id, base_version=i.version, content=wrong)
    body.flow.weeks[-1].lines = [line]
    i = d.edit(T.OWNER, i.id, base_version=i.version, content=body)
    kept = i.content.flow.weeks[-1].lines[0]
    assert (kept.day, kept.happened) == (day, True)
    assert not any(p.code == "week" for p in flow.fix_problems(i, d.settings))


class Refuses(FakePeriodicalSource):
    """늘 연결되지 않는다."""

    async def find(self, lane, period, fields):
        return SourceFind(asked=[self.id], failed=[SourceFailure(source=self.id, reason="timeout")])


async def test_the_hour_stays_until_the_last_week_is_really_gathered():
    now, today = ["2027-01-31T00:30:00+00:00"], [date(2027, 1, 31)]
    d = T.desk(clock=lambda: now[0], today=lambda: today[0])
    first = (await gathered(d)).as_of
    now[0], today[0] = "2027-02-03T00:00:00+00:00", date(2027, 2, 3)

    async def again(choices):
        i = d.get("monthly-202701")
        weeks = [w.model_copy(update={"choice": c}) for w, c in zip(i.weeks, choices, strict=True)]
        d.choose_weeks(T.OWNER, i.id, base_version=i.version, weeks=weeks)
        assert (await d.do(T.OWNER, i.id, Step("find"))).status == "done"
        return d.get(i.id)

    good = d.sources
    d.sources = {"fake": Refuses()}
    assert (await again(["find"] * 5)).as_of == first  # 모든 자료원이 답하지 않았다
    d.sources = good
    assert (await again(["skip"] * 5)).as_of == first  # 아무 주도 찾지 않았다
    assert (await again(["find"] * 4 + ["skip"])).as_of == first  # 말일이 든 주를 뺐다
    assert (await again(["skip"] * 4 + ["find"])).as_of == ""


async def test_a_fixed_weekly_of_the_last_week_ends_the_hour():
    now, today = ["2027-01-31T00:30:00+00:00"], [date(2027, 1, 31)]
    d = T.desk(clock=lambda: now[0], today=lambda: today[0])
    assert (await gathered(d, "skip")).as_of
    now[0], today[0] = "2027-02-03T00:00:00+00:00", date(2027, 2, 3)
    await fixed_week(d, date(2027, 1, 27))
    assert (await d.do(T.OWNER, "monthly-202701", Step("find"))).status == "done"
    assert d.get("monthly-202701").as_of == ""
