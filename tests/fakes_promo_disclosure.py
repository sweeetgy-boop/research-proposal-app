"""원문공개 확인 채우기 시험용 자료·대역 (ADR 0107). 자료는 모두 지어낸 것이다 — 실제 과제명·
공시 번호·사람 이름이 아니다. 공용 `tests/fakes.py` 에 넣지 않는다."""

from __future__ import annotations

from datetime import date
from typing import Any

from rra.domain.models import Document
from rra.domain.models.catalog import CatalogEntry
from rra.domain.models.promo_disclosure import AlioItem
from rra.domain.rules.promo_disclosure import catalog_item

TODAY = date(2026, 12, 22)
DAY = TODAY.isoformat()


def own(
    n: int | str,
    title: str,
    *,
    end: int | None = 2024,
    status: str | None = None,
    visibility: str = "public",
    orgs: tuple[str, ...] = ("korail",),
    **raw: Any,
) -> Document:
    """사내 공시완료 폴더의 공시 요약문(own_docs). `status=None` 이면 원문공개 칸이 없다."""
    return Document(
        doc_id=f"alio:own-{n}",
        source="alio",
        doc_type="internal_report",
        title=title,
        body="■ 연구목표\n지어낸 요약문이다.",
        orgs=list(orgs),
        department="가상연구처",
        project_period=(date(end - 1, 1, 1), date(end, 6, 30)) if end else None,
        text_basis="summary",
        visibility=visibility,  # type: ignore[arg-type]
        raw={
            "origin": "own_docs",
            "disclosed": True,
            "disclosure": {"status": status, "reason": None, "open_date": None},
            **raw,
        },
    )


def alio_summary(
    n: int | str,
    title: str,
    *,
    end: int | None = 2024,
    published: int | None = None,
    status: str | None = "공개",
    number: str | None = None,
    orgs: tuple[str, ...] = ("korail",),
) -> Document:
    """알리오 요약 inbox 로 적재된 문서(사내 공시완료 폴더의 것이 아니다)."""
    return Document(
        doc_id=f"alio:{number or f'sum-{n}'}",
        source="alio",
        doc_type="internal_report",
        title=title,
        body="[공개 요약]\n\n■ 연구목표\n지어낸 알리오 요약이다.",
        pub_date=date(published, 3, 1) if published else None,
        orgs=list(orgs),
        project_period=(date(end - 1, 1, 1), date(end, 6, 30)) if end else None,
        text_basis="summary",
        raw={
            "catalog_id": number,
            "catalog_matched": number is not None,
            "disclosure": {"status": status, "reason": None, "open_date": None},
        },
    )


def catalog_row(
    number: str, title: str, *, year: int | None = 2024, status: str = "공개", tag: str = "korail"
) -> AlioItem:
    """공시 목록(카탈로그 CSV) 한 행에서 온 알리오 항목."""
    entry = CatalogEntry(
        catalog_id=number,
        institution_tag=tag,
        title=title,
        published=date(year, 3, 1) if year else None,
    )
    return catalog_item(entry, status)


class FakeRepo:
    """관리자 목록용 저장소 대역 — `documents_of`·`get_document`."""

    def __init__(self, docs: list[Document]):
        self.docs = {d.doc_id: d for d in docs}

    async def documents_of(self, source: str, *, limit: int | None = None) -> list[Document]:
        found = [d for d in self.docs.values() if d.source == source]
        return found if limit is None else found[:limit]

    async def get_document(self, doc_id: str) -> Document | None:
        return self.docs.get(doc_id)


class FakeAlioItems:
    """AlioItemsPort 대역 — 공시 목록에서 읽은 항목."""

    def __init__(self, items: list[AlioItem] | None = None, *, failed: bool = False):
        self._items = list(items or [])
        self.failed = failed
        self.calls = 0

    async def items(self) -> list[AlioItem]:
        self.calls += 1
        return list(self._items)
