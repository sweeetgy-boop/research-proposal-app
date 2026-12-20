"""보고회 발표자료 초안 조립 (ADR 0105). 스위치는 `config/slides.yaml enabled`.

- 제안서 값은 공용 입구 `ProposalValues(parts.runs, parts.forms["bylaw_annex02"])`(ADR 0094),
  연구계획서·보고서는 과제 폴더의 작업 문서 값(`parts.forms` 의 별지 제3호·제6호 서식 key).
- AI 는 `parts.ask("slides")`(llm.yaml 에 단계가 없으면 workspace), 가짜 모드는
  `adapters/fake/slides.FakeSlidesLLM`. 지시문 `prompts/slides.md`.
- 파일은 `adapters/rendering/slides_pptx.PptxSlidesRenderer`(python-pptx). 번들 Pretendard
  (`config/figures.yaml fonts_dir`)가 있으면 글꼴 **이름만** 지정한다(파일을 끼워 넣지 않는다).
검색·실시간 검색은 쓰지 않는다(과제 문서만).
"""

from __future__ import annotations

from pathlib import Path

FONT_NAME = "Pretendard"


def _font_name(settings) -> str | None:
    from rra.config_loader import figures_config

    try:
        fonts = Path(figures_config(settings)["fonts_dir"])
    except Exception:  # noqa: BLE001 — 그림 설정이 깨져도 발표자료는 기본 글꼴로 만든다
        return None
    return FONT_NAME if any(fonts.glob(f"{FONT_NAME}*.otf")) else None


def build(parts):
    from rra.domain.models.slides import SlidesSettings

    cfg = parts.feature_config("slides", SlidesSettings)
    if not cfg.enabled:
        return None
    from rra.adapters.rendering.slides_pptx import PptxSlidesRenderer
    from rra.application.usecases.proposal_values import ProposalValues
    from rra.application.usecases.slides import SlidesDesk

    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.slides import FakeSlidesLLM

        fake_llm = FakeSlidesLLM()
    return SlidesDesk(
        settings=cfg,
        projects=parts.projects,
        proposal_values=ProposalValues(parts.runs, parts.forms["bylaw_annex02"]),
        forms=parts.forms,
        ask=parts.ask("slides", fake_llm=fake_llm),
        system=parts.prompts.named("slides"),
        renderer=PptxSlidesRenderer(font_name=_font_name(parts.settings)),
        clock=parts.clock,
    )
