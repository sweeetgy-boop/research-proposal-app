"""연구동향보고서 조립 (ADR 0100). 스위치는 `config/trends.yaml enabled`.

요청할 때만 검색한다 — 예약·주기 실행·하루 한 번 할 일을 걸지 않는다. 실시간 검색은 REST·제안서와
같은 인스턴스(`parts.live_search`), 저장 자료는 보는 사람 기준 저장소
(`parts.repository(principal)`), 관련도 하한·키워드 규칙·own 티어 기준은 생성 근거와 같은 설정
(`config/overlap.yaml`·`sources.yaml`).
"""

from __future__ import annotations


def build(parts):
    from rra.application.usecases.trend_report import TrendReports
    from rra.config_loader import keyword_rule, own_unit, relevance_floor, review_policy
    from rra.domain.models.trend_report import TrendsSettings

    cfg = parts.feature_config("trends", TrendsSettings)
    if not cfg.enabled:
        return None
    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.trends import FakeTrendsLLM

        fake_llm = FakeTrendsLLM()
    settings = parts.settings
    return TrendReports(
        settings=cfg,
        projects=parts.projects,
        ask=parts.ask("trends", fake_llm=fake_llm),
        system_prompt=parts.prompts.named("trends"),
        repository=parts.repository,
        live_search=parts.live_search,
        renderer=parts.form_renderer,
        floor=relevance_floor(settings),
        keywords=keyword_rule(settings),
        own=own_unit(settings),
        clock=parts.clock,
        today=parts.today,
        # 외부 모델 전송 범위 — 제안서 생성·검토와 같은 설정(llm.yaml external_llm.include_internal)
        remote_internal=review_policy(settings)["include_internal"],
    )
