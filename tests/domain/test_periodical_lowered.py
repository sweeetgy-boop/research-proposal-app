"""쪽 맞추기는 사람 글을 건드리지 않고, 내린 글은 되돌릴 수 있다 (ADR 0147). 글은 지어낸 것이다."""

from pydantic import BaseModel

from rra.domain.models.periodical import Overflow
from rra.domain.models.periodical_content import Sentence
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_lowered as lowered
from rra.domain.rules import periodical_month_fit as fit
from rra.domain.rules import periodical_month_parts as parts
from tests import periodical_full_month as full
from tests.periodical_sample import month

PAGES = [Overflow(slot=f"page.{n}") for n in range(2, 9)]


def sentences(x):
    """내용의 문장 모두 — 그 자리의 것 그대로(고칠 수 있게)."""
    if isinstance(x, Sentence):
        return [x]
    if isinstance(x, BaseModel):
        x = [getattr(x, name) for name in type(x).model_fields]
    return [s for y in x for s in sentences(y)] if isinstance(x, list) else []


def told_apart(content):
    """글마다 다르게 — 어느 것이 내려갔는지 알 수 있게."""
    for n, s in enumerate(sentences(content)):
        s.text = f"{s.text} {n}"
    return content


def shortest(content):
    while (less := fit.lighter(content, PAGES)) is not None:
        content = less
    return content


def by_person(content):
    return sorted(s.text for s in sentences(content) if s.by == "person")


def test_what_a_person_wrote_never_comes_down():
    for whole in (told_apart(full.content()), told_apart(month(5))):
        for part in range(3):
            mine = whole.model_copy(deep=True, update={"hand_edited": True})
            for n, s in enumerate(sentences(mine)):
                if n % 3 == part:
                    s.by = "person"
            before = by_person(mine)
            less = shortest(mine)
            assert by_person(less) == before
            assert len(less.deep.diagrams) == len(mine.deep.diagrams)
            assert len(less.proposals) == len(mine.proposals)
    # 모두 사람 글이면 덜 것이 없다 — 넘친 칸은 점검이 알린다
    for s in sentences(mine):
        s.by = "person"
    assert fit.lighter(mine, PAGES) is None


def test_every_piece_that_came_down_goes_back_to_its_place():
    for whole in (told_apart(full.content()), told_apart(month(5))):
        less = shortest(whole)
        gone = lowered.pieces(whole, less)
        assert len(gone) > 20 and all(lowered.text_of(x) for x in gone)
        now = less
        for x in gone:
            now = lowered.put_back(now, x)
        assert {s.text for s in sentences(now)} == {
            s.text for s in sentences(whole)
        }
        same = lambda c: [[s.text for s in p.basis] for p in c.proposals]  # noqa: E731
        assert same(now) == same(whole) and now.flow == whole.flow and now.deep == whole.deep
        assert lowered.pieces(whole, whole) == []
        assert {x.slot for x in gone} - layout.slots(less).keys() <= {*lowered.ROWS, "flow"}


def test_a_piece_whose_place_is_gone_is_refused_and_a_confirmation_is_undone():
    whole = told_apart(full.content())
    gone = lowered.pieces(whole, shortest(whole))
    less = shortest(whole)
    basis = next(x for x in gone if x.slot.startswith("proposals."))
    for p in less.proposals:
        p.checked = True
    key = basis.slot.partition(".")[2]
    back = lowered.put_back(less, basis)
    assert [p.checked for p in back.proposals] == [p.id != key for p in less.proposals]
    left = less.model_copy(update={"proposals": []})
    assert lowered.put_back(left, basis) is None
    said = next(x for x in gone if x.slot == "insights")
    less.insights_checked = True
    assert not lowered.put_back(less, said).insights_checked


def test_only_the_rewritten_parts_forget_what_came_down():
    whole = told_apart(full.content())
    gone = lowered.pieces(whole, shortest(whole))
    kept = lowered.carried(gone, gone[:1], [parts.FLOW])
    assert {x.slot.partition(".")[0] for x in kept[:-1]} == {"flow"} and len(kept) > 2
    assert [x.id for x in kept] == [f"l{n}" for n in range(1, len(kept) + 1)]
