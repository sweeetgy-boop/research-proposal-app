"""[특허 출원 완료] 표시 저장의 폴더 권한 (F1 작은 수정 다, ADR 0107) — 저장소가 만드는 세 단계
(기능 폴더 `patents`·`filing`·소유자 폴더)가 모두 700 이고, 이미 755 로 만들어진 폴더도 다음
쓰기·지우기 때 700 으로 고쳐진다. 읽기는 권한을 건드리지 않는다. 자료는 지어낸 것."""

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
    assert store.get(OWNER, PID) is None  # 읽기는 권한을 건드리지 않는다
    assert mode(data / "patents") == 0o755
    store.put(OWNER, mark())
    assert [mode(p) for p in levels(data)] == [0o700, 0o700, 0o700]
    for folder in levels(data):
        os.chmod(folder, 0o755)  # noqa: S103
    assert store.delete(OWNER, PID) is True  # 지우기도 쓰기다
    assert [mode(p) for p in levels(data)] == [0o700, 0o700, 0o700]
