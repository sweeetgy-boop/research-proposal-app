"""앱 제안서(run 의 지금 버전) → 세칙 별지 제2호서식 항목 값 (ADR 0094) — B1·B2·B6 공용 입구.

    values = ProposalValues(runs, forms["bylaw_annex02"])
    parsed = await values(owner, run_id)
    # → ParsedProposal(origin="run", values, title, run_id, version)
    request = await values.request(owner, run_id)   # 그 제안서의 ② 입력 (유사과제 엔진에 넘길 때)

- `runs` 는 RunManager(또는 `get_draft`·`load_request` 를 가진 것). 소유 확인은 부르는 쪽 몫 —
  REST 는 `await ctx.own_run(request, run_id)` 로 소유자 키를 얻어 넘긴다. 없는 제안서는
  `RunNotFound`(application.ports.run_store).
- 지금 버전의 섹션 문장·확정한 선택·제안 입력(예산·제안부서)만 옮긴다. 개인정보(제안자·부서장)·
  제안일자는 run 에 없으므로 빈칸이다. 규칙은 `domain/rules/proposal_values.from_draft`.
"""

from __future__ import annotations

from typing import Any, Protocol

from rra.domain.models.form import FormSpec
from rra.domain.models.proposal_values import ParsedProposal
from rra.domain.models.request import ProposalRequest
from rra.domain.rules import proposal_values as rules


class DraftSource(Protocol):
    """RunManager 가운데 이 유스케이스가 쓰는 것."""

    async def get_draft(self, user: str, run_id: str) -> Any: ...

    async def load_request(self, user: str, run_id: str) -> ProposalRequest: ...


class ProposalValues:
    def __init__(self, runs: DraftSource, spec: FormSpec):
        self.runs = runs
        self.spec = spec

    async def request(self, user: str, run_id: str) -> ProposalRequest:
        return await self.runs.load_request(user, run_id)

    async def __call__(self, user: str, run_id: str) -> ParsedProposal:
        view = await self.runs.get_draft(user, run_id)
        req = await self.runs.load_request(user, run_id)
        values = rules.from_draft(
            self.spec,
            list(view.sections),
            request=req,
            confirmation=getattr(view, "confirmation", None),
        )
        return ParsedProposal(
            origin="run",
            values=values,
            title=rules.item_text(values, "title"),
            run_id=run_id,
            version=int(getattr(view, "version", 1) or 1),
        )
