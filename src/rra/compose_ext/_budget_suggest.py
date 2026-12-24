"""산출내역의 AI 품목·산출근거 제안 조립 (ADR 0119) — `compose_ext/budget.py` 가 부른다."""

from __future__ import annotations


def build_suggester(parts, cfg):
    """`config/budget.yaml` 에 `suggest` 가 없으면 None — 경로가 없다."""
    if cfg.suggest is None:
        return None
    from rra.application.usecases.budget_suggest import BudgetSuggester
    from rra.application.usecases.proposal_values import ProposalValues
    from rra.domain.rules.outcomes import PROPOSAL_FORM

    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.budget import FakeBudgetLLM

        fake_llm = FakeBudgetLLM()
    spec = parts.forms[PROPOSAL_FORM]
    return BudgetSuggester(
        proposal_values=ProposalValues(parts.runs, spec),
        ask=parts.ask("budget", fake_llm=fake_llm),
        system=parts.prompts.named("budget_suggest"),
        spec=spec,
        settings=cfg,
    )
