"""기한 관리 (ADR 0096) — 착수일·완료예정일로 규정 기한을 계산하고 알림 포트로 알린다.
스위치는 `config/deadlines.yaml enabled`. AI 호출·검색·네트워크 없음.

보낸 기록(같은 날 같은 기한을 두 번 알리지 않기 위한 표)은 `<데이터 폴더>/deadlines/` 에 둔다 —
가짜 모드는 메모리 구현.
"""

from __future__ import annotations


def build(parts):
    from rra.application.usecases.deadlines import Deadlines
    from rra.domain.models.research_deadline import DeadlineSettings

    cfg = parts.feature_config("deadlines", DeadlineSettings)
    if not cfg.enabled:
        return None
    if parts.fake:
        from rra.adapters.fake.deadlines import MemoryDeadlineNoticeLog

        log = MemoryDeadlineNoticeLog()
    else:
        from rra.adapters.deadlines import FileDeadlineNoticeLog

        log = FileDeadlineNoticeLog(parts.data_dir("deadlines"))
    return Deadlines(parts.projects, parts.notifier, log, cfg)
