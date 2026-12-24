"""산출내역의 AI 품목·산출근거 제안 (ADR 0119).

    suggester = BudgetSuggester(proposal_values=ProposalValues(…), ask=parts.ask("budget"),
                                system=prompts.named("budget_suggest"), settings=…, spec=…)
    answer = await suggester(owner, run_id, raw_budget)   # {suggestions, dropped, notice, …}

- **저장하지 않는다** — 문서도 제안서도 읽기만 한다. 돌려준 제안은 화면에만 있다.
- AI 에는 그 제안서의 본문 항목 글과 자리의 요지만 보낸다(사내 자료·사람이 적은 산출내역·도움말은
  보내지 않는다). 특이사항(유사과제 문구)·예산·제안자 칸도 뺀다.
- 숫자·지어낸 이름 등은 `domain/rules/budget_suggest` 가 거른다. 걸러서 0건이면 0건이라고 알린다.
소유 확인은 부르는 쪽(REST `ctx.own_doc`) 몫이다.
"""

from __future__ import annotations

import logging
from typing import Any

from rra.application.usecases.argon_first import reason_label
from rra.application.usecases.proposal_values import ProposalValues
from rra.domain.models.budget import BudgetSettings
from rra.domain.models.budget_suggest import SuggestSettings
from rra.domain.models.form import FormSpec
from rra.domain.rules import budget_estimate, outcomes
from rra.domain.rules import budget_suggest as rules
from rra.domain.rules.llm_output import parse_object

logger = logging.getLogger("rra.budget")


class BudgetSuggester:
    def __init__(
        self,
        *,
        proposal_values: ProposalValues,
        ask: Any,  # ArgonFirst
        system: str,
        spec: FormSpec,  # 세칙 별지 제2호 — 항목 이름
        settings: BudgetSettings,
    ):
        self.proposal_values, self.ask, self.system = proposal_values, ask, system
        self.spec, self.settings = spec, settings
        self.config = settings.suggest or SuggestSettings()

    async def __call__(self, owner: str, run_id: str, raw_budget: Any) -> dict[str, Any]:
        """`raw_budget` = 지금 화면의 입력(저장 전 고침 포함). 모양이 틀리면 `EstimateRejected`,
        제안서가 없으면 `RunNotFound`, 초안 전이면 `ProposalNotReady`."""
        inp = budget_estimate.clean_input(raw_budget, self.settings)
        parsed = await self.proposal_values(owner, run_id)
        targets = rules.open_targets(self.settings, inp)
        if not targets:
            return self._answer(rules.Checked(), rules.NO_TARGET)
        items = outcomes.basis_from_values(
            self.spec,
            parsed.values,
            outcomes.PROPOSAL_BASIS_KEYS,
            chars=self.config.max_item_chars,
        )

        def check(raw: str) -> tuple[rules.Checked | None, str | None]:
            found = rules.check_items(
                parse_object(raw), items=items, inp=inp, settings=self.settings
            )
            return (found, None) if found is not None else (None, "invalid")

        try:
            res = await self.ask.ask(
                rules.build_prompt(items, targets, self.settings),
                system=self.system,
                check=check,
                max_tokens=self.config.max_tokens,
            )
            result, label = res.value, res.reason_label
        except Exception as exc:  # noqa: BLE001 — AI 실패는 안내로 돌려준다(본문은 남기지 않는다)
            logger.warning("budget.suggest_failed error=%s", type(exc).__name__)
            result, label = None, reason_label("error")
        if result is None:
            return self._answer(rules.Checked(), rules.failed_notice(label), failed=True)
        logger.info(
            "budget.suggested kept=%d dropped=%d numbers=%d",
            len(result.suggestions),
            sum(result.dropped.values()),
            result.dropped.get("numbers", 0),
        )
        return self._answer(result, "" if result.suggestions else rules.NONE_FOUND)

    @staticmethod
    def _answer(result: rules.Checked, notice: str, *, failed: bool = False) -> dict[str, Any]:
        return {
            "suggestions": [s.model_dump(mode="json") for s in result.suggestions],
            "dropped": dict(result.dropped),
            "dropped_notices": rules.notices(result),
            "notice": notice,
            "failed": failed,
        }
