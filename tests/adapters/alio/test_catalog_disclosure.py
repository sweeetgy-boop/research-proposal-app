"""공시 목록(카탈로그 CSV)의 원문 공개 여부 열 — 선택 매핑 (ADR 0107).

실제 CSV 를 본 적이 없다 — 머리글 후보와 값 표기는 지어낸 CSV 로만 확인한다. 열이 없어도 기존 행
해석(`CatalogEntry`)은 그대로다. `CatalogAlioItems`(홍보문 쪽 어댑터)는 카탈로그가 바뀌었을 때만
다시 읽고, 읽지 못하면 빈 목록 + `failed`.

비공개 과제가 "공개"로 읽히지 않게(독립 검토 반영):
- 머리글이 있는 첫 후보 열 **하나만** 읽는다 — 그 열이 비었다고 다음 후보 열로 넘어가지 않는다.
- 맨 "공개여부" 는 기본 후보가 아니다(설정으로만 켠다).
- 같은 공시 번호의 줄이 둘이면 첫 줄의 값만 쓰지 않는다(엇갈리면 맞추지 않는다). 번호 열이 없어 앱이
  만든 번호가 겹친 줄은 항목 둘로 본다.
"""

from __future__ import annotations

import os

import pytest

from rra.adapters.promo import CatalogAlioItems
from rra.adapters.sources.alio.catalog import (
    DEFAULT_COLUMNS,
    FileCatalog,
    catalog_disclosure,
    disclosure_column,
    normalize_catalog_row,
)
from rra.application.ports.promo_disclosure import AlioItemsPort
from rra.domain.rules.promo_disclosure import match_all
from tests.fakes_promo_disclosure import own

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
    assert catalog_disclosure({"원문 공개 여부": "공개"}, DEFAULT_COLUMNS) == "공개"
    assert catalog_disclosure({"원문 공개여부": "공개"}, DEFAULT_COLUMNS) == "공개"  # 띄어쓰기 무시
    # 맨 "공개여부" 는 기본 후보가 아니다 — 다른 뜻의 열일 수 있다
    assert DEFAULT_COLUMNS["disclosure_status"] == [
        "원문공개여부",
        "원문공개 여부",
        "원문 공개 여부",
    ]
    assert all("원문" in name for name in DEFAULT_COLUMNS["disclosure_status"])
    assert catalog_disclosure({"공개여부": "공개"}, DEFAULT_COLUMNS) == ""
    assert disclosure_column(["제목", "공개여부"], DEFAULT_COLUMNS) is None
    # 설정(sources.yaml alio.catalog.columns)으로만 다른 머리글을 켠다
    columns = {**DEFAULT_COLUMNS, "disclosure_status": ["공개구분"]}
    assert catalog_disclosure({"공개구분": "공개", "원문공개여부": "비공개"}, columns) == "공개"
    bare = {**DEFAULT_COLUMNS, "disclosure_status": ["공개여부"]}
    assert catalog_disclosure({"공개여부": "공개"}, bare) == "공개"
    assert len(catalog_disclosure({"원문공개여부": "가" * 500}, DEFAULT_COLUMNS)) == 50
    # 행 해석은 그대로 — 새 열은 CatalogEntry 에 실리지 않는다
    entry = normalize_catalog_row(row, DEFAULT_COLUMNS, INSTITUTIONS)
    assert set(entry.model_dump()) == {"catalog_id", "institution_tag", "title", "published", "url"}


