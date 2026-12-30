"""연구보고서의 칸 표 (ADR 0136·0137) — 순수 규칙. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import copy

import pytest

from rra.composition import load_settings
from rra.config_loader import feature_config
from rra.domain.models.edit_doc import EditAllow, EditParagraph, EditRun
from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.project import WorkDoc
from rra.domain.rules import edit_map, edit_slots, report_edit
from rra.domain.rules.edit_report import (
    CHECK_GONE,
    MERGED,
    NOT_BODY,
    SOURCE_GONE,
    SOURCE_MIXED,
    final_report_layout,
)

CFG = feature_config(load_settings(), "final_report", FinalReportSettings)
MADE = final_report_layout(CFG.layout, CFG.outline)


def ref(n: int) -> dict:
    return {"source": "src1", "block": f"b{n:04}", "page": n, "heading": None}


FIRST = "측정은 {{표:t1}} 에 적었다. 현장 두 곳에서 하루에 세 번 상태를 살폈다."
SECOND = "장비 여섯 대를 석 달 동안 돌려 보았다. 사람이 살핀 결과와 견주었다."
CHECK = {"text": "장비 여섯 대를 석 달 동안 돌려 보았다.", "reason": "숫자가 원문과 다릅니다."}
CONTENT = {
    "front": {"title": "지어낸 점검 연구", "period": "한 해",
              "researchers": [{"role": "책임", "rank": "", "affiliation": "", "name": "가나다"}]},
    "summary": {"purpose": [{"id": "q1", "text": "방법을 만든다."}]},
    "chapters": [
        {"id": "c1", "title": "서론", "sections": [{"id": "s1", "title": "배경", "blocks": []}]},
        {"id": "c2", "title": "시험", "sections": [
            {"id": "s2", "title": "현장 시험", "blocks": [
                {"kind": "paragraph", "id": "p1", "text": FIRST, "refs": [ref(1)]},
                {"kind": "paragraph", "id": "p2", "text": SECOND, "refs": [ref(2)],
                 "checks": [CHECK]},
                {"kind": "paragraph", "id": "p3", "text": "", "refs": [ref(3)],
                 "needs": ["number:n1"]},
                {"kind": "table", "id": "t1", "title": "측정값", "refs": [ref(4)],
                 "notes": ["하루 세 번"],
                 "rows": [[{"text": "구분", "rowspan": 2}, {"text": "값", "colspan": 2}],
                          [{"text": "낮"}, {"text": "밤 "}],
                          [{"text": "첫째"}, {"text": "7"}, {"text": "8"}]]},
                {"kind": "paragraph", "id": "p4", "text": "표 다음의 글이다.", "refs": [ref(5)]},
                {"kind": "figure", "id": "f1", "title": "장비", "image": "a" * 64,
                 "width_mm": 10, "height_mm": 10},
            ]},
        ]},
        {"id": "c3", "title": "결론", "sections": []},
    ],
    "references": [{"id": "r1", "text": "지어낸 책", "source_id": "src1"}],
    "appendices": [{"id": "a1", "title": "자료", "blocks": []}],
}  # fmt: skip


def doc(change=None) -> WorkDoc:
    content = copy.deepcopy(CONTENT)
    if change:
        change(content)
    return WorkDoc(
        id="d-0123456789ab",
        user="staff:aaaaaaaaaaaa",
        project_id="p-0123456789ab",
        kind="final_report",
        title="지어낸 점검 연구",
        content=FinalReport.model_validate(content).model_dump(mode="json"),
        created_at="2026-12-20T00:00:00Z",
        updated_at="2026-12-20T00:00:00Z",
    )


def allow(shape):
    kind = {"table": "table", "choice": "choice"}.get(shape, "paragraph")
    return EditAllow(blocks=(kind,), max_blocks=1 if shape == "line" else 400, max_chars=5000)


def cells(made: WorkDoc, version=1):
    return {c.key: c for c in edit_slots.cells(MADE(made), version, allow)}


def p(text: str, id_: str = "n:1", **kw) -> EditParagraph:
    return EditParagraph(id=id_, runs=[EditRun(text=text)], **kw)


def edit(patches, change=None):
    made = doc(change)
    return edit_slots.apply(MADE(made), 1, cells(made), patches)


def section(content, n=1):
    return content["chapters"][n]["sections"][0]["blocks"]


def texts(cell) -> list[str]:
    return [edit_map.plain(b.runs) for b in cell.blocks if isinstance(b, EditParagraph)]


def guarded(content) -> FinalReport:
    return report_edit.guard(FinalReport.model_validate(doc().content), content, CFG)


# ── 읽기 ──────────────────────────────────────────────────
def test_cells_follow_the_reading_order_and_have_their_own_names():
    keys = list(cells(doc()))
    assert keys[0] == "front.title"
    body = keys[keys.index("c1") : keys.index("r1")]
    assert body == [
        "c1", "s1", "s1.0", "c2", "s2", "s2.0", "t1.title", "t1", "t1.notes", "s2.1",
        "f1.title", "f1", "f1.notes", "s2.2", "c3",
    ]  # fmt: skip
    assert "a1" in keys and "a1.0" in keys and "practical.0" in keys


def test_what_is_shown_is_what_the_file_says():
    found = cells(doc())
    assert texts(found["s2.0"])[0].startswith("측정은 표 2.1 에")
    assert found["c2"].group == "제 2 장 시험" == found["t1"].group
    assert [c.state.value for c in (found["c1"], found["c2"], found["c3"])] == [
        "fixed", "editable", "fixed",
    ]  # fmt: skip
    assert found["f1"].state.value == "fixed" and found["f1"].blocks[0].figure_id == "a" * 64


def test_paragraph_ids_lead_to_their_place():
    found = cells(doc())["s2.0"]
    assert list(found.places) == ["p1", "p2", "p3"]
    assert found.places["p3"] == found.blocks[2].id  # 비어 있는 문단도 자리가 있다


def test_marks_say_the_source_and_what_to_check():
    marks = [b.mark for b in cells(doc())["s2.0"].blocks]
    assert marks[0] and "⚠" not in marks[0]
    assert "⚠ 숫자가 원문과 다릅니다." in marks[1]
    assert "확인 필요" in marks[2]


def test_names_of_people_are_personal():
    assert cells(doc())["front.researchers"].allow.ai is False


def test_every_cell_put_back_as_it_is_changes_nothing():
    made = doc()
    done = edit_slots.apply(
        MADE(made), 1, cells(made), {k: c.blocks for k, c in cells(made).items()}
    )
    assert done.content == made.content and not done.cells and not done.notices


# ── 글 ────────────────────────────────────────────────────
def test_pointer_survives_an_edited_paragraph():
    found = cells(doc())["s2.0"]
    said = texts(found)[0].replace("세 번", "네 번")
    done = edit({"s2.0": [p(said, found.blocks[0].id), *found.blocks[1:]]})
    made = section(done.content)[0]
    assert made["text"] == FIRST.replace("세 번", "네 번")
    assert (made["origin"], made["refs"]) == ("user", [ref(1)])


def test_only_whole_numbers_become_pointers_again():
    found = cells(doc())["s2.0"]
    done = edit({"s2.0": [p("표 2.12 와 표 2.1 을 본다.", found.blocks[0].id)]})
    assert section(done.content)[0]["text"] == "표 2.12 와 {{표:t1}} 을 본다."


def test_a_split_paragraph_keeps_its_source_on_both_pieces():
    found = cells(doc())["s2.0"]
    head, tail = SECOND.split(". ")
    now = found.blocks
    sent = [now[0], p(head + ".", now[1].id), p(tail, "n:1", split_from=now[1].id), now[2]]
    done = edit({"s2.0": sent})
    made = section(done.content)
    assert [b["id"] for b in made[:4]] == ["p1", "p2", "p2-1", "p3"]
    assert made[1]["refs"] == made[2]["refs"] == [ref(2)]
    assert made[1]["checks"] == [CHECK] and made[2]["checks"] == []  # 표시는 그 문장을 따라간다
    assert not done.notices
    # 저장 규칙도 같은 결과다 — 두 번 지나도
    once = guarded(done.content)
    assert once == guarded(once.model_dump(mode="json"))
    assert once.model_dump(mode="json") == done.content


def test_a_split_piece_that_was_rewritten_tells_it_lost_its_source():
    now = cells(doc())["s2.0"].blocks
    sent = [now[0], now[1], p("아주 다른 이야기를 새로 썼다.", "n:1", split_from=now[1].id)]
    done = edit({"s2.0": sent})
    assert section(done.content)[2]["refs"] == []
    assert [n.message for n in done.notices] == [SOURCE_GONE]


def test_merged_paragraphs_keep_both_sources_and_the_check():
    now = cells(doc())["s2.0"].blocks
    whole = f"{edit_map.plain(now[0].runs)} {SECOND}"
    done = edit({"s2.0": [p(whole, now[0].id)]})
    made = section(done.content)
    assert made[0]["refs"] == [ref(1), ref(2)] and made[0]["checks"] == [CHECK]
    assert [b["id"] for b in made[:2]] == ["p1", "p3"] and not done.notices
    assert guarded(done.content).model_dump(mode="json") == done.content


def test_a_changed_sentence_in_a_merge_is_told_and_the_rest_keeps_its_source():
    """낱말 하나를 고치며 합쳤다 — 남은 문장의 출처는 따라오고, 고친 문장의 표시는 알린다."""
    more = " 살핀 사람마다 적은 것을 한데 모아 다시 견주어 보았다."

    def longer(content):
        section(content)[1]["text"] += more

    now = cells(doc(longer))["s2.0"].blocks
    whole = f"{edit_map.plain(now[0].runs)} {SECOND.replace('여섯', '일곱')}{more}"
    done = edit({"s2.0": [p(whole, now[0].id)]}, longer)
    made = section(done.content)[0]
    assert (made["refs"], made["checks"]) == ([ref(1), ref(2)], [])
    assert [(n.message, n.text) for n in done.notices] == [(CHECK_GONE, CHECK["text"])]


def test_a_single_sentence_changed_while_it_moves_is_told_twice():
    def one(content):
        section(content)[1]["text"] = CHECK["text"]

    now = cells(doc(one))["s2.0"].blocks
    said = CHECK["text"].replace("여섯", "일곱")
    done = edit({"s2.0": [now[0]], "s2.1": [p(said), *cells(doc(one))["s2.1"].blocks]}, one)
    assert {(n.cell, n.block, n.message) for n in done.notices} == {
        ("s2.1", "n:1", CHECK_GONE), ("s2.1", "n:1", SOURCE_GONE),
    }  # fmt: skip


def test_a_paragraph_cut_and_put_in_another_cell_keeps_everything():
    now = cells(doc())
    said = texts(now["s2.0"])
    done = edit({"s2.0": [now["s2.0"].blocks[2]], "a1.0": [p(said[0]), p(said[1], "n:2")]})
    made = done.content["appendices"][0]["blocks"]
    assert [b["text"] for b in made] == [FIRST, SECOND]  # 표를 가리키는 표식도 그대로
    assert [b["refs"] for b in made] == [[ref(1)], [ref(2)]] and made[1]["checks"] == [CHECK]
    assert "⚠" in done.cells["a1.0"][1].mark and not done.notices
    assert guarded(done.content).model_dump(mode="json") == done.content


def test_a_checked_sentence_dropped_while_the_rest_is_merged_is_told():
    now = cells(doc())["s2.0"].blocks
    whole = f"{edit_map.plain(now[0].runs)} {SECOND.split('. ')[1]}"
    done = edit({"s2.0": [p(whole, now[0].id)]})
    assert section(done.content)[0]["refs"] == [ref(1)]  # 짧은 문장 하나로는 확실하지 않다
    assert [(n.block, n.message) for n in done.notices] == [
        (now[0].id, SOURCE_GONE), (now[0].id, CHECK_GONE),
    ]  # fmt: skip


def test_new_words_beside_a_moved_paragraph_are_told():
    """출처는 문단에 달린다 — 함께 새로 쓴 글까지 그 출처에서 온 것처럼 보이지 않게."""
    now = cells(doc())["s2.0"].blocks
    done = edit({"s2.0": [now[0]], "s2.1": [p(f"{SECOND} 내가 새로 적은 말이다.")]})
    made = section(done.content)[3]
    assert (made["refs"], made["checks"]) == ([ref(2)], [CHECK])
    assert [(n.code, n.message) for n in done.notices] == [("evidence_mixed", SOURCE_MIXED)]


def test_what_came_back_is_shown_before_it_is_saved():
    """지운 문단을 다시 붙였다 — 저장하기 전에도 저장한 뒤와 같은 출처와 알림이다."""
    before = FinalReport.model_validate(doc().content)
    past = report_edit.Earlier(lambda: [before])

    def without(content):
        section(content).pop(1)

    made = doc(without)
    now = cells(made)
    sent = {"s2.0": [*now["s2.0"].blocks, p(SECOND)], "s2.1": [p("표 다음의 글이다.")]}
    done = edit_slots.apply(MADE(made), 1, now, sent, past)
    back = section(done.content)[2]
    assert (back["text"], back["refs"], back["checks"]) == (SECOND, [ref(2)], [CHECK])
    current = FinalReport.model_validate(made.content)
    assert report_edit.guard(current, done.content, CFG, past).model_dump(mode="json") == (
        done.content
    )


def test_a_deleted_paragraph_like_its_edited_neighbour_has_nothing_to_tell():
    """닮은 글은 전부터 그 자리에 있던 것이다 — 옮긴 흔적이 아니다."""

    def alike(content):
        section(content)[0]["text"] = SECOND.replace("여섯", "아홉")

    now = cells(doc(alike))["s2.0"].blocks
    said = edit_map.plain(now[0].runs) + " 덧붙인 말이다."
    assert edit({"s2.0": [p(said, now[0].id)]}, alike).notices == []


def test_a_sentence_moved_into_a_table_is_told():
    now = cells(doc())
    table = now["t1"].blocks[0]
    rows = [r.model_copy(deep=True) for r in table.rows]
    rows[2].cells["c2"] = SECOND
    sent = {"s2.0": now["s2.0"].blocks[:1], "t1": [table.model_copy(update={"rows": rows})]}
    done = edit(sent)
    assert [(n.cell, n.message) for n in done.notices] == [("t1", NOT_BODY)]


def test_a_paragraph_split_twice_gets_numbers_of_its_own():
    now = cells(doc())["s2.0"].blocks
    head, tail = SECOND.split(". ")
    sent = [now[0], p(head + ".", now[1].id), p("장비 여섯 대를", "n:1", split_from=now[1].id),
            p(tail, "n:2", split_from=now[1].id)]  # fmt: skip
    made = section(edit({"s2.0": sent}).content)
    assert [b["id"] for b in made[:4]] == ["p1", "p2", "p2-1", "p2-2"]


def test_the_notice_points_at_the_paragraph_after_one_before_it_is_gone():
    now = cells(doc())["s2.0"].blocks
    done = edit({"s2.0": [p(SECOND.replace("여섯", "일곱"), now[1].id)]})
    assert [(n.block, n.message) for n in done.notices] == [(now[1].id, CHECK_GONE)]


def test_no_text_of_a_report_goes_to_the_ai_of_this_screen():
    assert not any(c.allow.ai for c in cells(doc()).values() if c.editable)


def test_words_already_there_do_not_bring_a_source():
    """앞의 문단을 지우고 다른 문단을 고쳤다 — 옮긴 글이 아니면 출처가 따라오지 않는다."""
    now = cells(doc())["s2.0"].blocks
    done = edit({"s2.0": [p(SECOND + " 덧붙인 말이다.", now[1].id)]})
    assert section(done.content)[0]["refs"] == [ref(2)]


def test_a_check_that_goes_away_with_an_edit_is_told():
    now = cells(doc())["s2.0"].blocks
    done = edit({"s2.0": [now[0], p(SECOND.replace("여섯", "일곱"), now[1].id)]})
    assert section(done.content)[1]["checks"] == []
    assert [(n.code, n.message) for n in done.notices] == [("check_dropped", CHECK_GONE)]


def test_a_deleted_paragraph_has_nothing_to_tell():
    now = cells(doc())["s2.0"].blocks
    assert edit({"s2.0": [now[0]]}).notices == []


def test_the_waiting_paragraph_stays_until_it_is_filled():
    now = cells(doc())["s2.0"].blocks
    done = edit({"s2.0": [now[0]]})  # 화면은 빈 문단을 보내지 않는다
    assert [b["id"] for b in section(done.content)[:2]] == ["p1", "p3"]
    done = edit({"s2.0": [*now[:2], p("값은 일곱이다.", now[2].id)]})
    filled = section(done.content)[2]
    assert (filled["id"], filled["needs"], filled["refs"]) == ("p3", [], [ref(3)])


def test_two_runs_of_one_section_are_changed_together():
    found = cells(doc())
    done = edit({
        "s2.0": [*found["s2.0"].blocks, p("앞에 더한 문단이다.")],
        "s2.1": [*found["s2.1"].blocks, p("뒤에 더한 문단이다.")],
        "s2.2": [p("끝에 더한 문단이다.")],
    })  # fmt: skip
    made = section(done.content)
    assert [b["kind"][0] for b in made] == list("pppptppfp")
    assert [made[i]["text"] for i in (3, 6, 8)] == [
        "앞에 더한 문단이다.", "뒤에 더한 문단이다.", "끝에 더한 문단이다.",
    ]  # fmt: skip
    assert len({b["id"] for b in made}) == len(made)
    assert guarded(done.content).model_dump(mode="json") == done.content


def test_edit_applied_again_gives_the_same():
    now = cells(doc())["s2.0"].blocks
    once = edit({"s2.0": [p("새 문단이다."), *now[:2]]})
    assert edit(once.cells) == once


def test_front_heading_reference_and_bibliographic():
    done = edit({
        "front.title": [p("바꾼 제목")],
        "s2": [p("바꾼 절")],
        "r1": [p("바꾼 책")],
        "front.bibliographic.keywords": [p("하나"), p("둘", "n:2")],
    })  # fmt: skip
    made = done.content
    assert made["front"]["title"] == "바꾼 제목"
    assert made["chapters"][1]["sections"][0]["title"] == "바꾼 절"
    assert made["references"][0] == CONTENT["references"][0] | {"text": "바꾼 책", "lang": "ko"}
    assert made["front"]["bibliographic"] == {"keywords": "하나\n둘"}


def test_an_empty_bibliographic_cell_says_what_the_file_puts_there():
    found = cells(doc())["front.bibliographic.title_ko"]
    assert found.blocks == [] and found.empty == "지어낸 점검 연구"


# ── 표 ────────────────────────────────────────────────────
def test_table_cells_keep_their_merged_shape():
    found = cells(doc())["t1"]
    table = found.blocks[0]
    assert [(s.row, s.col, s.rows, s.cols) for s in found.spans] == [(0, 0, 2, 1), (0, 1, 1, 2)]
    assert table.fixed_rows and [r.cells for r in table.rows] == [
        {"c0": "구분", "c1": "값"}, {"c1": "낮", "c2": "밤"}, {"c0": "첫째", "c1": "7", "c2": "8"},
    ]  # fmt: skip
    rows = [r.model_copy(deep=True) for r in table.rows]
    rows[2].cells["c2"] = "9"
    done = edit({"t1": [table.model_copy(update={"rows": rows})]})
    want = copy.deepcopy(section(doc().content)[3]["rows"])
    want[2][2]["text"] = "9"
    assert section(done.content)[3]["rows"] == want  # 손대지 않은 "밤 " 은 저장된 그대로
    assert guarded(done.content).chapters[1].sections[0].blocks[3].origin == "user"


def test_text_in_a_place_hidden_by_a_merge_is_refused():
    table = cells(doc())["t1"].blocks[0]
    rows = [r.model_copy(deep=True) for r in table.rows]
    rows[1].cells["c0"] = "보이지 않는 자리"
    with pytest.raises(edit_map.CellRejected, match=MERGED[:10]):
        edit({"t1": [table.model_copy(update={"rows": rows})]})


def test_a_table_too_big_for_the_screen_is_only_shown():
    def big(content):
        section(content)[3]["rows"] = [[{"text": str(n)} for n in range(70)]]

    assert cells(doc(big))["t1"].state.value == "fixed"


def test_unreadable_or_twice_numbered_reports_are_not_opened():
    made = doc()
    assert not MADE(made.model_copy(update={"content": {"chapters": 3}})).readable
    twice = copy.deepcopy(made.content)
    twice["references"][0]["id"] = "s2"
    assert not MADE(made.model_copy(update={"content": twice})).readable


def test_a_short_sentence_typed_with_a_table_number_stays_as_typed():
    """다른 문단의 짧은 문장과 우연히 같다 — 그 문단의 표식을 가져오지 않는다."""

    def short(content):
        section(content)[0]["text"] = "{{표:t1}} 같다."

    shown = edit_map.plain(cells(doc(short))["s2.0"].blocks[0].runs)
    done = edit({"s2.1": [p(f"새로 쓴 글이다. {shown}")]}, short)
    assert section(done.content)[4]["text"].endswith(shown)
