"""연구 칸의 후보 찾기·고르기·글 (ADR 0152) — 가짜로. 연구와 소식은 모두 지어낸 것이다."""

import json

import pytest

from rra.adapters.fake.periodical_studies import FakeImplier, FakeStudyEditor, FakeStudySource
from rra.adapters.periodicals.memory_store import MemoryPeriodicalStore
from rra.application.ports.periodical_studies import Place
from rra.application.ports.periodical_writer import CostCapReached, Spending
from rra.application.services.periodical_desk import PeriodicalRejected, Step
from rra.application.services.periodical_implied import ImpliedBoard
from rra.application.services.periodical_studies import StudyBoard, words_of
from rra.application.usecases.find_studies import StudyEditor, StudyVoices
from rra.domain.models.periodical import Fit, SourceDate, Study
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.models.periodical_studies import FoundStudy, StudyFind, StudyQuery
from rra.domain.rules import periodical_research as research
from rra.domain.rules import periodical_seats as rules
from tests import periodical_ai as A
from tests import periodicals as T
from tests.application.test_periodical_field_pages import DAY, studied, written


def desk(cfg: PeriodicalSettings | None = None, editor=None, implier=None, **update):
    cfg = cfg or studied()
    store = MemoryPeriodicalStore()
    implied = ImpliedBoard(
        store=store, implier=implier or FakeImplier(cfg), clock=lambda: "2027-02-01T00:00:00+00:00"
    )
    board = StudyBoard(
        store=store,
        editor=editor or FakeStudyEditor(cfg),
        settings=cfg,
        clock=lambda: "2027-02-01T00:00:00+00:00",
    )
    return T.desk(settings=cfg, store=store, studies=board, implied=implied, **update)


async def do(d, issue_id, kind, **more):
    job = await d.do(T.OWNER, issue_id, Step(kind, **more))
    assert job.status == "done", job.message
    return job


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
async def test_from_candidates_to_the_page(kind):
    d = desk()
    i = await written(d, kind)
    before = d.get(i.id)
    await do(d, i.id, "studies")
    assert d.get(i.id).content == before.content  # 찾기는 호를 바꾸지 않는다
    seats = d.seats(d.get(i.id))
    assert seats and all(3 <= len(s.seat.candidates) for s in seats)
    assert ("lead.research" in {s.slot for s in seats}) == (kind == "weekly")
    kinds = {c.item.study.kind for s in seats for c in s.seat.candidates}
    assert ("project" in kinds) == (kind == "monthly")  # 주간에는 그 주에 나온 것만
    assert all(s.seat.failed for s in seats)  # 찾지 못한 자료원을 알린다

    picked = d.pick_first_studies(i.id)
    assert set(picked.values()) == ({3} if kind == "weekly" else {4})
    await do(d, i.id, "study_text")
    done = d.get(i.id)
    boxes = dict(research.boxes(done.content))
    assert set(boxes) == set(picked)
    for box in boxes.values():
        assert box.topic and len(research.shown(box)) == len(box.entries)
        assert all(e.body for e in box.entries)
    used = {e.item for b in boxes.values() for e in b.entries}
    assert {x.id for x in done.studies} == used
    if kind == "monthly":  # 해외 논문 두 편과, 서로 다른 종류의 국내 연구 두 건
        known = {x.id: x.study for x in done.studies}
        for box in boxes.values():
            found = [known[e.item] for e in box.entries]
            assert [s.side for s in found] == ["world", "world", "home", "home"]
            assert len({s.kind for s in found[2:]}) == 2
    assert all(s.seat.written == s.seat.picks for s in d.seats(done))
    assert not list(research.misfits(done.content, done))


async def test_a_changed_pick_keeps_the_text_already_there():
    d = desk()
    i = await written(d, "monthly")
    await do(d, i.id, "studies")
    d.pick_first_studies(i.id)
    await do(d, i.id, "study_text")
    i = d.get(i.id)
    slot, box = next(iter(research.boxes(i.content)))
    mine = box.entries[0].model_copy(
        update={"title": box.entries[0].title.model_copy(update={"text": "내가 고친 연구 제목"})}
    )
    changed = rules.with_box(
        i.content, slot, box.model_copy(update={"entries": [mine, *box.entries[1:]]})
    )
    i = d.edit(T.OWNER, i.id, base_version=i.version, content=changed)

    seat = next(s.seat for s in d.seats(i) if s.slot == slot)
    d.pick_studies(i.id, slot, seat.picks[:3])  # 하나를 뺀다
    await do(d, i.id, "study_text", slot=slot)
    now = rules.box_at(d.get(i.id).content, slot)
    assert [e.title.text for e in now.entries][0] == "내가 고친 연구 제목"
    assert len(now.entries) == 3

    d.pick_studies(i.id, slot, [])  # 칸을 뺀다
    await do(d, i.id, "study_text", slot=slot)
    done = d.get(i.id)
    assert rules.box_at(done.content, slot) is None
    left = {e.item for _, b in research.boxes(done.content) for e in b.entries}
    assert {x.id for x in done.studies} == left


