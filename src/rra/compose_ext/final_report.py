"""연구보고서(최종보고서) 만들기 조립 (ADR 0137). 스위치는 `config/final_report.yaml enabled`.

- 올린 파일은 `_sources.source_reader`(격리 자식, ADR 0135)로 읽는다. 읽기가 꺼져 있으면 이 기능도
  꺼진다.
- 원본·조각·그림·작업 기록은 그 문서의 폴더(`adapters/final_report/source_store`).
- AI 는 `parts.ask("final_report")` — 지시문 `final_report_outline.md`·`final_report_write.md`,
  쓴 문장을 원문과 견주는 AI 는 `parts.ask("final_report_compare")`·`final_report_compare.md`,
  값만 같은 수를 가리는 AI 도 같은 단계로 묻는다(`final_report_target.md`).
- 한글 파일은 `adapters/rendering/final_report_hwpx`(ADR 0138) — 가짜 모드에서도 진짜로 만든다.
"""

from __future__ import annotations

from dataclasses import replace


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
    from rra.adapters.rendering.final_report_hwpx import FinalReportHwpxRenderer
    from rra.application.services.final_report_desk import FinalReportDesk
    from rra.application.usecases.compare_report import CompareReport
    from rra.application.usecases.compose_report import ComposeReport
    from rra.application.usecases.plan_report import PlanReport
    from rra.application.usecases.sort_numbers import SortNumbers

    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.final_report import FakeReportLLM

        fake_llm = FakeReportLLM()
    ask = parts.ask("final_report", fake_llm=fake_llm)
    compare = None
    if cfg.compare.enabled:
        # 로컬 모델은 대신하지 않는다 — 틀린 표시가 옳은 문장에 쏟아진다. 실패하면 규칙만으로 마친다
        judge = replace(parts.ask("final_report_compare", fake_llm=fake_llm), local=None)
        compare = CompareReport(judge, parts.prompts.named("final_report_compare"), cfg.compare)
    sorter = None
    if cfg.numbers.target_enabled:
        judge = replace(parts.ask("final_report_compare", fake_llm=fake_llm), local=None)
        sorter = SortNumbers(judge, parts.prompts.named("final_report_target"), cfg.numbers,
                             cfg.compare.stop_after_silent)  # fmt: skip
    return FinalReportDesk(
        settings=cfg,
        projects=parts.projects,
        store=FileSourceStore(parts.store.item_dir),
        read=read,
        plan=PlanReport(ask, parts.prompts.named("final_report_outline"), cfg.outline),
        compose=ComposeReport(
            ask,
            parts.prompts.named("final_report_write"),
            cfg,
            compare,
            parts.prompts.named("final_report_summary"),
        ),
        renderer=FinalReportHwpxRenderer(),
        runner=parts.tasks,
        clock=parts.clock,
        new_token=parts.new_token,
        sorter=sorter,
    )
