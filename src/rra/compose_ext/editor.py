"""보면서 고치는 편집 화면 (ADR 0132) — 조립. 스위치 `config/editor.yaml enabled`.

칸 판정에 쓰는 상수는 기존 규칙 모듈의 것을 그대로 넘긴다 — 제안서는 렌더 설정(slots.yaml), 연구
계획서는 저장 규칙(`rules/plans`·`rules/plan_budget`). 여기서 칸 이름을 새로 적지 않는다.
문서를 더할 때(KE-D)는 `profiles` 에 한 줄과 `config/editor.yaml documents` 의 한 구획.
"""

from __future__ import annotations

from rra.domain.models.edit_doc import EditorSettings


def build(parts):
    cfg = parts.feature_config("editor", EditorSettings)
    if not cfg.enabled:
        return None
    from rra.adapters.editing import (
        FileEditMemo,
        FormDocEditor,
        FormDocProfile,
        ProposalEditor,
        SaveErrors,
    )
    from rra.application.services.project_manager import DocConflict, DocRejected
    from rra.application.services.run_manager import (
        EditRejected,
        VersionConflict,
        WorkingRejected,
    )
    from rra.application.usecases.edit_document import EditDocument
    from rra.application.usecases.editor_tools import EditorTools
    from rra.config_loader import render_slots
    from rra.domain.models.plans import PLAN_FORM, PROPOSAL_FORM
    from rra.domain.rules import plan_budget, plans
    from rra.domain.rules.edit_cells import CellRules

    slots = render_slots(parts.settings)
    strategy = (slots.get("choice") or {}).get("strategy_alignment") or {}
    profiles = {
        "research_plan": FormDocProfile(
            parts.forms[PLAN_FORM],
            CellRules(
                app=frozenset(plans.APP_KEYS),
                computed=frozenset(plan_budget.BUDGET_KEYS),
                signature=frozenset(plans.SIGN_KEYS),
            ),
        ),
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
            errors=SaveErrors(raced=(DocConflict,), closed=(), refused=(DocRejected,)),
        ),
    ]
    memos = FileEditMemo(parts.store.item_dir)
    return EditorTools(
        desk=EditDocument(docs, memos, clock=parts.clock),
        rewriter=_rewriter(parts, cfg.ai, docs, memos),
    )


def _rewriter(parts, cfg, docs, memos):
    """고른 문단을 AI 로 고치기 (ADR 0134). 꺼져 있으면 None — 그 주소가 없다."""
    if not cfg.enabled:
        return None
    import secrets

    from rra.adapters.editing import ProposalGrounds
    from rra.application.usecases.rewrite_passage import RewritePassage
    from rra.config_loader import review_policy

    fake_llm = None
    if parts.fake:
        from rra.adapters.fake.editor import FakeEditorLLM

        fake_llm = FakeEditorLLM()
    return RewritePassage(
        docs,
        memos,
        [ProposalGrounds(parts.runs, parts.store.load_snapshot)],
        ask=parts.ask("editor", fake_llm=fake_llm),
        system=parts.prompts.named("edit_rewrite"),
        settings=cfg,
        mark=lambda: secrets.token_hex(4),
        send_internal=review_policy(parts.settings)["include_internal"],
    )
