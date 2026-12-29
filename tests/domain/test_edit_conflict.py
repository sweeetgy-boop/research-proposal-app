"""편집 화면의 번호·충돌 규칙 (ADR 0132)."""

from __future__ import annotations

from rra.domain.models.edit_doc import EditCell, EditMemo, EditParagraph, EditRun
from rra.domain.rules import edit_conflict as rules
from rra.domain.rules.edit_conflict import Turn

NOW = "2026-12-29T09:00:00+00:00"


def blocks(text="글", id_="s1:purpose:0"):
    return [EditParagraph(id=id_, runs=[EditRun(text=text)])]


def write(memo, text, screen="a", seq=0):
    return rules.written(
        memo, {"purpose": blocks(text)}, version=1, now=NOW, screen=screen, seq=seq
    )


def test_other_screen_conflicts_even_on_the_same_version():
    memo = write(EditMemo(), "가", screen="a", seq=1)
    assert memo.rev == 1
    assert rules.judge(memo, base_rev=0, screen="b", seq=1) is Turn.CONFLICT
    assert rules.judge(memo, base_rev=1, screen="b", seq=1) is Turn.TAKE
    assert rules.judge(memo, base_rev=0) is Turn.CONFLICT
    assert rules.judge(memo, base_rev=9, screen="a", seq=2) is Turn.CONFLICT  # 앞선 번호는 없다


def test_same_screen_may_retry_with_an_old_number():
    memo = write(write(EditMemo(), "가", seq=1), "나", seq=2)
    assert memo.rev == 2 and memo.screen_from == 0
    assert rules.judge(memo, base_rev=0, screen="a", seq=3) is Turn.TAKE
    assert rules.judge(memo, base_rev=2, screen="a", seq=2) is Turn.LATE


def test_same_screen_does_not_cover_another_screens_save():
    memo = write(EditMemo(), "가", screen="a", seq=1)
    memo = write(memo, "나", screen="b", seq=1)
    memo = write(memo, "다", screen="a", seq=2)  # a 가 2 를 받아 이어서 저장
    assert memo.screen_from == 2
    assert rules.judge(memo, base_rev=1, screen="a", seq=3) is Turn.CONFLICT


def test_same_content_keeps_the_number():
    memo = write(EditMemo(), "가")
    assert write(memo, "가").rev == memo.rev


def test_number_never_goes_back():
    memo = write(EditMemo(), "가")
    saved = rules.stored(memo, version=2, from_version=1, ids={}, now=NOW)
    assert saved.rev == 2 and saved.cells == {}
    assert rules.cleared(saved, 2).rev == 3
    assert rules.set_aside(saved, {}, 3).rev == 2  # 남길 글이 없으면 버전만


CELLS = {k: EditCell(key=k, title=t) for k, t in (("purpose", "목적"), ("method", "방법"))}


def said(memo):
    return [[(c.key, c.text) for c in x.cells] for x in memo.leftover]


def test_leftover_text_piles_up():
    memo = write(EditMemo(base_version=1), "남은 글")
    memo = rules.set_aside(memo, CELLS, 2)
    assert memo.cells == {} and memo.leftover[0].cells[0].title == "목적"
    memo = rules.set_aside(write(memo, "둘째 글"), CELLS, 3)
    assert said(memo) == [[("purpose", "둘째 글")], [("purpose", "남은 글")]]  # 새 것 먼저
    again = rules.set_aside(write(memo, "남은 글"), CELLS, 4)
    assert said(again) == said(memo)  # 이미 있는 글
    now = {"purpose": EditCell(key="purpose", blocks=blocks("셋째 글"))}
    assert said(rules.set_aside(write(memo, "셋째 글"), now, 4)) == said(memo)  # 지금 버전의 글


