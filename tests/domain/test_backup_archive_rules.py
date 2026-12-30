"""백업 묶음 규칙 (ADR 0087) — 안전한 상대 경로·임시 파일·사본 옆 파일 분류."""

from datetime import datetime, timedelta

import pytest

from rra.domain.rules.backup_archive import (
    PhotoRecord,
    copy_family,
    copy_file,
    extra_file,
    inside_store,
    is_fresh_piece,
    is_scratch,
    is_torn,
    listing_file,
    notifications_file,
    photo_labels,
    photo_record,
    record_beside,
    restorable,
    runs_file,
    safe_relpath,
    sidecar,
    stray_photos,
)


@pytest.mark.parametrize(
    "name",
    ["local/run1/state.json", "a/b/c.json", "staff_x/run/versions/draft_v1.json", "x"],
)
def test_safe_relpath_accepts_plain_relative_paths(name):
    assert safe_relpath(name)


@pytest.mark.parametrize(
    "name",
    [
        "",
        "/etc/passwd",
        "../outside",
        "a/../../b",
        "a/./b",
        "a//b",
        "a\\b",
        "C:/x",
        "c:x",
        "a/\x00b",
        "..",
        ".",
    ],
)
def test_safe_relpath_rejects_escapes(name):
    assert not safe_relpath(name)


def test_scratch_files_are_locks_and_temps():
    assert is_scratch(".lock") and is_scratch(".figures.lock") and is_scratch(".generate.lock")
    assert is_scratch(".state.json.ab12cd34.tmp")
    assert not is_scratch("state.json") and not is_scratch("figures_job.json")


def test_sidecar_kinds():
    stem = "rra-20261215-033000"
    assert sidecar(stem, f"{stem}.runs.tar.gz") == ("runs", "runs.tar.gz")
    assert sidecar(stem, f"{stem}.photos.json") == ("photos", "photos.json")
    # 알림 폴더 묶음(ADR 0093)
    assert sidecar(stem, f"{stem}.notifications.tar.gz") == (
        "notifications",
        "notifications.tar.gz",
    )
    assert sidecar(stem, f"{stem}.templates.form.hwpx") == ("extra", "templates.form.hwpx")
    assert sidecar(stem, f"{stem}.sqlite") is None
    assert sidecar(stem, "rra-20261214-033000.runs.tar.gz") is None


def test_sidecar_feature_archives_only_for_known_names():
    """기능 데이터 묶음(ADR 0102) — 조립이 아는 이름만 feature, 나머지 .tar.gz 는 extra."""
    from rra.domain.rules.backup_archive import feature_archive_file, valid_feature_archive

    stem = "rra-20261215-033000"
    known = ("feedback", "deadlines")
    assert sidecar(stem, f"{stem}.feedback.tar.gz", known) == ("feature", "feedback")
    assert sidecar(stem, f"{stem}.deadlines.tar.gz", known) == ("feature", "deadlines")
    assert sidecar(stem, f"{stem}.feedback.tar.gz") == ("extra", "feedback.tar.gz")
    assert sidecar(stem, f"{stem}.other.tar.gz", known) == ("extra", "other.tar.gz")
    # 이미 쓰는 이름은 그대로
    assert sidecar(stem, f"{stem}.runs.tar.gz", ("runs",)) == ("runs", "runs.tar.gz")
    assert sidecar(stem, f"{stem}.notifications.tar.gz", known)[0] == "notifications"
    assert feature_archive_file(stem, "feedback") == f"{stem}.feedback.tar.gz"
    for bad in ("runs", "notifications", "photos", "sqlite", "A", "a.b", "a/b", "", "1x"):
        assert not valid_feature_archive(bad)
        with pytest.raises(ValueError):
            feature_archive_file(stem, bad)


def test_copy_and_side_file_names():
    """운영 백업이 기대는 이름 — 바꾸면 옛 사본의 보관·복원이 어긋난다."""
    copy = copy_file("rra", datetime(2026, 1, 2, 3, 4, 5))
    assert copy == "rra-20260102-030405.sqlite" and copy_family(copy) == "rra"
    assert copy_family("my-db-20260102-030405.sqlite") == "my-db"
    for name in ("rra.sqlite", "rra-2026.sqlite", f"{copy}.part", "-20260102-030405.sqlite"):
        assert copy_family(name) is None
    stem = "rra-20260102-030405"
    assert runs_file(stem) == f"{stem}.runs.tar.gz"
    assert notifications_file(stem) == f"{stem}.notifications.tar.gz"
    assert listing_file(stem) == f"{stem}.photos.json"
    assert extra_file(stem, "templates", "a.hwpx") == f"{stem}.templates.a.hwpx"
    made = (runs_file(stem), notifications_file(stem), listing_file(stem))
    # 백업이 만든 이름을 복원이 알아본다
    assert [sidecar(stem, name)[0] for name in made] == ["runs", "notifications", "photos"]


def test_photo_store_paths_and_strays():
    assert inside_store("local/runs/r/a.jpg")
    assert not any(inside_store(rel) for rel in ("../a.jpg", "a/../../b", "/a.jpg"))
    assert stray_photos(["a", "b", "c"], {"b"}) == ["a", "c"] and stray_photos([], {"b"}) == []


def test_torn_and_restorable_photos():
    assert is_torn(1, 2) and not is_torn(2, 2) and not is_torn(3, 2)
    assert [restorable(size, 2) for size in (None, 1, 2, 3)] == ["missing", "short", "ok", "larger"]


SHA = "a" * 64


def test_restorable_believes_the_record_first():
    kept = PhotoRecord(4, SHA)
    seen = [(4, 4), (4, 2), (4, 9), (2, 2), (2, 1), (5, 5), (None, 4)]
    states = [restorable(size, listed, kept, lambda: SHA) for size, listed in seen]
    assert states == ["ok", "larger", "ok", "short", "short", "damaged", "missing"]
    assert restorable(4, 4, kept, lambda: "b" * 64) == "damaged"


@pytest.mark.parametrize(
    "body",
    [None, b"", b"{", b"[]", b"3", b"\xff", b'{"bytes": 3}', b'{"bytes": 3, "sha256": "x"}']
    + [f'{{"bytes": {n}, "sha256": "{SHA}"}}'.encode() for n in ("0", "-1", "true", "2.0", '"3"')]
    + [b'{"bytes": 3, "sha256": 7}', b"[" * 100_000],
)
def test_broken_record_is_no_record(body):
    assert photo_record(body) is None


def test_record_is_read_only_for_photos():
    assert photo_record(f'{{"bytes": 3, "sha256": "{SHA}"}}'.encode()) == PhotoRecord(3, SHA)
    names = ["u/runs/r/a.jpg", "u/a.png", "u/a.json", "u/a"]
    assert [record_beside(n) for n in names] == ["u/runs/r/a.json", "u/a.json", None, None]


def test_fresh_piece():
    now = datetime(2026, 12, 30, 3, 30)
    ages = [timedelta(seconds=s) for s in (-3600, -60, -5, 0, 59, 60)]
    fresh = [is_fresh_piece(now - age, now) for age in ages]
    assert fresh == [False, False, True, True, True, False]  # 먼 앞날로 적힌 것은 새것이 아니다


def test_photo_names_for_the_command_have_no_owner():
    rels = [f"staff-a/runs/r1/a.{ext}" for ext in ("jpg", "json")] + ["staff-a/runs/r2/b.png"]
    assert photo_labels(rels) == ["제안서 r1 · 사진 a", "제안서 r2 · 사진 b"]
