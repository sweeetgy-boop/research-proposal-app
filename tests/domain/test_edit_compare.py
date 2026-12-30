"""견주는 AI 에 물을 것과 답 얹기 (ADR 0145·0148) — 의심만 지우고 확실한 표시는 그대로다."""

from __future__ import annotations

from pathlib import Path

import pytest

from rra.domain.models.edit_doc import EditAllow, EditParagraph, EditRun, RewriteAction
from rra.domain.rules import edit_compare, edit_levels, report_compare
from rra.domain.rules import edit_rewrite as rules
from rra.domain.rules.edit_compare import KINDS, Compared, Found
from rra.domain.rules.edit_marks import Mark

SAME = Compared(same=frozenset(KINDS))  # 모두 따져 보고 같다고 한 답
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


def said_of(*found, same=()):
    return Compared(tuple(found), frozenset(same))


def settled(after, answers, **kw):
    srcs, found = assessed(after, **kw)
    asked = edit_compare.questions(found, srcs, kw.get("cell", ()))
    got = None if answers is None else {i: answers.get(i, SAME) for i in range(len(asked))}
    edit_compare.settle(found, asked, got, srcs, kw.get("cell", ()))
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
    edit_compare.settle(found, asked, {i: SAME for i in range(len(asked))}, srcs)
    assert [d.reason for d in found.changes[0].dropped] == ["number"]
    assert "sentence_dropped" in codes(found.changes[0])


def test_the_ai_cannot_drop_a_sentence():
    said = {0: said_of(Found("part", "주말에", "주말에만"))}
    change, _ = settled("주말에 창구를 연다. 점검은 월 1회 한다.", said)
    assert change.state == "changed" and not change.dropped
    (n,) = [n for n in change.notices if n.code == "ai_part"]
    assert (n.code, n.level) == ("ai_part", "warn")
    assert (n.spots[0].before, n.spots[0].after) == ("주말에만", "주말에")
    assert "limit_changed" in codes(change)  # 규칙의 의심도 남는다


def test_guarded_doubt_stays_until_the_ai_says_that_kind_is_the_same():
    before, after = "비가 오면 창을 닫는다.", "비가 오면 창을 닫을 예정이다."
    change, _ = settled(after, {0: said_of()}, before=before)  # 말이 없으면 따져 보지 않은 것이다
    assert codes(change) == ["now_to_plan"]
    change, _ = settled(after, {0: said_of(same=["force"])}, before=before)
    assert codes(change) == []
    change, _ = settled(after, {0: said_of(Found("force", "닫을", "닫는다"))}, before=before)
    assert codes(change) == ["now_to_plan", "ai_force"]  # 다르다는 답은 의심을 지우지 않는다


def test_every_number_and_direction_doubt_needs_its_own_word():
    for code in ("number_order", "direction_changed", "bound_changed", "negation_changed"):
        doubt = Mark(code, False, (), "원문", "고친 글")
        kind = edit_compare.LOOK_FOR[code]
        assert edit_compare.guarded(doubt), code
        assert not said_of().clears(doubt) and not said_of(Found(kind, "말", "글")).clears(doubt)
        assert said_of(same=[kind]).clears(doubt)
    assert {"pair", "unit", "converse"} <= edit_levels.CONFIRMED


def test_a_faint_answer_clears_only_the_place_it_points_at():
    before, after = "창고 벽을 칠한다. 문은 둔다.", "창고 담을 직접 칠한다. 문은 둔다."
    change, _ = settled(after, {0: said_of(Found("decor", "직접"))}, before=before)
    assert [(n.code, n.level) for n in change.notices] == [
        ("swapped_words", "warn"),
        ("ai_decor", "faint"),
    ]
    said = {0: said_of(Found("decor", "직접"), same=["target"])}
    assert codes(settled(after, said, before=before)[0]) == ["ai_decor"]
    after = "창고 담을 칠한다. 문은 둔다."  # 규칙이 바뀐 말이라고 의심한 자리의 "결" 은 경고다
    change, _ = settled(after, {0: said_of(Found("nuance", "담을", "벽을"))}, before=before)
    assert codes(change) == ["ai_target"]


@pytest.mark.parametrize(
    ("before", "after", "gone"),
    [
        ("점검 뒤에 불을 켠다. 점검은 낮에 한다.", "불을 켠다. 점검은 낮에 한다.", "점검 뒤에"),
        ("눈이 오면 길을 쓴다. 눈이 많이 온다.", "길을 쓴다. 눈이 많이 온다.", "눈이 오면"),
        ("가람시청이 도면을 본다. 가람시청은 넓다.", "도면을 본다. 가람시청은 넓다.", "가람시청이"),
    ],
)  # fmt: skip
def test_a_lost_condition_is_not_hidden_by_its_words_elsewhere(before, after, gone):
    whole = len(settled(after, {}, before=before)[1]) - 1
    for kind in ("lost", "omitted"):
        change, _ = settled(after, {whole: said_of(Found(kind, "", gone))}, before=before)
        assert "ai_lost" in codes(change), kind
    kept = {whole: said_of(Found("lost", "", gone))}
    assert "ai_lost" not in codes(settled("다시 적는다. " + before, kept, before=before)[0])


def test_unusable_answer_keeps_the_doubts_and_says_so():
    after = "주말에만 매표 창구를 연다. 점검은 월 1회 한다."
    change, _ = settled(after, {0: Compared(sound=False)})
    assert {"not_compared"} < set(codes(change)) and all(n.level == "warn" for n in change.notices)


