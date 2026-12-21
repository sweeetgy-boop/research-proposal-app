"""연구과제 홍보문이 다른 기능에서 읽는 것 (ADR 0106 덧붙임 — 특허 출원 전 주의).

기능끼리 서로 import 하지 않는다 — REST 확장은 요청 때 `ctx.services.get("patents")`·
`ctx.services.get("outcomes")` 를 이 Protocol 로 확인해 넘긴다. 그 서비스가 없거나(기능 꺼짐) 이
메서드가 없으면 그 조건은 거짓으로 본다(주의 없음).

- `PatentFilingPort.patent_filing(owner, project_id) -> (특허 문서가 있음, 출원 완료 표시가 있음)` —
  특허 문서 기능(선행기술 조사서·직무발명 신고서 초안·특허 명세서 초안, 출원 완료 표시)이 구현한다.
- `OutcomePatentPort.chose_patent(owner, project_id) -> bool` — 예상 성과 기능이 구현한다(그 과제의
  예상 성과 문서에서 특허 갈래 후보를 하나라도 골라 두었는가).

둘 다 동기 함수이고 예외를 내지 않는다(못 읽으면 거짓). 부르는 쪽(`usecases/promo`)도 예외를 한 번
더
막는다.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class PatentFilingPort(Protocol):
    def patent_filing(self, owner: str, project_id: str) -> tuple[bool, bool]: ...


@runtime_checkable
class OutcomePatentPort(Protocol):
    def chose_patent(self, owner: str, project_id: str) -> bool: ...
