"""사람이 고친 글은 AI 가 다시 일해도 그대로다 — 두 모양의 주간·월간에서, 가짜로 (ADR 0147·0152)."""

import pytest

from rra.application.services.periodical_desk import PeriodicalRejected, Step
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_layout as layout
from tests import periodicals as T
from tests.periodicals import shape  # noqa: F401

pytestmark = [
    pytest.mark.usefixtures("shape"),
    pytest.mark.parametrize("kind", ["weekly", "monthly"]),
]
MINE = "사람이 고친 글: "


def by_hand(issue) -> list[str]:
    """사람의 손이 닿은 글, 실린 차례대로."""
    return [s.text for s in _sentences(issue.content) if s.text.startswith(MINE)]


def _sentences(content):
    """문장 모델 모두 — 새 칸이 생겨도 빠지지 않게 모델을 훑는다."""
    from pydantic import BaseModel

    from rra.domain.models.periodical_content import Sentence

    if isinstance(content, Sentence):
        yield content
    elif isinstance(content, BaseModel):
        for name in type(content).model_fields:
            yield from _sentences(getattr(content, name))
    elif isinstance(content, list | tuple):
        for x in content:
            yield from _sentences(x)


async def rewritten(kind):
    """AI 가 쓴 글의 모든 문장에 사람의 손이 닿은 호."""
    d = T.desk()
    i = await T.ready(d, kind)
    mine = i.content.model_copy(deep=True)
    n = 0
    for s in _sentences(mine):
        if s.text and s.sources:
            s.text, n = f"{MINE}{s.text}", n + 1
    assert n > 10
    i = d.edit(T.OWNER, i.id, base_version=i.version, content=mine)
    assert len(by_hand(i)) == n
    return d, i


async def test_no_step_of_the_ai_changes_what_a_person_wrote(kind):
    d, i = await rewritten(kind)
    was = by_hand(i)
    with pytest.raises(PeriodicalRejected) as no:
        d.start(T.OWNER, i.id, Step("write"))
    assert no.value.code == "hand_written"
    steps = ["find", "topics", "paint"]
    if fields.by_ai(i):
        steps += ["studies", *(["implied"] if kind == "monthly" else [])]
    if kind == "monthly":
        steps.append("plan")
    for step in steps:
        if step == "paint":
            now = d.get(i.id)
            topic = T.CoverChange(topic=now.cover.topics[0].id)
            d.set_cover(T.OWNER, i.id, base_version=now.version, change=topic)
        slot = d.seats(d.get(i.id))[0].slot if step == "studies" else ""  # 한 자리를 다시 찾는다
        job = await d.do(T.OWNER, i.id, Step(step, slot=slot))
        assert job.status == "done", (step, job.message)
        assert by_hand(d.get(i.id)) == was, step
    if fields.by_ai(i):  # 다시 찾은 자리의 글을 쓰라고 해도
        job = await d.do(T.OWNER, i.id, Step("study_text"))
        assert by_hand(d.get(i.id)) == was, job.message


async def test_a_chosen_rewrite_keeps_the_draft_that_was_edited(kind):
    """담당자가 [새로 쓰기]를 고른 때만 바뀌고, 고친 글이 든 초안은 따로 남는다."""
    d, i = await rewritten(kind)
    job = await d.do(T.OWNER, i.id, Step("write", replace=True))
    assert job.status == "done", job.message
    assert d.store.draft(i.id, i.version).content == i.content


async def test_the_shape_of_an_issue_never_follows_the_switch(kind, monkeypatch):
    """스위치를 바꿔도 이미 있는 호의 모양은 그대로다 — 다시 찾고 다시 써도."""
    d = T.desk()
    i = await T.ready(d, kind)
    was, before = i.layout, layout.sheet(i, d.settings)
    raw = d.settings.field_pages
    turned = raw.model_copy(update={"research": not raw.research})
    d.settings = d.settings.model_copy(update={"field_pages": turned})
    again, made = d.open(T.OWNER, kind, i.period.start)
    assert not made and again == d.get(i.id) and again.layout == was
    assert layout.sheet(again, d.settings) == before
    assert (await d.do(T.OWNER, i.id, Step("find"))).status == "done"
    assert d.get(i.id).layout == was
