"""정기 보고서 시험의 공용 도우미 — 설정은 저장소의 것, 소식은 지어낸 것."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from rra.adapters.fake.periodicals import (
    FakeCoverPainter,
    FakeDownSource,
    FakePeriodicalHwpx,
    FakePeriodicalPages,
    FakePeriodicalPrinter,
    FakePeriodicalSource,
    FakePeriodicalWriter,
)
from rra.adapters.periodicals.memory_store import MemoryPeriodicalStore
from rra.adapters.runs.asyncio_runner import AsyncioTaskRunner
from rra.adapters.system import new_token
from rra.application.services.periodical_desk import CoverChange, PeriodicalDesk, Step
from rra.domain.models.periodical import Issue, NewsItem, SourceDate
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_period as periods
from rra.domain.rules.periodical_numbers import facts_in

CONFIG = Path(__file__).resolve().parents[1] / "config"
JPEG = b"\xff\xd8\xff\xd9"
OWNER = "staff_0123456789ab"


def settings(**update) -> PeriodicalSettings:
    raw = yaml.safe_load((CONFIG / "periodicals.yaml").read_text(encoding="utf-8"))
    raw["enabled"] = raw["monthly"]["enabled"] = True
    return PeriodicalSettings.model_validate(raw).model_copy(update=update)


def dated(y: int, m: int, d: int) -> SourceDate:
    day = date(y, m, d)
    return SourceDate(raw=day.isoformat(), value=day, precision="day")


def news(i: int, text: str = "", **update) -> NewsItem:
    """지어낸 소식 — text 의 수가 facts 가 된다."""
    base = {
        "id": f"n{i}",
        "source": "fake",
        "lane": "news",
        "title": f"지어낸 소식 {'가나다라마바사아'[i % 8]}번째 제목",
        "outlet": "가상 매체",
        "published": dated(2027, 1, 5),
        "url": f"https://example.org/{i}",
        "summary": text,
        "facts": facts_in(text, conditions=settings().conditions),
    }
    return NewsItem(**{**base, **update})


def issue(kind="weekly", day=date(2027, 1, 5), **update) -> Issue:
    period = periods.period_of(kind, day)
    return Issue(id=periods.issue_id(period), period=period, **update)


def desk(**update) -> PeriodicalDesk:
    parts = {
        "settings": settings(),
        "store": MemoryPeriodicalStore(),
        "sources": {"fake": FakePeriodicalSource(), "fake_down": FakeDownSource()},
        "writer": FakePeriodicalWriter(),
        "painter": FakeCoverPainter(JPEG),
        "pages": FakePeriodicalPages(),
        "printer": FakePeriodicalPrinter(),
        "hwpx": FakePeriodicalHwpx(),
        "default_covers": {"weekly": JPEG, "monthly": JPEG},
        "runner": AsyncioTaskRunner(),
        "clock": lambda: "2027-02-01T00:00:00+00:00",
        "today": lambda: date(2027, 2, 1),
        "new_token": new_token,
    }
    return PeriodicalDesk(**{**parts, **update})


async def ready(d: PeriodicalDesk, kind="weekly", day=date(2027, 1, 5)) -> Issue:
    """확정하기 직전까지 — 그림은 기본 표지."""
    i, _ = d.open(OWNER, kind, day)
    if kind == "monthly":
        weeks = [w.model_copy(update={"choice": "find"}) for w in d.week_choices(i)]
        i = d.choose_weeks(OWNER, i.id, base_version=i.version, weeks=weeks)
    assert (await d.do(OWNER, i.id, Step("find"))).status == "done"
    if kind == "monthly":
        await d.do(OWNER, i.id, Step("plan"))
        i = d.get(i.id)
        topic = i.plan.topics[0].id
        i = d.choose_plan(OWNER, i.id, base_version=i.version, picks=i.plan.picks, topic=topic)
    for step in ("write", "topics"):
        job = await d.do(OWNER, i.id, Step(step))
        assert job.status == "done", job.message
    i = d.get(i.id)
    change = CoverChange(topic=i.cover.topics[0].id, image="default")
    i = d.set_cover(OWNER, i.id, base_version=i.version, change=change)
    for slot, _ in layout.proposals_of(i.content):
        i = d.confirm(OWNER, i.id, slot, base_version=i.version, checked=True)
    return i
