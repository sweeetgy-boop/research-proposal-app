"""공시 목록(카탈로그 CSV)의 원문 공개 여부 열 — 선택 매핑 (ADR 0107).

실제 CSV 를 본 적이 없다 — 머리글 후보와 값 표기는 지어낸 CSV 로만 확인한다. 열이 없어도 기존 행
해석(`CatalogEntry`)은 그대로다. `CatalogAlioItems`(홍보문 쪽 어댑터)는 카탈로그가 바뀌었을 때만
다시 읽고, 읽지 못하면 빈 목록 + `failed`.
"""

from __future__ import annotations

import os

import pytest

from rra.adapters.promo import CatalogAlioItems
from rra.adapters.sources.alio.catalog import (
    DEFAULT_COLUMNS,
    FileCatalog,
    catalog_disclosure,
    normalize_catalog_row,
)
from rra.application.ports.promo_disclosure import AlioItemsPort

INSTITUTIONS = [
    {"code": "C0268", "name": "한국철도공사", "tag": "korail"},
    {"code": "C0269", "name": "한국철도기술연구원", "tag": "krri"},
]
CSV = (
    "기관코드,기관명,공시번호,제목,공시일,원문공개여부\n"
    "C0268,한국철도공사,F-1,지어낸 과제 하나,2024-03-05,공개\n"
    "C0268,한국철도공사,F-2,지어낸 과제 둘,2024-04-01, 비공개 \n"
    "C0268,한국철도공사,F-3,지어낸 과제 셋,2023-02-01,\n"
    "C0268,한국철도공사,F-4,지어낸 과제 넷,2023-02-01,부분공개\n"
    "C0001,다른기관,F-5,무관,2024-01-02,공개\n"
    "C0269,한국철도기술연구원,F-6,지어낸 과제 여섯,2024-01-02,공개\n"
)


def test_disclosure_column_is_optional_and_only_cleaned():
    row = {"기관코드": "C0268", "제목": "t", "원문공개여부": " 비공개\t(사유) "}
    assert catalog_disclosure(row, DEFAULT_COLUMNS) == "비공개 (사유)"
    assert catalog_disclosure({"기관코드": "C0268", "제목": "t"}, DEFAULT_COLUMNS) == ""
    assert catalog_disclosure({"공개여부": "공개"}, DEFAULT_COLUMNS) == "공개"
    assert catalog_disclosure({"원문 공개 여부": "공개"}, DEFAULT_COLUMNS) == "공개"
    # 설정(sources.yaml alio.catalog.columns)으로 머리글을 바꿀 수 있다
    columns = {**DEFAULT_COLUMNS, "disclosure_status": ["공개구분"]}
    assert catalog_disclosure({"공개구분": "공개", "원문공개여부": "비공개"}, columns) == "공개"
    assert len(catalog_disclosure({"원문공개여부": "가" * 500}, DEFAULT_COLUMNS)) == 50
    # 행 해석은 그대로 — 새 열은 CatalogEntry 에 실리지 않는다
    entry = normalize_catalog_row(row, DEFAULT_COLUMNS, INSTITUTIONS)
    assert set(entry.model_dump()) == {"catalog_id", "institution_tag", "title", "published", "url"}


@pytest.fixture
def catalog_dir(tmp_path):
    d = tmp_path / "catalog"
    d.mkdir()
    return d


async def test_file_catalog_reads_the_column_through_the_sandbox(catalog_dir, limits):
    (catalog_dir / "c.csv").write_bytes(CSV.encode("cp949"))
    catalog = FileCatalog(catalog_dir, limits=limits, institutions=INSTITUTIONS)
    assert await catalog.disclosures() == {
        "F-1": "공개",
        "F-2": "비공개",
        "F-4": "부분공개",
        "F-6": "공개",
    }  # 값이 없는 행(F-3)·대상 기관이 아닌 행(F-5)은 없다
    assert [e.catalog_id for e in await catalog.entries()] == ["F-1", "F-2", "F-3", "F-4", "F-6"]


async def test_catalog_without_the_column_has_no_disclosures(catalog_dir, limits):
    (catalog_dir / "c.csv").write_bytes(
        "기관코드,공시번호,제목,공시일\nC0268,F-1,지어낸 과제 하나,2024-03-05\n".encode("cp949")
    )
    catalog = FileCatalog(catalog_dir, limits=limits, institutions=INSTITUTIONS)
    assert await catalog.disclosures() == {}
    assert len(await catalog.entries()) == 1


async def test_catalog_alio_items_rereads_only_when_the_folder_changes(catalog_dir, limits):
    made = []

    def make():
        made.append(1)
        return FileCatalog(catalog_dir, limits=limits, institutions=INSTITUTIONS)

    port = CatalogAlioItems(make, catalog_dir)
    assert isinstance(port, AlioItemsPort)
    assert await port.items() == [] and made == [] and port.failed is False  # 파일 없음
    path = catalog_dir / "c.csv"
    path.write_bytes(CSV.encode("cp949"))
    items = await port.items()
    assert [(i.kind, i.number, i.year, i.year_basis, i.status, i.orgs) for i in items] == [
        ("catalog", "F-1", 2024, "published", "open", ("korail",)),
        ("catalog", "F-2", 2024, "published", "closed", ("korail",)),
        ("catalog", "F-3", 2023, "published", None, ("korail",)),
        ("catalog", "F-4", 2023, "published", None, ("korail",)),  # "부분공개" 는 읽지 않는다
        ("catalog", "F-6", 2024, "published", "open", ("krri",)),
    ]
    assert await port.items() == items and made == [1]  # 바뀌지 않았으면 다시 읽지 않는다
    changed = CSV.replace("F-1,지어낸 과제 하나,2024-03-05,공개", "F-1,x,2024-03-05,비공개")
    path.write_bytes(changed.encode("cp949"))
    os.utime(path, ns=(1, 1))
    again = await port.items()
    assert made == [1, 1] and again[0].status == "closed"  # 새 파일은 재시작 없이 읽힌다


async def test_catalog_alio_items_survive_a_broken_file(catalog_dir, limits):
    (catalog_dir / "c.csv").write_bytes(b"PK\x03\x04xlsx")  # CSV 가 아니다
    port = CatalogAlioItems(
        lambda: FileCatalog(catalog_dir, limits=limits, institutions=INSTITUTIONS), catalog_dir
    )
    assert await port.items() == [] and port.failed is True
    (catalog_dir / "c.csv").unlink()
    assert await port.items() == [] and port.failed is False
