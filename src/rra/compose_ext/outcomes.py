"""예상 성과 추천 조립 (ADR 0097·0122). 스위치는 `config/outcomes.yaml enabled`.

요청할 때만 검색한다 — 예약·주기 실행·하루 한 번 할 일을 걸지 않는다. 실시간 검색은 REST·제안서와
같은 인스턴스(`parts.live_search`), 저장 자료는 문서 소유자 기준 저장소
(`parts.repository(principal)`), 관련도 하한·키워드 규칙은 생성 근거와 같은
설정(`config/overlap.yaml`). 제안서 값은 공용 입구
`ProposalValues(parts.runs, parts.forms["bylaw_annex02"])`(ADR 0094). AI 는 `parts.ask("outcomes")`
(llm.yaml 에 단계가 없으면 workspace), 가짜 모드는 `adapters/fake/outcomes.FakeOutcomesLLM`.

성과 종류는 `config/outcomes.yaml kinds`(ADR 0122). 사용자가 확인한 과제 분야는
`application/services/outcome_fields.OutcomeFields` — 저장은 `data/outcomes/fields/`
(가짜 모드는 메모리).
"""

from __future__ import annotations


def build(parts):
    from rra.application.services.outcome_fields import OutcomeFields
    from rra.application.usecases.outcome_use import OutcomeUse
    from rra.application.usecases.outcomes import OutcomeDesk
    from rra.application.usecases.proposal_values import ProposalValues
    from rra.config_loader import keyword_rule, relevance_floor, review_policy
    from rra.domain.models.outcomes import OutcomesSettings
    from rra.domain.models.research_field import FIELD_DIR
    from rra.domain.rules.outcomes import PLAN_FORM, PROPOSAL_FORM

    cfg = parts.feature_config("outcomes", OutcomesSettings)
    if not cfg.enabled:
        return None
    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.outcomes import FakeOutcomesLLM, MemoryOutcomeFieldStore

        fake_llm = FakeOutcomesLLM()
        field_store = MemoryOutcomeFieldStore()
    else:
        from rra.adapters.outcomes import FileOutcomeFieldStore

        field_store = FileOutcomeFieldStore(parts.data_dir("outcomes") / FIELD_DIR)
    settings = parts.settings
    proposal_spec = parts.forms[PROPOSAL_FORM]
    desk = OutcomeDesk(
        settings=cfg,
        projects=parts.projects,
        proposal_values=ProposalValues(parts.runs, proposal_spec),
        proposal_spec=proposal_spec,
        plan_spec=parts.forms[PLAN_FORM],
        ask=parts.ask("outcomes", fake_llm=fake_llm),
        system=parts.prompts.named("outcomes"),
        repository=parts.repository,
        live_search=parts.live_search,
        floor=relevance_floor(settings),
        keywords=keyword_rule(settings),
        clock=parts.clock,
        today=parts.today,
        # 외부 모델 전송 범위 — 제안서 생성·검토와 같은 설정(llm.yaml external_llm.include_internal)
        remote_internal=review_policy(settings)["include_internal"],
        # 홍보문 "출원 전 주의" 조건(`chose_patent`)이 저장된 과제 연결을 본다(읽지 못하면 주의 쪽)
        project_store=parts.store,
        kinds_system=parts.prompts.named("outcomes_kinds"),
        fields=OutcomeFields(field_store, project_store=parts.store, today=parts.today),
    )
    # 고른 것을 제안서·연구계획서에 쓰기 — 체크 제안·체크하기·본문 (ADR 0123)
    desk.use = OutcomeUse(settings=cfg, projects=parts.projects, runs=parts.runs, clock=parts.clock)
    return desk
