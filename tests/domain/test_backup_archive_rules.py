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
