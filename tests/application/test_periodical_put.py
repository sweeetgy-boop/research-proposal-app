"""준비한 호를 새 버전의 초안으로 넣기 (ADR 0151). 글·기관·번호는 모두 지어낸 것이다."""

from __future__ import annotations

from datetime import date

import pytest

from rra.adapters.fake.periodicals import FakePeriodicalPrinter
from rra.application.ports.periodical_store import PeriodicalConflict, PeriodicalReadOnly
from rra.application.services.periodical_desk import PeriodicalBusy, PeriodicalRejected
from rra.domain.models.periodical import FORMAT, Cover, Issue, Overflow
from rra.domain.models.periodical_content import (
    BigFigure,
    DayLine,
    DeepArticle,
    Highlight,
    Implication,
    Implications,
    ImpliedFact,
    MonthFlow,
    WeeklyContent,
    WeekRow,
)
from rra.domain.models.periodical_diagram import BeforeAfter, Measure, Side
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_put as putting
from rra.domain.rules.periodical_period import weeks_of
from rra.domain.rules.periodical_text import TextRejected
from tests.domain.test_periodical_research import entry, month, s, study
from tests.periodicals import OWNER, desk, issue, news, settings

ME = flow.COMMAND_OWNER


def on(**update):
    cfg = settings()
    pages = cfg.field_pages.model_copy(update={"enabled": True, "research": True} | update)
    return cfg.model_copy(update={"field_pages": pages})


def ready_file(text: str = "장비 7대를 분석했다.", **update) -> Issue:
    """준비한 파일 — 소식 하나, 연구 둘, 빈칸 없는 월간."""
    fact = ImpliedFact(label="국내", text=s("역은 4곳이다.", "n1"))
    row = Implication(id="i1", title="제목", facts=[fact, fact], reading="뜻하는 바를 적었다.")
    day = DayLine(day=date(2027, 1, 5), text=s("역은 4곳이다.", "n1"))
    base = issue("monthly")
    weeks = [WeekRow(start=w.start, end=w.end, lines=[day] if w.start <= day.day <= w.end else [])
             for w in weeks_of(base.period)]  # fmt: skip
    after = Side(label="다시", measure=Measure(value="4", unit="곳"))
    made = month(
        entry(5, text), entry(6), studies=[study(5), study(6)],
        highlights=[Highlight(id="m1", figure=BigFigure(item="n1", word="역"),
                              title=s("역 이야기", "n1"),
                              body=[s("역은 4곳이다.", "n1")])],
        flow=MonthFlow(lead=[s("역은 4곳이다.", "n1")], weeks=weeks),
        deep=DeepArticle(
            field="track", title=s("역을 보다", "n1"), body=[s("역은 4곳이다.", "n1")],
            diagrams=[BeforeAfter(title="견줌", condition="조사", sources=["n1"],
                                  before=after.model_copy(update={"label": "처음"}), after=after)],
        ),
        implications=Implications(lead="앞글", point="굵은 글", rows=[row]),
    )  # fmt: skip
    made.content.field_pages[0].body = [s("역은 4곳이다.", "n1")]
    return made.model_copy(update={"cover": Cover(title="지어낸 제목"), **update})


def stored(d, **update) -> Issue:
    """지금 저장된 옛 모양의 호 — 파일의 소식과 주소가 같은 것이 다른 번호로 있다."""
    items = [news(3, "문은 9개다."), news(1, "역은 4곳이다.", field="track", id="n8")]
    made, _ = d.store.create(issue("monthly", items=items, picks=["n3"], next_item=9, **update))
    return made


async def test_a_prepared_issue_becomes_the_next_draft():
    d = desk(settings=on())
    was = stored(d)
    done, changed = await d.put(ME, ready_file(), base_version=was.version)
    assert (done.version, done.status, done.layout) == (was.version + 1, "draft", "research6")
    assert done.updated_by == ME and done.created_by == was.created_by and done.number is None
    # 같은 주소의 소식은 저장된 번호를 쓰고, 파일에 없는 소식도 남는다
    assert [i.id for i in done.items] == ["n3", "n8"] and done.picks == ["n8"]
    page = next(p for p in done.content.field_pages if p.field == "track")
    assert page.title.sources == ["n8"]
    assert [e.item for e in page.research.entries] == [x.id for x in done.studies]
    ids = [i.id for i in (*done.items, *done.studies)]
    assert len(set(ids)) == 4 and done.next_item > max(int(i[1:]) for i in ids)
    assert changed.layout and changed.studies == 2 and changed.items == 0 and changed.added > 0
    assert d.store.draft(was.id, was.version) == was  # 앞의 초안
    assert d.get(was.id) == done


async def test_putting_the_same_file_twice_changes_nothing_more():
    d = desk(settings=on())
    was = stored(d)
    first, _ = await d.put(ME, ready_file(), base_version=was.version)
    again, changed = await d.put(ME, ready_file(), base_version=first.version)
    assert (changed.added, changed.removed, changed.items, changed.layout) == (0, 0, 0, False)
    assert again.content == first.content and again.studies == first.studies


