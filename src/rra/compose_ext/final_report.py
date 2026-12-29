"""연구보고서(최종보고서) 만들기 조립 (ADR 0137). 스위치는 `config/final_report.yaml enabled`.

- 올린 파일은 `_sources.source_reader`(격리 자식, ADR 0135)로 읽는다. 읽기가 꺼져 있으면 이 기능도
  꺼진다.
- 원본·조각·그림·작업 기록은 그 문서의 폴더(`adapters/final_report/source_store`).
- AI 는 `parts.ask("final_report")` — 지시문 `final_report_outline.md`·`final_report_write.md`.
- 한글 파일은 `adapters/rendering/final_report_hwpx`(ADR 0138). 없으면 가짜 모드에서만 가짜를 쓰고,
  그 밖에서는 "준비되지 않았습니다"로 답한다.
"""

from __future__ import annotations


def _renderer(parts):
    if parts.fake:
        from rra.adapters.fake.final_report import FakeReportRenderer

        return FakeReportRenderer()
    from rra.adapters.final_report.no_renderer import NoReportRenderer

    return NoReportRenderer()


def build(parts):
    from rra.domain.models.final_report_settings import FinalReportSettings

    cfg = parts.feature_config("final_report", FinalReportSettings)
    if not cfg.enabled or parts.projects is None:
        return None
    from rra.compose_ext._sources import source_reader

    read = source_reader(parts)
    if read is None:
        return None
    from rra.adapters.final_report.source_store import FileSourceStore
    from rra.application.services.final_report_desk import FinalReportDesk
    from rra.application.usecases.compose_report import ComposeReport
    from rra.application.usecases.plan_report import PlanReport

    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.final_report import FakeReportLLM

        fake_llm = FakeReportLLM()
    ask = parts.ask("final_report", fake_llm=fake_llm)
    return FinalReportDesk(
        settings=cfg,
        projects=parts.projects,
        store=FileSourceStore(parts.store.item_dir),
        read=read,
        plan=PlanReport(ask, parts.prompts.named("final_report_outline"), cfg.outline),
        compose=ComposeReport(ask, parts.prompts.named("final_report_write"), cfg),
        renderer=_renderer(parts),
        runner=parts.tasks,
        clock=parts.clock,
        new_token=parts.new_token,
    )
