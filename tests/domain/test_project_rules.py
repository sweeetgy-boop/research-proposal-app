"""과제 폴더 규칙 (ADR 0092) — 단계·id·기한·문서 연결·작업 문서 버전·권한. 모두 순수 함수."""

from datetime import date

import pytest

from rra.domain.models.project import (
    STAGE_LABEL,
    STAGE_ORDER,
    Deadline,
    DocKind,
    DocLink,
    Project,
    ProjectSettings,
    ProjectStage,
    WorkDoc,
    is_known_kind,
    kind_label,
)
from rra.domain.rules import project_deadlines as deadlines
from rra.domain.rules import project_docs as rules
from rra.domain.rules import project_ids as ids
from rra.domain.rules.project_docs import UNSET, DocRejected, ProjectRejected, RunBrief
from rra.domain.rules.project_stage import stage_label, stage_of, stage_steps

NOW = "2026-12-19T01:00:00+00:00"
LATER = "2026-12-20T01:00:00+00:00"
TODAY = date(2026, 12, 19)
RUN = "20261201090000-abcd1234"


def project(kinds=(), *, started=None, due=None, **extra) -> Project:
    links = [DocLink(doc_id=f"d-{i:012d}", kind=k) for i, k in enumerate(kinds)]
    return Project(
        id="p-aaaaaaaaaaaa",
        user="u1",
        title="시험 과제",
        started_on=started,
        due_on=due,
        documents=links,
        created_at=NOW,
        updated_at=NOW,
        **extra,
    )


def work_doc(**extra) -> WorkDoc:
    base = dict(
        id="d-aaaaaaaaaaaa", user="u1", kind="research_plan", created_at=NOW, updated_at=NOW
    )
    return WorkDoc(**{**base, **extra})


# ── 단계 ────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("kinds", "started", "due", "expected"),
    [
        ((), None, None, "proposal"),
        (("proposal",), None, None, "proposal"),
        (("proposal", "self_check"), None, None, "proposal"),  # 자가 점검은 제안 단계
        (("proposal", "expected_outcomes", "trend_report"), None, None, "proposal"),
        (("proposal", "feasibility_review"), None, None, "review"),
        (("proposal", "feasibility_review", "research_plan"), None, None, "plan"),
        (("proposal", "plan_self_eval"), None, None, "plan"),
        (("proposal", "research_plan"), date(2027, 1, 4), None, "plan"),  # 착수일이 아직 뒤
        (("proposal", "research_plan"), TODAY, None, "running"),  # 착수일 당일부터 수행
        (("proposal",), date(2026, 1, 1), None, "running"),
        (("proposal", "report"), None, None, "running"),  # 보고서가 있으면 수행 중
        (("proposal", "research_plan"), date(2026, 1, 1), TODAY, "running"),  # 완료예정일 당일
        (("proposal", "research_plan"), date(2026, 1, 1), date(2026, 12, 18), "done"),
        (("proposal",), None, date(2026, 12, 1), "done"),
        (("proposal", "some_future_kind"), None, None, "proposal"),  # 모르는 종류는 영향 없음
    ],
)
def test_stage_table(kinds, started, due, expected):
    assert stage_of(project(kinds, started=started, due=due), TODAY).value == expected


def test_stage_labels_and_steps_follow_the_fixed_order():
    assert [STAGE_LABEL[s] for s in STAGE_ORDER] == ["제안", "검토", "계획", "수행", "완료"]
    assert stage_label("plan") == "계획" and stage_label("nope") == ""
    steps = stage_steps(ProjectStage.PLAN)
    assert [s["state"] for s in steps] == ["done", "done", "current", "todo", "todo"]
    assert [s["key"] for s in steps] == [s.value for s in STAGE_ORDER]


# ── id·파일 이름 ────────────────────────────────────────────
def test_ids_have_an_exact_shape():
    assert ids.project_id("abc123def456") == "p-abc123def456"
    assert ids.doc_id("000000000000") == "d-000000000000"
    assert ids.is_project_id("p-abc123def456") and ids.is_doc_id("d-abc123def456")
    bad_ids = ("p-ABC123def456", "p-abc", "d-abc123def456", "p-abc123def456\n", "../x", "", None, 3)
    for bad in bad_ids:
        assert not ids.is_project_id(bad)
    assert not ids.is_doc_id("p-abc123def456")
    for bad in ("ABCDEFGHIJKL", "abc", "abc123def45/", "abc123def456x"):
        with pytest.raises(ValueError):
            ids.project_id(bad)


