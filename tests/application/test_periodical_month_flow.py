"""월간호의 흐름 — 주간호 모으기부터 다시 쓰기까지, 가짜로 (ADR 0147)."""

from datetime import date

import pytest

from rra.adapters.fake.periodicals import FakePeriodicalWriter
from rra.application.ports.periodical_print import Printed
from rra.application.services import periodical_fit as service
from rra.application.services.periodical_desk import Step, _doubts
from rra.domain.models.periodical import Overflow
from rra.domain.models.periodical_content import DeepArticle, Sentence
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_month_parts as parts
from tests import periodical_full_month as full
from tests import periodicals as T
from tests.periodical_sample import month as month_content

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
    assert len(i.items) > len(i.weeks) >= len(i.picks) > 0  # 주마다 많아야 하나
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
    assert "제1호" in said and "자료를 모으지 않은 주: 2주·3주·4주" in said
    words = d.settings.wording
    starts = [w.start for w in i.weeks]
    assert [sheet.empty_line(s) for s in starts] == [words.skipped_week] * 3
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


class Partly(FakePeriodicalWriter):
    """둘째부터는 분야별 소식과 심층 주제를 쓰지 못한다."""

    wrote = 0

    async def write(self, request, *, spending):
        got = await super().write(request, spending=spending)
        self.wrote += 1
        if got.kind != "monthly" or self.wrote == 1:
            return got
        request.tell("쓰지 못한 묶음이 있습니다.")
        deep = got.deep.model_copy(update={"title": Sentence(), "body": []})
        return got.model_copy(update={"news": [], "deep": deep})


async def test_writing_again_keeps_the_part_that_failed():
    d = T.desk(writer=Partly())
    i = await T.ready(d, "monthly")
    job = await d.do(T.OWNER, i.id, Step("write"))
    after = d.get(i.id).content
    assert after.news == i.content.news and after.deep == i.content.deep
    told = " ".join(job.notices)
    assert "쓰지 못한 묶음" in told and "앞의 글을 그대로" in told and parts.NEWS in told


class Without(FakePeriodicalWriter):
    """처음부터 그 칸을 쓰지 못한다."""

    def __init__(self, **blank):
        self.blank = blank

    async def write(self, request, *, spending):
        got = await super().write(request, spending=spending)
        return got.model_copy(update=self.blank)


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
        assert any("글이 없는 묶음" in t and parts.NEWS in t for t in job.notices)


async def test_a_month_too_long_for_its_pages_says_what_came_down():
    d = T.desk()
    whole = await T.ready(d, "monthly")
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
    assert any("한 달의 흐름 2027년 1월" in t and "2건" in t for t in told)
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
