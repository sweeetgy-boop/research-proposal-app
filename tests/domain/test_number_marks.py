"""고르지 않은 숫자의 표시·안내 (ADR 0137) — 언제 붙고, 언제만 떼는가."""

from __future__ import annotations

import pytest

from rra.domain.models.final_report import Chapter, FinalReport, Paragraph, Section, TableBlock
from rra.domain.models.final_report_work import NumberConflict, ReportWork, SourceEntry
from rra.domain.rules import number_marks as nm
from rra.domain.rules import number_objects as no
from rra.domain.rules import number_target, report_status
from rra.domain.rules.report_notices import (
    NUMBER_DERIVED,
    NUMBER_LEFT,
    NUMBER_MOVED,
    NUMBER_OPEN,
    left_notices,
)
from tests.tools.report_docs import doc

ONE, TWO = {"source": "src1", "block": "b1"}, {"source": "src2", "block": "b1"}
SAID = "배수로가 막힌 역은 11곳이다."
SIDES = [{"value": "11곳", "refs": [ONE]}, {"value": "9곳", "refs": [TWO]}]


def conflict(chosen: str | None = None, item: str = "배수로가 막힌 역") -> NumberConflict:
    return NumberConflict(id="n1", item=item, sides=SIDES, chosen=chosen)


def work(chosen: str | None = None, **more) -> ReportWork:
    return ReportWork(number_conflicts=[conflict(chosen)], **more)


def report(*texts: str, ref: dict = ONE) -> FinalReport:
    blocks = [
        {"kind": "paragraph", "id": f"p{n}", "text": t, "refs": [ref]}
        for n, t in enumerate(texts, 1)
    ]
    section = {"id": "s1", "title": "절", "blocks": blocks}
    return FinalReport.model_validate({"chapters": [{"id": "c1", "sections": [section]}]})


def notes(made: FinalReport, n: int = 0) -> list[tuple[str, str]]:
    return [(c.text, c.reason) for c in made.chapters[0].sections[0].blocks[n].checks]


def bare(made: FinalReport) -> FinalReport:
    """사람이 편집에서 표시를 모두 지운 글."""
    blocks = [p.model_copy(update={"checks": []}) for p in made.chapters[0].sections[0].blocks]
    return FinalReport(chapters=[Chapter(id="c1", sections=[Section(id="s1", blocks=blocks)])])


@pytest.fixture
def marked() -> tuple[FinalReport, ReportWork]:
    before = report(f"{SAID} 점검한 날은 11일이었다.")
    return nm.mark(before, before, work(), work("9곳"))


def test_choosing_marks_what_still_says_the_other(marked):
    made, now = marked
    assert notes(made) == [(SAID, NUMBER_LEFT)]
    assert [n.code for n in left_notices(made)] == ["number_left"]
    left = {"n1": [nm.LeftPlace("s1", "p1", SAID, "11곳")]}
    assert nm.left_places(made, now) == left
    assert report_status.applied_numbers(made, now) == set()
    # 다시 쓰지 못한 문장도 한 번만 든다
    by_hand = report_status.left_to_hand(
        report(SAID).chapters[0].sections[0].blocks[0], ["n1"], now.number_conflicts
    )
    tried = report(SAID)
    tried.chapters[0].sections[0].blocks[:] = [by_hand]
    assert nm.left_places(nm.mark(made, tried, now, now)[0], now) == left
    # 고르기를 거두면 아직 고르지 않았다는 표시로 바뀐다
    assert notes(nm.mark(made, made, now, work())[0]) == [(SAID, NUMBER_OPEN)]


