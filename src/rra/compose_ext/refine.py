"""문서 다듬기 (ADR 0099) — 조립.

스위치 `config/refine.yaml enabled`. 만드는 것:
- 올린 HWPX 읽기 — B1 공용 입구 `ReadProposalHwpx(SandboxProposalReader(spec, default_limits(n)))`
  를 **직접** 만든다(feasibility 스위치와 무관). 서식은 `rules.refine.lenient_spec` — 과제유형에
  둘 이상 표시한 파일도 읽어 형식 문제로 보인다. 읽기 객체는 이 기능에 **하나** — 격리 자식 동시
  실행 상한(`config/refine.yaml max_parallel`·`queue_wait_sec`, ADR 0113)이 그 객체에 걸린다
  (타당성 검토서·보고서 올리기의 상한과는 따로다).
- 글자 수 상한 — `rules.yaml max_chars`·`slots.yaml line_limits` → 항목 key
  (`rules.refine.char_limits`).
- AI — `parts.ask("refine")`(llm.yaml 에 그 단계가 없으면 workspace 단계), 가짜 모드는
  `adapters/fake/refine.FakeRefineLLM`. 프롬프트 `adapters/llm/prompts/refine.md`.
- 한글 파일 — 기존 제안서 렌더러(`composition.build_renderer`)를 감싼
  `adapters/rendering/refined_proposal.RefinedProposalRenderer`.
"""

from __future__ import annotations

from rra.domain.models.refine import RefineSettings

PROPOSAL_FORM = "bylaw_annex02"


def build(parts):
    cfg = parts.feature_config("refine", RefineSettings)
    if not cfg.enabled:
        return None
    from rra.adapters.parsing.proposal_hwpx import SandboxProposalReader, default_limits
    from rra.adapters.rendering.refined_proposal import RefinedProposalRenderer
    from rra.application.usecases.read_proposal_hwpx import ReadProposalHwpx
    from rra.application.usecases.refine import RefineDesk
    from rra.composition import build_renderer
    from rra.config_loader import lint_rules, render_slots
    from rra.domain.rules import refine as rules

    spec = parts.forms[PROPOSAL_FORM]
    limits = rules.char_limits(
        spec,
        lint_rules(parts.settings).max_chars,
        render_slots(parts.settings).get("line_limits") or {},
    )
    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.refine import FakeRefineLLM

        fake_llm = FakeRefineLLM()
    return RefineDesk(
        projects=parts.projects,
        # 읽기 객체는 이 기능에 **하나** — 격리 자식 동시 실행 상한이 여기에 걸린다(ADR 0113)
        read_hwpx=ReadProposalHwpx(
            SandboxProposalReader(
                rules.lenient_spec(spec),
                default_limits(cfg.max_upload_bytes),
                max_parallel=cfg.max_parallel,
                queue_wait_sec=cfg.queue_wait_sec,
            ),
            max_bytes=cfg.max_upload_bytes,
        ),
        spec=spec,
        ask=parts.ask("refine", fake_llm=fake_llm),
        system=parts.prompts.named("refine"),
        renderer=RefinedProposalRenderer(build_renderer(parts.settings)),
        settings=cfg,
        limits=limits,
        clock=parts.clock,
    )
