"""분야마다 한 쪽인 호를 AI 가 쓰는 흐름 (ADR 0152) — 가짜로. 소식은 모두 지어낸 것이다."""

import asyncio
from datetime import date

import pytest

from rra.adapters.fake.periodicals import FakePeriodicalWriter
from rra.application.ports.periodical_writer import Spending, WriteRequest
from rra.application.services.periodical_desk import PeriodicalRejected, Step
from rra.domain.models.periodical import Overflow
from rra.domain.models.periodical_content import Research, Sentence, StudyEntry
from rra.domain.rules import periodical_field_write as writing
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_month_parts as parts
from tests import periodical_ai as A
from tests import periodicals as T

DAY = date(2027, 1, 5)


def studied(**update):
    cfg = T.settings()
    own = cfg.field_pages.model_copy(update={"enabled": True, "research": True} | update)
    return cfg.model_copy(update={"field_pages": own})


def text(cfg, i):
    return [p.code for p in flow.fix_problems(i, cfg)]


async def written(d, kind):
    i, _ = d.open(T.OWNER, kind, DAY)
    if kind == "monthly":
        weeks = [w.model_copy(update={"choice": "find"}) for w in d.week_choices(i)]
        d.choose_weeks(T.OWNER, i.id, base_version=i.version, weeks=weeks)
    steps = ("find", "plan", "write") if kind == "monthly" else ("find", "write")
    for step in steps:
        job = await d.do(T.OWNER, i.id, Step(step))
        assert job.status == "done", job.message
        if step == "plan":
            i = d.get(i.id)
            topic = i.plan.topics[0].id
            d.choose_plan(T.OWNER, i.id, base_version=i.version, picks=i.plan.picks, topic=topic)
    return d.get(i.id)


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
async def test_a_new_issue_starts_and_is_written_field_by_field(kind):
    cfg = studied()
    d = T.desk(settings=cfg)
    i = await written(d, kind)
    assert i.layout == fields.STUDIED
    pages = i.content.field_pages
    assert [p.field for p in pages] == list(cfg.field_pages.fields)
    assert i.content.news == []  # 옛 모양의 칸은 쓰지 않는다
    if kind == "monthly":
        assert i.content.insights == i.content.proposals == []
    # 쪽이 없는 분야(AI·데이터)의 소식은 다른 분야로 가고 꼬리표가 남는다
    assert {x.field for x in i.items} <= {"", *cfg.field_pages.fields}
    assert any("ai_data" in x.tags for x in i.items)
    # 핵심 기사·심층 주제의 소식은 그 분야의 쪽에서 되풀이하지 않는다
    used = fields.main_items(i.content)
    for p in pages:
        own = {s for _, title, _ in fields.news_of(p) for s in title.sources}
        assert not own & set(used)
    full = [p for p in pages if p.title.text]
    assert len(full) >= 3 and all(p.body for p in full)


async def test_the_switch_off_keeps_the_old_shape():
    cfg = T.settings()
    assert not cfg.field_pages.research  # 저장소의 기본은 꺼짐
    d = T.desk(settings=cfg)
    i = await written(d, "weekly")
    assert i.layout == "" and i.content.news and i.content.field_pages == []


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
async def test_a_field_with_many_news_does_not_push_the_others_out(kind):
    cfg = studied(picks=1)
    rows = [T.news(n, "역은 4곳이다.", field="policy", title=f"정책 {c}") for n, c in
            enumerate("가나다라마바사아자차", 1)]  # fmt: skip
    rows += [T.news(n, "역은 4곳이다.", field=f, title=f"다른 {f}") for n, f in
             ((21, "signal"), (22, "track"))]  # fmt: skip
    i = T.issue(kind, items=rows, layout=fields.STUDIED)
    got = {x.id for x in rows if x.id in flow.default_picks(i, cfg)}
    assert {"n21", "n22"} <= got and len(got) <= cfg.find.default_picks


class Slow(FakePeriodicalWriter):
    async def write(self, request, *, spending):
        await asyncio.sleep(5)


async def test_an_issue_stops_at_the_cost_and_the_time_limit():
    cfg = studied()
    tight = cfg.schedule.model_copy(update={"max_cost_usd": 0.05, "limit_minutes": 60})
    d = T.desk(settings=cfg.model_copy(update={"schedule": tight}))
    i, _ = d.open(T.OWNER, "weekly", DAY)
    await d.do(T.OWNER, i.id, Step("find"))
    i = d.get(i.id)
    d.store.save(i.model_copy(update={"text_cost_usd": 0.05, "version": i.version + 1}),
                 base_version=i.version)  # fmt: skip
    with pytest.raises(PeriodicalRejected) as e:
        await d.do(T.OWNER, i.id, Step("write"))
    assert e.value.code == "cost_cap"

    short = cfg.schedule.model_copy(update={"limit_minutes": 0.001})
    slow = T.desk(settings=cfg.model_copy(update={"schedule": short}), writer=Slow())
    i, _ = slow.open(T.OWNER, "weekly", DAY)
    i = slow.get(i.id)
    rows = [T.news(1, "역은 4곳이다.", field="track")]
    filled = i.model_copy(update={"items": rows, "picks": ["n1"], "version": i.version + 1})
    slow.store.save(filled, base_version=i.version)
    job = await slow.do(T.OWNER, i.id, Step("write"))
    assert job.status == "failed" and "멈췄습니다" in job.message