def test_project_id_for_run_is_stable_and_well_formed():
    first = ids.project_id_for_run(RUN)
    assert first == ids.project_id_for_run(RUN) and ids.is_project_id(first)
    assert first != ids.project_id_for_run("20261201090000-abcd1235")


@pytest.mark.parametrize("name", ["제안서 초안.hwpx", "plan_v2 (최종).hwpx", "a.txt", "원문-1.pdf"])
def test_safe_file_names_pass(name):
    assert ids.safe_file_name(name) == name


@pytest.mark.parametrize(
    "name",
    [
        "../secret",
        "a/b.txt",
        "a\\b.txt",
        ".hidden",
        "..",
        "a..b",
        "",
        " ",
        "x" * 121,
        "con\x00.txt",
        "줄\n바꿈.txt",
        "끝점.",
        None,
        3,
    ],
)
def test_unsafe_file_names_are_refused(name):
    assert ids.safe_file_name(name) is None


# ── 기한 ────────────────────────────────────────────────────
def test_own_deadline_is_only_the_due_date():
    assert deadlines.own_deadlines(project()) == []
    found = deadlines.own_deadlines(project(due=date(2027, 3, 1)))
    assert [(d.key, d.label, d.date, d.basis) for d in found] == [
        ("due_on", "완료예정일", date(2027, 3, 1), "")
    ]


def test_deadlines_merge_by_date_and_pick_the_next_one():
    a = Deadline(key="kickoff", label="착수 보고", date=date(2027, 1, 20), basis="세칙 제27조")
    b = Deadline(key="due_on", label="완료예정일", date=date(2027, 3, 1))
    c = Deadline(key="mid", label="중간 보고", date=date(2027, 1, 20))
    merged = deadlines.merge_deadlines([b], [a, c])
    assert [d.key for d in merged] == ["kickoff", "mid", "due_on"]  # 날짜순, 같은 날은 key 순
    assert deadlines.next_deadline(merged, TODAY).key == "kickoff"
    assert deadlines.next_deadline(merged, date(2027, 1, 20)).key == "kickoff"  # 당일도 다음 기한
    assert deadlines.next_deadline(merged, date(2027, 1, 21)).key == "due_on"
    assert deadlines.next_deadline(merged, date(2027, 3, 2)) is None
    assert deadlines.next_deadline([], TODAY) is None
    assert deadlines.days_left(b, date(2027, 2, 27)) == 2
    assert deadlines.days_left(b, date(2027, 3, 3)) == -2


def test_duplicate_deadline_keys_are_an_error_not_silently_merged():
    a = Deadline(key="due_on", label="완료예정일", date=date(2027, 3, 1))
    b = Deadline(key="due_on", label="다른 기한", date=date(2027, 4, 1))
    with pytest.raises(deadlines.DeadlineConflict):
        deadlines.merge_deadlines([a], [b])


def test_deadline_key_and_text_are_checked():
    with pytest.raises(ValueError):
        Deadline(key="Bad Key", label="x", date=TODAY)
    d = Deadline(key="k", label=" 여러\n줄 ", date=TODAY, basis="a\tb")
    assert d.label == "여러 줄" and d.basis == "a b"


# ── 권한 ────────────────────────────────────────────────────
def test_only_the_owner_reads_and_writes_admin_sees_all():
    assert rules.can_read("u1", "u1") and rules.can_write("u1", "u1")
    assert not rules.can_read("u1", "u2") and not rules.can_write("u1", "u2")
    assert not rules.can_read("", "") and not rules.can_write("", "")
    assert rules.can_read("u1", "local", admin=True) and rules.can_write("u1", "local", admin=True)


# ── 과제 만들기·고치기 ──────────────────────────────────────
def test_new_project_needs_a_title_and_sane_dates():
    made = rules.new_project("p-aaaaaaaaaaaa", "u1", "  새\n과제  ", NOW)
    assert made.title == "새 과제" and made.origin == "user" and made.title_edited
    with pytest.raises(ProjectRejected):
        rules.new_project("p-aaaaaaaaaaaa", "u1", "  \n ", NOW)
    with pytest.raises(ProjectRejected, match="완료예정일이 착수일보다"):
        rules.new_project(
            "p-aaaaaaaaaaaa", "u1", "x", NOW, started_on=date(2027, 2, 1), due_on=date(2027, 1, 1)
        )


