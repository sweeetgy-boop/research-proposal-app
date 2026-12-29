"""한 줄 평가 저장소의 포트 계약 (파일·메모리가 같은 시험) + 파일 저장의 꼴·권한 (ADR 0131)."""

from __future__ import annotations

import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor

import pytest

from rra.adapters.ratings import FileRatingStore, MemoryRatingStore
from rra.application.ports.rating_store import RatingStorePort, RatingStoreUnavailable
from rra.domain.models.rating import RatingAnswer, RatingTally
from rra.domain.rules.ratings import mark_of

MARKS = [mark_of("doc", f"d-{n:012d}") for n in range(12)]


@pytest.fixture(params=["file", "memory"])
def store(request, tmp_path):
    return FileRatingStore(tmp_path / "ratings") if request.param == "file" else MemoryRatingStore()


def test_contract(store):
    assert isinstance(store, RatingStorePort)
    assert store.totals() == {}
    assert store.close(MARKS[0]) is False  # 묻지 않은 문서
    assert store.claim(MARKS[0]) is True
    assert store.claim(MARKS[0]) is False
    assert store.close(MARKS[0]) is True
    assert store.close(MARKS[0]) is False
    assert store.claim(MARKS[0]) is False  # 닫힌 뒤에도 다시 묻지 않는다
    store.add("2026-12", "slides", RatingAnswer("good", 1.5))
    store.add("2026-12", "slides", RatingAnswer("poor"))
    store.add("2027-01", "slides", RatingAnswer("good"))
    assert store.totals() == {
        "2026-12": {
            "slides": RatingTally(counts={"good": 1, "poor": 1}, hours_count=1, hours_sum=1.5)
        },
        "2027-01": {"slides": RatingTally(counts={"good": 1})},
    }


def test_files_cannot_be_joined(tmp_path):
    root = tmp_path / "data" / "ratings"
    store = FileRatingStore(root)
    for n, mark in enumerate(MARKS):
        store.claim(mark)
        store.close(mark)
        if n % 2:
            store.add("2026-12", "slides", RatingAnswer("good", 2))
    marks = json.loads((root / "marks.json").read_text())
    assert set(marks) == {"asked", "closed"}
    # 적힌 순서(= 답한 순서)가 남지 않는다. 답한 것과 건너뛴 것도 갈리지 않는다
    assert marks["asked"] == marks["closed"] == sorted(MARKS) != MARKS
    totals = json.loads((root / "totals.json").read_text())
    assert totals == {
        "2026-12": {"slides": {"counts": {"good": 6}, "hours_count": 6, "hours_sum": 12.0}}
    }
    assert {p.name for p in root.iterdir()} == {"marks.json", "totals.json", ".lock"}
    for name in ("marks.json", "totals.json"):
        found = (root / name).stat()
        assert stat.S_IMODE(found.st_mode) == 0o600
        assert found.st_mtime == 946684800  # 마지막 답의 시각이 백업 사본에 실리지 않게
    assert stat.S_IMODE(root.stat().st_mode) == 0o700


def test_a_new_store_reads_what_was_written(tmp_path):
    FileRatingStore(tmp_path).claim(MARKS[0])
    assert FileRatingStore(tmp_path).claim(MARKS[0]) is False


def test_only_one_of_many_claims_wins(tmp_path):
    with ThreadPoolExecutor(8) as pool:
        won = list(pool.map(lambda _: FileRatingStore(tmp_path).claim(MARKS[0]), range(24)))
    assert won.count(True) == 1


@pytest.mark.parametrize("name", ["marks.json", "totals.json"])
@pytest.mark.parametrize("body", [b"{broken", b"[]", b'{"asked": 3}', b'{"2026-12": {"x": 1}}'])
def test_broken_file_is_never_overwritten(tmp_path, name, body, caplog):
    store = FileRatingStore(tmp_path)
    (tmp_path / name).write_bytes(body)
    calls = (
        [lambda: store.claim(MARKS[0]), lambda: store.close(MARKS[0])]
        if name == "marks.json"
        else [lambda: store.add("2026-12", "slides", RatingAnswer("good")), store.totals]
    )
    for call in calls:
        with pytest.raises(RatingStoreUnavailable):
            call()
    assert (tmp_path / name).read_bytes() == body
    assert MARKS[0] not in caplog.text and "slides" not in caplog.text


def test_disk_error_is_the_port_error(tmp_path, monkeypatch):
    store = FileRatingStore(tmp_path)

    def broken(*a, **k):
        raise OSError("full")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(RatingStoreUnavailable):
        store.claim(MARKS[0])
    assert not list(tmp_path.glob("*.tmp")) and not list(tmp_path.glob(".*.tmp"))


def test_bad_shapes_are_refused(tmp_path):
    store = FileRatingStore(tmp_path)
    with pytest.raises(ValueError):
        store.claim("d-000000000001")  # 문서 번호 그대로는 적지 않는다
    for month, kind, choice in (("2026-13", "slides", "good"), ("2026-12", "../x", "good")):
        with pytest.raises(ValueError):
            store.add(month, kind, RatingAnswer(choice))


def test_backup_bundle_holds_the_folder(tmp_path):
    from rra.composition import build_feature_archives
    from rra.settings import Settings

    settings = Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs")
    found = build_feature_archives(settings)["ratings"]
    assert found.rel == "ratings" and found.archive.root == tmp_path / "data" / "ratings"