async def test_writing_again_keeps_the_research_only_beside_the_same_news():
    d = T.desk(settings=studied())
    i = await written(d, "weekly")
    title = Sentence(text="지어낸 연구", sources=["n90"])
    box = Research(entries=[StudyEntry(id="s1", item="n90", title=title)])
    old = i.content.model_copy(deep=True)
    full = [p for p in old.field_pages if p.title.text]
    for p in full[:2]:
        p.research = box
    new = i.content.model_copy(deep=True)
    changed = next(p for p in new.field_pages if p.field == full[1].field)
    changed.title = Sentence(text="다른 소식", sources=["n99"])
    kept, gone = writing.boxes_kept(new, old)
    now = {p.field: p.research for p in kept.field_pages}
    assert now[full[0].field] == box and now[full[1].field] is None
    assert gone == [full[1].label]


def _page(n_others=3, body=3):
    from rra.domain.models.periodical_content import FieldPage, NewsRow

    def rows(k, n):
        return [Sentence(text=f"{k} 문장 {'가나다라마'[x]}이다.", sources=["n1"]) for x in range(n)]

    others = [
        NewsRow(id=f"r{x}", title=Sentence(text=f"소식 {'가나다라'[x]}", sources=["n1"]),
                body=rows(f"소식{x}", 2))
        for x in range(n_others)
    ]  # fmt: skip
    return FieldPage(field="track", label="궤도", body=rows("대표", body), others=others,
                     title=Sentence(text="대표 제목", sources=["n1"]))  # fmt: skip


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_a_full_field_page_gives_up_the_last_sentences_first(kind):
    from rra.domain.models.periodical_content import MonthlyContent, WeeklyContent
    from rra.domain.rules import periodical_fit as fit
    from rra.domain.rules import periodical_month_fit as month_fit

    kinds = {"weekly": WeeklyContent, "monthly": MonthlyContent}
    content = kinds[kind](field_pages=[_page()])
    at = fields.pages(content)["track"]
    lighter = fit.lighter if kind == "weekly" else month_fit.lighter
    seen, now = [], content
    while (less := lighter(now, [Overflow(slot=f"page.{at}")])) is not None:
        now = less
        p = now.field_pages[0]
        seen.append((sum(len(r.body) for r in p.others), len(p.body), len(p.others)))
    assert seen[:4] == [(5, 3, 3), (4, 3, 3), (3, 3, 3), (3, 2, 3)]
    assert seen[-1] == (1, 1, 1)  # 대표 한 문장과 소식 하나는 남는다
    # 사람이 쓴 글은 덜지 않는다
    mine = content.model_copy(deep=True)
    p = mine.field_pages[0]
    for s in (p.title, *p.body, *(s for r in p.others for s in (r.title, *r.body))):
        s.by = "human"
    assert lighter(mine, [Overflow(slot=f"page.{at}")]) is None
    # 도해만 넘친 쪽은 글을 덜지 않는다
    assert lighter(content, [Overflow(slot="fields.track.diagram")]) is None


# ── AI 에게 묻는 일 ──


def _items():
    return [
        A.item(1, "가상 노선의 점검 시간이 90분에서 30분으로 줄었다.", "가상 노선의 점검 시간"),
        A.item(2, "지어낸 역의 공사가 끝났다.", "지어낸 역의 공사"),
        A.item(3, "시험용 차량이 최대 120km로 달렸다.", "시험용 차량의 주행", field="vehicle"),
        A.item(4, "지어낸 신호 설비를 살폈다.", "지어낸 신호 설비", field="signal"),
    ]


def _request(kind="weekly", **update):
    cfg = studied()
    i = T.issue(kind, layout=fields.STUDIED)
    period = A.WEEK if kind == "weekly" else A.MONTH
    asked = fields.written_fields(cfg, i)
    return WriteRequest(period=period, items=_items(), fields=asked, **update)


def said(item, title, body, **more):
    return {
        "summary": {"text": body, "sources": [item]}, "main": item,
        "titles": [{"text": title, "sources": [item]}],
        "body": [{"text": body, "sources": [item]}], "figure": {"fact": ""},
        "figure_note": [], "diagrams": [], "others": [], **more,
    }  # fmt: skip


async def pages_of(llm, request=None, used="n4"):
    from rra.domain.models.periodical_content import LeadArticle, WeeklyContent
    from rra.domain.rules.periodical_text import ground

    cfg = studied()
    request = request or _request()
    main = WeeklyContent(lead=LeadArticle(title=Sentence(text="지어낸 신호 설비", sources=[used])))
    base = ground(request.items, cfg)
    return await A.writer(llm, cfg)._fields.pages(request, base, main, Spending())


