"""사용 실적(ADR 0101)의 운영 도구 조립 — 기능 모듈이 아니다(`_` 로 시작 — `build_extensions` 가
세지 않는다). `rra auth staff mark-test-owner` 가 쓴다."""

from __future__ import annotations

from pathlib import Path

from rra.settings import Settings


def build_mark_test_owner(settings: Settings, *, store=None, accounts=None):
    """MarkTestOwner — run 저장소에서 제안서의 소유자를 찾아 로그인 저장소의 '지운 시험 계정'
    목록에 더한다. store·accounts 를 주면 그대로(시험용)."""
    from rra.adapters.runs import FileRunStore
    from rra.application.usecases.usage_stats import MarkTestOwner
    from rra.composition import build_auth_store

    return MarkTestOwner(
        store or FileRunStore(Path(settings.runs_dir)),
        accounts or build_auth_store(settings),
    )
