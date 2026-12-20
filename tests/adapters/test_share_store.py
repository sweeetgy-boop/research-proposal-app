"""공유와 의견 저장 (ADR 0103) — 파일·메모리 구현이 같은 포트를 같은 동작으로 지난다. 폴더 700·파일
600,
꼴이 아닌 문서 번호, 읽지 못하는 줄. 자료는 지어낸 것."""

from __future__ import annotations

import json
import stat

import pytest

from rra.adapters.fake.shares import MemoryShareStore
from rra.adapters.shares import FileShareStore
from rra.application.ports.share_store import ShareStorePort
from rra.domain.models.shares import Share, ShareComment

DOC, OTHER = "d-aaaaaaaaaaaa", "d-bbbbbbbbbbbb"


@pytest.fixture(params=["file", "memory"])
def store(request, tmp_path):
    return FileShareStore(tmp_path / "shares") if request.param == "file" else MemoryShareStore()


def _share(doc=DOC, recipient="staff-bbbbbbbbbbbb", seq=1) -> Share:
    return Share(doc_id=doc, owner="staff-aaaaaaaaaaaa", recipient=recipient, seq=seq)


def _comment(doc=DOC, body="의견") -> ShareComment:
    return ShareComment(doc_id=doc, item_key="whole", author="staff-bbbbbbbbbbbb", body=body)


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
    (root / "shares.json").write_text("{깨진", encoding="utf-8")
    assert store.shares() == []
    assert not list(root.glob("*.tmp")) and not list((root / "comments").glob(".*.tmp"))
