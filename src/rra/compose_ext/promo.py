"""성과 홍보문 초안 조립 (ADR 0106). 스위치는 `config/promo.yaml enabled`.

- 자료: 보는 사람(만들 때는 문서 소유자) 기준 저장소 `parts.repository(principal)`. 가짜 모드에서는
  지어낸 공시 요약문을 이 기능에만 겹쳐 보인다(`adapters/fake/promo.FakePromoRepository` — 공용 가짜
  저장소는 건드리지 않는다).
- AI: `parts.ask("promo")`(llm.yaml 에 그 단계가 없으면 workspace 단계), 가짜 모드는
  `adapters/fake/promo.FakePromoLLM`. 프롬프트 `adapters/llm/prompts/promo.md`.
- 한글 파일: 서식 렌더러(`parts.form_renderer`)의 정리본 모드.
"""

from __future__ import annotations


def build(parts):
    from rra.application.usecases.promo import PromoDesk
    from rra.domain.models.promo import PromoSettings

    cfg = parts.feature_config("promo", PromoSettings)
    if not cfg.enabled:
        return None
    fake_llm = None
    repository = parts.repository
    if parts.fake:
        from rra.adapters.fake.promo import FakePromoLLM, FakePromoRepository

        fake_llm = FakePromoLLM()

        def repository(principal):
            inner = parts.repository(principal)
            return FakePromoRepository(inner, public_only=inner is not parts.repo)

    return PromoDesk(
        settings=cfg,
        projects=parts.projects,
        ask=parts.ask("promo", fake_llm=fake_llm),
        system_prompt=parts.prompts.named("promo"),
        repository=repository,
        renderer=parts.form_renderer,
        today=parts.today,
    )
