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

ADR 0107(원문공개 확인 채우기): 근거 기록 `DisclosureEvidencePort`(파일
`data/promo/disclosure_evidence.json` — `adapters/promo/evidence_store.py`)와 알리오 공시 목록
`AlioItemsPort`(`adapters/promo/alio_items.py`)를 더했다. 켬 목록 파일의 꼴은 그대로다.

ADR 0112(처음 상태로 되돌리기): 되돌린 기록 `DisclosureResetPort`(파일
`data/promo/disclosure_reset.json` — `adapters/promo/reset_store.py`)를 더했다. 켬 목록·근거 기록
파일의 꼴은 그대로다(되돌리기는 두 파일에서 항목을 지울 뿐이다).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, runtime_checkable

from rra.domain.models import Document
from rra.domain.models.promo_disclosure import AlioItem, DisclosureEvidence


class DisclosureStoreBroken(RuntimeError):
    """저장 파일이 깨져 옆으로 옮겼다 — 이번 쓰기는 하지 않았다."""


@runtime_checkable
class DisclosureOkPort(Protocol):
    broken: bool

    def load(self) -> dict[str, str]: ...

    def check(self) -> None:
        """쓰기 전에 읽어 본다 — 깨졌으면 옮기고 `DisclosureStoreBroken`. 쓰는 흐름은 목록을 읽기
        (`load` — 깨진 파일을 조용히 옮긴다) 전에 이것부터 부른다."""
        ...

    def set(self, doc_id: str, on: bool, day: str) -> dict[str, str]: ...

    def set_many(self, changes: Mapping[str, bool], day: str) -> dict[str, str]:
        """여러 건을 한 번에(한 번의 쓰기) — `{doc_id: 켬?}`. 깨진 파일이면 `set` 과 같다."""
        ...


@runtime_checkable
class DisclosureEvidencePort(Protocol):
    """공개 확인의 근거 기록(ADR 0107) — 요약문 doc_id → `DisclosureEvidence`. 켬/끔 자체는
    `DisclosureOkPort` 가 정한다(그 파일의 꼴은 바꾸지 않는다). 여기에는 누가(알리오 자료·관리자)
    무엇을 근거로 켜거나 잠갔는지만 남는다 — 알리오 항목의 제목은 없다(번호·연도만).

    - `load()`: 저장 파일이 깨졌으면 옆으로 옮기고 빈 기록(`broken` 이 참이 된다) — 잠금이 풀려도
      그 요약문은 '알 수 없음'으로 돌아가 기본 제외 그대로다.
    - `check()`: 쓰기 전에 읽어 본다 — 깨졌으면 옮기고 `DisclosureStoreBroken`.
    - `put(changes)`: `{doc_id: 기록 | None(지움)}` 을 한 번에. 깨졌으면 옮기고 거절.
    """

    broken: bool

    def load(self) -> dict[str, DisclosureEvidence]: ...

    def check(self) -> None: ...

    def put(
        self, changes: Mapping[str, DisclosureEvidence | None]
    ) -> dict[str, DisclosureEvidence]: ...


@runtime_checkable
class DisclosureResetPort(Protocol):
    """처음 상태로 되돌린 기록(ADR 0112) — 요약문 doc_id → 되돌린 날짜(YYYY-MM-DD)뿐이다(제목·사람·
    본문 없음). 켬/끔·잠금은 이 기록이 정하지 않는다 — 채우기가 '되돌린 적 있는 요약문은 고른 것만
    채운다'를 지키는 데만 쓴다(`domain/rules/promo_disclosure.reset_since`).

    - `load()`: 저장 파일이 깨졌으면 옆으로 옮기고 빈 기록(`broken` 이 참이 된다).
    - `broken`: 되돌린 기록을 읽지 못하는 상태 — 깨진 파일을 옮긴 뒤 새로 써지기 전까지 참(재시작
      뒤에도). 그동안 채우기는 처음 상태인 요약문을 모두 골라야 채운다(어느 것을 되돌렸는지
      모른다 — 닫힌 쪽으로 실패). `put` 으로 새로 써지면 거짓.
    - `check()`: 쓰기 전에 읽어 본다 — 깨졌으면 옮기고 `DisclosureStoreBroken`.
    - `put(changes)`: `{doc_id: 날짜 | None(지움)}` 을 한 번에. 깨졌으면 옮기고 거절.
    """

    broken: bool

    def load(self) -> dict[str, str]: ...

    def check(self) -> None: ...

    def put(self, changes: Mapping[str, str | None]) -> dict[str, str]: ...


@runtime_checkable
class AlioItemsPort(Protocol):
    """맞출 상대 가운데 공시 목록(카탈로그 CSV) 쪽 — 앱에 이미 들어온 파일만 읽는다(새로 받지
    않는다). 알리오 요약 inbox 로 적재된 문서는 저장소에서 읽는다(`SourceDocumentsPort`).
    읽지 못했으면 빈 목록 + `failed` 참(예외 없음)."""

    failed: bool

    async def items(self) -> list[AlioItem]: ...


@runtime_checkable
class SourceDocumentsPort(Protocol):
    async def documents_of(self, source: str, *, limit: int | None = None) -> list[Document]: ...
