"""ProjectManager 의 잠금 (ADR 0108) — 모르는 문서는 여기 한 곳에서 막힌다.

실제 파일 저장소에 "더 새 버전이 쓴" 문서를 손으로 써 두고, 읽기·목록·저장·버전·첨부·지우기를 본다.
잠긴 문서의 파일이 한 글자도 바뀌지 않는지는 해시로 견준다. 자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

from rra.adapters.runs import FileRunStore
from rra.application.ports import DocNotFound, DocUnreadable
from rra.application.services.project_manager import DocLocked, DocRejected, ProjectManager
from rra.application.services.run_titles import StoredRuns
from rra.domain.rules import doc_lock
from rra.domain.rules.doc_lock import LockReason

TODAY = date(2026, 12, 22)
USER = "u1"


def make(tmp_path, known=("promo.confirm",)):
    store = FileRunStore(tmp_path / "runs")
    tokens = iter(f"{i:012d}" for i in range(1, 10_000))
    stamps = iter(f"2026-12-22T00:{i // 60:02d}:{i % 60:02d}+00:00" for i in range(1, 3000))
    manager = ProjectManager(
        store,
        StoredRuns(store),
        clock=lambda: next(stamps),
        today=lambda: TODAY,
        new_token=lambda _size: next(tokens),
        known_caps=known,
    )
    return manager, store


def doc_dir(tmp_path, doc_id) -> Path:
    return tmp_path / "runs" / USER / "_docs" / doc_id


def tree_hash(folder: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        digest.update(str(path.relative_to(folder)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def rewrite(tmp_path, doc_id, **change):
    """doc.json 과 버전 파일을 "다른 버전의 코드가 쓴 것처럼" 고쳐 쓴다."""
    folder = doc_dir(tmp_path, doc_id)
    for path in [folder / "doc.json", *sorted((folder / "versions").glob("v*.json"))]:
        data = json.loads(path.read_text(encoding="utf-8"))
        for key, value in change.items():
            if key == "needs":
                data.setdefault("meta", {})["needs"] = value
            else:
                data[key] = value
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def marked(manager, project_id=None, title="시작 홍보문"):
    return manager.create_doc(
        USER,
        kind="promo",
        title=title,
        project_id=project_id,
        content={"body": "지어낸 본문"},
        meta=doc_lock.with_needs({"promo_stage": {"stage": "start"}}, "promo.confirm"),
    )


# ── 아는 규칙이면 그대로 ─────────────────────────────────────
def test_known_marker_opens_as_usual(tmp_path):
    manager, _ = make(tmp_path)
    doc = marked(manager)
    assert manager.get_doc(USER, doc.id).meta["needs"] == ["promo.confirm"]
    assert [d.id for d in manager.list_docs(USER)] == [doc.id]
    saved = manager.save_doc(USER, doc.id, base_version=1, content={"body": "고친 본문"})
    assert saved.saved and saved.doc.meta["needs"] == [
        "promo.confirm"
    ]  # 내용만 고쳐도 표식은 남는다
    assert manager.locked_docs(USER) == []


def test_manager_knows_nothing_until_told(tmp_path):
    manager, _ = make(tmp_path, known=())
    assert manager.known_caps == frozenset()
    with pytest.raises(DocRejected):  # 스스로 모르는 표식을 단 문서는 만들지 않는다
        marked(manager)
    manager.know(["promo.confirm"])
    assert marked(manager).version == 1


# ── 모르는 규칙·모르는 종류·깨진 표식 → 잠금 ─────────────────
@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"needs": ["promo.confirm", "promo.future_rule"]}, LockReason.UNKNOWN_NEED),
        ({"needs": ["future.rule"]}, LockReason.UNKNOWN_NEED),
        ({"kind": "hologram_brief"}, LockReason.UNKNOWN_KIND),
        ({"needs": "promo.confirm"}, LockReason.BAD_NEEDS),
        ({"needs": None}, LockReason.BAD_NEEDS),
        ({"needs": [7]}, LockReason.BAD_NEEDS),
    ],
)
def test_locked_doc_is_closed_everywhere_but_delete(tmp_path, change, reason):
    manager, store = make(tmp_path)
    project = manager.create_project(USER, "지어낸 과제")
    doc = marked(manager, project.id)
    other = manager.create_doc(USER, kind="report", title="보고서", project_id=project.id)
    manager.save_file(USER, doc.id, "original.hwpx", b"PK-fake")
    rewrite(tmp_path, doc.id, **change)
    before = tree_hash(doc_dir(tmp_path, doc.id))

    with pytest.raises(DocLocked) as caught:
        manager.get_doc(USER, doc.id)
    assert caught.value.reason == reason and isinstance(caught.value, DocUnreadable)
    bare = caught.value.doc
    assert bare.content == {} and bare.meta == {} and bare.title == "시작 홍보문"
    for call in (
        lambda: manager.get_doc(USER, doc.id, 1),
        lambda: manager.save_doc(USER, doc.id, base_version=1, content={"body": "x"}),
        lambda: manager.save_doc(USER, doc.id, base_version=1, title="새 제목"),
        lambda: manager.save_doc(USER, doc.id, base_version=1, meta={}),
        lambda: manager.doc_versions(USER, doc.id),
        lambda: manager.load_file(USER, doc.id, "original.hwpx"),
        lambda: manager.list_files(USER, doc.id),
        lambda: manager.save_file(USER, doc.id, "more.hwpx", b"x"),
    ):
        with pytest.raises(DocLocked):
            call()
    # 목록(= 기능의 목록·다른 문서의 자료)에서는 빠지고, 겉만 따로 보인다
    assert [d.id for d in manager.list_docs(USER)] == [other.id]
    assert manager.list_docs(USER, project_id=project.id, kind="promo") == []
    (found,) = manager.locked_docs(USER)
    assert found.doc.id == doc.id and found.doc.content == {} and found.doc.meta == {}
    assert found.reason == reason
    # 과제 폴더에는 줄이 남는다 — 잠김 표시, 다른 문서는 그대로
    links = {d.doc_id: d for d in manager.get_project(USER, project.id).documents}
    assert links[doc.id].locked and links[doc.id].title == "시작 홍보문"
    assert links[doc.id].lock_reason == reason.value and links[other.id].lock_reason == ""
    assert not links[other.id].locked
    (listed,) = manager.list_projects(USER)
    assert {d.doc_id: d.locked for d in listed.documents} == {doc.id: True, other.id: False}
    assert manager.find_doc_owner(doc.id) == USER
    assert tree_hash(doc_dir(tmp_path, doc.id)) == before  # 파일은 한 글자도 바뀌지 않았다
    # 과제 파일에는 잠김 표시를 쓰지 않는다 (파일의 꼴 그대로)
    manager.update_project(USER, project.id, title="고친 과제 제목")
    saved = json.loads((tmp_path / "runs" / USER / "_projects" / f"{project.id}.json").read_text())
    assert all("locked" not in link and "lock_reason" not in link for link in saved["documents"])
    # 지우기는 된다
    manager.delete_doc(USER, doc.id)
    assert not doc_dir(tmp_path, doc.id).exists()
    assert [d.doc_id for d in manager.get_project(USER, project.id).documents] == [other.id]
    with pytest.raises(DocNotFound):
        manager.get_doc(USER, doc.id)
    assert store.load_doc(USER, other.id).title == "보고서"


def test_old_version_written_under_an_unknown_rule_stays_closed(tmp_path):
    """지금 문서는 열리는데 옛 버전 하나에만 모르는 표식이 있다 — 그 버전만 닫힌다."""
    manager, _ = make(tmp_path)
    doc = marked(manager)
    manager.save_doc(USER, doc.id, base_version=1, content={"body": "둘째"})
    path = doc_dir(tmp_path, doc.id) / "versions" / "v1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["meta"]["needs"] = ["promo.confirm", "promo.future_rule"]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert manager.get_doc(USER, doc.id).version == 2
    assert manager.get_doc(USER, doc.id, 2).version == 2
    with pytest.raises(DocLocked):
        manager.get_doc(USER, doc.id, 1)


def test_current_doc_locked_closes_its_unmarked_old_versions_too(tmp_path):
    """지금 문서(doc.json)와 v2 에만 모르는 표식이 있고 v1 에는 표식이 없다 — 옛 버전을 달라고 해도
    지금 문서의 잠금을 먼저 본다(옛 버전으로 돌아가 규칙을 벗어날 수 없다)."""
    manager, _ = make(tmp_path)
    doc = manager.create_doc(USER, kind="report", title="보고서", content={"body": "첫째"})
    manager.save_doc(USER, doc.id, base_version=1, content={"body": "둘째"})
    folder = doc_dir(tmp_path, doc.id)
    for path in (folder / "doc.json", folder / "versions" / "v2.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        data["meta"]["needs"] = ["reports.future_rule"]
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert "needs" not in json.loads((folder / "versions" / "v1.json").read_text())["meta"]
    before = tree_hash(folder)
    for version in (None, 1, 2):
        with pytest.raises(DocLocked) as caught:
            manager.get_doc(USER, doc.id, version)
        assert caught.value.reason == LockReason.UNKNOWN_NEED
        assert caught.value.doc.content == {}
    with pytest.raises(DocLocked):
        manager.doc_versions(USER, doc.id)
    assert tree_hash(folder) == before


def test_feature_off_reason_when_the_rule_belongs_to_a_switched_off_feature(tmp_path):
    manager, _ = make(tmp_path)
    doc = marked(manager)
    manager.know([], off=["promo.confirm"])  # 그 기능이 꺼졌다 — 잠금은 그대로, 까닭만 다르다
    with pytest.raises(DocLocked) as caught:
        manager.get_doc(USER, doc.id)
    assert caught.value.reason == LockReason.FEATURE_OFF
    (found,) = manager.locked_docs(USER)
    assert found.reason == LockReason.FEATURE_OFF and manager.list_docs(USER) == []
    with pytest.raises(DocLocked):
        manager.save_doc(USER, doc.id, base_version=1, title="x")
    manager.know([])  # 그 기능 모듈이 아예 없는 코드 — 더 새 버전의 문서로 본다
    with pytest.raises(DocLocked) as caught:
        manager.get_doc(USER, doc.id)
    assert caught.value.reason == LockReason.UNKNOWN_NEED
    manager.know(["promo.confirm"], off=["promo.confirm"])  # 켜져 있으면 off 에 있어도 열린다
    assert manager.get_doc(USER, doc.id).id == doc.id


def test_unmarked_docs_of_known_kinds_are_never_locked(tmp_path):
    manager, _ = make(tmp_path, known=())
    plan = manager.create_doc(USER, kind="research_plan", content={"values": {"a": "b"}})
    old = manager.create_doc(USER, kind="promo", meta={"promo_source": {"title": "옛 성과"}})
    assert {d.id for d in manager.list_docs(USER)} == {plan.id, old.id}
    assert manager.locked_docs(USER) == []
    assert manager.save_doc(USER, old.id, base_version=1, title="고침").saved


# ── 표식은 줄지 않는다 ───────────────────────────────────────
def test_saving_cannot_drop_or_break_the_marker(tmp_path):
    manager, _ = make(tmp_path, known=("promo.confirm", "promo.stage"))
    doc = marked(manager)
    folder = doc_dir(tmp_path, doc.id)
    before = tree_hash(folder)
    for meta in (
        {},
        {"promo_stage": {"stage": "start"}},
        {"needs": []},
        {"needs": ["promo.stage"]},
        {"needs": "promo.confirm"},
        {"needs": ["promo.confirm", "promo.unknown_rule"]},  # 모르는 표식을 더해 스스로 잠그기
    ):
        with pytest.raises(DocRejected) as caught:
            manager.save_doc(USER, doc.id, base_version=1, meta=meta)
        assert str(caught.value) == doc_lock.NEEDS_DROPPED
    assert tree_hash(folder) == before
    # 늘리는 것·그대로 두는 것은 된다
    more = doc_lock.with_needs(doc.meta, "promo.stage")
    saved = manager.save_doc(USER, doc.id, base_version=1, meta=more)
    assert saved.doc.meta["needs"] == ["promo.confirm", "promo.stage"]
    same = manager.save_doc(
        USER, doc.id, base_version=2, meta={**more, "promo_confirm": {"at": "x"}}
    )
    assert same.saved and same.doc.meta["needs"] == ["promo.confirm", "promo.stage"]


def test_create_rejects_a_marker_this_app_does_not_know(tmp_path):
    manager, _ = make(tmp_path)
    for meta in ({"needs": ["plans.future"]}, {"needs": "promo.confirm"}, {"needs": [1]}):
        with pytest.raises(DocRejected):
            manager.create_doc(USER, kind="promo", meta=meta)
    assert manager.list_docs(USER) == [] and manager.locked_docs(USER) == []
