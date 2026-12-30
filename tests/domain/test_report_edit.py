"""사람이 고친 연구보고서 받기와 앱이 바꾸기 (ADR 0137)."""

from __future__ import annotations

import pytest

from rra.composition import load_settings
from rra.config_loader import feature_config
from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import PlanChapter, PlanSection, ReportPlan
from rra.domain.rules import report_edit

CFG = feature_config(load_settings(), "final_report", FinalReportSettings)
REF = {"source": "src1", "block": "b0001", "page": 3, "heading": None}
NOW = FinalReport.model_validate(
    {
        "front": {"title": "지어낸 제목", "period": "한 해"},
        "front_refs": {"period": [REF]},
        "chapters": [
            {"id": "c1", "title": "서론", "status": "written", "sections": [
                {"id": "s1", "title": "가", "blocks": [
                    {"kind": "paragraph", "id": "p1", "text": "“옮긴 글”이다.", "refs": [REF],
                     "quote": True, "bold": ["옮긴"]},
                    {"kind": "paragraph", "id": "p2", "text": "", "refs": [REF],
                     "needs": ["number:n1"]},
                    {"kind": "table", "id": "t1", "title": "표", "refs": [REF],
                     "rows": [[{"text": "7", "colspan": 2}]]},
                    {"kind": "figure", "id": "f1", "title": "그림", "refs": [REF],
                     "image": "a" * 64, "width_mm": 10, "height_mm": 10},
                ]},
            ]},
            {"id": "c2", "title": "결론", "status": "written", "sections": []},
        ],
        "references": [{"id": "r1", "text": "지어낸 책", "source_id": "src1"}],
    }
)  # fmt: skip


def edited(change) -> FinalReport:
    data = NOW.model_dump(mode="json")
    change(data["chapters"][0]["sections"][0]["blocks"], data)
    return report_edit.guard(NOW, data, CFG)


def first(report: FinalReport):
    return report.chapters[0].sections[0].blocks


def test_nothing_changed_is_nothing_changed():
    assert edited(lambda b, d: None) == NOW


def test_changed_text_becomes_the_users_but_keeps_where_it_came_from():
    p = first(edited(lambda b, d: b[0].update(text="내가 고친 글이다.", refs=[], origin="ai")))[0]
    assert (p.origin, p.quote, p.bold) == ("user", False, [])
    assert p.refs == first(NOW)[0].refs


def test_sources_cannot_be_forged():
    fake = {"source": "src9", "block": "b0009", "page": 1, "heading": None}

    def change(b, d):
        b[0]["refs"] = [fake]
        new = {"kind": "paragraph", "id": "mine", "text": "새 글", "refs": [fake], "quote": True}
        b.append({**new, "origin": "source", "needs": ["number:n1"]})
        d["front_refs"] = {"title": [fake]}
        d["references"].append({"id": "r9", "text": "새 책", "source_id": "src9"})

    out = edited(change)
    mine = first(out)[-1]
    assert first(out)[0].refs == first(NOW)[0].refs
    assert (mine.refs, mine.quote, mine.origin, mine.needs) == ([], False, "user", [])
    assert out.front_refs == NOW.front_refs and out.references[-1].source_id is None


def test_writing_into_an_empty_place_settles_it():
    p = first(edited(lambda b, d: b[1].update(text="52건이다.")))[1]
    assert p.needs == [] and p.origin == "user"
    p = first(edited(lambda b, d: b[1].update(needs=[])))[1]
    assert p.needs == ["number:n1"]


def test_a_front_value_the_user_changed_is_not_from_the_source_any_more():
    assert edited(lambda b, d: d["front"].update(period="두 해")).front_refs == {}


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (lambda b, d: b[2]["rows"][0].append({"text": "8"}), "줄과 칸"),
        (lambda b, d: b[2]["rows"][0][0].update(colspan=1), "줄과 칸"),
        (lambda b, d: b[3].update(id="f2"), "올린 자료에서만"),
        (lambda b, d: b.append(dict(b[0])), "같은 번호"),
        (lambda b, d: b[0].update(text="가" * 100_000), "자까지"),
        (lambda b, d: d["chapters"].pop(0), "첫 장"),
        (lambda b, d: d["chapters"].pop(), "마지막 장"),
        (lambda b, d: d["chapters"].clear(), "첫 장"),
        (lambda b, d: b[0].update(kind="비밀"), "."),
        (lambda b, d: d.update(zz=1), "."),
    ],
)
def test_refused(change, words):
    with pytest.raises(report_edit.EditRejected, match=words) as caught:
        edited(change)
    assert "비밀" not in str(caught.value)


