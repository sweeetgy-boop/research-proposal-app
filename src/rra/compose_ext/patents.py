"""특허 문서 3종 조립 (ADR 0104). 스위치는 `config/patents.yaml enabled`.

요청할 때만 검색한다 — 예약·주기 실행·하루 한 번 할 일을 걸지 않는다. 실시간 검색은 REST·제안서와
같은 인스턴스(`parts.live_search` — KIPRIS 국내 특허 포함), 저장 자료는 문서 소유자 기준 저장소
(`parts.repository(principal)`), 관련도 하한·키워드 규칙은 생성 근거와 같은
설정(`config/overlap.yaml`).
제안서 값은 공용 입구 `ProposalValues(parts.runs, parts.forms["bylaw_annex02"])`(ADR 0094). AI 는
`parts.ask("patents")`(llm.yaml 에 단계가 없으면 workspace), 지시문 `prompts/patents_*.md`.
한글 파일은 기능 전용 정리본 렌더러(`adapters/rendering/patent_draft`) — 첫 줄 "변리사 검토용 초안".
가짜 모드는 `adapters/fake/patents`(가짜 AI + 검색 결과에 가짜 특허 2건을 붙이는 저장소 대역).
[특허 출원 완료] 표시(E1)는 `application/services/patent_filing.PatentFiling` — 저장은
`data/patents/filing/`(`adapters/patents.FilePatentFilingStore`, 가짜 모드는 메모리).
"""

from __future__ import annotations


def build(parts):
    from rra.adapters.rendering.patent_draft import PatentDraftRenderer
    from rra.application.services.patent_filing import PatentFiling
    from rra.application.usecases.patents import PatentDesk
    from rra.application.usecases.proposal_values import ProposalValues
    from rra.config_loader import keyword_rule, relevance_floor, review_policy
    from rra.domain.models.patent_filing import FILING_DIR
    from rra.domain.models.patents import PatentsSettings
    from rra.domain.rules.patents import PLAN_FORM, PROPOSAL_FORM

    cfg = parts.feature_config("patents", PatentsSettings)
    if not cfg.enabled:
        return None
    fake_llm = None
    repository = parts.repository
    if parts.fake:
        from rra.adapters.fake.patents import (
            FakePatentRepository,
            FakePatentsLLM,
            MemoryPatentFilingStore,
        )

        fake_llm = FakePatentsLLM()
        filing_store = MemoryPatentFilingStore()

        def repository(principal):
            return FakePatentRepository(parts.repository(principal))
    else:
        from rra.adapters.patents import FilePatentFilingStore

        filing_store = FilePatentFilingStore(parts.data_dir("patents") / FILING_DIR)

    settings = parts.settings
    proposal_spec = parts.forms[PROPOSAL_FORM]
    return PatentDesk(
        settings=cfg,
        projects=parts.projects,
        proposal_values=ProposalValues(parts.runs, proposal_spec),
        proposal_spec=proposal_spec,
        plan_spec=parts.forms[PLAN_FORM],
        ask=parts.ask("patents", fake_llm=fake_llm),
        systems={
            "prior_art": parts.prompts.named("patents_prior_art"),
            "disclosure": parts.prompts.named("patents_disclosure"),
            "spec": parts.prompts.named("patents_spec"),
        },
        repository=repository,
        live_search=parts.live_search,
        floor=relevance_floor(settings),
        keywords=keyword_rule(settings),
        renderer=PatentDraftRenderer(),
        clock=parts.clock,
        today=parts.today,
        # 외부 모델 전송 범위 — 제안서 생성·검토와 같은 설정(llm.yaml external_llm.include_internal)
        remote_internal=review_policy(settings)["include_internal"],
        filing=PatentFiling(
            filing_store, parts.projects, project_store=parts.store, today=parts.today
        ),
    )
