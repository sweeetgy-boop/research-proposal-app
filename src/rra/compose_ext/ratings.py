"""문서 한 줄 평가 (ADR 0131) — 스위치는 `config/ratings.yaml enabled`. AI·검색·알림 없음.

저장은 `data/ratings/`(가짜 모드는 메모리), 지문 비밀은 `data/ratings_key/`(백업에 넣지 않는다).
시험 계정 판별은 사용 실적과 같은 `TrialAccountsPort`(로그인 저장소의 `is_test_owner`) — 시험 계정의
답은 합계에 넣지 않는다.
"""

from __future__ import annotations

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져도 제안서에는 묻는다


def build(parts):
    from rra.adapters.ratings import (
        FileRatingKey,
        FileRatingStore,
        MemoryRatingKey,
        MemoryRatingStore,
    )
    from rra.application.usecases.rate_document import RateDocument
    from rra.domain.models.rating import RatingsSettings

    cfg = parts.feature_config("ratings", RatingsSettings)
    if not cfg.enabled:
        return None
    if parts.fake:
        return RateDocument(MemoryRatingStore(), cfg, keys=MemoryRatingKey())
    from rra.adapters.usage import AuthTrialAccounts
    from rra.composition import build_auth_store

    return RateDocument(
        FileRatingStore(parts.data_dir("ratings")),
        cfg,
        keys=FileRatingKey(parts.data_dir("ratings_key")),
        trial=AuthTrialAccounts(build_auth_store(parts.settings)),
    )
