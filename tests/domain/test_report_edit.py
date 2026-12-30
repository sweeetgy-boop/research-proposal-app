"""사람이 고친 연구보고서 받기와 앱이 바꾸기 (ADR 0137)."""

from __future__ import annotations

import pytest

from rra.composition import load_settings
from rra.config_loader import feature_config
from rra.domain.models.final_report import CheckNote, FinalReport, Paragraph, Ref
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import PlanChapter, PlanSection, ReportPlan
from rra.domain.rules import report_edit, report_moves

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


def earlier(*reports) -> report_edit.Earlier:
    return report_edit.Earlier(lambda: reports)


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
    def cut(id_):
        def change(b, _):
            b[0]["text"] = LONG[:12]
            b.insert(1, {"kind": "paragraph", "id": id_, "text": LONG[12:]})

        return change

    old, new = moving(cut("p1-1"))[:2]  # 편집 화면에서 나눈 조각의 번호
    assert new.refs == old.refs != []
    assert moving(cut("n1"))[1].refs == []  # 어디서 왔는지 모르는 짧은 토막


@pytest.mark.parametrize("said", ["배수로", "비가 왔다.", "점검 결과를 정리하였다."])
def test_a_common_phrase_does_not_bring_a_source(said):
    """흔한 말은 옮긴 것인지 새로 쓴 것인지 가릴 수 없다."""
    data = NOW.model_dump(mode="json")
    blocks = data["chapters"][0]["sections"][0]["blocks"]
    checks = [{"text": said, "reason": "x"}]
    blocks[0] |= {"text": said, "quote": False, "bold": [], "checks": checks}
    now = FinalReport.model_validate(data)
    whole = said.endswith(".")
    for text, same in (
        (said, True), (f"새로 쓴 말이다. {said}", True), (f"{said} 두 가지를 새로 썼다.", whole),
    ):  # fmt: skip
        blocks[0] = {"kind": "paragraph", "id": "n1", "text": text}
        made = first(report_edit.guard(now, data, CFG))[0]
        assert made.refs == []
        # 견주어 볼 표시는 문장이 통째로 같으면 따라간다 — 경고는 없어지는 쪽이 나쁘다
        assert [c.text for c in made.checks] == ([said] if same else [])


def test_a_long_part_of_a_sentence_is_not_the_sentence():
    def inside(b, _):
        b[0]["text"] = "뒷말이다."
        b.insert(
            1, {"kind": "paragraph", "id": "n1", "text": "그 " + LONG[:-1] + "고 새로 적었다."}
        )

    new = moving(inside)[1]
    assert (new.refs, new.checks) == ([], [])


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
    made = first(report_edit.guard(now, cut, CFG, earlier(before)))[0]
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
    assert (
        first(report_edit.guard(now, whole, CFG, earlier(before)))[0].checks
        == first(before)[0].checks
    )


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
    made = report_edit.guard(now, data, CFG, earlier(now))
    chapter = made.chapters[home[0]]
    p = chapter.sections[home[1]].blocks[-1]
    assert (p.id, p.text, p.origin) == (new_id, LONG, "user")
    assert p.refs and [c.text for c in p.checks] == [LONG]
    assert report_edit.edited(chapter)
    assert report_edit.guard(made, made.model_dump(mode="json"), CFG, earlier(made, now)) == made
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
    made = report_edit.guard(now, data, CFG, earlier(now)).chapters[1].sections[0].blocks
    assert [b.origin for b in made] == ["ai", "user"]


# ── 앞 판에서 되돌아온 문단 ────────────────────────────────────


