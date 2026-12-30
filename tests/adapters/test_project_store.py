"""과제 폴더·작업 문서 저장 (ADR 0092) — RunStorePort 구현 3개가 같은 동작을 한다.

파일 저장소는 여기에 더해 권한(700/600), `_` 폴더가 run 목록·보존 기간 삭제에 끼지 않는 것, 백업
묶음·복원에 함께 들어가는 것, 첨부 파일 이름의 경로 탈출 차단을 본다. 자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import stat
from datetime import UTC, datetime

import pytest

from rra.adapters.fake import InMemoryRunStore as FakeModeStore
from rra.adapters.runs import FileRunStore
from rra.adapters.runs.archive import TarRunArchive
from rra.application.ports import (
    DocFileRejected,
    DocNotFound,
    DocUnreadable,
    ProjectNotFound,
    ProjectUnreadable,
    RunNotFound,
    RunStorePort,
)
from rra.application.usecases.purge_runs import PurgeRuns
from rra.domain.models import ProposalRequest
from rra.domain.models.project import DocLink, Project, WorkDoc
from tests.fakes import InMemoryRunStore as TestStore

NOW = "2026-12-19T01:00:00+00:00"
PID, PID2 = "p-aaaaaaaaaaaa", "p-bbbbbbbbbbbb"
DID, DID2 = "d-aaaaaaaaaaaa", "d-bbbbbbbbbbbb"
REQ = dict(
    current_state="선로 배수 불량으로 노반 침하가 반복됨",
    root_cause="배수로 막힘",
    limitation="점검 주기가 길다",
    goal="배수 개선",
)


@pytest.fixture(params=["file", "fake_mode", "test_double"])
def store(request, tmp_path):
    if request.param == "file":
        return FileRunStore(tmp_path / "runs")
    return FakeModeStore() if request.param == "fake_mode" else TestStore()


def a_project(pid=PID, user="u1", **extra) -> Project:
    return Project(**{"id": pid, "user": user, "title": "시험 과제", "created_at": NOW, **extra})


def a_doc(did=DID, user="u1", **extra) -> WorkDoc:
    base = dict(id=did, user=user, kind="research_plan", title="계획서", created_at=NOW)
    return WorkDoc(**{**base, **extra})


def test_every_implementation_is_a_run_store(store):
    assert isinstance(store, RunStorePort)


# ── 과제 ────────────────────────────────────────────────────
def test_project_round_trip_and_owner_isolation(store):
    link = DocLink(doc_id="20261201090000-abcd1234", kind="proposal", source="run")
    store.save_project(a_project(documents=[link], origin="auto"))
    got = store.load_project("u1", PID)
    assert got.title == "시험 과제" and got.documents == [link] and got.origin == "auto"
    with pytest.raises(ProjectNotFound):
        store.load_project("u2", PID)  # 남의 과제
    with pytest.raises(ProjectNotFound):
        store.load_project("u1", PID2)
    assert store.list_projects("u2") == []
    got.title = "바뀐 제목"  # 돌려받은 것을 고쳐도 저장된 것은 그대로
    assert store.load_project("u1", PID).title == "시험 과제"


def test_projects_list_in_creation_order_and_delete(store):
    store.save_project(a_project(PID2, created_at="2026-12-20T00:00:00+00:00"))
    store.save_project(a_project(PID, created_at="2026-12-19T00:00:00+00:00"))
    assert [p.id for p in store.list_projects("u1")] == [PID, PID2]
    store.delete_project("u1", PID)
    assert [p.id for p in store.list_projects("u1")] == [PID2]
    with pytest.raises(ProjectNotFound):
        store.delete_project("u1", PID)
    assert "u1" in store.list_users()  # 과제만 있는 사용자도 나온다


def test_create_project_writes_only_when_absent(store):
    """새 과제는 없을 때만 쓴다 — 이미 있는 과제(고친 것)를 새 과제로 덮어쓰지 않는다."""
    assert store.project_ids("u1") == []
    assert store.create_project(a_project(title="처음")) is True
    assert store.create_project(a_project(title="두 번째 — 쓰이면 안 된다")) is False
    assert store.load_project("u1", PID).title == "처음"
    assert store.create_project(a_project(PID2)) is True
    assert store.project_ids("u1") == [PID, PID2] and store.project_ids("u2") == []
    assert store.create_project(a_project(user="u2")) is True  # 다른 사람의 같은 id 는 별개
    store.save_project(a_project(title="고쳐 쓰기"))  # 읽은 과제를 고쳐 쓰는 것은 save
    assert store.load_project("u1", PID).title == "고쳐 쓰기"
    store.delete_project("u1", PID)
    assert store.project_ids("u1") == [PID2]
    with pytest.raises(ProjectNotFound):
        store.create_project(a_project("../x"))


@pytest.mark.parametrize("bad", ["../x", "p-ABCDEFGHIJKL", "p-short", "", "d-aaaaaaaaaaaa"])
def test_bad_project_ids_are_not_found_not_paths(store, bad):
    with pytest.raises(ProjectNotFound):
        store.load_project("u1", bad)
    with pytest.raises(ProjectNotFound):
        store.delete_project("u1", bad)


# ── 작업 문서 ───────────────────────────────────────────────
def test_doc_versions_are_kept_one_file_each(store):
    v1 = a_doc(content={"values": {"a": "1"}})
    store.save_doc(v1)
    v2 = v1.model_copy(update={"version": 2, "content": {"values": {"a": "2"}}, "status": "done"})
    store.save_doc(v2)
    assert store.load_doc("u1", DID).version == 2
    assert store.doc_versions("u1", DID) == [1, 2]
    assert store.load_doc_version("u1", DID, 1).content == {"values": {"a": "1"}}
    assert store.load_doc_version("u1", DID, 2).status == "done"
    assert store.load_doc_version("u1", DID, 3) is None
    with pytest.raises(ValueError):
        store.load_doc_version("u1", DID, 0)
    with pytest.raises(DocNotFound):
        store.load_doc("u2", DID)  # 남의 문서
    with pytest.raises(DocNotFound):
        store.doc_versions("u1", DID2)


def test_docs_list_and_delete(store):
    store.save_doc(a_doc(DID2, created_at="2026-12-20T00:00:00+00:00"))
    store.save_doc(a_doc(DID, created_at="2026-12-19T00:00:00+00:00", project_id=PID))
    assert [d.id for d in store.list_docs("u1")] == [DID, DID2]
    assert store.list_docs("u2") == []
    store.save_doc_file("u1", DID, "원문.hwpx", b"abc")
    store.delete_doc("u1", DID)
    assert [d.id for d in store.list_docs("u1")] == [DID2]
    with pytest.raises(DocNotFound):
        store.delete_doc("u1", DID)
    with pytest.raises(DocNotFound):
        store.list_doc_files("u1", DID)


@pytest.mark.parametrize("bad", ["../x", "d-ABCDEFGHIJKL", "d-short", "", "p-aaaaaaaaaaaa"])
def test_bad_doc_ids_are_not_found_not_paths(store, bad):
    with pytest.raises(DocNotFound):
        store.load_doc("u1", bad)
    with pytest.raises(DocNotFound):
        store.delete_doc("u1", bad)


def test_doc_files_round_trip_with_checked_names_and_size(store):
    store.save_doc(a_doc())
    store.save_doc_file("u1", DID, "제안서 원문.hwpx", b"\x00\x01binary")
    store.save_doc_file("u1", DID, "a.txt", b"one")
    store.save_doc_file("u1", DID, "a.txt", b"two")  # 같은 이름은 덮어쓴다
    assert store.list_doc_files("u1", DID) == ["a.txt", "제안서 원문.hwpx"]
    assert store.load_doc_file("u1", DID, "a.txt") == b"two"
    assert store.load_doc_file("u1", DID, "제안서 원문.hwpx") == b"\x00\x01binary"
    assert store.load_doc_file("u1", DID, "없음.txt") is None
    for bad in ("../doc.json", "a/b.txt", "..", ".hidden", "x\x00y", "", "초안.tmp", "원문.lock"):
        with pytest.raises(DocFileRejected):
            store.save_doc_file("u1", DID, bad, b"x")
        with pytest.raises(DocFileRejected):
            store.load_doc_file("u1", DID, bad)
    store.max_doc_file_bytes = 4
    with pytest.raises(DocFileRejected):
        store.save_doc_file("u1", DID, "big.bin", b"12345")
    store.max_doc_files = 2
    with pytest.raises(DocFileRejected):
        store.save_doc_file("u1", DID, "c.txt", b"x")
    store.save_doc_file("u1", DID, "a.txt", b"x")  # 있는 이름은 상한과 무관하게 바꿀 수 있다
    with pytest.raises(DocNotFound):
        store.save_doc_file("u1", DID2, "a.txt", b"x")
    with pytest.raises(DocNotFound):
        store.load_doc_file("u2", DID, "a.txt")


def test_projects_and_docs_never_show_up_as_runs(store):
    state = store.create("u1", ProposalRequest(**REQ), ["retrieve"], NOW)
    store.save_project(a_project())
    store.save_doc(a_doc())
    assert [s.run_id for s in store.list_runs("u1")] == [state.run_id]
    for name in ("_projects", "_docs", PID, DID):
        with pytest.raises(RunNotFound):
            store.load_state("u1", name)
    store.delete_run("u1", state.run_id)  # 제안서를 지워도 과제·문서는 남는다
    assert store.load_project("u1", PID).id == PID and store.load_doc("u1", DID).id == DID


# ── 파일 저장소만 ───────────────────────────────────────────
def _mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_files_are_owner_only(tmp_path):
    root = tmp_path / "runs"
    store = FileRunStore(root)
    store.save_project(a_project())
    store.save_doc(a_doc())
    store.save_doc_file("u1", DID, "원문.hwpx", b"abc")
    folders = [
        root / "u1",
        root / "u1" / "_projects",
        root / "u1" / "_docs",
        root / "u1" / "_docs" / DID,
        root / "u1" / "_docs" / DID / "versions",
        root / "u1" / "_docs" / DID / "files",
    ]
    files = [
        root / "u1" / "_projects" / f"{PID}.json",
        root / "u1" / "_docs" / DID / "doc.json",
        root / "u1" / "_docs" / DID / "versions" / "v1.json",
        root / "u1" / "_docs" / DID / "files" / "원문.hwpx",
    ]
    assert all(_mode(p) == 0o700 for p in folders), [oct(_mode(p)) for p in folders]
    assert all(_mode(p) == 0o600 for p in files), [oct(_mode(p)) for p in files]


def test_broken_or_foreign_files_are_skipped_not_fatal(tmp_path):
    root = tmp_path / "runs"
    store = FileRunStore(root)
    store.save_project(a_project())
    store.save_doc(a_doc())
    (root / "u1" / "_projects" / "p-cccccccccccc.json").write_text("{not json")
    (root / "u1" / "_projects" / "notes.txt").write_text("x")
    # 다른 사람의 과제 파일을 복사해 넣어도 내 것으로 읽히지 않는다
    (root / "u1" / "_projects" / f"{PID2}.json").write_text(
        a_project(PID2, user="u2").model_dump_json()
    )
    (root / "u1" / "_docs" / "d-cccccccccccc").mkdir()
    (root / "u1" / "_docs" / "stray").mkdir()
    assert [p.id for p in store.list_projects("u1")] == [PID]
    assert [d.id for d in store.list_docs("u1")] == [DID]
    with pytest.raises(ProjectNotFound):
        store.load_project("u1", PID2)


def test_unreadable_files_are_reported_not_overwritten(tmp_path, caplog):
    """읽지 못하는 과제·문서 파일(깨진 JSON, 이 버전이 모르는 모양 — 뒤 버전이 쓴 것)은 목록에서
    빠지되 건드리지 않는다. 직접 열면 Unreadable, 새로 만들기는 그 id 를 덮어쓰지 않는다."""
    import json
    import logging

    root = tmp_path / "runs"
    store = FileRunStore(root)
    store.save_project(a_project(title="고친 제목", edited=True))
    store.save_project(a_project(PID2))
    store.save_doc(a_doc())
    store.save_doc(a_doc(DID2))
    future = root / "u1" / "_projects" / f"{PID}.json"
    data = json.loads(future.read_text())
    data["documents"] = [{"doc_id": DID, "kind": "report", "source": "share"}]  # 모르는 값
    future.write_text(json.dumps(data, ensure_ascii=False))
    before = future.read_bytes()
    broken_doc = root / "u1" / "_docs" / DID2 / "doc.json"
    broken_doc.write_text("{깨진 json")

    with caplog.at_level(logging.WARNING, logger="rra.runs.store"):
        assert [p.id for p in store.list_projects("u1")] == [PID2]
        assert [d.id for d in store.list_docs("u1")] == [DID]
    logged = [r.getMessage() for r in caplog.records]
    assert logged == ["runs.projects.unreadable count=1", "runs.docs.unreadable count=1"]
    assert "고친 제목" not in "".join(logged) and PID not in "".join(logged)  # 건수만

    assert store.project_ids("u1") == [PID, PID2]  # 파일이 있으면 읽을 수 없어도 든다
    with pytest.raises(ProjectUnreadable) as caught:
        store.load_project("u1", PID)
    assert "고친 제목" not in str(caught.value)
    with pytest.raises(DocUnreadable):
        store.load_doc("u1", DID2)
    assert store.create_project(a_project(title="덮어쓰면 안 된다")) is False
    assert future.read_bytes() == before  # 한 바이트도 바뀌지 않았다
    # 옛 버전 파일이 깨진 경우도 같은 예외
    (root / "u1" / "_docs" / DID / "versions" / "v1.json").write_text("[]")
    with pytest.raises(DocUnreadable):
        store.load_doc_version("u1", DID, 1)


def test_a_doc_copied_from_another_owner_is_not_mine(tmp_path):
    """다른 사람의 문서 폴더를 내 폴더에 복사해 넣어도 내 문서로 읽히지 않는다 (소유자 대조)."""
    import shutil

    root = tmp_path / "runs"
    store = FileRunStore(root)
    store.save_doc(a_doc(user="u2", title="남의 문서"))
    store.save_doc(a_doc(DID2, user="u1"))
    shutil.copytree(root / "u2" / "_docs" / DID, root / "u1" / "_docs" / DID)
    with pytest.raises(DocNotFound):
        store.load_doc("u1", DID)
    assert [d.id for d in store.list_docs("u1")] == [DID2]
    assert store.load_doc("u2", DID).title == "남의 문서"


def test_symlinked_attachment_is_not_served(tmp_path):
    root = tmp_path / "runs"
    store = FileRunStore(root)
    store.save_doc(a_doc())
    store.save_doc_file("u1", DID, "a.txt", b"ok")
    secret = tmp_path / "secret.txt"
    secret.write_text("바깥 파일")
    (root / "u1" / "_docs" / DID / "files" / "link.txt").symlink_to(secret)
    assert store.list_doc_files("u1", DID) == ["a.txt"]
    assert store.load_doc_file("u1", DID, "link.txt") is None


def test_purge_removes_expired_runs_but_leaves_projects_and_docs(tmp_path):
    root = tmp_path / "runs"
    store = FileRunStore(root)
    old = "2026-01-01T00:00:00+00:00"
    state = store.create("u1", ProposalRequest(**REQ), ["retrieve"], old)
    state.status = "finalized"
    store.save_state(state)
    link = DocLink(doc_id=state.run_id, kind="proposal", source="run")
    store.save_project(a_project(documents=[link], created_at=old, updated_at=old))
    store.save_doc(a_doc(created_at=old, updated_at=old))
    purge = PurgeRuns(store, 30, clock=lambda: datetime(2026, 12, 19, tzinfo=UTC))
    report = purge(dry_run=False)
    assert [r.run_id for r in report.deleted] == [state.run_id]
    assert store.list_runs("u1") == []
    assert store.load_project("u1", PID).documents == [link]  # 과제 파일은 건드리지 않는다
    assert store.load_doc("u1", DID).id == DID


def test_backup_archive_carries_projects_and_docs_and_counts_only_runs(tmp_path):
    root = tmp_path / "runs"
    store = FileRunStore(root)
    state = store.create("u1", ProposalRequest(**REQ), ["retrieve"], NOW)
    store.save_project(a_project())
    store.save_doc(a_doc(content={"values": {"a": "내용"}}))
    store.save_doc_file("u1", DID, "원문.hwpx", b"abc")
    with pytest.raises(DocFileRejected):  # 백업이 임시 파일로 보고 빼는 이름은 애초에 받지 않는다
        store.save_doc_file("u1", DID, "초안.tmp", b"lost")
    store.save_doc_file("u1", DID, "tmp 라는 말이 든 이름.txt", b"kept")
    archive = tmp_path / "backup" / "runs.tar.gz"
    packed = TarRunArchive(root).pack(archive)
    assert packed["runs"] == 1  # `_projects`·`_docs` 는 run 으로 세지 않는다
    restored_root = tmp_path / "restored"
    unpacked = TarRunArchive(restored_root).unpack(archive, restored_root)
    assert unpacked["runs"] == 1 and unpacked["files"] == packed["files"]
    restored = FileRunStore(restored_root)
    assert [s.run_id for s in restored.list_runs("u1")] == [state.run_id]
    assert restored.load_project("u1", PID).title == "시험 과제"
    assert restored.load_doc("u1", DID).content == {"values": {"a": "내용"}}
    assert restored.doc_versions("u1", DID) == [1]
    assert restored.load_doc_file("u1", DID, "원문.hwpx") == b"abc"
    assert restored.list_doc_files("u1", DID) == store.list_doc_files("u1", DID)  # 빠진 첨부 없음
    assert packed["skipped"] == 0
    assert _mode(restored_root / "u1" / "_projects" / f"{PID}.json") == 0o600


def test_a_middle_version_can_be_dropped_but_not_the_current_one(store):
    first = a_doc()
    for n in (1, 2, 3):
        store.save_doc(first.model_copy(update={"version": n}))
    store.drop_doc_version("u1", DID, 2)
    store.drop_doc_version("u1", DID, 3)
    store.drop_doc_version("u1", DID, 9)
    assert store.doc_versions("u1", DID) == [1, 3] and store.load_doc("u1", DID).version == 3
    with pytest.raises(DocNotFound):
        store.drop_doc_version("u2", DID, 1)