async def test_each_field_is_asked_alone_and_an_empty_one_is_not_asked():
    track = said("n1", "점검 시간이 30분으로 줄다", "가상 노선의 점검 시간이 30분으로 줄었다.",
                 figure={"fact": "n1.f2"},
                 figure_note=[{"text": "점검에 30분이 걸린다.", "sources": ["n1"]}])  # fmt: skip
    vehicle = said("n3", "시험용 차량이 달리다", "시험용 차량이 최대 120km로 달렸다.")
    llm = A.ScriptedLLM(vehicle, track)
    got = {p.field: p for p in await pages_of(llm)}
    assert len(llm.prompts) == 2  # 신호의 소식은 핵심 기사에 썼고, 다른 분야는 소식이 없다
    assert "n3" in llm.prompts[0] and "n1" not in llm.prompts[0]
    assert got["track"].figure.measure.value == "30" and got["track"].figure_note
    # 빠뜨린 소식은 저장된 요약으로 — 고른 소식이 말없이 사라지지 않는다
    assert [r.title.sources for r in got["track"].others] == [["n2"]]
    assert not got["policy"].title.text and not got["signal"].title.text


async def test_a_number_that_is_not_in_the_source_never_reaches_the_page():
    bad = said("n3", "시험용 차량이 달리다", "시험용 차량이 최대 777km로 달렸다.")
    llm = A.ScriptedLLM(bad, *[said("n1", "역 공사", "지어낸 역의 공사가 끝났다.")] * 3)
    got = {p.field: p for p in await pages_of(llm)}
    assert "777" not in got["vehicle"].model_dump_json()
    assert got["vehicle"].body  # 저장된 요약으로


async def test_a_big_number_without_its_explanation_is_left_out():
    track = said("n1", "점검 시간이 줄다", "가상 노선의 점검 시간이 줄었다.",
                 figure={"fact": "n1.f2"})  # fmt: skip
    vehicle = said("n3", "시험용 차량이 달리다", "시험용 차량이 최대 120km로 달렸다.")
    got = {p.field: p for p in await pages_of(A.ScriptedLLM(vehicle, track, track))}
    assert not got["track"].figure.measure.value and got["track"].figure_note == []


async def test_one_field_that_fails_leaves_the_others_and_is_told():
    told = []
    track = said("n1", "점검 시간이 30분으로 줄다", "가상 노선의 점검 시간이 30분으로 줄었다.")
    llm = A.ScriptedLLM("답이 아니다", "답이 아니다", track)
    got = {p.field: p for p in await pages_of(llm, _request(tell=told.append))}
    assert got["track"].title.text and not got["vehicle"].title.text
    assert len(told) == 1 and "차량" in told[0]


# ── 묶음 ──


async def test_only_the_missing_field_is_written_again():
    d = T.desk(settings=studied())
    i = await written(d, "monthly")
    assert flow.to_write(i, d.settings) == [] or all(
        name.endswith("분야") for name in flow.to_write(i, d.settings)
    )
    made = i.content.model_copy(deep=True)
    gone = next(p for p in made.field_pages if p.title.text)
    at = made.field_pages.index(gone)
    made.field_pages[at] = type(gone)(field=gone.field, label=gone.label)
    broken = i.model_copy(update={"content": made, "version": i.version + 1})
    d.store.save(broken, base_version=i.version)
    assert parts.field_part(gone.label) in flow.to_write(d.get(i.id), d.settings)
    assert (await d.do(T.OWNER, i.id, Step("write", fill=True))).status == "done"
    now = d.get(i.id).content
    assert now.field_pages[at].title.text
    others = [p for n, p in enumerate(now.field_pages) if n != at]
    assert [p.title for p in others] == [p.title for n, p in enumerate(made.field_pages) if n != at]


def test_what_was_lowered_from_a_field_page_goes_back_to_its_place():
    from rra.domain.models.periodical_content import MonthlyContent
    from rra.domain.rules import periodical_lowered as lowered
    from rra.domain.rules import periodical_month_fit as month_fit

    before = now = MonthlyContent(field_pages=[_page()])
    at = fields.pages(before)["track"]
    while (less := month_fit.lighter(now, [Overflow(slot=f"page.{at}")])) is not None:
        now = less
    pieces = lowered.pieces(before, now)
    assert pieces and any("궤도" in line for line in month_fit.lowered(before, now))
    # 다시 쓰지 않은 분야의 것만 이어받는다
    names = {"track": "궤도 분야"}
    assert len(lowered.carried(pieces, [], ["궤도 분야"], names)) == len(pieces)
    assert lowered.carried(pieces, [], ["차량 분야"], names) == []
    rows = [p for p in pieces if p.row]
    back = lowered.put_back(now, rows[0])
    assert len(back.field_pages[0].others) == len(now.field_pages[0].others) + 1
    said = next(p for p in pieces if p.sentence and p.slot == "fields.track.main")
    assert said.sentence in lowered.put_back(now, said).field_pages[0].body
    # 자리가 남으면 하나씩 다시 넣는다 — 끝까지 넣으면 처음과 같다
    for _ in range(20):
        offer = next(iter(month_fit.offers(before, now)), None)
        if offer is None:
            break
        now = offer.put(now)
    assert now.field_pages == before.field_pages
