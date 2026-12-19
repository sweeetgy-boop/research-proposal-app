"""ProjectManager (ADR 0092) — 소유자 격리, 기존 제안서의 자동 편입(멱등), 되돌리기, 작업 문서.

제안서 파일이 한 글자도 바뀌지 않는지는 실제 파일 저장소에서 해시로 견준다. 자료는 지어낸 것이다.
"""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

import pytest

from rra.adapters.runs import FileRunStore
from rra.application.ports import DocFileRejected, DocNotFound, ProjectNotFound
from rra.application.services.project_manager import (
    DocConflict,
    DocRejected,
    ProjectManager,
    ProjectRejected,
)
from rra.application.services.run_titles import StoredRuns
from rra.domain.models import ProposalRequest
from rra.domain.models.project import ProjectSettings
from rra.domain.rules.project_ids import project_id_for_run
from tests.fakes import InMemoryRunStore

TODAY = date(2026, 12, 19)
REQ = dict(
    current_state="선로 배수 불량으로 노반 침하가 반복됨",
    root_cause="배수로 막힘",
    limitation="점검 주기가 길다",
    goal="배수 개선",
)


class Clock:
    def __init__(self):
        self.n = 0

    def __call__(self) -> str:
        self.n += 1
        return f"2026-12-19T00:00:{self.n:02d}+00:00"


def make(store=None, **settings):
    store = store if store is not None else InMemoryRunStore()
    tokens = iter(f"{i:012d}" for i in range(1, 10_000))
    manager = ProjectManager(
        store,
        StoredRuns(store),
        settings=ProjectSettings(**settings),
        clock=Clock(),
        today=lambda: TODAY,
        token=lambda: next(tokens),
    )
    return manager, store


def add_run(store, user="u1", title="배수 개선 연구", status="drafted"):
    state = store.create(user, ProposalRequest(**REQ, title_hint=title), ["retrieve"], "2026-12-01")
    state.status = status
    store.save_state(state)
    return state.run_id


# ── 기존 제안서 → 과제 ──────────────────────────────────────
def test_listing_adopts_each_orphan_proposal_once():
    manager, store = make()
    first, second = add_run(store, title="첫 제안"), add_run(store, title="둘째 제안")
    projects = manager.list_projects("u1")
    assert sorted(p.title for p in projects) == ["둘째 제안", "첫 제안"]
    assert {p.id for p in projects} == {project_id_for_run(first), project_id_for_run(second)}
    for p in projects:
        assert p.origin == "auto" and [d.kind for d in p.documents] == ["proposal"]
        assert p.documents[0].source == "run" and p.documents[0].status == "drafted"
    assert manager.adopt_orphan_runs("u1") == 0  # 멱등
    assert len(manager.list_projects("u1")) == 2 and len(store.list_projects("u1")) == 2
    third = add_run(store, title="셋째 제안")  # 앞으로 만드는 제안서도 같은 길로 들어간다
    assert manager.adopt_orphan_runs("u1", dry_run=True) == 1
    assert len(store.list_projects("u1")) == 2  # dry-run 은 쓰지 않는다
    assert manager.project_of_run("u1", third) is None
    assert manager.ensure_project_for_run("u1", third).id == project_id_for_run(third)
    assert manager.ensure_project_for_run("u1", third).id == project_id_for_run(third)
    assert len(store.list_projects("u1")) == 3
    with pytest.raises(ProjectNotFound):
        manager.ensure_project_for_run("u1", "20200101000000-deadbeef")
    with pytest.raises(ProjectNotFound):
        manager.ensure_project_for_run("u2", third)  # 남의 제안서


def test_auto_project_title_follows_the_proposal_until_the_user_renames_it():
    manager, store = make()
    run_id = add_run(store, title="처음 가제")
    pid = manager.list_projects("u1")[0].id
    store.save_request("u1", run_id, ProposalRequest(**REQ, title_hint="고친 가제"))
    assert manager.get_project("u1", pid).title == "고친 가제"
    dated = manager.update_project("u1", pid, due_on=date(2027, 3, 1))
    assert dated.title == "고친 가제" and dated.due_on == date(2027, 3, 1)
    store.save_request("u1", run_id, ProposalRequest(**REQ, title_hint="또 고친 가제"))
    assert manager.get_project("u1", pid).title == "또 고친 가제"  # 날짜만 고쳤으면 계속 따라간다
    renamed = manager.update_project("u1", pid, title="내가 붙인 과제 이름")
    assert renamed.title == "내가 붙인 과제 이름"
    store.save_request("u1", run_id, ProposalRequest(**REQ, title_hint="세 번째 가제"))
    assert manager.get_project("u1", pid).title == "내가 붙인 과제 이름"
    assert manager.get_project("u1", pid).documents[0].title == "세 번째 가제"


