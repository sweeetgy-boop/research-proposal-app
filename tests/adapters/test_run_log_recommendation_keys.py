"""run 기록(manifest)의 추천 칸 허용목록 — RecommendationResult.transfer() 가 내는 칸은 모두 지나야
한다. 새 과제안(novel) 갈래를 고른 생성이 허용목록에 없는 칸 때문에 500 이었다(2026-12-15)."""

from __future__ import annotations

import pytest

from rra.adapters.logging.file_run_log import RECOMMENDATION_KEYS, check_manifest
from rra.domain.models.recommendation import RecommendationResult


@pytest.mark.parametrize(
    "result",
    [
        RecommendationResult(),
        RecommendationResult(mode="novel"),
        RecommendationResult(mode="differentiate", novelty_reverted=True),
    ],
    ids=["differentiate", "novel", "reverted"],
)
def test_every_transfer_key_is_allowed_in_the_manifest(result):
    out = result.transfer()
    assert set(out) <= RECOMMENDATION_KEYS
    check_manifest({"recommendations": out})  # 예외 없이 지난다