def test_edit_project_marks_what_the_user_touched():
    base = rules.auto_project("u1", RUN, RunBrief(title="제안서 제목", updated_at=NOW), NOW)
    assert rules.edit_project(base, LATER) is base  # 바뀐 것 없음
    assert rules.edit_project(base, LATER, title="제안서 제목", due_on=None) is base
    dated = rules.edit_project(base, LATER, due_on=date(2027, 3, 1))
    assert dated.edited and not dated.title_edited and dated.updated_at == LATER
    assert rules.follows_proposal_title(dated)  # 날짜만 고쳤으면 제목은 계속 제안서를 따른다
    named = rules.edit_project(dated, LATER, title="내가 붙인 이름")
    assert named.title_edited and not rules.follows_proposal_title(named)
    cleared = rules.edit_project(named, LATER, due_on=None)
    assert cleared.due_on is None
    with pytest.raises(ProjectRejected):
        rules.edit_project(base, LATER, title="  ")
    with pytest.raises(ProjectRejected, match="완료예정일이 착수일보다"):
        rules.edit_project(dated, LATER, started_on=date(2027, 4, 1))


def test_untouched_auto_project_is_the_only_revert_target():
    auto = rules.auto_project("u1", RUN, RunBrief(title="t"), NOW)
    assert auto.id == ids.project_id_for_run(RUN) and auto.origin == "auto"
    assert rules.is_untouched_auto(auto)
    assert not rules.is_untouched_auto(rules.edit_project(auto, LATER, title="고침"))
    assert not rules.is_untouched_auto(rules.edit_project(auto, LATER, due_on=date(2027, 1, 1)))
    added = rules.attach(auto, rules.doc_link(work_doc()), LATER)
    assert not rules.is_untouched_auto(added)
    assert not rules.is_untouched_auto(rules.new_project("p-aaaaaaaaaaaa", "u1", "직접", NOW))
    moved = auto.model_copy(update={"id": "p-bbbbbbbbbbbb"})  # 그 제안서의 과제 id 가 아니다
    assert not rules.is_untouched_auto(moved)


def test_auto_project_without_a_title_gets_a_placeholder():
    assert rules.auto_project("u1", RUN, RunBrief(), NOW).title == "제목 미정"


def test_project_with_documents_cannot_be_deleted():
    rules.may_delete(project())
    with pytest.raises(ProjectRejected, match="문서가 남아"):
        rules.may_delete(project(("proposal",)))


# ── 문서 연결 ───────────────────────────────────────────────
def test_attach_replaces_the_same_document_and_respects_the_cap():
    doc = work_doc()
    p1 = rules.attach(project(), rules.doc_link(doc), LATER)
    assert [d.doc_id for d in p1.documents] == [doc.id] and p1.updated_at == LATER
    renamed = doc.model_copy(update={"title": "새 제목"})
    p2 = rules.attach(p1, rules.doc_link(renamed), LATER)
    assert len(p2.documents) == 1 and p2.documents[0].title == "새 제목"
    with pytest.raises(ProjectRejected):
        rules.attach(p2, rules.doc_link(work_doc(id="d-bbbbbbbbbbbb")), LATER, max_docs=1)
    assert rules.detach(p2, "d-none00000000", LATER) is p2
    assert rules.detach(p2, doc.id, LATER).documents == []


def test_resolve_links_fills_live_values_and_drops_what_is_gone():
    doc = work_doc(project_id="p-aaaaaaaaaaaa", title="계획서", status="done", updated_at=LATER)
    orphan = work_doc(id="d-cccccccccccc", project_id="p-aaaaaaaaaaaa", title="연결 빠진 문서")
    other = work_doc(id="d-dddddddddddd", project_id="p-zzzzzzzzzzzz")
    stored = Project(
        id="p-aaaaaaaaaaaa",
        user="u1",
        title="옛 제목",
        origin="auto",
        documents=[
            rules.run_link(RUN, RunBrief(title="옛 제목", status="running")),
            rules.run_link("20200101000000-deadbeef"),  # 지워진 제안서
            DocLink(doc_id=doc.id, kind="research_plan", title="옛 문서 제목", status="draft"),
            DocLink(doc_id="d-eeeeeeeeeeee", kind="report"),  # 지워진 문서
        ],
    )
    runs = {RUN: RunBrief(title="지금 제목", status="drafted", updated_at=LATER)}
    docs = {d.id: d for d in (doc, orphan, other)}
    seen = rules.resolve_links(stored, runs, docs)
    assert [(d.doc_id, d.source) for d in seen.documents] == [
        (RUN, "run"),
        (doc.id, "doc"),
        (orphan.id, "doc"),  # 과제를 가리키는 문서는 연결이 빠져도 보인다
    ]
    assert seen.documents[0].title == "지금 제목" and seen.documents[0].status == "drafted"
    assert seen.documents[1].title == "계획서" and seen.documents[1].status == "done"
    assert seen.title == "지금 제목"  # 자동 과제는 제목을 고치기 전까지 제안서 제목을 따른다
    assert rules.last_updated(seen) == LATER
    assert stored.title == "옛 제목" and len(stored.documents) == 4  # 저장된 것은 그대로
    fixed = stored.model_copy(update={"title_edited": True})
    assert rules.resolve_links(fixed, runs, docs).title == "옛 제목"