async def test_a_trial_writes_nothing():
    d = desk(settings=on())
    was = stored(d)
    _, changed = await d.put(ME, ready_file(), base_version=was.version, dry_run=True)
    assert changed.added > 0 and d.get(was.id) == was
    with pytest.raises(Exception, match="없는"):
        d.store.draft(was.id, was.version)


@pytest.mark.parametrize("dry_run", [True, False])
async def test_what_does_not_match_the_source_is_not_saved(dry_run):
    d = desk(settings=on())
    was = stored(d)
    with pytest.raises(TextRejected) as e:
        await d.put(
            ME, ready_file("장비 8대를 분석했다."), base_version=was.version, dry_run=dry_run
        )
    assert "number" in {p.code for p in e.value.problems} and d.get(was.id) == was


async def test_the_numbers_already_stored_are_the_ones_compared():
    d = desk(settings=on())
    was = stored(d)
    file = ready_file()
    file.items[0] = news(1, "역은 5곳이다.", field="track")
    file.content.field_pages[0].title.text = "역은 5곳"
    with pytest.raises(TextRejected) as e:
        await d.put(ME, file, base_version=was.version)
    assert {p.code for p in e.value.problems} == {"number"}
    assert d.get(was.id) == was


async def test_what_does_not_fit_the_page_is_not_saved():
    class Full(FakePeriodicalPrinter):
        async def pdf(self, html):
            made = await super().pdf(html)
            return type(made)(
                pdf=made.pdf, overflows=[Overflow(slot="fields.track.main", by_px=30)]
            )

    d = desk(settings=on(), printer=Full())
    was = stored(d)
    with pytest.raises(TextRejected) as e:
        await d.put(ME, ready_file(), base_version=was.version)
    assert {p.code for p in e.value.problems} == {"overflow"}
    assert d.get(was.id) == was


async def test_marks_made_by_a_person_are_not_taken_from_the_file():
    d = desk(settings=on())
    was = stored(d)
    file = ready_file(status="fixed", number=77, edition=5, published=5, created_by="x")
    done, _ = await d.put(ME, file, base_version=was.version)
    assert (done.status, done.number, done.edition, done.published, done.created_by) == (
        "draft", None, was.edition, 0, was.created_by,
    )  # fmt: skip


async def test_refusals():
    d = desk(settings=on())
    was = stored(d)
    put = lambda **kw: d.put(ME, kw.pop("file", ready_file()), base_version=was.version, **kw)  # noqa: E731
    with pytest.raises(PeriodicalConflict):
        await d.put(ME, ready_file(), base_version=was.version + 1)
    held = d.store.claim(was.id)
    for dry_run in (True, False):
        with pytest.raises(PeriodicalBusy):
            await put(dry_run=dry_run)
    held.release()
    with pytest.raises(PeriodicalReadOnly):
        await put(file=ready_file(format=FORMAT + 1))
    with pytest.raises(PeriodicalRejected, match=putting.NO_CONTENT):
        await put(file=ready_file(content=None))
    with pytest.raises(PeriodicalRejected, match=putting.OTHER_ISSUE):
        await put(file=ready_file(period=issue().period))
    twice = ready_file()
    twice.items.append(twice.items[0].model_copy(update={"id": "n2"}))
    with pytest.raises(PeriodicalRejected, match=putting.SAME_ITEM):
        await put(file=twice)
    with pytest.raises(PeriodicalRejected, match=putting.UNKNOWN_ITEM):
        await put(file=ready_file(picks=["n99"]))
    assert d.get(was.id) == was
    off = desk(settings=on(research=False), store=d.store)
    with pytest.raises(PeriodicalRejected):
        await off.put(ME, ready_file(), base_version=was.version)
    d.store.save(was.model_copy(update={"status": "fixed"}), base_version=was.version)
    with pytest.raises(PeriodicalRejected, match=flow.FIXED[:8]):
        await d.put(ME, ready_file(), base_version=was.version + 1)


async def test_the_draft_put_in_waits_for_the_person():
    """넣은 것은 확정되지 않는다 — 표지와 확인은 담당자의 일로 남는다."""
    d = desk(settings=on())
    was = stored(d)
    done, _ = await d.put(ME, ready_file(), base_version=was.version)
    left = flow.fix_problems(done, d.settings)
    assert left and {p.code for p in left} <= putting.LEFT_TO_PERSON
    with pytest.raises(Exception):  # noqa: B017
        await d.fix(OWNER, done.id, base_version=done.version)
    assert d.get(done.id).status == "draft"


def test_only_a_month_takes_the_time_it_was_made():
    at = "2027-01-31T09:00:00+09:00"
    now = issue(items=[news(1)])
    file = issue(items=[news(1)], content=WeeklyContent(), as_of=at)
    assert putting.merged(now, file)[0].as_of == ""
    assert putting.merged(issue("monthly"), ready_file(as_of=at))[0].as_of == at
