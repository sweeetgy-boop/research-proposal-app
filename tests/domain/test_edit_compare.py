"""견주는 AI 에 물을 것과 답 얹기 (ADR 0145) — 의심만 지우고, 버린 것과 확실한 표시는 그대로다."""

from __future__ import annotations

from pathlib import Path

from rra.domain.models.edit_doc import EditAllow, EditParagraph, EditRun, RewriteAction
from rra.domain.rules import edit_compare, report_compare
from rra.domain.rules import edit_rewrite as rules
from rra.domain.rules.report_checks import Doubt

ANY = RewriteAction(label="고치기", prompt="고친다", min_ratio=0.0, max_ratio=5.0)
ALLOW = EditAllow(blocks=["paragraph"], bold=True, max_blocks=10, max_chars=400)
BEFORE = "주말에만 창구를 연다. 점검은 월 1회 한다."


def assessed(after, before=BEFORE, cell=(), grounds=(), ask=""):
    src = rules.Source(id="s1:a:0", text=before, grounds=grounds)
    return [src], rules.assess(
        {0: [after]},
        [src],
        [EditParagraph(id=src.id, runs=[EditRun(text=before)])],
        allow=ALLOW,
        action=ANY,
        room=9,
        max_pieces=4,
        mark="m",
        cell_texts=cell,
        instruction=ask,
    )


def settled(after, answers, **kw):
    srcs, found = assessed(after, **kw)
    asked = edit_compare.questions(found, srcs, kw.get("cell", ()))
    got = None if answers is None else {i: answers.get(i, []) for i in range(len(asked))}
    edit_compare.settle(found, asked, got, srcs)
    return found.changes[0], asked


def codes(change):
    return [n.code for n in change.notices]


def test_only_changed_sentences_are_asked_and_the_whole_once():
    _, asked = settled("주말에 창구를 연다. 점검은 월 1회 한다.", {})
    assert [(q.sentence, q.whole) for q in asked] == [(0, False), (None, True)]
    assert "limit_changed" in asked[0].item.look and "whole" in asked[1].item.look
    assert asked[0].item.evidence == (("p1:text", BEFORE),)
    _, asked = settled("주말에 창구를 연다.", {})
    assert [(q.sentence, q.whole) for q in asked] == [(0, True)]  # 한 문장이면 한 번에 묻는다


def test_same_text_is_not_asked():
    srcs, found = assessed(BEFORE)
    assert edit_compare.questions(found, srcs) == []


def test_other_text_goes_along_only_when_its_words_came_in():
    cell = ("점검 대상은 역 7곳이다.", "식당은 닫는다.")
    _, asked = settled("역 7곳의 점검은 월 1회 한다.", {}, cell=cell)
    assert [k for k, _ in asked[0].item.evidence] == ["p1:text", "p1:cell"]
    _, asked = settled("점검은 한 달에 한 번 한다.", {}, cell=cell)
    assert [k for k, _ in asked[0].item.evidence] == ["p1:text"]


def test_same_meaning_clears_the_doubts():
    change, _ = settled("주말에만 창구 문을 연다. 점검은 월 1회 한다.", {})
    assert codes(change) == []


def test_facts_stay_whatever_the_ai_says():
    change, _ = settled("주말에만 창구를 연다. 점검은 주 1회 한다.", {})
    assert "unit" in codes(change)
    change, _ = settled("주말에만 창구를 연다.", {})
    assert "number_lost" in codes(change)


def test_dropped_sentence_is_never_brought_back():
    srcs, found = assessed("주말에만 창구를 연다. 손님이 40% 늘었다.")
    asked = edit_compare.questions(found, srcs)
    assert all("40%" not in q.item.sentence for q in asked)
    edit_compare.settle(found, asked, {i: [] for i in range(len(asked))}, srcs)
    assert [d.reason for d in found.changes[0].dropped] == ["number"]
    assert "sentence_dropped" in codes(found.changes[0])


def test_the_ai_cannot_drop_a_sentence():
    said = {0: [Doubt("ai_part", "주말에", "주말에만", "한정이 다릅니다.")]}
    change, _ = settled("주말에 창구를 연다. 점검은 월 1회 한다.", said)
    assert change.state == "changed" and not change.dropped
    (n,) = [n for n in change.notices if n.code == "ai_part"]
    assert (n.spots[0].before, n.spots[0].after) == ("주말에만", "주말에")
    assert "limit_changed" in codes(change)  # 규칙의 의심도 남는다


def test_difference_without_a_place_shows_the_nearest_sentence():
    said = {0: [Doubt("ai_target", "", "", "대상이 다릅니다.")]}
    change, _ = settled("주말에 창구를 연다. 점검은 월 1회 한다.", said)
    (n,) = [n for n in change.notices if n.code == "ai_target"]
    assert n.spots[0].before == "주말에만 창구를 연다."
    assert n.spots[0].after == "주말에 창구를 연다."


def test_no_answer_shows_every_doubt_and_says_so():
    srcs, found = assessed("주말에 창구를 연다. 점검은 월 1회 한다.")
    asked = edit_compare.questions(found, srcs)
    edit_compare.settle(found, asked, {}, srcs)
    assert {"limit_changed", "not_compared"} <= set(codes(found.changes[0]))


def test_turned_off_shows_every_doubt_without_saying_so():
    change, _ = settled("주말에 창구를 연다. 점검은 월 1회 한다.", None)
    assert "limit_changed" in codes(change) and "not_compared" not in codes(change)


def test_words_the_user_gave_are_not_told_twice():
    said = {0: [Doubt("ai_new", "드론으로", "", "없는 내용입니다.")]}
    change, _ = settled("드론으로 점검을 월 1회 한다.", said, ask="드론으로 한다고 써 줘")
    assert "from_instruction" in codes(change) and "ai_new" not in codes(change)


def test_kinds_and_the_prompt_say_the_same():
    text = Path("src/rra/adapters/llm/prompts/edit_compare.md").read_text("utf-8")
    assert all(f"`{k}`:" in text for k in edit_compare.KINDS)
    assert set(edit_compare.LOOK_FOR.values()) <= set(edit_compare.KINDS)
    assert all(m.endswith(".") and "AI" not in m for m in edit_compare.KINDS.values())


def test_reading_an_answer_with_own_words():
    item = report_compare.Item("주말에 창구를 연다.", (("p1:text", BEFORE),))
    row = {"kind": "part", "mine": "주말에 창구", "quote": "주말에만"}
    data = {"answers": [{"s": "s1", "found": [row]}]}
    (d,) = report_compare.read(data, [item], edit_compare.KINDS, own=True)[0]
    assert (d.code, d.mine, d.theirs) == ("ai_part", "주말에 창구", "주말에만")
    assert report_compare.read(data, [item])[0][0].mine == ""  # 연구보고서는 읽지 않는다
    row["mine"] = "없는 말"  # 그 문장에 없는 구절은 보이지 않는다
    assert report_compare.read(data, [item], edit_compare.KINDS, own=True)[0][0].mine == ""
    row["kind"] = "target"  # 편집 화면에만 있는 갈래
    assert report_compare.read(data, [item]) is None
