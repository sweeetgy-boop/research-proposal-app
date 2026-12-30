"""PeriodicalSourcePort 계약 (ADR 0147) — 진짜 어댑터 여덟과 시험 대역이 같은 시험을 지난다.

- 물은 갈래의 것만, `source` 는 자기 id, 날짜는 원문과 정밀도가 함께 온다
- 0건 = `asked` 에만 있음, 묻지 못함 = `failed` 에 까닭 — 둘이 섞이지 않는다
- 자기 갈래가 아니면 묻지 않는다. 예외를 내지 않는다
"""

from __future__ import annotations

import httpx
import pytest

from rra.adapters.fake.periodicals import FakeDownSource
from rra.adapters.fake.periodicals import FakePeriodicalSource as FakeAppSource
from rra.application.ports.periodical_source import PeriodicalSourcePort
from rra.domain.models.periodical import FoundItem, NewsItem, SourceDate
from tests.fakes_periodical_source import FakePeriodicalSource
from tests.periodical_sites import ROWS, WEEK, Site, make

NAMES = [*ROWS, "fake"]


def build(name: str, **how):
    if name != "fake":
        return make(name, Site(**how))
    item = FoundItem(
        source="fake",
        lane="news",
        title="지어낸 소식",
        published=SourceDate(raw="2026-12-22", value="2026-12-22", precision="day"),
        url="https://example.org/1",
        text="지어낸 글이다.",
    )
    return FakePeriodicalSource(
        "fake",
        ["news"],
        [] if how.get("empty") else [item],
        fail="connection" if how.get("error") else None,
    )


def saved(item: FoundItem) -> NewsItem:
    keep = item.model_dump(include={"source", "lane", "title", "published", "url"})
    return NewsItem(id="n1", **keep)


@pytest.mark.parametrize("name", NAMES)
async def test_found_items(name):
    source = build(name)
    assert isinstance(source, PeriodicalSourcePort)
    lane = source.lanes[-1]
    got = await source.find(lane, WEEK, ())
    assert got.asked == [name] and got.failed == [] and got.items
    for item in got.items:
        assert (item.source, item.lane) == (name, lane)
        assert item.published.raw and item.url.startswith("https://")
        assert (item.published.value is None) == (item.published.precision is None)
    assert any(i.text for i in got.items)


@pytest.mark.parametrize("name", NAMES)
async def test_nothing_found_is_not_a_failure(name):
    source = build(name, empty=True)
    got = await source.find(source.lanes[0], WEEK, ())
    assert (got.items, got.failed, got.asked) == ([], [], [name])


@pytest.mark.parametrize("name", NAMES)
async def test_no_connection_is_not_nothing(name):
    source = build(name, error=httpx.ConnectError("down"))
    got = await source.find(source.lanes[0], WEEK, ())
    assert got.items == [] and got.asked == [name]
    assert [(f.source, f.reason) for f in got.failed] == [(name, "connection")]


@pytest.mark.parametrize("name", NAMES)
async def test_other_lane_is_not_asked(name):
    got = await build(name, error=httpx.ConnectError("down")).find("elsewhere", WEEK, ())
    assert (got.asked, got.failed, got.items) == ([], [], [])


@pytest.mark.parametrize("name", NAMES)
async def test_reading_again(name):
    source = build(name)
    got = await source.find(source.lanes[0], WEEK, ())
    item = saved(next(i for i in got.items if i.text))
    assert await source.read(item)
    assert await source.read(item.model_copy(update={"source": "someone_else"})) == ""
    assert await build(name, error=httpx.ConnectError("down")).read(item) == ""


async def test_app_fakes_keep_the_contract():
    """가짜 모드의 자료원 — 하나는 늘 찾고, 하나는 늘 연결되지 않는다."""
    works, down = FakeAppSource(), FakeDownSource()
    got = await works.find("news", WEEK, ())
    assert isinstance(works, PeriodicalSourcePort) and got.asked == [works.id] and not got.failed
    assert got.items and {(i.source, i.lane) for i in got.items} == {(works.id, "news")}
    got = await down.find(down.lanes[0], WEEK, ())
    assert isinstance(down, PeriodicalSourcePort) and got.items == []
    assert [f.source for f in got.failed] == [down.id]
