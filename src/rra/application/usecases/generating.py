"""지금 생성 중인 것이 있는가 (ADR 0144) — 뒤에서 도는 큰 읽기 일이 비켜 주려고 묻는다.

`RunManager.list_all_runs` 와 달리 읽기만 한다(끊긴 실행을 정리해 저장하지 않는다) — 다른 스레드에서
불러도 방금 끝난 실행의 상태를 덮지 않는다."""

from __future__ import annotations

from collections.abc import Callable

from rra.application.ports.run_store import RunNotFound, RunStorePort
from rra.domain.models.run import ACTIVE
from rra.domain.rules.figure_job import ACTIVE_JOB

RECENT = 200


class SomethingGenerating:
    def __init__(self, store: RunStorePort, *, reports: Callable[[], int]) -> None:
        self.store, self.reports = store, reports  # reports: 뒤에서 쓰는 연구보고서의 수

    def __call__(self) -> bool:
        for user in self.store.list_users():
            for state in self.store.list_runs(user, RECENT):
                if state.status in ACTIVE and self._alive(user, state.run_id):
                    return True
                if self._drawing(user, state.run_id):
                    return True
        return self.reports() > 0

    def _alive(self, user: str, run_id: str) -> bool:
        try:
            return self.store.is_alive(user, run_id)
        except (RunNotFound, FileNotFoundError):  # 목록을 읽은 뒤 지워졌다
            return False

    def _drawing(self, user: str, run_id: str) -> bool:
        try:
            job = self.store.load_figure_job(user, run_id)
            return (
                job is not None
                and job.status in ACTIVE_JOB
                and self.store.figures_alive(user, run_id)
            )
        except (RunNotFound, OSError, ValueError):  # 지워졌거나 기록이 깨졌다
            return False