def test_a_figure_keeps_its_picture():
    f = first(edited(lambda b, d: b[3].update(image="b" * 64, width_mm=999, title="새 제목")))[3]
    assert (f.image, f.width_mm, f.title) == ("a" * 64, 10, "새 제목")


def test_chapters_need_an_outline_first():
    with pytest.raises(report_edit.EditRejected, match="목차"):
        report_edit.guard(FinalReport(), NOW.model_dump(mode="json"), CFG)


def plan(units=("src1:b0001",)) -> ReportPlan:
    return ReportPlan(
        chapters=[
            PlanChapter(
                id="c1", title="서론", sections=[PlanSection(id="s1", title="가", units=units)]
            ),
            PlanChapter(id="c2", title="결론"),
        ]
    )


def test_a_new_outline_keeps_text_and_asks_to_rewrite_only_changed_chapters():
    same = report_edit.follow_plan(NOW, plan(), plan())
    assert [c.status for c in same.chapters] == ["written", "written"]
    other = report_edit.follow_plan(NOW, plan(("src1:b0002",)), plan())
    assert [c.status for c in other.chapters] == ["planned", "written"]
    assert first(other) == first(NOW)


# ── 견주어 볼 문장 ─────────────────────────────────────────
NOTES = [{"text": "“옮긴 글”이다.", "reason": "원문과 견주어 보십시오"}]


def test_a_confirmed_note_goes_without_making_the_text_the_users():
    data = NOW.model_dump(mode="json")
    data["chapters"][0]["sections"][0]["blocks"][0]["checks"] = NOTES
    now = FinalReport.model_validate(data)
    assert report_edit.guard(now, data, CFG) == now
    data["chapters"][0]["sections"][0]["blocks"][0]["checks"] = []
    p = first(report_edit.guard(now, data, CFG))[0]
    was = first(now)[0]
    assert p == was.model_copy(update={"checks": []})


def test_notes_are_not_taken_from_the_screen_and_go_with_the_sentence():
    assert first(edited(lambda b, d: b[0].update(checks=NOTES)))[0].checks == []
    data = NOW.model_dump(mode="json")
    p = data["chapters"][0]["sections"][0]["blocks"][0]
    p["checks"] = NOTES
    now = FinalReport.model_validate(data)
    p["text"] += " 덧붙인 글이다."
    assert len(first(report_edit.guard(now, data, CFG))[0].checks) == 1
    p["text"] = "다른 글이다."
    assert first(report_edit.guard(now, data, CFG))[0].checks == []


def test_a_changed_or_new_table_is_the_users():
    def change(b, d):
        b[2]["rows"][0][0]["text"] = "8"
        b.append({"kind": "table", "id": "t9", "title": "내 표", "rows": [[{"text": "1"}]]})

    out = first(edited(change))
    assert [b.origin for b in out if b.kind == "table"] == ["user", "user"]
    assert first(edited(lambda b, d: b[2].update(origin="user")))[2].origin == "source"


# ── 번호 ──────────────────────────────────────────────
def test_fit_keeps_moved_tables_and_renames_paragraphs():
    p, t = first(NOW)[0], first(NOW)[2]
    taken = {"p-s1-1", "t1"}
    out = report_edit.fit([p.model_copy(update={"id": "p-s1-1"}), t, p], taken)
    assert [b.id for b in out] == ["p-s1-2", "p1"] and {"p-s1-2", "p1"} <= taken


