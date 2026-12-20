"""사용 실적 집계가 읽는 곳 (ADR 0101) — 새로 쌓는 기록 없이 이미 있는 저장소만 읽는다.

제안서·작업 문서·과제는 기존 `RunStorePort`, ② 선택 기록은 기존 `FeedbackReaderPort`
(`choice_rows`)를 그대로 쓴다. 여기에는 그 둘로 안 되는 것만 둔다:

- `TrialAccountsPort` — "이 소유자 키가 시험 계정(배포 확인용 임시 사번)인가"만 답한다. 사번·HMAC
  원문은 이 포트를 지나가지 않는다.
- `FeedbackCountPort` — 오류·건의 기능(`ctx.services["feedback"]`)이 주는 기간별 종류별 건수.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol, runtime_checkable


@runtime_checkable
class TrialAccountsPort(Protocol):
    def is_test_owner(self, owner: str) -> bool:
        """그 소유자 키(`staff-…`)가 시험 계정으로 표시된 사번의 것이면 True."""
        ...


@runtime_checkable
class FeedbackCountPort(Protocol):
    async def count(self, since: date | None = None, until: date | None = None) -> dict[str, int]:
        """기간(한국 날짜, 양끝 포함) 안의 `{"bug": n, "idea": n}`."""
        ...


@runtime_checkable
class TrialMarkPort(Protocol):
    def mark_test_owner(self, owner: str) -> bool:
        """그 소유자 키(`staff-…`)를 '지운 시험 계정' 목록에 더한다. 새로 더했으면 True, 이미
        시험 계정(지금 등록된 것이든 목록에 있는 것이든)이면 False. 사번·다이제스트는 받지
        않는다."""
        ...
