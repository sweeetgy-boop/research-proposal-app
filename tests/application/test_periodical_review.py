"""다 만든 호 살펴보기 (ADR 0153) — 건수에는 글이 없고, 걸린 것·고친 칸·빈 칸이 표에 있다."""

from __future__ import annotations

from datetime import date

import pytest

from rra.application.ports.periodical_store import PeriodicalNotFound
from rra.application.services.periodical_desk import Step
from rra.application.services.periodical_review import PeriodicalReview
from rra.domain.models.periodical import Fit
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_review as rules
from tests.periodicals import OWNER, desk, ready, shape  # noqa: F401

pytestmark = pytest.mark.usefixtures("shape")
KINDS = pytest.mark.parametrize("kind", ["weekly", "monthly"])


def section(found, title: str):
    return next(s for s in found.review.sections if s.title.startswith(title))


async def looked(d, issue_id, against=""):
    return await PeriodicalReview(d, lambda pdf: []).run(issue_id, against)


@KINDS
async def test_a_finished_issue_has_nothing_to_fix_and_the_screen_shows_no_words(kind):
    d = desk()
    i = await ready(d, kind)
    found = await looked(d, i.id)
    counts = found.review.counts
    assert all(v == ("0",) for k, v in counts.items() if k.startswith("검사"))
    assert counts["사람이 고친 칸"] == ("0",) and int(counts["글이 있는 칸"][0]) > 5
    said = str(counts)
    words = [t for _, t, _ in layout.sentences_of(i.content) if len(t) > 3]
    words += [x.title for x in (*i.items, *i.studies)]
    assert words and not any(w in said for w in words)
    assert set(found.files) == {f"{i.id}.pdf", f"{i.id}.md"}
    assert section(found, "단계마다").rows[0][0] == "자료 찾기와 요약"


async def test_hand_edits_are_shown_side_by_side():
    d = desk()
    i = await ready(d)
    content = i.content.model_copy(deep=True)
    was, content.lead.title.text = content.lead.title.text, "담당자가 고친 가상의 제목"
    d.edit(OWNER, i.id, base_version=i.version, content=content)
    found = await looked(d, i.id)
    assert found.review.counts["사람이 고친 칸"] == ("1",)
    assert section(found, "사람이 고친").rows == (
        ("핵심 기사 제목", "고침", was, "담당자가 고친 가상의 제목"),
    )


async def test_an_emptied_part_is_an_empty_cell():
    d = desk()
    i = await ready(d)
    before = rules.cells(i)
    content = i.content.model_copy(deep=True)
    content.lead.body = []
    i = d.edit(OWNER, i.id, base_version=i.version, content=content)
    assert before["lead.body"][1] > 0 and rules.cells(i)["lead.body"] == ("핵심 기사 글", 0)


async def test_two_issues_side_by_side():
    d = desk()
    old = await ready(d, day=date(2027, 1, 5))
    new = await ready(d, day=date(2027, 1, 12))
    found = await looked(d, new.id, old.id)
    assert all(len(v) == 2 for v in found.review.counts.values())
    sizes = section(found, "칸마다")
    assert sizes.columns == ("칸", "2027년 1월 2주", "2027년 1월 1주")
    assert set(found.files) == {f"{new.id}.pdf", f"{old.id}.pdf", f"{new.id}.md"}


async def test_an_issue_from_before_the_record_says_it_cannot_be_compared():
    d = desk()
    i = await ready(d)
    d.records._book._trails.clear()
    found = await looked(d, i.id)
    assert found.review.counts["사람이 고친 칸"] == ("기록 없음",)
    assert rules.NO_TRAIL in found.files[f"{i.id}.md"].decode()


async def test_a_study_of_another_technology_or_time_is_told():
    d = desk()
    i = await ready(d)
    if not i.studies:
        return  # 종전 모양에는 연구 칸이 없다
    odd = [
        s.model_copy(
            update={
                "study": s.study.model_copy(update={"fit": Fit(same=False, why="다른 기술")}),
                "published": s.published.model_copy(update={"value": date(2020, 1, 1)}),
            }
        )
        if s.study.kind == "paper"
        else s
        for s in i.studies
    ]
    codes = {p.code for p in rules.study_problems(i.model_copy(update={"studies": odd}))}
    assert codes == {"old", "unfit"}


async def test_an_issue_without_words_and_a_missing_one():
    d = desk()
    i, _ = d.open(OWNER, "weekly", date(2027, 1, 5))
    await d.do(OWNER, i.id, Step("find"))
    assert (await looked(d, i.id)).review.counts["찍힌 쪽"] == ("0",)
    with pytest.raises(PeriodicalNotFound):
        await looked(d, "weekly-20300107")


def test_a_bar_in_the_words_does_not_break_the_table():
    one = rules.Section("표", ("가", "나"), (("a|b", "c\nd"),))
    text = rules.markdown("제목", rules.Review({}, [one]))
    assert "| a\\|b | c d |" in text