async def test_looking_again_keeps_what_was_picked_and_takes_new_words():
    d = desk()
    i = await written(d, "monthly")
    await do(d, i.id, "studies")
    with pytest.raises(PeriodicalRejected):  # 모두 찾았다
        await d.do(T.OWNER, i.id, Step("studies"))
    first = d.seats(d.get(i.id))[0]
    picks = [c.id for c in first.seat.candidates[:2]]
    d.pick_studies(i.id, first.slot, picks)
    query = words_of("새 주제", ["새 검색어"], [])
    await do(d, i.id, "studies", slot=first.slot, query=query)
    again = next(s for s in d.seats(d.get(i.id)) if s.slot == first.slot)
    assert again.seat.picks == picks == [c.id for c in again.seat.candidates[:2]]
    assert again.seat.query.topic == "새 주제"
    assert len(again.seat.candidates) > 2
    ids = [c.id for s in d.seats(d.get(i.id)) for c in s.seat.candidates]
    assert len(ids) == len(set(ids))


async def test_what_may_not_be_picked():
    d = desk()
    i = await written(d, "monthly")
    with pytest.raises(PeriodicalRejected) as e:
        await d.do(T.OWNER, i.id, Step("study_text"))
    assert e.value.code == "no_picks"
    await do(d, i.id, "studies")
    a, b = d.seats(d.get(i.id))[:2]
    world = [c.id for c in a.seat.candidates if c.item.study.side == "world"]
    home = [c.id for c in a.seat.candidates if c.item.study.side == "home"]
    for wrong in (["c999"], world[:1], home[:3]):
        with pytest.raises(PeriodicalRejected):
            d.pick_studies(i.id, a.slot, wrong)
    with pytest.raises(PeriodicalRejected):
        d.pick_studies(i.id, "fields.nowhere.research", [])
    # 같은 연구를 두 자리에 싣지 않는다
    await do(d, i.id, "studies", slot=b.slot, query=a.seat.query)
    same = next(s for s in d.seats(d.get(i.id)) if s.slot == b.slot)
    d.pick_studies(i.id, a.slot, world[:2])
    twin = [c.id for c in same.seat.candidates if c.item.study.side == "world"][:2]
    with pytest.raises(PeriodicalRejected) as e:
        d.pick_studies(i.id, b.slot, twin)
    assert str(e.value) == rules.USED


async def test_only_the_new_shape_has_studies():
    d = desk(studied(research=False))
    i = await T.ready(d)
    for call in (lambda: d.seats(i), lambda: d.pick_studies(i.id, "lead.research", [])):
        with pytest.raises(PeriodicalRejected):
            call()
    with pytest.raises(PeriodicalRejected):
        await d.do(T.OWNER, i.id, Step("studies"))


async def test_the_cap_stops_and_keeps_what_was_found():
    d = desk()
    i = await written(d, "monthly")
    job = await d.do(T.OWNER, i.id, Step("studies"), spending=Spending(0.025))
    assert job.status == "done" and any("비용 상한" in n for n in job.notices)
    found = [s for s in d.seats(d.get(i.id)) if s.seat]
    assert 0 < len(found) < len(d.seats(d.get(i.id)))


# ── 진짜 유스케이스 — 정해 둔 답으로 ──────────────────────
ABSTRACT = "가상 노선을 모의실험으로 살폈다. 점검 간격을 6일에서 9일로 늘려도 고장은 늘지 않았다."


class Source:
    id, label = "openalex", "OpenAlex"

    def __init__(self, rows=(), error=None):
        self.rows, self.error, self.asked = list(rows), error, []

    async def find(self, query, span):
        self.asked.append((query, span))
        if self.error:
            raise self.error
        return StudyFind(rows=self.rows)


def paper(n: int, text: str = ABSTRACT, day=(2026, 12, 20), **study) -> FoundStudy:
    base = {"kind": "paper", "side": "world", "number": f"10.0000/x.{n}", "org": f"가상대학교{n}"}
    return FoundStudy(
        source="openalex",
        title=f"Imaginary Paper {'ABCDEFGHIJ'[n % 10]}",
        outlet="Imaginary Journal",
        published=T.dated(*day) if day else SourceDate(),
        url=f"https://example.org/{n}",
        text=text,
        study=Study(**{**base, **study}),
    )


def place(cfg):
    item = T.news(1, "가상 노선의 점검 방식을 바꿨다. 점검 장비는 가상 카메라가 핵심이다.")
    body = "가상 노선의 점검 방식을 바꿨다."
    return Place("fields.vehicle.research", "차량", "가상 노선 점검", body, [item],
                 {"n1": item.summary})  # fmt: skip


def editor(cfg, answers, sources=()):
    llm = A.ScriptedLLM(*(json.dumps(a, ensure_ascii=False) for a in answers))
    voices = StudyVoices(llm, llm, "검색어", "판정", "글")
    return StudyEditor(sources, voices, A.writer(llm).ask, cfg), llm


