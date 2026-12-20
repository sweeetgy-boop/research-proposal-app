"""공유와 의견 저장 포트 (ADR 0103).

공유 목록(`Share`)과 문서별 의견(`ShareComment`)을 둔다. 구현은 파일
(`adapters/shares/file_store.py`, `data/shares/` 700/600)과 메모리(`adapters/fake/shares.py`, 가짜
모드· 시험). 저장값에는 사번 원문이 없다 — 받는 사람·쓴 사람은 소유자 키(가명)로만 적힌다. 권한
판정은 저장소가 하지 않는다(`domain/rules/shares.allows` — 서비스가 묻는다).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.shares import Share, ShareComment


@runtime_checkable
class ShareStorePort(Protocol):
    def shares(self) -> list[Share]:
        """저장된 공유 전부 — 만든 순서. 이 버전이 읽지 못하는 줄은 빠진다(지우지는 않는다)."""
        ...

    def save_share(self, share: Share) -> None:
        """같은 id 가 있으면 바꾸고, 없으면 끝에 더한다."""
        ...

    def delete_share(self, share_id: str) -> bool:
        """그 공유를 지운다. 없으면 False."""
        ...

    def comments(self, doc_id: str) -> list[ShareComment]:
        """그 문서의 의견 — 쓴 순서. 꼴이 아닌 doc_id 는 빈 목록."""
        ...

    def save_comment(self, comment: ShareComment) -> None:
        """같은 id 가 있으면 바꾸고, 없으면 끝에 더한다."""
        ...

    def delete_comment(self, doc_id: str, comment_id: str) -> bool:
        """그 의견을 지운다. 없으면 False."""
        ...

    def drop_doc(self, doc_id: str) -> None:
        """없어진 문서의 공유와 의견을 모두 지운다."""
        ...
