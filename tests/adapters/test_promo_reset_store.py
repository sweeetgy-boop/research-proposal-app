"""처음 상태로 되돌린 기록 파일 (ADR 0112) — `disclosure_reset.json`: 700/600·원자적 쓰기·깨진
파일은 옮기고 그 쓰기 거절·폴더 잠금(켬 목록·근거 기록과 같은 잠금)·번호와 날짜뿐. 자료는 모두
지어낸 것이다."""

from __future__ import annotations

import json
import stat
import threading

import pytest

from rra.adapters.fake.promo import MemoryDisclosureReset
from rra.adapters.promo import (
    FileDisclosureEvidence,
    FileDisclosureOk,
    FileDisclosureReset,
    reset_store,
)
from rra.application.ports.promo_disclosure import DisclosureResetPort, DisclosureStoreBroken
from rra.domain.models.promo_disclosure import DisclosureEvidence

DAY = "2026-12-24"


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_put_load_shape_and_permissions(tmp_path):
    folder = tmp_path / "promo"
    store = FileDisclosureReset(folder)
    assert isinstance(store, DisclosureResetPort)
    assert isinstance(MemoryDisclosureReset(), DisclosureResetPort)
    assert store.load() == {}
    store.check()  # 없는 파일은 깨진 것이 아니다
    assert store.put({"alio:own-1": DAY, "alio:own-2": "2026-12-20"}) == {
        "alio:own-1": DAY,
        "alio:own-2": "2026-12-20",
    }
    # 날짜는 준 값으로 바꿔 쓴다(다시 되돌린 날) · 지움(없는 것은 그냥 지나간다)
    store.put({"alio:own-2": DAY, "alio:own-9": None})
    store.put({"alio:own-1": None})
    assert FileDisclosureReset(folder).load() == {"alio:own-2": DAY}
    assert mode(folder) == 0o700 and mode(store.path) == 0o600
    assert store.path.name == "disclosure_reset.json"
    # 꼴: version + items{번호: 날짜} 뿐(제목·사람·본문 없음)
    assert json.loads(store.path.read_text("utf-8")) == {
        "version": 1,
        "items": {"alio:own-2": DAY},
    }
    assert not [p for p in folder.iterdir() if p.name.endswith(".tmp")]


@pytest.mark.parametrize(
    "changes",
    [{"x y": DAY}, {"alio:own-1": "어제"}, {"alio:own-1": 3}, {"alio:own-1": ""}, {7: DAY}],
)
def test_bad_ids_and_days_are_refused_before_writing(tmp_path, changes):
    store = FileDisclosureReset(tmp_path / "promo")
    store.put({"alio:own-1": DAY})
    with pytest.raises(ValueError, match="모양"):
        store.put(changes)
    assert store.load() == {"alio:own-1": DAY}


def test_too_many_items_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(reset_store, "MAX_ITEMS", 2)
    store = FileDisclosureReset(tmp_path / "promo")
    store.put({"alio:a": DAY, "alio:b": DAY})
    with pytest.raises(ValueError, match="너무"):
        store.put({"alio:c": DAY})
    assert store.load() == {"alio:a": DAY, "alio:b": DAY}


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "[]",
        '{"items": []}',
        '{"items": {"alio:x": 3}}',
        '{"items": {"alio:x": "어제"}}',
        '{"items": {"x y": "2026-12-24"}}',
        '{"items": {"alio:x": {"at": "2026-12-24"}}}',
    ],
)
def test_broken_file_is_moved_aside_and_the_write_is_refused(tmp_path, text):
    folder = tmp_path / "promo"
    folder.mkdir()
    (folder / "disclosure_reset.json").write_text(text, "utf-8")
    store = FileDisclosureReset(folder)
    with pytest.raises(DisclosureStoreBroken, match="reset"):
        store.put({"alio:own-1": DAY})
    assert store.broken and not store.path.exists()
    moved = [p for p in folder.iterdir() if p.name.startswith("disclosure_reset.json.broken-")]
    assert len(moved) == 1 and moved[0].read_text("utf-8") == text
    assert mode(moved[0]) == 0o600
    # 옮긴 뒤에는 빈 기록에서 다시 쓸 수 있고, 다시 써지면 안내를 거둔다
    assert store.put({"alio:own-1": DAY}) == {"alio:own-1": DAY}
    assert store.broken is False


