"""가짜 모드의 유사과제 연구비 (ADR 0118, RRA_FAKE_LLM=1) — 조립 `rra.compose_ext.budget` 만 쓴다.

공용 가짜 저장소의 과제에는 연구비가 없다. 지어낸 사내 과제를 **이 기능에만** 겹쳐 보인다(② 화면과
다른 기능의 건수가 흔들리지 않게). 직원 계정은 유사 과제 3건(+표에 나온 1건, 값 확인 필요 1건), 공용
계정은 internal 이 빠져 1건 — 범위를 내는 경우와 내지 않는 경우가 모두 보인다.
제안 글에 "유사과제 확인 실패 시험" 이 있으면 엔진 오류를 흉내 낸다. 제목·금액은 모두 지어낸 것이다.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from datetime import date
from typing import Any

from rra.domain.models import Document, OverlapAlert

FAIL_MARK = "유사과제 확인 실패 시험"


def _own(
    key: str, title: str, year: int, won: int, *, internal: bool = True, status: str = "completed"
) -> Document:
    return Document(
        doc_id=f"own:budget-fake-{key}",
        source="own",
        doc_type="rnd_project",
        title=title,
        orgs=["korail"],
        project_period=(date(year, 1, 1), date(year, 12, 31)),
        text_basis="abstract",
        visibility="internal" if internal else "public",
        raw={"budget_krw": won, "status": status, "kind": "history"},
    )


FAKE_PROJECTS: tuple[Document, ...] = (
    _own("a", "선로 점검 로봇 시험 연구 (가짜)", 2025, 120_000_000, internal=False),
    Document(
        doc_id="alio:budget-fake-a",
        source="alio",
        doc_type="internal_report",
        title="선로 점검 로봇 시험 연구 (가짜)",
        orgs=["korail"],
        pub_date=date(2026, 2, 1),
        text_basis="summary",
        raw={"origin": "own_docs", "budget_krw": 118_500_000, "budget_text": "118,500천원"},
    ),
    _own("b1", "2023년도 배수로 상태 조사 연구 (가짜)", 2023, 75_500_000),
    _own("b2", "2024년도 배수로 상태 조사 연구 (가짜)", 2024, 80_000_900),
    _own("c", "노반 침하 측정 방법 연구 (가짜)", 2022, 45_678_900, status="stopped"),
    _own("d", "침목 균열 기록 정리 연구 (가짜)", 2021, 2_340, internal=False),
    _own("e", "역사 누수 탐지 연구 (가짜)", 2020, 300_000_000),
)
_ROWS: tuple[tuple[str, tuple[str, ...], str | None], ...] = (
    ("own:budget-fake-a", ("alio:budget-fake-a",), "same"),
    ("own:budget-fake-b2", ("own:budget-fake-b1",), "partial"),
    ("own:budget-fake-c", (), "partial"),
    ("own:budget-fake-d", (), "partial"),
    ("own:budget-fake-e", (), None),  # AI 판정이 없는 행 — [유사함]이 아니다
)


class FakeReferenceRepository:
    """`get_document` 만 겹쳐 보이고 나머지는 원래 저장소에 맡긴다."""

    def __init__(self, inner: Any, *, public_only: bool):
        self._inner = inner
        self._docs = {
            d.doc_id: d for d in FAKE_PROJECTS if not public_only or d.visibility == "public"
        }

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    async def get_document(self, doc_id: str) -> Document | None:
        return self._docs.get(doc_id) or await self._inner.get_document(doc_id)


def fake_repository(repository: Callable[[Any], Any]) -> Callable[[Any], Any]:
    def scoped(principal: Any) -> FakeReferenceRepository:
        guest = getattr(principal, "kind", None) == "guest"
        return FakeReferenceRepository(repository(principal), public_only=guest)

    return scoped


def fake_overlap(
    engine: Callable[[Any, Any], Awaitable[Sequence[Any]]],
) -> Callable[[Any, Any], Awaitable[Sequence[Any]]]:
    titles = {d.doc_id: d.title for d in FAKE_PROJECTS}

    async def overlap(req: Any, principal: Any) -> Sequence[Any]:
        if FAIL_MARK in req.search_text():
            raise RuntimeError("fake overlap failure")
        rows = [
            OverlapAlert(
                doc_id=doc_id,
                title=titles[doc_id],
                tier="own",
                similarity=0.9,
                blocking=False,
                judgment=verdict,  # type: ignore[arg-type]
                judged_by="argon" if verdict else None,
                merged_ids=list(merged),
            )
            for doc_id, merged, verdict in _ROWS
        ]
        return [*rows, *await engine(req, principal)]

    return overlap