def test_only_a_person_can_take_the_mark_off(marked):
    made, now = marked
    # 앱이 표시 없이 같은 글을 저장하면 되살아난다
    again, _ = nm.mark(made, bare(made), now, now)
    assert notes(again) == notes(made)
    # 사람이 편집에서 지우면 되살아나지 않고, 다음 저장에서도 그렇다
    looked, kept = nm.mark(made, bare(made), now, now, edited=True)
    assert notes(looked) == [] and kept.dismissed.keys() == {"p1"}
    assert nm.mark(looked, looked, kept, kept) == (looked, kept)
    assert nm.left_places(looked, kept) == {}
    assert report_status.applied_numbers(looked, kept) == {"n1"}
    assert not report_status.rewritable(looked, kept)
    # 앱이 그 장을 다시 쓰거나, 앞 판으로 되돌리면 다시 본다
    fresh, gone = nm.mark(looked, looked, kept, kept, fresh=["c1"])
    assert notes(fresh) == notes(made) and not gone.dismissed
    back = kept.model_copy(update={"dismissed": {}})
    assert notes(nm.mark(looked, looked, kept, back, seen=[])[0]) == notes(made)
    # 다른 숫자를 고르면 다른 표시다
    other = kept.model_copy(update={"number_conflicts": [conflict("11곳")]})
    turned, _ = nm.mark(looked, report("막힌 역은 배수로가 9곳이다.", ref=TWO), kept, other)
    assert notes(turned)


def test_choosing_another_value_forgets_what_was_taken_off(marked):
    """9곳을 골랐을 때 "11곳" 을 보고 지웠어도, 7곳을 고르면 그 문장을 다시 본다."""
    sides = [*SIDES, {"value": "7곳", "refs": [TWO]}]

    def chose(value: str, **more) -> ReportWork:
        item = NumberConflict(id="n1", item="배수로가 막힌 역", sides=sides, chosen=value)
        return ReportWork(number_conflicts=[item], **more)

    made, _ = marked
    looked, kept = nm.mark(made, bare(made), chose("9곳"), chose("9곳"), edited=True)
    assert notes(looked) == [] and kept.dismissed
    again, now = nm.mark(looked, looked, kept, chose("7곳", dismissed=kept.dismissed))
    assert notes(again) == [(SAID, NUMBER_LEFT)] and not now.dismissed


def test_what_a_person_took_off_is_kept_as_a_fingerprint_only(marked):
    made, now = marked
    _, kept = nm.mark(made, bare(made), now, now, edited=True)
    saved = kept.model_dump_json(include={"dismissed", "others"})
    assert not any(word in saved for word in ("배수로", "막힌", "11곳", "9곳"))


def test_a_version_that_does_not_know_a_field_still_opens_the_document():
    """직전 버전도 이 규칙(`extra="ignore"`)이라 새 칸이 든 문서를 그대로 연다."""
    saved = ReportWork(dismissed={"p1": ["ab"]}).model_dump(mode="json", exclude_defaults=True)
    assert ReportWork.model_validate(saved | {"later": {"p1": ["cd"]}}).dismissed == {"p1": ["ab"]}


def test_a_changed_sentence_is_looked_at_again(marked):
    made, now = marked
    fixed, _ = nm.mark(made, report("배수로가 막힌 역은 9곳이다."), now, now, edited=True)
    assert notes(fixed) == []
    wrong, _ = nm.mark(fixed, report("배수로가 막힌 역은 열한 곳이다."), now, now, edited=True)
    assert [r for _, r in notes(wrong)] == [NUMBER_LEFT]


def test_a_number_that_splits_after_writing_is_marked_until_it_is_chosen():
    before = report(SAID)
    made, now = nm.mark(before, before, ReportWork(), work())
    assert notes(made) == [(SAID, NUMBER_OPEN)]
    assert [n.code for n in left_notices(made)] == ["number_open"]
    # 다음 저장에서도 남고, 고르면 그때의 표시로 바뀐다
    assert nm.mark(made, made, now, now)[0] == made
    assert notes(nm.mark(made, made, now, work("9곳"))[0]) == [(SAID, NUMBER_LEFT)]
    assert notes(nm.mark(made, made, now, work("11곳"))[0]) == []
    # 고른 뒤 새 값이 와 고르기가 풀려도
    wider = work()
    wider.number_conflicts[0].sides.append(SIDES[0] | {"value": "7곳"})  # type: ignore[arg-type]
    wider = ReportWork.model_validate(wider.model_dump())
    assert notes(nm.mark(before, before, work("11곳"), wider)[0]) == [(SAID, NUMBER_OPEN)]


