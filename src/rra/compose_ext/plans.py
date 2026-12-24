"""연구계획서 이어 쓰기 + 평가 기준 자가 점검 (ADR 0095) — 조립.

스위치 `config/plans.yaml enabled`. 만드는 것:
- 제안서 읽기 공용 입구 `ProposalValues(parts.runs, parts.forms["bylaw_annex02"])`(ADR 0094).
- 유사과제 엔진 — 공용 도우미 `compose_ext/_overlap.overlap_engine(parts)`(제안서 검토와 같은 조립).
- 제안서 산출내역 읽기 — `compose_ext/_budget.plan_budget(parts)`(ADR 0117).
- AI — `parts.ask("plans")`(llm.yaml 에 그 단계가 없으면 workspace 단계), 가짜 모드는
  `adapters/fake/plans.FakePlansLLM`. 지시문 `prompts/plans.md`·`plans_self_eval.md`.
"""

from __future__ import annotations

from rra.domain.models.plans import PLAN_FORM, PROPOSAL_FORM, SELF_EVAL_FORM, PlansSettings


def build(parts):
    cfg = parts.feature_config("plans", PlansSettings)
    if not cfg.enabled:
        return None
    from rra.application.usecases.plans import PlanDesk
    from rra.application.usecases.proposal_values import ProposalValues
    from rra.compose_ext._budget import plan_budget
    from rra.compose_ext._overlap import overlap_engine

    proposal_spec = parts.forms[PROPOSAL_FORM]
    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.plans import FakePlansLLM

        fake_llm = FakePlansLLM()
    return PlanDesk(
        projects=parts.projects,
        proposal_values=ProposalValues(parts.runs, proposal_spec),
        overlap=overlap_engine(parts),
        ask=parts.ask("plans", fake_llm=fake_llm),
        system=parts.prompts.named("plans"),
        eval_system=parts.prompts.named("plans_self_eval"),
        plan_spec=parts.forms[PLAN_FORM],
        proposal_spec=proposal_spec,
        eval_spec=parts.forms[SELF_EVAL_FORM],
        settings=cfg,
        proposal_budget=plan_budget(parts),  # 제안서 산출내역 (ADR 0117) — 꺼져 있으면 None
    )
