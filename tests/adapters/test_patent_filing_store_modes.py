"""[특허 출원 완료] 표시 저장의 폴더 권한 (F1 작은 수정 다, ADR 0107) — 저장소가 만드는 세 단계
(기능 폴더 `patents`·`filing`·소유자 폴더)가 모두 700 이고, 이미 755 로 만들어진 폴더도 다음
쓰기·지우기 때, 그리고 읽기 때도(폴더가 있으면 — 만들지는 않는다) 700 으로 고쳐진다. 운영의 755
폴더가 배포 뒤 첫 조회에서 고쳐지게. 자료는 지어낸 것."""

from __future__ import annotations

import os
import stat
from datetime import date

from rra.adapters.patents import FilePatentFilingStore
from rra.domain.models.patent_filing import FilingMark

OWNER = "staff-aaaaaaaaaaaa"
PID = "p-aaaaaaaaaaaa"


def mark() -> FilingMark:
    return FilingMark(
        project_id=PID, project_created_at="2026-12-01T00:00:00+00:00", filed_on=date(2026, 12, 22)
    )


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def levels(data):
    feature = data / "patents"
    return feature, feature / "filing", feature / "filing" / OWNER


def test_every_level_the_store_makes_is_700(tmp_path):
    data = tmp_path / "data"
    data.mkdir(mode=0o755)
    old = os.umask(0o022)  # 운영과 같은 기본 umask — mkdir(parents=True) 는 755 로 만든다
    try:
        FilePatentFilingStore(data / "patents" / "filing").put(OWNER, mark())
    finally:
        os.umask(old)
    assert [mode(p) for p in levels(data)] == [0o700, 0o700, 0o700]
    assert mode(data / "patents" / "filing" / OWNER / f"{PID}.json") == 0o600
    assert mode(data) == 0o755  # 데이터 폴더 자체는 이 저장소의 것이 아니다 — 건드리지 않는다


def test_folders_made_wide_before_are_fixed_on_the_next_write(tmp_path):
    data = tmp_path / "data"
    for folder in levels(data):
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o755)  # noqa: S103 — 고치기 전 코드가 만든 꼴
    store = FilePatentFilingStore(data / "patents" / "filing")
    store.put(OWNER, mark())
    assert [mode(p) for p in levels(data)] == [0o700, 0o700, 0o700]
    for folder in levels(data):
        os.chmod(folder, 0o755)  # noqa: S103
    assert store.delete(OWNER, PID) is True  # 지우기도 쓰기다
    assert [mode(p) for p in levels(data)] == [0o700, 0o700, 0o700]


def test_reading_also_fixes_folders_that_exist_and_makes_none(tmp_path):
    data = tmp_path / "data"
    store = FilePatentFilingStore(data / "patents" / "filing")
    assert store.get(OWNER, PID) is None
    assert not (data / "patents").exists()  # 읽기는 폴더를 만들지 않는다
    for folder in levels(data)[:2]:  # 기능 폴더·filing 만 있고 소유자 폴더는 아직 없다
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o755)  # noqa: S103
    assert store.get(OWNER, PID) is None  # 표시가 없는 과제의 조회(배포 뒤 첫 조회)
    assert [mode(p) for p in levels(data)[:2]] == [0o700, 0o700]
    assert not levels(data)[2].exists()
    store.put(OWNER, mark())
    for folder in levels(data):
        os.chmod(folder, 0o755)  # noqa: S103
    assert store.get(OWNER, PID) == mark()
    assert [mode(p) for p in levels(data)] == [0o700, 0o700, 0o700]
    assert mode(data) != 0o700 or mode(tmp_path) == 0o700  # 데이터 폴더 자체는 건드리지 않는다


def test_a_parent_the_store_did_not_make_is_left_alone(tmp_path):
    """`filing` 이 아직 없는데 부모만 있다 — 다른 것이 만든 폴더일 수 있다. 읽기도 첫 쓰기도 그
    부모의 권한을 건드리지 않는다. 이 저장소가 `filing` 을 만든 뒤(그 자리가 이 저장소의 것이 된
    뒤)에는 고친다."""
    shared = tmp_path / "shared"
    shared.mkdir()
    os.chmod(shared, 0o755)  # noqa: S103
    store = FilePatentFilingStore(shared / "filing")
    assert store.get(OWNER, PID) is None
    assert mode(shared) == 0o755 and not (shared / "filing").exists()  # 읽기: 그대로
    store.put(OWNER, mark())
    assert mode(shared) == 0o755  # 첫 쓰기: 부모는 그대로
    assert mode(shared / "filing") == 0o700 and mode(shared / "filing" / OWNER) == 0o700
    assert store.get(OWNER, PID) == mark()
    assert mode(shared) == 0o700  # `filing` 이 생긴 뒤에는 이 저장소의 자리다


def test_chmod_failure_is_swallowed_and_the_store_still_works(tmp_path, monkeypatch):
    """폴더 권한을 고치지 못해도(권한 없음·읽기 전용 볼륨) 읽기·쓰기·지우기는 계속한다."""
    from rra.adapters.patents import filing_store

    data = tmp_path / "data"
    store = FilePatentFilingStore(data / "patents" / "filing")
    store.put(OWNER, mark())
    for folder in levels(data):
        os.chmod(folder, 0o755)  # noqa: S103
    real, refused = os.chmod, []

    def chmod(path, mode_, *args, **kwargs):
        if os.path.isdir(path):
            refused.append(str(path))
            raise PermissionError("고칠 수 없음")
        return real(path, mode_, *args, **kwargs)

    monkeypatch.setattr(filing_store.os, "chmod", chmod)
    assert store.get(OWNER, PID) == mark()  # 읽기
    store.put(OWNER, mark())  # 쓰기
    assert store.delete(OWNER, PID) is True  # 지우기
    assert store.get(OWNER, PID) is None
    assert len(refused) >= 9  # 세 단계 × (읽기·쓰기·지우기) — 고치려 했지만 삼켰다
    assert [mode(p) for p in levels(data)] == [0o755, 0o755, 0o755]
