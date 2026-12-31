"""의존성 조립. 전 계층을 아는 유일한 모듈.

여기에는 build_* (포트 ↔ 어댑터 연결)만 둔다. 설정 읽기·병합은 rra/config_loader.py,
진단 로직은 application/usecases/diagnostics.py. 이 모듈은 로더 결과를 받아 객체를 만들 뿐이다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from rra.adapters import system
from rra.config_loader import (
    CREDENTIALS,
    DEFAULT_STAGE,
    KEYED_SOURCES,
    MissingCredential,
    allowed_domains,
    api_config,
    auth_config,
    backup_tier,
    compose_policy,
    credential_status,
    data_location,
    data_locations,
    data_path,
    figures_config,
    input_limits,
    institutions,
    keyword_rule,
    korail_web_config,
    lint_rules,
    llm_budget,
    llm_config,
    llm_fallback,
    llm_key_present,
    llm_prices,
    molit_config,
    overlap_candidates,
    own_unit,
    periodical_image_config,
    photos_config,
    pipeline_config,
    policy_suggest_config,
    public_ip_config,
    read_config,
    recommend_policy,
    relevance_floor,
    render_slots,
    render_template_path,
    require_credentials,
    rerank_rule,
    resolve_data_dir,
    retention_days,
    retrieval_mix,
    review_policy,
    rnd_notice_config,
    runs_config,
    same_judgment_config,
    section_checklists,
    security_config,
    series_rule,
    served_model_aliases,
    source_config,
    source_ip_policy,
    strategy_catalog,
    technique_catalog,
    usability_config,
    vision_config,
    wait_total_seconds,
)
from rra.settings import Settings, load_settings

__all__ = [
    # 재수출 — 진입점은 composition 만 import 한다
    "CREDENTIALS",
    "KEYED_SOURCES",
    "LOCAL_USER",
    "MissingCredential",
    "SOURCE_NAMES",
    "Settings",
    "credential_status",
    "data_locations",
    "data_path",
    "resolve_data_dir",
    "institutions",
    "keyword_rule",
    "relevance_floor",
    "lint_rules",
    "llm_config",
    "load_settings",
    "own_unit",
    "read_config",
    "strategy_catalog",
    "usability_config",
    # 조립
    "build_alio_catalog",
    "build_alio_catalog_fetcher",
    "build_alio_source",
    "build_alio_summary_source",
    "build_available_sources",
    "build_kipris_source",
    "build_korail_web_crawler",
    "build_korail_web_source",
    "build_molit_source",
    "build_notice_match",
    "build_rnd_notice_crawler",
    "build_rnd_notice_source",
    "build_g2b_source",
    "build_bai_crawler",
    "build_bai_source",
    "build_mofe_source",
    "build_datago_source",
    "build_strategy_drafter",
    "build_own_docs_source",
    "build_own_projects_source",
    "build_api",
    "build_assistant",
    "build_briefer",
    "build_comparer",
    "build_differentiator",
    "build_embedding",
    "build_eval",
    "build_generate",
    "build_ingest",
    "build_list_missing",
    "build_llm",
    "build_llm_check",
    "build_llm_check_client",
    "build_llm_health",
    "build_llm_status",
    "build_local_llm_probe",
    "build_ops_check",
    "build_ops_status",
    "build_tunnel_probe",
    "build_ntis_insights",
    "build_ntis_report_source",
    "build_ntis_source",
    "build_openalex_source",
    "build_policy_suggest",
    "build_local_reviewer",
    "build_reclassify",
    "build_precheck",
    "build_prompt_library",
    "build_purge_runs",
    "build_renderer",
    "build_reranker",
    "build_table_source",
    "build_extract_facts",
    "build_term_candidates",
    "build_outliner",
    "build_clarifier",
    "build_argon_first",
    "build_policy_cards",
    "build_section_questioner",
    "build_repository",
    "build_run_manager",
    "build_scienceon_source",
    "build_served_model_check",
    "build_sources",
    "build_sources_check",
    "build_structurer",
    "build_usage_report",
    "sandbox_limits",
]

LOCAL_USER = "local"  # stdio·CLI: 프로세스 소유자 = 사용자. 다중 사용자는 Step 10 (REST 인증)
logger = logging.getLogger("rra.composition")
_RERANKERS: dict[str, Any] = {}  # 모델 경로 → 인스턴스 (한 프로세스에 한 번만 올린다)


# ── 임베딩·저장소·프롬프트·LLM ──────────────────────────────
def build_embedding(settings: Settings | None = None):
    """EmbeddingPort 구현체. config/llm.yaml 의 embedding 섹션을 따른다."""
    from rra.adapters.embedding import SentenceTransformerEmbedding

    settings = settings or load_settings()
    cfg = read_config("llm.yaml", settings).get("embedding") or {}
    return SentenceTransformerEmbedding(
        cfg.get("model", "intfloat/multilingual-e5-base"),
        device=cfg.get("device"),
        batch_size=int(cfg.get("batch_size", 32)),
        local_files_only=bool(cfg.get("local_files_only", False)),
    )


def build_repository(embedding, settings: Settings | None = None):
    """DocumentRepository 구현체. 상한값은 config/security.yaml 에서 주입한다."""
    from rra.adapters.persistence import SQLiteDocumentRepository

    settings = settings or load_settings()
    return SQLiteDocumentRepository(
        data_location(settings, "db"),
        embedding,
        max_query_chars=int(input_limits(settings).get("query_max_chars", 500)),
    )


def build_db_maintenance(settings: Settings | None = None, *, repo=None):
    """DB 유지보수 유스케이스 (재색인, 백업). repo 를 주면 그대로 쓴다(테스트용)."""
    from rra.adapters.backup import BackupFiles, BackupShelf
    from rra.application.usecases.maintain_db import BackupDatabase, ReindexDocuments

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    photos = build_photo_store(settings)
    sweep = build_photo_sweep(settings, store=photos)
    return ReindexDocuments(repo), BackupDatabase(
        repo,
        shelf=BackupShelf(clock=system.utc_now),  # 사본 옆 파일·사진 창고·보관 정리 (ADR 0139)
        clock=system.local_now,
        extra_files=[*_korail_web_backup_files(settings), *_form_template_backup_files(settings)],
        photos=photos,  # 현황 사진(ADR 0086): 창고 photos/ + 사본별 목록
        before=sweep,  # 백업 전에 보관함 72시간 정리
        runs=build_run_archive(settings),  # run 폴더 묶음 <stem>.runs.tar.gz (ADR 0087)
        # 알림 폴더 묶음 <stem>.notifications.tar.gz — 알림함·알림 설정 (ADR 0093)
        notifications=build_notifications_archive(settings),
        # 기능 데이터 묶음 <stem>.<이름>.tar.gz — 오류·건의 접수·기한 알림 기록 (ADR 0102)
        feature_archives=build_feature_archives(settings),
        files=BackupFiles(),  # 한 번에 하나·끝까지 된 것만 제 이름 (ADR 0129)
    )


def build_run_archive(settings: Settings | None = None):
    """run 폴더 묶음 (ADR 0087) — settings.runs_dir(상대면 cwd 기준, `data/…` 만 데이터 폴더로)를
    tar.gz 로. 풀기 상한은 security.yaml backup_limits."""
    from rra.adapters.runs.archive import TarRunArchive

    settings = settings or load_settings()
    limits = security_config(settings).get("backup_limits") or {}
    root = data_path(settings, settings.runs_dir, only_prefixed=True).absolute()
    return TarRunArchive(
        root,
        max_bytes=int(limits.get("restore_max_mb", 4096)) << 20,
        max_files=int(limits.get("restore_max_files", 200_000)),
    )


def build_db_restore(settings: Settings | None = None):
    """`rra db restore` (ADR 0087) — 사본 하나를 빈 폴더에 DB·run 폴더·사진으로 되살린다.
    운영 데이터·임베딩 모델은 쓰지 않는다."""
    from rra.adapters.persistence.restore import FileBackupRestore
    from rra.application.usecases.maintain_db import RestoreBackup

    settings = settings or load_settings()
    return RestoreBackup(
        FileBackupRestore(),
        build_run_archive(settings),
        notifications=build_notifications_archive(settings),
        feature_archives=build_feature_archives(settings),
    )


def build_strategy_promote():
    """`rra strategy promote` — 전략체계 초안을 확정 파일로 (사람만 실행한다)."""
    from rra.adapters.strategy import StrategyFiles
    from rra.application.usecases.strategy_catalog import PromoteStrategy

    return PromoteStrategy(StrategyFiles(), system.local_now)


def build_reclassify(settings: Settings | None = None, *, repo=None):
    """자료 분류 이주 (`rra db reclassify`, ADR 0040). 임베딩을 쓰지 않는다."""
    from rra.application.usecases.reclassify_documents import ReclassifyDocuments

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    return ReclassifyDocuments(repo)


def _form_template_backup_files(settings: Settings) -> list[Path]:
    """`rra db backup` 이 DB 사본 옆에 함께 두는 양식 원본(`data/templates/*.hwpx`) — 저장소에 없는
    파일이라 잃으면 양식 채움 방식으로 내보낼 수 없다(2026-11 재설치 때 그랬다). 사본 이름은
    `<DB 사본 stem>.templates.<파일명>` 이고 DB 사본과 함께 보관·정리된다."""
    root = data_location(settings, "form_templates")
    return sorted(p for p in root.glob("*.hwpx") if p.is_file()) if root.is_dir() else []


def _korail_web_backup_files(settings: Settings) -> list[Path]:
    """`rra db backup` 이 DB 사본 옆에 함께 두는 스냅샷 기록 — index.json + 최신 manifest.jsonl.
    내려받은 파일 본체는 백업하지 않는다(다시 받을 수 있다)."""
    from rra.adapters.sources.korail_web.snapshot import INDEX, latest_snapshot

    root = _korail_web_root(settings, korail_web_config(settings))
    out = [p for p in [root / INDEX] if p.is_file()]
    snap = latest_snapshot(root)
    if snap is not None:
        out.append(snap.manifest)
    return out


def build_prompt_library(settings: Settings | None = None):
    """PromptLibraryPort 구현체. config/prompts/ 가 있으면 패키지 기본 프롬프트를 덮어쓴다."""
    from rra.adapters.llm import FilePromptLibrary

    settings = settings or load_settings()
    override = Path(settings.config_dir) / "prompts"
    return FilePromptLibrary(override if override.is_dir() else None)


class LLMUnavailable(RuntimeError):
    """이 단계의 LLM 을 만들 수 없다 (키 없음 등). 메시지에 변수 이름만, 값 없음."""


def llm_available(settings: Settings, *, stage: str = DEFAULT_STAGE) -> bool:
    """단계의 provider 키가 있는지(없으면 검토 건너뜀 등). 네트워크 접속은 하지 않는다."""
    try:
        return llm_key_present(settings, llm_config(settings, stage))
    except (KeyError, ValueError):
        return False


def build_llm(
    settings: Settings | None = None,
    *,
    stage: str = DEFAULT_STAGE,
    provider: str | None = None,
    backup: bool = False,
):
    """LLMPort 구현체. 단계별 model·max_tokens 에 바인딩된 인스턴스를 돌려준다.

    backup: 그 단계를 대신할 모델(stages.<단계>.backup_tier, ADR 0146).

    보안 H: provider 가 로컬인데 base_url 이 루프백이 아니면 여기서 예외가 나며 기동하지 않는다.
    보안 C: 원격 provider(gemini·openai)는 base_url 호스트가 allowed_domains 에 있어야 한다.
    보안 D: 키는 provider 별 Settings 필드(SecretStr)에서만. 없으면 LLMUnavailable (변수 이름만).
    """
    from rra.adapters.llm import OpenAICompatLLM

    settings = settings or load_settings()
    llm = _build_openai_compat(
        OpenAICompatLLM, settings, stage=stage, provider=provider, backup=backup
    )
    if llm.provider == "gemini":  # 일일 전체 호출 상한 (레인 A) — 모든 gemini 단계가 같은 카운터
        budget = build_review_budget(settings)
        if budget is not None:
            from rra.adapters.llm.daily_budget import BudgetedLLM

            llm = BudgetedLLM(llm, budget, stage=stage)
    return llm


_BUDGETS: dict[tuple[str, int], Any] = {}


def build_review_budget(settings: Settings | None = None):
    """외부 LLM 일일 예산 카운터(FileDailyBudget). limit 0 이면 None(상한 없음). 같은 경로·상한은
    프로세스 안에서 하나를 공유한다."""
    from rra.adapters.llm.daily_budget import FileDailyBudget

    settings = settings or load_settings()
    cfg = llm_budget(settings)
    if cfg["limit"] <= 0:
        return None
    key = (str(cfg["path"]), cfg["limit"])
    if key not in _BUDGETS:
        _BUDGETS[key] = FileDailyBudget(cfg["path"], cfg["limit"])
    return _BUDGETS[key]


_LLM_STATUS: dict[str, Any] = {}


def build_backup(settings: Settings, stage: str) -> dict[str, Any]:
    """이름표를 나눈 단계의 자리 이름과 대신할 모델(ADR 0146) — `ArgonFirst`·`MakeFigures` 의
    tier·backup·backup_model·backup_tier 인자. backup_tier 가 없으면 이름표 칸만."""
    out: dict[str, Any] = {"tier": llm_config(settings, stage)["tier"]}
    if out["tier"] is None or backup_tier(settings, stage) is None:
        return out
    cfg = llm_config(settings, stage, backup=True)
    return {
        **out,
        "backup": build_llm(settings, stage=stage, backup=True),
        "backup_model": str(cfg["served_model"] or cfg["model"]),
        "backup_tier": cfg["tier"],
    }


def build_llm_status(settings: Settings | None = None):
    """LLMStatusPort — 원격 LLM 연결 상태 파일(<data_dir>/cache/llm_status.json, ADR 0055).
    같은 경로는 프로세스 안에서 하나를 공유한다. 가짜 모드는 파일 대신
    RRA_FAKE_GEMINI_STATUS(기본 없음)."""
    settings = settings or load_settings()
    if settings.fake_llm:
        from rra.adapters.fake import FakeLLMStatus

        return FakeLLMStatus()
    from rra.adapters.llm.status_file import FileLLMStatus

    path = data_location(settings, "llm_status")
    key = str(path)
    if key not in _LLM_STATUS:
        _LLM_STATUS[key] = FileLLMStatus(path)
    return _LLM_STATUS[key]


def build_llm_health(settings: Settings | None = None):
    """/healthz `llm` 값을 만드는 함수 — {gemini: ok|key_invalid|quota|unavailable|unknown, since}.
    열거값·시각만(인증 없는 공개 경로, domain/rules/llm_status.public_view)."""
    from rra.config_loader import model_labels
    from rra.domain.rules.llm_status import public_view

    settings = settings or load_settings()
    status = build_llm_status(settings)
    # 화면이 보일 외부 모델 이름(llm.yaml providers.gemini.models 의 label) — 모델이 바뀌어도 화면
    # 문구를 고치지 않게 여기서 내려 준다 (ADR 0084). 이름표가 없으면 칸을 싣지 않는다
    labels = model_labels(settings)

    def health() -> dict[str, Any]:
        out = dict(public_view(status.snapshot("gemini")))
        if labels:
            out["models"] = dict(labels)
        return out

    return health


def build_llm_check_client(
    settings: Settings | None = None,
    *,
    stage: str = DEFAULT_STAGE,
    provider: str | None = None,
    read_timeout: float | None = None,
    attempts: int = 1,
):
    """`rra llm-check` 전용 LLM 클라이언트 — 읽기 제한을 인자로(기본 로컬 120초·Argon 은 llm.yaml
    timeout.read), 재시도 없음(멈춤 금지, 계약 healthz-status.md §3). 그 밖은 build_llm 과 같다
    (gemini 는 일일 예산 카운터를 거친다)."""
    from rra.adapters.llm import OpenAICompatLLM

    settings = settings or load_settings()
    llm = _build_openai_compat(
        OpenAICompatLLM,
        settings,
        stage=stage,
        provider=provider,
        read_timeout=read_timeout,
        attempts=attempts,
    )
    if llm.provider == "gemini":
        budget = build_review_budget(settings)
        if budget is not None:
            from rra.adapters.llm.daily_budget import BudgetedLLM

            llm = BudgetedLLM(llm, budget, stage=stage)
    return llm


def build_llm_check(
    settings: Settings | None = None,
    *,
    stage: str = DEFAULT_STAGE,
    provider: str | None = None,
    read_timeout: float | None = None,
    served_check: bool = True,
):
    """`rra llm-check` 유스케이스(usecases/llm_check.LlmCheck) — 읽기 제한(없으면 로컬 120초·Argon
    llm.yaml timeout.read) 재시도 없이 1회, 로컬이면 결과를 운영 상태 파일(llm_local)에 적는다.
    cli.py 의 cmd_llm_check 가 build_llm 대신 이것을 쓴다(통합 때 메인이 연결)."""
    from rra.application.usecases.llm_check import LlmCheck, default_timeout

    settings = settings or load_settings()
    cfg = llm_config(settings, stage, provider=provider)
    timeout = read_timeout if read_timeout is not None else default_timeout(cfg["provider"])
    llm = build_llm_check_client(
        settings, stage=stage, provider=provider, read_timeout=timeout, attempts=1
    )
    check = (
        build_served_model_check(settings, llm, stage=stage, provider=provider)
        if served_check
        else None
    )
    return LlmCheck(
        llm, provider=cfg["provider"], status=build_ops_status(settings), served_check=check
    )


_OPS_STATUS: dict[str, Any] = {}


def build_ops_status(settings: Settings | None = None):
    """OpsStatusPort·OpsStatusWriterPort — 운영 상태 파일(<data_dir>/cache/ops_status.json, 계약
    healthz-status.md). 같은 경로는 프로세스 안에서 하나를 공유한다. `/healthz` 는 이것을
    `entrypoints/api/health_view.with_ops` 로 읽는다(통합 때 build_api 에 ops_status= 로 연결)."""
    from rra.adapters.deploy.ops_status import FileOpsStatus

    settings = settings or load_settings()
    path = data_location(settings, "ops_status")
    key = str(path)
    if key not in _OPS_STATUS:
        _OPS_STATUS[key] = FileOpsStatus(path)
    return _OPS_STATUS[key]


def build_tunnel_probe(settings: Settings | None = None):
    """TunnelProbePort — tailscale 명령(config/api.yaml ops.tailscale_bin). 없으면 None(unknown)."""
    from rra.adapters.deploy.tunnel_status import TailscaleProbe

    settings = settings or load_settings()
    probe = TailscaleProbe(api_config(settings)["ops"]["tailscale_bin"])
    return probe if probe.available else None


def build_local_llm_probe(settings: Settings | None = None):
    """LocalLlmProbePort — 로컬 작성 모델 서버(providers.mlx.base_url) GET /v1/models, 5초."""
    from rra.adapters.llm.local_status import LocalLlmProbe

    settings = settings or load_settings()
    return LocalLlmProbe(llm_config(settings, DEFAULT_STAGE, provider="mlx")["base_url"])


def build_ops_check(settings: Settings | None = None):
    """`rra ops check` 유스케이스 — 터널·로컬 모델 점검 1회 → 상태 파일."""
    from rra.application.usecases.ops_check import OpsCheck

    settings = settings or load_settings()
    return OpsCheck(
        status=build_ops_status(settings),
        local=build_local_llm_probe(settings),
        tunnel=build_tunnel_probe(settings),
    )


# ── 로그인 (레인 A) ─────────────────────────────────────
def build_auth_store(settings: Settings | None = None):
    """AuthStorePort 구현체 — <data_dir>/auth (config/auth.yaml store_dir)."""
    from rra.adapters.auth import FileAuthStore

    settings = settings or load_settings()
    return FileAuthStore(auth_config(settings)["store_dir"])


def build_roster_reader(settings: Settings | None = None):
    """사번 명부 파일(xlsx·csv) 읽기 — 샌드박스 한도는 security.yaml file_limits."""
    from rra.adapters.auth import RosterReader

    settings = settings or load_settings()
    return RosterReader(sandbox_limits(settings))


def build_staff_importer(settings: Settings | None = None, *, store=None):
    """사번 일괄 등록 유스케이스 (A2)."""
    from rra.application.usecases.import_staff import ImportStaff

    settings = settings or load_settings()
    return ImportStaff(store or build_auth_store(settings))


def build_login(settings: Settings | None = None, *, store=None):
    """로그인 유스케이스 — 잠금 정책은 auth.yaml lockout."""
    from rra.application.usecases.login import Login
    from rra.domain.rules.auth_policy import LockoutPolicy, LoginGuard

    settings = settings or load_settings()
    cfg = auth_config(settings)
    known = {k: v for k, v in cfg["lockout"].items() if k in LockoutPolicy.__dataclass_fields__}
    return Login(
        store or build_auth_store(settings),
        clock=system.unix_time,
        guard=LoginGuard(LockoutPolicy(**known)),
    )


def public_repository(repo):
    """공용 계정용 — visibility=internal 을 뺀 저장소 (application/services/scoped_repository)."""
    from rra.application.services.scoped_repository import PublicOnlyRepository

    return PublicOnlyRepository(repo)


def _build_openai_compat(
    cls,
    settings: Settings | None,
    *,
    stage: str,
    provider: str | None,
    read_timeout: float | None = None,
    attempts: int | None = None,
    backup: bool = False,
    **extra,
):
    """OpenAI 호환 어댑터 공용 조립 — 텍스트(build_llm)·이미지(build_vision_reader). 원격 provider
    는
    provider 별 공유 호출 제한기(rate)를 붙인다 (프로세스 내, adapters/llm/rate_limiter)."""
    import httpx

    from rra.adapters.llm import RetryPolicy
    from rra.adapters.llm.rate_limiter import limiter_for

    settings = settings or load_settings()
    cfg = llm_config(settings, stage, provider=provider, backup=backup)
    if not llm_key_present(settings, cfg):
        env = f"RRA_{cfg['api_key_field'].upper()}"
        raise LLMUnavailable(f"provider={cfg['provider']} 의 키가 .env 에 없습니다: {env}")
    key = (
        getattr(settings, cfg["api_key_field"]).get_secret_value() if cfg["api_key_field"] else None
    )
    limiter = None
    if cfg.get("rate"):  # 동시 실행·분당 상한은 provider 가 함께, 429 멈춤은 모델마다 (ADR 0146)
        limiter = limiter_for(cfg["provider"], **cfg["rate"]).for_model(cfg["model"])
    # Argon 연결 상태(ADR 0055) — gemini 호출 결과만 기록한다 (로컬 mlx 는 기록하지 않는다)
    status = build_llm_status(settings) if cfg["provider"] == "gemini" else None
    timeout = dict(cfg["timeout"])
    if read_timeout is not None:  # rra llm-check --timeout (계약 healthz-status.md §3)
        timeout["read"] = float(read_timeout)
    retry = dict(cfg["retry"])
    if attempts is not None:
        retry["attempts"] = max(1, int(attempts))
    return cls(
        cfg["base_url"],
        cfg["model"],
        provider=cfg["provider"],
        api_key=key,
        allowed_hosts=allowed_domains(settings),
        reasoning_effort=cfg["reasoning_effort"],
        system_role=cfg["system_role"],
        stop=cfg["stop"],
        max_tokens=cfg["max_tokens"],
        max_tokens_cap=cfg["max_tokens_cap"],
        prompt_max_chars=cfg["prompt_max_chars"],
        temperature=cfg["temperature"],
        json_mode=cfg["json_mode"],
        timeout=httpx.Timeout(**timeout),
        retry=RetryPolicy(**retry),
        limiter=limiter,
        stage=stage,
        status=status,
        # 로컬 첫 요청(모델 적재) 읽기 제한 — 어댑터가 로컬 provider 일 때만 쓴다
        first_request_timeout=cfg.get("first_request_timeout"),
        # 단계별 대기 상한 — 원격 provider 만 (어댑터가 로컬이면 무시한다, ADR 0089)
        stall_seconds=(cfg.get("wait") or {}).get("seconds"),
        stall_retries=int((cfg.get("wait") or {}).get("retries", 1)),
        max_tokens_factor=cfg["max_tokens_factor"],
        cache_write=cfg["cache_write"],
        # 바로 뒤에 대신할 모델이 있는 자리만 — 429 면 기다리지 않고 넘긴다 (ADR 0146)
        hand_over_on_429=not backup and backup_tier(settings, stage) is not None,
        **extra,
    )


# ── 이미지 판독 (P3) ───────────────────────────────────────
def build_vision_reader(settings: Settings | None = None):
    """VisionReaderPort (stage=vision, 기본 gemini). 키가 없으면 LLMUnavailable."""
    from rra.adapters.llm.vision_reader import OpenAICompatVisionReader

    settings = settings or load_settings()
    vcfg = vision_config(settings)
    return _build_openai_compat(
        OpenAICompatVisionReader,
        settings,
        stage="vision",
        provider=None,
        max_image_bytes=vcfg["image_max_bytes"],
    )


def build_vision_ocr(settings: Settings | None = None):
    """OcrPort — macOS Vision (격리 자식). 엔진이 없으면 None 을 돌려주고 파이프라인은
    'OCR 없음' 으로 간다."""
    from dataclasses import replace

    from rra.adapters.vision import MacVisionOcr, ocr_available

    settings = settings or load_settings()
    if not ocr_available():
        return None
    ocr_cfg = vision_config(settings)["ocr"]
    limits = replace(sandbox_limits(settings), timeout_sec=ocr_cfg["timeout_sec"])
    return MacVisionOcr(
        limits=limits,
        languages=tuple(ocr_cfg["languages"]),
        max_bytes=ocr_cfg["max_bytes"],
        max_pixels=ocr_cfg["max_pixels"],
    )


def build_vision_store(settings: Settings | None = None):
    from rra.adapters.vision import FileVisionStore

    settings = settings or load_settings()
    return FileVisionStore(Path(vision_config(settings)["store_dir"]))


def build_vision_snapshot(settings: Settings | None = None, *, snapshot: str | None = None):
    from rra.adapters.vision import SnapshotImages

    settings = settings or load_settings()
    vcfg = vision_config(settings)
    return SnapshotImages(
        Path(vcfg["snapshots_dir"]),
        snapshot,
        max_bytes=int(vcfg["filter"].get("max_bytes", 15728640)),
    )


def build_extract_attachment_images(
    settings: Settings | None = None, *, snapshot: str | None = None
):
    """첨부 속 내장 이미지 추출(`rra vision extract`) — 격리 자식, 같은 해시 하나,
    attachment_images.jsonl 에 기록."""
    from rra.adapters.vision import ExtractAttachmentImages

    settings = settings or load_settings()
    acfg = vision_config(settings)["attachments"]
    return ExtractAttachmentImages(
        build_vision_snapshot(settings, snapshot=snapshot),
        sandbox_limits(settings),
        formats=frozenset(acfg["formats"]),
        max_images_per_file=acfg["max_images_per_file"],
        max_image_bytes=acfg["max_image_bytes"],
        min_pixels=acfg["min_pixels"],
    )


def build_read_images(
    settings: Settings | None = None,
    *,
    snapshot: str | None = None,
    cap: int | None = None,
    with_reader: bool = True,
    reader=None,
    ocr=None,
    store=None,
):
    """ReadImages 유스케이스. 판독기 키가 없으면 OCR 만 (reader=None). with_reader=False 는
    dry-run·시험용."""
    from rra.application.usecases.read_images import ReadImages
    from rra.domain.rules.image_filter import ImageFilterConfig
    from rra.domain.rules.photo_filter import PhotoRule
    from rra.domain.rules.vision_plan import group_keywords

    settings = settings or load_settings()
    vcfg = vision_config(settings)
    if reader is None and with_reader:
        try:
            reader = build_vision_reader(settings)
        except LLMUnavailable:
            reader = None
    if ocr is None:
        ocr = build_vision_ocr(settings)
    prompts = build_prompt_library(settings)
    stage = llm_config(settings, "vision")
    return ReadImages(
        build_vision_snapshot(settings, snapshot=snapshot),
        store or build_vision_store(settings),
        ocr=ocr,
        reader=reader,
        now=system.utc_now,
        prompt=prompts.vision(),
        system=prompts.system(),
        filter_config=ImageFilterConfig.from_dict(vcfg["filter"]),
        cap=cap if cap is not None else vcfg["cap"],
        keywords=group_keywords(vcfg["order_keywords"]),
        max_tokens=stage["max_tokens"],
        photo_rule=PhotoRule.from_dict(vcfg.get("photo")),
        concurrency=vcfg.get("concurrency", 1),
    )


def build_ingest_image_readings(
    settings: Settings | None = None, *, snapshot: str | None = None, repo=None, store=None
):
    """판독 캐시 → DB 적재 (Argon 호출 없음). repo 를 주면 그대로 쓴다(테스트용)."""
    from rra.application.usecases.ingest_image_readings import IngestImageReadings

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    reader = build_read_images(settings, snapshot=snapshot, with_reader=False, store=store)
    return IngestImageReadings(reader, repo)


# ── 표 사실(P2-8)·용어 후보(P2-9) ──────────────────────────
TABLE_SOURCES = ("korail_web", "molit", "vision")


def build_table_source(
    settings: Settings | None = None,
    *,
    source: str,
    snapshot: str | None = None,
    repo=None,
    store=None,
):
    """TableSourcePort — korail_web(스냅샷 첨부 xlsx·xls·pdf), molit(DB 문서 본문), vision(판독
    캐시 표)."""
    from rra.adapters.tables import DocumentTables, SnapshotTables, VisionTables

    settings = settings or load_settings()
    if source == "korail_web":
        return SnapshotTables(
            _korail_web_root(settings, korail_web_config(settings)),
            limits=sandbox_limits(settings),
            snapshot=snapshot,
        )
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    if source == "vision":
        return VisionTables(store or build_vision_store(settings), repo)
    if source == "molit":
        return DocumentTables(repo, source="molit")
    raise KeyError(f"표 자료원은 {', '.join(TABLE_SOURCES)} 중 하나: {source!r}")


def build_extract_facts(
    settings: Settings | None = None,
    *,
    source: str,
    snapshot: str | None = None,
    repo=None,
    store=None,
):
    """표 → 사실 적재 유스케이스. repo 를 주면 그대로 쓴다(테스트용)."""
    from rra.application.usecases.extract_facts import ExtractTableFacts

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    table_source = build_table_source(
        settings, source=source, snapshot=snapshot, repo=repo, store=store
    )
    return ExtractTableFacts(table_source, repo, repo)


def build_idf(settings: Settings | None = None, *, repo=None):
    """`rra db idf` — 말뭉치 IDF 표 만들기 (ADR 0059). (유스케이스, 캐시 경로). DB 는 읽기만."""
    from rra.adapters.terms import JsonIdfCache
    from rra.application.usecases.build_idf import BuildIdf
    from rra.config_loader import idf_weighting_rule

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    path = data_location(settings, "idf_cache")
    return BuildIdf(repo, JsonIdfCache(path), rule=idf_weighting_rule(settings)), path


def build_idf_weights(settings: Settings | None = None):
    """캐시된 IDF 표 (없으면 None = 가중 없음). 스위치 idf_weighting 일 때만 precheck 에 넘긴다."""
    from rra.adapters.terms import JsonIdfCache
    from rra.application.usecases.build_idf import load_idf

    settings = settings or load_settings()
    return load_idf(JsonIdfCache(data_location(settings, "idf_cache")))


def build_terms_review(
    settings: Settings | None = None,
    *,
    review_path: str | Path | None = None,
    candidates_dir: str | Path | None = None,
):
    """`rra terms review` — 후보 yaml 두 개 → 검토표 + overlap.yaml synonyms.candidates 구역
    (ADR 0059).
    스위치 `synonyms.enabled` 는 건드리지 않는다."""
    from rra.adapters.terms import TermsReviewFiles, YamlTermCandidatesReader
    from rra.application.usecases.terms_review import TermsReview
    from rra.config_loader import synonym_config

    settings = settings or load_settings()
    config_dir = Path(settings.config_dir)
    out = Path(review_path) if review_path else Path("docs") / "review" / "terms-review.md"
    return TermsReview(
        YamlTermCandidatesReader(Path(candidates_dir) if candidates_dir else config_dir),
        TermsReviewFiles(out, config_dir / "overlap.yaml"),
        keyword_rule(settings),
        config=synonym_config(settings),
        today=system.today,
    )


def build_facet_splitter(settings: Settings | None = None, *, local_llm=None, local_slot=None):
    """② 4축 분해(FacetSplitter, ADR 0059) — 로컬 모델(overlap.yaml facets.local_stage, 기본
    clarify)
    우선, 없으면 규칙만. Argon 은 쓰지 않는다. local_llm 을 주면(테스트) 그것을 로컬 자리로."""
    from rra.application.usecases.facet_split import FacetSplitter
    from rra.config_loader import facets_config

    settings = settings or load_settings()
    local = local_llm
    if local is None:
        stage = facets_config(settings)["local_stage"]
        try:
            local = build_llm(settings, stage=stage)
        except (LLMUnavailable, KeyError, ValueError):
            local = None
    return FacetSplitter(local=local, keyword_rule=keyword_rule(settings), local_slot=local_slot)


def apply_overlap_switches(
    precheck, settings: Settings | None = None, *, local_llm=None, local_slot=None, switches=None
):
    """스위치(overlap.yaml facets·idf_weighting·synonyms, ADR 0059)를 이미 만든 PrecheckOverlap 에
    붙인다. 모두 false(기본)면 아무것도 바꾸지 않는다. build_api 는 통합 때
    `precheck = apply_overlap_switches(
    precheck, settings, local_slot=slot)` 한 줄을 붙인다(PR 본문). 측정 도구는 switches 를 직접
    준다."""
    from rra.config_loader import idf_weighting_rule, load_overlap_switches

    settings = settings or load_settings()
    sw = switches or load_overlap_switches(settings)
    precheck.switches = sw
    if sw.facets:
        precheck.facet_split = build_facet_splitter(
            settings, local_llm=local_llm, local_slot=local_slot
        )
        if getattr(precheck, "same_judge", None) is not None:
            precheck.same_judge.facets = True
    if sw.idf_weighting:
        precheck.idf = build_idf_weights(settings)
        precheck.idf_rule = idf_weighting_rule(settings)
    return precheck


def build_term_candidates(settings: Settings | None = None, *, repo=None):
    """용어 후보 유스케이스 + YAML 쓰기 함수. 후보 파일만 적는다 (overlap.yaml 은 건드리지
    않는다)."""
    from rra.adapters.terms import write_candidates
    from rra.application.usecases.term_candidates import ExtractTermCandidates

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    extract = ExtractTermCandidates(repo, keyword_rule(settings), today=system.today)
    return extract, write_candidates


def build_reviewer(settings: Settings | None = None, *, llm=None, pipeline=None):
    """검토 유스케이스(ReviewDraft). review 단계 LLM(gemini) 키가 없으면 None → 검토 건너뜀.
    Q5 체크리스트(config/templates/section_checklists.yaml)·additions(pipeline.additions)를
    넣는다."""
    from rra.application.usecases.review_draft import ReviewDraft

    settings = settings or load_settings()
    if llm is None:
        if not llm_available(settings, stage="review"):
            return None
        llm = build_llm(settings, stage="review")
    cfg = llm_config(settings, "review")
    policy = review_policy(settings)
    pipeline = pipeline or pipeline_config(settings)
    return ReviewDraft(
        llm,
        build_prompt_library(settings),
        lint_rules(settings),
        strategy=strategy_catalog(settings),
        include_internal=policy["include_internal"],
        prompt_max_chars=cfg["prompt_max_chars"],
        provider=cfg["provider"],
        model=cfg["served_model"] or cfg["model"],
        support=usability_config(settings).evidence_support,
        checklists=section_checklists(settings),
        additions=pipeline.additions,
        # 검토 한 번 전체의 상한(llm.yaml wait_total_seconds, ADR 0089) — 나눠 보내도 합쳐서
        deadline_seconds=wait_total_seconds(settings),
    )


def build_reranker(settings: Settings | None = None):
    """Q8 RerankerPort 구현체(CrossEncoderReranker) — llm.yaml reranker 섹션. 모델 폴더가 없으면
    경고만 남기고 None(reranker 없이 진행). 같은 경로는 한 프로세스에 한 번만 올린다."""
    from rra.adapters.reranking import CrossEncoderReranker, RerankerUnavailable

    settings = settings or load_settings()
    cfg = read_config("llm.yaml", settings).get("reranker") or {}
    path = str(cfg.get("model") or "~/models/bge-reranker-v2-m3")
    if path in _RERANKERS:
        return _RERANKERS[path]
    try:
        reranker = CrossEncoderReranker(
            path,
            max_length=int(cfg.get("max_length", 512)),
            device=cfg.get("device") or None,
            batch_size=int(cfg.get("batch_size", 16)),
        )
    except RerankerUnavailable as exc:
        logger.warning("reranker.unavailable reason=%s", type(exc).__name__)
        return None
    _RERANKERS[path] = reranker
    return reranker


def build_outliner(settings: Settings | None = None, *, llm=None):
    """Q2 섹션 설계도 유스케이스(OutlineSections) — outline 단계(로컬 모델)."""
    from rra.application.usecases.outline import OutlineSections

    settings = settings or load_settings()
    rules = lint_rules(settings)
    return OutlineSections(
        llm if llm is not None else build_llm(settings, stage="outline"),
        build_prompt_library(settings),
        list(rules.order),
        dict(rules.titles),
    )


def build_bench(settings: Settings | None = None, *, label: str, repo=None, llm=None):
    """로컬 작성 모델 벤치 (`rra llm-bench`). 현재 compose 단계 설정(프로필)으로 돈다."""
    from rra.adapters.llm.server_stats import server_rss_mb
    from rra.application.usecases.bench import BenchGenerate

    settings = settings or load_settings()
    cfg = llm_config(settings, "compose")
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    if llm is None:
        llm = build_llm(settings, stage="compose")
    return BenchGenerate(
        build_generate(settings, repo=repo, llm=llm),
        label=label,
        now=system.local_now,
        model=cfg["served_model"] or cfg["model"],
        profile=cfg["profile"],
        context_length=cfg["context_length"],
        rss_sampler=server_rss_mb,
    )


class LivePrecheck:
    """[4] 측정용 ② — REST precheck 와 같은 순서: 실시간 검색 시작(또는 이어 쓰기)·최대 wait_seconds
    대기 → 유사과제 판정. 실시간 결과는 DB 에 들어간 뒤 판정·run 검색이 함께 본다."""

    def __init__(self, precheck, live, owner: str):
        self.precheck, self.live, self.owner = precheck, live, owner

    async def __call__(self, req):
        await self.live.prepare(self.owner, req)
        return await self.precheck(req)


def build_eval(
    settings: Settings | None = None,
    *,
    label: str,
    pipeline,
    runs_dir: Path | str,
    repo=None,
    llm=None,
    expected=None,
    final_review: bool = False,
    finalize: bool = False,
    concurrent: int = 1,
    local_check: bool | None = None,
    department: str | None = None,
):
    """초안 품질 강화 측정 유스케이스(`rra eval`, Q9) — 주어진 pipeline 구성으로 조립한 RunManager·
    precheck 로 골든셋을 돌린다. run 은 runs_dir 아래에 남는다(운영 runs/ 와 분리).

    [5] final_review·finalize: ⑤·⑥ 까지 측정(HWPX 는 adapters/rendering.hwpx_ok 로 검증).
    concurrent: N건씩 한꺼번에 제출. local_check: None 이면 llm.yaml compose.local_check,
    아니면 덮어쓴다."""
    from rra.adapters.llm.server_stats import server_rss_mb
    from rra.adapters.rendering.hwpx import hwpx_ok
    from rra.application.usecases.evaluate import DEFAULT_DEPARTMENT, EvaluateQuality

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    if llm is None:
        llm = build_llm(settings, stage="compose")
    reranker = build_reranker(settings) if pipeline.reranker else None
    # [4] 실시간 검색 — 운영 REST 와 같게: run 관리자와 ② precheck 가 한 인스턴스(세션)를 같이 쓴다
    live = build_live_search(settings, repo=repo)
    live = live if live.enabled else None
    manager = build_run_manager(
        settings, repo=repo, llm=llm, pipeline=pipeline, runs_dir=runs_dir, live_search=live
    )
    if local_check is not None:  # 측정 구성 B(끔)·C(켬) — 설정 파일을 고치지 않고 덮어쓴다
        for gen in (manager.generate, manager.generate_public):
            if gen is not None:
                gen.local_check = local_check
    compose_cfg = llm_config(settings, "compose")
    review_cfg = llm_config(settings, "review")
    precheck = build_precheck(settings, repo=repo, reranker=reranker, pipeline=pipeline)
    return EvaluateQuality(
        manager,
        LivePrecheck(precheck, live, LOCAL_USER) if live is not None else precheck,
        label=label,
        pipeline=pipeline.model_dump(),
        now=system.local_now,
        user=LOCAL_USER,
        model=compose_cfg["served_model"] or compose_cfg["model"],
        review_model=review_cfg["served_model"] or review_cfg["model"]
        if llm_available(settings, stage="review")
        else None,
        rss_sampler=server_rss_mb,
        reranker=reranker,
        keywords=keyword_rule(settings),
        expected=expected,
        final_review=final_review,
        finalize=finalize,
        department=department or DEFAULT_DEPARTMENT,
        verify_hwpx=hwpx_ok,
        concurrent=concurrent,
        config={
            "max_concurrent": runs_config(settings)["max_concurrent"]
            if manager.generate.writes_remotely
            else 1
        },
    )


def build_served_model_check(
    settings: Settings, llm, *, stage: str = DEFAULT_STAGE, provider: str | None = None
):
    """llm-check 진단 코루틴. served_model(llm.yaml) 이 서버 목록에 있는지 — 경고 문구 또는 None."""
    from rra.application.usecases.diagnostics import check_served_model

    served = llm_config(settings, stage, provider=provider).get("served_model")
    return check_served_model(llm, served, served_model_aliases(served))


# ── 아웃바운드 클라이언트 (보안 C) ─────────────────────────
def _guarded(settings: Settings, cfg: dict[str, Any], *, transport=None, resolver=None):
    import httpx

    from rra.adapters.sources import GuardedClient

    timeout = cfg.get("timeout") or {}
    return GuardedClient(
        allowed_domains(settings),
        timeout=httpx.Timeout(
            float(timeout.get("connect", 10)), read=float(timeout.get("read", 30))
        ),
        max_redirects=int(cfg.get("max_redirects", 3)),
        max_response_bytes=int(float(cfg.get("max_response_mb", 20)) * 1024 * 1024),
        rate_limit=float(cfg["rate_limit"]) if cfg.get("rate_limit") else None,
        max_requests=int(cfg["max_requests_per_run"]) if cfg.get("max_requests_per_run") else None,
        retries=int(cfg.get("retries", 3)),
        max_backoff_sec=float(cfg.get("max_backoff_sec", 30)),
        transport=transport,
        **({"resolver": resolver} if resolver else {}),
    )


# ── 자료원 IP 확인 (레인 I) ─────────────────────────────────
def build_public_ip_probe(settings: Settings | None = None, *, transport=None, resolver=None):
    """PublicIpProbe — sources.yaml public_ip.lookup_url 로 현재 공인 IP 1회 조회. URL 이 비었거나
    호스트가 security.yaml allowed_domains 에 없으면 None (확인 생략, 보안 C)."""
    from rra.adapters.sources import PublicIpProbe

    settings = settings or load_settings()
    cfg = public_ip_config(settings)
    url = str(cfg.get("lookup_url") or "").strip()
    host = urlsplit(url).hostname or ""
    if not url or host not in set(allowed_domains(settings)):
        return None
    client_cfg = {"timeout": cfg.get("timeout") or {"connect": 5, "read": 10}, "retries": 1}
    return PublicIpProbe(
        _guarded(settings, client_cfg, transport=transport, resolver=resolver), url=url
    )


def build_source_availability(settings: Settings | None = None):
    """FileSourceAvailability — 자료원별 마지막 차단 안내 파일 (데이터 폴더 cache/)."""
    from rra.adapters.persistence.source_availability import FileSourceAvailability

    settings = settings or load_settings()
    return FileSourceAvailability(data_location(settings, "source_availability"))


# ── 자료원 ─────────────────────────────────────────────────
def build_openalex_source(settings: Settings | None = None, *, transport=None):
    """OpenAlexSource. 허용목록은 security.yaml, 요청 정책은 sources.yaml 에서 읽는다 (보안 C)."""
    from rra.adapters.sources import OpenAlexSource

    settings = settings or load_settings()
    cfg = source_config(settings, "openalex")
    return OpenAlexSource(
        _guarded(settings, cfg, transport=transport),
        base_url=str(cfg.get("base_url", "https://api.openalex.org")),
        per_page=int(cfg.get("per_page", 100)),
        default_query=str(cfg.get("default_query", "railway")),
        lookback_days=int(cfg.get("lookback_days", 7)),
        query_max_chars=int(input_limits(settings).get("query_max_chars", 500)),
        mailto=(settings.openalex_mailto or "").strip() or cfg.get("mailto") or None,
        queries=list(cfg.get("queries") or []),
        backfill_years=int(cfg.get("backfill_years", 10)),
        per_query_limit=int(cfg.get("per_query_limit", 200)),
        require_abstract=bool(cfg.get("require_abstract", True)),
        api_key=settings.openalex_api_key,
    )


def sandbox_limits(settings: Settings):
    """B. 파서 격리 상한 — config/security.yaml 의 file_limits."""
    from rra.adapters.sources._sandbox import SandboxLimits

    return SandboxLimits.from_security_config(security_config(settings))


def build_alio_catalog(settings: Settings | None = None):
    """CatalogPort 구현체 (data/catalog 의 최신 CSV)."""
    from rra.adapters.sources.alio import FileCatalog

    settings = settings or load_settings()
    cfg = source_config(settings, "alio")
    return FileCatalog(
        data_location(settings, "alio_catalog", cfg=cfg),
        limits=sandbox_limits(settings),
        institutions=institutions(settings),
        columns=(cfg.get("catalog") or {}).get("columns") or None,
    )


def build_alio_catalog_fetcher(settings: Settings | None = None, *, transport=None, resolver=None):
    """CatalogFetcher — sources.yaml 의 fetch_url 을 GuardedClient 로 받아 catalog_dir 에 저장."""
    from rra.adapters.sources import GuardedClient
    from rra.adapters.sources.alio import CatalogFetcher

    settings = settings or load_settings()
    cfg = source_config(settings, "alio")
    catalog_cfg = cfg.get("catalog") or {}
    url = str(catalog_cfg.get("fetch_url") or "")
    if not url:
        raise ValueError("config/sources.yaml 의 alio.catalog.fetch_url 이 비어 있습니다.")
    max_bytes = int(float(catalog_cfg.get("max_response_mb", 50)) * 1024 * 1024)
    client = GuardedClient(
        allowed_domains(settings),
        max_response_bytes=max_bytes,
        transport=transport,
        **({"resolver": resolver} if resolver else {}),
    )
    return CatalogFetcher(
        client, url, data_location(settings, "alio_catalog", cfg=cfg), max_bytes=max_bytes
    )


def build_alio_source(settings: Settings | None = None):
    """AlioSource (filedrop). 카탈로그가 있으면 파일명 stem 으로 메타데이터를 붙인다."""
    from rra.adapters.sources.alio import AlioSource

    settings = settings or load_settings()
    cfg = source_config(settings, "alio")
    return AlioSource(
        data_location(settings, "alio_inbox", cfg=cfg),
        limits=sandbox_limits(settings),
        catalog=build_alio_catalog(settings),
    )


def build_alio_summary_source(settings: Settings | None = None):
    """AlioSummarySource (원문 비공개 보고서의 공개 요약 .txt). 파일명 stem 으로 카탈로그 매칭."""
    from rra.adapters.sources.alio import AlioSummarySource

    settings = settings or load_settings()
    cfg = source_config(settings, "alio").get("summary") or {}
    return AlioSummarySource(
        data_location(settings, "alio_summary_inbox", cfg=cfg),
        limits=sandbox_limits(settings),
        institutions=institutions(settings),
        catalog=build_alio_catalog(settings),
        labels=cfg.get("labels") or None,
        max_bytes=int(cfg.get("max_file_kb", 256)) * 1024,
        default_org=cfg.get("default_org") or None,
    )


# ScienceON 토큰 — 한 프로세스의 자료원 인스턴스(야간 적재·실시간 검색·새로움 확인)가 나눠 쓴다.
# 인스턴스마다 따로 받으면 뒤에 받은 토큰이 앞 토큰을 무효(401)로 만든다 (2026-12-11).
_SCIENCEON_TOKENS: dict[str, Any] = {}


def build_scienceon_source(settings: Settings | None = None, *, transport=None, resolver=None):
    """ScienceONSource. 키 3종(.env) 없으면 MissingCredential. 레이트리밋은 sources.yaml."""
    from rra.adapters.sources.scienceon import ScienceOnSource, TokenManager

    settings = settings or load_settings()
    require_credentials(settings, "scienceon")
    cfg = source_config(settings, "scienceon")
    base_url = str(cfg.get("base_url", "https://apigateway.kisti.re.kr"))
    client = _guarded(settings, cfg, transport=transport, resolver=resolver)
    tokens = TokenManager(
        client,
        base_url,
        client_id=settings.scienceon_client_id,
        auth_key=settings.scienceon_key,
        mac=settings.scienceon_mac,
        # 시험(가짜 transport)은 서로 섞이지 않게 따로 둔다
        store=_SCIENCEON_TOKENS if transport is None else None,
    )
    return ScienceOnSource(
        client,
        tokens,
        base_url=base_url,
        targets=list(cfg.get("targets") or ["ARTI"]),
        queries=list(cfg.get("queries") or ["철도"]),
        search_field=str(cfg.get("search_field", "BI")),
        row_count=int(cfg.get("row_count", 50)),
        max_consecutive_429=int(cfg.get("max_consecutive_429", 2)),
        per_query_limit=int(cfg["per_query_limit"]) if cfg.get("per_query_limit") else None,
        institutions=institutions(settings),
    )


def build_ntis_source(settings: Settings | None = None, *, transport=None, resolver=None):
    """NtisProjectSource (과제검색). RRA_NTIS_KEY 없으면 MissingCredential."""
    from rra.adapters.sources.ntis import NtisProjectSource

    settings = settings or load_settings()
    require_credentials(settings, "ntis")
    cfg = source_config(settings, "ntis")
    return NtisProjectSource(
        _guarded(settings, cfg, transport=transport, resolver=resolver),
        apprv_key=settings.ntis_key,
        base_url=str(cfg.get("base_url", "https://www.ntis.go.kr")),
        project_path=str(cfg.get("project_path", "/rndopen/openApi/public_project")),
        queries=list(cfg.get("queries") or ["철도"]),
        institutions=institutions(settings),
        search_field=str(cfg.get("search_field", "BI")),
        display_count=int(cfg.get("display_count", 100)),
        record_tag=str(cfg.get("record_tag") or "") or None,
        per_query_limit=int(cfg["per_query_limit"]) if cfg.get("per_query_limit") else None,
    )


def build_ntis_report_source(settings: Settings | None = None, *, transport=None, resolver=None):
    """NtisReportSource (연구보고서 검색, doc_type report). 같은 RRA_NTIS_KEY (서비스별 활용신청은
    따로)."""
    from rra.adapters.sources.ntis import NtisReportSource

    settings = settings or load_settings()
    require_credentials(settings, "ntis")
    cfg = source_config(settings, "ntis")
    return NtisReportSource(
        _guarded(settings, cfg, transport=transport, resolver=resolver),
        apprv_key=settings.ntis_key,
        base_url=str(cfg.get("base_url", "https://www.ntis.go.kr")),
        report_path=str(cfg.get("report_path", "/rndopen/openApi/rresearchpdf/")),
        queries=list(cfg.get("report_queries") or cfg.get("queries") or ["철도"]),
        institutions=institutions(settings),
        search_field=str(cfg.get("search_field", "BI")),
        display_count=int(cfg.get("display_count", 100)),
        record_tag=str(cfg.get("record_tag") or "") or None,
        per_query_limit=int(cfg["per_query_limit"]) if cfg.get("per_query_limit") else None,
    )


def build_ntis_insight_source(settings: Settings | None = None, *, transport=None, resolver=None):
    """NtisInsightSource (성과검색·연관콘텐츠 어댑터). RRA_NTIS_KEY 없으면 MissingCredential."""
    from rra.adapters.sources.ntis import NtisInsightSource

    settings = settings or load_settings()
    require_credentials(settings, "ntis")
    cfg = source_config(settings, "ntis")
    insights = cfg.get("insights") or {}
    return NtisInsightSource(
        _guarded(settings, cfg, transport=transport, resolver=resolver),
        apprv_key=settings.ntis_key,
        base_url=str(cfg.get("base_url", "https://www.ntis.go.kr")),
        outcome_path=str(cfg.get("outcome_path", "/rndopen/openApi/public_result")),
        related_path=str(cfg.get("related_path", "/rndopen/openApi/ConnectionContent")),
        record_tag=str(cfg.get("record_tag") or "HIT"),
        display_count=int(insights.get("max_items", 10)),
    )


def build_ntis_insights(
    settings: Settings | None = None, *, repo=None, transport=None, resolver=None
):
    """NtisProjectInsights 유스케이스 (성과검색·연관콘텐츠, 과제번호 파일 캐시). 키가 없으면 포트
    없이(enabled=False)."""
    from rra.adapters.persistence.file_cache import FileCache
    from rra.application.usecases.ntis_insights import NtisProjectInsights

    settings = settings or load_settings()
    cfg = source_config(settings, "ntis")
    insights = cfg.get("insights") or {}
    source = None
    if (
        settings.ntis_key
        and settings.ntis_key.get_secret_value().strip()
        and insights.get("enabled", True)
    ):
        source = build_ntis_insight_source(settings, transport=transport, resolver=resolver)
    cache_dir = data_location(settings, "ntis_cache", cfg=insights)
    cache = FileCache(cache_dir, ttl_sec=float(insights.get("cache_ttl_days", 7)) * 86400)
    return NtisProjectInsights(
        source,
        source,
        cache=cache,
        repo=repo,
        max_projects=int(insights.get("max_projects", 3)),
        public_ip=build_public_ip_probe(settings, transport=transport, resolver=resolver),
        availability=build_source_availability(settings),
    )


def build_kipris_source(settings: Settings | None = None, *, transport=None, resolver=None):
    """KiprisPatentSource (KIPRIS Plus 자유검색). RRA_KIPRIS_KEY 없으면 MissingCredential."""
    from rra.adapters.sources.kipris import KiprisPatentSource

    settings = settings or load_settings()
    require_credentials(settings, "kipris")
    cfg = source_config(settings, "kipris")
    return KiprisPatentSource(
        _guarded(settings, cfg, transport=transport, resolver=resolver),
        access_key=settings.kipris_key,
        base_url=str(cfg.get("base_url", "https://plus.kipris.or.kr")),
        search_path=str(
            cfg.get("search_path") or "/openapi/rest/patUtiModInfoSearchSevice/freeSearchInfo"
        ),
        queries=list(cfg.get("queries") or ["철도"]),
        institutions=institutions(settings),
        docs_count=int(cfg.get("docs_count", 50)),
        record_tag=str(cfg.get("record_tag") or "PatentUtilityInfo"),
        include_utility=bool(cfg.get("include_utility", True)),
        key_param=str(cfg.get("key_param") or "accessKey"),
    )


def build_own_projects_source(settings: Settings | None = None):
    """OwnProjectsSource — 사내 과제 현황 엑셀 (data/inbox/own). 샌드박스 xls·xlsx 파서."""
    from rra.adapters.sources.own import OwnProjectsSource

    settings = settings or load_settings()
    cfg = source_config(settings, "own")
    return OwnProjectsSource(
        data_location(settings, "own_projects_inbox", cfg=cfg), limits=sandbox_limits(settings)
    )


def build_own_docs_source(settings: Settings | None = None):
    """OwnDocsSource — 공시완료 폴더의 공시용 요약문 (data/inbox/own_docs). 라벨은 alio 공용."""
    from rra.adapters.sources.own import OwnDocsSource

    settings = settings or load_settings()
    cfg = source_config(settings, "own")
    summary_cfg = source_config(settings, "alio").get("summary") or {}
    return OwnDocsSource(
        data_location(settings, "own_docs_inbox", cfg=cfg),
        limits=sandbox_limits(settings),
        institutions=institutions(settings),
        labels=summary_cfg.get("labels") or None,
        default_org=cfg.get("default_org") or "korail",
    )


def _korail_web_root(settings: Settings, cfg: dict[str, Any]) -> Path:
    return data_location(settings, "korail_web", cfg=cfg)


def build_korail_web_crawler(settings: Settings | None = None, *, transport=None, resolver=None):
    """KorailWebCrawler — config/korail_web.yaml. 2초 간격·동시 1·robots 준수.
    PDF 텍스트 레이어 probe 는 샌드박스."""
    from rra.adapters.sources import GuardedClient
    from rra.adapters.sources._sandbox import SandboxError, run_parser
    from rra.adapters.sources.alio._models import ExtractResult
    from rra.adapters.sources.alio.filecheck import FileRejected, open_validated
    from rra.adapters.sources.korail_web import CrawlConfig, KorailWebCrawler

    settings = settings or load_settings()
    raw = korail_web_config(settings)
    cfg = CrawlConfig.from_config(raw)
    interval = float(raw.get("min_interval_sec", 2) or 2)
    client = GuardedClient(
        allowed_domains(settings),
        rate_limit=1.0 / max(interval, 0.1),
        max_response_bytes=cfg.max_file_bytes,
        retries=0,  # 백오프·보류는 크롤러가 관리한다
        transport=transport,
        user_agent=cfg.user_agent,
        accept="text/html,application/xhtml+xml,*/*;q=0.8",
        **({"resolver": resolver} if resolver else {}),
    )
    limits = sandbox_limits(settings)

    async def pdf_probe(path: Path):
        try:
            vf = open_validated(
                path, max_bytes=int(limits.max_input_mb * 1024 * 1024), allowed=frozenset({"pdf"})
            )
        except FileRejected:
            return None
        with vf:
            try:
                result = ExtractResult.model_validate(await run_parser(vf.fd, vf.fmt, limits))
            except (SandboxError, ValueError):
                return None
        return {"pages": result.pages or 0, "text_chars": len(result.text.strip())}

    return KorailWebCrawler(client, cfg, _korail_web_root(settings, raw), pdf_probe=pdf_probe)


def build_strategy_drafter(settings: Settings | None = None, *, transport=None, resolver=None):
    """`rra strategy draft` — 중장기 경영목표 페이지 1건(GuardedClient) → 전략체계 초안 dict."""
    from rra.adapters.sources.korail_web import strategy_draft_from_html

    settings = settings or load_settings()
    crawler = build_korail_web_crawler(settings, transport=transport, resolver=resolver)

    async def draft(key: str, snapshot: str | None) -> dict[str, Any]:
        try:
            html, url = await crawler.fetch_contents(key)
        finally:
            await crawler.aclose()
        return strategy_draft_from_html(html, url=url, snapshot=snapshot)

    return draft


def build_molit_source(settings: Settings | None = None, *, transport=None, resolver=None):
    """MolitPolicySource — config/molit.yaml 질의로 국토교통부 정책자료 철도 계획 문서 (P2-1)."""
    from rra.adapters.sources.molit import MolitPolicySource

    settings = settings or load_settings()
    cfg = molit_config(settings)
    client = _guarded(settings, cfg, transport=transport, resolver=resolver)
    client._client.headers["Accept"] = "text/html,application/xhtml+xml,*/*;q=0.8"
    return MolitPolicySource(
        client,
        base_url=str(cfg.get("base_url") or "https://www.molit.go.kr"),
        list_path=str(cfg.get("list_path") or "/USR/policyData/m_34681/lst.jsp"),
        queries=[str(q) for q in cfg.get("queries") or ["철도"]],
        store_dir=data_location(settings, "molit", cfg=cfg),
        limits=sandbox_limits(settings),
        max_pages=int(cfg.get("max_pages", 5)),
        max_file_bytes=int(float(cfg.get("max_file_mb", 50)) * 1024 * 1024),
    )


def build_korail_web_source(settings: Settings | None = None):
    """KorailWebSource — 최신 스냅샷(data/korail_web/snapshots/<날짜>/) → Document.
    첨부는 샌드박스 파싱."""
    from rra.adapters.sources.korail_web import CrawlConfig, KorailWebSource

    settings = settings or load_settings()
    raw = korail_web_config(settings)
    cfg = CrawlConfig.from_config(raw)
    return KorailWebSource(
        _korail_web_root(settings, raw),
        limits=sandbox_limits(settings),
        menus={m.id: m for m in cfg.menus},
    )


def _rnd_notice_root(settings: Settings, cfg: dict[str, Any]) -> Path:
    return data_location(settings, "rnd_notice", cfg=cfg)


def build_rnd_notice_crawler(settings: Settings | None = None, *, transport=None, resolver=None):
    """RndNoticeCrawler — config/rnd_notice.yaml (KAIA GET·IRIS 공개 POST 폼).

    2초 간격·동시 1·robots 준수 (P2-7)."""
    from rra.adapters.sources.rnd_notice import NoticeConfig, RndNoticeCrawler

    settings = settings or load_settings()
    raw = rnd_notice_config(settings)
    cfg = NoticeConfig.from_config(raw)
    client = _guarded(settings, raw, transport=transport, resolver=resolver)
    client._client.headers["Accept"] = "text/html,application/xhtml+xml,application/json,*/*;q=0.8"
    client._client.headers["User-Agent"] = cfg.user_agent
    return RndNoticeCrawler(client, cfg, root=_rnd_notice_root(settings, raw))


def build_rnd_notice_source(settings: Settings | None = None):
    """RndNoticeSource — 최신 스냅샷(data/rnd_notice/snapshots/<날짜>/) → Document(rnd_notice).

    첨부는 샌드박스 파싱."""
    from rra.adapters.sources.rnd_notice import RndNoticeSource

    settings = settings or load_settings()
    raw = rnd_notice_config(settings)
    return RndNoticeSource(_rnd_notice_root(settings, raw), limits=sandbox_limits(settings))


# ── [P2] 레인 E (2026-10-27): 발주 용역·감사·경영평가·통계 ─────────────
def build_g2b_source(settings: Settings | None = None, *, transport=None, resolver=None):
    """G2bProcurementSource — 나라장터 입찰공고(용역) API. RRA_DATA_GO_KR_KEY 없으면
    MissingCredential."""
    from rra.adapters.sources.procurement import G2bProcurementSource

    settings = settings or load_settings()
    require_credentials(settings, "g2b")
    cfg = source_config(settings, "g2b")
    return G2bProcurementSource(
        _guarded(settings, cfg, transport=transport, resolver=resolver),
        service_key=settings.data_go_kr_key,
        base_url=str(cfg.get("base_url") or "https://apis.data.go.kr"),
        path=str(
            cfg.get("path") or "/1230000/ad/BidPublicInfoService/getBidPblancListInfoServcPPSSrch"
        ),
        queries=[str(q) for q in cfg.get("queries") or ["철도"]],
        institutions=institutions(settings),
        org_filter=[str(o) for o in cfg.get("org_filter") or []],
        lookback_days=int(cfg.get("lookback_days", 365)),
        rows=int(cfg.get("rows", 100)),
        max_pages=int(cfg.get("max_pages", 5)),
        active_days=int(cfg.get("active_days", 540)),
    )


def _bai_root(settings: Settings, cfg: dict[str, Any]) -> Path:
    return data_location(settings, "bai", cfg=cfg)


def build_bai_crawler(settings: Settings | None = None, *, transport=None, resolver=None):
    """BaiCrawler — config/bai.yaml. Playwright 로 공개 화면만 조작, robots 는 GuardedClient 로
    읽는다."""
    from rra.adapters.sources import GuardedClient
    from rra.adapters.sources.audit.bai_crawler import BaiConfig, BaiCrawler

    settings = settings or load_settings()
    raw = read_config("bai.yaml", settings)
    cfg = BaiConfig.from_config(raw)

    async def robots_text() -> str:
        client = GuardedClient(
            allowed_domains(settings),
            retries=0,
            transport=transport,
            user_agent=cfg.user_agent,
            accept="text/plain,*/*;q=0.8",
            **({"resolver": resolver} if resolver else {}),
        )
        try:
            _h, body, _s = await client.get_raw(f"{cfg.base_url}/robots.txt")
            return body.decode("utf-8", "replace")
        finally:
            await client.aclose()

    return BaiCrawler(cfg, _bai_root(settings, raw), robots_text=robots_text)


def build_bai_source(settings: Settings | None = None):
    """BaiAuditSource — 최신 스냅샷(data/bai/snapshots/<날짜>/) → Document(audit). 전문 PDF 는
    샌드박스
    파싱."""
    from rra.adapters.sources.audit import BaiAuditSource

    settings = settings or load_settings()
    raw = read_config("bai.yaml", settings)
    return BaiAuditSource(
        _bai_root(settings, raw),
        limits=sandbox_limits(settings),
        institutions=institutions(settings),
        max_file_bytes=int(float(raw.get("max_file_mb", 50)) * 1024 * 1024),
    )


def build_mofe_source(settings: Settings | None = None, *, transport=None, resolver=None):
    """MofeEvaluationSource — config/mofe.yaml (기획재정부 공공기관 경영평가 결과 보도자료)."""
    from rra.adapters.sources.audit import MofeEvaluationSource

    settings = settings or load_settings()
    cfg = read_config("mofe.yaml", settings)
    client = _guarded(settings, cfg, transport=transport, resolver=resolver)
    client._client.headers["Accept"] = "text/html,application/xhtml+xml,*/*;q=0.8"
    return MofeEvaluationSource(
        client,
        base_url=str(cfg.get("base_url") or "https://mofe.go.kr"),
        list_path=str(cfg.get("list_path") or "/nw/nes/nesdta.do"),
        detail_path=str(cfg.get("detail_path") or "/nw/nes/detailNesDtaView.do"),
        bbs_id=str(cfg.get("bbs_id") or "MOSFBBS_000000000028"),
        menu_no=str(cfg.get("menu_no") or "4010100"),
        queries=[str(q) for q in cfg.get("queries") or ["경영실적 평가 결과"]],
        title_filter=[str(t) for t in cfg.get("title_filter") or ["경영실적 평가"]],
        store_dir=data_location(settings, "mofe", cfg=cfg),
        limits=sandbox_limits(settings),
        max_file_bytes=int(float(cfg.get("max_file_mb", 50)) * 1024 * 1024),
    )


def build_datago_source(settings: Settings | None = None, *, transport=None, resolver=None):
    """DataGoKrFileSource — config/datago.yaml 데이터셋 목록(철도 안전·수송 통계 파일, 키 없음)."""
    from rra.adapters.sources.datago import DataGoKrFileSource

    settings = settings or load_settings()
    cfg = read_config("datago.yaml", settings)
    client = _guarded(settings, cfg, transport=transport, resolver=resolver)
    client._client.headers["Accept"] = "text/html,application/json,*/*;q=0.8"
    return DataGoKrFileSource(
        client,
        datasets=[d for d in cfg.get("datasets") or [] if isinstance(d, dict)],
        base_url=str(cfg.get("base_url") or "https://www.data.go.kr"),
        store_dir=data_location(settings, "datago", cfg=cfg),
        limits=sandbox_limits(settings),
        institutions=institutions(settings),
        max_file_bytes=int(float(cfg.get("max_file_mb", 50)) * 1024 * 1024),
        max_rows=int(cfg.get("max_rows", 400)),
    )


_SOURCE_BUILDERS = {
    "openalex": build_openalex_source,
    "alio": build_alio_source,
    "alio_summary": build_alio_summary_source,
    "own_projects": build_own_projects_source,
    "own_docs": build_own_docs_source,
    "scienceon": build_scienceon_source,
    "ntis": build_ntis_source,
    "ntis_reports": build_ntis_report_source,
    "kipris": build_kipris_source,
    "korail_web": build_korail_web_source,
    "molit": build_molit_source,
    "rnd_notice": build_rnd_notice_source,
    "g2b": build_g2b_source,
    "bai": build_bai_source,
    "mofe": build_mofe_source,
    "datago": build_datago_source,
}
SOURCE_NAMES = tuple(_SOURCE_BUILDERS)


def build_sources(names: list[str], settings: Settings | None = None) -> list:
    """이름 목록 → SourcePort 구현체 목록. 모르는 이름은 KeyError."""
    unknown = [n for n in names if n not in _SOURCE_BUILDERS]
    if unknown:
        raise KeyError(f"알 수 없는 소스: {unknown} (가능: {list(SOURCE_NAMES)})")
    settings = settings or load_settings()
    return [_SOURCE_BUILDERS[n](settings) for n in names]


def build_available_sources(
    names: list[str], settings: Settings | None = None
) -> tuple[list, list[tuple[str, str]]]:
    """이름 목록 → (만들 수 있는 소스, [(건너뛴 이름, 사유)]).

    키가 없는 소스(MissingCredential)는 건너뛴다 — 야간 적재(com.rra.ingest.plist)가 키 유무와
    무관하게 돌도록. 모르는 이름은 KeyError."""
    unknown = [n for n in names if n not in _SOURCE_BUILDERS]
    if unknown:
        raise KeyError(f"알 수 없는 소스: {unknown} (가능: {list(SOURCE_NAMES)})")
    settings = settings or load_settings()
    sources, skipped = [], []
    for name in names:
        try:
            sources.append(_SOURCE_BUILDERS[name](settings))
        except MissingCredential as exc:
            skipped.append((name, str(exc)))
    return sources, skipped


def build_sources_check(
    settings: Settings | None = None,
    names: Sequence[str] = KEYED_SOURCES,
    *,
    transport=None,
    resolver=None,
):
    """CheckSources 유스케이스 (`rra sources check`). 대상마다 키 유무·호스트·연결 공장을 묶는다."""
    from rra.application.usecases.diagnostics import CheckSources, SourceTarget
    from rra.domain.rules.overlap import SOURCE_LABELS

    settings = settings or load_settings()
    allowed = set(allowed_domains(settings))
    builders = {
        "scienceon": build_scienceon_source,
        "ntis": build_ntis_source,
        "ntis_reports": build_ntis_report_source,
        "ntis_insights": build_ntis_insight_source,
        "kipris": build_kipris_source,
        "g2b": build_g2b_source,
    }
    targets = []
    for name in names:
        if name not in builders:
            raise KeyError(f"연결 확인을 지원하지 않는 소스: {name} (가능: {list(builders)})")
        # 연구보고서·성과/연관콘텐츠는 과제검색 설정·키를 같이 쓴다
        cfg_name = "ntis" if name in ("ntis_reports", "ntis_insights") else name
        host = urlsplit(str(source_config(settings, cfg_name).get("base_url", ""))).hostname or ""
        creds = credential_status(settings, cfg_name)
        ready = host in allowed and all(creds.values())

        def connect(_build=builders[name]):
            return _build(settings, transport=transport, resolver=resolver)

        policy = source_ip_policy(settings, cfg_name, label=SOURCE_LABELS.get(cfg_name, cfg_name))
        targets.append(
            SourceTarget(
                name, host, host in allowed, creds, connect if ready else None, ip_policy=policy
            )
        )
    return CheckSources(
        targets,
        public_ip=build_public_ip_probe(settings, transport=transport, resolver=resolver),
        availability=build_source_availability(settings),
    )


# ── 렌더러 (Step 8) ───────────────────────────────────────
def build_renderer(settings: Settings | None = None):
    """RendererPort 구현체 — HWPX. config/templates/proposal_korail.hwpx 가 있으면 템플릿 모드."""
    from rra.adapters.rendering import HwpxRenderer, SlotMap

    settings = settings or load_settings()
    rules = lint_rules(settings)
    cfg = figures_config(settings)
    fig = cfg["hwpx"]
    return HwpxRenderer(
        SlotMap.from_config(render_slots(settings)),
        titles=rules.titles,
        strategy=strategy_catalog(settings),
        template_path=render_template_path(settings),
        figure_placement=fig["placement"],
        figure_max_width=fig["max_width_hwp"],
        figure_caption_prefix=fig["caption_prefix"],
        figure_height_share=cfg["fit"]["height_share"],
        figure_min_text_pt=cfg["fit"]["min_text_pt"],
        page_fill=cfg["page_fill"] if cfg["page_fill"]["enabled"] else None,
        photo_hwpx=photos_config(settings).hwpx,  # 현황 사진 묶음 (ADR 0086)
    )


def build_figure_frame(settings: Settings | None = None):
    """[23] 그림 자리 — 실물 양식(있으면)의 본문 안쪽 폭·쪽 높이, 없으면 figures.yaml fit 기본값."""
    from rra.adapters.rendering.hwpx_geometry import body_width
    from rra.domain.rules.figure_fit import BodyFrame

    settings = settings or load_settings()
    fit = figures_config(settings)["fit"]
    path = render_template_path(settings)
    geo = body_width(path.read_bytes()) if path else None
    if geo:
        return BodyFrame.from_hwp(geo[0], geo[1], fit["height_share"])
    return BodyFrame(fit["body_width_mm"], fit["page_height_mm"], fit["height_share"])


# ── 유스케이스 ─────────────────────────────────────────────
def build_list_missing(settings: Settings | None = None, repo=None):
    """ListMissing 유스케이스. repo 를 주면 그대로 쓴다(테스트용)."""
    from rra.application.usecases.list_missing import ListMissing

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    return ListMissing(build_alio_catalog(settings), repo)


def build_ingest(settings: Settings | None = None, *, sources, repo=None, limit: int | None = None):
    """IngestSources 유스케이스. repo 를 주면 그대로 쓴다(테스트용). limit 을 안 주면 유스케이스
    기본값(소스당 5000, ADR 0073)."""
    from rra.application.usecases.ingest_sources import DEFAULT_LIMIT, IngestSources

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    return IngestSources(
        sources,
        repo,
        limit=DEFAULT_LIMIT if limit is None else limit,
        own=own_unit(settings),
        public_ip=build_public_ip_probe(settings),
        availability=build_source_availability(settings),
    )


def build_precheck(
    settings: Settings | None = None,
    repo=None,
    *,
    reranker=None,
    pipeline=None,
    judge: bool = False,
    llm=None,
    local_llm=None,
    local_slot=None,
    keyword_source=None,
):
    """PrecheckOverlap 유스케이스. repo 를 주면 그대로 쓴다(테스트·MCP 조립용).
    pipeline.reranker 가 켜져 있으면 Q8 reranker 로 k×4 를 다시 순위 매긴다 — 점수는 차단 판단의 주
    점수(overlap.yaml rerank, 레인 A).

    judge=True(REST ②) 면 AI 같음 판정(SameJudge: Argon → 로컬 → 규칙)과 핵심 키워드 출처(실시간
    검색과 같은 LiveKeywordMaker)를 붙인다. llm 을 주면(가짜 모드·테스트) 그것을 Argon 자리로
    쓴다."""
    from rra.application.usecases.precheck_overlap import PrecheckOverlap

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    if reranker is None and (pipeline or pipeline_config(settings)).reranker:
        reranker = build_reranker(settings)
    same_judge = None
    if judge:
        same_judge = build_same_judge(
            settings, repo=repo, llm=llm, local_llm=local_llm, local_slot=local_slot
        )
        if keyword_source is None:
            keyword_source = build_live_keywords(settings, llm=llm)
    return PrecheckOverlap(
        repo,
        own=own_unit(settings),
        keywords=keyword_rule(settings),
        reranker=reranker,
        mix=retrieval_mix(settings),
        candidates=overlap_candidates(settings),
        rerank=rerank_rule(settings),
        series=series_rule(settings),  # 같은 연작 한 줄 (ADR 0043)
        same_judge=same_judge,
        keyword_source=keyword_source if judge else None,
    )


def build_same_judge(
    settings: Settings | None = None, *, repo, llm=None, local_llm=None, local_slot=None
):
    """② AI 같음 판정(SameJudge, 레인 A) — overlap.yaml judgment. Argon = judgment.stage(기본
    review:
    gemini 면 일일 예산·공유 호출 제한기), 로컬 = judgment.local_stage. 키·설정이 없는 단계는
    건너뛴다.
    꺼져 있으면 None(규칙 판정만). llm 을 주면 그것만 Argon 자리로 쓴다(가짜 모드·테스트)."""
    from rra.application.usecases.judge_sameness import SameJudge

    settings = settings or load_settings()
    cfg = same_judgment_config(settings)
    if not cfg["enabled"]:
        return None
    primary, local = llm, local_llm
    provider = model = local_model = None
    if llm is None and llm_available(settings, stage=cfg["stage"]):
        try:
            primary = build_llm(settings, stage=cfg["stage"])
        except (LLMUnavailable, KeyError, ValueError):
            primary = None
    if primary is not None:
        try:
            scfg = llm_config(settings, cfg["stage"])
            provider, model = scfg["provider"], scfg["served_model"] or scfg["model"]
        except (KeyError, ValueError):
            pass
    if local is None and llm is None and cfg["local_stage"]:
        try:
            local = build_llm(settings, stage=cfg["local_stage"])
            lcfg = llm_config(settings, cfg["local_stage"])
            local_model = lcfg["served_model"] or lcfg["model"]
        except (LLMUnavailable, KeyError, ValueError):
            local = None
    return SameJudge(
        primary=primary,
        local=local,
        repo=repo,
        include_internal=review_policy(settings)["include_internal"],
        provider=provider,
        model=model,
        local_model=local_model,
        max_candidates=cfg["max_candidates"],
        local_slot=local_slot,
        # AI 2번 + 로컬 판정 전체 상한(llm.yaml wait_total_seconds, ADR 0089) — 넘으면 규칙 판정
        deadline_seconds=wait_total_seconds(settings),
    )


def build_notice_match(settings: Settings | None = None, repo=None):
    """NoticeMatcher — rnd_notice 자료원만, 접수 중인 공고 상위 3건 (LLM 없음, #13 선행)."""
    from rra.application.usecases.notice_match import NoticeMatcher

    settings = settings or load_settings()
    repo = repo or build_repository(build_embedding(settings), settings)
    return NoticeMatcher(repo, today=system.today)


def build_policy_suggest(settings: Settings | None = None, repo=None, scorer=None):
    """PolicySuggest 유스케이스 — korail_web policy 문서에서 정책 문구 3~5개 (LLM 없음)."""
    from rra.application.usecases.policy_suggest import PolicySuggest

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    from rra.domain.models import MAX_SUGGESTIONS
    from rra.domain.rules.policy_phrases import RelevanceRule

    cfg = policy_suggest_config(settings)
    pool = cfg["search_pool"]
    if scorer is None:
        # 재순위 모델(없으면 None — 등급 없이 종전 순위). 가짜 모드는 모델을 올리지 않고 가짜 점수
        if settings.fake_llm:
            from rra.adapters.fake import ScriptedTextScorer

            scorer = ScriptedTextScorer()
        else:
            scorer = build_reranker(settings)
    return PolicySuggest(
        repo,
        keywords=keyword_rule(settings).with_extra_generic(cfg["generic_terms"]),
        scorer=scorer,
        relevance=RelevanceRule(**cfg["relevance"]),
        min_per_direction=cfg["min_per_direction"],
        **({"search_multiplier": max(1, pool // MAX_SUGGESTIONS)} if pool else {}),
    )


def build_generate(
    settings: Settings | None = None,
    *,
    repo=None,
    llm=None,
    reranker=None,
    pipeline=None,
    local_slot=None,
    public: bool = False,
):
    """GenerateProposal 유스케이스. repo·llm 을 주면 그대로 쓴다(테스트용).
    [Q] 품질 단계(section_search·exemplars·rule_check·reranker)는 config/pipeline.yaml 을 따른다.
    [3] 작성자(llm.yaml compose.writer, ADR 0032): gemini 면 Argon 이 먼저 쓰고 실패 섹션만
    로컬(llm)이 local_slot 을 잡고 쓴다. public=True(공용 계정 run)면 원격 작성에 internal 을
    보내지 않는다."""
    from rra.application.usecases.generate_proposal import GenerateProposal

    settings = settings or load_settings()
    rules = lint_rules(settings)
    pipeline = pipeline or pipeline_config(settings)
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    if llm is None:
        llm = build_llm(settings, stage="compose")
    if reranker is None and pipeline.reranker:
        reranker = build_reranker(settings)
    policy = compose_policy(settings)
    writer = build_compose_writer(settings, fake_llm=llm if settings.fake_llm else None)
    # Argon 이 먼저 쓰면 ADR 0027 대체 작성(로컬 실패 → Gemini)은 쓰지 않는다 — 역할이 뒤집힌다
    fallback = build_compose_fallback(settings) if writer is None else None
    include_internal = review_policy(settings)["include_internal"]
    local_cfg = llm_config(settings, "compose")
    # U3 AI 다시 쓰기(2026-10-28 레인 B): 작성자가 로컬이면 다시 쓰기만 Argon(review 단계) 먼저
    rewrite = build_rewrite_writer(settings, fake_llm=llm if settings.fake_llm else None)
    if writer is not None:
        rewrite = None  # Argon 작성이면 다시 쓰기도 같은 작성자(writer_llm)를 쓴다
    return GenerateProposal(
        llm,
        repo,
        build_prompt_library(settings),
        rules,
        rules.order,
        strategy=strategy_catalog(settings),
        own=own_unit(settings),
        check_overlap=True,
        keywords=keyword_rule(settings),
        relevance=relevance_floor(settings),
        reranker=reranker,
        section_search=pipeline.section_search,
        exemplars=pipeline.exemplars,
        rule_check=pipeline.rule_check,
        emphasis=pipeline.emphasis,
        **_photo_generate_kwargs(settings),
        mix=retrieval_mix(settings),
        schedule_metrics=usability_config(settings).schedule_metrics,
        chunk_max_chars=pipeline.chunk_max_chars,
        base_chunk_limit=pipeline.base_chunk_limit,
        fallback_llm=fallback["llm"] if fallback else None,
        fallback_provider=fallback["provider"] if fallback else "",
        fallback_model=fallback["model"] if fallback else "",
        fallback_include_internal=include_internal,
        writer_llm=writer["llm"] if writer else None,
        writer_provider=writer["provider"] if writer else "",
        writer_model=writer["model"] if writer else "",
        writer_include_internal=include_internal and not public,
        local_provider=local_cfg["provider"],
        local_model=local_cfg["served_model"] or local_cfg["model"],
        local_slot=local_slot,
        compose_concurrency=policy["concurrency"],
        local_check=policy["local_check"],
        rewrite_llm=rewrite["llm"] if rewrite else None,
        rewrite_provider=rewrite["provider"] if rewrite else "",
        rewrite_model=rewrite["model"] if rewrite else "",
    )


def build_rewrite_writer(
    settings: Settings | None = None, *, fake_llm=None
) -> dict[str, Any] | None:
    """U3 AI 다시 쓰기의 원격 작성자 — review 단계 provider(Gemini 4 Argon, 예산 래퍼·공유 제한기).
    키가 없으면 None(로컬만). 가짜 모드는 fake_llm."""
    settings = settings or load_settings()
    if fake_llm is not None:
        return {"llm": fake_llm, "provider": "gemini", "model": "fake/argon"}
    if not llm_available(settings, stage="review"):
        return None
    cfg = llm_config(settings, "review")
    return {
        "llm": build_llm(settings, stage="review"),
        "provider": cfg["provider"],
        "model": cfg["served_model"] or cfg["model"],
    }


def build_argon_first(settings: Settings | None = None, *, llm=None, local_slot=None):
    """작성·편집 AI 버튼(보강 질문·정책 작성안·보완 질문)의 호출 순서 — Argon(review 단계 provider,
    BudgetedLLM·공유 제한기) 먼저, 실패하면 로컬(clarify 단계 = 로컬 모델, local_slot 안에서).
    review 키가 없으면 로컬만. 가짜 모드는 llm 하나가 Argon 자리를 맡는다(외부 호출 없음).
    llm 을 주면 로컬 자리에 그대로 쓴다(테스트·가짜 모드)."""
    from rra.application.usecases.argon_first import ArgonFirst

    settings = settings or load_settings()
    argon = None
    if settings.fake_llm:
        argon = llm
    elif llm_available(settings, stage="review"):
        argon = build_llm(settings, stage="review")
    local = llm if llm is not None else build_llm(settings, stage="clarify")
    if settings.fake_llm:
        local = None if argon is local else local
    review_cfg = llm_config(settings, "review") if argon is not None else None
    local_cfg = llm_config(settings, "clarify")
    return ArgonFirst(
        local,
        argon,
        local_gate=local_slot.acquire if local_slot is not None else None,
        argon_model=str(
            (review_cfg["served_model"] or review_cfg["model"]) if review_cfg else "argon"
        ),
        local_model=str(local_cfg["served_model"] or local_cfg["model"]),
    )


def build_policy_cards(settings: Settings | None = None, *, repo=None, llm=None, local_slot=None):
    """정책적 중요도 작성안 4개(PolicyCards) — 정책 자료원 검색 + Argon 작성(로컬 대체)."""
    from rra.application.usecases.policy_cards import PolicyCards

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    return PolicyCards(
        repo,
        build_argon_first(settings, llm=llm, local_slot=local_slot),
        keywords=keyword_rule(settings),
    )


def build_local_reviewer(settings: Settings | None = None, *, llm=None, local_slot=None):
    """L2 로컬 검토 불일치 문장의 Argon 제안(LocalReviewSuggester, ADR 0040) — Argon 먼저, 오류
    응답일 때만 로컬."""
    from rra.application.usecases.local_review_suggest import LocalReviewSuggester

    ask = build_argon_first(settings, llm=llm, local_slot=local_slot)
    return LocalReviewSuggester(ask, clock=system.utc_stamp)


def build_section_questioner(settings: Settings | None = None, *, llm=None, local_slot=None):
    """U3 보완 질문(SectionQuestions) — Argon 이 본문·근거·작성 지침을 읽고 묻는다
    (실패하면 로컬 → 체크리스트)."""
    from rra.application.usecases.section_questions import SectionQuestions

    settings = settings or load_settings()
    return SectionQuestions(
        build_argon_first(settings, llm=llm, local_slot=local_slot),
        build_prompt_library(settings),
        checklists=section_checklists(settings),
        titles=lint_rules(settings).titles,
    )


def build_compose_writer(
    settings: Settings | None = None, *, fake_llm=None
) -> dict[str, Any] | None:
    """[3] 원격 작성 LLM(ADR 0032) — llm.yaml compose.writer=gemini 면 gemini provider 의
    compose 단계. 키가 없으면 None(자동으로 로컬 작성). 일일 예산 카운터(BudgetedLLM)·공유 호출
    제한기는 build_llm 이 씌운다. 가짜 모드는 fake_llm 을 Argon 자리에 그대로 쓴다
    (외부 호출 없음)."""
    settings = settings or load_settings()
    if compose_policy(settings)["writer"] != "gemini":
        return None
    if fake_llm is not None:
        return {"llm": fake_llm, "provider": "gemini", "model": "fake/argon"}
    cfg = llm_config(settings, "compose", provider="gemini")
    if not llm_key_present(settings, cfg):
        logger.warning("compose.writer=gemini 의 키가 없어 로컬 작성으로 진행합니다.")
        return None
    return {
        "llm": build_llm(settings, stage="compose", provider="gemini"),
        "provider": "gemini",
        "model": cfg["served_model"] or cfg["model"],
    }


def build_compose_fallback(settings: Settings | None = None) -> dict[str, Any] | None:
    """대체 작성 LLM(ADR 0027) — llm.yaml stages.compose.fallback 의 provider. 키가 없으면 None(자동
    끔).
    gemini 는 build_llm 이 일일 예산 카운터(BudgetedLLM)로 감싼다. 전송 범위는 검토 정책과 같다."""
    settings = settings or load_settings()
    provider = llm_fallback(settings, "compose")
    if provider is None:
        return None
    cfg = llm_config(settings, "compose", provider=provider)
    if not llm_key_present(settings, cfg):
        logger.warning("compose.fallback=%s 의 키가 없어 대체 작성을 끕니다.", provider)
        return None
    return {
        "llm": build_llm(settings, stage="compose", provider=provider),
        "provider": provider,
        "model": cfg["served_model"] or cfg["model"],
    }


def build_figure_renderer(settings: Settings | None = None):
    """[G] 밑그림 렌더러(SVG → PNG, 번들 Pretendard). config/figures.yaml 팔레트·비율·폭."""
    from rra.adapters.figures import SvgFigureRenderer
    from rra.domain.rules.figure_fit import min_font_units

    settings = settings or load_settings()
    cfg = figures_config(settings)
    fonts = sorted(Path(cfg["fonts_dir"]).glob("*.otf"))
    if not fonts:  # 번들 글꼴이 없으면 밑그림 글자가 비어 나온다(시스템 글꼴은 쓰지 않는다)
        logging.getLogger("rra.figures").warning("figure.fonts_missing dir=%s", cfg["fonts_dir"])
    frame = build_figure_frame(settings)
    return SvgFigureRenderer(
        cfg["palette"],
        cfg["aspects"],
        width_px=cfg["width_px"],
        font_files=fonts,
        dpi=cfg["dpi"],
        max_bytes=cfg["max_png_bytes"],
        min_font=min_font_units(cfg["fit"]["min_text_pt"], frame.width_mm),
        arrangements={t.key: t.arrangement for t in technique_catalog(settings).items},
    )


_FIGURE_BUDGETS: dict[tuple[str, int], Any] = {}


def build_image_generator(settings: Settings | None = None):
    """[G] Nano Banana Pro(ImageGeneratorPort). gemini 키가 없으면 None → 기본 그림만.
    일일 상한(figures.daily_image_cap)은 FileDailyBudget 하나를 프로세스 안에서 공유한다."""
    settings = settings or load_settings()
    cfg = figures_config(settings)
    if not llm_key_present(settings, llm_config(settings, "review", provider="gemini")):
        return None
    providers = read_config("llm.yaml", settings).get("providers") or {}
    gemini = providers.get("gemini") or {}
    image_model = str(gemini.get("image_model") or "").strip()
    if not image_model:  # 모델 이름은 설정에만 둔다 (ADR 0084) — 없으면 기본 그림만
        logging.getLogger("rra.composition").warning(
            "figures.image_model_missing — llm.yaml providers.gemini.image_model 이 비어 있어 "
            "그림 생성 모델 없이 기본 그림만 씁니다."
        )
        return None
    return _gemini_images(
        settings,
        model=image_model,
        budget=_image_budget(cfg["budget_counter"], cfg["daily_image_cap"]),
        cache_dir=cfg["cache_dir"],
    )


def build_cover_painter(settings: Settings, style: Sequence[bytes]):
    """정기 보고서의 표지 그림(CoverPainterPort, ADR 0147). `style` 은 화풍 기준으로 함께 보내는
    JPEG. 모델·단가·하루 횟수는 llm.yaml providers.gemini.periodical_image — 제안서 그림과 따로다.
    gemini 키나 그 칸이 없으면 None."""
    from rra.adapters.llm.cover_painter import GeminiCoverPainter

    cfg = periodical_image_config(settings)
    if cfg is None or not llm_key_present(
        settings, llm_config(settings, "review", provider="gemini")
    ):
        return None
    counter = data_location(settings, "periodical_image_budget")
    return GeminiCoverPainter(
        _gemini_images(
            settings,
            model=cfg.model,
            budget=_image_budget(counter, cfg.daily_cap),
            stage="periodical_cover",
        ),
        template=build_prompt_library(settings).named("periodical_cover"),
        style=style,
        cfg=cfg,
        ocr=_mac_ocr(),
    )


def build_llm_cost_meter(settings: Settings):
    """외부 AI 호출의 비용을 재는 자(LLMCostMeterPort, ADR 0147) — 단가는 llm.yaml prices."""
    from rra.adapters.llm.cost_meter import LLMCostMeter

    return LLMCostMeter(llm_prices(settings))


def _image_budget(counter: Path, cap: int):
    from rra.adapters.llm.daily_budget import FileDailyBudget

    if cap <= 0:
        return None
    key = (str(counter), cap)
    if key not in _FIGURE_BUDGETS:
        _FIGURE_BUDGETS[key] = FileDailyBudget(counter, cap)
    return _FIGURE_BUDGETS[key]


def _gemini_images(settings: Settings, *, model: str, budget, cache_dir=None, **extra):
    from rra.adapters.llm.image_gen import GeminiImageGenerator
    from rra.adapters.llm.rate_limiter import limiter_for

    llm_cfg = llm_config(settings, "review", provider="gemini")
    rate = llm_cfg.get("rate") or {}
    return GeminiImageGenerator(
        base_url=llm_cfg["base_url"],
        api_key=settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else "",
        model=model,
        allowed_hosts=allowed_domains(settings),
        timeout_sec=float(llm_cfg["timeout"]["read"]),
        attempts=int(llm_cfg["retry"]["attempts"]),
        limiter=limiter_for(
            "gemini",
            concurrency=int(rate.get("concurrency", 4)),
            per_minute=int(rate.get("per_minute", 60)),
        ).for_model(model),
        budget=budget,
        cache_dir=cache_dir,
        # Argon 연결 상태(ADR 0055 덧붙임) — 그림은 gemini_image, 키 무효만 gemini 에도
        status=build_llm_status(settings),
        **extra,
    )


def build_figures(
    settings: Settings | None = None,
    *,
    llm=None,
    images=None,
    renderer=None,
    fallback_llm=None,
    argon=None,
):
    """[G] 그림 유스케이스(MakeFigures). figures.yaml enabled=false 면 None.
    명세·[말로 고치기] 명세 변경은 외부 모델(figure_spec 단계, 예산 래퍼) 먼저 — 가벼운 이름표면
    실패 때 backup_tier 가 한 번 대신한다(ADR 0146) — 그래도 실패면 로컬 모델(stage figures). 키가
    없으면 로컬 → compose.fallback(예전 순서). 그림은 Nano Banana."""
    import json

    from rra.adapters.figures import fit_aspect, image_size, shrink_image
    from rra.adapters.figures.png import pad_to_aspect
    from rra.application.usecases.figures import FigureConfig, MakeFigures

    settings = settings or load_settings()
    cfg = figures_config(settings)
    if not cfg["enabled"]:
        return None
    if llm is None:
        llm = build_llm(settings, stage=cfg["spec_stage"])
    if images is None and not settings.fake_llm:
        images = build_image_generator(settings)
    remote_stage = _figure_remote_stage(settings)
    split: dict[str, Any] = {}  # 이름표 칸과 대신할 모델 (backup_tier)
    if argon is None and not settings.fake_llm and llm_available(settings, stage=remote_stage):
        argon = build_llm(settings, stage=remote_stage)  # gemini 면 BudgetedLLM (일일 상한 공유)
        split = build_backup(settings, remote_stage)
    if fallback_llm is None and argon is None and not settings.fake_llm:
        fb = build_compose_fallback(settings)
        fallback_llm = fb["llm"] if fb else None
    remote_cfg = llm_config(settings, remote_stage)
    local_cfg = llm_config(settings, cfg["spec_stage"])
    schemas = {}
    for kind in cfg["kinds"]:
        path = Path(cfg["template_dir"]) / f"{kind}.schema.json"
        if path.is_file():
            schemas[kind] = json.loads(path.read_text(encoding="utf-8"))
    rules = lint_rules(settings)
    catalog = technique_catalog(settings)
    return MakeFigures(
        llm,
        build_prompt_library(settings),
        renderer or build_figure_renderer(settings),
        images=images,
        fallback_llm=fallback_llm,
        config=FigureConfig(
            enabled=True,
            max_default=cfg["max_default"],
            concurrency=cfg["concurrency"],
            image_size=cfg["image_size"],
            aspects=cfg["aspects"],
            kinds=tuple(cfg["kinds"]),
            max_bytes=cfg["max_png_bytes"],
            schemas=schemas,
            auto_aspect=cfg["auto_aspect"],
            max_techniques=cfg["max_techniques"],
            auto_kinds=tuple(cfg["auto_kinds"]),
            frame=build_figure_frame(settings),
            min_text_pt=cfg["fit"]["min_text_pt"],
            max_image_redraws=cfg["fit"]["max_image_redraws"],
            ocr_box_em=cfg["fit"]["ocr_box_em"],
            arrangements={t.key: t.arrangement for t in catalog.items},
        ),
        catalog=catalog,
        include_internal=review_policy(settings)["include_internal"],
        titles=rules.titles,
        shrink=lambda data, mime: shrink_image(data, mime, max_bytes=cfg["max_png_bytes"]),
        reframe=lambda data, mime, aspect, min_ratio: fit_aspect(
            data, mime, aspect, max_bytes=cfg["max_png_bytes"], min_ratio=min_ratio
        ),
        image_size=image_size,
        pad_reference=pad_to_aspect,
        ocr=_figure_ocr(cfg) if images is not None and not settings.fake_llm else None,
        clock=system.utc_stamp,
        argon=argon,
        argon_model=str(remote_cfg["served_model"] or remote_cfg["model"]),
        local_model=str(local_cfg["served_model"] or local_cfg["model"]),
        **split,
    )


def _figure_remote_stage(settings: Settings) -> str:
    """그림 명세를 맡는 외부 단계 — figure_spec. 그 단계가 없는 설정이면 종전처럼 review."""
    try:
        llm_config(settings, FIGURE_SPEC_STAGE)
    except KeyError as exc:
        if FIGURE_SPEC_STAGE in (read_config("llm.yaml", settings).get("stages") or {}):
            raise exc  # 단계는 있는데 이름표가 틀렸다 — 말없이 review 로 내려가지 않는다
        return "review"
    return FIGURE_SPEC_STAGE


def _figure_ocr(cfg):
    """[23] 그림 글자 크기 어림용 OCR — macOS Vision 이 있을 때만 (없으면 밑그림 값)."""
    return _mac_ocr() if cfg["fit"]["ocr"] else None


def _mac_ocr():
    from rra.adapters.vision.ocr_mac import MacVisionOcr, ocr_available

    return MacVisionOcr() if ocr_available() else None


def active_report_jobs(settings: Settings) -> int:
    """뒤에서 쓰는 중인 연구보고서의 수 — 배포 재시작이 끊지 않게 `rra runs active` 가 함께 센다
    (ADR 0137)."""
    from rra.adapters.final_report.source_store import active_locks

    # 제안서와 같은 자리에서 찾는다(`build_run_manager`)
    return active_locks(Path(data_path(settings, settings.runs_dir, only_prefixed=True)))


def active_periodical_jobs(settings: Settings) -> int:
    """뒤에서 도는 정기 보고서 작업의 수 (ADR 0147) — `rra runs active` 가 함께 센다.
    기능이 꺼졌거나 설정 폴더를 모르면 0 — 배포 전 확인이 이 기능 때문에 멈추지 않게."""
    from rra.adapters.periodicals.file_store import active_issues
    from rra.config_loader import feature_config, feature_data_dir
    from rra.domain.models.periodical_settings import PeriodicalSettings

    if getattr(settings, "config_dir", None) is None:
        return 0
    if not feature_config(settings, "periodicals", PeriodicalSettings).enabled:
        return 0
    return len(active_issues(feature_data_dir(settings, "periodicals")))


def build_periodical_desk(settings: Settings):
    """정기 보고서 책상(PeriodicalDesk) — 서버 컴퓨터의 명령이 쓴다 (ADR 0151). 꺼졌으면 None."""
    from rra.compose_ext._periodical_schedule import build_desk

    return build_desk(settings)


def build_periodical_review(settings: Settings, out: Path):
    """(다 만든 호를 살피는 PeriodicalReview 또는 None, 결과를 둘 폴더) — 읽기만 한다 (ADR 0153)."""
    from rra.adapters.periodicals.out_folder import OutFolder
    from rra.adapters.rendering.pdf_text import pages_of
    from rra.application.services.periodical_review import PeriodicalReview

    folder = OutFolder(out, {resolve_data_dir(settings), resolve_data_dir(None)})
    desk = None if folder.refused else build_periodical_desk(settings)
    return desk and PeriodicalReview(desk, pages_of), folder


def build_scheduled_drafts(settings: Settings):
    """정기 보고서의 예약 실행(ScheduledDrafts, ADR 0147). 예약이 모두 꺼져 있으면 None."""
    from rra.compose_ext._periodical_schedule import build_scheduled_drafts as build

    return build(settings)


def build_run_manager(
    settings: Settings | None = None,
    *,
    repo=None,
    llm=None,
    runner=None,
    renderer=None,
    reviewer=None,
    review_llm=None,
    store=None,
    run_log=None,
    pipeline=None,
    runs_dir=None,
    figures=None,
    first_pass: bool | None = None,
    live_search=None,
    photo_store=None,
):
    """RunManager — 파일 저장소(runs/), 프로세스 간 슬롯, manifest 로그, 실행기, HWPX 렌더러,
    검토 유스케이스(review 단계 키가 있을 때만; 없으면 None → review_skipped).
    pipeline·runs_dir 는 측정(`rra eval`)이 설정과 다른 구성·별도 폴더로 돌릴 때 준다.

    repo·llm 은 바로 만든다. 임베딩 모델은 어댑터가 첫 호출 때 올리므로 상태 조회만 할 때는
    로드되지 않는다 (SentenceTransformerEmbedding.loaded).
    """
    from rra.adapters.logging import FileRunLog
    from rra.adapters.rendering.hwpx_appendix import HwpxAppendix
    from rra.adapters.runs import AsyncioTaskRunner, FileRunStore, FlockPool, FlockSlot
    from rra.application.services import RunManager

    settings = settings or load_settings()
    # runs/ 는 그대로(상대면 cwd). data/ 아래를 지정했을 때만 데이터 폴더로 옮긴다.
    root = data_path(settings, runs_dir or settings.runs_dir, only_prefixed=True)
    compose_cfg = llm_config(settings, "compose")
    pipeline = pipeline or pipeline_config(settings)
    # manifest 에는 선언된 실제 모델명(served_model)을, 없으면 요청용 이름을 남긴다
    model = compose_cfg["served_model"] or compose_cfg["model"]
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    if llm is None:
        llm = build_llm(settings, stage="compose")
    slot = FlockSlot(root / ".generate.lock")  # 로컬 모델 — 프로세스 간 한 번에 하나
    generate = build_generate(settings, repo=repo, llm=llm, pipeline=pipeline, local_slot=slot)
    generate_public = None
    if not auth_config(settings)["include_internal"]:  # 공용 계정 run 은 internal 제외 (레인 A)
        generate_public = build_generate(
            settings,
            repo=public_repository(repo),
            llm=llm,
            reranker=generate.reranker,
            pipeline=pipeline,
            local_slot=slot,
            public=True,
        )
    # [3] Argon 작성이면 run 은 N칸 슬롯(runs.max_concurrent)만, 로컬 단계만 slot 을 잡는다
    # (ADR 0032)
    run_slot = (
        FlockPool(root, runs_config(settings)["max_concurrent"])
        if generate.writes_remotely
        else None
    )
    manager = RunManager(
        generate,
        store or FileRunStore(root),
        slot,
        run_log or FileRunLog(root),
        runner or AsyncioTaskRunner(),
        clock=system.utc_stamp,
        new_token=system.new_token,
        max_queued=int(input_limits(settings).get("max_queued_runs", 3)),
        model=model,
        renderer=renderer or build_renderer(settings),
        line_limits=render_slots(settings).get("line_limits") or {},
        reviewer=reviewer
        if reviewer is not None
        else build_reviewer(settings, llm=review_llm, pipeline=pipeline),
        review_auto=review_policy(settings)["auto"],
        pipeline=pipeline,
        outliner=build_outliner(settings, llm=llm) if pipeline.outline else None,
        usability=usability_config(settings),
        checklists=section_checklists(settings),
        generate_public=generate_public,
        review_budget=build_review_budget(settings),
        figures=_with_local_slot(
            figures if figures is not None else build_figures(settings, llm=llm), slot
        ),
        run_slot=run_slot,
        first_pass=review_policy(settings)["first_pass"] if first_pass is None else first_pass,
        live_search=live_search,  # [4] build_api 가 REST 와 같은 인스턴스(세션 공유)를 준다
        # 현황 사진(ADR 0086) — data/photos (가짜 모드는 메모리)
        photo_store=photo_store if photo_store is not None else build_photo_store(settings),
        photo_settings=photos_config(settings),
        appendix_renderer=HwpxAppendix(),  # 별첨 표 붙이기 (ADR 0116)
    )
    # 2026-10-28 레인 B — ④ 편집의 AI 버튼(보완 질문·빈 2-가-(1) 작성안). Argon 먼저, 로컬은 slot
    # 안에서
    manager.section_questioner = build_section_questioner(settings, llm=llm, local_slot=slot)
    manager.section_questioner_public = manager.section_questioner  # 청크 범위는 run 이 정한다
    manager.policy_cards = build_policy_cards(settings, repo=repo, llm=llm, local_slot=slot)
    manager.local_reviewer = build_local_reviewer(settings, llm=llm, local_slot=slot)
    if generate_public is not None:
        manager.policy_cards_public = build_policy_cards(
            settings, repo=public_repository(repo), llm=llm, local_slot=slot
        )
    return manager


def _with_local_slot(figures, slot):
    """그림 유스케이스의 로컬 모델 호출이 RunManager 와 같은 슬롯(.generate.lock)을 잡게 한다."""
    if figures is not None and figures.local_slot is None:
        figures.local_slot = slot
    return figures


# ── REST API (Step 10, 보안 G) ────────────────────────────
class ApiTokenMissing(RuntimeError):
    """RRA_API_TOKEN 이 없다 — 인증 없는 API 는 띄우지 않는다."""


def build_sessions(settings: Settings | None = None):
    """세션 쿠키 저장소 (프론트엔드 로그인). 미들웨어와 /v1/session 라우트가 같은 것을 쓴다."""
    from rra.adapters.security import SessionStore

    return SessionStore()


_GUEST_AI_BUDGETS: dict[tuple[str, int], Any] = {}


def build_guest_ai_budget(settings: Settings | None = None):
    """공용 계정 하루 AI 호출 카운터(FileDailyBudget, ADR 0069). 가짜 모드면 None.
    상한이 0 이면 막지 않고 세기만 하는 카운터(count_only, ADR 0070) — 기록은 계속 남는다.
    같은 경로·상한은 프로세스 안에서 하나를 나눠 쓴다(미들웨어가 쓰고 /healthz 가 읽는다)."""
    from rra.adapters.llm.daily_budget import FileDailyBudget

    settings = settings or load_settings()
    limit = auth_config(settings)["limits"]["guest_ai_calls_per_day"]
    if settings.fake_llm:
        return None
    path = data_location(settings, "guest_ai_calls")
    key = (str(path), limit)
    if key not in _GUEST_AI_BUDGETS:
        _GUEST_AI_BUDGETS[key] = FileDailyBudget(path, limit, count_only=limit <= 0)
    return _GUEST_AI_BUDGETS[key]


USAGE_COUNTERS = {  # /healthz usage 칸 이름 → 하루 카운터 파일(data_location 키)
    "guest_ai_calls": "guest_ai_calls",
    "gemini_calls": "llm_budget",
    "figure_images": "figure_budget",
    "kipris_calls": "kipris_calls",
}


def build_usage_reader(settings: Settings | None = None):
    """오늘 사용량을 읽는 함수 → {"guest_ai_calls": n, "gemini_calls": n, "figure_images": n,
    "kipris_calls": n} (ADR 0070). 하루 카운터 파일({"date","count"})의 오늘 값만 읽는다 — 숫자뿐,
    아이디·접속 주소·내용 없음. 파일이 없으면 0. 가짜 모드면 None(칸을 내지 않는다)."""
    from rra.adapters.llm.daily_budget import FileDailyBudget

    settings = settings or load_settings()
    if settings.fake_llm:
        return None
    readers = {
        name: FileDailyBudget(data_location(settings, key), 0, count_only=True)
        for name, key in USAGE_COUNTERS.items()
    }

    def usage() -> dict[str, int]:
        return {name: reader.used() for name, reader in readers.items()}

    return usage


def api_middlewares(
    settings: Settings, token: str, *, sessions=None, guard=None, clock=None, guest_ai_budget=None
) -> list[tuple[type, dict[str, Any]]]:
    """등록 순서(안쪽부터): 공용 계정 AI 상한 → 인증 → 본문 상한 → 헤더 → 접근 로그(4xx·5xx 만).

    `guard` 는 로그인 유스케이스의 LoginGuard — 틀린 헤더 토큰도 같은 접속자 IP 창에 센다.
    `clock` 은 그 판정에 쓸 시계(시험용, 기본 time.time — 로그인 유스케이스와 같아야 한다).

    FastAPI.add_middleware 는 마지막에 넣은 것이 바깥이 된다.
    → 접근 로그가 가장 바깥에서 모든 응답 상태를 본다.
    """
    from rra.adapters.security import (
        AccessLogMiddleware,
        BodyLimitMiddleware,
        GuestAiCapMiddleware,
        SecurityHeadersMiddleware,
        TokenAuthMiddleware,
    )

    limits = input_limits(settings)
    api = api_config(settings)
    outer_to_inner = [
        (
            AccessLogMiddleware,
            {
                "trust_cf": api["trust_cf_connecting_ip"],
                "trust_forwarded": api["trust_forwarded_from_loopback"],
            },
        ),
        (SecurityHeadersMiddleware, {}),
        (
            BodyLimitMiddleware,
            {
                "max_bytes": int(limits.get("api_max_body_bytes", 64 * 1024)),
                "path_limits": _photo_body_limits(settings),  # 사진 올리기만 (ADR 0086)
                # 작업 문서 저장·기능의 파일 올리기 (ADR 0092)
                "pattern_limits": _workspace_body_limits(settings),
            },
        ),
        (
            TokenAuthMiddleware,
            {
                "token": token,
                "sessions": sessions,
                "public_origin": api["public_origin"],
                "trust_cf": api["trust_cf_connecting_ip"],
                "trust_forwarded": api["trust_forwarded_from_loopback"],
                "guard": guard,
                **({"clock": clock} if clock is not None else {}),
            },
        ),
        # 인증이 채운 주체(rra_principal)를 읽어야 하므로 인증보다 안쪽 (ADR 0069)
        (GuestAiCapMiddleware, {"budget": guest_ai_budget}),
    ]
    return list(reversed(outer_to_inner))


FAKE_MODE_WARNING = (
    "="
    * 72
    + "\n!!  RRA_FAKE_LLM=1 — 가짜 모드. 가짜 LLM(작성·검토)·메모리 저장소. 결과는 더미이며\n"
    "!!  어떤 자료도 검색·저장하지 않는다. e2e 테스트·스키마 추출 전용. 운영 기동 금지.\n"
    + "="
    * 72
)


def _fake_policy() -> tuple[list[Any], list[Any]]:
    """가짜 모드 정책 자료 3건(국토부·공사 전략·감사원) — 정책적 중요도 작성안 e2e 경로."""
    from datetime import date

    from rra.domain.models import Chunk, Document

    rows = [
        (
            "molit:fake-plan",
            "molit",
            "policy",
            "철도 안전 강화 계획 (가짜)",
            "정부는 노후 궤도의 검측 고도화와 보수 체계 개선으로 철도 안전을 높이려 함.",
            "https://www.molit.go.kr/fake-plan",
        ),
        (
            "korail_web:fake-strategy",
            "korail_web",
            "policy",
            "공사 중장기 경영목표 (가짜)",
            "공사는 데이터 기반 궤도 유지보수로 안전 수준과 보수 효율을 함께 높이려 함.",
            "https://info.korail.com/fake-strategy",
        ),
        (
            "bai:fake-audit",
            "bai",
            "audit",
            "철도 시설 유지관리 실태 감사 (가짜)",
            "감사원은 궤도 틀림 보수가 주기 위주라 위험 구간 대응이 늦다고 지적함.",
            "https://www.bai.go.kr/fake-audit",
        ),
    ]
    docs = [
        Document(
            doc_id=d,
            source=src,
            doc_type=dt,
            title=title,
            body=body,
            pub_date=date(2025, 3, 1),
            url=url,
            orgs=["external"],
        )
        for d, src, dt, title, body, url in rows
    ]
    chunks = [
        Chunk(chunk_id=f"{d}#0", doc_id=d, ordinal=0, text=body, basis="full_text")
        for d, _, _, _, body, _ in rows
    ]
    # 공사 사전정보공표 연구용역(사내 발주) — 정책 근거 추천·작성안에 나오면 안 된다 (ADR 0040, e2e)
    research = Document(
        doc_id="korail_web:fake-research",
        source="korail_web",
        doc_type="procurement",
        title="궤도 보수 수송수요 예측 연구 (가짜 연구용역)",
        body="궤도 검측 이력으로 보수 체계와 안전 수준을 높이는 방안을 연구함.",
        pub_date=date(2025, 3, 1),
        url="https://info.korail.com/fake-research",
        orgs=["korail"],
        raw={"menu": "preinfo", "native_id": "preinfo:55:1", "doc_class": "research_service"},
    )
    docs.append(research)
    chunks.append(
        Chunk(
            chunk_id="korail_web:fake-research#0",
            doc_id=research.doc_id,
            ordinal=0,
            text=research.body or "",
            basis="full_text",
        )
    )
    return docs, chunks


_FAKE_POLICY_DOCS, _FAKE_POLICY_CHUNKS = _fake_policy()


def _fake_series() -> list[Any]:
    """가짜 모드 ② 같은 연작 표본 (ADR 0043) — 제목이 연도만 다른 사내 과제 3판(한 판은
    알리오에도)과 다른 과제 하나. 청크 없이 문서만(precheck 에만 잡힌다). 낱말은 다른 e2e
    아이디어와 겹치지 않게 "광역철도·수송수요예측" 만 쓴다."""
    from rra.domain.models import Document

    def doc(doc_id: str, title: str, source: str = "own") -> Document:
        return Document(
            doc_id=doc_id,
            source=source,
            doc_type="rnd_project" if source == "own" else "internal_report",
            title=title,
            body=f"{title} — 광역철도 수송수요예측 연작 표본",
            orgs=["korail"],
            text_basis="summary",
        )

    return [
        doc("own:fake-series-2023", "2023년도 광역철도 수송수요예측 (가짜)"),
        doc("own:fake-series-2024", "2024년도 광역철도 수송수요예측 (가짜)"),
        doc("alio:fake-series-2024", "2024년도 광역철도 수송수요예측 (가짜)", "alio"),
        doc("own:fake-series-2025", "광역철도 2025년도 수송수요예측 (가짜)"),
        doc("own:fake-series-other", "광역철도 신설역 개통 효과 분석 (가짜)"),
    ]


_FAKE_SERIES_DOCS = _fake_series()


def build_fake_parts(settings: Settings):
    """가짜 모드(RRA_FAKE_LLM=1) 부품 — 가짜 LLM·메모리 저장소·시드 문서. adapters/fake."""
    from datetime import date

    from rra.adapters.fake import (
        FakeImageGenerator,
        InMemoryDocumentRepository,
        InMemoryPhotoStore,
        InMemoryPhotoUploadLog,
        InMemoryRunStore,
        NoopRunLog,
        ScriptedAuthStore,
        ScriptedComposeLLM,
        ScriptedNtisInsights,
        ScriptedReviewLLM,
    )
    from rra.application.usecases.ntis_insights import NtisProjectInsights
    from rra.domain.models import Chunk, Document

    repo = InMemoryDocumentRepository()
    repo.seed(
        [
            Document(
                doc_id="alio:fake-1",
                source="alio",
                doc_type="internal_report",
                title="궤도 상태 자동 감지 연구 (가짜)",
                body="궤도 틀림을 자동으로 감지하는 사내 연구 요약",
                orgs=["korail"],
                department="철도연구원",
                text_basis="summary",
                visibility="internal",
            ),
            Document(
                doc_id="openalex:fake-1",
                source="openalex",
                doc_type="paper",
                title="Track geometry degradation (fake)",
                abstract="Track geometry degradation rate from inspection history",
                orgs=["external"],
                text_basis="abstract",
            ),
            # NTIS 과제검색 문서 → 유사과제 티어 national_rnd (② "주요 성과"·"NTIS 추천" e2e 경로).
            # 청크 없이 문서만 — precheck(find_similar) 에는 잡히고 생성 근거(hybrid_search) 에는
            # 안 들어간다
            Document(
                doc_id="ntis:fake-1",
                source="ntis",
                doc_type="rnd_project",
                title="궤도 틀림 진행 예측 국가R&D 과제 (가짜)",
                abstract="궤도 틀림 진행 속도를 예측해 보수 우선순위를 정하는 국가R&D 과제 요약",
                orgs=["external"],
                text_basis="abstract",
                raw={"kind": "national_rnd", "project_no": "fake-1"},
            ),
            # ScienceON 논문 → 유사과제 판정이 아니라 ② "관련 연구"(참고) 목록 (ADR 0028). 청크 없이
            # 문서만.
            Document(
                doc_id="scienceon:fake-1",
                source="scienceon",
                doc_type="paper",
                title="궤도 틀림 진행 속도 추정 논문 (가짜)",
                abstract="검측 이력으로 궤도 틀림 진행 속도를 추정하는 국내 논문 초록",
                orgs=["external"],
                pub_date=date(2024, 5, 1),
                url="https://scienceon.kisti.re.kr/fake-1",
                text_basis="abstract",
            ),
            *_FAKE_POLICY_DOCS,
            *_FAKE_SERIES_DOCS,
        ],
        [
            Chunk(
                chunk_id="alio:fake-1#0",
                doc_id="alio:fake-1",
                ordinal=0,
                text="궤도 틀림을 자동으로 감지하는 사내 연구 요약",
                basis="summary",
                visibility="internal",
            ),
            Chunk(
                chunk_id="openalex:fake-1#0",
                doc_id="openalex:fake-1",
                ordinal=0,
                text="Track geometry degradation rate from inspection history",
                basis="abstract",
            ),
            *_FAKE_POLICY_CHUNKS,
        ],
        when="2026-10-26",
    )
    ntis = ScriptedNtisInsights()
    return {
        "repo": repo,
        "llm": ScriptedComposeLLM(),
        "review_llm": ScriptedReviewLLM(),
        "store": InMemoryRunStore(),
        "run_log": NoopRunLog(),
        "ntis_insights": NtisProjectInsights(ntis, ntis, repo=repo),
        "auth": ScriptedAuthStore(),  # e2e 고정 계정 — 실제 data/auth 를 쓰지 않는다
        "images": FakeImageGenerator(),  # [G] 그림: 밑그림을 그대로 돌려준다 (외부 호출 없음)
        # 현황 사진(ADR 0086): 메모리 저장소·올리기 기록 (data/photos 에 쓰지 않는다)
        "photo_store": InMemoryPhotoStore(photos_config(settings)),
        "photo_log": InMemoryPhotoUploadLog(),
    }


def build_api(
    settings: Settings | None = None,
    *,
    repo=None,
    llm=None,
    runner=None,
    static_dir: Path | None = None,
    sse_poll_sec: float = 1.0,
    compose_ext_package: str | None = None,
    route_ext_package: str | None = None,
    today=None,
):
    """FastAPI 앱. 토큰이 없으면 ApiTokenMissing (G: 인증 필수). RRA_FAKE_LLM=1 이면 가짜 부품."""
    from rra.adapters.security import client_ip
    from rra.compose_ext._backup import build_backup_watch
    from rra.compose_ext._photo_audit import build_photo_audit
    from rra.entrypoints.api import create_app
    from rra.entrypoints.api.app import SessionAuth

    settings = settings or load_settings()
    token = settings.api_token.get_secret_value().strip() if settings.api_token else ""
    if not token:
        raise ApiTokenMissing(
            "RRA_API_TOKEN 이 없습니다 — .env 에 넣고 다시 실행하십시오 (보안 G)."
        )
    fake = build_fake_parts(settings) if settings.fake_llm else None
    if fake is not None:
        repo = repo or fake["repo"]
        llm = llm or fake["llm"]
        live = build_live_search(settings, repo=repo)  # [4] 가짜 자료원·규칙 키워드
        manager = build_run_manager(
            settings,
            repo=repo,
            llm=llm,
            runner=runner,
            review_llm=fake["review_llm"],
            store=fake["store"],
            run_log=fake["run_log"],
            figures=build_figures(settings, llm=llm, images=fake["images"]),
            # 가짜 모드는 e2e 화면(③ Argon 1차 검토·v2)을 계속 보여 주려고 1차 검토를 켠다.
            # 배포 기본(review.first_pass: off, ADR 0032)과 다르다
            first_pass=True,
            live_search=live,
            photo_store=fake["photo_store"],
        )
    else:
        if repo is None:
            repo = build_repository(build_embedding(settings), settings)
        live = build_live_search(settings, repo=repo)  # [4] REST·run 이 세션을 공유한다
        manager = build_run_manager(settings, repo=repo, llm=llm, runner=runner, live_search=live)
    sessions = build_sessions(settings)
    # 로그인과 헤더 토큰 검사(미들웨어)가 같은 잠금 기록(LoginGuard)을 쓴다
    login = build_login(settings, store=fake["auth"] if fake else None)
    guest_ai_budget = build_guest_ai_budget(settings)  # 가짜 모드면 None, 상한 0 이면 세기만
    static = static_dir if static_dir is not None else Path(settings.static_dir)
    slot = getattr(manager.generate, "local_slot", None)  # 로컬 모델 — 생성과 같은 슬롯
    # ② 판정(레인 A): AI 같음 판정 + 핵심 키워드(실시간 검색과 같은 LiveKeywordMaker)
    precheck = build_precheck(
        settings, repo=repo, judge=True, llm=llm, local_slot=slot, keyword_source=live.keywords
    )
    # ADR 0059 스위치(facets·idf_weighting·synonyms) — 모두 false(기본)면 무변화
    precheck = apply_overlap_switches(precheck, settings, local_slot=slot)
    pipeline = pipeline_config(settings)
    auth = auth_config(settings)
    guest_services = None
    if not auth["include_internal"]:  # 공용 계정용 — internal 을 뺀 저장소로 같은 유스케이스
        guest_services = build_scoped_services(
            settings,
            public_repository(repo),
            llm=llm,
            ntis_insights=fake["ntis_insights"] if fake else None,
            local_slot=slot,
            keyword_source=live.keywords,
            live=live,
        )
    # ADR 0065 문제 정의 카드 — 꺼져 있으면 진단은 status="off", 카드를 받는 단계는 카드를 무시한다.
    # 수정 짝·선택 기록 저장소는 진단·수정·REST 가 같은 것을 쓴다(가짜 모드는 메모리).
    choice_log = build_choice_log(settings)
    card_reuse = build_card_reuse(settings)  # 진단·고정이 같은 저장소를 쓴다(가짜 모드는 메모리)
    card_kwargs = dict(
        repo=repo,
        llm=llm,
        local_slot=slot,
        embedding=getattr(repo, "embedding", None),  # API 가 이미 띄운 임베딩(새로 띄우지 않는다)
        edit_log=build_card_edit_log(settings),
        class_count=build_patent_class_count(settings)
        if _problem_card_config(settings).enabled
        else None,
    )
    # 과제 폴더·기능 확장 (ADR 0092) — RunManager 와 같은 저장소. 확장 모듈은 부품 묶음만 받는다
    projects = build_project_manager(settings, store=manager.store, runs=manager, today=today)
    forms = build_forms(settings)
    form_renderer = build_form_renderer(settings)
    parts = build_workspace_parts(
        settings,
        manager=manager,
        projects=projects,
        repo=repo,
        live_search=live,
        llm=llm if fake is not None else None,
        forms=forms,
        form_renderer=form_renderer,
    )
    if today is not None:  # 시험용 시계 — 과제 폴더와 확장 모듈이 같은 "오늘"을 본다
        parts.today = today
    extensions = build_extensions(
        parts, **({"package": compose_ext_package} if compose_ext_package else {})
    )
    return create_app(
        manager=manager,
        precheck=precheck,
        projects=projects,
        forms=forms,
        form_renderer=form_renderer,
        list_forms=build_list_forms(settings, forms=forms, renderer=form_renderer),
        notifier=parts.notifier,
        daily_jobs=parts.daily_jobs,
        backup_watch=build_backup_watch(settings, notifier=parts.notifier),
        photo_audit=build_photo_audit(settings, notifier=parts.notifier, store=manager.store),
        photo_sweep=build_daily_photo_sweep(settings),
        extensions=extensions,
        route_ext_package=route_ext_package,
        today=parts.today,
        problem_diagnosis=build_problem_diagnosis(settings, reuse=card_reuse, **card_kwargs),
        card_pin=card_reuse.pin if card_reuse is not None else None,
        card_editor=build_card_editor(settings, choice_log=choice_log, **card_kwargs),
        policy_suggest=build_policy_suggest(settings, repo=repo),
        notice_match=build_notice_match(settings, repo=repo),
        differentiate=build_differentiator(settings, repo=repo, llm=llm, local_slot=slot),
        recommend=build_recommender(
            settings,
            repo=repo,
            llm=llm,
            precheck=precheck,
            local_slot=slot,
            card_check=build_card_check(
                settings, precheck=precheck, repo=repo, llm=llm, local_slot=slot
            ),
            **_novelty_kwargs(settings, repo=repo, precheck=precheck, live=live),
        ),
        recommend_auto=recommend_policy(settings)["auto"],
        clarify=build_clarifier(settings, llm=llm, local_slot=manager.slot)
        if pipeline.clarify
        else None,
        policy_cards=build_policy_cards(settings, repo=repo, llm=llm, local_slot=manager.slot),
        structure=build_structurer(settings, llm=llm),
        compare=build_comparer(settings, repo=repo, precheck=precheck, llm=llm, local_slot=slot),
        polish=build_polisher(settings, llm=llm, local_slot=slot),
        choice_log=choice_log,
        brief=build_briefer(settings, repo=repo, llm=llm),
        ntis_insights=fake["ntis_insights"] if fake else build_ntis_insights(settings, repo=repo),
        repo=repo,
        login=login,
        auth_limits=auth["limits"],
        trust_cf=auth["trust_cf_connecting_ip"],
        trust_forwarded=auth["trust_forwarded_from_loopback"],
        client_ip=client_ip,
        guest_services=guest_services,
        user=LOCAL_USER,
        middlewares=api_middlewares(
            settings, token, sessions=sessions, guard=login.guard, guest_ai_budget=guest_ai_budget
        ),
        guest_ai_budget=guest_ai_budget,
        usage=build_usage_reader(settings),
        query_max_chars=int(input_limits(settings).get("query_max_chars", 500)),
        on_shutdown=_closing(manager.generate.llm, *extensions.values()),
        session_auth=SessionAuth(token, sessions),
        public_origin=api_config(settings)["public_origin"],
        static_dir=static,
        sse_poll_sec=sse_poll_sec,
        fake_mode=fake is not None,
        snapshot_status=build_korail_web_source(settings).status,
        notice_snapshot_status=build_rnd_notice_source(settings).status,
        availability_notices=build_source_availability(settings).notices,
        version=build_version_info(settings),
        llm_health=build_llm_health(settings),
        ops_status=build_ops_status(settings),
        live_search=live if live.enabled else None,
        photo_staging=build_photo_staging(
            settings,
            store=manager.photo_store,
            log=fake["photo_log"] if fake else None,
        ),
    )


def build_version_info(settings: Settings | None = None) -> dict[str, Any]:
    """배포 버전 — data/deploy/version.json(tools/deploy.sh), 없으면 git HEAD + 시작 시각."""
    from rra.adapters.deploy import read_version

    settings = settings or load_settings()
    return read_version(
        data_location(settings, "deploy_version"), repo_root=Path(__file__).parents[2]
    )


def build_scoped_services(
    settings: Settings,
    repo,
    *,
    llm=None,
    ntis_insights=None,
    local_slot=None,
    keyword_source=None,
    live=None,
) -> dict[str, Any]:
    """공용 계정(guest)용 서비스 묶음 — 같은 유스케이스를 internal 제외 저장소로 조립 (레인 A).
    키는 create_app 의 인자 이름과 같다. live 는 REST 의 LiveSearch(새 과제 추천 갈래의
    새로움 확인·유추 검색이 키워드를 함께 쓴다, ADR 0057) — 없으면 novel 은 저장 자료만."""
    precheck = build_precheck(
        settings,
        repo=repo,
        judge=True,
        llm=llm,
        local_slot=local_slot,
        keyword_source=keyword_source,
    )
    precheck = apply_overlap_switches(precheck, settings, local_slot=local_slot)  # ADR 0059
    return {
        "repo": repo,
        "precheck": precheck,
        "policy_suggest": build_policy_suggest(settings, repo=repo),
        "policy_cards": build_policy_cards(settings, repo=repo, llm=llm),
        "notice_match": build_notice_match(settings, repo=repo),
        "differentiate": build_differentiator(settings, repo=repo, llm=llm, local_slot=local_slot),
        "recommend": build_recommender(
            settings,
            repo=repo,
            llm=llm,
            precheck=precheck,
            local_slot=local_slot,
            card_check=build_card_check(
                settings, precheck=precheck, repo=repo, llm=llm, local_slot=local_slot
            ),
            **_novelty_kwargs(
                settings, repo=repo, precheck=precheck, live=live, include_internal=False
            ),
        ),
        "compare": build_comparer(
            settings, repo=repo, precheck=precheck, llm=llm, local_slot=local_slot
        ),
        "brief": build_briefer(settings, repo=repo, llm=llm),
        "ntis_insights": ntis_insights
        if ntis_insights is not None
        else build_ntis_insights(settings, repo=repo),
    }


def build_api_schema(settings: Settings | None = None) -> dict[str, Any]:
    """OpenAPI 스키마 (프론트 타입 생성용). 가짜 부품으로 앱을 만들어 토큰·DB 없이 추출한다."""
    from pydantic import SecretStr

    settings = settings or load_settings()
    schema_settings = settings.model_copy(
        update={"fake_llm": True, "api_token": SecretStr("schema-only-not-a-token")}
    )
    return build_api(schema_settings).openapi()


def build_usage_report(settings: Settings | None = None, *, store=None):
    """UsageReport — runs/ 의 usage.json 집계 (`rra usage report`). store 를 주면 그대로(테스트)."""
    from rra.adapters.runs import FileRunStore
    from rra.application.usecases.usage_report import UsageReport

    settings = settings or load_settings()
    return UsageReport(store or FileRunStore(Path(settings.runs_dir)))


def build_purge_runs(settings: Settings | None = None, *, clock=None):
    """PurgeRuns — security.yaml retention_days 로 만료 run 폴더 삭제 (`rra runs purge`)."""
    from rra.adapters.runs import FileRunStore
    from rra.application.usecases.purge_runs import PurgeRuns

    settings = settings or load_settings()
    return PurgeRuns(
        FileRunStore(Path(settings.runs_dir)),
        retention_days(settings),
        clock=clock or system.utc_now,
        photos=build_photo_store(settings),  # 현황 사진 폴더도 함께 지운다 (ADR 0086)
    )


# ── 현황 사진 (ADR 0086) ───────────────────────────────────
def _photo_body_limits(settings: Settings) -> dict[str, tuple[int, str, str]]:
    """POST /v1/photos 의 몸통 상한 = 한 장 상한 + 여유 4KB (다른 경로는 전역 상한 그대로)."""
    from rra.domain.rules.photo_intake import problem as photo_problem

    cfg = photos_config(settings)
    too_large = photo_problem("photo_too_large", max_mb=f"{cfg.max_upload_mb:g}")
    return {"/v1/photos": (cfg.max_upload_bytes + 4096, too_large.detail, too_large.code)}


def _photo_generate_kwargs(settings: Settings) -> dict[str, Any]:
    cfg = photos_config(settings)
    return {
        "photo_sections": tuple(cfg.sections),
        "photo_default": cfg.default_section,
        "photos_enabled": cfg.enabled,
    }


def build_photo_store(settings: Settings | None = None):
    """사진 저장소 — data/photos (위치 표 `photos`)."""
    from rra.adapters.photos.file_store import FilePhotoStore

    settings = settings or load_settings()
    return FilePhotoStore(data_location(settings, "photos"), photos_config(settings))


def build_photo_staging(settings: Settings | None = None, *, store=None, log=None):
    """① 보관함 올리기 — 격리 자식 다시 인코딩·올리기 횟수 기록·임시 파일 폴더."""
    from rra.adapters.photos.intake import SandboxPhotoIntake
    from rra.adapters.photos.spool import PhotoSpool
    from rra.adapters.photos.upload_log import FilePhotoUploadLog
    from rra.application.usecases.photos import PhotoStaging

    settings = settings or load_settings()
    cfg = photos_config(settings)
    file_backed = store is None or hasattr(store, "tmp_dir")
    store = store if store is not None else build_photo_store(settings)
    return PhotoStaging(
        store,
        SandboxPhotoIntake(cfg),
        log if log is not None else FilePhotoUploadLog(data_location(settings, "photo_uploads")),
        cfg,
        # 올리는 동안의 이름 없는 임시 파일 — 데이터 폴더 안(같은 디스크), 처음 올릴 때 만든다
        spool=PhotoSpool(data_location(settings, "photos") / "tmp" if file_backed else None),
        clock=system.utc_now,
    )


def build_photo_sweep(settings: Settings | None = None, *, store=None):
    """보관함 72시간 정리 + 제안서가 없어진 사진 폴더 정리 (`rra photos sweep`, 백업 앞)."""
    from rra.adapters.runs import FileRunStore
    from rra.application.usecases.photos import SweepPhotos

    settings = settings or load_settings()
    store = store if store is not None else build_photo_store(settings)
    root = data_path(settings, settings.runs_dir, only_prefixed=True)
    return SweepPhotos(store, FileRunStore(root), clock=system.utc_now)


def build_daily_photo_sweep(settings: Settings):
    """사진 정리를 하루 한 번 할 일로 (ADR 0154). 가짜 모드는 사진을 메모리에 두므로 None."""
    from rra.application.usecases.photos import SweepPhotosDaily

    return None if settings.fake_llm else SweepPhotosDaily(build_photo_sweep(settings))


def _local_fallback(settings: Settings, *, remote: bool, llm=None):
    """Argon 단계의 로컬 대체(compose 단계, 레인 A). 이미 로컬이거나 llm 을 주었으면 None."""
    if not remote or llm is not None:
        return None
    try:
        return build_llm(settings, stage="compose")
    except (LLMUnavailable, KeyError, ValueError):
        return None


def build_differentiator(settings: Settings | None = None, *, repo=None, llm=None, local_slot=None):
    """기능 2 유스케이스(Differentiate). differentiate 단계 LLM(기본 gemini) 키가 없으면
    compose(로컬) 모델로 대신하고 fallback_local=True. llm 을 주면 그대로 쓴다(테스트용)."""
    from rra.application.usecases.differentiate import Differentiate

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    stage, fallback = "differentiate", False
    try:
        available = llm_available(settings, stage=stage)
    except KeyError:
        available = False
    if not available:
        stage, fallback = "compose", True
    cfg = llm_config(settings, stage)
    local = _local_fallback(settings, remote=not fallback, llm=llm)
    if llm is None:
        llm = build_llm(settings, stage=stage)
    return Differentiate(
        llm,
        build_prompt_library(settings),
        repo,
        include_internal=review_policy(settings)["include_internal"],
        provider=cfg["provider"],
        model=cfg["served_model"] or cfg["model"],
        fallback_local=fallback,
        local=local,
        local_slot=local_slot,
    )


def _stage_or_local(settings: Settings, stage: str) -> tuple[str, bool]:
    """단계 키가 없으면 compose(로컬)로 — (실제 단계, fallback_local)."""
    try:
        available = llm_available(settings, stage=stage)
    except KeyError:
        available = False
    return (stage, False) if available else ("compose", True)


def build_structurer(settings: Settings | None = None, *, llm=None):
    """U2 간편 입력(StructureIdea) — compose(로컬) 모델. usability.quick_input 이 꺼지면 None."""
    from rra.application.usecases.structure_idea import StructureIdea

    settings = settings or load_settings()
    if not usability_config(settings).quick_input:
        return None
    cfg = llm_config(settings, "compose")
    if llm is None:
        llm = build_llm(settings, stage="compose")
    return StructureIdea(
        llm,
        build_prompt_library(settings),
        provider=cfg["provider"],
        model=cfg["served_model"] or cfg["model"],
    )


def build_comparer(
    settings: Settings | None = None, *, repo=None, precheck=None, llm=None, local_slot=None
):
    """U4 차별성 비교표(CompareProjects). usability.comparison 이 꺼지면 None. 기존 과제 칸은
    CellExtractor(Argon → 로컬 → 규칙, 레인 A)가 원문에서 뽑는다. llm 을 주면 그것만 Argon
    자리로."""
    from rra.application.usecases.compare_projects import CompareProjects
    from rra.application.usecases.extract_cells import CellExtractor

    settings = settings or load_settings()
    if not usability_config(settings).comparison:
        return None
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    primary, local = _argon_and_local(settings, llm=llm)
    extractor = CellExtractor(
        primary=primary,
        local=local,
        include_internal=review_policy(settings)["include_internal"],
        local_slot=local_slot,
    )
    return CompareProjects(
        repo,
        precheck=precheck or build_precheck(settings, repo=repo),
        extractor=extractor,
    )


def _argon_and_local(settings: Settings, *, llm=None):
    """② AI 기능 공용 — (Argon, 로컬). Argon = overlap.yaml judgment.stage(기본 review: gemini 면
    일일 예산·공유 호출 제한기), 로컬 = judgment.local_stage. llm 을 주면(가짜 모드·테스트) (llm,
    None)."""
    if llm is not None:
        return llm, None
    cfg = same_judgment_config(settings)
    primary = local = None
    if llm_available(settings, stage=cfg["stage"]):
        try:
            primary = build_llm(settings, stage=cfg["stage"])
        except (LLMUnavailable, KeyError, ValueError):
            primary = None
    if cfg["local_stage"]:
        try:
            local = build_llm(settings, stage=cfg["local_stage"])
        except (LLMUnavailable, KeyError, ValueError):
            local = None
    return primary, local


def build_polisher(settings: Settings | None = None, *, llm=None, local_slot=None):
    """② 과제안 [AI로 다듬기](PolishField, 레인 A) — Argon → 로컬. 둘 다 없으면 None."""
    from rra.application.usecases.polish_field import PolishField

    settings = settings or load_settings()
    primary, local = _argon_and_local(settings, llm=llm)
    if primary is None and local is None:
        return None
    return PolishField(primary=primary, local=local, local_slot=local_slot)


def build_choice_log(settings: Settings | None = None):
    """② 유사과제 선택 기록(JSONL, 레인 A). 가짜 모드는 메모리(데이터 폴더를 건드리지 않는다)."""
    from rra.adapters.logging.choice_log import JsonlChoiceLog, MemoryChoiceLog

    settings = settings or load_settings()
    if settings.fake_llm:
        return MemoryChoiceLog()
    return JsonlChoiceLog(data_location(settings, "similar_choices"))


def build_feedback_stats(settings: Settings | None = None):
    """`rra feedback stats` — 선택 기록·과제안 측정 파일을 읽기만 해서 개수를 센다(ADR 0056
    2026-11-04 덧붙임). 시험 계정 줄은 기본 제외."""
    from rra.adapters.logging.feedback_reader import JsonlFeedbackReader
    from rra.application.usecases.feedback_stats import FeedbackStats

    settings = settings or load_settings()
    return FeedbackStats(
        JsonlFeedbackReader(
            data_location(settings, "similar_choices"),
            data_location(settings, "recommend_metrics"),
        )
    )


def build_briefer(settings: Settings | None = None, *, repo=None, llm=None):
    """U5 선행연구 브리핑(BriefPriorWork) — stage brief(기본 gemini), 키 없으면 compose(로컬)로
    fallback_local=True. usability.brief 가 꺼지면 None. llm 을 주면 그대로 쓴다(테스트용)."""
    from rra.application.usecases.brief_prior_work import BriefPriorWork

    settings = settings or load_settings()
    if not usability_config(settings).brief:
        return None
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    stage, fallback = _stage_or_local(settings, "brief")
    cfg = llm_config(settings, stage)
    if llm is None:
        llm = build_llm(settings, stage=stage)
    generate = build_generate(settings, repo=repo, llm=llm)  # retrieve 만 쓴다
    return BriefPriorWork(
        llm,
        build_prompt_library(settings),
        repo,
        retrieve=generate.retrieve,
        include_internal=review_policy(settings)["include_internal"],
        provider=cfg["provider"],
        model=cfg["served_model"] or cfg["model"],
        fallback_local=fallback,
        keywords=keyword_rule(settings),
    )


def build_clarifier(settings: Settings | None = None, *, llm=None, local_slot=None):
    """③ 입력 보강 질문 유스케이스(Q1, ClarifyInput) — Argon(review 단계) 먼저, 실패하면 로컬
    (clarify 단계), 둘 다 실패하면 앱 점검 질문 + 사유(2026-10-28 레인 B). 호출자는
    pipeline.clarify 가 켜져 있을 때만 부른다(꺼져 있으면 상태 off)."""
    from rra.application.usecases.clarify_input import ClarifyInput

    settings = settings or load_settings()
    ask = build_argon_first(settings, llm=llm, local_slot=local_slot)
    return ClarifyInput(
        ask.local,
        build_prompt_library(settings),
        argon=ask.argon,
        checklists=section_checklists(settings),
        local_gate=ask.local_gate,
        argon_model=ask.argon_model,
        local_model=ask.local_model,
        card_config=_problem_card_config(settings),
    )


def _problem_card_config(settings: Settings):
    """문제 정의 카드 설정(ADR 0065, config/problem_card.yaml) — 기본 꺼짐."""
    from rra.config_loader import problem_card_config

    return problem_card_config(settings)


def build_card_check(
    settings: Settings | None = None, *, precheck, repo, llm=None, local_slot=None
):
    """② 차별화 과제안 카드 겹침 재판정(CardOverlapCheck, ADR 0039) — 카드 글로 ② 규칙 판정
    (precheck.rule_stage: 검색 → reranker → 아이디어 핵심 키워드) → Argon 같음 판정(→ 로컬 → 규칙).
    overlap.yaml judgment.cards 가 꺼져 있거나 precheck 에 rule_stage 가 없으면 None(종전 자기 중복
    검사)."""
    from rra.application.usecases.card_overlap import CardOverlapCheck

    settings = settings or load_settings()
    cfg = same_judgment_config(settings)
    if not cfg["cards"] or not hasattr(precheck, "rule_stage"):
        return None

    async def probe(req, core):
        result = await precheck.rule_stage(
            req, core_keywords=list(core) or None, keywords=False, research=False
        )
        return list(result.alerts)

    primary, local = _argon_and_local(settings, llm=llm)
    return CardOverlapCheck(
        probe=probe,
        primary=primary,
        local=local,
        repo=repo,
        include_internal=review_policy(settings)["include_internal"],
        local_slot=local_slot,
    )


def build_recommender(
    settings: Settings | None = None,
    *,
    repo=None,
    llm=None,
    precheck=None,
    local_slot=None,
    card_check=None,
    novelty=None,
    analogies=None,
):
    """차별화 과제 추천 유스케이스(RecommendProjects, ADR 0012). novelty·analogies 는 새 과제 추천
    갈래의 새로움 확인·유추 검색(build_novelty, ADR 0057) — 없으면 novel 은 저장 자료만.

    recommend 단계 LLM(기본 gemini) 키가 없으면 compose(로컬) 모델로 대신하고 fallback_local=True.
    근거 검색은 GenerateProposal.retrieve(관련도 하한·자료원별 최소 보장), 자기 중복 검사는
    precheck.
    llm 을 주면 그대로 쓴다(테스트용).
    REST·CLI·MCP·Streamlit 이 모두 이 함수로 만들므로 측정 줄(build_recommend_metrics)도
    모두 남는다.
    """
    from rra.application.usecases.recommend_projects import RecommendProjects

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    stage, fallback = "recommend", False
    try:
        available = llm_available(settings, stage=stage)
    except KeyError:
        available = False
    if not available:
        stage, fallback = "compose", True
    cfg = llm_config(settings, stage)
    local = _local_fallback(settings, remote=not fallback, llm=llm)
    if llm is None:
        llm = build_llm(settings, stage=stage)
    generate = build_generate(settings, repo=repo, llm=llm)  # retrieve 만 쓴다 (LLM 호출 없음)
    return RecommendProjects(
        llm,
        build_prompt_library(settings),
        repo,
        precheck=precheck or build_precheck(settings, repo=repo),
        retrieve=generate.retrieve,
        include_internal=review_policy(settings)["include_internal"],
        provider=cfg["provider"],
        model=cfg["served_model"] or cfg["model"],
        fallback_local=fallback,
        self_overlap_mode=recommend_policy(settings)["self_overlap"],
        local=local,
        local_slot=local_slot,
        card_check=card_check,
        metrics=build_recommend_metrics(settings),
        novelty=novelty,
        analogies=analogies,
        card_config=_problem_card_config(settings),
    )


def _novelty_kwargs(
    settings: Settings, *, repo, precheck, live, include_internal: bool = True
) -> dict[str, Any]:
    """build_recommender 에 넘길 novelty·analogies — live 가 없으면 빈 dict(저장 자료만)."""
    if live is None:
        return {}
    novelty, analogies = build_novelty(
        settings, repo=repo, precheck=precheck, live=live, include_internal=include_internal
    )
    return {"novelty": novelty, "analogies": analogies}


def build_novelty(settings: Settings, *, repo, precheck, live, include_internal: bool = True):
    """새 과제 추천 갈래의 협력자 (새로움 확인, 유추 검색) — ADR 0057, config/novelty.yaml.

    live 는 REST 의 평소 LiveSearch(키워드 만들기·24시간 키워드 캐시를 함께 쓴다 — Argon 을 다시
    부르지 않는다). 넓힌 검색은 따로 만든 자료원 어댑터(novelty.yaml 상한)를 쓴다. 가짜 모드는
    기존 실시간 검색처럼 꺼진 채(가짜 자료원) — coverage 는 저장 자료만. include_internal=False
    (공용 계정)이면 repo·precheck 도 internal 을 뺀 것을 넘긴다."""
    from rra.adapters.persistence.file_cache import FileCache
    from rra.adapters.runs import AsyncioTaskRunner
    from rra.application.usecases.live_search import LiveSearch
    from rra.application.usecases.novelty import (
        ProblemAnalogySearch,
        ProblemKeywords,
        WideNoveltyCheck,
        precheck_rule_check,
    )
    from rra.config_loader import (
        live_search_config,
        novelty_config,
        problem_card_config,
        relevance_floor,
    )

    nov = novelty_config(settings)
    # 문제 정의 카드(ADR 0065) — 꺼져 있으면 유추 검색은 종전 그대로(재순위 모델도 올리지 않는다)
    card_cfg = problem_card_config(settings)
    scorer = (
        build_reranker(settings)
        if card_cfg.uses("analogy_rank") and not settings.fake_llm
        else None
    )
    base = live_search_config(settings)
    if settings.fake_llm and not base.fake_mode:
        base = base.model_copy(update={"enabled": False})
    wide_cfg = nov.novelty.live.live_config(base)
    analogy_cfg = nov.analogy.live.live_config(base)
    cache = (
        FileCache(data_location(settings, "live_search_cache"), ttl_sec=base.cache_hours * 3600)
        if base.cache_hours > 0 and not settings.fake_llm
        else None
    )
    availability = None if settings.fake_llm else build_source_availability(settings)
    public_ip = None if settings.fake_llm else build_public_ip_probe(settings)

    def _sources(cfg):
        if settings.fake_llm:
            from rra.adapters.fake import fake_live_sources

            return fake_live_sources()

        def make() -> dict[str, Any]:  # 처음 쓸 때 만든다 (꺼져 있으면 만들지 않는다)
            return build_live_sources(settings, config=cfg)

        return make

    runner = AsyncioTaskRunner()
    wide_live = LiveSearch(
        wide_cfg,
        repo,
        runner,
        sources=_sources(wide_cfg),
        wall_clock=system.unix_time,
        keywords=live.keywords,
        cache=cache,
        availability=availability,
        public_ip=public_ip,
    )
    novelty = WideNoveltyCheck(
        repo,
        rule_check=precheck_rule_check(precheck),
        live=wide_live,
        settings=nov.novelty,
        stored_sources=overlap_candidates(settings).project_sources(),
        include_internal=include_internal,
        memo_size=nov.memo_size,
        memo_minutes=nov.memo_minutes,
    )
    maker = ProblemKeywords(rule=keyword_rule(settings), settings=nov.analogy, card_config=card_cfg)
    analogy_live = LiveSearch(
        analogy_cfg,
        repo,
        runner,
        sources=_sources(analogy_cfg),
        wall_clock=system.unix_time,
        keywords=maker,
        keyword_cache=False,
        cache=cache,
        availability=availability,
        public_ip=public_ip,
    )
    analogies = ProblemAnalogySearch(
        repo,
        live=analogy_live,
        problem_keywords=maker,
        keyword_source=getattr(live, "keywords_for", None),
        settings=nov.analogy,
        rail=nov.rail_field,
        keywords=keyword_rule(settings),
        floor=relevance_floor(settings),
        include_internal=include_internal,
        memo_size=nov.memo_size,
        memo_minutes=nov.memo_minutes,
        card_config=card_cfg,
        scorer=scorer,
    )
    return novelty, analogies


def build_patent_class_count(settings: Settings | None = None, *, transport=None, resolver=None):
    """KIPRIS 분류(IPC) 검색 총 건수 — `problem_card_contract.PatentClassCount` (ADR 0065, 레인 B).
    조립이 분류 코드 확인(ClassCodeCheck)에 넣는다. 일일 호출 카운터는 실시간 검색과 같은 파일.
    가짜 모드·KIPRIS 키 없음이면 None(확인 못 함으로 둔다)."""
    from rra.adapters.sources.kipris import KiprisClassCount

    settings = settings or load_settings()
    if settings.fake_llm and transport is None:
        return None
    try:
        source = build_kipris_source(settings, transport=transport, resolver=resolver)
    except MissingCredential:
        logger.info("patent_class_count.missing_key")
        return None
    return KiprisClassCount(source, counter=build_kipris_daily_counter(settings))


def build_recommend_metrics(settings: Settings | None = None):
    """차별화 과제안 측정 줄(<data_dir>/cache/recommend_metrics.jsonl, ADR 0055 덧붙임). 가짜 모드는
    None(데이터 폴더를 건드리지 않는다)."""
    settings = settings or load_settings()
    if settings.fake_llm:
        return None
    from rra.adapters.logging.recommend_metrics import JsonlRecommendMetrics

    return JsonlRecommendMetrics(data_location(settings, "recommend_metrics"))


def build_assistant(settings: Settings | None = None, *, repo=None, llm=None):
    """Agent(ProposalAssistant) — precheck·RunManager·검색이 같은 repo 를 쓴다.

    sqlite 연결은 만든 스레드에서만 쓸 수 있으므로 호출자(UI 워커)는 조립과 모든 호출을
    한 스레드에서 한다.
    """
    from rra.application.services import ProposalAssistant

    settings = settings or load_settings()
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    manager = build_run_manager(settings, repo=repo, llm=llm)
    precheck = build_precheck(settings, repo=repo)
    return ProposalAssistant(
        precheck,
        manager,
        repo,
        clock=system.utc_stamp,
        user=LOCAL_USER,
        differentiate=build_differentiator(settings, repo=repo, llm=llm),
        recommend=build_recommender(settings, repo=repo, llm=llm, precheck=precheck),
        recommend_auto=recommend_policy(settings)["auto"],
        clarify=build_clarifier(settings, llm=llm) if pipeline_config(settings).clarify else None,
    )


# ── [4] 실시간 자료 검색 (ADR 0031) ───────────────────────────
def build_kipris_daily_counter(settings: Settings | None = None):
    """KIPRIS 일일 호출 카운터 — live_search.yaml kipris_kr.daily_cap(요청 수). 없으면 None.
    파일 data/cache/kipris_calls.json {"date","count"} — 넓힌 검색(novelty)과 ② 실시간 검색이
    같은 파일을 센다. 한도 근접이면 그 세션은 KIPRIS 만 rate_limited 로 건너뛰고 다른 자료원은
    계속한다."""
    from rra.adapters.llm.daily_budget import FileDailyBudget
    from rra.config_loader import live_search_config

    settings = settings or load_settings()
    cap = live_search_config(settings).source("kipris_kr").daily_cap
    if not cap:
        return None
    return FileDailyBudget(data_location(settings, "kipris_calls"), int(cap))


def build_live_sources(
    settings: Settings | None = None, *, transport=None, resolver=None, config=None
):
    """실시간 검색 전용 자료원 어댑터 {scienceon, ntis, openalex}. 야간 적재와 다른 인스턴스라 요청
    예산이 섞이지 않는다. 키가 없는 자료원(MissingCredential)은 빠진다 — 세션 상태에 error 로
    보인다. config 를 주면 그 자료원 상한(max_requests)으로 만든다 — 새로움 확인의 넓힌 검색은
    질의가 많아 상한이 크다(config/novelty.yaml, ADR 0057)."""
    from rra.adapters.sources.live import LiveKipris, LiveNtis, LiveOpenAlex, LiveScienceOn
    from rra.config_loader import live_search_config

    settings = settings or load_settings()
    cfg = config if config is not None else live_search_config(settings)
    out: dict[str, Any] = {}
    kw = {"transport": transport, "resolver": resolver}
    if cfg.source("scienceon").enabled:
        try:
            out["scienceon"] = LiveScienceOn(
                build_scienceon_source(settings, **kw),
                max_requests=cfg.source("scienceon").max_requests,
            )
        except MissingCredential:
            logger.info("live.source_missing_key source=scienceon")
    if cfg.source("ntis").enabled:
        try:
            out["ntis"] = LiveNtis(
                build_ntis_source(settings, **kw),
                build_ntis_report_source(settings, **kw),
                max_requests=cfg.source("ntis").max_requests,
            )
        except MissingCredential:
            logger.info("live.source_missing_key source=ntis")
    if cfg.source("openalex").enabled:
        out["openalex"] = LiveOpenAlex(
            build_openalex_source(settings, transport=transport),
            max_requests=cfg.source("openalex").max_requests,
        )
    if cfg.source("kipris_kr").enabled:  # KIPRIS Plus 국내 특허 (2026-11-09 키 투입 뒤)
        try:
            out["kipris_kr"] = LiveKipris(
                build_kipris_source(settings, **kw),
                max_requests=cfg.source("kipris_kr").max_requests,
                counter=build_kipris_daily_counter(settings),
            )
        except MissingCredential:
            logger.info("live.source_missing_key source=kipris_kr")
    return out


def build_live_keywords(settings: Settings | None = None, *, llm=None, local_llm=None):
    """키워드 만들기 — Argon(keywords.stage, 기본 review=gemini: 일일 예산·공유 호출 제한기) →
    로컬(keywords.local_stage) → 규칙. 키가 없는 단계는 건너뛴다. llm 을 주면 그것만 쓴다(가짜
    모드)."""
    from rra.application.usecases.live_search import LiveKeywordMaker
    from rra.config_loader import live_search_config

    settings = settings or load_settings()
    kcfg = live_search_config(settings).keywords
    primary, local = llm, local_llm
    if llm is None:
        if kcfg.stage and llm_available(settings, stage=kcfg.stage):
            try:
                primary = build_llm(settings, stage=kcfg.stage)
            except (LLMUnavailable, KeyError, ValueError):
                primary = None
        if kcfg.local_stage and local_llm is None:
            try:
                local = build_llm(settings, stage=kcfg.local_stage)
            except (LLMUnavailable, KeyError, ValueError):
                local = None
    return LiveKeywordMaker(
        primary=primary,
        local=local,
        timeout=kcfg.timeout_seconds,
        local_timeout=kcfg.local_timeout_seconds,
        hard_timeout=kcfg.hard_timeout_seconds,
        rule=keyword_rule(settings),
    )


def build_live_search(
    settings: Settings | None = None, *, repo=None, llm=None, sources=None, runner=None
):
    """LiveSearch 유스케이스. 가짜 모드(settings.fake_llm)면 가짜 자료원. 설정이 꺼져 있으면
    enabled=False 인 인스턴스(호출자는 그대로 써도 off 요약만 받는다 — 종전 동작)."""
    from rra.adapters.persistence.file_cache import FileCache
    from rra.adapters.runs import AsyncioTaskRunner
    from rra.application.usecases.live_search import LiveSearch
    from rra.config_loader import live_search_config

    settings = settings or load_settings()
    cfg = live_search_config(settings)
    if settings.fake_llm and not cfg.fake_mode:
        # 가짜 모드는 기본 끔 (live_search.yaml fake_mode: true 로 켬)
        cfg = cfg.model_copy(update={"enabled": False})
    if repo is None:
        repo = build_repository(build_embedding(settings), settings)
    if sources is None:
        if settings.fake_llm:
            from rra.adapters.fake import fake_live_sources

            sources = fake_live_sources()
        else:

            def sources() -> dict[str, Any]:  # 처음 쓸 때 만든다 (꺼져 있으면 만들지 않는다)
                return build_live_sources(settings)

    # 가짜 모드는 데이터 폴더(캐시·자료원 가용 상태)를 건드리지 않는다
    cache = (
        FileCache(data_location(settings, "live_search_cache"), ttl_sec=cfg.cache_hours * 3600)
        if cfg.cache_hours > 0 and not settings.fake_llm
        else None
    )
    if settings.fake_llm and llm is None:
        from rra.adapters.fake import FakeKeywordLLM
        from rra.application.usecases.live_search import LiveKeywordMaker

        keywords = LiveKeywordMaker(primary=FakeKeywordLLM(), rule=keyword_rule(settings))
    else:
        keywords = build_live_keywords(settings, llm=llm)
    # 넓힌 검색어(ADR 0080)의 결과를 거르는 재순위 모델 — 없으면(모델 폴더 없음·가짜 모드)
    # 넓히지 않는다
    scorer = None
    if cfg.enabled and cfg.widen.enabled and not settings.fake_llm:
        scorer = build_reranker(settings) if pipeline_config(settings).reranker else None
    return LiveSearch(
        cfg,
        repo,
        runner or AsyncioTaskRunner(),
        sources=sources,
        wall_clock=system.unix_time,
        keywords=keywords,
        cache=cache,
        scorer=scorer,
        user_terms=True,  # ② 에서 고친 검색어 (ADR 0082)
        availability=None if settings.fake_llm else build_source_availability(settings),
        public_ip=None if settings.fake_llm else build_public_ip_probe(settings),
    )


# ── 평가 체계 (ADR 0058, 계약 docs/contracts/eval-results.md, 레인 D) ───────────────────
EVAL_RESULTS_DIR = "eval/results"  # 저장소 경로(커밋 대상, 수치만) — 데이터 폴더가 아니다


def build_eval_stores(settings: Settings | None = None):
    """(결과 JSON 저장소, 문제 묶음 저장소). 문제 묶음은 데이터 폴더 `eval/sealed|practice`
    (600)."""
    from rra.adapters.eval import JsonlProblemStore, JsonResultStore

    settings = settings or load_settings()
    return (
        JsonResultStore(Path(EVAL_RESULTS_DIR)),
        JsonlProblemStore(
            data_location(settings, "eval_sealed"), data_location(settings, "eval_practice")
        ),
    )


def build_eval_llm(settings: Settings | None = None, *, stage: str | None = None):
    """평가용 원격 LLM — (llm | None, 평가 예산 카운터 | None). 운영 `build_llm` 의 BudgetedLLM(일일
    600)을 거치지 않고 **별도 카운터**(`data/cache/eval_llm_budget.json`,
    `eval.yaml daily_llm_calls`)로
    감싼다 — 야간 평가가 운영 Argon 예산을 깎지 않는다. 키가 없거나 provider 가 원격이 아니면
    (None, None)."""
    from rra.adapters.llm import OpenAICompatLLM
    from rra.adapters.llm.daily_budget import BudgetedLLM, FileDailyBudget
    from rra.config_loader import eval_config

    settings = settings or load_settings()
    stage = stage or same_judgment_config(settings)["stage"]
    if not llm_available(settings, stage=stage):
        return None, None
    try:
        llm = _build_openai_compat(OpenAICompatLLM, settings, stage=stage, provider=None)
    except (LLMUnavailable, KeyError, ValueError):
        return None, None
    if llm.provider not in ("gemini", "openai"):
        return llm, None  # 로컬 모델은 예산 없음
    limit = eval_config(settings).daily_llm_calls
    if limit <= 0:
        return llm, None
    budget = FileDailyBudget(data_location(settings, "eval_llm_budget"), limit)
    return BudgetedLLM(llm, budget, stage=f"eval:{stage}"), budget


def _rule_keyword_source(settings: Settings):
    """평가 ② 의 핵심어 — 규칙만(Argon 키워드 호출 없음). 운영의 규칙 대체 경로와 같은 결과."""
    from rra.application.usecases.live_search import LiveKeywordMaker

    return LiveKeywordMaker(primary=None, local=None, rule=keyword_rule(settings))


def build_eval_precheck(
    settings: Settings, *, repo, reranker=None, llm=None, local_llm=None, judge: bool = True
):
    """평가용 ② — 운영 REST 와 같은 규칙(후보 자료원·풀·reranker·연작·AI 같음 판정)이되 핵심어는
    규칙만. llm 은 판정의 Argon 자리(캐시 재생·평가 예산 LLM·가짜), local_llm 은 로컬 대체."""
    from rra.application.usecases.precheck_overlap import PrecheckOverlap

    same_judge = None
    if judge and same_judgment_config(settings)["enabled"] and (llm or local_llm):
        same_judge = build_same_judge(settings, repo=repo, llm=llm, local_llm=local_llm)
    return PrecheckOverlap(
        repo,
        own=own_unit(settings),
        keywords=keyword_rule(settings),
        reranker=reranker,
        mix=retrieval_mix(settings),
        candidates=overlap_candidates(settings),
        rerank=rerank_rule(settings),
        series=series_rule(settings),
        same_judge=same_judge,
        keyword_source=_rule_keyword_source(settings),
    )


def build_problem_generator(settings: Settings, *, repo, precheck):
    """L1 문제 생성기 — 과제형 자료원(eval.yaml l1.sources)·주제 사전, 새 영역 사전 확인은 규칙
    판정."""
    from rra.application.usecases.eval_problems import ProblemGenerator, precheck_blocks
    from rra.config_loader import eval_config

    cfg = eval_config(settings)
    return ProblemGenerator(
        repo,
        sources=cfg.l1.sources,
        topics=cfg.novel_topics,
        keywords=keyword_rule(settings),
        rule_check=precheck_blocks(precheck),
        min_text_chars=cfg.l1.min_text_chars,
    )


def build_eval_suite(
    settings: Settings | None = None,
    *,
    suite: str,
    seed: int,
    repeats: int = 1,
    label: str = "",
    sealed: bool = False,
    real: bool = False,
    record: bool = False,
    with_recommend: bool | None = None,
    progress=None,
) -> dict[str, Any]:
    """suite 실행 부품 — {"suite": EvaluateSuite, "generator": ProblemGenerator | None,
    "repo", "precheck", "aclose": 코루틴 함수, "replay": CacheReplayLLM | None}.

    - l0: 합성 코퍼스 메모리 저장소(adapters/eval/l0_repo) + 캐시 재생 LLM(미스면 규칙 판정),
      reranker 없음. `real=True` 면 운영 DB·e5·reranker 로(로컬 명령). `record=True` 면 캐시 미스를
      평가 예산 LLM 으로 채워 녹화한다.
    - l1: 운영 DB(읽기만)·e5·pipeline reranker, 판정 Argon = 평가 예산 LLM → 로컬
      (judgment.local_stage)
      → 규칙, 과제안(with_recommend) 도 평가 예산 LLM. 측정 줄(recommend_metrics)은 남기지 않는다.
    - 가짜 모드(RRA_FAKE_LLM=1)는 ScriptedComposeLLM 이 판정·과제안을 맡는다(외부 호출 0).
    실시간 검색은 평가에서 쓰지 않는다(네트워크 변동 배제)."""
    from rra.adapters.deploy.version import _git_head
    from rra.adapters.eval import CacheReplayLLM, L0Repository, load_corpus
    from rra.application.usecases.evaluate_suite import EvaluateSuite
    from rra.config_loader import eval_config, eval_config_flags

    settings = settings or load_settings()
    cfg = eval_config(settings)
    flags = eval_config_flags(settings)
    closers: list[Any] = []
    replay = None
    local_llm = None
    budget = None
    if settings.fake_llm:
        from rra.adapters.fake import ScriptedComposeLLM

        llm: Any = ScriptedComposeLLM()
        flags["llm"] = "fake"
    else:
        llm, budget = build_eval_llm(settings)
        if llm is not None:
            closers.append(llm)
        flags["llm"] = getattr(llm, "provider", None) or "none"
        local_stage = same_judgment_config(settings)["local_stage"]
        if local_stage and llm_available(settings, stage=local_stage):
            try:
                local_llm = build_llm(settings, stage=local_stage)
                closers.append(local_llm)
            except (LLMUnavailable, KeyError, ValueError):
                local_llm = None
    if suite == "l0" and not real:
        repo = L0Repository(load_corpus(Path(cfg.l0.corpus)))
        replay = CacheReplayLLM(Path(cfg.l0.cache_dir), inner=llm if record else None)
        precheck = build_eval_precheck(settings, repo=repo, reranker=None, llm=replay)
        flags["corpus"] = "synthetic"
        flags["rerank.enabled"] = False
    else:
        repo = build_repository(build_embedding(settings), settings)
        pipeline = pipeline_config(settings)
        reranker = build_reranker(settings) if pipeline.reranker else None
        flags["rerank.enabled"] = reranker is not None
        if suite == "l0":
            replay = CacheReplayLLM(Path(cfg.l0.cache_dir), inner=llm if record else None)
            precheck = build_eval_precheck(settings, repo=repo, reranker=reranker, llm=replay)
        else:
            precheck = build_eval_precheck(
                settings, repo=repo, reranker=reranker, llm=llm, local_llm=local_llm
            )
    recommender = None
    use_rec = cfg.l1.with_recommend if with_recommend is None else with_recommend
    if suite == "l1" and use_rec and llm is not None:
        recommender = build_recommender(settings, repo=repo, llm=llm, precheck=precheck)
        # 운영 측정 줄(recommend_metrics.jsonl)에 평가 호출을 섞지 않는다
        recommender.metrics = None
    flags["with_recommend"] = recommender is not None
    flags["keywords"] = "rule"
    generator = (
        build_problem_generator(settings, repo=repo, precheck=precheck) if suite == "l1" else None
    )
    commit = _git_head(Path.cwd())[:7]

    async def aclose() -> None:
        for c in closers:
            close = getattr(c, "aclose", None)
            if close is not None:
                await close()

    evaluator = EvaluateSuite(
        precheck,
        suite=suite,
        seed=seed,
        now=system.local_now_with_zone,
        repeats=repeats,
        label=label,
        commit=commit,
        sealed=sealed,
        config_flags=flags,
        recommender=recommender,
        replay=replay,
        budget_exhausted=(budget.exhausted if budget is not None else None),
        progress=progress,
    )
    return {
        "suite": evaluator,
        "generator": generator,
        "repo": repo,
        "precheck": precheck,
        "replay": replay,
        "aclose": aclose,
    }


def build_eval_usage(settings: Settings | None = None):
    """`rra eval usage` — 선택 기록·과제안 측정 파일 읽기만 (source=user·시험 줄 제외)."""
    from rra.adapters.logging.feedback_reader import JsonlFeedbackReader
    from rra.application.usecases.eval_usage import UsageMetrics

    settings = settings or load_settings()
    return UsageMetrics(
        JsonlFeedbackReader(
            data_location(settings, "similar_choices"),
            data_location(settings, "recommend_metrics"),
        )
    )


# ── 문제 정의 카드 (ADR 0065, 계약 docs/contracts/problem-card.md) ─────────────
def build_card_edit_log(settings: Settings | None = None):
    """문제 정의 카드 수정 짝 저장소(JSONL, data/feedback/card_edits.jsonl). 가짜 모드는 메모리
    (데이터 폴더를 건드리지 않는다)."""
    from rra.adapters.logging.card_edit_log import JsonlCardEditLog, MemoryCardEditLog

    settings = settings or load_settings()
    if settings.fake_llm:
        return MemoryCardEditLog()
    return JsonlCardEditLog(data_location(settings, "card_edits"))


def build_class_code_check(settings: Settings | None = None, *, repo=None, class_count=None):
    """분류 코드 확인(ClassCodeCheck) — 저장 자료의 실제 코드 → KIPRIS 건수(class_count, 레인 B 의
    PatentClassCount — 없으면 건너뜀). 코드별 캐시(`verify.cache_days`). 가짜 모드는 캐시 없음."""
    from rra.adapters.classification import StoredClassCodeCheck
    from rra.adapters.persistence.file_cache import FileCache
    from rra.config_loader import problem_card_config

    settings = settings or load_settings()
    verify = problem_card_config(settings).verify
    cache = (
        FileCache(data_path(settings, "data/cache/class_codes"), ttl_sec=verify.cache_days * 86400)
        if verify.cache_days > 0 and not settings.fake_llm
        else None
    )
    return StoredClassCodeCheck(
        repo,
        patent_count=class_count,
        cache=cache,
        use_corpus=verify.ipc_corpus,
        use_kipris=verify.ipc_kipris,
    )


def _card_ask(settings: Settings, *, llm=None, local_slot=None):
    """문제 정의 카드의 AI 호출 순서 — Argon(`problem_card.yaml stage`, 기본 diagnose = gemini,
    일일 예산 공유) 먼저, 오류 응답일 때만 로컬(`local_stage`, local_slot 안에서). 가짜 모드는 llm
    하나가 Argon 자리를 맡는다(외부 호출 없음). 그 밖에 llm 을 주면 로컬 자리에 그대로 쓴다
    (build_argon_first 와 같다). 돌려주는 것: (ArgonFirst, max_tokens, provider 이름)."""
    from rra.application.usecases.argon_first import ArgonFirst
    from rra.config_loader import problem_card_config

    cfg = problem_card_config(settings)
    stage_cfg = llm_config(settings, cfg.stage)
    max_tokens = int(stage_cfg["max_tokens"])
    provider = str(stage_cfg.get("provider") or "gemini")
    if llm is not None and settings.fake_llm:  # 가짜 모드 — 외부 호출 없음
        return ArgonFirst(None, llm), max_tokens, provider
    argon = local = None
    if llm_available(settings, stage=cfg.stage):
        try:
            argon = build_llm(settings, stage=cfg.stage)
        except (LLMUnavailable, KeyError, ValueError):
            argon = None
    try:
        local = llm if llm is not None else build_llm(settings, stage=cfg.local_stage)
        local_cfg = llm_config(settings, cfg.local_stage)
    except (LLMUnavailable, KeyError, ValueError):
        local, local_cfg = None, {}
    return (
        ArgonFirst(
            local,
            argon,
            local_gate=local_slot.acquire if local_slot is not None else None,
            argon_model=str(stage_cfg.get("served_model") or stage_cfg.get("model") or "argon"),
            local_model=str(local_cfg.get("served_model") or local_cfg.get("model") or "local"),
        ),
        max_tokens,
        provider,
    )


def _card_axis(settings: Settings):
    from rra.config_loader import novelty_config

    return novelty_config(settings).analogy.axis


def build_problem_diagnosis(
    settings: Settings | None = None,
    *,
    repo,
    class_count=None,
    llm=None,
    local_slot=None,
    embedding=None,
    edit_log=None,
    reuse=None,
):
    """문제 정의 카드 진단(ProblemDiagnosis) — AI 1회 + 규칙 검증 + 분류 코드 확인 + 본인 수정 예시.

    class_count: 레인 B 의 KIPRIS 분류 건수(PatentClassCount) — 없으면 저장 자료로만 확인한다.
    embedding: 본인 예시를 고를 때만 쓴다(API 가 이미 띄운 것을 넘긴다 — 없으면 예시 없음, 새로
    띄우지 않는다). edit_log: 수정 반영(build_card_editor)과 **같은 것**을 넘긴다(가짜 모드는
    메모리라 따로 만들면 서로 보지 못한다). 스위치가 꺼져 있으면 호출 결과는 늘 status="off".
    reuse: 카드 재사용·고정(build_card_reuse) — REST 의 고정(card_pin)과 **같은 것**을 넘긴다.
    None 이면 재사용 없음(부를 때마다 AI)."""
    from rra.application.usecases.diagnose_problem import DiagnoseProblem
    from rra.config_loader import problem_card_config

    settings = settings or load_settings()
    cfg = problem_card_config(settings)
    ask, max_tokens, provider = _card_ask(settings, llm=llm, local_slot=local_slot)
    stage_cfg = llm_config(settings, cfg.stage)
    return DiagnoseProblem(
        ask,
        build_prompt_library(settings),
        cfg,
        axis=_card_axis(settings),
        keywords=keyword_rule(settings),
        code_check=build_class_code_check(settings, repo=repo, class_count=class_count),
        edit_log=edit_log if edit_log is not None else build_card_edit_log(settings),
        embedding=embedding,
        max_tokens=max_tokens,
        argon_provider=provider,
        reuse=reuse,
        model_name=str(stage_cfg.get("served_model") or stage_cfg.get("model") or ""),
    )


def build_card_reuse(settings: Settings | None = None):
    """문제 정의 카드 재사용·고정(CardReuse, 계약 problem-card.md 4.4절). 카드 스위치나
    `reuse.enabled` 가 꺼져 있으면 None — 저장소를 만들지도 건드리지도 않는다. 공용 캐시는
    `data/cache/problem_cards`(보관 `reuse.cache_days`, 0 이면 없음), 고정 카드는 그 아래 `pinned/`
    (만료 없음). 폴더 700·파일 600. 가짜 모드는 메모리(데이터 폴더를 건드리지 않는다)."""
    from rra.adapters.persistence.card_store import MemoryCache, PrivateFileCache
    from rra.application.usecases.card_reuse import CardReuse
    from rra.config_loader import problem_card_config

    settings = settings or load_settings()
    cfg = problem_card_config(settings)
    if not cfg.enabled or not cfg.reuse.enabled:
        return None
    if settings.fake_llm:
        return CardReuse(cfg, cache=MemoryCache(), pins=MemoryCache())
    root = data_location(settings, "problem_cards")
    days = cfg.reuse.cache_days
    return CardReuse(
        cfg,
        cache=PrivateFileCache(root, ttl_sec=days * 86400) if days > 0 else None,
        pins=PrivateFileCache(root / "pinned", ttl_sec=None, secure_parent=True),
    )


def build_card_editor(
    settings: Settings | None = None,
    *,
    repo,
    class_count=None,
    llm=None,
    local_slot=None,
    embedding=None,
    edit_log=None,
    choice_log=None,
):
    """문제 정의 카드 수정 반영(CardEditor) — 고친 항목에 기대는 것만 다시 계산 + 수정 짝·card_edit
    기록. choice_log: REST 가 쓰는 선택 기록 저장소(build_choice_log)를 그대로 넘긴다(없으면
    card_edit 줄은 남기지 않는다). embedding: 변경 전후 의미 유사도(없으면 None 으로 기록)."""
    from rra.application.usecases.edit_problem_card import EditProblemCard
    from rra.config_loader import problem_card_config

    settings = settings or load_settings()
    cfg = problem_card_config(settings)
    ask, max_tokens, _ = _card_ask(settings, llm=llm, local_slot=local_slot)
    return EditProblemCard(
        cfg,
        build_prompt_library(settings),
        now=system.utc_stamp,
        ask=ask,
        axis=_card_axis(settings),
        keywords=keyword_rule(settings),
        code_check=build_class_code_check(settings, repo=repo, class_count=class_count),
        edit_log=edit_log if edit_log is not None else build_card_edit_log(settings),
        choice_log=choice_log,
        embedding=embedding,
        max_tokens=max_tokens,
    )


# ── 서식 등록 (ADR 0090) ───────────────────────────────────
def build_forms(settings: Settings | None = None):
    """등록된 서식 {id: FormSpec} — `config/forms/*.yaml` (서식 추가 = 파일 추가)."""
    from rra.config_loader import forms_config

    return forms_config(settings or load_settings())


def build_form_renderer(settings: Settings | None = None):
    """FormRendererPort 구현체 — 양식 원본(`data/templates/<original>`)이 있으면 그 칸만 채우고,
    없으면 항목 정리본. 제안서(세칙 별지 제2호서식)는 build_renderer 가 만든다."""
    from rra.adapters.rendering.form_fill import FormFillRenderer

    settings = settings or load_settings()
    return FormFillRenderer(data_location(settings, "form_originals"))


def build_list_forms(settings: Settings | None = None, *, forms=None, renderer=None):
    """서식 목록 유스케이스(ListForms) — `rra forms list`."""
    from rra.application.usecases.list_forms import ListForms

    settings = settings or load_settings()
    return ListForms(
        forms if forms is not None else build_forms(settings),
        renderer if renderer is not None else build_form_renderer(settings),
    )


# ── 과제 폴더·작업 문서·확장 지점 (ADR 0092) ─────────────────
COMPOSE_EXT_PACKAGE = "rra.compose_ext"
# 기능이 자기 단계(llm.yaml stages.<기능>)를 두지 않았을 때의 기본 단계
FIGURE_SPEC_STAGE = "figure_spec"  # 그림 명세의 외부 모델 단계 (ADR 0146)
WORKSPACE_STAGE = "workspace"
WORKSPACE_LOCAL_STAGE = "compose"  # 외부 모델이 오류일 때 대신 쓰는 로컬 단계
# /healthz features 에서 앱이 이미 쓰는 이름 — 확장 모듈 이름으로 쓸 수 없다
RESERVED_FEATURE_NAMES = frozenset({"projects"})


def projects_config(settings: Settings | None = None):
    """config/projects.yaml → ProjectSettings (스위치·상한)."""
    from rra.config_loader import feature_config
    from rra.domain.models.project import ProjectSettings

    return feature_config(settings or load_settings(), "projects", ProjectSettings)


def build_project_manager(settings: Settings | None = None, *, store=None, runs=None, today=None):
    """ProjectManager — 과제 폴더·작업 문서. store·runs 를 주면 그대로(REST 는 RunManager 와 같은
    저장소·RunManager 를 준다). 주지 않으면 runs/ 파일 저장소 + 저장소만 읽는 제안서 목록
    (`rra projects migrate` — 생성 부품을 만들지 않는다). today 는 시험용 시계."""
    from rra.adapters.runs import FileRunStore
    from rra.application.services.project_manager import ProjectManager
    from rra.application.services.run_titles import StoredRuns

    settings = settings or load_settings()
    cfg = projects_config(settings)
    if store is None:
        root = data_path(settings, settings.runs_dir, only_prefixed=True)
        store = FileRunStore(
            root, max_doc_file_bytes=cfg.max_file_bytes, max_doc_files=cfg.max_files_per_doc
        )
    else:  # 같은 상한을 쓰게 한다 (메모리 저장소도 같은 속성 이름)
        if hasattr(store, "max_doc_file_bytes"):
            store.max_doc_file_bytes = cfg.max_file_bytes
        if hasattr(store, "max_doc_files"):
            store.max_doc_files = cfg.max_files_per_doc
    return ProjectManager(
        store,
        runs if runs is not None else StoredRuns(store),
        clock=system.utc_stamp,
        today=today or system.today,
        new_token=system.new_token,
        settings=cfg,
    )


def _workspace_body_limits(settings: Settings) -> list[tuple[str, tuple[str, ...], int, str, str]]:
    """본문 상한을 푸는 경로 규칙 (정규식, 메서드, 상한, 문구, 코드) — ADR 0092.

    - 작업 문서 저장·만들기: `projects.yaml max_doc_bytes` + 여유.
    - 새 기능의 파일 올리기 규약: 기능 접두어 아래 `files` 구간으로 끝나는 POST·PUT
      (예 `POST /v1/refine/files`, `PUT /v1/docs/{id}/files/{이름}`)는 `max_file_bytes` + 여유.
    """
    from rra.config_loader import feature_config
    from rra.domain.models.edit_doc import EditorSettings
    from rra.domain.models.final_report_settings import FinalReportSettings
    from rra.domain.models.project import DocKind
    from rra.domain.rules.guest_cap import FEATURE_PREFIXES

    cfg = projects_config(settings)
    slack = 16 * 1024
    doc_detail = f"문서 내용이 너무 큽니다 (상한 {cfg.max_doc_bytes // 1024} KB)."
    file_detail = f"파일이 너무 큽니다 (상한 {cfg.max_file_bytes // (1024 * 1024)} MB)."
    prefixes = "|".join(FEATURE_PREFIXES)
    editor = feature_config(settings, "editor", EditorSettings)
    editing = (
        r"/v1/editor/[^/]+/(?:working|versions)",
        ("PUT", "POST"),
        editor.max_body_bytes,
        f"한 번에 보낸 글이 너무 큽니다 (상한 {editor.max_body_bytes // (1024 * 1024)} MB). "
        "항목을 나눠 저장해 주십시오.",
        "edit_too_large",
    )
    report = feature_config(settings, "final_report", FinalReportSettings)
    report_doc = cfg.doc_bytes(DocKind.FINAL_REPORT)
    report_rules = [  # 연구보고서 (ADR 0137) — 올리는 보고서와 책 한 권의 내용
        (
            r"/v1/final-reports/[^/]+/files",
            ("POST",),
            report.max_file_bytes + slack,
            f"파일이 너무 큽니다 (상한 {report.max_file_bytes // (1024 * 1024)} MB).",
            "file_too_large",
        ),
        (
            r"/v1/final-reports/[^/]+(?:/outline)?",
            ("PUT",),
            report_doc + slack,
            f"보고서 내용이 너무 큽니다 (상한 {report_doc // (1024 * 1024)} MB).",
            "doc_too_large",
        ),
    ]
    return [
        *([editing] if editor.enabled else []),  # 보면서 고치는 편집 화면 (ADR 0132)
        *(report_rules if report.enabled else []),
        (r"/v1/docs/[^/]+", ("PUT",), cfg.max_doc_bytes + slack, doc_detail, "doc_too_large"),
        (
            r"/v1/projects/[^/]+/docs",
            ("POST",),
            cfg.max_doc_bytes + slack,
            doc_detail,
            "doc_too_large",
        ),
        (
            rf"/v1/(?:{prefixes})(?:/[^/]+)*/files(?:/[^/]+)?",
            ("POST", "PUT"),
            cfg.max_file_bytes + slack,
            file_detail,
            "file_too_large",
        ),
    ]


def build_ask(
    settings: Settings | None = None,
    stage: str = WORKSPACE_STAGE,
    *,
    llm=None,
    local_slot=None,
):
    """그 단계의 AI 호출 순서(ArgonFirst) — 외부 모델(llm.yaml stages.<stage>, 없으면 workspace)
    먼저, 오류 응답일 때만 로컬(compose 단계, local_slot 안에서). 가짜 모드는 llm 하나가 외부 모델
    자리를 맡는다(외부 호출 없음). 그 밖에 llm 을 주면 로컬 자리에 쓴다(시험)."""
    from rra.application.usecases.argon_first import ArgonFirst

    settings = settings or load_settings()
    try:
        stage_cfg = llm_config(settings, stage)
    except KeyError:
        stage, stage_cfg = WORKSPACE_STAGE, llm_config(settings, WORKSPACE_STAGE)
    if llm is not None and settings.fake_llm:
        return ArgonFirst(None, llm)
    argon = local = None
    split: dict[str, Any] = {}  # 이름표 칸과 대신할 모델 (backup_tier)
    if llm_available(settings, stage=stage):
        try:
            argon = build_llm(settings, stage=stage)
        except (LLMUnavailable, KeyError, ValueError):
            argon = None
    if argon is not None:  # backup_tier 가 틀리면 기동을 멈춘다
        split = build_backup(settings, stage)
    try:
        local = llm if llm is not None else build_llm(settings, stage=WORKSPACE_LOCAL_STAGE)
        local_cfg = llm_config(settings, WORKSPACE_LOCAL_STAGE)
    except (LLMUnavailable, KeyError, ValueError):
        local, local_cfg = None, {}
    return ArgonFirst(
        local,
        argon,
        local_gate=local_slot.acquire if local_slot is not None else None,
        argon_model=str(stage_cfg.get("served_model") or stage_cfg.get("model") or "argon"),
        local_model=str(local_cfg.get("served_model") or local_cfg.get("model") or "local"),
        stage=stage,
        **split,
    )


def build_workspace_parts(
    settings: Settings,
    *,
    manager,
    projects,
    repo,
    live_search=None,
    llm=None,
    notifier=None,
    daily_jobs=None,
    forms=None,
    form_renderer=None,
):
    """확장 모듈에 넘길 부품 묶음(WorkspaceParts) — build_api 가 만든 것을 그대로 담는다
    (새로 만들지 않는다)."""
    from rra.compose_ext import WorkspaceParts

    return WorkspaceParts(
        settings=settings,
        fake=bool(settings.fake_llm),
        runs=manager,
        # 과제 폴더가 꺼져 있으면 None — 과제에 기대는 기능은 조립되지 않는다(build_extensions)
        projects=projects if projects is not None and projects.enabled else None,
        store=manager.store,
        forms=forms if forms is not None else build_forms(settings),
        form_renderer=form_renderer if form_renderer is not None else build_form_renderer(settings),
        # 알림 (ADR 0093) — 꺼져 있으면 아무것도 하지 않는 자리 표시(adapters.notify.NoNotifier)
        notifier=notifier if notifier is not None else build_notifier(settings),
        daily_jobs=daily_jobs if daily_jobs is not None else build_daily_jobs(settings),
        prompts=build_prompt_library(settings),
        live_search=live_search,
        repo=repo,
        version=build_version_info(settings),
        tasks=manager.runner,
        clock=system.utc_stamp,
        today=system.today,
        new_token=system.new_token,
        llm=llm,
        local_slot=getattr(manager.generate, "local_slot", None),
        include_internal=bool(auth_config(settings)["include_internal"]),
    )


def extension_names(package: str = COMPOSE_EXT_PACKAGE) -> list[str]:
    """확장 패키지 안의 모듈 이름 (이름순, `_` 로 시작하는 것 제외). 패키지가 없으면 빈 목록."""
    import importlib
    import pkgutil

    try:
        pkg = importlib.import_module(package)
    except ModuleNotFoundError:
        return []
    paths = getattr(pkg, "__path__", None)
    if paths is None:
        return []
    return sorted(m.name for m in pkgutil.iter_modules(paths) if not m.name.startswith("_"))


def _closing(*things: Any) -> Callable[[], Any]:
    """앱이 꺼질 때 `aclose` 가 있는 것을 차례로 닫는다 — 하나가 실패해도 나머지는 닫는다."""

    async def close() -> None:
        for thing in things:
            if (aclose := getattr(thing, "aclose", None)) is None:
                continue
            try:
                await aclose()
            except Exception as e:
                logger.warning("shutdown.close kind=%s", type(e).__name__)

    return close


def build_extensions(parts, *, package: str = COMPOSE_EXT_PACKAGE) -> dict[str, Any]:
    """확장 모듈을 이름순으로 불러 서비스를 만든다 — {모듈 이름: 서비스 또는 None}.

    모듈 하나 = 기능 하나: `def build(parts: WorkspaceParts) -> object | None`. None 을 돌려주면
    그 기능은 꺼진 것이다(설정 `enabled: false` 등) — 경로가 등록되지 않고 `/healthz features` 에
    false 로 나간다. `build` 가 없는 모듈·예약된 이름(`projects`)의 모듈은 조립 오류다(조용히
    건너뛰지 않는다).

    과제 폴더가 꺼져 있으면(`parts.projects is None`) 과제에 기대는 기능은 `build` 를 부르지 않고
    꺼진 것으로 친다. 과제에 기대지 않는 기능은 모듈에 `NEEDS_PROJECTS = False` 를 적는다."""
    import importlib

    out: dict[str, Any] = {}
    for name in extension_names(package):
        if name in RESERVED_FEATURE_NAMES:
            raise ValueError(f"{package}.{name}: 기능 이름 {name!r} 은 이미 쓰는 이름입니다.")
        module = importlib.import_module(f"{package}.{name}")
        build = getattr(module, "build", None)
        if not callable(build):
            raise TypeError(f"{package}.{name} 에 build(parts) 가 없습니다.")
        if parts.projects is None and getattr(module, "NEEDS_PROJECTS", True):
            out[name] = None  # 과제 폴더가 꺼져 있다 — 과제·문서에 기대는 기능은 함께 꺼진다
            continue
        out[name] = build(parts)
    return out


# ── 알림 (ADR 0093) ────────────────────────────────────────
NOTIFY_CONFIG = "notify"  # config/notify.yaml
ADMIN_CONFIG = "admin"  # config/admin.yaml


def _secret_text(value: Any) -> str | None:
    """SecretStr·문자열 → 값(조립 안에서만 쓴다), 없으면 None."""
    if value is None:
        return None
    text = value.get_secret_value() if hasattr(value, "get_secret_value") else str(value)
    return text.strip() or None


def _smtp_port(value: Any) -> int | None:
    """SMTP_PORT → 숫자. 없으면 None, 숫자가 아니면 0(꼴이 맞지 않는 값 — 메일을 보내지 않는다)."""
    text = str(value).strip() if value is not None else ""
    if not text:
        return None
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 5 else 0


def notify_settings(settings: Settings | None = None):
    """config/notify.yaml → NotifySettings (모르는 키 거절, 없으면 기본값)."""
    from rra.config_loader import feature_config
    from rra.domain.rules.notify import NotifySettings

    return feature_config(settings or load_settings(), NOTIFY_CONFIG, NotifySettings)


def build_mail_setup(settings: Settings | None = None):
    """메일 설정 상태(MailSetup) — 참/거짓과 빠진 항목의 **이름**만. 값은 담지 않는다."""
    from rra.domain.rules.notify import mail_setup

    settings = settings or load_settings()
    return mail_setup(
        host=_secret_text(settings.smtp_host),
        port=_smtp_port(_secret_text(settings.smtp_port)),
        user=_secret_text(settings.smtp_user),
        has_password=_secret_text(settings.smtp_password) is not None,
        sender=_secret_text(settings.smtp_from),
        admin_to=_secret_text(settings.feedback_email_to),
    )


def build_mail_sender(settings: Settings | None = None, *, setup=None, timeout: float = 10.0):
    """메일 보내는 쪽(MailSenderPort). 가짜 모드는 **보내지 않고** 기억만 하는 메모리 구현,
    설정이 빠져 있으면 준비되지 않은 자리 표시, 다 있으면 smtplib(암호화 필수)."""
    settings = settings or load_settings()
    setup = setup if setup is not None else build_mail_setup(settings)
    if settings.fake_llm:
        from rra.adapters.fake.notify import MemoryMailSender

        return MemoryMailSender(ready=setup.ready)
    from rra.adapters.notify import NoMailSender, SmtpMailSender

    if not setup.ready:
        return NoMailSender()
    return SmtpMailSender(
        host=_secret_text(settings.smtp_host) or "",
        port=_smtp_port(_secret_text(settings.smtp_port)) or 0,
        user=_secret_text(settings.smtp_user) or "",
        password=_secret_text(settings.smtp_password) or "",
        sender=_secret_text(settings.smtp_from) or "",
        timeout=timeout,
    )


def build_notifier(settings: Settings | None = None, *, tasks=None, mail=None):
    """알림 포트(NotifierPort) — 기능은 `parts.notifier`/`ctx.notifier` 의 `notify(알림)` 만 부른다.

    `config/notify.yaml enabled: false` 면 아무것도 하지 않는 자리 표시(NoNotifier). 켜져 있으면
    NotifyRouter: 앱 안 알림함·관리자 알림함(파일, 가짜 모드는 메모리) + 사내 업무메일. 다시
    보내기는 제안서 생성과 다른 실행기로 띄운다(`rra runs active` 가 세는 작업과 섞이지 않게)."""
    import asyncio

    from rra.adapters.notify import NoNotifier
    from rra.application.services.notify_router import NotifyRouter

    settings = settings or load_settings()
    cfg = notify_settings(settings)
    if not cfg.enabled:
        return NoNotifier()
    setup = build_mail_setup(settings)
    if settings.fake_llm:
        from rra.adapters.fake.notify import MemoryAdminInbox, MemoryInbox

        inbox, admin_inbox = MemoryInbox(), MemoryAdminInbox()
    else:
        from rra.adapters.notify import FileAdminInbox, FileInbox

        root = data_location(settings, "notifications")
        inbox, admin_inbox = FileInbox(root), FileAdminInbox(root)
    if tasks is None:
        from rra.adapters.runs import AsyncioTaskRunner

        tasks = AsyncioTaskRunner()
    return NotifyRouter(
        inbox=inbox,
        prefs=inbox,
        admin_inbox=admin_inbox,
        mail=mail
        if mail is not None
        else build_mail_sender(settings, setup=setup, timeout=cfg.mail_timeout_seconds),
        failures=admin_inbox,
        tasks=tasks,
        setup=setup,
        settings=cfg,
        app_url=str(api_config(settings).get("public_origin") or ""),
        admin_to=_secret_text(settings.feedback_email_to),
        clock=system.utc_now,
        new_token=system.new_token,
        sleep=asyncio.sleep,
    )


def build_daily_jobs(settings: Settings | None = None, *, tasks=None, periodic: bool | None = None):
    """하루 한 번 할 일(DailyJobs) — 알림용. 기능은 `ctx.add_daily_job(이름, fn)` 로 건다.
    주기 확인은 알림이 켜져 있고 가짜 모드가 아닐 때만 켠다(시험은 `run_due(now)` 를 직접 부름)."""
    import asyncio

    from rra.application.services.daily_jobs import DailyJobs

    settings = settings or load_settings()
    cfg = notify_settings(settings)
    if settings.fake_llm:
        from rra.adapters.fake.notify import MemoryJobState

        state: Any = MemoryJobState()
    else:
        from rra.adapters.notify import FileJobState

        state = FileJobState(data_location(settings, "notifications"))
    if tasks is None:
        from rra.adapters.runs import AsyncioTaskRunner

        tasks = AsyncioTaskRunner()
    if periodic is None:
        periodic = bool(cfg.enabled) and not settings.fake_llm
    return DailyJobs(
        state,
        now=system.local_now_with_zone,
        settings=cfg.daily,
        tasks=tasks,
        sleep=asyncio.sleep,
        periodic=periodic,
    )


def build_notification_center(notifier):
    """알림함 읽기·알림 설정(NotificationCenter) — 알림 포트와 같은 갈래 구현을 쓴다.
    알림이 꺼져 있으면(자리 표시) None."""
    from rra.application.services.notification_center import NotificationCenter
    from rra.application.services.notify_router import NotifyRouter

    if not isinstance(notifier, NotifyRouter):
        return None
    return NotificationCenter(
        inbox=notifier.inbox,
        prefs=notifier.prefs,
        admin_inbox=notifier.admin_inbox,
        failures=notifier.failures,
        setup=notifier.effective_setup,
        mail_ready=lambda: notifier.mail_ready,
        clock=system.utc_stamp_exact,
    )


def build_admin_desk(settings: Settings | None = None, *, notifier=None, daily_jobs=None):
    """관리자 화면 틀이 읽는 것(AdminDesk) — `config/admin.yaml enabled: false` 면 None.
    알림이 꺼져 있어도 열린다(메일 설정 상태만 보인다)."""
    from rra.application.services.notification_center import AdminDesk
    from rra.compose_ext._photo_audit import build_photo_check_line
    from rra.config_loader import feature_config
    from rra.domain.rules.notify import AdminSettings

    settings = settings or load_settings()
    if not feature_config(settings, ADMIN_CONFIG, AdminSettings).enabled:
        return None
    center = build_notification_center(notifier)
    setup = center.setup if center is not None else build_mail_setup(settings)
    return AdminDesk(
        center=center, setup=setup, jobs=daily_jobs, photo_check=build_photo_check_line(settings)
    )


def build_notify_status(settings: Settings | None = None) -> dict[str, Any]:
    """`rra notify status` 용 — 메일 설정 여부·빠진 항목 **이름**·하루 한 번 할 일의 마지막 실행.
    값(주소·계정·서버 이름)은 담지 않는다. API 를 띄우지 않고 파일만 읽는다."""
    from rra.domain.rules.notify import missing_mail_settings

    settings = settings or load_settings()
    cfg = notify_settings(settings)
    setup = build_mail_setup(settings)
    jobs = build_daily_jobs(settings, periodic=False)
    return {
        "enabled": bool(cfg.enabled),
        "mail_ready": bool(setup.ready),
        "admin_mail_ready": bool(setup.admin_ready),
        "missing": missing_mail_settings(setup),
        "run_at": cfg.daily.run_at,
        "jobs": {name: run.model_dump() for name, run in jobs.state.load().items()},
    }


def build_notifications_archive(settings: Settings | None = None):
    """알림 폴더 묶음 (ADR 0093) — `data/notifications/` 를 run 폴더와 같은 방식(tar.gz, 링크는
    따라가지 않고 잠금·임시 파일은 뺀다, 풀 때 700/600·경로 검사)으로 묶고 푼다. 알림함·알림 설정
    (직원이 넣은 주소)이 복원 뒤 비지 않게. 메일 실패 기록과 하루 일의 마지막 실행도 함께 든다 —
    작고, 주소·본문이 없고, 하루 일 기록이 있어야 같은 날로 되살렸을 때 알림이 한 번 더 나가지
    않는다."""
    from rra.adapters.runs.archive import TarRunArchive

    settings = settings or load_settings()
    limits = security_config(settings).get("backup_limits") or {}
    return TarRunArchive(
        data_location(settings, "notifications"),
        max_bytes=int(limits.get("restore_max_mb", 4096)) << 20,
        max_files=int(limits.get("restore_max_files", 200_000)),
    )


# 백업에 함께 묶는 기능 데이터 폴더 (ADR 0102) — {묶음 이름: (기능 폴더 이름, 그 아래 하위 폴더)}.
# feedback 은 접수(reports/)만 — 같은 폴더의 선택 기록·카드 수정 기록(*.jsonl)은 넣지 않는다.
# auth/ 는 비밀 키와 함께 다뤄야 해서 넣지 않는다(따로 결정).
_FEATURE_BACKUP_DIRS: dict[str, tuple[str, str]] = {
    # 오류·건의 접수 (ADR 0098) — 하위 폴더는 기능의 `REPORTS_DIR` 그대로(아래 함수에서)
    "feedback": ("feedback", "@feedback.REPORTS_DIR"),
    "deadlines": ("deadlines", ""),  # 기한 알림 보낸 기록 (ADR 0096)
    "shares": ("shares", ""),  # 공유 목록·의견 (ADR 0103)
    "patents": ("patents", "filing"),  # 특허 출원 완료 표시 (ADR 0104 덧붙임)
    "promo": ("promo", ""),  # 원문공개 확인 목록 (ADR 0106 덧붙임)
    "outcomes": ("outcomes", "fields"),  # 확인한 과제 분야 (ADR 0122)
    "ratings": ("ratings", ""),  # 한 줄 평가 (ADR 0131) — 지문 비밀 ratings_key/ 는 넣지 않는다
    "periodicals": ("periodicals", ""),  # 주간·월간 정기 보고서 (ADR 0147)
}


def build_feature_archives(settings: Settings | None = None):
    """`rra db backup`/`restore` 의 기능 데이터 묶음 (ADR 0102) — {이름: FeatureArchive}.
    알림 폴더와 같은 구현(TarRunArchive: 링크는 따라가지 않고 잠금·임시 파일은 뺀다, 풀 때 700/600·
    경로 검사). 폴더가 없으면 빈 묶음. 복원 위치는 데이터 폴더 기준 상대 경로."""
    from rra.adapters.runs.archive import TarRunArchive
    from rra.application.usecases.maintain_db import FeatureArchive
    from rra.config_loader import feature_data_dir

    settings = settings or load_settings()
    limits = security_config(settings).get("backup_limits") or {}
    base = resolve_data_dir(settings)
    out = {}
    from rra.compose_ext.feedback import REPORTS_DIR as feedback_reports

    named = {"@feedback.REPORTS_DIR": feedback_reports}  # 기능이 쓰는 이름 — 한쪽만 바뀌지 않게
    for name, (folder, sub) in _FEATURE_BACKUP_DIRS.items():
        sub = named.get(sub, sub)
        root = feature_data_dir(settings, folder)
        if sub:
            root = root / sub
        try:
            rel = root.relative_to(base).as_posix()
        except ValueError:  # 데이터 폴더 밖에 둔 기능 — 복원은 data/<기능 폴더>/<하위>/ 로
            rel = f"{folder}/{sub}" if sub else folder
        out[name] = FeatureArchive(
            TarRunArchive(
                root,
                max_bytes=int(limits.get("restore_max_mb", 4096)) << 20,
                max_files=int(limits.get("restore_max_files", 200_000)),
            ),
            rel,
        )
    return out