def test_the_rest_of_a_changed_number_is_marked():
    text = "조사한 역 18곳 가운데 배수로가 막힌 역은 9곳이다. 나머지 7곳은 깨끗했다."
    made, now = nm.mark(report(text), report(text), work("11곳"), work("9곳"))
    assert ("나머지 7곳은 깨끗했다.", NUMBER_DERIVED) in notes(made)
    right = text.replace("7곳", "9곳은 맑고 9곳")
    assert not any(r == NUMBER_DERIVED for _, r in notes(nm.mark(made, report(right), now, now)[0]))


def test_the_same_number_of_another_thing_can_be_told_apart():
    text = "손잡이가 없는 문은 11곳이다."
    made, now = nm.mark(report(text), report(text), work(), work("9곳"))
    assert notes(made)  # 글자로는 알 수 없으므로 표시한다
    [asked] = nm.unclear(made, now)
    assert asked.sentence == text
    told = nm.with_others(now, [asked])
    clean, kept = nm.mark(made, made, now, told)
    assert notes(clean) == [] and nm.unclear(clean, kept) == [] and not nm.left_places(clean, kept)
    # 글이 바뀌면 잊는다
    moved, later = nm.mark(clean, report(f"그런데 {text}"), kept, kept, edited=True)
    assert notes(moved) and not later.others


def test_a_different_kind_of_measure_is_not_the_same_number():
    sides = [{"value": "90cm", "refs": [ONE]}, {"value": "110cm", "refs": [TWO]}]
    c = NumberConflict(id="n1", item="난간 높이", sides=sides)
    now = ReportWork(number_conflicts=[c.model_copy(update={"chosen": "110cm"})])
    before = report("통로의 폭은 90cm이다.", "난간의 높이는 90cm이다.")
    elsewhere = {"source": "src1", "block": "b9"}
    far = report("통로의 폭은 90cm이다.", "난간의 높이는 90cm이다.", ref=elsewhere)
    was = ReportWork(number_conflicts=[c])
    made, _ = nm.mark(far, far, was, now)
    assert notes(made, 0) == [] and notes(made, 1)
    # 그 값이 적힌 조각을 근거로 삼았으면 잘못 옮긴 것일 수 있다 — 표시하고 AI 에 묻는다
    made, _ = nm.mark(before, before, was, now)
    assert notes(made, 0) and [u.paragraph for u in nm.unclear(made, now)] == ["p1"]


# ── AI 에 묻는 글 ─────────────────────────────────────────
def test_the_question_shows_both_sources_and_escapes_the_text():
    docs = {
        "src1": doc("1. 장", "배수로가 막힌 역은 11곳이다."),
        "src2": doc("1. 장", "막힌 역은 9곳"),
    }
    refs = {
        k: next({"source": k, "block": b.id} for b in d.blocks if "곳" in b.text)
        for k, d in docs.items()
    }
    sides = [{"value": "11곳", "refs": [refs["src1"]]}, {"value": "9곳", "refs": [refs["src2"]]}]
    c = NumberConflict(id="n1", item="배수로가 막힌 역", sides=sides)
    asked = number_target.prompt([nm.Unclear("p1", "", "문 <s>11곳</s>이다.", c)], docs)
    assert "11곳: 배수로가 막힌 역은 11곳이다." in asked and "9곳: 막힌 역은 9곳" in asked
    assert asked.count("<s ") == 1 and "<s>11곳" not in asked


@pytest.mark.parametrize(
    ("data", "want"),
    [
        ({"answers": [{"s": "s1", "same": "no"}, {"s": "s2", "same": "yes"}]}, {0: False, 1: True}),
        ({"answers": [{"s": "s1", "same": "unsure"}, {"s": "s9", "same": "no"}, 3]}, {}),
        ({"answers": [{"s": "s1", "same": "no"}, {"s": "s1", "same": "yes"}]}, {0: True}),
        ({"answers": "no"}, None),
        ([], None),
    ],
)
def test_only_a_clear_no_sets_a_sentence_apart(data, want):
    assert number_target.read(data, 2) == want


