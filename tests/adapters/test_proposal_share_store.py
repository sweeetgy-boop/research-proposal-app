"""제안서 공유의 저장 (ADR 0128) — `data/shares/proposals/` 에 같은 꼴의 파일로 따로 둔다. 백업
묶음에 들고 되돌아오며, 직전 운영 버전(c0ee2ca9)의 저장소·정리 코드가 건드리지 않는다."""

from __future__ import annotations

import json
import stat

import pytest

from rra.adapters.fake.shares import MemoryShareStore
from rra.adapters.shares import FileShareStore
from rra.application.ports import DocNotFound
from rra.composition import build_feature_archives
from rra.domain.models.run import is_valid_run_id
from rra.domain.models.shares import Share, ShareComment, SharesSettings
from rra.settings import Settings
from tests import shares_store_c0ee2ca9 as old
from tests.ids import new_comment_id, new_share_id

RUN = "20260101000000-00000001"
DOC = "d-aaaaaaaaaaaa"
OWNER = "staff-aaaaaaaaaaaa"


def _share(doc_id: str) -> Share:
    return Share(
        id=new_share_id(), doc_id=doc_id, owner=OWNER, recipient="staff-bbbbbbbbbbbb", seq=1
    )


def _comment(doc_id: str) -> ShareComment:
    return ShareComment(
        id=new_comment_id(),
        doc_id=doc_id,
        item_key="objective",
        author=OWNER,
        doc_owner=OWNER,
        body="의견",
    )


def proposals(root) -> FileShareStore:
    return FileShareStore(root / "proposals", is_id=is_valid_run_id)


def fill(root) -> None:
    for store, doc_id in ((FileShareStore(root), DOC), (proposals(root), RUN)):
        store.save_share(_share(doc_id))
        store.save_comment(_comment(doc_id))


def tree(root) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("kind", ["file", "memory"])
def test_each_store_takes_only_its_own_numbers(tmp_path, kind):
    docs = FileShareStore(tmp_path) if kind == "file" else MemoryShareStore()
    runs = proposals(tmp_path) if kind == "file" else MemoryShareStore(is_id=is_valid_run_id)
    for store, good, bad in ((docs, DOC, RUN), (runs, RUN, DOC)):
        store.save_comment(_comment(good))
        assert store.comment_doc_ids() == [good] and store.comments(bad) == []
        for wrong in (bad, "../x", ""):
            with pytest.raises(ValueError, match="꼴"):
                store.save_comment(_comment(wrong))


def test_the_files_have_the_same_shape_and_are_private(tmp_path):
    fill(tmp_path)
    folder = tmp_path / "proposals"
    rows = json.loads((folder / "shares.json").read_text("utf-8"))["shares"]
    base = json.loads((tmp_path / "shares.json").read_text("utf-8"))["shares"]
    assert set(rows[0]) == set(base[0]) and rows[0]["doc_id"] == RUN
    assert (folder / "comments" / f"{RUN}.json").is_file()
    for path in [folder, *folder.rglob("*")]:
        assert stat.S_IMODE(path.stat().st_mode) == (0o700 if path.is_dir() else 0o600)


class NoDocs:
    """작업 문서가 하나도 없는 저장소 — 옛 정리가 가장 많이 지우는 경우."""

    def get_doc(self, _user, doc_id):
        raise DocNotFound(doc_id)

    def find_doc_owner(self, _doc_id):
        return None


def test_the_previous_version_never_touches_proposal_shares(tmp_path):
    fill(tmp_path)
    before = tree(tmp_path / "proposals")
    store = old.FileShareStore(tmp_path)
    assert [s.doc_id for s in store.shares()] == [DOC] and store.comment_doc_ids() == [DOC]
    assert old.OldDesk(store, NoDocs(), SharesSettings()).sweep(force=True) == 1
    store.save_share(_share(DOC))
    store.drop_doc(RUN)
    assert tree(tmp_path / "proposals") == before
    # 다시 새 버전으로 — 그대로 읽힌다
    assert [s.doc_id for s in proposals(tmp_path).shares()] == [RUN]
    assert [c.body for c in proposals(tmp_path).comments(RUN)] == ["의견"]


def test_in_one_file_the_previous_version_would_delete_them(tmp_path):
    """따로 두는 까닭 — 한 파일에 두면 옛 정리가 제안서 공유를 지워진 문서로 보고 지운다."""
    FileShareStore(tmp_path).save_share(_share(RUN))
    old.OldDesk(old.FileShareStore(tmp_path), NoDocs(), SharesSettings()).sweep(force=True)
    assert FileShareStore(tmp_path).shares() == []


def test_backup_and_restore_carry_the_proposal_shares(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs")
    fill(tmp_path / "data" / "shares")
    archive = build_feature_archives(settings)["shares"].archive
    archive.pack(tmp_path / "shares.tar.gz")
    archive.unpack(tmp_path / "shares.tar.gz", tmp_path / "back")
    found = [p for p in (tmp_path / "back").rglob("proposals") if p.is_dir()]
    assert len(found) == 1
    store = FileShareStore(found[0], is_id=is_valid_run_id)
    assert [s.doc_id for s in store.shares()] == [RUN]
    assert [c.body for c in store.comments(RUN)] == ["의견"]


def test_the_app_builds_the_store_in_its_own_folder(tmp_path):
    """운영 조립(가짜 모드 아님)이 `shares/proposals` 를 쓴다."""
    from types import SimpleNamespace

    from rra.compose_ext import shares

    cfg = SharesSettings.model_validate({"proposals": {"enabled": True}})
    parts = SimpleNamespace(
        fake=False,
        data_dir=lambda name: tmp_path / name,
        runs=SimpleNamespace(store=None, photo_store=None, generate=None),
        forms={"bylaw_annex02": None},
        notifier=None,
        clock=lambda: "",
        new_token=lambda size: "0" * size * 2,
    )
    desk = SimpleNamespace(auth=None, failures={})
    built = shares._proposals(parts, cfg, desk)
    assert built.store.root == tmp_path / "shares" / "proposals"
    assert built.failures is desk.failures
