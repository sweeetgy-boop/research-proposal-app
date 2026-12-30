"""연구보고서 자료 보관함 — 포트 계약. 파일과 메모리가 같은 시험을 지난다 (ADR 0137)."""

from __future__ import annotations

import stat

import pytest

from rra.adapters.final_report import source_store as module
from rra.adapters.final_report.source_store import (
    FileSourceStore,
    InMemorySourceStore,
    active_locks,
)
from rra.adapters.runs.archive import TarRunArchive
from rra.application.ports.source_store import SourceStoreError, SourceStorePort
from rra.domain.models.final_report_work import ReportJob
from tests.tools.report_docs import SHA, doc

ME, DOC = "staff:aaaaaaaaaaaa", "d-000000000001"


def folder(tmp_path):
    root = tmp_path / "runs" / ME / "_docs"

    def of(user: str, doc_id: str):
        path = root.parents[1] / user / "_docs" / doc_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    return of


@pytest.fixture(params=["file", "memory", "no_folder"])
def store(request, tmp_path):
    if request.param == "file":
        return FileSourceStore(folder(tmp_path))
    if request.param == "no_folder":  # 가짜 모드 — 저장소에 폴더가 없다
        return FileSourceStore(lambda user, doc_id: None)
    return InMemorySourceStore()


def test_is_the_port(store):
    assert isinstance(store, SourceStorePort)


def test_a_source_comes_back_as_it_was(store):
    read = doc("1. 가", "글이다.", title="지어낸 자료")
    store.put_source(ME, DOC, "src1", "가.HWPX", b"PK-1", read)
    assert store.source(ME, DOC, "src1") == read
    assert store.original(ME, DOC, "src1") == b"PK-1"
    # 다른 문서·다른 사람의 것은 없다
    for user, doc_id in ((ME, "d-000000000002"), ("staff:bbbbbbbbbbbb", DOC)):
        assert store.source(user, doc_id, "src1") is None
        assert store.original(user, doc_id, "src1") is None


def test_putting_again_replaces_everything(store):
    store.put_source(ME, DOC, "src1", "가.hwpx", b"old", doc("옛 글"))
    store.put_source(ME, DOC, "src1", "나.pdf", b"new", doc("새 글"))
    assert store.original(ME, DOC, "src1") == b"new"
    assert store.source(ME, DOC, "src1") == doc("새 글")


def test_a_source_cut_off_while_written_leaves_nothing(tmp_path, monkeypatch):
    store, real = FileSourceStore(folder(tmp_path)), module.write_bytes

    def full(path, data):
        if path.name == "read.json":
            raise OSError("disk full")
        real(path, data)

    monkeypatch.setattr(module, "write_bytes", full)
    with pytest.raises(SourceStoreError):
        store.put_source(ME, DOC, "src1", "가.hwpx", b"x", doc("글이다."))
    assert store.source(ME, DOC, "src1") is None
    assert not [p for p in tmp_path.rglob("*") if "src1" in p.name]


def test_an_upload_does_not_bring_a_deleted_document_back(tmp_path):
    store = FileSourceStore(lambda user, doc_id: tmp_path / "gone")
    with pytest.raises(SourceStoreError):
        store.put_source(ME, DOC, "src1", "가.hwpx", b"x", doc("글이다."))
    with pytest.raises(SourceStoreError):
        store.put_image(ME, DOC, SHA, b"x")
    assert not (tmp_path / "gone").exists()


def test_a_picture_is_new_only_once(store):
    assert store.put_image(ME, DOC, SHA, b"x") and not store.put_image(ME, DOC, SHA, b"x")
    store.drop_image(ME, DOC, SHA)
    assert store.image(ME, DOC, SHA) is None


def test_drop(store):
    store.put_source(ME, DOC, "src1", "가.pdf", b"1", doc("글"))
    store.put_source(ME, DOC, "src2", "나.pdf", b"2", doc("글"))
    store.drop_source(ME, DOC, "src1")
    store.drop_source(ME, DOC, "src1")
    assert store.source(ME, DOC, "src1") is None and store.original(ME, DOC, "src1") is None
    assert store.original(ME, DOC, "src2") == b"2"