def test_displaced_names_the_picture_and_its_source():
    f = first(NOW)[3].model_copy(update={"origin": "user", "title": "내 그림"})
    section = NOW.chapters[0].sections[0].model_copy(update={"blocks": [f]})
    chapter = NOW.chapters[0].model_copy(update={"sections": [section]})
    before = NOW.model_copy(update={"chapters": [chapter]})
    empty = NOW.model_copy(update={"chapters": []})
    [(title, text)] = report_edit.displaced(before, empty, ["s1"], {"src1": "첫째 자료"})
    assert title == "서론 — 가" and text == "[그림] 내 그림 — 첫째 자료"


# ── 옮겨 간 글 (나누기·합치기) ───────────────────────────────
LONG = "배수로의 막힘은 비가 온 뒤에 눈에 띄게 늘었다."
CHECKS = [{"text": LONG, "reason": "원문과 견주어 보십시오."}]


def moving(change) -> list:
    """p1 에 긴 글과 표시가 있는 판에서 고친 결과의 문단들."""
    base = NOW.model_dump(mode="json")
    base["chapters"][0]["sections"][0]["blocks"][0] |= {
        "text": f"{LONG} 뒷말이다.", "quote": False, "bold": [], "checks": CHECKS
    }  # fmt: skip
    now = FinalReport.model_validate(base)
    change(base["chapters"][0]["sections"][0]["blocks"], base)
    made = report_edit.guard(now, base, CFG)
    assert report_edit.guard(now, made.model_dump(mode="json"), CFG) == made
    return first(made)


def test_a_moved_sentence_brings_its_source_and_its_check():
    def split(b, _):
        b[0]["text"] = "뒷말이다."
        b.insert(1, {"kind": "paragraph", "id": "n1", "text": LONG})

    old, new = moving(split)[:2]
    assert new.refs == old.refs and new.refs and new.origin == "user"
    assert [c.text for c in new.checks] == [LONG] and not old.checks


def test_a_copied_sentence_brings_nothing():
    """있던 자리에 그대로 있는 글은 옮긴 것이 아니다."""

    def copied(b, _):
        b.insert(1, {"kind": "paragraph", "id": "n1", "text": LONG})

    assert moving(copied)[1].refs == []


def test_a_moved_sentence_brings_its_source_among_new_words():
    """옮긴 문장이 그대로면 앞뒤에 새로 쓴 말이 붙어도 출처와 표시가 따라간다."""

    def rewritten(b, _):
        b[0]["text"] = "짧게."
        b.insert(1, {"kind": "paragraph", "id": "n1", "text": LONG + " 새로 지은 말이다."})

    old, new = moving(rewritten)[:2]
    assert new.refs == old.refs != [] and [c.text for c in new.checks] == [LONG]


def test_a_sentence_copied_out_of_a_paragraph_that_changed_brings_nothing():
    def copied(b, _):
        b[0]["text"] += " 덧붙인 말이다."
        b.insert(1, {"kind": "paragraph", "id": "n1", "text": LONG})

    old, new = moving(copied)[:2]
    assert (new.refs, new.checks) == ([], []) and [c.text for c in old.checks] == [LONG]


def test_a_piece_cut_in_the_middle_of_a_sentence_keeps_the_source():
    def cut(b, _):
        b[0]["text"] = LONG[:12]
        b.insert(1, {"kind": "paragraph", "id": "n1", "text": LONG[12:]})

    assert moving(cut)[1].refs == moving(cut)[0].refs != []


@pytest.mark.parametrize("checked", [True, False])
def test_a_short_sentence_moves_with_what_it_had(checked):
    """짧아도 문장이 통째로 같으면 옮긴 것이다."""
    data = NOW.model_dump(mode="json")
    blocks = data["chapters"][0]["sections"][0]["blocks"]
    notes = [{"text": "비가 왔다.", "reason": "x"}] if checked else []
    blocks[0] |= {"text": "비가 왔다.", "quote": False, "bold": [], "checks": notes}
    now = FinalReport.model_validate(data)
    blocks[0] = {"kind": "paragraph", "id": "n1", "text": "새로 쓴 말이다. 비가 왔다."}
    made = first(report_edit.guard(now, data, CFG))[0]
    assert made.refs == first(now)[0].refs and len(made.checks) == len(notes)


