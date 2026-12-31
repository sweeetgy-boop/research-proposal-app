"""시사점 후보 (ADR 0152) — 가짜와 정해 둔 답으로. 글은 모두 지어낸 것이다."""

import json

import pytest

from rra.application.ports.periodical_writer import Spending
from rra.application.services.periodical_desk import PeriodicalRejected, Step
from rra.application.usecases.imply_meaning import ImplyMeaning
from rra.domain.models.periodical_content import Highlight, MonthlyContent, NewsRow, Sentence
from rra.domain.rules import periodical_implied as rules
from rra.domain.rules.periodical_prompts import said_list
from tests import periodical_ai as A
from tests import periodicals as T
from tests.application.test_periodical_field_pages import studied, written
from tests.application.test_periodical_studies import desk, do

LINES = (
    "가상 노선은 점검 간격을 6일에서 9일로 늘렸다.",
    "해외의 가상 노선은 점검을 사람 대신 기계에 맡겼다.",
    "가상 역은 승강장 문의 점검 방식을 바꾸었다.",
)


def an_issue():
    news = [T.news(n, text) for n, text in enumerate(LINES, 1)]
    rows = [
        NewsRow(id=f"r{n}", title=Sentence(text="점검", sources=[f"n{n}"]),
                body=[Sentence(text=text, sources=[f"n{n}"])])
        for n, text in enumerate(LINES, 1)
    ]  # fmt: skip
    twin = Highlight(id="h1", body=[Sentence(text=f"{LINES[0]} 그렇다.", sources=["n1"])])
    return T.issue("monthly", items=news, content=MonthlyContent(news=rows, highlights=[twin]))


def said(**update) -> dict:
    base = {
        "title": "점검의 간격과 손이 함께 바뀐다",
        "facts": [{"id": "f1", "label": "국내"}, {"id": "f2", "label": "해외"}],
        "reading": "점검을 덜 자주 하는 길과 사람 손을 줄이는 길이 있다. 둘은 함께 쓸 수 있다.",
        "reason": "점검을 줄이는 두 길",
    }
    return {**base, **update}


async def imply(*rows, lead="점검이 바뀌고 있다.", again=None):
    cfg = studied()
    answers = [{"lead": lead, "point": "점검이 달라진다.", "rows": list(rows)}]
    answers.append(again or answers[0])
    llm = A.ScriptedLLM(*(json.dumps(a, ensure_ascii=False) for a in answers))
    maker = ImplyMeaning(llm, "지시", A.writer(llm).ask, cfg)
    return await maker.imply(an_issue(), spending=Spending()), llm


def test_facts_are_the_lines_of_this_issue():
    known = rules.lines(an_issue().content)
    assert [x.text for x in known.values()] == list(LINES)  # 제목 조각과 되풀이한 글은 뺀다
    shown = said_list({k: (x.text, x.sources) for k, x in known.items()}, an_issue().known)
    assert shown.splitlines()[0].startswith("f1 (") and LINES[0] in shown


async def test_a_choice_keeps_the_lines_as_they_are():
    got, llm = await imply(said())
    (one,) = got.rows
    assert [f.text.text for f in one.row.facts] == list(LINES[:2])
    assert [f.text.sources for f in one.row.facts] == [["n1"], ["n2"]]
    assert got.lead and got.point and not one.row.checked
    assert len(llm.prompts) == 2  # 모자라면 한 번만 더 묻는다


@pytest.mark.parametrize(
    "bad",
    [
        {"facts": [{"id": "f1"}, {"id": "f1"}]},
        {"facts": [{"id": "f1"}, {"id": "f99"}]},
        {"title": ""},
        {"reading": "한 문장뿐이다."},
        {"reading": "점검은 12일까지 늘릴 수 있다. 둘은 함께 쓸 수 있다."},
        {"reading": "우리 연구원은 이를 살펴야 한다. 둘은 함께 쓸 수 있다."},
        {"reading": "둘은 함께 쓸 수 있다. 큰 효과가 기대된다."},
        {"reading": "지어낸협회에 따르면 점검이 준다. 둘은 함께 쓸 수 있다."},
    ],
)
async def test_what_the_facts_do_not_say_is_dropped(bad):
    got, _ = await imply(said(**bad), said())
    assert len(got.rows) == 1 and got.rows[0].row.title == said()["title"]


