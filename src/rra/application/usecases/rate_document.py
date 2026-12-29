"""문서 한 줄 평가의 작업 순서 (ADR 0131).

- `ask`: 문서마다 한 번만 물음을 내준다 — 내주는 순간 "물었다"고 적는다(답하지 않고 닫아도, 창
  두 개에서 받아도 다시 묻지 않는다).
- `answer`: 받을 수 있는 답인지 먼저 보고(잘못된 시간은 고쳐 다시 보낼 수 있게) 표시를 닫은 뒤
  합계에 더한다. 건너뛰기·시험 계정의 답은 표시만 닫는다.

저장소를 쓸 수 없으면 묻지 않고, 답은 버린다 — 평가가 문서 일을 막지 않는다. 문서 주인인지는
진입점이 문서를 여는 규칙(`own_doc`·`own_run`)으로 이미 확인했다. 소유자 키는 시험 계정인지 묻는
데만 쓰고 저장소로 넘기지 않는다.
"""

from __future__ import annotations

from rra.application.ports.rating_store import (
    RatingSecretPort,
    RatingStorePort,
    RatingStoreUnavailable,
)
from rra.application.ports.usage_sources import TrialAccountsPort
from rra.domain.models.rating import RatingRow, RatingsSettings
from rra.domain.rules import ratings as rules


class RateDocument:
    def __init__(
        self,
        store: RatingStorePort,
        settings: RatingsSettings,
        *,
        keys: RatingSecretPort,
        trial: TrialAccountsPort | None = None,
    ) -> None:
        self.store, self.settings = store, settings
        self._keys, self._trial = keys, trial

    def _mark(self, source: str, doc_id: str) -> str:
        return rules.mark_of(self._keys.secret(), source, doc_id)

    def ask(self, source: str, doc_id: str, kind: str, *, is_admin: bool) -> bool:
        """지금 물어도 되면 True — 그 문서에는 이번 한 번뿐이다."""
        if not rules.may_ask(self.settings, kind, is_admin=is_admin):
            return False
        try:
            return self.store.claim(self._mark(source, doc_id))
        except RatingStoreUnavailable:
            return False

    def answer(
        self,
        source: str,
        doc_id: str,
        kind: str,
        *,
        owner: str,
        is_admin: bool,
        choice: str | None,
        hours: float | None,
    ) -> None:
        """답 또는 건너뛰기(choice 없음). 받지 않는 답은 RatingRejected(표시는 그대로)."""
        found = rules.check_answer(self.settings, choice, hours)
        if not rules.may_ask(self.settings, kind, is_admin=is_admin):
            return
        try:
            first = self.store.close(self._mark(source, doc_id))
            if not first or found is None:
                return
            if self._trial is not None and self._trial.is_test_owner(owner):
                return
            self.store.add(kind, found, batch=self.settings.min_shown)
        except RatingStoreUnavailable:
            return

    def summary(self) -> list[RatingRow]:
        """관리자 화면의 종류별 합계. 저장소를 읽을 수 없으면 RatingStoreUnavailable."""
        return rules.summarize(self.settings, self.store.totals())