def test_only_the_first_present_candidate_column_is_read():
    """머리글 `원문공개여부,공개여부`, 값 `(빈칸),공개` — 첫 열이 비었다고 둘째 열의 "공개"를 읽지
    않는다(둘째 열은 다른 뜻일 수 있다)."""
    columns = {**DEFAULT_COLUMNS, "disclosure_status": ["원문공개여부", "공개여부"]}
    header = ["제목", "원문공개여부", "공개여부"]
    assert disclosure_column(header, columns) == "원문공개여부"
    row = {"제목": "t", "원문공개여부": "", "공개여부": "공개"}
    assert catalog_disclosure(row, columns, header) == ""
    assert catalog_disclosure(row, columns) == ""  # 머리글을 주지 않아도(그 행의 칸 이름으로) 같다
    # 짧은 줄(뒤 칸이 없는 줄)도 머리글이 있는 그 열만 본다
    assert catalog_disclosure({"제목": "t", "공개여부": "공개"}, columns, header) == ""
    # 첫 후보 머리글이 파일에 없을 때만 다음 후보
    assert disclosure_column(["제목", "공개여부"], columns) == "공개여부"
    assert catalog_disclosure(
        {"제목": "t", "공개여부": "비공개"}, columns, ["제목", "공개여부"]
    ) == ("비공개")


@pytest.fixture
def catalog_dir(tmp_path):
    d = tmp_path / "catalog"
    d.mkdir()
    return d


async def test_file_catalog_reads_the_column_through_the_sandbox(catalog_dir, limits):
    (catalog_dir / "c.csv").write_bytes(CSV.encode("cp949"))
    catalog = FileCatalog(catalog_dir, limits=limits, institutions=INSTITUTIONS)
    assert await catalog.disclosures() == {
        "F-1": ("공개",),
        "F-2": ("비공개",),
        "F-3": ("",),  # 값이 없는 줄도 "읽은 줄"이다(같은 번호의 다른 줄과 견주려고)
        "F-4": ("부분공개",),
        "F-6": ("공개",),
    }  # 대상 기관이 아닌 행(F-5)은 없다
    assert await catalog.made_ids() == frozenset()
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


def port_for(catalog_dir, limits, columns=None):
    return CatalogAlioItems(
        lambda: FileCatalog(catalog_dir, limits=limits, institutions=INSTITUTIONS, columns=columns),
        catalog_dir,
    )


async def test_two_rows_with_one_number_never_use_only_the_first(catalog_dir, limits):
    """검토자 재현: 같은 공시 번호의 두 줄 `…,공개` / `…,비공개` — 첫 줄만 써서 "공개"가 되면
    안 된다."""
    (catalog_dir / "c.csv").write_bytes(
        (
            "기관코드,공시번호,제목,공시일,원문공개여부\n"
            "C0268,F-1,지어낸 과제 하나,2024-03-05,공개\n"
            "C0268,F-1,지어낸 과제 하나,2024-03-05,비공개\n"
            "C0268,F-2,지어낸 과제 둘,2024-03-05,비공개\n"
            "C0268,F-2,지어낸 과제 둘,2024-03-05,공개\n"
            "C0268,F-3,지어낸 과제 셋,2024-03-05,공개\n"
            "C0268,F-3,지어낸 과제 셋,2024-03-05,공개\n"
            "C0268,F-4,지어낸 과제 넷,2024-03-05,공개\n"
            "C0268,F-4,지어낸 과제 넷,2024-03-05,\n"
        ).encode("cp949")
    )
    catalog = FileCatalog(catalog_dir, limits=limits, institutions=INSTITUTIONS)
    assert (await catalog.disclosures())["F-1"] == ("공개", "비공개")
    items = {i.number: i for i in await port_for(catalog_dir, limits).items()}
    assert len(items) == 4
    assert (items["F-1"].status, items["F-1"].conflict) == (None, True)
    assert (items["F-2"].status, items["F-2"].conflict) == (None, True)
    assert (items["F-3"].status, items["F-3"].conflict) == ("open", False)  # 두 줄이 같으면 그대로
    assert (items["F-4"].status, items["F-4"].conflict) == (None, True)  # 한 줄만 읽혀도 엇갈림
    got = match_all([own(1, "지어낸 과제 하나")], list(items.values()))["alio:own-1"]
    assert (got.result, got.reason) == ("ambiguous", "conflict")  # 켜지지 않는다