def test_the_same_check_is_not_kept_twice():
    """같은 문장과 표시가 있는 두 문단을 합쳤다."""
    data = NOW.model_dump(mode="json")
    blocks = data["chapters"][0]["sections"][0]["blocks"]
    blocks[0] |= {"text": LONG, "quote": False, "bold": [], "checks": CHECKS}
    blocks[1] |= {"text": LONG, "needs": [], "checks": CHECKS}
    now = FinalReport.model_validate(data)
    blocks.pop(1)
    blocks[0]["text"] = f"{LONG} {LONG}"
    assert len(first(report_edit.guard(now, data, CFG))[0].checks) == 1


def test_a_changed_or_new_sentence_brings_nothing():
    def rewritten(b, _):
        b[0]["text"] = "짧게."
        b.insert(1, {"kind": "paragraph", "id": "n1", "text": LONG.replace("막힘", "넘침")})

    new = moving(rewritten)[1]
    assert (new.refs, new.checks) == ([], [])


def test_spaces_do_not_part_a_sentence_from_its_check():
    def spaced(b, _):
        b[0]["text"] = "뒷말이다."
        text = LONG.replace("비가 온", "비 가  온")
        b.insert(1, {"kind": "paragraph", "id": "n1", "text": text})

    [check] = moving(spaced)[1].checks
    assert "비 가  온" in check.text


def test_sent_sources_and_checks_of_a_new_paragraph_are_not_taken():
    def forged(b, _):
        b.insert(1, {"kind": "paragraph", "id": "n1", "text": "새로 쓴 긴 글이다. 정말이다.",
                     "refs": [REF], "checks": [{"text": "새로", "reason": "x"}]})  # fmt: skip

    made = moving(forged)[1]
    assert made.refs == [] and made.checks == []


def test_a_paragraph_that_came_back_with_another_number_is_the_old_one():
    """지웠다가 실행 취소로 되돌린 문단 — 편집 화면은 새 번호로 보낸다."""
    whole = NOW.model_dump(mode="json")
    whole["chapters"][0]["sections"][0]["blocks"][0] |= {"text": LONG, "quote": False, "bold": []}
    before = FinalReport.model_validate(whole)
    cut = before.model_dump(mode="json")
    cut["chapters"][0]["sections"][0]["blocks"].pop(0)
    now = FinalReport.model_validate(cut)
    cut["chapters"][0]["sections"][0]["blocks"].insert(
        0, {"kind": "paragraph", "id": "u1-1", "text": LONG, "origin": "user"}
    )
    made = first(report_edit.guard(now, cut, CFG, [before]))[0]
    assert made.refs == first(before)[0].refs and made.origin == "ai"


def test_a_check_moves_even_when_the_paragraph_has_no_source():
    def split(b, _):
        b[0] |= {"text": "뒷말이다."}
        b.insert(1, {"kind": "paragraph", "id": "n1", "text": LONG})

    base = NOW.model_dump(mode="json")
    base["chapters"][0]["sections"][0]["blocks"][0] |= {
        "text": f"{LONG} 뒷말이다.", "quote": False, "bold": [], "checks": CHECKS, "refs": []
    }  # fmt: skip
    now = FinalReport.model_validate(base)
    split(base["chapters"][0]["sections"][0]["blocks"], base)
    assert [c.text for c in first(report_edit.guard(now, base, CFG))[1].checks] == [LONG]


def test_a_short_paragraph_inside_a_new_one_is_not_a_merge():
    """짧은 말은 다른 글 속에 우연히 들어 있을 수 있다 — 출처를 지어 붙이지 않는다."""
    base = NOW.model_dump(mode="json")
    base["chapters"][0]["sections"][0]["blocks"][0] |= {"text": "비", "quote": False, "bold": []}
    now = FinalReport.model_validate(base)
    assert first(now)[0].refs
    blocks = base["chapters"][0]["sections"][0]["blocks"]
    blocks[0] = {"kind": "paragraph", "id": "n1", "text": "비가 온 뒤의 점검을 새로 썼다."}
    assert first(report_edit.guard(now, base, CFG))[0].refs == []


