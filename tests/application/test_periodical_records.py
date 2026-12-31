"""비용 상한·알림과 'AI 가 마지막으로 쓴 글' — 만드는 흐름 안에서 (ADR 0153)."""

from __future__ import annotations

import asyncio

import pytest

from rra.application.services.periodical_desk import CoverChange, PeriodicalRejected, Step
from rra.domain.rules import periodical_items as found_items
from tests import periodicals as T
from tests.periodicals import OWNER, FakePeriodicalWriter, desk, ready, settings, shape  # noqa: F401

pytestmark = pytest.mark.usefixtures("shape")


def capped(most: float, line: float = 1.0):
    cfg = settings()
    schedule = cfg.schedule.model_copy(update={"max_cost_usd": most, "notice_cost_usd": line})
    return cfg.model_copy(update={"schedule": schedule})


async def test_every_call_leaves_a_payment_and_they_add_up():
    d = desk()
    i = await ready(d)
    await d.do(OWNER, i.id, Step("paint"))
    rows, _ = d.records.payments()
    got = d.cost(d.get(i.id))
    assert {"find", "write", "topics", "paint"} <= {r.kind for r in rows}
    assert got.usd == pytest.approx(sum(r.usd for r in rows)) and got.before == 0


async def test_the_cap_covers_pictures_and_text_together_in_every_shape():
    d = desk(settings=capped(0.07))  # 글 부탁 한 번이 0.01, 그림 한 장이 0.05
    i, _ = d.open(OWNER, "weekly", T.issue().period.start)
    for step in ("find", "write", "topics"):
        await d.do(OWNER, i.id, Step(step))
    assert d.cost(d.get(i.id)).usd < 0.07
    i = d.get(i.id)
    change = CoverChange(topic=i.cover.topics[0].id)
    i = d.set_cover(OWNER, i.id, base_version=i.version, change=change)
    await d.do(OWNER, i.id, Step("paint"))
    spent = d.cost(d.get(i.id)).usd
    assert 0.07 <= spent < 0.12  # 넘기 전에 부른 하나까지만
    for kind in ("find", "write", "topics", "paint"):
        with pytest.raises(PeriodicalRejected) as e:
            await d.do(OWNER, i.id, Step(kind))
        assert e.value.code == "cost_cap" and "상한" in str(e.value)
    assert d.cost(d.get(i.id)).usd == spent


async def test_pictures_stop_at_the_cap_between_two():
    d = desk()
    i = await ready(d)
    spent = d.cost(i).usd
    d.settings = capped(spent + 0.01)
    job = await d.do(OWNER, i.id, Step("paint"))
    assert job.status == "done" and len(d.get(i.id).cover.images) == 1
    assert any("상한" in n for n in job.notices)


async def test_money_spent_by_a_stopped_job_is_not_lost():
    class Slow(FakePeriodicalWriter):
        async def write(self, request, *, spending):
            spending.add(0.4)
            await asyncio.sleep(30)

    d = desk(writer=Slow())
    i, _ = d.open(OWNER, "weekly", T.issue().period.start)
    await d.do(OWNER, i.id, Step("find"))
    before = d.cost(d.get(i.id)).usd
    task = asyncio.ensure_future(d.do(OWNER, i.id, Step("write")))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert d.cost(d.get(i.id)).usd == pytest.approx(before + 0.4)
    assert d.records.trail(i.id).steps[-1].status == "interrupted"


async def test_the_notice_comes_after_the_line_and_stops_nothing():
    d = desk(settings=capped(10, line=0.01))
    i = await ready(d)
    assert "0.01달러를 넘었습니다" in d.cost_notice(i)
    assert (await d.do(OWNER, i.id, Step("topics"))).status == "done"
    assert desk().cost_notice(i) == ""


async def test_an_entry_past_the_cap_is_kept_without_asking():
    d = desk()
    i = await ready(d)
    d.settings = capped(d.cost(i).usd)
    entry = found_items.Entry(
        **{"title": "지어낸 기사", "url": "https://example.org/x", "outlet": "가상 신문"},
        **{"published": "2027-01-05", "lane": "news", "text": "지어낸 말이다."},
    )
    spent = d.cost(i).usd
    saved, _, notices = await d.enter(OWNER, i.id, entry, base_version=i.version)
    assert len(saved.items) == len(i.items) + 1 and d.cost(saved).usd == spent
    assert any("상한" in n for n in notices)


# ── AI 가 마지막으로 쓴 글 ────────────────────────────────
async def test_an_untouched_issue_has_no_hand_edits():
    d = desk()
    i = await ready(d)
    assert d.records.hand_edits(i) == []
    steps = d.records.trail(i.id).steps
    assert {"find", "write", "topics"} <= {s.kind for s in steps}
    assert all(s.status == "done" for s in steps)


async def test_what_a_person_changed_is_seen_even_after_ai_wrote_another_part():
    d = desk()
    i = await ready(d)
    content = i.content.model_copy(deep=True)
    was = content.lead.title.text
    content.lead.title.text = "담당자가 고친 가상의 제목"
    i = d.edit(OWNER, i.id, base_version=i.version, content=content)
    await d.do(OWNER, i.id, Step("topics"))  # AI 가 다른 일을 했다
    [edit] = d.records.hand_edits(d.get(i.id))
    assert (edit.slot, edit.how, edit.ai) == ("lead.title", "changed", (was,))
    assert edit.written == ("담당자가 고친 가상의 제목",)


async def test_removing_a_sentence_is_a_hand_edit_too():
    d = desk()
    i = await ready(d)
    content = i.content.model_copy(deep=True)
    assert content.lead.body
    content.lead.body = []
    i = d.edit(OWNER, i.id, base_version=i.version, content=content)
    assert [(e.slot, e.how) for e in d.records.hand_edits(i)] == [("lead.body", "removed")]


async def test_a_record_that_cannot_be_written_does_not_stop_the_work():
    from rra.application.ports.periodical_store import PeriodicalUnreadable
    from rra.application.services.periodical_records import PeriodicalRecords

    class Broken:
        def _no(self, *_):
            raise PeriodicalUnreadable("지어낸 까닭")

        pay = payments = trail = save_trail = _no

    d = desk(records=PeriodicalRecords(Broken(), lambda: T.NOW))
    i, _ = d.open(OWNER, "weekly", T.issue().period.start)
    assert (await d.do(OWNER, i.id, Step("find"))).status == "done"
    assert d.cost(d.get(i.id)).usd > 0  # 호의 누계로 센다
