"""백업 묶음 규칙 (ADR 0087) — 안전한 상대 경로·임시 파일·사본 옆 파일 분류."""

import pytest

from rra.domain.rules.backup_archive import is_scratch, safe_relpath, sidecar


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
