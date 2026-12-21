"""원문공개 여부를 알 수 없는 공시 요약문의 "공개 확인" 목록 (ADR 0106 덧붙임, 2026-12-21 소유자
결정).

원문공개 칸이 없는 공시 요약문은 종료 단계 목록에서 기본으로 빠진다. 관리자가 관리자 화면에서 건별로
"공개 확인"을 켜면 그 요약문은 목록에 나온다(끄면 다시 빠진다). 확인은 '알 수 없음'만 풀어 준다 —
비공개 표시·internal·미완료는 여전히 빠진다(`domain/rules/promo.ineligible`).

- `DisclosureOkPort.load() -> {요약문 doc_id: 켠 날짜(YYYY-MM-DD)}` — 저장 파일이 깨졌으면 그 파일을
  옆으로 옮기고 빈 목록(기본 제외가 그대로 산다). `broken` 이 참이 된다.
- `DisclosureOkPort.set(doc_id, on, day) -> 지금 목록` — 저장 파일이 깨져 있으면 옮기고
  `DisclosureStoreBroken`(그 쓰기는 거절 — 관리자가 다시 누른다).
- `SourceDocumentsPort.documents_of(source, limit=)` — 관리자 목록용(저장소 전체에서 그 자료원의
문서).
  저장소가 이 메서드를 갖지 않으면 목록은 비어 있다.
구현은 `adapters/promo/disclosure_store.py`(파일 `data/promo/disclosure_ok.json`, 700/600, 원자적
쓰기),
가짜 모드는 `adapters/fake/promo.MemoryDisclosureOk`.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models import Document


class DisclosureStoreBroken(RuntimeError):
    """저장 파일이 깨져 옆으로 옮겼다 — 이번 쓰기는 하지 않았다."""


@runtime_checkable
class DisclosureOkPort(Protocol):
    broken: bool

    def load(self) -> dict[str, str]: ...

    def set(self, doc_id: str, on: bool, day: str) -> dict[str, str]: ...


@runtime_checkable
class SourceDocumentsPort(Protocol):
    async def documents_of(self, source: str, *, limit: int | None = None) -> list[Document]: ...
