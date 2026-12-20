"""제안서 검토 = 연구과제 타당성 검토서 (ADR 0094) — 조립.

스위치 `config/feasibility.yaml enabled`. 만드는 것:
- 제안서 읽기 공용 입구 둘 — `ProposalValues`(앱 제안서 → 별지 제2호 항목 값)·`ReadProposalHwpx`
  (올린 HWPX → 같은 값, 격리 자식 파서). B2·B6 은 이 기능에 기대지 않고 **자기 조립 확장에서 직접**
  `ProposalValues(parts.runs, parts.forms["bylaw_annex02"])`·
  `ReadProposalHwpx(SandboxProposalReader(spec, default_limits(n)), max_bytes=n)` 로 만든다
  (feasibility 스위치와 무관하게).
- 유사과제 엔진 — REST ② 와 같은 조립(`build_precheck(judge=True)` + `apply_overlap_switches`)을
  보는 사람의 저장소(`parts.repository(principal)` — 공용 계정은 internal 제외)마다 하나씩.
  판정 기준·검색 방식은 그대로다.
- AI — `parts.ask("feasibility")`(llm.yaml 에 그 단계가 없으면 workspace 단계), 가짜 모드는
  `adapters/fake/feasibility.FakeFeasibilityLLM`.
"""

from __future__ import annotations

from typing import Any

from rra.domain.models.feasibility import FeasibilitySettings

PROPOSAL_FORM = "bylaw_annex02"
REVIEW_FORM = "standard_annex02"


class FeasibilityService:
    """REST 확장이 받는 것 — 작업 문서(desk)·설정·공용 입구."""

    def __init__(self, desk: Any, settings: FeasibilitySettings):
        self.desk = desk
        self.settings = settings
        self.proposal_values = desk.proposal_values
        self.read_hwpx = desk.read_hwpx
        self.review_spec = desk.review_spec
        self.proposal_spec = desk.proposal_spec


def build(parts):
    cfg = parts.feature_config("feasibility", FeasibilitySettings)
    if not cfg.enabled:
        return None
    from rra.adapters.parsing.proposal_hwpx import SandboxProposalReader, default_limits
    from rra.application.usecases.feasibility import FeasibilityReviewer
    from rra.application.usecases.feasibility_docs import FeasibilityDesk
    from rra.application.usecases.proposal_values import ProposalValues
    from rra.application.usecases.read_proposal_hwpx import ReadProposalHwpx
    from rra.composition import apply_overlap_switches, build_precheck

    proposal_spec = parts.forms[PROPOSAL_FORM]
    review_spec = parts.forms[REVIEW_FORM]
    prechecks: dict[str, Any] = {}

    def precheck_for(principal):
        # 공용 계정용(internal 제외 저장소)과 그 밖 — 둘만 만든다(요청마다 새로 만들지 않는다)
        key = "guest" if getattr(principal, "kind", None) == "guest" else "all"
        if key not in prechecks:
            found = build_precheck(
                parts.settings,
                repo=parts.repository(principal),
                judge=True,
                llm=parts.llm,
                local_slot=parts.local_slot,
                keyword_source=getattr(parts.live_search, "keywords", None),
            )
            prechecks[key] = apply_overlap_switches(
                found, parts.settings, local_slot=parts.local_slot
            )
        return prechecks[key]

    async def overlap(req, principal):
        return (await precheck_for(principal).run(req, ai=True)).alerts

    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.feasibility import FakeFeasibilityLLM

        fake_llm = FakeFeasibilityLLM()
    reviewer = FeasibilityReviewer(
        ask=parts.ask("feasibility", fake_llm=fake_llm),
        system=parts.prompts.named("feasibility"),
        self_check_system=parts.prompts.named("feasibility_self_check"),
        proposal_spec=proposal_spec,
        review_spec=review_spec,
        overlap=overlap,
        settings=cfg,
    )
    desk = FeasibilityDesk(
        projects=parts.projects,
        reviewer=reviewer,
        proposal_values=ProposalValues(parts.runs, proposal_spec),
        read_hwpx=ReadProposalHwpx(
            SandboxProposalReader(proposal_spec, default_limits(cfg.max_upload_bytes)),
            max_bytes=cfg.max_upload_bytes,
        ),
        review_spec=review_spec,
        proposal_spec=proposal_spec,
        settings=cfg,
    )
    return FeasibilityService(desk, cfg)
