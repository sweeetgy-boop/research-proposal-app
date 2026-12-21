"""[특허 출원 완료] 표시 저장 포트 (ADR 0104 덧붙임 — E1).

과제마다 표시 한 건(`FilingMark` — 켠 날짜·과제 만든 시각). 켜져 있을 때만 있고 끄면 지운다.
구현은 파일(`adapters/patents/filing_store.py`, `data/patents/filing/` 700/600)과
메모리(`adapters/fake/patents` — 가짜 모드·시험). 키는 소유자 키(가명) + 과제 id — 둘 다 꼴이
맞을 때만 경로 조각이 된다. 권한 판정은 저장소가 하지 않는다(진입점이 `own_project` 로 먼저 본다).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.patent_filing import FILING_UNREADABLE, FilingMark


class FilingStoreUnreadable(RuntimeError):
    """표시 파일을 읽거나 쓸 수 없다(깨진 파일·디스크 오류). 깨진 파일은 저장소가 옆에
    `*.corrupt-<시각>` 으로 옮겨 두고, 관리자가 치울 때까지 그 과제의 표시 읽기·쓰기는 이 예외로
    닫힌다(빈 값으로 읽고 덮어써 기록이 조용히 바뀌는 일이 없게). 메시지에 내용·경로를 넣지
    않는다."""

    def __init__(self, message: str = FILING_UNREADABLE) -> None:
        super().__init__(message)


@runtime_checkable
class PatentFilingStorePort(Protocol):
    def get(self, owner: str, project_id: str) -> FilingMark | None:
        """그 과제의 표시 — 없으면 None. 꼴이 아닌 키는 None. 깨진 파일은 FilingStoreUnreadable."""
        ...

    def put(self, owner: str, mark: FilingMark) -> None:
        """표시를 둔다(같은 과제의 것은 바꾼다). 꼴이 아닌 키는 ValueError, 닫힌 파일은
        FilingStoreUnreadable."""
        ...

    def delete(self, owner: str, project_id: str) -> bool:
        """표시를 지운다. 없으면 False. 닫힌 파일은 FilingStoreUnreadable."""
        ...
