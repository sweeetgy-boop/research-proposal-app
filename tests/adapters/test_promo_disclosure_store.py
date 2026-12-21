"""공개 확인 목록 파일 (ADR 0106 덧붙임) — 700/600·원자적 쓰기·깨진 파일은 옮기고 쓰기 거절."""

from __future__ import annotations

import json
import stat

import pytest

from rra.adapters.promo import FileDisclosureOk
from rra.application.ports.promo_disclosure import DisclosureOkPort, DisclosureStoreBroken


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_set_load_and_permissions(tmp_path):
    store = FileDisclosureOk(tmp_path / "promo")
    assert isinstance(store, DisclosureOkPort)
    assert store.load() == {}
    assert store.set("alio:own-1", True, "2026-12-21") == {"alio:own-1": "2026-12-21"}
    assert store.set("alio:own-1", True, "2026-12-22") == {"alio:own-1": "2026-12-21"}  # 처음 켠 날
    store.set("alio:own-2", True, "2026-12-22")
    again = FileDisclosureOk(tmp_path / "promo")
    assert again.load() == {"alio:own-1": "2026-12-21", "alio:own-2": "2026-12-22"}
    assert again.set("alio:own-1", False, "2026-12-23") == {"alio:own-2": "2026-12-22"}
    assert mode(tmp_path / "promo") == 0o700 and mode(store.path) == 0o600
    data = json.loads(store.path.read_text("utf-8"))
    assert data == {"version": 1, "items": {"alio:own-2": "2026-12-22"}}  # 번호·날짜만
    assert not [p for p in (tmp_path / "promo").iterdir() if p.name.endswith(".tmp")]


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "[]",
        '{"items": []}',
        '{"items": {"alio:x": 3}}',
        '{"items": {"x y": "2026-12-21"}}',
    ],
)
def test_broken_file_is_moved_aside_and_the_write_is_refused(tmp_path, text):
    folder = tmp_path / "promo"
    folder.mkdir()
    (folder / "disclosure_ok.json").write_text(text, "utf-8")
    store = FileDisclosureOk(folder)
    with pytest.raises(DisclosureStoreBroken):
        store.set("alio:own-1", True, "2026-12-21")
    assert store.broken
    assert not (folder / "disclosure_ok.json").exists()
    moved = [p for p in folder.iterdir() if p.name.startswith("disclosure_ok.json.broken-")]
    assert len(moved) == 1 and moved[0].read_text("utf-8") == text
    # 옮긴 뒤에는 빈 목록에서 다시 쓸 수 있다
    assert store.set("alio:own-1", True, "2026-12-21") == {"alio:own-1": "2026-12-21"}


def test_broken_file_reads_as_empty(tmp_path):
    folder = tmp_path / "promo"
    folder.mkdir()
    (folder / "disclosure_ok.json").write_text("{", "utf-8")
    store = FileDisclosureOk(folder)
    assert store.load() == {} and store.broken


def test_bad_ids_and_days_are_rejected(tmp_path):
    store = FileDisclosureOk(tmp_path)
    for doc_id, day in [("../x", "2026-12-21"), ("alio:a", "21/12/2026"), ("", "2026-12-21")]:
        with pytest.raises(ValueError):
            store.set(doc_id, True, day)
