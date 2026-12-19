"""저장된 제안서(run)의 제목 읽기 — RunManager 와 과제 폴더(ProjectManager)가 함께 쓴다.

저장소만 본다(생성 유스케이스·모델이 필요 없다) — `rra projects migrate` 처럼 생성 부품 없이 제목만
읽어야 하는 곳에서도 같은 규칙으로 읽는다.
"""

from __future__ import annotations

from typing import Any

from rra.application.ports import RunStorePort
from rra.domain.rules.run_title import draft_title


def stored_run_title(store: RunStorePort, state: Any) -> str:
    """화면 머리·목록의 연구과제명 — 현재 버전의 1-가 문장, 없으면 저장된 섹션, 그것도 없으면
    가제(title_hint). 읽기 실패는 빈 문자열 (화면이 "제목 미정")."""
    try:
        version = (
            store.load_version(state.user, state.run_id, state.draft_version)
            if state.draft_version >= 1
            else None
        )
        sections = (
            list(version.sections)
            if version is not None
            else list(store.load_sections(state.user, state.run_id).values())
        )
        request = store.load_request(state.user, state.run_id)
    except Exception:  # noqa: BLE001 — 제목 표시는 조회를 막지 않는다
        return ""
    return draft_title(sections, request)


class StoredRuns:
    """저장소만으로 제안서 목록·제목을 읽는다 (ProjectManager 의 `runs` 자리 — CLI 이주용)."""

    def __init__(self, store: RunStorePort):
        self.store = store

    def list_runs(self, user: str, limit: int = 50) -> list[Any]:
        return list(self.store.list_runs(user, limit))

    def run_title(self, state: Any) -> str:
        return stored_run_title(self.store, state)
