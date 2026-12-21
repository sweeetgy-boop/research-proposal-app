"""[특허 출원 완료] 표시 저장 (E1, ADR 0104 덧붙임) — 파일·메모리 구현이 같은 포트를 같은 동작으로
지난다. 폴더 700·파일 600, 꼴이 아닌 키, 깨진 파일은 옆으로 옮기고 닫힌다. 자료는 지어낸 것."""

from __future__ import annotations

import json
import stat
from datetime import date

import pytest

from rra.adapters.fake.patents import MemoryPatentFilingStore
from rra.adapters.patents import FilePatentFilingStore
from rra.application.ports.patent_filing_store import FilingStoreUnreadable, PatentFilingStorePort
from rra.domain.models.patent_filing import FILING_UNREADABLE, FilingMark

OWNER, OTHER_OWNER = "staff-aaaaaaaaaaaa", "staff-bbbbbbbbbbbb"
PID, OTHER_PID = "p-aaaaaaaaaaaa", "p-bbbbbbbbbbbb"


def mark(pid: str = PID, on: date = date(2026, 12, 21)) -> FilingMark:
    return FilingMark(project_id=pid, project_created_at="2026-12-01T00:00:00+00:00", filed_on=on)


@pytest.fixture(params=["file", "memory"])
def store(request, tmp_path):
    if request.param == "file":
        return FilePatentFilingStore(tmp_path / "patents" / "filing")
    return MemoryPatentFilingStore()


def test_implements_the_port(store):
    assert isinstance(store, PatentFilingStorePort)


def test_put_get_delete_round_trip_is_per_owner_and_project(store):
    assert store.get(OWNER, PID) is None
    store.put(OWNER, mark())
    assert store.get(OWNER, PID) == mark()
    assert store.get(OTHER_OWNER, PID) is None  # 다른 사람의 같은 과제 id 에 붙지 않는다
    assert store.get(OWNER, OTHER_PID) is None
    store.put(OWNER, mark(on=date(2026, 12, 22)))  # 바꾼다
    assert store.get(OWNER, PID).filed_on == date(2026, 12, 22)
    assert store.delete(OWNER, PID) is True
    assert store.get(OWNER, PID) is None
    assert store.delete(OWNER, PID) is False


@pytest.fixture
def files(tmp_path):
    return FilePatentFilingStore(tmp_path / "patents" / "filing")


def test_file_layout_modes_and_body(files, tmp_path):
    files.put(OWNER, mark())
    folder = tmp_path / "patents" / "filing" / OWNER
    path = folder / f"{PID}.json"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE((tmp_path / "patents" / "filing").stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "project_id": PID,
        "project_created_at": "2026-12-01T00:00:00+00:00",
        "filed_on": "2026-12-21",
    }
    assert [p.name for p in folder.iterdir() if p.suffix == ".tmp"] == []


@pytest.mark.parametrize("owner", ["", "../x", "A-upper", "a/b", "x" * 40, "staff:abc"])
def test_bad_owner_keys_never_become_paths(files, tmp_path, owner):
    assert files.get(owner, PID) is None
    assert files.delete(owner, PID) is False
    with pytest.raises(ValueError):
        files.put(owner, mark())
    assert not (tmp_path / "patents" / "filing").exists() or not any(
        (tmp_path / "patents" / "filing").rglob("*.json")
    )


@pytest.mark.parametrize("pid", ["", "p-../x", "d-aaaaaaaaaaaa", "p-AAAAAAAAAAAA", "p-short"])
def test_bad_project_ids_never_become_paths(files, pid):
    assert files.get(OWNER, pid) is None
    assert files.delete(OWNER, pid) is False
    with pytest.raises(ValueError):
        files.put(OWNER, FilingMark(project_id=pid, filed_on=date(2026, 12, 21)))


@pytest.mark.parametrize(
    "body",
    [
        "{not json",
        "[]",
        '{"project_id": "p-aaaaaaaaaaaa"}',
        json.dumps(mark(OTHER_PID).model_dump(mode="json")),
    ],
)
def test_corrupt_file_is_moved_aside_and_stays_closed(files, tmp_path, body):
    folder = tmp_path / "patents" / "filing" / OWNER
    folder.mkdir(parents=True)
    path = folder / f"{PID}.json"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(FilingStoreUnreadable) as err:
        files.get(OWNER, PID)
    assert str(err.value) == FILING_UNREADABLE
    assert not path.exists()
    moved = list(folder.glob(f"{PID}.json.corrupt-*"))
    assert len(moved) == 1 and moved[0].read_text(encoding="utf-8") == body
    # 옮긴 파일이 남아 있는 동안 읽기·쓰기·지우기는 닫힌다 — 빈 값으로 읽고 덮어쓰지 않는다
    for call in (
        lambda: files.get(OWNER, PID),
        lambda: files.put(OWNER, mark()),
        lambda: files.delete(OWNER, PID),
    ):
        with pytest.raises(FilingStoreUnreadable):
            call()
    assert not path.exists()
    # 다른 과제는 그대로 쓴다
    files.put(OWNER, mark(OTHER_PID))
    assert files.get(OWNER, OTHER_PID) == mark(OTHER_PID)
    # 관리자가 치우면 다시 열린다
    moved[0].unlink()
    assert files.get(OWNER, PID) is None
    files.put(OWNER, mark())
    assert files.get(OWNER, PID) == mark()


def test_corrupt_file_found_while_writing_is_not_overwritten(files, tmp_path):
    folder = tmp_path / "patents" / "filing" / OWNER
    folder.mkdir(parents=True)
    (folder / f"{PID}.json").write_text("깨짐", encoding="utf-8")
    with pytest.raises(FilingStoreUnreadable):
        files.put(OWNER, mark())
    assert len(list(folder.glob(f"{PID}.json.corrupt-*"))) == 1
    assert not (folder / f"{PID}.json").exists()


def test_disk_errors_become_the_closed_error(tmp_path):
    blocker = tmp_path / "patents"
    blocker.write_text("폴더가 아니라 파일", encoding="utf-8")
    files = FilePatentFilingStore(blocker / "filing")
    assert files.get(OWNER, PID) is None  # 없는 것으로 읽힌다(폴더가 없다)
    with pytest.raises(FilingStoreUnreadable):
        files.put(OWNER, mark())
