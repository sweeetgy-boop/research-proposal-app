"""공유와 의견 저장 (ADR 0103) — 파일·메모리 구현이 같은 포트를 같은 동작으로 지난다. 폴더 700·파일
600, 꼴이 아닌 문서 번호, 읽지 못하는 줄. 자료는 지어낸 것."""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from rra.adapters.fake.shares import MemoryShareStore
from rra.adapters.shares import FileShareStore
from rra.application.ports.share_store import ShareStorePort, ShareStoreUnreadable
from rra.domain.models.shares import Share, ShareComment
from tests.ids import new_comment_id, new_share_id

DOC, OTHER = "d-aaaaaaaaaaaa", "d-bbbbbbbbbbbb"


@pytest.fixture(params=["file", "memory"])
def store(request, tmp_path):
    return FileShareStore(tmp_path / "shares") if request.param == "file" else MemoryShareStore()


def _share(doc=DOC, recipient="staff-bbbbbbbbbbbb", seq=1) -> Share:
    return Share(
        id=new_share_id(), doc_id=doc, owner="staff-aaaaaaaaaaaa", recipient=recipient, seq=seq
    )


def _comment(doc=DOC, body="의견") -> ShareComment:
    return ShareComment(
        id=new_comment_id(), doc_id=doc, item_key="whole", author="staff-bbbbbbbbbbbb", body=body
    )


def test_implements_the_port(store):
    assert isinstance(store, ShareStorePort)


def test_shares_round_trip_upsert_and_delete(store):
    one, two = _share(), _share(OTHER, "staff-cccccccccccc")
    store.save_share(one)
    store.save_share(two)
    store.save_share(one.model_copy(update={"level": "comment"}))
    assert [(s.id, s.level) for s in store.shares()] == [(one.id, "comment"), (two.id, "view")]
    assert store.delete_share(one.id) is True and store.delete_share(one.id) is False
    assert [s.id for s in store.shares()] == [two.id]


def test_comments_are_per_doc(store):
    a, b = _comment(), _comment(OTHER)
    store.save_comment(a)
    store.save_comment(b)
    store.save_comment(a.model_copy(update={"body": "고친 의견"}))
    assert [c.body for c in store.comments(DOC)] == ["고친 의견"]
    assert store.comments("../../etc") == [] and store.comments("nope") == []
    with pytest.raises(ValueError):
        store.save_comment(ShareComment.model_construct(**{**a.model_dump(), "doc_id": "../x"}))
    assert store.delete_comment(DOC, a.id) is True and store.delete_comment(DOC, a.id) is False
    assert store.delete_comment("../x", a.id) is False
    assert [c.id for c in store.comments(OTHER)] == [b.id]


def test_drop_doc_removes_its_shares_and_comments_only(store):
    store.save_share(_share())
    store.save_share(_share(OTHER))
    store.save_comment(_comment())
    store.save_comment(_comment(OTHER))
    store.drop_doc(DOC)
    assert [s.doc_id for s in store.shares()] == [OTHER]
    assert store.comments(DOC) == [] and len(store.comments(OTHER)) == 1


def test_file_modes_and_unreadable_rows(tmp_path):
    root = tmp_path / "shares"
    store = FileShareStore(root)
    store.save_share(_share())
    store.save_comment(_comment())
    for path in (root, root / "comments"):
        assert stat.S_IMODE(path.stat().st_mode) == 0o700
    for path in (root / "shares.json", root / "comments" / f"{DOC}.json"):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    data = json.loads((root / "shares.json").read_text(encoding="utf-8"))
    data["shares"].append(
        {"id": "s-000000000000", "doc_id": DOC, "level": "edit"}
    )  # 읽지 못하는 줄
    (root / "shares.json").write_text(json.dumps(data), encoding="utf-8")
    assert len(store.shares()) == 1
    store.save_share(_share(OTHER))  # 다른 것을 써도 읽지 못한 줄은 지우지 않는다
    rows = json.loads((root / "shares.json").read_text(encoding="utf-8"))["shares"]
    assert len(rows) == 3
    assert not list(root.glob("*.tmp")) and not list((root / "comments").glob(".*.tmp"))


@pytest.mark.parametrize("broken", ["{깨진", "", '{"shares": "목록이 아님"}', "[]"])
def test_a_broken_shares_file_is_moved_aside_and_stays_closed(tmp_path, caplog, broken):
    """깨진 공유 목록을 빈 목록으로 읽고 다음 저장이 덮어쓰면 기존 공유가 사라진다 — 옆으로 옮겨
    두고 관리자가 치울 때까지 읽기·쓰기를 닫는다."""
    root = tmp_path / "shares"
    store = FileShareStore(root)
    store.save_share(_share())
    (root / "shares.json").write_text(broken, encoding="utf-8")
    with caplog.at_level("WARNING", logger="rra.shares"):
        with pytest.raises(ShareStoreUnreadable, match="관리자에게 알려"):
            store.shares()
    moved = list(root.glob("shares.json.corrupt-*"))
    assert len(moved) == 1 and moved[0].read_text(encoding="utf-8") == broken
    for attempt in (
        lambda: store.save_share(_share(OTHER)),
        lambda: store.delete_share("s-000000000000"),
        store.shares,
        lambda: store.drop_doc(DOC),
    ):
        with pytest.raises(ShareStoreUnreadable):
            attempt()
    assert not (root / "shares.json").exists()  # 새 목록으로 덮어쓰지 않았다
    assert [r.getMessage() for r in caplog.records] == ["shares.store_corrupt kind=shares"]
    moved[0].unlink()  # 관리자가 치우면 다시 열린다
    store.save_share(_share(OTHER))
    assert [s.doc_id for s in store.shares()] == [OTHER]


def test_a_broken_comment_file_closes_only_that_doc(tmp_path):
    root = tmp_path / "shares"
    store = FileShareStore(root)
    store.save_comment(_comment())
    store.save_comment(_comment(OTHER))
    (root / "comments" / f"{DOC}.json").write_text("깨짐", encoding="utf-8")
    with pytest.raises(ShareStoreUnreadable):
        store.comments(DOC)
    with pytest.raises(ShareStoreUnreadable):
        store.save_comment(_comment())
    assert len(store.comments(OTHER)) == 1  # 다른 문서는 그대로
    assert store.comment_doc_ids() == [OTHER]


def test_disk_errors_become_the_closed_error_not_a_500(tmp_path, monkeypatch):
    store = FileShareStore(tmp_path / "shares")
    store.save_share(_share())

    def boom(*_a, **_k):
        raise PermissionError("디스크")

    monkeypatch.setattr(Path, "read_text", boom)
    with pytest.raises(ShareStoreUnreadable):
        store.shares()
    with pytest.raises(ShareStoreUnreadable):
        store.save_share(_share(OTHER))


def test_comment_doc_ids_lists_docs_with_comment_files(store):
    assert store.comment_doc_ids() == []
    store.save_comment(_comment(OTHER))
    store.save_comment(_comment())
    assert store.comment_doc_ids() == [DOC, OTHER]