def period(kind="monthly"):
    from rra.domain.rules import periodical_period as periods

    return periods.period_of(kind, DAY)


async def test_judging_keeps_only_quotes_that_are_there_and_ranks_by_the_rules():
    cfg = studied()
    rows = [paper(1), paper(2), paper(3, text=""), paper(4, day=(2025, 1, 1)), paper(1)]
    said = [
        {"id": "c1", "same": False, "why": "다른 기술"},
        {"id": "c2", "same": True, "why": "같은 장치", "clear": True,
         "device": {"name": "가상 카메라", "doc": "n1", "quote": "점검 장비는 가상 카메라가 핵심"}},
    ]  # fmt: skip
    e, llm = editor(cfg, [{"studies": said}], [Source(rows), Source(error=ValueError("x"))])
    seat = await e.look(
        place(cfg), StudyQuery(ko=["점검"]), period(), taken=set(), spending=Spending()
    )
    first, second = seat.candidates
    assert (first.item.study.number, second.item.study.number) == ("10.0000/x.2", "10.0000/x.1")
    assert first.item.study.fit.device.quote and not second.item.study.fit.same
    assert seat.found == 5 and seat.left_out == 2  # 초록이 없는 것과 오래된 것
    assert [f.reason for f in seat.failed] == ["bad_answer"]
    fit = rules.fit_from(
        {
            "same": True,
            "why": "x",
            "device": {"name": "가상 카메라", "doc": "n1", "quote": "없는 말"},
        },
        {"n1": ("제목", "https://example.org", "다른 글")},
    )
    assert fit.device.quote == "" and fit.device.device == "가상 카메라"


async def test_a_word_only_answer_without_judgement_is_kept_but_not_usable():
    cfg = studied()
    e, _ = editor(cfg, [{"x": 1}, {"x": 1}], [Source([paper(1)])])
    seat = await e.look(place(cfg), StudyQuery(en=["x"]), period(), taken=set(),
                        spending=Spending())  # fmt: skip
    assert len(seat.candidates) == 1 and seat.candidates[0].item.study.fit is None
    assert not rules.notes(seat, period(), set())[seat.candidates[0].id][0]
    assert rules.first_picks(seat, period(), set(), cfg.studies) == []


async def test_text_that_the_abstract_does_not_say_is_dropped():
    cfg = studied()
    rows = [
        rules.to_judge([paper(n)], period(), set(), cfg)[0][0].model_copy(update={"id": f"c{n}"})
        for n in (1, 2, 3)
    ]
    ok = {"title": "점검 간격을 늘려도 고장은 늘지 않았다",
          "body": ["가상 노선을 모의실험으로 살폈다.", "점검을 9일로 늘려도 고장은 늘지 않았다."],
          "method": "모의실험", "method_basis": "모의실험으로 살폈다"}  # fmt: skip
    bad = {**ok, "body": ["점검 간격을 12일로 늘렸다."]}
    lab = {**ok, "body": ["실험실 시험으로 살폈다.", ok["body"][1]], "method": "실험실 시험",
           "method_basis": "실험실에서"}  # fmt: skip
    answer = {"studies": [{"id": "n1", **ok}, {"id": "n2", **bad}, {"id": "n3", **lab}]}
    e, llm = editor(cfg, [answer, answer])
    got = await e.tell(place(cfg), "점검", rows, period(), spending=Spending())
    entries = {x.item: x for x in got.research.entries}
    assert set(entries) == {"n1", "n3"} and len(got.dropped) == 1
    by_id = {i.id: i.study for i in got.items}
    assert by_id["n1"].method == "모의실험"
    # 초록에 없는 방법은 적지 않고, 그 방법을 말한 문장도 뺀다
    assert by_id["n3"].method == "" and len(entries["n3"].body) == 1
    assert "12일" in llm.prompts[1]  # 무엇이 틀렸는지 알리고 한 번 더 묻는다


async def test_words_come_back_for_each_place():
    cfg = studied()
    answer = {"places": [{"id": "p1", "topic": "점검", "ko": ["카메라", "가 " * 50], "en": ["x y"]},
                         {"id": "p9", "ko": ["없는 자리"]}]}  # fmt: skip
    e, _ = editor(cfg, [answer])
    got = await e.queries([place(cfg)], spending=Spending())
    assert got == {place(cfg).slot: StudyQuery(topic="점검", ko=["카메라"], en=["x y"])}
    with pytest.raises(CostCapReached):
        await e.queries([place(cfg)], spending=Spending(0.0))


async def test_weekly_asks_only_for_that_week():
    week = period("weekly")
    span = rules.span(week)
    assert (span.world, span.home, span.until, span.projects) == (
        week.start,
        week.start,
        week.end,
        False,
    )
    month = rules.span(period())
    assert month.home < month.world and month.projects
    got = await FakeStudySource().find(StudyQuery(topic="x"), span)
    assert {r.study.kind for r in got.rows} == {"paper", "patent"}


def test_a_fit_needs_a_reason():
    assert Fit(same=True).why == ""
    assert rules.fit_from({}, {}).same is False