async def test_rows_without_a_number_column_that_collide_are_two_items(catalog_dir, limits):
    """번호 열이 없는 CSV — 같은 기관·제목·공시일의 두 줄은 앱이 만든 번호가 같아진다. 같은 공시라고
    볼 근거가 없으니 항목 둘로 본다(제목·연도가 같은 항목이 둘 → 맞추지 않는다)."""
    (catalog_dir / "c.csv").write_bytes(
        (
            "기관코드,제목,공시일,원문공개여부\n"
            "C0268,지어낸 과제 하나,2024-03-05,공개\n"
            "C0268,지어낸 과제 하나,2024-03-05,비공개\n"
            "C0268,지어낸 과제 둘,2024-03-05,공개\n"
        ).encode("cp949")
    )
    catalog = FileCatalog(catalog_dir, limits=limits, institutions=INSTITUTIONS)
    entries = await catalog.entries()
    assert len(entries) == 2 and await catalog.made_ids() == {e.catalog_id for e in entries}
    items = await port_for(catalog_dir, limits).items()
    assert [(i.title, i.status, i.number) for i in items] == [
        ("지어낸 과제 하나", "open", ""),
        ("지어낸 과제 하나", "closed", ""),
        ("지어낸 과제 둘", "open", items[2].number),
    ]
    assert len({i.key for i in items}) == 3
    got = match_all([own(1, "지어낸 과제 하나"), own(2, "지어낸 과제 둘")], items)
    assert (got["alio:own-1"].result, got["alio:own-1"].reason) == ("ambiguous", "many_items")
    assert got["alio:own-2"].result == "matched_open"  # 한 줄짜리는 그대로 맞는다


async def test_empty_first_column_does_not_fall_through_in_a_file(catalog_dir, limits):
    """검토자 재현: 머리글 `원문공개여부,공개여부`, 값 `(빈칸),공개` → 읽지 않는다."""
    (catalog_dir / "c.csv").write_bytes(
        (
            "기관코드,공시번호,제목,공시일,원문공개여부,공개여부\n"
            "C0268,F-1,지어낸 과제 하나,2024-03-05,,공개\n"
            "C0268,F-2,지어낸 과제 둘,2024-03-05,비공개,공개\n"
        ).encode("cp949")
    )
    for columns in (None, {"disclosure_status": ["원문공개여부", "공개여부"]}):
        items = {i.number: i for i in await port_for(catalog_dir, limits, columns).items()}
        assert items["F-1"].status is None and items["F-2"].status == "closed"
        got = match_all([own(1, "지어낸 과제 하나")], list(items.values()))["alio:own-1"]
        assert (got.result, got.reason) == ("none", "no_status")
    # 기본 설정에서는 맨 "공개여부" 열만 있는 파일을 읽지 않는다
    bare = "기관코드,공시번호,제목,공시일,공개여부\nC0268,F-1,지어낸 과제 하나,2024-03-05,공개\n"
    (catalog_dir / "c.csv").write_bytes(bare.encode("cp949"))
    os.utime(catalog_dir / "c.csv", ns=(5, 5))
    catalog = FileCatalog(catalog_dir, limits=limits, institutions=INSTITUTIONS)
    assert await catalog.disclosures() == {}
    assert [i.status for i in await port_for(catalog_dir, limits).items()] == [None]
    on = {"disclosure_status": ["공개여부"]}
    assert [i.status for i in await port_for(catalog_dir, limits, on).items()] == ["open"]


async def test_catalog_alio_items_survive_a_broken_file(catalog_dir, limits):
    (catalog_dir / "c.csv").write_bytes(b"PK\x03\x04xlsx")  # CSV 가 아니다
    port = CatalogAlioItems(
        lambda: FileCatalog(catalog_dir, limits=limits, institutions=INSTITUTIONS), catalog_dir
    )
    assert await port.items() == [] and port.failed is True
    (catalog_dir / "c.csv").unlink()
    assert await port.items() == [] and port.failed is False
