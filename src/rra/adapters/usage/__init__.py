"""사용 실적 집계의 바깥 연결 (ADR 0101) — 시험 계정 판별만.

제안서·작업 문서는 run 저장소(RunStorePort), 선택 기록은 기존 `adapters.logging.feedback_reader`
를 그대로 쓴다(새 기록 파일 없음). 여기 있는 것은 로그인 저장소의 공개 메서드
`is_test_owner(소유자 키)` 를 `TrialAccountsPort` 로 감싼 것뿐이다 — 사번·HMAC 을 읽지 않는다.
"""

from __future__ import annotations

from typing import Any


class AuthTrialAccounts:
    """로그인 저장소(FileAuthStore)에 "이 소유자 키가 시험 계정인가"만 묻는다. 그 메서드가 없는
    저장소면 아무도 시험 계정이 아니다."""

    def __init__(self, store: Any):
        self.store = store

    def __repr__(self) -> str:
        return "AuthTrialAccounts()"

    def is_test_owner(self, owner: str) -> bool:
        ask = getattr(self.store, "is_test_owner", None)
        if ask is None:
            return False
        try:
            return bool(ask(owner))
        except (OSError, ValueError):
            return False  # 로그인 저장소를 읽지 못하면 시험 계정으로 보지 않는다(세기는 한다)


__all__ = ["AuthTrialAccounts"]
