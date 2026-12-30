"""보면서 고치는 편집 화면 (ADR 0132) — 조립. 스위치 `config/editor.yaml enabled`.

칸 판정에 쓰는 상수는 기존 규칙 모듈의 것을 그대로 넘긴다 — 제안서는 렌더 설정(slots.yaml), 연구
계획서는 저장 규칙(`rules/plans`·`rules/plan_budget`). 여기서 칸 이름을 새로 적지 않는다.
그 밖의 작업 문서는 칸 표(`rules/edit_tables`, ADR 0136), 연구보고서는 `rules/edit_report`.
문서를 더할 때는 `profiles` 에 한 줄과 `config/editor.yaml documents` 의 한 구획.
"""

from __future__ import annotations

from dataclasses import replace

from rra.domain.models.edit_doc import EditorSettings


def build(parts):
    cfg = parts.feature_config("editor", EditorSettings)
    if not cfg.enabled:
        return None
    from rra.adapters.editing import (
        FileEditMemo,
        FormDocEditor,
        ProposalEditor,
        SaveErrors,
    )
    from rra.application.services.final_report_desk import ReportBusy, ReportRejected
    from rra.application.services.project_manager import DocConflict, DocRejected
    from rra.application.services.run_manager import (
        EditRejected,
        VersionConflict,
        WorkingRejected,
    )
    from rra.application.usecases.edit_document import EditDocument
    from rra.application.usecases.editor_tools import EditorTools
    from rra.config_loader import render_slots
    from rra.domain.models.final_report_settings import FinalReportSettings
    from rra.domain.models.patents import PatentsSettings
    from rra.domain.models.plans import PLAN_FORM, PROPOSAL_FORM
    from rra.domain.rules import edit_tables as tables
    from rra.domain.rules import plan_budget, plans, refine, report_edit
    from rra.domain.rules.edit_cells import CellRules
    from rra.domain.rules.edit_report import final_report_layout

    slots = render_slots(parts.settings)
    strategy = (slots.get("choice") or {}).get("strategy_alignment") or {}
    registered = {spec.doc_kind: spec for spec in parts.forms.values()}  # 서식 등록이 정한 짝
    report = parts.feature_config("final_report", FinalReportSettings)
    # 저장할 때 확인할 숫자·판의 이름까지 고치는 종류 — 그 기능의 서비스가 저장한다(앱이 뜰 때 이음)
    owned = dict.fromkeys(cfg.documents.keys() & {"final_report"})
    profiles = {
        "research_plan": tables.form_layout(
            parts.forms[PLAN_FORM],
            CellRules(
                app=frozenset(plans.APP_KEYS),
                computed=frozenset(plan_budget.BUDGET_KEYS),
                signature=frozenset(plans.SIGN_KEYS),
            ),
        ),
        "report": tables.report_layout(parts.forms),
        "feasibility_review": tables.review_layout(registered["feasibility_review"]),
        "refined_proposal": tables.refined_layout(parts.forms[refine.FORM_ID]),
        "trend_report": tables.trend_layout,
        "prior_art": tables.prior_art_layout,
        "invention_disclosure": tables.disclosure_layout,
        "patent_spec": tables.spec_layout(parts.feature_config("patents", PatentsSettings)),
        "promo": tables.promo_layout,
        "slides": tables.slides_layout,
        "final_report": final_report_layout(report.layout, report.outline),
    }
    unknown = sorted(set(cfg.documents) - set(profiles) - {"proposal"})
    if unknown:
        raise ValueError(f"config/editor.yaml documents: 다룰 수 없는 문서 종류 {unknown}")
    docs = [
        ProposalEditor(
            parts.runs,
            parts.forms[PROPOSAL_FORM],
            cfg,
            body=slots["text"],
            chosen={f"strategy_{part}": part for part in strategy},
            strategy=parts.runs.generate.strategy,
            confirmation=parts.store.load_confirmation,
            errors=SaveErrors(
                raced=(VersionConflict,), closed=(WorkingRejected,), refused=(EditRejected,)
            ),
            bullet=slots.get("paragraph_bullet") or "",
        ),
        FormDocEditor(
            parts.projects,
            {k: p for k, p in profiles.items() if k in cfg.documents},
            cfg,
            errors=SaveErrors(
                raced=(DocConflict,),
                closed=(ReportBusy,),
                refused=(DocRejected, ReportRejected, report_edit.EditRejected),
            ),
            owned=owned,
        ),
    ]
    memos = FileEditMemo(parts.store.item_dir)
    return EditorTools(
        desk=EditDocument(docs, memos, clock=parts.clock),
        rewriter=_rewriter(parts, cfg.ai, docs, memos),
        owned=owned,
    )


def _rewriter(parts, cfg, docs, memos):
    """고른 문단을 AI 로 고치기 (ADR 0134). 꺼져 있으면 None — 그 주소가 없다."""
    if not cfg.enabled:
        return None
    from rra.adapters.editing import ProposalGrounds, WorkDocGrounds
    from rra.application.usecases.compare_sentences import CompareSentences
    from rra.application.usecases.rewrite_passage import RewritePassage
    from rra.config_loader import review_policy
    from rra.domain.models.final_report_settings import CompareSettings
    from rra.domain.rules import edit_compare

    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.editor import FakeEditorLLM

        fake_llm = FakeEditorLLM()
    compare = None
    if cfg.compare.enabled:
        # 로컬 모델은 대신하지 않는다 — 틀린 표시가 옳은 문장에 쏟아진다(연구보고서와 같다)
        compare = CompareSentences(
            replace(parts.ask("editor_compare", fake_llm=fake_llm), local=None),
            parts.prompts.named("edit_compare"),
            CompareSettings(
                batch_chars=cfg.compare.batch_chars,
                batch_sentences=cfg.compare.batch_sentences,
                max_calls_per_chapter=cfg.compare.max_calls,
            ),
            kinds=edit_compare.KINDS,
            look_for=edit_compare.LOOK_FOR,
        )
    return RewritePassage(
        docs,
        memos,
        [ProposalGrounds(parts.runs, parts.store.load_snapshot), WorkDocGrounds()],
        ask=parts.ask("editor", fake_llm=fake_llm),
        system=parts.prompts.named("edit_rewrite"),
        settings=cfg,
        mark=lambda: parts.new_token(4),
        send_internal=review_policy(parts.settings)["include_internal"],
        compare=compare,
    )
