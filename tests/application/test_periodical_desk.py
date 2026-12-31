"""정기 보고서의 흐름 (ADR 0147) — 가짜 자료·AI·그림·인쇄. 글은 지어낸 것이다."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import date

import pytest

from rra.adapters.fake.periodicals import (
    FakeCoverPainter,
    FakeDownSource,
    FakePeriodicalPrinter,
    FakePeriodicalSource,
    FakePeriodicalWriter,
)
from rra.adapters.periodicals.file_store import FilePeriodicalStore
from rra.adapters.periodicals.memory_store import MemoryPeriodicalStore
from rra.application.ports.periodical_cover import CoverPainterPort, PainterFailed
from rra.application.ports.periodical_print import (
    PeriodicalHwpxPort,
    PeriodicalPagesPort,
    PeriodicalPrinterPort,
)
from rra.application.ports.periodical_source import PeriodicalSourcePort
from rra.application.ports.periodical_store import PeriodicalConflict, PeriodicalReadOnly
from rra.application.ports.periodical_writer import PeriodicalWriterPort, Spending, WriterFailed
from rra.application.services.periodical_desk import (
    CannotFix,
    CoverChange,
    PeriodicalBusy,
    PeriodicalRejected,
    Step,
)
from rra.domain.models.periodical import FORMAT, Overflow, PeriodicalJob, SourceFailure
from rra.domain.models.periodical_content import Sentence
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules.periodical_items import Entry
from rra.domain.rules.periodical_text import TextRejected
from tests.periodicals import JPEG, OWNER, desk, ready, settings, shape  # noqa: F401

pytestmark = pytest.mark.usefixtures("shape")
DAY = date(2027, 1, 5)
ENTRY = Entry(
    url="https://example.org/a",
    title="지어낸 신문의 기사",
    outlet="가상 신문",
    published="2027-01-06",
    lane="news",
    text="가상 노선의 점검이 최대 90분 걸린다. 비밀스러운 뒷이야기도 있다.",
)


def test_the_fakes_keep_the_ports():
    d = desk()
    for made, port in (
        (d._writer, PeriodicalWriterPort),
        (d._painter, CoverPainterPort),
        (d._pages, PeriodicalPagesPort),
        (d._printer, PeriodicalPrinterPort),
        (d._hwpx, PeriodicalHwpxPort),
        *((s, PeriodicalSourcePort) for s in d.sources.values()),
    ):
        assert isinstance(made, port)


async def found(d):
    i, _ = d.open(OWNER, "weekly", DAY)
    await d.do(OWNER, i.id, Step("find"))
    return d.get(i.id)


def refused(act) -> str:
    with pytest.raises(PeriodicalRejected) as told:
        act()
    return told.value.code


async def test_a_week_from_finding_to_publishing():
    d = desk()
    i = await ready(d)
    assert (await d.check(i.id)).problems == []
    done = await d.fix(OWNER, i.id, base_version=i.version)
    assert (done.status, done.number, done.published) == ("fixed", 1, 1)
    assert await d.pdf(done) == d.store.pdf(i.id, 1)
    assert any(f.source == "fake_down" for lane in done.lanes for f in lane.failed)
    again = d.reopen(OWNER, i.id, base_version=done.version)
    assert (again.status, again.edition) == ("draft", 2)
    assert d.published(i.id) == done
    second = await d.fix(OWNER, i.id, base_version=again.version)
    assert (second.number, second.published) == (1, 2)


async def test_a_month_gathers_its_fixed_weeks():
    d = desk()
    week = await ready(d)
    await d.fix(OWNER, week.id, base_version=week.version)
    month = await ready(d, "monthly")
    done = await d.fix(OWNER, month.id, base_version=month.version)
    assert (done.id, done.number) == ("monthly-202701", 1)
    assert [m.issue for m in done.made_from] == [week.id]
    assert [w.issue for w in done.content.flow.weeks] == ["", "제1호", "", "", ""]


def test_a_month_waits_until_missing_weeks_are_decided():
    d = desk()
    month, _ = d.open(OWNER, "monthly", DAY)
    assert refused(lambda: d.start(OWNER, month.id, Step("find"))) == "weeks"


def test_only_ended_periods_and_switched_on_kinds():
    assert refused(lambda: desk().open(OWNER, "weekly", date(2027, 2, 1))) == "period"
    cfg = settings()
    cfg = cfg.model_copy(update={"monthly": cfg.monthly.model_copy(update={"enabled": False})})
    assert refused(lambda: desk(settings=cfg).open(OWNER, "monthly", DAY)) == "monthly_off"


async def test_steps_out_of_turn_are_refused():
    d = desk()
    i, _ = d.open(OWNER, "weekly", DAY)
    for kind, code in (("write", "no_picks"), ("paint", "no_picks"), ("plan", "kind")):
        assert refused(lambda k=kind: d.start(OWNER, i.id, Step(k))) == code
    await found(d)
    assert refused(lambda: d.start(OWNER, i.id, Step("paint"))) == "no_topic"


async def test_nothing_found_is_said_not_made_up():
    i = await found(desk(sources={"fake_down": FakeDownSource()}))
    assert i.items == [] and i.picks == []
    assert all(lane.failed for lane in i.lanes if lane.asked)


async def test_what_came_before_a_source_timed_out_is_kept():
    class Late(FakePeriodicalSource):
        async def find(self, lane, period, fields):
            got = await super().find(lane, period, fields)
            late = SourceFailure(source=self.id, reason="timeout")
            return got.model_copy(update={"failed": [late]})

    i = await found(desk(sources={"fake": Late()}))
    assert i.items and all(lane.failed for lane in i.lanes if lane.asked)


async def test_hand_written_text_is_not_written_over():
    d = desk()
    i = await ready(d)
    content = i.content.model_copy(deep=True)
    first = content.highlights[0]
    first.body = [Sentence(text="직접 고친 글이다.", sources=first.title.sources)]
    i = d.edit(OWNER, i.id, base_version=i.version, content=content)
    assert refused(lambda: d.start(OWNER, i.id, Step("write"))) == "hand_written"
    assert (await d.do(OWNER, i.id, Step("write", replace=True))).status == "done"


async def test_a_number_that_is_not_in_the_source_is_not_saved():
    d = desk()
    i = await ready(d)
    content = i.content.model_copy(deep=True)
    first = content.highlights[0]
    first.body = [Sentence(text="98765건이 늘었다.", sources=first.title.sources)]
    with pytest.raises(TextRejected):
        d.edit(OWNER, i.id, base_version=i.version, content=content)
    change = CoverChange(title="98765건")
    with pytest.raises(TextRejected):
        d.set_cover(OWNER, i.id, base_version=i.version, change=change)
    assert d.get(i.id) == i


@pytest.mark.parametrize("bad", [{1}, {2}, {1, 2}], ids=["앞", "호수를 찍은 뒤", "둘 다"])
async def test_overflow_is_seen_before_and_after_the_number_is_printed(bad):
    class Nth(FakePeriodicalPrinter):
        asked = 0

        async def pdf(self, html):
            Nth.asked += 1
            got = await super().pdf(html)
            over = (Overflow(slot="lead.body", by_px=12),) if Nth.asked in bad else ()
            return replace(got, overflows=over)

    d = desk(printer=Nth())
    i = await ready(d)
    Nth.asked = 0
    with pytest.raises(CannotFix) as told:
        await d.fix(OWNER, i.id, base_version=i.version)
    assert [p.code for p in told.value.problems] == ["overflow"]
    assert Nth.asked == min(bad) and d.get(i.id) == i


async def test_overflowing_text_blocks_publishing():
    class Overflowing(FakePeriodicalPrinter):
        async def pdf(self, html):
            got = await super().pdf(html)
            return replace(got, overflows=(Overflow(slot="lead.body", by_px=12),))

    d = desk(printer=Overflowing())
    i = await ready(d)
    with pytest.raises(CannotFix) as told:
        await d.fix(OWNER, i.id, base_version=i.version)
    assert [p.code for p in told.value.problems] == ["overflow"]
    now = d.get(i.id)
    assert (now.status, now.number, now.version) == ("draft", None, i.version)
    assert d.store.claim(i.id)  # 붙잡은 것을 놓았다


async def test_a_name_in_a_text_or_a_title_blocks_publishing():
    d = desk()
    i = await ready(d)
    named = i.content.model_copy(deep=True)
    named.highlights[0].body[0].text = "홍길동 연구원이 만들었다."
    d.store.save(i.model_copy(update={"content": named}), base_version=i.version)
    now = d.get(i.id)
    with pytest.raises(CannotFix) as told:
        await d.fix(OWNER, i.id, base_version=now.version)
    assert "name" in {p.code for p in told.value.problems}

    d = desk()
    i = await ready(d)
    entry = replace(ENTRY, title="홍길동 가상공사 사장, 새 노선 발표")
    i, item, notices = await d.enter(OWNER, i.id, entry, base_version=i.version)
    assert any("사람 이름" in n for n in notices)
    with pytest.raises(CannotFix) as told:
        await d.fix(OWNER, i.id, base_version=i.version)
    assert [p.code for p in told.value.problems] == ["item_title"]
    title = "가상공사, 새 노선 발표"
    i = d.retitle(OWNER, i.id, item.id, title, base_version=i.version)
    assert (await d.fix(OWNER, i.id, base_version=i.version)).number == 1


@pytest.mark.parametrize("fix", [False, True])
async def test_an_issue_of_a_newer_app_is_shown_and_nothing_is_written(tmp_path, fix):
    """되돌린 뒤 — 진행 기록과 호수 장부까지, 거절하기 전에 쓰는 파일이 없어야 한다."""
    d = desk(store=FilePeriodicalStore(tmp_path / "p"))
    i = await ready(d)
    if fix:
        i = await d.fix(OWNER, i.id, base_version=i.version)
    folder = tmp_path / "p" / i.id
    stuck = d.store.job(i.id).model_copy(update={"status": "running"})
    d.store.save_job(i.id, stuck)
    data = json.loads((folder / "issue.json").read_text()) | {"format": FORMAT + 1}
    (folder / "issue.json").write_text(json.dumps(data))

    def files():
        return {f: f.read_bytes() for f in (tmp_path / "p").rglob("*") if f.suffix != ".lock"
                and f.is_file()}  # fmt: skip

    before = files()
    assert d.get(i.id).content and d.progress(i.id).status == "interrupted"
    for step in ("find", "write", "topics", "pictures"):
        with pytest.raises(PeriodicalReadOnly):
            d.start(OWNER, i.id, Step(step, replace=True))
    with pytest.raises(PeriodicalReadOnly):
        await d.fix(OWNER, i.id, base_version=i.version)
    with pytest.raises(PeriodicalReadOnly):
        d.reopen(OWNER, i.id, base_version=i.version)
    with pytest.raises(PeriodicalReadOnly):
        d.set_cover(OWNER, i.id, base_version=i.version, change=CoverChange(title="새 제목"))
    with pytest.raises(PeriodicalReadOnly):
        d.store.reserve_number(i.id, "weekly")
    with pytest.raises(PeriodicalReadOnly):
        d.store.put_image(i.id, JPEG)
    assert files() == before


# ── 표지 ─────────────────────────────────────────────────
async def with_topic(d):
    i = await found(d)
    await d.do(OWNER, i.id, Step("topics"))
    i = d.get(i.id)
    change = CoverChange(topic=i.cover.topics[0].id)
    return d.set_cover(OWNER, i.id, base_version=i.version, change=change)


async def test_the_first_topic_fills_the_title_until_a_person_chooses():
    d = desk()
    i = await found(d)
    await d.do(OWNER, i.id, Step("topics"))
    i = d.get(i.id)
    first = i.cover.topics[0]
    assert (i.cover.title, i.cover.subtitle) == (first.title, first.subtitle) and not i.cover.topic
    codes = {p.code for p in flow.fix_problems(i, d.settings)}
    assert "cover_suggested" in codes and "no_cover_title" not in codes
    done = d.set_cover(OWNER, i.id, base_version=i.version, change=CoverChange(topic=first.id))
    assert "cover_suggested" not in {p.code for p in flow.fix_problems(done, d.settings)}
    # 사람이 쓴 제목은 주제를 다시 찾아도 그대로다
    done = d.set_cover(
        OWNER, i.id, base_version=done.version, change=CoverChange(topic="", title="가상 점검")
    )
    await d.do(OWNER, i.id, Step("topics"))
    assert d.get(i.id).cover.title == "가상 점검"


async def test_two_pictures_at_a_time_and_six_at_most():
    d = desk()
    i = await with_topic(d)
    for n in (2, 4, 6):
        assert (await d.do(OWNER, i.id, Step("paint"))).status == "done"
        assert d.get(i.id).cover.drawn == n
    assert refused(lambda: d.start(OWNER, i.id, Step("paint"))) == "no_pictures"
    images = d.get(i.id).cover.images
    assert len({x.sha for x in images}) == 6
    assert sum(x.cost_usd for x in images) == pytest.approx(0.3)


async def test_a_failed_picture_is_not_counted_and_the_default_remains():
    class Once(FakeCoverPainter):
        async def paint(self, brief):
            if brief.variant > 1:
                raise PainterFailed("그림을 받지 못했습니다.")
            return await super().paint(brief)

    d = desk(painter=Once(JPEG))
    i = await with_topic(d)
    job = await d.do(OWNER, i.id, Step("paint"))
    assert job.status == "done" and job.notices == ["그림을 받지 못했습니다."]
    assert d.get(i.id).cover.drawn == 1
    assert (await d.do(OWNER, i.id, Step("paint"))).status == "failed"
    i = d.get(i.id)
    i = d.set_cover(OWNER, i.id, base_version=i.version, change=CoverChange(image="default"))
    assert d.cover_image(i) == JPEG


async def test_without_a_painter_the_default_cover_is_used():
    d = desk(painter=None)
    i = await with_topic(d)
    assert refused(lambda: d.start(OWNER, i.id, Step("paint"))) == "no_painter"


# ── 뒤에서 도는 일 ────────────────────────────────────────
class Slow(FakePeriodicalWriter):
    def __init__(self):
        super().__init__()
        self.asked = asyncio.Event()

    async def summarize(self, items, *, spending, fields=()):
        self.asked.set()
        await asyncio.Event().wait()


async def settled():
    for _ in range(50):
        await asyncio.sleep(0)


async def test_while_a_job_runs_nobody_else_writes_and_stop_works():
    writer = Slow()
    d = desk(writer=writer)
    i, _ = d.open(OWNER, "weekly", DAY)
    d.start(OWNER, i.id, Step("find"))
    await asyncio.wait_for(writer.asked.wait(), 10)
    with pytest.raises(PeriodicalBusy):
        d.start(OWNER, i.id, Step("find"))
    with pytest.raises(PeriodicalBusy):
        d.pick(OWNER, i.id, base_version=d.get(i.id).version, picks=[], lead="")
    assert d.stop(i.id).status == "stopping"
    await settled()
    assert d.progress(i.id).status == "stopped" and d.store.claim(i.id)


async def test_stopping_before_it_begins_frees_the_issue():
    d = desk(writer=Slow())
    i, _ = d.open(OWNER, "weekly", DAY)
    d.start(OWNER, i.id, Step("find"))
    d.stop(i.id)
    await settled()
    assert d.progress(i.id).status == "stopped" and d.store.claim(i.id)


async def test_a_job_cut_off_by_a_restart_is_told():
    d = desk()
    i, _ = d.open(OWNER, "weekly", DAY)
    d.store.save_job(i.id, PeriodicalJob(id="j", kind="find", status="running"))
    job = d.progress(i.id)
    assert job.status == "interrupted" and "다시" in job.message
    assert (await d.do(OWNER, i.id, Step("find"))).status == "done"


async def test_the_cost_limit_stops_the_run():
    d = desk()
    i = await found(d)
    job = await d.do(OWNER, i.id, Step("write"), spending=Spending(limit_usd=1, spent_usd=1))
    assert job.status == "failed" and "상한" in job.message
    assert d.get(i.id).content is None


async def test_what_was_spent_on_a_failure_remains():
    class Failing(FakePeriodicalWriter):
        async def write(self, request, *, spending):
            spending.add(0.25)
            spending.add(None)
            raise WriterFailed("답을 받지 못했습니다.")

    d = desk(writer=Failing())
    before = await found(d)
    job = await d.do(OWNER, before.id, Step("write"))
    now = d.get(before.id)
    assert (job.status, job.cost_usd) == ("failed", 0.25)
    assert now.text_cost_usd - before.text_cost_usd == pytest.approx(0.25)
    assert now.unpriced_calls == before.unpriced_calls + 1


async def test_a_crash_says_nothing_of_its_text(caplog):
    class Broken(FakePeriodicalWriter):
        async def write(self, request, *, spending):
            raise RuntimeError("비밀스러운 본문")

    d = desk(writer=Broken())
    i = await found(d)
    job = await d.do(OWNER, i.id, Step("write"))
    assert job.status == "failed"
    assert "비밀" not in job.model_dump_json() + caplog.text and "RuntimeError" in caplog.text


@pytest.mark.parametrize(
    "text", ["Traceback: /Users/x", "비밀스러운 본문의 조각", "HTTP 500 응답입니다."]
)
async def test_the_words_of_an_adapter_error_are_not_shown(text):
    class Failing(FakePeriodicalWriter):
        async def write(self, request, *, spending):
            raise WriterFailed(text)

    d = desk(writer=Failing())
    i = await found(d)
    job = await d.do(OWNER, i.id, Step("write"))
    assert job.status == "failed" and text not in job.model_dump_json()
    d._writer = FakePeriodicalWriter()


async def test_closing_goes_on_when_one_source_fails():
    closed = []

    class Closing(FakePeriodicalSource):
        async def aclose(self):
            closed.append(self)
            raise RuntimeError("닫지 못함")

    await desk(sources={"a": Closing(), "b": Closing()}).aclose()
    assert len(closed) == 2


async def test_only_the_too_long_summary_is_blanked():
    class Long(FakePeriodicalWriter):
        async def summarize(self, items, *, spending, fields=()):
            got = await super().summarize(items, spending=spending, fields=fields)
            return [replace(got[0], summary="짧은 문장이다. " * 200), *got[1:]]

    i = await found(desk(writer=Long()))
    assert {bool(x.summary) for x in i.items} == {True, False}


async def test_the_place_of_what_was_left_out_is_told():
    class Inventing(FakePeriodicalWriter):
        async def write(self, request, *, spending):
            got = (await super().write(request, spending=spending)).model_copy(deep=True)
            got.lead.title.text = "지어낸 987곳을 고쳤다"
            return got

    d = desk(writer=Inventing())
    i = await found(d)
    job = await d.do(OWNER, i.id, Step("write"))
    assert "출처로 확인되지 않은 글을 뺐습니다: 핵심 기사 제목 1곳" in job.notices


async def test_news_that_may_be_the_same_is_told_when_found():
    class Twice(FakePeriodicalSource):
        async def find(self, lane, period, fields):
            got = await super().find(lane, period, fields)
            if not (lane == "news" and got.items):
                return got
            one = got.items[0]
            twin = {
                "title": f"[함께 낸 자료] {one.title}",
                "outlet": "다른 곳",
                "url": f"{one.url}/2",
            }
            return got.model_copy(update={"items": [one, one.model_copy(update=twin)]})

    d = desk(sources={"fake": Twice()})
    i, _ = d.open(OWNER, "weekly", date(2027, 1, 5))
    job = await d.do(OWNER, i.id, Step("find"))
    assert any("같은 소식일 수 있습니다" in n and "다른 곳" in n for n in job.notices)


# ── 직접 넣기 ────────────────────────────────────────────
async def test_an_entered_article_is_summarized_but_not_kept():
    store = MemoryPeriodicalStore()
    d = desk(store=store)
    i, _ = d.open(OWNER, "weekly", DAY)
    done, item, _ = await d.enter(OWNER, i.id, ENTRY, base_version=i.version)
    assert [f.text for f in item.facts] == ["90분"] and done.picks == [item.id]
    assert ENTRY.text not in store.get(i.id).model_dump_json()
    gone = d.remove_entry(OWNER, i.id, item.id, base_version=done.version)
    assert gone.items == [] and gone.picks == []


async def test_nobody_else_saves_while_an_entry_is_read():
    class Meanwhile(FakePeriodicalWriter):
        async def summarize(self, items, *, spending, fields=()):
            now = d.get(i.id)
            with pytest.raises(PeriodicalBusy):
                d.pick(OWNER, i.id, base_version=now.version, picks=[], lead="")
            return await super().summarize(items, spending=spending, fields=fields)

    d = desk()
    i = await found(d)
    d._writer = Meanwhile()
    done, item, _ = await d.enter(OWNER, i.id, ENTRY, base_version=i.version)
    assert set(done.picks) == {*i.picks, item.id}
    with pytest.raises(PeriodicalConflict):
        await d.enter(OWNER, i.id, ENTRY, base_version=i.version)


async def test_the_weekly_cover_title_has_its_own_limit():
    """주간 표지는 글자가 커서 한글 7자까지 한 줄에 든다."""
    d = desk()
    i = await ready(d)

    def title(text):
        return d.set_cover(OWNER, i.id, base_version=i.version, change=CoverChange(title=text))

    assert refused(lambda: title("가" * 8)) == "too_long"
    assert title("가" * 7).cover.title == "가" * 7
    assert d.settings.cover_title_chars("monthly") == 10


# ── 그림의 장수·비용·장면 ─────────────────────────────────
async def test_a_failure_in_between_does_not_make_a_seventh_picture():
    class Third(FakeCoverPainter):
        asked = 0

        async def paint(self, brief):
            Third.asked += 1
            if Third.asked == 3:
                raise PainterFailed("그림을 받지 못했습니다.", 0.05)
            return await super().paint(brief)

    d = desk(painter=Third(JPEG))
    i = await with_topic(d)
    for drawn in (2, 3, 5, 6):
        await d.do(OWNER, i.id, Step("paint"))
        assert d.get(i.id).cover.drawn == drawn
    assert refused(lambda: d.start(OWNER, i.id, Step("paint"))) == "no_pictures"
    now = d.get(i.id)
    assert Third.asked == 7 and now.cover.lost_usd == 0.05
    assert flow.cost(now) == (pytest.approx(0.35), 0)


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
async def test_only_scenes_that_may_be_drawn_reach_the_painter(kind):
    class Keeps(FakeCoverPainter):
        briefs = []

        async def paint(self, brief):
            Keeps.briefs.append(brief)
            return await super().paint(brief)

    d = desk(painter=Keeps(JPEG))
    whole = await ready(d, kind)
    for scenes in (["a worker at a pier", "a model of one pier"], ["a crash", "사람 얼굴"], []):
        i = d.get(whole.id)
        topics = [t.model_copy(update={"scenes": scenes}) for t in i.cover.topics]
        cover = i.cover.model_copy(update={"topics": topics, "drawn": 0})
        d._save(i, OWNER, cover=cover)
        assert (await d.do(OWNER, i.id, Step("paint"))).status == "done"
    good, banned, plain = Keeps.briefs[0], Keeps.briefs[2], Keeps.briefs[4]
    assert good.scene == "a model of one pier" and good.summaries
    assert banned.scene == "" and banned.title and not banned.summaries and not banned.reason
    assert plain.scene == "" and plain.summaries


async def test_a_scene_with_a_company_name_never_reaches_the_painter():
    d = desk()
    i = await with_topic(d)
    name = d.settings.cover.banned_names[0]
    topic = i.cover.topics[0].model_copy(
        update={"scenes": [f"a model of a {name} train", "a model of one pier"]}
    )
    assert d._brief(i, topic).scene == "a model of one pier"


# ── 거의 빈 글 ───────────────────────────────────────────
@pytest.mark.parametrize("gone", ["lead", "highlights"])
async def test_a_nearly_empty_page_does_not_replace_the_old_one(gone):
    class Thin(FakePeriodicalWriter):
        thin = False

        async def write(self, request, *, spending):
            got = await super().write(request, spending=spending)
            if not Thin.thin:
                return got
            blank = {"lead": type(got.lead)(), "highlights": []}
            return got.model_copy(update={gone: blank[gone]})

    d = desk(writer=Thin())
    i = await found(d)
    assert (await d.do(OWNER, i.id, Step("write"))).status == "done"
    before = d.get(i.id).content
    Thin.thin = True
    job = await d.do(OWNER, i.id, Step("write", replace=True))
    assert job.status == "failed" and "글을 받지 못했습니다" in job.message
    assert "저장된 글은 그대로" in job.message
    assert d.get(i.id).content == before


async def test_more_lines_than_the_page_holds_are_told_and_kept():
    d = desk()
    i = await ready(d)
    lines = i.content.highlights
    most = d.settings.weekly.highlights
    extra = [lines[0].model_copy(update={"id": f"x{n}"}) for n in range(most + 1)]
    more = i.model_copy(update={"content": i.content.model_copy(update={"highlights": extra})})
    assert any(f"{most + 1}가지입니다" in t for t in flow.advice(more, d.settings))
    assert not any("가지입니다" in t for t in flow.advice(i, d.settings))


async def test_a_day_the_source_only_announced_is_told_when_written():
    d = desk()
    i = await found(d)

    async def read(item):
        return f"{item.summary} 가상부는 7일 새 기준을 고시한다고 밝혔다."

    d._read = read
    job = await d.do(OWNER, i.id, Step("write"))
    assert job.status == "done" and any("7일 새 기준을 고시한다" in t for t in job.notices)