# ── 작업 문서 ───────────────────────────────────────────────
def test_new_doc_takes_only_known_kinds_and_never_a_proposal():
    doc = rules.new_doc("d-aaaaaaaaaaaa", "u1", NOW, kind="research_plan", title=" 계획 ")
    assert doc.version == 1 and doc.status == "draft" and doc.title == "계획"
    for kind in ("proposal", "nope", "", None, "Research_Plan"):
        with pytest.raises(DocRejected):
            rules.new_doc("d-aaaaaaaaaaaa", "u1", NOW, kind=kind)
    with pytest.raises(DocRejected):
        rules.new_doc("d-aaaaaaaaaaaa", "u1", NOW, kind="report", form_id="Bad Form")
    with pytest.raises(DocRejected):
        rules.new_doc("d-aaaaaaaaaaaa", "u1", NOW, kind="report", status="published")


def test_every_listed_kind_has_a_label_and_unknown_kinds_do_not_break():
    assert all(kind_label(k) != "문서" for k in DocKind)
    assert kind_label("some_future_kind") == "문서" and not is_known_kind("some_future_kind")
    link = DocLink(doc_id="d-aaaaaaaaaaaa", kind="some_future_kind")  # 읽을 때는 꼴만 본다
    assert link.kind == "some_future_kind"
    with pytest.raises(ValueError):
        DocLink(doc_id="d-aaaaaaaaaaaa", kind="Bad Kind")


def test_saving_the_same_content_makes_no_new_version():
    doc = work_doc(title="계획", content={"values": {"a": "1", "b": ["x"]}})
    assert rules.revise(doc, LATER) is None
    assert (
        rules.revise(doc, LATER, title="계획", content={"values": {"b": ["x"], "a": "1"}}) is None
    )
    assert rules.same_content(doc, status="draft", meta={})
    changed = rules.revise(doc, LATER, content={"values": {"a": "2", "b": ["x"]}})
    assert changed.version == 2 and changed.updated_at == LATER and changed.created_at == NOW
    assert changed.title == "계획" and doc.version == 1  # 원래 문서는 그대로
    done = rules.revise(changed, LATER, status="done", title="계획 (완료)")
    assert done.version == 3 and done.status == "done" and done.title == "계획 (완료)"
    assert rules.revise(doc, LATER, meta={"from": "proposal"}).meta == {"from": "proposal"}
    assert UNSET is not None and repr(UNSET) == "UNSET"


def test_content_is_checked_for_shape_and_size():
    doc = work_doc()
    with pytest.raises(DocRejected, match="너무 큽니다"):
        rules.revise(doc, LATER, content={"text": "가" * 2000}, max_bytes=1024)
    with pytest.raises(DocRejected):
        rules.revise(doc, LATER, content=["not", "a", "dict"])
    with pytest.raises(DocRejected):
        rules.revise(doc, LATER, content={"x": object()})
    with pytest.raises(DocRejected):
        rules.revise(doc, LATER, status="published")
    assert rules.content_bytes({"a": "가"}) == len('{"a": "가"}'.encode())


def test_titles_are_single_lines_and_versions_are_bounded():
    assert work_doc(title="줄\n바꿈\t제목").title == "줄 바꿈 제목"
    assert len(work_doc(title="가" * 500).title) == 200
    with pytest.raises(ValueError):
        work_doc(version=0)
    with pytest.raises(ValueError):
        Project(id="p-aaaaaaaaaaaa", user="u", started_on=date(2027, 2, 1), due_on=date(2027, 1, 1))


def test_settings_defaults_and_unknown_keys():
    cfg = ProjectSettings()
    assert cfg.enabled and cfg.max_doc_bytes == 1_048_576 and cfg.max_file_bytes == 20 * 1_048_576
    with pytest.raises(ValueError):
        ProjectSettings(enabeld=False)
