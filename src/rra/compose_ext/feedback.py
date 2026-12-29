"""오류·건의 (ADR 0098) — 모든 화면의 [오류·건의] 단추가 보내는 접수를 받는 창구.

스위치는 `config/feedback.yaml enabled`. 저장은 `data/feedback/reports/`(가짜 모드는 메모리), 관리자
알림은 `parts.notifier`(알림 포트 — 메일 1분 1통·실패 기록·한 번 다시 보내기는 그쪽이 한다).
AI 를 부르지 않는다. 다른 기능(사용 실적)은 `ctx.services["feedback"].count(since, until)` 로
건수를 읽는다.
"""

from __future__ import annotations

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져 있어도 오류·건의는 산다

REPORTS_DIR = "reports"  # data/feedback/ 아래 — 같은 폴더의 다른 기록(*.jsonl)과 섞이지 않게


def build(parts):
    from rra.application.services.feedback_desk import FeedbackDesk
    from rra.domain.rules.feedback import FeedbackSettings

    cfg = parts.feature_config("feedback", FeedbackSettings)
    if not cfg.enabled:
        return None
    if parts.fake:
        from rra.adapters.fake.feedback import MemoryFeedbackStore

        store = MemoryFeedbackStore()
    else:
        from rra.adapters.feedback import FileFeedbackStore

        store = FileFeedbackStore(parts.data_dir("feedback") / REPORTS_DIR)
    version = parts.version.get("short", "") if isinstance(parts.version, dict) else ""
    return FeedbackDesk(
        store,
        parts.notifier,
        cfg,
        version=str(version or ""),
        clock=parts.clock,
        new_token=parts.new_token,
    )