def test_purged_proposal_drops_out_of_the_folder_view():
    manager, store = make()
    run_id = add_run(store)
    pid = manager.list_projects("u1")[0].id
    store.delete_run("u1", run_id)
    assert manager.get_project("u1", pid).documents == []
    assert len(store.load_project("u1", pid).documents) == 1  # 저장된 연결은 그대로
    manager.delete_project("u1", pid)  # 빈 과제는 지울 수 있다
    assert manager.list_projects("u1") == []


def _hashes(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and "_projects" not in p.parts and "_docs" not in p.parts
    }


def test_migrate_and_revert_never_touch_proposal_files(tmp_path):
    root = tmp_path / "runs"
    manager, store = make(FileRunStore(root))
    for user, titles in {"u1": ["가", "나", "다"], "u2": ["라"]}.items():
        for title in titles:
            add_run(store, user=user, title=title)
    before = _hashes(root)
    assert len(before) == 8  # 제안서 4건 × (state.json, request.json)

    dry = manager.migrate(dry_run=True)
    assert (dry.users, dry.proposals, dry.already, dry.created, dry.dry_run) == (2, 4, 0, 4, True)
    assert not list(root.rglob("_projects")) and _hashes(root) == before

    done = manager.migrate()
    assert (done.users, done.proposals, done.already, done.created) == (2, 4, 0, 4)
    again = manager.migrate()
    assert (again.proposals, again.already, again.created) == (4, 4, 0)  # 멱등
    assert _hashes(root) == before  # 제안서 파일은 바이트까지 그대로
    assert len(store.list_projects("u1")) == 3 and len(store.list_projects("u2")) == 1

    # 손댄 과제: 제목을 고친 것, 날짜를 넣은 것, 문서를 더한 것 — 되돌리기가 남긴다
    mine = store.list_projects("u1")
    manager.update_project("u1", mine[0].id, title="고친 제목")
    manager.create_doc("u1", kind="research_plan", title="계획서", project_id=mine[1].id)
    manager.update_project("u2", store.list_projects("u2")[0].id, due_on=date(2027, 1, 1))
    made = manager.create_project("u2", "직접 만든 과제")

    preview = manager.revert(dry_run=True)
    assert (preview.removed, preview.kept_touched, preview.kept_user) == (1, 3, 1)
    assert len(store.list_projects("u1")) == 3  # dry-run 은 지우지 않는다
    result = manager.revert()
    assert (result.removed, result.kept_touched, result.kept_user) == (1, 3, 1)
    left = {p.id for p in store.list_projects("u1")}
    assert left == {mine[0].id, mine[1].id}
    assert [p.id for p in store.list_projects("u2")][-1] == made.id
    assert _hashes(root) == before  # 되돌려도 제안서는 그대로
    assert len(store.list_docs("u1")) == 1  # 작업 문서도 그대로
    assert manager.revert().removed == 0


def test_reports_carry_counts_only():
    manager, store = make()
    add_run(store, title="밖으로 나가면 안 되는 제목")
    text = repr(manager.migrate()) + repr(manager.revert(dry_run=True))
    assert "u1" not in text and "제목" not in text


# ── 과제 ────────────────────────────────────────────────────
def test_owner_isolation_for_projects():
    manager, _ = make()
    mine = manager.create_project("u1", "내 과제", due_on=date(2027, 3, 1))
    assert manager.get_project("u1", mine.id).title == "내 과제"
    for call in (
        lambda: manager.get_project("u2", mine.id),
        lambda: manager.update_project("u2", mine.id, title="남이 고침"),
        lambda: manager.delete_project("u2", mine.id),
        lambda: manager.create_doc("u2", kind="report", project_id=mine.id),
        lambda: manager.get_project("u1", "../../etc"),
    ):
        with pytest.raises(ProjectNotFound):
            call()
    assert manager.list_projects("u2") == []
    assert manager.find_project_owner(mine.id) == "u1"
    assert manager.find_project_owner("p-zzzzzzzzzzzz") is None
    assert manager.find_project_owner("../x") is None


def test_project_edit_delete_and_limits():
    manager, _ = make(max_projects=2)
    a = manager.create_project("u1", "가")
    manager.create_project("u1", "나")
    with pytest.raises(ProjectRejected, match="2건까지"):
        manager.create_project("u1", "다")
    with pytest.raises(ProjectRejected, match="완료예정일이 착수일보다"):
        manager.update_project("u1", a.id, started_on=date(2027, 2, 1), due_on=date(2027, 1, 1))
    doc = manager.create_doc("u1", kind="report", title="중간 보고서", project_id=a.id)
    with pytest.raises(ProjectRejected, match="문서가 남아"):
        manager.delete_project("u1", a.id)
    manager.delete_doc("u1", doc.id)
    manager.delete_project("u1", a.id)
    with pytest.raises(ProjectNotFound):
        manager.get_project("u1", a.id)


