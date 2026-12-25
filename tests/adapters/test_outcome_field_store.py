"""확인한 과제 분야 저장·서비스 (ADR 0122) — 파일·메모리가 같은 포트를 같은 동작으로. 폴더 700·파일
600, 꼴이 아닌 키, 깨진 파일은 옮기고 확인 전으로, 지운 과제의 값은 치운다. 자료는 지어낸 것."""

from __future__ import annotations

import stat
from datetime import date
from types import SimpleNamespace

import pytest

from rra.adapters.fake.outcomes import MemoryOutcomeFieldStore
from rra.adapters.outcomes import FileOutcomeFieldStore
from rra.application.ports.outcome_field_store import FieldStoreUnreadable, OutcomeFieldStorePort
from rra.application.ports.run_store import ProjectNotFound, ProjectUnreadable
from rra.application.services.outcome_fields import OutcomeFields
from rra.composition import build_feature_archives
from rra.domain.models.research_field import FIELD_DIR, FieldMark
from rra.settings import Settings

OWNER, OTHER = "staff-aaaaaaaaaaaa", "staff-bbbbbbbbbbbb"
PID, PID2 = "p-aaaaaaaaaaaa", "p-bbbbbbbbbbbb"
DAY = date(2026, 12, 25)


def mark(pid=PID, field="technology") -> FieldMark:
    return FieldMark(project_id=pid, project_created_at="t1", field=field, confirmed_on=DAY)


@pytest.fixture(params=["file", "memory"])
def store(request, tmp_path):
    if request.param == "file":
        return FileOutcomeFieldStore(tmp_path / "outcomes" / "fields")
    return MemoryOutcomeFieldStore()


@pytest.fixture
def files(tmp_path):
    return FileOutcomeFieldStore(tmp_path / "outcomes" / "fields")


def test_round_trip_is_per_owner_and_project(store):
    assert isinstance(store, OutcomeFieldStorePort)
    assert store.get(OWNER, PID) is None
    store.put(OWNER, mark())
    assert store.get(OWNER, PID) == mark()
    assert store.get(OTHER, PID) is None and store.get(OWNER, PID2) is None
    store.put(OWNER, mark(field="management"))
    assert store.get(OWNER, PID).field == "management"
    assert store.delete(OWNER, PID) is True and store.delete(OWNER, PID) is False
    assert store.get(OWNER, PID) is None


def test_prune_removes_only_missing_projects_of_that_owner(store):
    for owner, pid in ((OWNER, PID), (OWNER, PID2), (OTHER, PID2)):
        store.put(owner, mark(pid))
    assert store.prune(OWNER, {PID}) == 1
    assert store.get(OWNER, PID) and store.get(OTHER, PID2)
    assert store.get(OWNER, PID2) is None


def test_modes_are_private(files):
    files.put(OWNER, mark())
    path = files.root / OWNER / f"{PID}.json"
    for folder in (files.root.parent, files.root, path.parent):
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in path.parent.iterdir()] == [path.name]  # 임시 파일이 남지 않는다


@pytest.mark.parametrize("owner", ["", "../x", "A", "a/b", None])
def test_bad_keys_never_become_paths(files, owner):
    assert files.get(owner, PID) is None and files.delete(owner, PID) is False
    assert files.prune(owner, set()) == 0
    with pytest.raises(ValueError):
        files.put(owner, mark())
    with pytest.raises(ValueError):
        files.put(OWNER, mark("../../x"))
    assert not files.root.exists()


@pytest.mark.parametrize("text", ["{", "[]", '{"project_id": "p-bbbbbbbbbbbb"}', "\udcff"])
def test_broken_file_is_moved_aside_and_can_be_confirmed_again(files, text):
    files.put(OWNER, mark())
    path = files.root / OWNER / f"{PID}.json"
    path.write_bytes(text.encode("utf-8", "surrogateescape"))
    assert files.get(OWNER, PID) is None
    assert len(list(path.parent.glob("*.corrupt-*"))) == 1
    files.put(OWNER, mark())
    assert files.get(OWNER, PID) == mark()
    assert files.prune(OWNER, {PID2}) == 2  # 옮겨 둔 것까지