# ── 표·제목 ───────────────────────────────────────────────
def with_table(cell: str, title: str = "배수로가 막힌 역", chapter: str = "장") -> FinalReport:
    rows = [[{"text": "구분"}, {"text": "역 수"}], [{"text": "막힌 역"}, {"text": cell}]]
    table = {"kind": "table", "id": "t1", "title": title, "rows": rows, "refs": [ONE]}
    section = {"id": "s1", "title": "절", "blocks": [table]}
    return FinalReport.model_validate(
        {"chapters": [{"id": "c1", "title": chapter, "sections": [section]}]}
    )


def test_a_table_keeps_its_value_and_gets_a_line_below():
    entry = SourceEntry(
        id="src1", name="가.hwpx", format="hwpx", title="첫 자료", size=1, sha="0" * 64
    )
    now = work("9곳", sources=[entry])
    made = with_table("11곳")
    [(where, [line])] = no.lines(made, now).items()
    assert where == "t1" and "첫 자료" in line and "11곳" in line and "9곳" in line
    shown = no.noted(made, no.lines(made, now))
    [table] = shown.chapters[0].sections[0].blocks
    assert isinstance(table, TableBlock) and table.notes == [line]
    assert made.chapters[0].sections[0].blocks[0].notes == []  # 저장하는 글은 그대로다
    assert [n.code for n in report_status.file_notices(made, now)] == ["number_objects"]
    # 도로 고르거나 거두면 사라진다
    assert no.lines(made, work("11곳")) == {} and no.lines(made, work()) == {}
    assert no.lines(with_table("9곳"), now) == {}


def test_a_title_with_the_other_number_is_told():
    now = work("9곳")
    made = with_table("9곳", chapter="배수로가 막힌 역 11곳")
    assert no.titles(made, now) == [("c1", "11곳", "9곳")]
    assert [n.code for n in no.notices(made, now)] == ["number_titles"]


def test_the_cover_and_a_short_title_are_told():
    item = NumberConflict(id="n1", item="셋째 해의 배수로 막힘 건수", chosen="56건", sides=[
        {"value": "52건", "refs": [ONE]}, {"value": "56건", "refs": [TWO]}])  # fmt: skip
    now = ReportWork(number_conflicts=[item])
    made = with_table("56건", chapter="막힘 52건")
    made = made.model_copy(update={"front": made.front.model_copy(update={"title": "막힘 52건"})})
    assert no.titles(made, now) == [("front", "52건", "56건"), ("c1", "52건", "56건")]
    assert no.titles(with_table("56건", chapter="응답 52건"), now) == []


def test_paragraph_model_is_not_changed_when_nothing_differs():
    p = Paragraph(id="p1", text="점검을 하였다.")
    made = FinalReport(chapters=[Chapter(id="c1", sections=[Section(id="s1", blocks=[p])])])
    assert nm.mark(made, made, work(), work("9곳"))[0] == made


# ── 옮긴 짧은 문장 ────────────────────────────────────────────
SHORT = "모두 11곳이다."
HOST = "봄에는 나무를 심었다."
STILL = {"a": [{"text": SAID, "reason": NUMBER_LEFT}]}  # 사람이 지우지 않은 표시


def page(*rows: tuple[str, str, dict | None], checks: dict | None = None) -> FinalReport:
    """(번호, 글, 근거)의 문단들."""
    blocks = [
        {"kind": "paragraph", "id": i, "text": t, "refs": [r] if r else [],
         "checks": (checks or {}).get(i, [])}
        for i, t, r in rows
    ]  # fmt: skip
    section = {"id": "s1", "title": "절", "blocks": blocks}
    return FinalReport.model_validate({"chapters": [{"id": "c1", "sections": [section]}]})


def edit(before: FinalReport, after: FinalReport, w: ReportWork) -> tuple[FinalReport, ReportWork]:
    return nm.mark(before, after, w, w, edited=True)


