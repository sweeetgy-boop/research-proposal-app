"""한 줄 평가 저장소의 포트 계약 (파일·메모리가 같은 시험) + 파일 저장의 꼴·권한 (ADR 0131)."""

from __future__ import annotations

import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor

import pytest

from rra.adapters.ratings import FileRatingKey, FileRatingStore, MemoryRatingKey, MemoryRatingStore
from rra.application.ports.rating_store import (
    RatingSecretPort,
    RatingStorePort,
    RatingStoreUnavailable,
)
from rra.domain.models.rating import RatingAnswer, RatingBox, RatingTally
from rra.domain.rules.ratings import mark_of

MARKS = [mark_of(b"k" * 32, "doc", f"d-{n:012d}") for n in range(12)]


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
    store.add("slides", RatingAnswer("good", 1.5), batch=5)
    store.add("slides", RatingAnswer("poor"), batch=5)
    tally = RatingTally(counts={"good": 1, "poor": 1}, hours_count=1, hours_sum=1.5)
    assert store.totals() == {"slides": RatingBox(waiting=tally)}
    for _ in range(3):
        store.add("slides", RatingAnswer("good"), batch=5)
    assert store.totals()["slides"].shown == RatingTally(counts={"good": 4, "poor": 1})


def test_files_cannot_be_joined(tmp_path):
    root = tmp_path / "data" / "ratings"
    store = FileRatingStore(root)
    for n, mark in enumerate(MARKS):
        store.claim(mark)
        store.close(mark)
        if n % 2:
            store.add("slides", RatingAnswer("good", 2), batch=5)
    marks = json.loads((root / "marks.json").read_text())
    assert set(marks) == {"asked", "closed"}
    # 적힌 순서(= 답한 순서)가 남지 않는다. 답한 것과 건너뛴 것도 갈리지 않는다
    assert marks["asked"] == marks["closed"] == sorted(MARKS) != MARKS
    totals = json.loads((root / "totals.json").read_text())
    assert totals == {
        "slides": {
            "shown": {"counts": {"good": 5}, "hours_count": 5, "hours_sum": 10.0},
            "waiting": {"counts": {"good": 1}, "hours_count": 1, "hours_sum": 2.0},
        }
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
@pytest.mark.parametrize("body", [b"{broken", b"[]", b'{"asked": 3}', b'{"slides": {"x": 1}}'])
def test_broken_file_is_never_overwritten(tmp_path, name, body, caplog):
    store = FileRatingStore(tmp_path)
    (tmp_path / name).write_bytes(body)
    calls = (
        [lambda: store.claim(MARKS[0]), lambda: store.close(MARKS[0])]
        if name == "marks.json"
        else [lambda: store.add("slides", RatingAnswer("good"), batch=5), store.totals]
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
    for kind, choice in (("../x", "good"), ("slides", "좋음")):
        with pytest.raises(ValueError):
            store.add(kind, RatingAnswer(choice), batch=5)


def test_key_is_made_once_and_kept_private(tmp_path):
    root = tmp_path / "ratings_key"
    with ThreadPoolExecutor(8) as pool:
        made = set(pool.map(lambda _: FileRatingKey(root).secret(), range(24)))
    assert len(made) == 1 and len(made.pop()) == 32
    assert [p.name for p in root.iterdir()] == ["secret"]
    assert stat.S_IMODE((root / "secret").stat().st_mode) == 0o600
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    for key in (FileRatingKey(root), MemoryRatingKey()):
        assert isinstance(key, RatingSecretPort) and key.secret() == key.secret()
    assert MemoryRatingKey().secret() != MemoryRatingKey().secret()


def test_lost_key_is_remade_but_a_broken_one_is_left_alone(tmp_path, caplog):
    first = FileRatingKey(tmp_path).secret()
    (tmp_path / "secret").unlink()
    assert FileRatingKey(tmp_path).secret() != first  # 잃으면 한 번 더 물을 뿐이다
    (tmp_path / "secret").write_text("abcd")
    with pytest.raises(RatingStoreUnavailable):
        FileRatingKey(tmp_path).secret()
    assert (tmp_path / "secret").read_text() == "abcd" and "abcd" not in caplog.text


def test_backup_bundle_holds_the_totals_but_not_the_key(tmp_path):
    from rra.composition import build_feature_archives
    from rra.settings import Settings

    data = tmp_path / "data"
    settings = Settings(_env_file=None, data_dir=data, runs_dir=tmp_path / "runs")
    archives = build_feature_archives(settings)
    assert archives["ratings"].rel == "ratings"
    assert archives["ratings"].archive.root == data / "ratings"
    key = data / "ratings_key"
    for found in archives.values():  # 어느 묶음도 비밀 폴더나 그 위를 담지 않는다
        assert found.archive.root != key and found.archive.root not in key.parents