@pytest.mark.parametrize(
    ("name", "gone", "stays", "new", "page"),
    [
        # gone·stays: (절, 번호, 쪽), new: (절, 번호) → 이어질 쪽(None = 잇지 않는다)
        ("번호가 같다", [("s9", "p9", 3)], [], ("s9", "p9"), 3),
        ("하나뿐이다", [("s9", "p9", 3)], [], ("s9", "u1-1"), 3),
        ("다른 절로", [("s9", "p9", 3)], [], ("s8", "u1-1"), 3),
        ("같은 절이 먼저", [("s8", "p8", 5), ("s9", "p9", 3)], [], ("s9", "u1-1"), 3),
        ("같은 절에 둘", [("s9", "p7", 5), ("s9", "p9", 3)], [], ("s9", "u1-1"), None),
        ("같은 절에 둘, 같은 출처", [("s9", "p7", 3), ("s9", "p9", 3)], [], ("s9", "u1-1"), 3),
        ("다른 절에 둘", [("s1", "p7", 5), ("s9", "p9", 3)], [], ("s8", "u1-1"), None),
        ("그대로 있는 것을 베낌", [], [("s9", "p9", 3)], ("s8", "u1-1"), None),
        ("번호가 같고 쌍둥이가 있다", [("s9", "p9", 3)], [("s8", "p8", 5)], ("s9", "p9"), 3),
        ("쌍둥이는 다른 절에", [("s9", "p9", 3)], [("s8", "p8", 5)], ("s9", "u1-1"), 3),
        ("쌍둥이가 있고 또 다른 절로", [("s9", "p9", 3)], [("s8", "p8", 5)], ("s1", "u1-1"), None),
    ],
)
def test_what_comes_back_from_an_earlier_version(name, gone, stays, new, page):
    data = two_sections()
    data["chapters"][1]["sections"][0]["blocks"] = []
    rooms = {s["id"]: s["blocks"] for c in data["chapters"] for s in c["sections"]}

    def put(items):
        for home, id_, n in items:
            rooms[home].append({"kind": "paragraph", "id": id_, "text": LONG,
                                "refs": [REF | {"page": n}], "checks": CHECKS})  # fmt: skip

    put(stays)
    now = FinalReport.model_validate(data)
    put(gone)
    before = FinalReport.model_validate(data)
    for home, id_, _ in gone:
        rooms[home][:] = [b for b in rooms[home] if b["id"] != id_]
    rooms[new[0]].append({"kind": "paragraph", "id": new[1], "text": LONG})
    after = FinalReport.model_validate(data)
    made, lost = report_edit.follow(now, after, {}, earlier(now, before))
    p = next(p for _, p in report_edit.report_layout.paragraphs(made) if p.id == new[1])
    assert [r.page for r in p.refs] == ([page] if page else [])
    here = not page or new[0] not in {home for home, _, _ in gone}
    assert p.origin == ("user" if here else "ai")  # 다른 절에 놓인 것은 사람이 한 일이다
    assert {x.kind for x in lost} == ({"source", "check"} if gone and not page else set())
    assert report_edit.guard(now, data, CFG, earlier(now, before)) == made


def test_one_deleted_paragraph_comes_back_once():
    data = two_sections()
    before = FinalReport.model_validate(data)
    blocks = data["chapters"][1]["sections"][0]["blocks"]
    blocks.clear()
    now = FinalReport.model_validate(data)
    blocks += [{"kind": "paragraph", "id": f"u1-{n}", "text": LONG} for n in (1, 2)]
    made = report_edit.guard(now, data, CFG, earlier(before)).chapters[1].sections[0].blocks
    assert [len(b.refs) for b in made] == [1, 0]


def test_a_short_text_that_may_have_come_back_is_told():
    data = two_sections()
    blocks = data["chapters"][1]["sections"][0]["blocks"]
    blocks[0] |= {"text": "비가 왔다.", "checks": []}
    before = FinalReport.model_validate(data)
    blocks.clear()
    now = FinalReport.model_validate(data)
    blocks.append({"kind": "paragraph", "id": "u1-1", "text": "비가 왔다."})
    after = FinalReport.model_validate(data)
    made, lost = report_edit.follow(now, after, {}, earlier(before))
    assert made.chapters[1].sections[0].blocks[0].refs == []
    assert [(x.at, x.kind) for x in lost] == [("u1-1", "source")]


def test_earlier_versions_are_read_only_when_needed():
    def load():
        raise AssertionError("읽었다")

    data = NOW.model_dump(mode="json")
    data["chapters"][0]["sections"][0]["blocks"][0]["text"] = "고친 글이다."
    report_edit.guard(NOW, data, CFG, report_edit.Earlier(load))


# ── 옮긴 글인지 가리는 경계 ────────────────────────────────────
def para(id_, text, page=0, checked=False):
    return Paragraph(
        id=id_, text=text, refs=[REF | {"page": page}] if page else [],
        checks=[{"text": text, "reason": "x"}] if checked else [],
    )  # fmt: skip


@pytest.mark.parametrize(("size", "linked"), [(19, False), (20, True)])
def test_a_sentence_is_the_same_one_only_when_long_enough(size, linked):
    text = "가나다라마바사아자차카타파하거너더러머버서어"[: size - 1] + "."
    moves = report_moves.Moves([para("p1", text, 1)], [para("n1", text)])
    assert bool(moves.to("n1").owners) is linked
    assert bool(moves.lost([para("n1", text, 1 if linked else 0)])) is not linked