def left(made: FinalReport, w: ReportWork) -> list[tuple[str, str]]:
    return [(x.paragraph, x.sentence) for x in nm.left_places(made, w).get("n1", ())]


def start(w: ReportWork) -> tuple[FinalReport, ReportWork]:
    first = page(("a", f"{SAID} {SHORT}", ONE), ("b", HOST, None))
    return nm.mark(first, first, ReportWork(), w)


def test_a_moved_sentence_is_told_when_the_number_is_chosen_later():
    before, w = start(work())
    made, w = edit(before, page(("a", SAID, ONE), ("b", f"{HOST} {SHORT}", None)), w)
    assert SHORT not in str(w.moved)  # 글은 적지 않는다
    done = w.model_copy(update={"number_conflicts": [conflict("9곳")]})
    made, done = nm.mark(made, made, w, done)
    assert notes(made, 1) == [(SHORT, NUMBER_MOVED)]
    assert left(made, done) == [("a", SAID), ("b", SHORT)]
    assert [(n.code, n.count) for n in left_notices(made)] == [("number_left", 2)]
    # 고른 값을 바꾸면 그 값은 이제 옳다. 다시 돌리면 다시 붙는다
    flip = done.model_copy(update={"number_conflicts": [conflict("11곳")]})
    right, flip = nm.mark(made, made, done, flip)
    assert notes(right, 1) == [] and left(right, flip) == []
    again, _ = nm.mark(right, right, flip, done)
    assert notes(again, 1) == [(SHORT, NUMBER_MOVED)]


def test_a_mark_already_on_the_sentence_moves_with_it():
    before, w = start(work("9곳"))
    note = [{"text": SHORT, "reason": NUMBER_LEFT}]
    after = page(("a", SAID, ONE), ("c", SHORT, None), checks={"c": note})
    made, w = edit(before, after, w)
    assert notes(made, 1) == [(SHORT, NUMBER_LEFT)] and ("c", SHORT) in left(made, w)
    # 한 번 더 옮겨도, 앱이 다른 일로 저장해도 남는다
    made, w = edit(made, page(("a", SAID, ONE), ("d", SHORT, None)), w)
    made, w = nm.mark(made, made, w, w)
    assert ("d", SHORT) in left(made, w) and "c" not in w.moved


def test_a_number_not_chosen_yet_keeps_its_mark_after_a_move():
    before, w = start(work("9곳"))
    before, w = nm.mark(before, before, w, w.model_copy(update=dict(work())))  # 고르기를 거뒀다
    assert (SHORT, NUMBER_OPEN) in notes(before)
    note = {"c": [{"text": SHORT, "reason": NUMBER_OPEN}]}
    made, _ = edit(before, page(("a", SAID, ONE), ("c", SHORT, None), checks=note), w)
    assert notes(made, 1) == [(SHORT, NUMBER_OPEN)]


def test_what_a_person_looked_at_stays_quiet_after_a_move():
    before, w = start(work("9곳"))
    quiet, w = edit(before, bare(before), w)
    assert left(quiet, w) == []
    made, w = edit(quiet, page(("a", SAID, ONE), ("c", SHORT, None)), w)
    assert notes(made, 1) == [] and left(made, w) == []


def test_a_sentence_of_another_thing_is_not_told_after_a_move():
    before, w = start(work("9곳"))
    [found] = [u for u in nm.unclear(before, w) if u.sentence == SHORT]
    before, w = nm.mark(before, before, w, nm.with_others(w, [found]))
    after = page(("a", SAID, ONE), ("c", SHORT, None), checks=STILL)
    made, w = edit(before, after, w)
    assert left(made, w) == [("a", SAID)] and "c" not in w.moved


