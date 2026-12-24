"""예상 연구비(안) — 유사과제 연구비 참고 (ADR 0118).

    ref = ReferenceFinder(desk=desk, overlap=overlap_engine(parts), repository=parts.repository, …)
    found = await ref.find(owner, doc)      # 요청했을 때만 — 유사과제 엔진이 AI 판정을 부를 수 있다

- 유사과제 = 그 제안서의 ② 표: 기존 엔진(연구계획서 선행연구 표와 같은 조립) + 제안자 선택
  (`similar_rows`). 판정 기준·검색 방식은 그대로 쓰기만 한다. 제안자가 [유사함]으로 골랐는데 이번
  표에 없는 과제(고친 검색어로 찾은 것 등)는 문서를 따로 읽어 넣는다.
- 자료 범위는 요청한 사람이 아니라 **문서 주인 기준**(`owner_principal`) — 공용 계정 문서에는
  internal 자료가 들어가지 않는다. 엔진 결과의 번호도 그 범위의 저장소에서 다시 읽힌 것만 쓴다.
- 결과는 문서 `meta.budget_reference` 에 저장한다 — 사람의 저장이 닿지 않고, 공유받은 사람의
  응답·본문에서 빠지는 자리다(다른 과제의 제목·연구비이므로). 찾는 동안 사용자가 저장했을 수
  있으므로 **지금 버전**에 이 칸만 얹는다. 실패하면 저장하지 않는다 — 앞서 찾은 결과가 남는다.
- 금액 칸·계산·본문 금액·별첨은 건드리지 않는다.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from rra.application.ports.run_store import RunNotFound
from rra.application.services.project_manager import DocConflict
from rra.application.usecases.similar_rows import similar_rows
from rra.domain.models import Document, OverlapAlert
from rra.domain.models.budget_reference import BudgetReference
from rra.domain.models.project import WorkDoc
from rra.domain.models.request import ProposalRequest
from rra.domain.rules import budget_reference as rules
from rra.domain.rules.similar_choice import missing_similar_ids
from rra.domain.rules.trend_report import owner_principal

logger = logging.getLogger("rra.budget.reference")

OverlapSource = Callable[[ProposalRequest, Any], Awaitable[Sequence[OverlapAlert]]]
MAX_DOCS_PER_ROW = 40  # 행 하나에서 읽는 문서 수 (연작으로 묶인 판)
MAX_CHOSEN = 20  # 표에 없지만 제안자가 [유사함]으로 고른 과제
SAVE_TRIES = 3


@dataclass(frozen=True)
class Found:
    """ok=False 면 찾지 못했다(message 에 까닭, 저장 없음)."""

    doc: WorkDoc
    ok: bool
    message: str = ""


class ReferenceFinder:
    def __init__(
        self,
        *,
        desk: Any,  # BudgetDesk
        overlap: OverlapSource,
        repository: Callable[[Any], Any],  # 보는 사람 → DocumentRepository
        is_own: Callable[[Document], bool],
        clock: Callable[[], str],
    ):
        self.desk = desk
        self.overlap = overlap
        self.repository = repository
        self.is_own = is_own
        self.clock = clock

    async def find(self, owner: str, doc: WorkDoc) -> Found:
        self.desk.content(doc)  # 산출내역이 아니면 NotAnEstimate
        try:
            req = await self.desk.runs.load_request(owner, self.desk.run_id_of(doc))
        except (RunNotFound, ValueError, OSError):
            return Found(doc, False, rules.NO_REQUEST)
        try:
            ref = await self._search(owner, req)
        except Exception as exc:  # noqa: BLE001 — 검색 실패가 편집기를 막지 않는다
            logger.warning("budget.reference_failed error=%s", type(exc).__name__)
            return Found(doc, False, rules.FAILED)
        return self._save(owner, doc.id, ref)

    async def _search(self, owner: str, req: ProposalRequest) -> BudgetReference:
        scope = owner_principal(owner)
        alerts = list(await self.overlap(req, scope))
        choices = req.choice_map()
        similar = {a.doc_id for a in similar_rows(alerts, choices)}
        picked = rules.pick_rows(alerts, similar, choices, req.choice_sources())
        missing = missing_similar_ids(alerts, choices)
        chosen = missing[:MAX_CHOSEN]
        picked += [rules.PickedRow((doc_id,), True) for doc_id in chosen]
        repo = self.repository(scope)
        rows: list[rules.SourceRow] = []
        for row in picked:
            docs = [await repo.get_document(i) for i in row.doc_ids[:MAX_DOCS_PER_ROW]]
            read = tuple(d for d in docs if d is not None)
            unread = max(0, len(row.doc_ids) - MAX_DOCS_PER_ROW)
            rows.append(rules.SourceRow(read, row.similar, unread))
        limits = self.desk.settings.reference
        return rules.build_reference(
            rows,
            is_own=self.is_own,
            min_krw=limits.min_krw,
            max_krw=limits.max_krw,
            found_at=self.clock(),
            any_rows=bool(alerts or chosen),
            chosen_unread=len(missing) - len(chosen),
        )

    def _save(self, owner: str, doc_id: str, ref: BudgetReference) -> Found:
        """지금 버전에 참고 칸만 얹는다 — 그 사이 저장된 입력을 되돌리지 않는다."""
        tries = 0
        while True:
            latest = self.desk.projects.get_doc(owner, doc_id)
            meta = {**latest.meta, rules.META_KEY: ref.model_dump(mode="json")}
            try:
                saved = self.desk.projects.save_doc(
                    owner, doc_id, base_version=latest.version, meta=meta
                )
            except DocConflict:
                tries += 1
                if tries >= SAVE_TRIES:
                    raise
                continue
            return Found(saved.doc, True)