async def test_a_lead_with_a_number_and_a_repeated_pair_are_dropped():
    got, _ = await imply(said(), said(title="같은 두 사실을 묶었다"), lead="점검이 9일로 늘었다.")
    assert got.lead == "" and len(got.rows) == 1


async def test_two_lines_from_one_story_are_not_enough():
    row = rules.row_from(said(), rules.lines(an_issue().content), 1).row
    same = row.facts[1].model_copy(
        update={"text": row.facts[1].text.model_copy(update={"sources": ["n1"]})}
    )
    assert not list(rules.wrong(row))
    assert list(rules.wrong(row.model_copy(update={"facts": [row.facts[0], same]})))


# ── 담당자의 고르기 ───────────────────────────────────────
async def test_choices_go_to_the_page_and_wait_for_a_person():
    d = desk()
    i = await written(d, "monthly")
    with pytest.raises(PeriodicalRejected) as e:
        d.pick_implied(T.OWNER, i.id, base_version=i.version, picks=["i1", "i2"])
    assert e.value.code == "no_implied"
    await do(d, i.id, "implied")
    now = d.get(i.id)
    assert now.content == i.content  # 찾기는 호를 바꾸지 않는다
    seen = d.implied(now)
    assert len(seen.found.rows) == 3 and all(ok for ok, _ in seen.notes.values())
    for wrong in (["i1"], ["i1", "i1"], ["i1", "i9"]):
        with pytest.raises(PeriodicalRejected):
            d.pick_implied(T.OWNER, i.id, base_version=now.version, picks=wrong)
    now = d.pick_implied(T.OWNER, i.id, base_version=now.version, picks=["i2", "i1", "i3"])
    own = now.content.implications
    assert [r.id for r in own.rows] == ["r1", "r2", "r3"] and own.lead
    assert not any(r.checked for r in own.rows) and set(d.implied(now).picked) == {"i1", "i2", "i3"}
    waiting = {p.slot for p in (await d.check(i.id)).problems}
    assert {"implications.r1", "implications.r2", "implications.r3"} <= waiting

    # 고친 글과 확인은 다시 골라도 남는다
    now = d.confirm(T.OWNER, i.id, "implications.r2", base_version=now.version, checked=True)
    now = d.pick_implied(T.OWNER, i.id, base_version=now.version, picks=["i1", "i3"])
    assert [r.checked for r in now.content.implications.rows] == [True, False]


async def test_a_line_that_changed_may_not_be_picked():
    d = desk()
    i = await written(d, "monthly")
    await do(d, i.id, "implied")
    now = d.get(i.id)
    line = d.implied(now).found.rows[0].row.facts[0].text.text
    changed = now.content.model_dump_json().replace(line, "바뀐 글이다.")
    content = MonthlyContent.model_validate_json(changed)
    now = d.store.save(now.model_copy(update={"content": content}), base_version=now.version)
    notes = d.implied(now).notes
    gone = [k for k, (ok, _) in notes.items() if not ok]
    assert gone and rules.GONE in notes[gone[0]][1]
    other = next(k for k in notes if k != gone[0])
    with pytest.raises(PeriodicalRejected) as e:
        d.pick_implied(T.OWNER, i.id, base_version=now.version, picks=[gone[0], other])
    assert str(e.value) == rules.CHANGED


async def test_the_first_ones_and_no_weekly():
    d = desk()
    i = await written(d, "monthly")
    assert d.pick_first_implied(T.OWNER, i.id) == 0
    await do(d, i.id, "implied")
    assert d.pick_first_implied(T.OWNER, i.id) == 3
    week = await written(d, "weekly")
    with pytest.raises(PeriodicalRejected) as e:
        await d.do(T.OWNER, week.id, Step("implied"))
    assert e.value.code == "kind" and d.implied(d.get(week.id)) is None
