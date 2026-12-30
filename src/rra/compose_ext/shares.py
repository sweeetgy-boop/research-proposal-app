"""공유와 의견 (ADR 0103) — 작업 문서를 사번 계정 사용자에게 보기만·의견 쓰기로 공유하고, 항목별
의견과 해결 표시를 단다. 받은 사람은 본문을 고칠 수 없다.

스위치는 `config/shares.yaml enabled`(제안서는 `proposals.enabled`, ADR 0128).
저장은 `data/shares/`(가짜 모드는 메모리), 받는 사람 확인은
로그인 저장소(`AuthStorePort.verify_staff` — 로그인과 같은 정규화·HMAC, 가짜 모드는 e2e 고정 계정),
알림은 `parts.notifier`. AI 를 부르지 않는다. 과제 폴더(작업 문서)에 기댄다 — 과제 폴더가 꺼지면
함께 꺼진다.
"""

from __future__ import annotations


def build(parts):
    from rra.application.services.share_desk import ShareDesk
    from rra.application.usecases.promo_notice import PromoShareNotice
    from rra.domain.models.project import DocKind
    from rra.domain.models.shares import SharesSettings

    cfg = parts.feature_config("shares", SharesSettings)
    if not cfg.enabled:
        return None
    if parts.fake:
        from rra.adapters.fake.auth import ScriptedAuthStore
        from rra.adapters.fake.shares import MemoryShareStore

        store, auth = MemoryShareStore(), ScriptedAuthStore()
    else:
        from rra.adapters.shares import FileShareStore
        from rra.composition import build_auth_store

        store, auth = FileShareStore(parts.data_dir("shares")), build_auth_store(parts.settings)
    desk = ShareDesk(
        store,
        parts.projects,
        auth,
        parts.notifier,
        cfg,
        clock=parts.clock,
        new_token=parts.new_token,
        forms=parts.forms,
        readers=_readers(parts),
        notices={DocKind.PROMO: PromoShareNotice()},
    )
    if cfg.proposals.enabled:
        desk.proposals = _proposals(parts, cfg, desk)
    return desk


def _proposals(parts, cfg, desk):
    """제안서 공유 창구 (ADR 0128) — 저장은 `data/shares/proposals/`. 앞선 버전은 자기가 모르는
    번호의 공유를 지워진 문서로 보고 지우므로 작업 문서의 공유와 한 파일에 두지 않는다. 가짜 모드는
    메모리."""
    from rra.adapters.runs.shared_proposals import RunFolderProposals
    from rra.application.services.proposal_shares import ProposalDesk, ProposalDocs
    from rra.domain.models.run import is_valid_run_id
    from rra.domain.models.shared_proposal import ProposalForm
    from rra.domain.rules.shared_view import PROPOSAL_FORM

    if parts.fake:
        from rra.adapters.fake.shares import MemoryShareStore

        store = MemoryShareStore(is_id=is_valid_run_id)
    else:
        from rra.adapters.shares import FileShareStore

        store = FileShareStore(parts.data_dir("shares") / "proposals", is_id=is_valid_run_id)

    runs = parts.runs

    def current() -> ProposalForm:
        made = runs.generate
        return ProposalForm(made.template, tuple(made.section_keys), made.choice_options())

    return ProposalDesk(
        store,
        ProposalDocs(
            RunFolderProposals(runs.store, runs.photo_store), parts.forms[PROPOSAL_FORM], current
        ),
        desk.auth,
        parts.notifier,
        cfg,
        clock=parts.clock,
        new_token=parts.new_token,
        failures=desk.failures,
    )


def _readers(parts):
    """읽는 데 설정이 필요한 문서 종류 — 산출내역(ADR 0115, 비목 이름·순서)과
    연구보고서(ADR 0137, 장·절·표 번호). 나머지는 모두
    `domain/rules/share_items.READERS`. 그 기능이 꺼져 있으면 문서가 잠겨(ADR 0108) 읽을 일이
    없다."""
    from functools import partial

    from rra.domain.models.budget import DOC_KIND, BudgetSettings
    from rra.domain.models.final_report_settings import FinalReportSettings
    from rra.domain.models.project import DocKind
    from rra.domain.rules import report_share
    from rra.domain.rules.budget_share import share_items

    out = {}
    budget = parts.feature_config("budget", BudgetSettings)
    if budget.enabled:
        out[DOC_KIND] = partial(share_items, settings=budget)
    report = parts.feature_config("final_report", FinalReportSettings)
    if report.enabled:
        out[DocKind.FINAL_REPORT] = partial(report_share.share_items, layout=report.layout)
    return out
