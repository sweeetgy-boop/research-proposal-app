"""사용 실적 (ADR 0101) — 관리자 화면 "사용 실적" 탭이 쓰는 집계.

스위치는 `config/usage.yaml enabled`. 새로 쌓는 사용 기록은 없다 — run 저장소(제안서·작업 문서·
과제), 기존 ② 선택 기록(`data/feedback/similar_choices.jsonl`, 읽기만), 오류·건의 기능의
건수에서 센다.
시험 계정 판별은 로그인 저장소의 `is_test_owner` 만 쓴다. 가짜 모드는 선택 기록 파일을 읽지 않고
(그 칸은 빈칸) 시험 계정도 없다. AI 호출 없음.
"""

from __future__ import annotations

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져도 산다 — 그때는 작업 문서 칸만 빈칸


def build(parts):
    from rra.application.usecases.usage_stats import UsageStats
    from rra.domain.models.usage_stats import UsageSettings

    cfg = parts.feature_config("usage", UsageSettings)
    if not cfg.enabled:
        return None
    choices = trial = None
    if not parts.fake:
        from rra.adapters.logging.feedback_reader import JsonlFeedbackReader
        from rra.adapters.usage import AuthTrialAccounts
        from rra.composition import build_auth_store

        choices = JsonlFeedbackReader(
            parts.data_dir("similar_choices"), parts.data_dir("recommend_metrics")
        )
        trial = AuthTrialAccounts(build_auth_store(parts.settings))
    return UsageStats(
        parts.store,
        settings=cfg,
        choices=choices,
        trial=trial,
        work_docs=parts.projects is not None,
    )
