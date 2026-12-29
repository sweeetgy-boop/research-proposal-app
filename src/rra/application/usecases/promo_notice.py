"""홍보문의 특허 안내(출원 전 주의·출원 완료) — 다른 기능의 지금 상태로 정한다 (ADR 0106 덧붙임).

홍보문 화면과 공유 문서 화면(ADR 0127)이 함께 쓴다. 다른 기능은 `ports/promo_inputs` 의 포트로만
읽는다 — 홍보문 기능이 꺼져 있어도 공유 문서 화면에는 주의가 보인다.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from rra.application.ports.promo_inputs import OutcomePatentPort, PatentFilingPort
from rra.domain.rules import promo as rules
from rra.domain.rules import promo_stages as stages

logger = logging.getLogger("rra.application.usecases.promo")


@dataclass(frozen=True)
class CautionSources:
    """특허 출원 전 주의를 정하는 다른 기능의 상태 — 없으면 그 조건은 거짓."""

    patents: PatentFilingPort | None = None
    outcomes: OutcomePatentPort | None = None

    def facts(self, owner: str, project_id: str | None) -> tuple[bool, bool, bool]:
        """(특허 문서 있음, 출원 완료 표시, 예상 성과에서 특허를 고름). 서비스가 없으면(기능 꺼짐)
        거짓. 서비스가 예외를 내면 **주의 쪽**(특허 문서 있음·출원 완료 아님·특허 고름) — E1 의
        `UNREADABLE_STATE` 와 같은 방향(못 읽었다고 공개 위험을 놓치지 않게)."""
        if not project_id:
            return False, False, False
        has_docs = filed = chose = False
        if self.patents is not None:
            try:
                has_docs, filed = (bool(x) for x in self.patents.patent_filing(owner, project_id))
            except Exception:  # noqa: BLE001 — 계약은 예외 없음, 그래도 홍보문은 막지 않는다
                logger.warning("promo.patent_filing_failed")
                has_docs, filed = True, False
        if self.outcomes is not None:
            try:
                chose = bool(self.outcomes.chose_patent(owner, project_id))
            except Exception:  # noqa: BLE001
                logger.warning("promo.chose_patent_failed")
                chose = True
        return has_docs, filed, chose

    def notice(self, stage: str, owner: str, project_id: str | None) -> stages.PatentNotice:
        """none / caution(출원 전 주의 + 세부 제외 — 시작·중간) / filed_notice(안내 한 줄 —
        모든 단계)."""
        has_docs, filed, chose = self.facts(owner, project_id)
        return stages.patent_notice(stage, has_docs, filed, chose)

    def caution(self, stage: str, owner: str, project_id: str | None) -> bool:
        return self.notice(stage, owner, project_id) == "caution"


NO_CAUTION = CautionSources()


def caution_sources(services: Mapping[str, Any]) -> CautionSources:
    """다른 기능의 서비스 표에서 — 없거나 메서드가 없으면 None(그 조건은 거짓)."""
    patents, outcomes = services.get("patents"), services.get("outcomes")
    return CautionSources(
        patents=patents if isinstance(patents, PatentFilingPort) else None,
        outcomes=outcomes if isinstance(outcomes, OutcomePatentPort) else None,
    )


def notice_now(doc: Any, caution: CautionSources = NO_CAUTION) -> stages.PatentNotice:
    """화면의 특허 안내 — 지금 상태로 다시 본다(none / caution / filed_notice)."""
    content = rules.read_content(doc.content)
    meta = rules.stage_meta(doc.meta)
    project_id = meta.project_id or getattr(doc, "project_id", None)
    # 공시 요약문 근거는 늘 종료 단계라 caution 이 나오지 않는다(출원 완료면 안내 한 줄)
    return caution.notice(content.stage, doc.user, project_id)


class PromoShareNotice:
    """`ShareNoticePort` 구현 — 공유 문서 화면 머리의 특허 안내 한 줄."""

    def lines(self, doc: Any, services: Mapping[str, Any]) -> tuple[str, ...]:
        line = stages.notice_line(notice_now(doc, caution_sources(services)))
        return (line,) if line else ()