def test_projects_list_most_recently_changed_first():
    manager, store = make()
    old = manager.create_project("u1", "먼저 만든 과제")
    new = manager.create_project("u1", "나중에 만든 과제")
    assert [p.id for p in manager.list_projects("u1")] == [new.id, old.id]
    manager.create_doc("u1", kind="report", title="보고서", project_id=old.id)
    assert [p.id for p in manager.list_projects("u1")] == [old.id, new.id]


# ── 작업 문서 ───────────────────────────────────────────────
def test_doc_lifecycle_versions_and_links():
    manager, store = make()
    project = manager.create_project("u1", "과제")
    doc = manager.create_doc(
        "u1",
        kind="research_plan",
        title="연구계획서",
        project_id=project.id,
        form_id="bylaw_annex03",
        content={"values": {"title": "배수 개선"}},
    )
    assert doc.version == 1 and doc.project_id == project.id and doc.form_id == "bylaw_annex03"
    link = manager.get_project("u1", project.id).documents[0]
    assert (link.doc_id, link.kind, link.source, link.title) == (
        doc.id,
        "research_plan",
        "doc",
        "연구계획서",
    )

    same = manager.save_doc("u1", doc.id, content={"values": {"title": "배수 개선"}})
    assert not same.saved and same.doc.version == 1  # 같은 내용 저장은 새 버전 없음
    assert store.doc_versions("u1", doc.id) == [1]

    saved = manager.save_doc(
        "u1", doc.id, content={"values": {"title": "배수 개선 2"}}, status="done", base_version=1
    )
    assert saved.saved and saved.doc.version == 2 and saved.doc.status == "done"
    with pytest.raises(DocConflict):
        manager.save_doc("u1", doc.id, title="늦은 저장", base_version=1)
    with pytest.raises(DocRejected):
        manager.save_doc("u1", doc.id, status="published")
    assert [v.version for v in manager.doc_versions("u1", doc.id)] == [1, 2]
    assert manager.get_doc("u1", doc.id, 1).content == {"values": {"title": "배수 개선"}}
    with pytest.raises(DocNotFound):
        manager.get_doc("u1", doc.id, 9)
    assert manager.get_project("u1", project.id).documents[0].status == "done"

    assert [d.id for d in manager.list_docs("u1", project_id=project.id)] == [doc.id]
    assert manager.list_docs("u1", kind="report") == []
    manager.delete_doc("u1", doc.id)
    assert manager.get_project("u1", project.id).documents == []
    with pytest.raises(DocNotFound):
        manager.get_doc("u1", doc.id)


def test_owner_isolation_for_docs_and_files():
    manager, _ = make(max_doc_bytes=2048)
    doc = manager.create_doc("u1", kind="trend_report", title="동향")  # 과제 없이도 만들 수 있다
    assert doc.project_id is None
    manager.save_file("u1", doc.id, "원문.hwpx", b"abc")
    assert manager.list_files("u1", doc.id) == ["원문.hwpx"]
    assert manager.load_file("u1", doc.id, "원문.hwpx") == b"abc"
    for call in (
        lambda: manager.get_doc("u2", doc.id),
        lambda: manager.save_doc("u2", doc.id, title="남이 고침"),
        lambda: manager.delete_doc("u2", doc.id),
        lambda: manager.doc_versions("u2", doc.id),
        lambda: manager.load_file("u2", doc.id, "원문.hwpx"),
        lambda: manager.save_file("u2", doc.id, "x.txt", b"x"),
        lambda: manager.get_doc("u1", "../../etc"),
    ):
        with pytest.raises(DocNotFound):
            call()
    with pytest.raises(DocFileRejected):
        manager.save_file("u1", doc.id, "../밖.txt", b"x")
    with pytest.raises(DocRejected, match="너무 큽니다"):
        manager.save_doc("u1", doc.id, content={"text": "가" * 2000})
    with pytest.raises(DocRejected):
        manager.create_doc("u1", kind="proposal")
    assert (
        manager.find_doc_owner(doc.id) == "u1" and manager.find_doc_owner("d-zzzzzzzzzzzz") is None
    )


def test_store_limits_come_from_settings(tmp_path):
    from rra.composition import build_project_manager
    from rra.settings import Settings

    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "projects.yaml").write_text(
        "max_file_bytes: 2048\nmax_files_per_doc: 1\n", encoding="utf-8"
    )
    settings = Settings(
        _env_file=None,
        config_dir=tmp_path / "config",
        runs_dir=tmp_path / "runs",
        data_dir=tmp_path / "data",
    )
    manager = build_project_manager(settings)
    assert isinstance(manager.store, FileRunStore) and manager.enabled
    doc = manager.create_doc("u1", kind="report")
    manager.save_file("u1", doc.id, "a.txt", b"x")
    with pytest.raises(DocFileRejected):
        manager.save_file("u1", doc.id, "b.txt", b"x")  # 문서당 파일 수
    with pytest.raises(DocFileRejected):
        manager.save_file("u1", doc.id, "a.txt", b"x" * 4096)  # 파일 크기