def test_full_pile_merges_the_oldest_and_loses_nothing():
    memo = EditMemo()
    for i in range(rules.MAX_LEFTOVER + 5):
        memo = rules.set_aside(write(memo, f"글 {i}"), CELLS, i)
    assert len(memo.leftover) == rules.MAX_LEFTOVER
    assert len({x.id for x in memo.leftover}) == rules.MAX_LEFTOVER
    every = [c.text for x in memo.leftover for c in x.cells]
    assert every == [f"글 {i}" for i in reversed(range(rules.MAX_LEFTOVER + 5))]
    assert [n.code for n in rules.notices(memo)] == ["leftover_many"]


def take(memo, text, key="method", saved="t"):
    return rules.taken_over(memo, {key: blocks(text)}, CELLS, 1, saved)


def test_old_screens_working_copy_does_not_wipe_mine():
    memo = write(EditMemo(), "내 글")
    memo = take(memo, "④ 의 글")
    assert list(memo.cells) == ["method"] and said(memo) == [[("purpose", "내 글")]]
    assert said(take(write(memo, "내 새 글"), "④ 의 다른 글", "purpose"))[0] == [
        ("purpose", "내 새 글")
    ]
    memo = take(memo, "④ 가 이어 쓴 글")  # ④ 가 제 글을 고친 것은 쌓지 않는다
    assert said(memo) == [[("purpose", "내 글")]]
    assert said(rules.dropped_outside(memo, CELLS, 1)) == said(memo)


def test_my_text_sent_back_by_the_old_screen_is_still_mine():
    """④ 가 불러온 편집 화면의 글을 함께 보낸 뒤, 다음에는 다른 칸만 보낸다."""
    both = {"purpose": blocks("내 글", "n:w0"), "method": blocks("④ 의 글")}
    memo = rules.taken_over(write(EditMemo(), "내 글"), both, CELLS, 1, "t")
    assert memo.outside == {"method": "④ 의 글"} and memo.leftover == []
    assert memo.cells["purpose"] == blocks("내 글")  # 번호·굵게도 내 것 그대로
    again = rules.taken_over(memo, both, CELLS, 1, "t")
    assert again.outside == memo.outside
    assert said(take(again, "④ 가 고친 글")) == [[("purpose", "내 글")]]
    assert said(rules.dropped_outside(again, CELLS, 1)) == [[("purpose", "내 글")]]


def test_text_of_the_old_screen_becomes_mine_once_i_change_it():
    memo = rules.taken_over(EditMemo(), {"purpose": blocks("④ 의 글")}, CELLS, 1, "t")
    assert write(memo, "④ 의 글").outside == {"purpose": "④ 의 글"}  # 그대로 다시 저장
    memo = write(memo, "내가 고친 글")
    assert memo.outside == {}
    memo = rules.taken_over(memo, {"purpose": blocks("내가 고친 글")}, CELLS, 1, "t")
    assert said(take(memo, "④ 의 다른 칸")) == [[("purpose", "내가 고친 글")]]


def test_bold_only_cell_survives_the_old_screen():
    now = {"purpose": EditCell(key="purpose", blocks=blocks("글"))}
    bold = [EditParagraph(id="s1:purpose:0", runs=[EditRun(text="글", bold=True)])]
    memo = rules.written(EditMemo(), {"purpose": bold}, version=1, now=NOW)
    memo = rules.taken_over(memo, {"method": blocks("④")}, now, 1, "t")
    assert set(memo.cells) == {"purpose", "method"} and memo.leftover == []


def test_clearing_only_what_was_asked():
    memo = rules.set_aside(write(EditMemo(), "하나"), CELLS, 1)
    memo = write(rules.set_aside(write(memo, "둘"), CELLS, 1), "쓰는 글")
    one = rules.cleared(memo, 1, what="leftover", entry=memo.leftover[0].id)
    assert said(one) == [[("purpose", "하나")]] and one.cells and one.rev == memo.rev + 1
    assert rules.cleared(memo, 1, what="leftover").leftover == []
    assert said(rules.cleared(memo, 1, what="working")) == said(memo)
    every = rules.cleared(memo, 1)
    assert (every.cells, every.leftover) == ({}, [])
