"""글쓰기와 표지 포트의 약속 — 진짜와 가짜가 같은 시험을 지난다(진짜의 AI 는 대역)."""

import pytest

from rra.adapters.fake.periodicals import FakeCoverPainter, FakePeriodicalWriter
from rra.application.ports.periodical_cover import CoverPainterPort
from rra.application.ports.periodical_writer import (
    CostCapReached,
    PeriodicalWriterPort,
    Spending,
    WriteRequest,
)
from rra.domain.models.periodical import FoundItem
from rra.domain.rules.periodical_period import weeks_of
from tests.adapters.test_cover_painter import BRIEF, painter, picture
from tests.application.test_write_monthly import ALL as MONTH_PAGES
from tests.application.test_write_monthly import ITEMS as MONTH_ITEMS
from tests.application.test_write_monthly import PLAN
from tests.application.test_write_periodical import ITEMS, LEAD, PAGE
from tests.periodical_ai import CFG, MONTH, WEEK, ScriptedLLM, monthly_writer, writer

ROW = {"title": "밤의 점검", "reason": "이유.", "items": ["n1"]}
FOUND = [FoundItem(source="fake", lane="news", title="제목", text="첫 문장. 둘째.")] * 2


def summaries():
    return {"items": [{"id": f"s{n}", "summary": "첫 문장."} for n in (1, 2)]}


CALLS = {
    "summarize": ([summaries()], lambda w, s: w.summarize(FOUND, spending=s)),
    "write": ([PAGE, LEAD], lambda w, s: w.write(WriteRequest(WEEK, ITEMS), spending=s)),
    "plan": (
        [{"highlights": [ROW], "topics": [ROW]}],
        lambda w, s: w.plan(WEEK, ITEMS, highlights=5, topics=3, spending=s),
    ),
    "topics": (
        [{"topics": [ROW]}],
        lambda w, s: w.topics(WEEK, ITEMS, n=3, palettes=CFG.palettes, spending=s),
    ),
}


@pytest.mark.parametrize("name", CALLS)
@pytest.mark.parametrize("real", [True, False])
async def test_every_writer_pays_and_stops_at_the_cap(name, real):
    answers, call = CALLS[name]
    made = writer(ScriptedLLM(*answers)) if real else FakePeriodicalWriter()
    assert isinstance(made, PeriodicalWriterPort)
    spending = Spending()
    got = await call(made, spending)
    assert got and spending.spent_usd > 0
    if name == "summarize":
        assert len(got) == len(FOUND)
    if name == "write":
        assert got.kind == "weekly"
    with pytest.raises(CostCapReached):
        await call(made, Spending(limit_usd=1, spent_usd=1))


@pytest.mark.parametrize("real", [True, False])
async def test_every_writer_writes_a_month_from_the_chosen_plan(real):
    made = monthly_writer(ScriptedLLM(*MONTH_PAGES)) if real else FakePeriodicalWriter()
    ask, spending = WriteRequest(MONTH, MONTH_ITEMS, plan=PLAN), Spending()
    got = await made.write(ask, spending=spending)
    assert got.kind == "monthly" and got.deep.title.text and got.highlights
    assert [w.start for w in got.flow.weeks] == [w.start for w in weeks_of(MONTH)]
    assert spending.spent_usd > 0
    with pytest.raises(CostCapReached):
        await made.write(ask, spending=Spending(limit_usd=1, spent_usd=1))


@pytest.mark.parametrize("real", [True, False])
async def test_every_painter_gives_a_priced_jpeg(real):
    jpeg = picture(kind="JPEG")
    made = painter() if real else FakeCoverPainter(jpeg)
    assert isinstance(made, CoverPainterPort)
    got = await made.paint(BRIEF)
    assert got.data[:2] == b"\xff\xd8" and got.width < got.height and got.cost_usd is not None
