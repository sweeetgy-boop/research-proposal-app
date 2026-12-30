"""막 쓴 주간호를 쪽에 맞추기, 늦은 요약 — 가짜 인쇄로 (ADR 0147)."""

import pytest

from rra.application.ports.periodical_print import Printed, PrintFailed
from rra.application.services import periodical_fit as service
from rra.application.services.periodical_desk import Step
from rra.domain.models.periodical import Overflow
from tests import periodicals as T


async def _written(**update):
    d = T.desk(**update)
    i, _ = d.open(T.OWNER, "weekly", T.date(2027, 1, 5))
    await d.do(T.OWNER, i.id, Step("find"))
    job = await d.do(T.OWNER, i.id, Step("write"))
    return d, d.get(i.id), job


async def test_the_first_draft_never_overflows():
    _, whole, _ = await _written()
    assert len(whole.content.news) > 1
    d = T.desk()
    seen = []

    async def measure(issue):
        seen.append(len(issue.content.news))
        return Printed(b"", (Overflow(slot="sources"),) if len(issue.content.news) > 1 else ())

    done, told = await service.fitted(whole, measure, d.settings.first_lanes)
    assert len(done.content.news) == 1 and seen == sorted(seen, reverse=True)
    lowered = set(whole.picks) - set(done.picks)
    assert lowered and any(f"{len(lowered)}건은 후보로" in t for t in told)
    assert {i.id for i in done.items} == {i.id for i in whole.items}  # 후보로는 남는다


async def test_sentences_come_back_when_cutting_them_did_not_help():
    """큰 숫자가 넘친 것은 문장을 덜어도 그대로다."""
    _, whole, _ = await _written()
    first = whole.content.highlights[0]
    two = first.model_copy(update={"body": [*first.body, *first.body]})
    rows = [two, *whole.content.highlights[1:]]
    content = whole.content.model_copy(update={"highlights": rows})
    long = whole.model_copy(update={"content": content})

    async def stuck(_issue):
        return Printed(b"", (Overflow(slot="highlights.h1"),))

    done, told = await service.fitted(long, stuck)
    assert done.content.highlights == rows and not any("덜어" in t for t in told)


async def test_a_page_that_cannot_be_measured_is_said():
    _, whole, _ = await _written()

    async def broken(_issue):
        raise PrintFailed("없음")

    done, told = await service.fitted(whole, broken)
    assert done.content == whole.content and service.NOT_MEASURED in told


@pytest.mark.parametrize("limit", [1, 30])
async def test_an_item_without_a_summary_gets_one_when_it_is_written(limit):
    cfg = T.settings()
    cfg = cfg.model_copy(update={"find": cfg.find.model_copy(update={"summarize": limit})})
    d = T.desk(settings=cfg)
    i, _ = d.open(T.OWNER, "weekly", T.date(2027, 1, 5))
    job = await d.do(T.OWNER, i.id, Step("find"))
    found = d.get(i.id)
    bare = [x.id for x in found.items if not x.summary]
    assert bool(bare) == (limit == 1) == any("제목만 보입니다" in n for n in job.notices)
    if bare:
        picks = [*found.picks, bare[0]]
        d.pick(T.OWNER, i.id, base_version=found.version, picks=picks, lead=bare[0])
        await d.do(T.OWNER, i.id, Step("write"))
        assert next(x for x in d.get(i.id).items if x.id == bare[0]).summary