def test_images(store):
    store.put_image(ME, DOC, SHA, b"png")
    store.put_image(ME, DOC, SHA, b"png")
    assert store.image(ME, DOC, SHA) == b"png"
    assert store.image(ME, DOC, "b" * 64) is None and store.image(ME, DOC, "../x") is None
    with pytest.raises(SourceStoreError):
        store.put_image(ME, DOC, "../x", b"png")


@pytest.mark.parametrize("name", ["../src1", "src", "src1/..", "", "original"])
def test_a_source_id_is_never_a_path(store, name):
    with pytest.raises(SourceStoreError):
        store.put_source(ME, DOC, name, "가.pdf", b"1", doc("글"))


def test_job(store):
    assert store.job(ME, DOC) is None
    job = ReportJob(id="j1", chapters=["c1"], done=["c1"])
    store.save_job(ME, DOC, job)
    assert store.job(ME, DOC) == job


def test_only_one_writer(store):
    claim = store.claim(ME, DOC)
    assert claim is not None and store.alive(ME, DOC)
    assert store.claim(ME, DOC) is None
    assert store.claim(ME, "d-000000000002") is not None
    claim.release()
    assert not store.alive(ME, DOC)
    again = store.claim(ME, DOC)
    assert again is not None
    again.release()


# ── 파일만 ─────────────────────────────────────────────────
def test_files_are_private_and_locks_are_counted(tmp_path):
    of = folder(tmp_path)
    store = FileSourceStore(of)
    store.put_source(ME, DOC, "src1", "가.pdf", b"1", doc("글"))
    store.put_image(ME, DOC, SHA, b"png")
    store.save_job(ME, DOC, ReportJob(id="j1"))
    root = of(ME, DOC)
    for path in (root / "sources", root / "figures", root / "final_report_job.json"):
        for p in (path, *path.rglob("*")):
            want = 0o700 if p.is_dir() else 0o600
            assert stat.S_IMODE(p.stat().st_mode) == want, p.name
    assert active_locks(tmp_path / "runs") == 0
    claim = store.claim(ME, DOC)
    assert active_locks(tmp_path / "runs") == 1
    claim.release()
    assert active_locks(tmp_path / "runs") == 0


def test_broken_files(tmp_path):
    of = folder(tmp_path)
    store = FileSourceStore(of)
    store.put_source(ME, DOC, "src1", "가.pdf", b"1", doc("글"))
    (of(ME, DOC) / "sources" / "src1" / "read.json").write_text("{", encoding="utf-8")
    with pytest.raises(SourceStoreError):
        store.source(ME, DOC, "src1")
    (of(ME, DOC) / "final_report_job.json").write_text("{", encoding="utf-8")
    assert store.job(ME, DOC) is None


def test_a_link_is_not_followed(tmp_path):
    of = folder(tmp_path)
    store = FileSourceStore(of)
    store.put_source(ME, DOC, "src1", "가.pdf", b"1", doc("글"))
    secret = tmp_path / "secret"
    secret.write_bytes(b"other")
    here = of(ME, DOC) / "sources" / "src1" / "original.pdf"
    here.unlink()
    here.symlink_to(secret)
    assert store.original(ME, DOC, "src1") is None


def test_sources_and_pictures_come_back_with_the_run_archive(tmp_path):
    """제안서·문서 묶음 백업에 올린 원본과 그림이 들고, 되돌리면 그대로 열린다."""
    of = folder(tmp_path)  # 폴더 이름에 쌍점을 쓰지 않는다 (문서 저장소의 규칙)
    store = FileSourceStore(lambda user, doc_id: of(user.replace(":", "_"), doc_id))
    read = doc("1. 가", "글이다.")
    store.put_source(ME, DOC, "src1", "가.hwpx", b"PK-1", read)
    store.put_image(ME, DOC, SHA, b"\x89PNG")
    archive = tmp_path / "bk" / "rra-x.runs.tar.gz"
    TarRunArchive(tmp_path / "runs").pack(archive)
    back = tmp_path / "back" / "runs"
    TarRunArchive(back).unpack(archive, back)
    there = folder(tmp_path / "back")
    again = FileSourceStore(lambda user, doc_id: there(user.replace(":", "_"), doc_id))
    assert again.original(ME, DOC, "src1") == b"PK-1" and again.source(ME, DOC, "src1") == read
    assert again.image(ME, DOC, SHA) == b"\x89PNG"
