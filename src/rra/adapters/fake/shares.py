"""공유와 의견 저장의 메모리 구현 (ADR 0103) — 가짜 모드(RRA_FAKE_LLM=1)·시험용. 파일 없음.

파일 구현(`adapters/shares/file_store.py`)과 같은 포트 적합성 시험을 지난다.
`adapters/fake/__init__` 에서 내보내지 않는다(조립 확장이 이 모듈을 직접 import 한다).
"""

from __future__ import annotations

from collections.abc import Callable

from rra.domain.models.shares import Share, ShareComment
from rra.domain.rules.project_ids import is_doc_id


class MemoryShareStore:
    """ShareStorePort."""

    def __init__(self, *, is_id: Callable[[object], bool] = is_doc_id) -> None:
        self._is_id = is_id
        self._shares: list[Share] = []
        self._comments: dict[str, list[ShareComment]] = {}

    def shares(self) -> list[Share]:
        return list(self._shares)

    def save_share(self, share: Share) -> None:
        for index, row in enumerate(self._shares):
            if row.id == share.id:
                self._shares[index] = share
                return
        self._shares.append(share)

    def delete_share(self, share_id: str) -> bool:
        kept = [s for s in self._shares if s.id != share_id]
        found = len(kept) != len(self._shares)
        self._shares = kept
        return found

    def comments(self, doc_id: str) -> list[ShareComment]:
        return list(self._comments.get(doc_id, [])) if self._is_id(doc_id) else []

    def save_comment(self, comment: ShareComment) -> None:
        if not self._is_id(comment.doc_id):
            raise ValueError("문서 번호의 꼴이 맞지 않습니다.")
        rows = self._comments.setdefault(comment.doc_id, [])
        for index, row in enumerate(rows):
            if row.id == comment.id:
                rows[index] = comment
                return
        rows.append(comment)

    def delete_comment(self, doc_id: str, comment_id: str) -> bool:
        rows = self._comments.get(doc_id, [])
        kept = [c for c in rows if c.id != comment_id]
        found = len(kept) != len(rows)
        if found:
            self._comments[doc_id] = kept
        return found

    def comment_doc_ids(self) -> list[str]:
        return sorted(k for k, rows in self._comments.items() if rows)

    def drop_doc(self, doc_id: str) -> None:
        self._shares = [s for s in self._shares if s.doc_id != doc_id]
        self._comments.pop(doc_id, None)
