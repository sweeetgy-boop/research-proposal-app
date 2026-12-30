"""연구보고서에 올린 자료의 보관함 포트 (ADR 0137).

문서(`WorkDoc`)에는 올린 파일의 목록만 두고, 원본·읽은 조각·그림·쓰기 작업 기록은 그 문서의 폴더에
따로 둔다. 문서를 지우면 함께 지워지고 백업에도 함께 든다. 소유자 확인은 부르는 쪽이 한다.

- 동기 함수다. 큰 파일을 다루는 곳은 부르는 쪽이 `to_thread` 로 돌린다.
- 작업은 문서마다 하나 — `claim` 이 None 이면 다른 프로세스를 포함해 누군가 쓰고 있다.
  잡은 쪽이 죽으면 저절로 풀린다(`alive` 가 False).
- 디스크 오류는 `SourceStoreError` 하나로 올린다. 메시지에 이름·경로를 넣지 않는다.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.application.ports.run_store import RunClaim
from rra.domain.models.final_report_work import ReportJob
from rra.domain.models.source_doc import SourceDoc


class SourceStoreError(Exception):
    """보관함을 읽거나 쓰지 못함."""


@runtime_checkable
class SourceStorePort(Protocol):
    def put_source(
        self, user: str, doc_id: str, source: str, name: str, data: bytes, doc: SourceDoc
    ) -> None:
        """원본과 읽은 조각 — 둘 다 다 쓴 뒤에야 그 번호로 보인다. name 은 확장자를 보는 데만 쓴다.
        번호는 부르는 쪽이 올리기마다 새로 뽑는다. 같은 번호가 있으면 목록에 오르지 못한 채 남은
        것이므로 통째로 바꾼다."""
        ...

    def drop_source(self, user: str, doc_id: str, source: str) -> None:
        """없으면 아무 일도 없다. 그림은 `drop_image` 로 따로 지운다(다른 곳이 쓸 수 있다)."""
        ...

    def source(self, user: str, doc_id: str, source: str) -> SourceDoc | None: ...

    def original(self, user: str, doc_id: str, source: str) -> bytes | None: ...

    def put_image(self, user: str, doc_id: str, sha: str, data: bytes) -> bool:
        """새로 넣었으면 True, 이미 있던 그림이면 False."""
        ...

    def drop_image(self, user: str, doc_id: str, sha: str) -> None: ...

    def image(self, user: str, doc_id: str, sha: str) -> bytes | None: ...

    def job(self, user: str, doc_id: str) -> ReportJob | None: ...

    def save_job(self, user: str, doc_id: str, job: ReportJob) -> None: ...

    def claim(self, user: str, doc_id: str) -> RunClaim | None: ...

    def alive(self, user: str, doc_id: str) -> bool: ...