@pytest.mark.parametrize(
    "text",
    [
        "모두 11건이다.",
        "모두 11%이다.",
        "표지판은 11곳에 새로 세웠다.",
        "나무는 11그루이다.",
        "모두 9곳이다.",
    ],
)
def test_the_same_value_written_anew_is_not_told(text):
    """옮긴 문장이 아니면 값이 같아도 알리지 않는다 — 단위나 대상이 다른 우연히 같은 수."""
    before, w = start(work("9곳"))
    after = page(("a", SAID, ONE), ("b", f"{HOST} {text}", None), checks=STILL)
    made, w = edit(before, after, w)
    assert left(made, w) == [("a", SAID)]


def test_a_sentence_the_app_wrote_anew_forgets_the_move():
    before, w = start(work("9곳"))
    made, w = edit(before, page(("a", SAID, ONE), ("c", SHORT, None)), w)
    _, again = nm.mark(made, made, w, w, fresh=["s1"])
    assert "c" not in again.moved


def test_the_memory_of_erased_sentences_is_bounded():
    many = {nm.GONE: [str(n) for n in range(nm.MAX_GONE + 50)]}
    before, w = start(work("9곳", moved=many))
    _, w = edit(before, page(("a", SAID, ONE), ("b", HOST, None)), w)
    assert len(w.moved[nm.GONE]) == nm.MAX_GONE
    assert w.moved[nm.GONE][-1] == nm.carried(SHORT, "n1")


@pytest.mark.parametrize(
    ("erased", "text", "told"),
    [
        ("11곳이다.", "표지판은 11곳이다.", False),
        ("11곳이다.", "안내문(표지판)11곳이다.", False),
        ("11곳이다.", "11곳이다.", True),
        ("11곳이다.", "“나무를 심었다.”11곳이다.", True),
        (SHORT, "표지판은 모두 11곳이다.", False),
        (SHORT, "나무를 심었다.모두 11곳이다.", True),
        (SHORT, "나무를 심었다.모두 11곳이다.꽃도 심었다.", True),
    ],
)
def test_the_end_of_a_new_sentence_is_not_a_moved_one(erased, text, told):
    """지운 문장과 끝만 같은 새 문장은 옮긴 것이 아니다."""
    first = page(("a", f"{SAID} {erased}", ONE), ("b", HOST, None))
    before, w = nm.mark(first, first, ReportWork(), work("9곳"))
    after = page(("a", SAID, ONE), ("b", HOST, None), ("c", text, None), checks=STILL)
    made, w = edit(before, after, w)
    assert (("c", text) in left(made, w)) is told


def test_a_copy_is_told_even_when_the_first_stays():
    before, w = start(work("9곳"))
    after = page(
        ("a", f"{SAID} {SHORT}", ONE), ("b", f"{HOST} {SHORT}", None),
        checks={"a": [n.model_dump() for n in before.chapters[0].sections[0].blocks[0].checks]},
    )  # fmt: skip
    made, w = edit(before, after, w)
    assert left(made, w) == [("a", SAID), ("a", SHORT), ("b", SHORT)]


def test_the_same_sentence_that_was_already_there_is_not_a_moved_one():
    """옮겨 온 것이 아니라 그 문단에 전부터 있던 같은 글이다."""
    first = page(("a", f"{SAID} {SHORT}", ONE), ("b", f"{HOST} {SHORT}", None))
    before, w = nm.mark(first, first, ReportWork(), work("9곳"))
    after = page(("a", SAID, ONE), ("b", f"여름은 길었다. {SHORT}", None), checks=STILL)
    made, w = edit(before, after, w)
    assert left(made, w) == [("a", SAID)] and "b" not in w.moved


def test_the_memory_follows_the_sentence_and_no_more():
    before, w = start(work("9곳"))
    cut, w = edit(before, page(("a", SAID, ONE), ("b", HOST, None)), w)
    assert w.moved == {nm.GONE: [nm.carried(SHORT, "n1")]}
    put, w = edit(cut, page(("a", SAID, ONE), ("b", f"{HOST} {SHORT}", None)), w)
    assert w.moved == {"b": [nm.carried(SHORT, "n1")]}  # 다시 나타났으니 기다리지 않는다
    _, w = edit(put, page(("a", SAID, ONE), ("b", HOST, None)), w)
    assert "b" not in w.moved  # 그 문단에서 사라졌다
