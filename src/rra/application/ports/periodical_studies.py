"""연구 칸의 후보를 찾고 글을 쓰는 포트 (ADR 0152)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from rra.application.ports.periodical_writer import Spending
from rra.domain.models.periodical import NewsItem, Period
from rra.domain.models.periodical_content import Research
from rra.domain.models.periodical_studies import (
    Candidate,
    Implied,
    Seat,
    Span,
    StudyFind,
    StudyQuery,
)


@dataclass(frozen=True)
class Place:
    """연구 칸을 둘 자리와 그 쪽의 대표 소식."""

    slot: str
    label: str  # "차량"
    title: str
    body: str
    items: Sequence[NewsItem]
    texts: Mapping[str, str] = field(default_factory=dict, repr=False)  # 소식 id → 읽은 본문


@dataclass(frozen=True)
class Told:
    """고른 자료로 쓴 칸 하나 — `items` 는 서지에 연구 방법을 채운 것."""

    research: Research
    items: Sequence[NewsItem]
    dropped: Sequence[str] = ()  # 글을 받지 못해 뺀 자료의 제목


@runtime_checkable
class StudySourcePort(Protocol):
    """논문·국가 과제·특허의 자료원 하나. 사람 이름을 돌려주지 않는다."""

    id: str
    label: str

    async def find(self, query: StudyQuery, span: Span) -> StudyFind:
        """예외를 내지 않는다 — 못 찾은 까닭은 `failed` 에."""
        ...


@runtime_checkable
class StudyEditorPort(Protocol):
    async def queries(
        self, places: Sequence[Place], *, spending: Spending
    ) -> dict[str, StudyQuery]:
        """자리 → 주제어와 검색어."""
        ...

    async def look(
        self,
        place: Place,
        query: StudyQuery,
        period: Period,
        *,
        taken: Collection[str],
        spending: Spending,
    ) -> Seat:
        """후보를 찾아 관련성을 판정한 자리. 후보의 번호는 부르는 쪽이 다시 매긴다."""
        ...

    async def tell(
        self,
        place: Place,
        topic: str,
        chosen: Sequence[Candidate],
        period: Period,
        *,
        spending: Spending,
    ) -> Told:
        """고른 자료의 초록만으로 쓴 글. 확인되지 않는 문장은 버린다."""
        ...


@runtime_checkable
class ImplierPort(Protocol):
    async def imply(
        self, lines: Sequence[tuple[str, Sequence[str]]], period: Period, *, spending: Spending
    ) -> Implied:
        """이 호의 문장(글, 출처)만을 사실로 쓴 시사점 후보."""
        ...