def test_file_that_names_another_project_is_not_used(files):
    """꼴은 멀쩡해도 안에 적힌 과제가 파일 이름과 다르면 확인하지 않은 것으로 본다."""
    files.put(OWNER, mark(PID2))
    folder = files.root / OWNER
    (folder / f"{PID2}.json").rename(folder / f"{PID}.json")
    assert files.get(OWNER, PID) is None
    assert len(list(folder.glob("*.corrupt-*"))) == 1


def test_prune_keeps_the_moved_file_of_a_living_project(files):
    files.put(OWNER, mark())
    folder = files.root / OWNER
    (folder / f"{PID}.json").write_text("{", encoding="utf-8")
    assert files.get(OWNER, PID) is None
    assert files.prune(OWNER, {PID}) == 0
    assert len(list(folder.glob("*.corrupt-*"))) == 1


def test_disk_error_is_closed_not_silent(files):
    files.put(OWNER, mark())
    path = files.root / OWNER / f"{PID}.json"
    path.unlink()
    path.mkdir()
    with pytest.raises(FieldStoreUnreadable) as err:
        files.get(OWNER, PID)
    assert str(files.root) not in str(err.value)


def test_backup_carries_the_folder_the_app_writes(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs")
    found = build_feature_archives(settings)["outcomes"]
    assert found.rel == f"outcomes/{FIELD_DIR}"
    assert found.archive.root == tmp_path / "data" / "outcomes" / FIELD_DIR


# ── 서비스 ───────────────────────────────────────────────
class Projects:
    def __init__(self, *ids):
        self.ids = list(ids)
        self.error: Exception | None = None

    def project_ids(self, owner):
        if self.error:
            raise self.error
        return self.ids

    def load_project(self, owner, pid):
        if self.error:
            raise self.error
        if owner != OWNER or pid not in self.ids:
            raise ProjectNotFound(pid)
        return project(pid)


def project(pid=PID, created="t1"):
    return SimpleNamespace(id=pid, created_at=created, user=OWNER)


def service(store, *ids, clock=lambda: 0.0):
    projects = Projects(*(ids or (PID,)))
    return OutcomeFields(store, project_store=projects, today=lambda: DAY, clock=clock), projects


def test_confirm_change_and_clear(store):
    fields, _ = service(store)
    assert fields.response_field(OWNER, project()) == {"field": None, "field_label": None}
    assert fields.set(OWNER, project(), "technology") == mark()
    assert fields.project_field(OWNER, PID) == "technology"
    assert fields.response_field(OWNER, project())["field_label"] == "기술"
    fields.set(OWNER, project(), "management")
    assert fields.project_field(OWNER, PID) == "management"
    assert fields.set(OWNER, project(), None) is None
    assert fields.project_field(OWNER, PID) is None


def test_same_value_keeps_the_day(store):
    fields, _ = service(store)
    fields.set(OWNER, project(), "technology")
    fields.today = lambda: date(2027, 1, 1)
    assert fields.set(OWNER, project(), "technology").confirmed_on == DAY


def test_mark_of_a_deleted_project_does_not_stick_to_a_new_one(store):
    store.put(OWNER, mark())
    fields, _ = service(store)
    assert fields.get(OWNER, project(created="t2")) is None


def test_reading_for_other_features_never_raises(store):
    fields, projects = service(store)
    store.put(OWNER, mark())
    assert fields.project_field(OTHER, PID) is None
    assert fields.project_field("", PID) is None and fields.project_field(OWNER, None) is None
    for error in (ProjectUnreadable("x"), OSError("x"), RuntimeError("x"), ValueError("x")):
        projects.error = error
        assert fields.project_field(OWNER, PID) is None


def test_sweep_cleans_deleted_projects_once_an_hour(store):
    now = [0.0]
    fields, projects = service(store, PID, PID2, clock=lambda: now[0])
    store.put(OWNER, mark(PID2))
    fields.response_field(OWNER, project())
    projects.ids = [PID]  # PID2 를 지웠다
    fields.response_field(OWNER, project())
    assert store.get(OWNER, PID2) is not None  # 아직 — 한 시간에 한 번
    now[0] = 3601.0
    fields.response_field(OWNER, project())
    assert store.get(OWNER, PID2) is None


def test_sweep_keeps_everything_when_projects_cannot_be_read(store):
    fields, projects = service(store)
    store.put(OWNER, mark())
    projects.ids = []
    assert fields.sweep(OWNER, force=True) == 0
    projects.error = OSError("x")
    assert fields.sweep(OWNER, force=True) == 0
    assert store.get(OWNER, PID) is not None