def test_a_long_sentence_found_in_two_places_is_not_linked():
    before = [para("p1", LONG, 1), para("p2", LONG, 2)]
    moves = report_moves.Moves(before, [para("n1", LONG), before[1]])
    assert moves.to("n1").owners == []
    assert [(x.at, x.kind) for x in moves.lost([para("n1", LONG), before[1]])] == [("n1", "source")]


def test_one_deleted_sentence_is_linked_once():
    moves = report_moves.Moves([para("p1", LONG, 1)], [para("n1", LONG), para("n2", LONG)])
    assert [len(moves.to(n).owners) for n in ("n1", "n2")] == [1, 0]


@pytest.mark.parametrize(("size", "linked"), [(9, False), (10, True)])
def test_a_middle_piece_of_a_split_sentence(size, linked):
    text = "가나다라마바사아자차카타파하거너더러머버서어저처커터퍼허."
    made = [para("p1", text[:5]), para("p1-1", text[5 : 5 + size]), para("p1-2", text[5 + size :])]
    moves = report_moves.Moves([para("p1", text, 1)], made)
    assert bool(moves.to("p1-1").owners) is linked


def test_two_equal_paragraphs_do_not_both_become_one():
    before = [para("p1", LONG, 1), para("p2", LONG, 1, checked=True)]
    assert len(report_moves.Moves(before, [para("n1", LONG)]).to("n1").owners) == 1


def test_a_bare_number_is_not_told():
    moves = report_moves.Moves([para("p1", "1.", 1)], [para("n1", "1.")])
    assert moves.lost([para("n1", "1.")]) == []


def test_a_check_follows_its_sentence_even_when_it_is_short():
    """옮긴 문장 뒤에 떨어져 있는 짧은 문장이다. 두 곳에 있으면 두 곳에 표시한다."""
    was = para("p1", f"{LONG} 점검하였다.", 1)
    was.checks = [CheckNote(text="점검하였다.", reason="x")]
    new = para("n1", f"{LONG} 사이에 새로 쓴 말이다. 점검하였다.")
    moves = report_moves.Moves([was], [new])
    assert (moves.to("n1").owners, moves.to("n1").checks) == ([was], was.checks)
    assert "check" not in {x.kind for x in moves.lost([new])}
    more = para("n2", "점검하였다.")
    moves = report_moves.Moves([was, para("p2", "점검하였다.", 2)], [new, more])
    assert [len(moves.to(n).checks) for n in ("n1", "n2")] == [1, 1]


def test_a_linked_sentence_and_its_check_stay_together():
    """이은 문장의 표시를 다른 자리의 같은 문장에 또 달지 않고, 남의 표시를 받지도 않는다."""
    common = "비가 왔다."
    p1, p2 = para("p1", f"{LONG} {common}", 1), para("p2", common, 2, checked=True)
    p1.checks = [CheckNote(text=common, reason="y")]
    made = [para("n1", p1.text), para("n2", common)]
    moves = report_moves.Moves([p1, p2], made)
    assert [[c.reason for c in moves.to(n).checks] for n in ("n1", "n2")] == [["y"], ["x"]]


def test_a_short_sentence_with_a_past_keeps_the_check_that_moved_now():
    data = two_sections()
    blocks = data["chapters"][1]["sections"][0]["blocks"]
    old = {"kind": "paragraph", "text": "비가 왔다.", "checks": []}
    blocks[:] = [old | {"id": "p7", "refs": [REF]}]
    before = FinalReport.model_validate(data)
    check = {"text": "비가 왔다.", "reason": "x"}
    blocks[:] = [old | {"id": "p9", "text": f"{LONG} 비가 왔다.", "checks": [check]}]
    now = FinalReport.model_validate(data)
    blocks[:] = [old | {"id": "p9", "text": LONG}, old | {"id": "p7"}]
    made = report_edit.guard(now, data, CFG, earlier(before)).chapters[1].sections[0].blocks[1]
    assert (made.refs, [c.reason for c in made.checks]) == ([Ref.model_validate(REF)], ["x"])


def test_two_equal_checks_are_kept_once():
    before = [para(n, "점검하였다.", 1, checked=True) for n in ("p1", "p2")]
    moves = report_moves.Moves(before, [para("n1", "점검하였다.")])
    assert moves.to("n1").checks == before[0].checks


def test_a_split_piece_keeps_its_source_however_common_it_is():
    common = "비가 왔다."
    before = [para("p1", f"{LONG} {common}", 1), para("p2", common, 2)]
    moves = report_moves.Moves(before, [para("p1", LONG, 1), para("p1-1", common), before[1]])
    assert moves.to("p1-1").owners == [before[0]]