def test_broken_file_reads_as_empty_and_check_refuses_without_touching_neighbours(tmp_path):
    folder = tmp_path / "promo"
    ok, evidence = FileDisclosureOk(folder), FileDisclosureEvidence(folder)
    ok.set("alio:own-1", True, DAY)
    evidence.put({"alio:own-1": DisclosureEvidence(source="admin", status="open", at=DAY)})
    before = (ok.path.read_bytes(), evidence.path.read_bytes())
    store = FileDisclosureReset(folder)
    store.path.write_text("{", "utf-8")
    assert store.load() == {} and store.broken  # 표시만 잃는다 — 켜지거나 잠기는 것은 없다
    store.path.write_text("{", "utf-8")
    with pytest.raises(DisclosureStoreBroken):
        store.check()
    assert not store.path.exists()
    assert (ok.path.read_bytes(), evidence.path.read_bytes()) == before
    assert not ok.broken and not evidence.broken


def test_writers_take_turns_under_the_folder_lock(tmp_path):
    """서로 다른 객체(요청)가 같은 폴더에 한꺼번에 써도 읽고-고쳐-쓰기가 겹치지 않는다 — 켬 목록·
    근거 기록과 같은 잠금 파일을 쓴다."""
    folder = tmp_path / "promo"
    errors: list[BaseException] = []

    def work(n: int) -> None:
        try:
            FileDisclosureReset(folder).put({f"alio:t-{n}": DAY})
            FileDisclosureOk(folder).set(f"alio:t-{n}", True, DAY)
            FileDisclosureReset(folder).put({f"alio:u-{n}": DAY, f"alio:t-{n}": None})
        except BaseException as exc:  # noqa: BLE001 — 시험이 모아서 본다
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(24)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert FileDisclosureReset(folder).load() == {f"alio:u-{n}": DAY for n in range(24)}
    assert len(FileDisclosureOk(folder).load()) == 24
    names = sorted(p.name for p in folder.iterdir())
    assert names == [".lock", "disclosure_ok.json", "disclosure_reset.json"]  # 잠금 파일은 하나


def test_a_moved_broken_file_keeps_the_store_broken_across_restarts(tmp_path):
    """깨진 파일을 옮긴 뒤 본 파일이 새로 써지기 전까지는 '읽지 못하는 상태' — 새 객체(API 재시작
    뒤)도 그렇게 시작하고, 새로 써지면 풀린다(옮긴 파일은 남는다)."""
    folder = tmp_path / "promo"
    assert FileDisclosureReset(folder).broken is False  # 폴더도 없다
    store = FileDisclosureReset(folder)
    store.put({"alio:own-1": DAY})
    store.path.write_text("{", "utf-8")
    assert store.load() == {} and store.broken
    # 재시작
    again = FileDisclosureReset(folder)
    assert again.broken is True and not again.path.exists()
    assert again.load() == {} and again.broken is True  # 읽어도 그대로
    again.check()  # 본 파일이 없는 것은 깨진 것이 아니다 — 쓰기는 된다
    other = FileDisclosureReset(folder)  # 같은 때의 다른 요청
    again.put({"alio:own-2": DAY})
    assert again.broken is False
    assert other.broken is True and other.load() == {"alio:own-2": DAY}
    assert other.broken is False  # 파일로 다시 본다
    assert FileDisclosureReset(folder).broken is False  # 새로 써졌다 — 옮긴 파일이 남아 있어도
    assert len([p for p in folder.iterdir() if ".broken-" in p.name]) == 1
    # 다른 저장 파일의 옮긴 파일은 상관없다
    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "disclosure_ok.json.broken-20261224000000").write_text("{", "utf-8")
    assert FileDisclosureReset(clean).broken is False
