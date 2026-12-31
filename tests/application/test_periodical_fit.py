"""막 쓴 주간호를 쪽에 맞추기, 늦은 요약 — 가짜 인쇄로 (ADR 0147)."""

import pytest

from rra.adapters.fake.periodical_print import FakePeriodicalPrinter
from rra.adapters.fake.periodicals import FakePeriodicalWriter
from rra.application.ports.periodical_print import Printed, PrintFailed
from rra.application.services import periodical_fit as service
from rra.application.services.periodical_desk import Step
from rra.domain.models.periodical import Overflow
from rra.domain.rules import periodical_fields as fields
from tests import periodicals as T
from tests.periodicals import shape  # noqa: F401

pytestmark = pytest.mark.usefixtures("shape")


async def _written(**update):
    d = T.desk(**update)
    i, _ = d.open(T.OWNER, "weekly", T.date(2027, 1, 5))
    await d.do(T.OWNER, i.id, Step("find"))
    job = await d.do(T.OWNER, i.id, Step("write"))
    return d, d.get(i.id), job


@T.plain  # 새 모양은 아래의 분야 쪽 시험이 본다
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


async def test_the_first_draft_by_field_never_overflows():
    """분야마다 한 쪽인 호 — 넘친 쪽의 글만 덜고 다른 분야는 그대로다."""
    cfg = T.settings()
    own = cfg.field_pages.model_copy(update={"research": True})
    d, whole, _ = await _written(settings=cfg.model_copy(update={"field_pages": own}))
    at, page = next((n, p) for n, p in enumerate(whole.content.field_pages) if p.title.text)
    more = whole.content.model_copy(deep=True)
    more.field_pages[at].body *= 3
    whole = whole.model_copy(update={"content": more})
    slot = f"page.{fields.pages(whole.content)[page.field]}"

    def size(issue):
        now = issue.content.field_pages[at]
        return len(now.body) + sum(1 + len(r.body) for r in now.others)

    async def measure(issue):
        return Printed(b"", (Overflow(slot=slot),) if size(issue) >= size(whole) else ())

    done, told = await service.fitted(whole, measure, d.settings.first_lanes)
    assert size(done) == size(whole) - 1 and any("덜어 냈습니다" in t for t in told)
    rest = [p for n, p in enumerate(done.content.field_pages) if n != at]
    assert rest == [p for n, p in enumerate(whole.content.field_pages) if n != at]
    assert {i.id for i in done.items} == {i.id for i in whole.items}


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


LINES_EACH = 3  # 지어낸 쪽: 한 문장이 석 줄


def _long_lead(whole, n):
    one = whole.content.lead.body[0]
    body = [one.model_copy(update={"text": f"지어낸 {c} 문장이다."}) for c in "가나다라마바사"[:n]]
    meaning = whole.content.lead.meaning.model_copy(update={"sentences": body[:2]})
    lead = whole.content.lead.model_copy(update={"body": body, "meaning": meaning})
    return whole.model_copy(update={"content": whole.content.model_copy(update={"lead": lead})})


async def _by_lines(issue):
    return Printed(b"", lead_lines=LINES_EACH * len(issue.content.lead.body))


@pytest.mark.parametrize(
    "limit, left, words",
    [
        (0, 6, ""),  # 상한이 없으면 쪽을 넘칠 때만 던다
        (18, 6, ""),
        (12, 4, "덜어 냈습니다"),
        (4, 2, "6줄입니다. 정한 4줄보다"),  # 두 문장은 남기고 알린다
    ],
)
async def test_a_lead_over_its_printed_lines_loses_only_its_last_sentences(limit, left, words):
    _, whole, _ = await _written()
    long = _long_lead(whole, 6)
    done, told = await service.fitted(long, _by_lines, (), limit)
    before, lead = long.content.lead, done.content.lead
    assert lead.body == before.body[:left]
    assert (lead.meaning, lead.figure_note) == (before.meaning, before.figure_note)
    assert done.content.news == long.content.news
    assert words in " ".join(told) and bool(told) == bool(words)


async def test_the_draft_follows_the_sentence_and_line_settings(caplog):
    """설정의 문장 수보다 더 오면 뒤를 빼고, 줄 수 상한은 덜어 내기로 간다."""
    _, whole, _ = await _written()
    long = _long_lead(whole, 7).content

    class Writer(FakePeriodicalWriter):
        async def write(self, *_args, **_kwargs):
            return long

    class Printer(FakePeriodicalPrinter):
        async def pdf(self, html):
            shown = sum(s.text in html for s in long.lead.body)
            return Printed(b"", lead_lines=LINES_EACH * shown)

    async def left(**weekly):
        cfg = T.settings()
        raw = {**cfg.weekly.model_dump(), **weekly}
        cfg = cfg.model_copy(update={"weekly": type(cfg.weekly).model_validate(raw)})
        _, issue, _ = await _written(settings=cfg, writer=Writer(), printer=Printer())
        return len(issue.content.lead.body)

    few = {"min": 3, "max": 4}
    caplog.set_level("INFO", logger="rra.periodical")
    assert await left() == 6
    cut = [r.getMessage() for r in caplog.records if "lead_cut" in r.getMessage()]
    assert len(cut) == 1 and cut[0].endswith("n=1") and "문장이다" not in caplog.text
    assert await left(lead_sentences=few) == 4
    assert await left(lead_sentences=few, lead_lines=9) == 3