def test_a_paragraph_that_came_back_brings_its_check():
    """되돌아온 문단의 표시는 화면이 보낸 것이 아니라 앞 판의 것이다."""
    whole = NOW.model_dump(mode="json")
    blocks = whole["chapters"][0]["sections"][0]["blocks"]
    blocks[0] |= {"text": LONG, "quote": False, "bold": [], "checks": CHECKS}
    before = FinalReport.model_validate(whole)
    blocks.pop(0)
    now = FinalReport.model_validate(whole)
    blocks.insert(0, {"kind": "paragraph", "id": "u1-1", "text": LONG, "origin": "user"})
    assert first(report_edit.guard(now, whole, CFG, [before]))[0].checks == first(before)[0].checks


# ── 다른 절에 놓인 문단 ──────────────────────────────────────
def two_sections() -> dict:
    data = NOW.model_dump(mode="json")
    chapter = {"id": "c9", "title": "본문", "status": "written", "sections": [
        {"id": "s9", "title": "나", "blocks": [
            {"kind": "paragraph", "id": "p9", "text": LONG, "refs": [REF], "checks": CHECKS}]},
        {"id": "s8", "title": "다", "blocks": []},
    ]}  # fmt: skip
    data["chapters"].insert(1, chapter)
    return data


@pytest.mark.parametrize("new_id", ["p9", "u1-1"])
@pytest.mark.parametrize("home", [(0, 0), (1, 1)])
def test_a_paragraph_put_in_another_section_is_the_users_and_is_not_lost(new_id, home):
    """글은 고치지 않았어도 옮긴 것은 사람이다 — 그 장을 다시 쓰면 빠진 글로 남는다."""
    data = two_sections()
    now = FinalReport.model_validate(data)
    moved = data["chapters"][1]["sections"][0]["blocks"].pop() | {"id": new_id}
    data["chapters"][home[0]]["sections"][home[1]]["blocks"].append(moved)
    made = report_edit.guard(now, data, CFG, [now])
    chapter = made.chapters[home[0]]
    p = chapter.sections[home[1]].blocks[-1]
    assert (p.id, p.text, p.origin) == (new_id, LONG, "user")
    assert p.refs and [c.text for c in p.checks] == [LONG]
    assert report_edit.edited(chapter)
    assert report_edit.guard(made, made.model_dump(mode="json"), CFG, [made, now]) == made
    empty = [s.model_copy(update={"blocks": []}) for s in chapter.sections]
    again = report_edit.replace_chapter(made, chapter.model_copy(update={"sections": empty}))
    gone = report_edit.displaced(made, again, ["s1", "s8", "s9"])
    assert any(LONG in text for _, text in gone)


def test_a_paragraph_moved_within_its_section_is_still_the_apps():
    made = first(edited(lambda b, d: b.insert(3, b.pop(0))))
    assert next(b for b in made if b.id == "p1").origin == "ai"


def test_a_copy_of_a_paragraph_is_the_users():
    data = two_sections()
    now = FinalReport.model_validate(data)
    blocks = data["chapters"][1]["sections"][0]["blocks"]
    blocks.append({"kind": "paragraph", "id": "u1-1", "text": LONG})
    made = report_edit.guard(now, data, CFG, [now]).chapters[1].sections[0].blocks
    assert [b.origin for b in made] == ["ai", "user"]


@pytest.mark.parametrize("new_id", ["p9", "u1-1"])
def test_a_paragraph_that_came_back_is_not_its_twin_elsewhere(new_id):
    """같은 글이 다른 절에도 있다 — 되돌아온 것은 없어졌던 그 문단이다."""
    data = two_sections()
    twin = {"kind": "paragraph", "id": "p0", "text": LONG, "refs": [REF | {"page": 9}]}
    data["chapters"][0]["sections"][0]["blocks"].append(twin)
    before = FinalReport.model_validate(data)
    blocks = data["chapters"][1]["sections"][0]["blocks"]
    was = blocks.pop()
    now = FinalReport.model_validate(data)
    blocks.append(was | {"id": new_id})
    [p] = report_edit.guard(now, data, CFG, [now, before]).chapters[1].sections[0].blocks
    assert (p.origin, p.refs[0].page, len(p.checks)) == ("ai", 3, 1)
