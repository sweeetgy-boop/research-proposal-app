"""연구과제 홍보문 초안 조립 (ADR 0106, 덧붙임 — 시작·중간·종료). 스위치는 `config/promo.yaml
enabled`.

- 종료(공시 요약문): 보는 사람(만들 때는 문서 소유자) 기준 저장소 `parts.repository(principal)`.
가짜
  모드에서는 지어낸 공시 요약문을 이 기능에만 겹쳐 보인다(`adapters/fake/promo.FakePromoRepository`
  —
  공용 가짜 저장소는 건드리지 않는다).
- 시작·중간·종료(과제 문서): 과제 폴더의 작업 문서(`parts.projects`, 서식 key 는 `parts.forms`)와 앱
  제안서(공용 입구 `ProposalValues(parts.runs, parts.forms["bylaw_annex02"])`, ADR 0094).
- 특허 출원 전 주의에 쓰는 다른 기능의 상태(특허 문서·예상 성과)는 여기서 묶지 않는다 — REST 확장이
  요청 때 `ctx.services` 에서 Protocol(`application/ports/promo_inputs`)로 확인해 넘긴다.
- AI: `parts.ask("promo")`(llm.yaml 에 그 단계가 없으면 workspace 단계), 가짜 모드는
  `adapters/fake/promo.FakePromoLLM`. 프롬프트 `adapters/llm/prompts/promo.md`.
- 한글 파일: `adapters/rendering/promo_hwpx.PromoHwpxRenderer`(정리본 — 첫 줄 "홍보 단계: …").
- 공개 확인 목록(원문공개 칸 없는 요약문을 관리자가 건별로 켬): `data/promo/disclosure_ok.json`
  (`adapters/promo.FileDisclosureOk`, 가짜 모드는 메모리). 관리자 목록은 저장소 전체(`parts.repo`).
- 원문공개 확인 채우기(ADR 0107): 근거 기록 `data/promo/disclosure_evidence.json`
  (`FileDisclosureEvidence`), 맞출 상대는 저장소의 알리오 요약 문서 + 공시 목록 CSV
  (`CatalogAlioItems` — `composition.build_alio_catalog` 가 만드는 카탈로그를 요청 때 읽는다. 새로
  받지 않는다). 가짜 모드는 메모리 + 지어낸 알리오 요약 항목 하나.
- 처음 상태로 되돌리기(ADR 0112): 되돌린 기록 `data/promo/disclosure_reset.json`
  (`FileDisclosureReset` — 같은 폴더라 백업 묶음 `promo` 에 함께 든다). 가짜 모드는 메모리.
"""

from __future__ import annotations


def build(parts):
    from rra.domain.models.promo import PromoSettings

    cfg = parts.feature_config("promo", PromoSettings)
    if not cfg.enabled:
        return None
    from rra.adapters.rendering.promo_hwpx import PromoHwpxRenderer
    from rra.application.usecases.promo import PromoDesk
    from rra.application.usecases.promo_disclosure import DisclosureDesk
    from rra.application.usecases.proposal_values import ProposalValues

    fake_llm = None
    repository = parts.repository
    admin_repository = parts.repo
    if parts.fake:
        from rra.adapters.fake.promo import (
            FakePromoLLM,
            FakePromoRepository,
            MemoryDisclosureEvidence,
            MemoryDisclosureOk,
            MemoryDisclosureReset,
        )

        fake_llm = FakePromoLLM()
        disclosure_ok = MemoryDisclosureOk()
        evidence = MemoryDisclosureEvidence()
        reset_marks = MemoryDisclosureReset()
        alio_items = None  # 가짜 모드의 알리오 항목은 저장소 대역이 겹쳐 보이는 요약 문서뿐
        admin_repository = FakePromoRepository(parts.repo)

        def repository(principal):
            inner = parts.repository(principal)
            return FakePromoRepository(inner, public_only=inner is not parts.repo)
    else:
        from rra.adapters.promo import (
            CatalogAlioItems,
            FileDisclosureEvidence,
            FileDisclosureOk,
            FileDisclosureReset,
        )
        from rra.composition import build_alio_catalog

        disclosure_ok = FileDisclosureOk(parts.data_dir("promo"))
        evidence = FileDisclosureEvidence(parts.data_dir("promo"))
        reset_marks = FileDisclosureReset(parts.data_dir("promo"))
        alio_items = CatalogAlioItems(
            lambda: build_alio_catalog(parts.settings), parts.data_dir("alio_catalog")
        )

    spec = parts.forms.get("bylaw_annex02")
    return PromoDesk(
        settings=cfg,
        projects=parts.projects,
        ask=parts.ask("promo", fake_llm=fake_llm),
        system_prompt=parts.prompts.named("promo"),
        repository=repository,
        renderer=PromoHwpxRenderer(),
        proposal_values=ProposalValues(parts.runs, spec) if spec is not None else None,
        forms=parts.forms,
        clock=parts.clock,
        today=parts.today,
        disclosure=DisclosureDesk(
            settings=cfg,
            admin_repository=admin_repository,
            disclosure_ok=disclosure_ok,
            evidence=evidence,
            reset_marks=reset_marks,
            alio_items=alio_items,
            today=parts.today,
        ),
    )