def test_sentences_in_another_order_are_the_same_sentences():
    was = para("p1", f"{LONG} 비가 왔다. 다시 살폈다.", 1)
    was.checks = [CheckNote(text="비가 왔다.", reason="x")]
    now = was.model_copy(update={"text": f"다시 살폈다. {LONG} 비가 왔다."})
    moves = report_moves.Moves([was], [now])
    assert (moves.left, moves.new, moves.lost([now])) == ({}, {}, [])


def test_a_dropped_check_is_told_where_the_sentence_went():
    said = "점검표 여섯 장을 살핀 사람마다 따로 적어 두었다."
    was = para("p1", f"{LONG} {said}", 1)
    was.checks = [CheckNote(text=said, reason="x")]
    changed = said.replace("여섯", "일곱")

    def told(*made):
        lost = report_moves.Moves([was], made).lost(made)
        return [x.at for x in lost if x.kind == "check"]

    stays = para("p1", LONG, 1)
    assert told(stays, para("n1", changed)) == ["n1"]
    assert told(para("p1", f"{LONG} {changed}", 1), para("n1", changed)) == ["p1"]
    assert told(stays) == ["p1"]


def test_the_other_half_of_a_split_sentence_is_told():
    """나눈 조각 하나는 이었어도, 남은 토막이 다른 문단에 섞였으면 그것도 말한다."""
    head, tail = "가나다라마바사아자차카타", "파하거너더러머버서어저처커터퍼허."
    before = [para("p1", head + tail, 1), para("p2", "다른 문단의 글이다.", 2)]
    made = [para("p1-1", tail), para("p2", f"다른 문단의 글이다. {head}", 2)]
    moves = report_moves.Moves(before, [para("p1", "새로 쓴 말이다."), *made])
    assert moves.to("p1-1").owners == [before[0]]
    assert ("p2", "source") in {(x.at, x.kind) for x in moves.lost(made)}


def test_same_source_but_another_check_cannot_be_told_apart():
    past = report_moves.Past([[("s1", para("p1", LONG, 1)), ("s1", para("p2", LONG, 1, True))]])
    found, unsure = past.back([], [("s1", para("n1", LONG))])
    assert found == {}
    assert {x.kind for x in unsure} == {"source", "check"}


def test_joining_to_a_paragraph_without_a_full_stop():
    """마침표가 없는 문단에 합쳤다 — 앞의 글이 그대로 있으면 어디서 이어졌는지 안다."""
    said = "살핀 곳마다 " + LONG.rstrip(".")
    for text in (f"측정 결과 {said}", f"{said} 측정 결과"):
        before = [para("p1", "측정 결과", 1), para("p2", said, 2)]
        moves = report_moves.Moves(before, [para("p1", text, 1)])
        assert moves.to("p1").owners == [before[1]]


def test_a_word_cut_out_of_a_sentence_is_told():
    before = [para("p1", f"두 가지 {LONG}", 1), para("p2", "다른 문단이다.", 2)]
    made = [para("p2", "다른 문단이다. 두 가지", 2)]
    moves = report_moves.Moves(before, made)
    assert [(x.at, x.kind) for x in moves.lost(made)] == [("p2", "source")]


def test_a_repeated_sentence_beside_a_moved_one_is_new():
    was = para("p1", f"{LONG} 점검 결과를 정리하였다.", 1)
    new = para("n1", f"{was.text} 점검 결과를 정리하였다.", 1)
    assert [x.kind for x in report_moves.Moves([was], [new]).lost([new])] == ["mixed"]


def test_a_new_empty_paragraph_is_not_a_deleted_empty_one():
    past = report_moves.Past([[("s1", para("p1", "", 1))]])
    assert past.back([], [("s1", para("n1", ""))]) == ({}, [])
    assert list(past.back([], [("s1", para("p1", ""))])[0]) == ["p1"]


def test_a_paragraph_moved_now_is_not_looked_up_in_the_past():
    data = two_sections()
    blocks = data["chapters"][1]["sections"][0]["blocks"]
    old = {"kind": "paragraph", "id": "p7", "text": LONG, "refs": [REF | {"page": 7}]}
    blocks[:] = [old]
    before = FinalReport.model_validate(data)
    blocks[:] = [old | {"id": "p9", "refs": [REF | {"page": 9}]}]
    now = FinalReport.model_validate(data)
    blocks[:] = [{"kind": "paragraph", "id": "u1-1", "text": LONG}]
    [p] = report_edit.guard(now, data, CFG, earlier(before)).chapters[1].sections[0].blocks
    assert [r.page for r in p.refs] == [9]