def test_added_word_without_a_place_shows_the_nearest_sentence():
    said = {0: said_of(Found("decor", "직접"))}
    change, _ = settled("주말에만 창구를 직접 연다. 점검은 월 1회 한다.", said)
    (n,) = change.notices
    assert (n.code, n.level) == ("ai_decor", "faint")
    assert (n.spots[0].before, n.spots[0].after) == ("주말에만 창구를 연다.", "직접")


def test_a_new_thing_called_a_flourish_is_a_warning():
    said = {0: said_of(Found("decor", "드론으로"))}
    change, _ = settled("주말에만 드론으로 창구를 연다. 점검은 월 1회 한다.", said)
    assert [(n.code, n.level) for n in change.notices] == [("ai_new", "warn")]


def test_dropped_words_are_read_from_the_whole_only():
    after = "창구를 주말에만 연다. 월 1회 점검한다."
    gone = said_of(Found("omitted", "", "점검은"))
    _, asked = settled(after, {})
    whole = next(i for i, q in enumerate(asked) if q.whole)
    assert codes(settled(after, {0: gone})[0]) == []
    assert codes(settled(after, {whole: gone})[0]) == []  # 그 말이 고친 글에 있다
    after = "창구를 연다. 월 1회 점검한다."
    change, _ = settled(after, {2: said_of(Found("omitted", "", "주말에만"))})
    assert ("ai_lost", "warn") in [
        (n.code, n.level) for n in change.notices
    ]  # 한정은 군말이 아니다


def test_warnings_come_first():
    found = [Found("decor", "직접"), Found("target", "문을", "창구를")]
    change, _ = settled("주말에만 문을 직접 연다. 점검은 월 1회 한다.", {0: said_of(*found)})
    assert [n.level for n in change.notices] == ["warn", "faint"]


def test_no_answer_shows_every_doubt_and_says_so():
    srcs, found = assessed("주말에 창구를 연다. 점검은 월 1회 한다.")
    asked = edit_compare.questions(found, srcs)
    edit_compare.settle(found, asked, {}, srcs)
    assert {"limit_changed", "not_compared"} <= set(codes(found.changes[0]))


def test_turned_off_shows_every_doubt_without_saying_so():
    change, _ = settled("주말에 창구를 연다. 점검은 월 1회 한다.", None)
    assert "limit_changed" in codes(change) and "not_compared" not in codes(change)


def test_words_the_user_gave_are_not_told_twice():
    said = {0: said_of(Found("new", "드론으로"))}
    change, _ = settled("드론으로 점검을 월 1회 한다.", said, ask="드론으로 한다고 써 줘")
    assert "from_instruction" in codes(change) and "ai_new" not in codes(change)


def test_kinds_and_the_prompt_say_the_same():
    text = Path("src/rra/adapters/llm/prompts/edit_compare.md").read_text("utf-8")
    assert all(f"`{k}`:" in text for k in KINDS)
    assert set(edit_compare.LOOK_FOR.values()) <= {*KINDS, "rest"} and "`rest`" in text
    assert all(m.endswith(".") and "AI" not in m for m in KINDS.values())
    assert set(KINDS) >= edit_levels.CONFIRMED


ITEM = report_compare.Item(
    "주말에 창구를 연다.", (("p1:text", BEFORE), ("p1:cell", "식당은 매일 연다."))
)


def read(*rows, same=()):
    data = {"answers": [{"s": "s1", "same": list(same), "found": list(rows)}]}
    return edit_compare.read(data, [ITEM])[0]


def test_reading_an_answer():
    got = read({"kind": "part", "mine": "주말에", "quote": "주말에만"}, same=["bound", "없는갈래"])
    assert got == Compared((Found("part", "주말에", "주말에만"),), frozenset({"bound"}))
    assert read({"kind": "new", "mine": "창구", "quote": ""}).found == (Found("new", "창구"),)


def test_place_that_is_not_in_the_text_makes_the_answer_unusable():
    for row in (
        {"kind": "part", "mine": "없는 말", "quote": "주말에만"},
        {"kind": "part", "mine": "주말에", "quote": "없는 말"},
        {"kind": "part", "mine": "주말에", "quote": ""},
        {"kind": "모름", "mine": "주말에", "quote": "주말에만"},
        {"kind": ["part"], "mine": "주말에", "quote": "주말에만"},
        "말",
    ):
        got = read(row)
        assert got.found == () and not got.sound, row


def test_a_word_that_was_there_is_not_a_flourish():
    assert not read({"kind": "decor", "mine": "창구를 연다", "quote": ""}).sound
    item = report_compare.Item("주말에 창구를 활짝 연다.", (("p1:text", BEFORE),))
    data = {"answers": [{"s": "s1", "found": [{"kind": "decor", "mine": "활짝", "quote": ""}]}]}
    assert edit_compare.read(data, [item])[0].sound


def test_words_missing_from_another_text_are_not_missing():
    """함께 준 다른 글은 원래 고친 글에 없다 — 틀린 답이 아니라 볼 것이 없는 답이다."""
    assert read({"kind": "omitted", "mine": "", "quote": "식당은"}) == Compared()


def test_one_letter_word_is_a_place():
    item = report_compare.Item("창구를 꼭 연다.", (("p1:text", BEFORE),))
    data = {"answers": [{"s": "s1", "found": [{"kind": "decor", "mine": "꼭", "quote": "연다"}]}]}
    assert edit_compare.read(data, [item])[0].found == (Found("decor", "꼭", "연다"),)


def test_not_an_answer():
    assert edit_compare.read({"answers": "말"}, [ITEM]) is None
    assert edit_compare.read({"answers": [{"s": "s9", "found": []}]}, [ITEM]) is None
    assert edit_compare.read([], [ITEM]) is None
