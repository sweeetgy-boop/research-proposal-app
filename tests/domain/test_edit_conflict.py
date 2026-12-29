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


def test_leftover_text_is_kept():
    memo = write(EditMemo(base_version=1), "남은 글")
    left = rules.set_aside(memo, {"purpose": EditCell(key="purpose", title="목적")}, 2)
    assert left.cells == {} and left.leftover is not None
    assert (left.leftover.cells[0].title, left.leftover.cells[0].text) == ("목적", "남은 글")


def test_moved_ids_change_only_the_version():
    cell = EditCell(key="purpose", blocks=blocks(id_="s2:purpose:0"))
    ids = rules.moved_ids([cell], 1, 2)
    assert ids == {"s1:purpose:0": "s2:purpose:0"}
    memo = rules.moved(write(EditMemo(), "가"), ids, 2)
    assert memo.cells["purpose"][0].id == "s2:purpose:0" and memo.rev == 1


def test_memo_reads_newer_files():
    memo = EditMemo.model_validate({"rev": 3, "something_new": 1})
    assert memo.rev == 3
