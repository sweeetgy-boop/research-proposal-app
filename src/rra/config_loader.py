"""설정 로더 — config/*.yaml 읽기·병합·환경변수 우선순위. 조립(composition)은 이 결과만 받는다.

I/O 라이브러리 객체(httpx·sqlite·모델)는 만들지 않는다. 돌려주는 것은 dict 와 domain 값 객체다.
비밀은 Settings(SecretStr) 에만 있고, 이 모듈은 값의 유무만 본다 (보안 D).
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess  # nosec B404 - git rev-parse 만, 인자 고정·shell 없음
from collections.abc import Callable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any, TypeVar

import yaml
from pydantic import BaseModel

from rra.domain.models import StrategyCatalog
from rra.domain.rules.idf import IdfWeightingRule
from rra.domain.rules.keywords import KeywordRule
from rra.domain.rules.lint import LintRules
from rra.domain.rules.overlap import OwnUnit
from rra.domain.rules.overlap_switches import OverlapSwitches
from rra.domain.rules.relevance import RelevanceFloor
from rra.domain.rules.source_ip import IpPolicy, split_ips
from rra.domain.rules.synonyms import SynonymConfig
from rra.domain.rules.writer import on_off, parse_writer
from rra.settings import Settings

DEFAULT_STAGE = "compose"
TEMPLATE = "proposal_korail"
STRATEGY_FILE = "templates/korail_strategy.yaml"
STRATEGY_DRAFT_FILE = "templates/korail_strategy.draft.yaml"
STRATEGY_SOURCES = ("draft", "confirmed")
SLOTS_FILE = f"templates/{TEMPLATE}.slots.yaml"
FORM_FILE = f"templates/{TEMPLATE}.hwpx"


logger = logging.getLogger(__name__)


# ── 원시 읽기 ──────────────────────────────────────────────
def read_config(name: str, settings: Settings) -> dict[str, Any]:
    path = Path(settings.config_dir) / name
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def env_first(settings: Settings, field: str, fallback: Any) -> Any:
    """환경변수가 실제로 설정되었으면 그 값을, 아니면 yaml 값을 쓴다."""
    if field in settings.model_fields_set:
        return getattr(settings, field)
    return fallback if fallback is not None else getattr(settings, field)


def security_config(settings: Settings) -> dict[str, Any]:
    return read_config("security.yaml", settings)


def allowed_domains(settings: Settings) -> list[str]:
    return list(security_config(settings).get("allowed_domains") or [])


def input_limits(settings: Settings) -> dict[str, Any]:
    return security_config(settings).get("input_limits") or {}


def auth_config(settings: Settings) -> dict[str, Any]:
    """config/auth.yaml (비밀 아님) — 공용 계정 자료 범위·일일 상한·잠금 정책·저장소 경로."""
    raw = read_config("auth.yaml", settings)
    guest = raw.get("guest") or {}
    limits = raw.get("limits") or {}
    lockout = raw.get("lockout") or {}
    return {
        "store_dir": data_location(settings, "auth", cfg=raw),
        "include_internal": bool(guest.get("include_internal", False)),
        "min_password_length": int(guest.get("min_password_length", 8)),
        "limits": {
            "guest_runs_per_day": int(limits.get("guest_runs_per_day", 10)),
            "staff_runs_per_day": int(limits.get("staff_runs_per_day", 20)),
            # 공용 계정의 하루 AI 호출 상한 (ADR 0069). 0·없음 = 상한 없음
            "guest_ai_calls_per_day": max(0, int(limits.get("guest_ai_calls_per_day", 0) or 0)),
        },
        "lockout": {k: v for k, v in lockout.items() if isinstance(v, int | float)},
        "trust_cf_connecting_ip": api_config(settings)["trust_cf_connecting_ip"],
        "trust_forwarded_from_loopback": api_config(settings)["trust_forwarded_from_loopback"],
    }


def llm_budget(settings: Settings) -> dict[str, Any]:
    """외부(gemini) LLM 일일 전체 호출 상한 — llm.yaml budget. limit 0 이면 상한 없음."""
    raw = read_config("llm.yaml", settings).get("budget") or {}
    return {
        "limit": int(raw.get("gemini_daily_calls", 300)),
        "path": data_location(settings, "llm_budget", cfg=raw),
    }


API_CONFIG_FILE = "api.yaml"
API_CONFIG_KEYS = (
    "public_origin",
    "trust_cf_connecting_ip",
    "trust_forwarded_from_loopback",
    "ops",
)
# 운영 점검(`rra ops check`, 계약 healthz-status.md) — tailscale 명령 경로. 없으면 tunnel unknown
OPS_TAILSCALE_BIN_DEFAULT = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
OPS_CONFIG_KEYS = ("tailscale_bin",)


def api_config(settings: Settings) -> dict[str, Any]:
    """config/api.yaml → {"public_origin": str, "trust_cf_connecting_ip": bool,
    "trust_forwarded_from_loopback": bool, "ops": {"tailscale_bin": str}} (보안 G).

    파일이 없으면 public_origin "" · 나머지 False · ops.tailscale_bin 은 기본 경로. 모르는 키는
    오류.
    public_origin 은 `https://host[:port]` 만(경로·쿼리 없음, 끝 슬래시 제거) — 공개 주소는
    항상 TLS 종단(역프록시) 뒤에 있어야 한다.
    """
    from urllib.parse import urlsplit

    raw = read_config(API_CONFIG_FILE, settings) or {}
    unknown = set(raw) - set(API_CONFIG_KEYS)
    if unknown:
        raise ValueError(f"config/{API_CONFIG_FILE} 에 모르는 키: {sorted(unknown)}")
    origin = str(raw.get("public_origin") or "").strip().rstrip("/")
    if origin:
        parts = urlsplit(origin)
        extra = parts.path or parts.query or parts.fragment
        if parts.scheme != "https" or not parts.netloc or extra:
            raise ValueError(
                f"config/{API_CONFIG_FILE} public_origin 은 https://호스트 형식이어야 합니다: "
                f"{origin!r}"
            )
        origin = f"https://{parts.netloc.lower()}"
    flags: dict[str, bool] = {}
    for key in ("trust_cf_connecting_ip", "trust_forwarded_from_loopback"):
        value = raw.get(key, False)
        if not isinstance(value, bool):
            raise ValueError(f"config/{API_CONFIG_FILE} {key} 는 true/false 여야 합니다.")
        flags[key] = value
    ops_raw = raw.get("ops") or {}
    if not isinstance(ops_raw, dict):
        raise ValueError(f"config/{API_CONFIG_FILE} ops 는 표(mapping)여야 합니다.")
    unknown_ops = set(ops_raw) - set(OPS_CONFIG_KEYS)
    if unknown_ops:
        raise ValueError(f"config/{API_CONFIG_FILE} ops 에 모르는 키: {sorted(unknown_ops)}")
    tailscale_bin = str(ops_raw.get("tailscale_bin") or OPS_TAILSCALE_BIN_DEFAULT).strip()
    return {"public_origin": origin, **flags, "ops": {"tailscale_bin": tailscale_bin}}


def retention_days(settings: Settings, default: int = 180) -> int:
    """I. runs/ 보존 기간 (security.yaml retention_days). 0 이하는 거부."""
    days = int(security_config(settings).get("retention_days", default))
    if days <= 0:
        raise ValueError("security.yaml retention_days 는 1 이상이어야 합니다.")
    return days


def source_config(settings: Settings, name: str) -> dict[str, Any]:
    """sources.yaml 의 항목. 없으면 config/<name>.yaml (molit·bai·mofe·datago·g2b 처럼 파일을 따로
    둔
    자료원)."""
    return read_config("sources.yaml", settings).get(name) or read_config(f"{name}.yaml", settings)


def public_ip_config(settings: Settings) -> dict[str, Any]:
    """sources.yaml `public_ip` — 현재 공인 IP 조회 URL·자료원 가용 상태 파일 (레인 I)."""
    return read_config("sources.yaml", settings).get("public_ip") or {}


# 등록 IP 목록을 저장소 밖(.env)에서 읽는 자료원 → Settings 필드 이름 (ADR 0067).
REGISTERED_IPS_SETTING: dict[str, str] = {"ntis": "ntis_registered_ips"}


def source_ip_policy(settings: Settings, name: str, *, label: str = "") -> IpPolicy:
    """자료원의 IP 제한 (sources.yaml `<source>.ip_restricted`). 항목이 없으면 제한 없음.

    등록 IP 목록은 `.env`(`RRA_NTIS_REGISTERED_IPS`)가 있으면 그것만 쓴다 — 서버 공인 IP 를
    공개 저장소에 적지 않는다(ADR 0067). 없으면 sources.yaml `registered_ips`(배포본은 빈 목록).
    """
    raw = dict(source_config(settings, name) or {})
    field = REGISTERED_IPS_SETTING.get(name)
    private = split_ips(getattr(settings, field, "") or "") if field else []
    if private:
        raw["registered_ips"] = private
    return IpPolicy.from_mapping(raw, label=label or name)


def policy_suggest_config(settings: Settings) -> dict[str, Any]:
    """① 정책 근거 추천 설정 (config/policy_suggest.yaml). 없으면 도메인 기본값."""
    raw = read_config("policy_suggest.yaml", settings)
    rel = raw.get("relevance") or {}
    terms = raw.get("generic_terms") or []
    if not isinstance(terms, list):
        raise ValueError("policy_suggest.yaml generic_terms 는 목록이어야 합니다.")
    return {
        "relevance": {
            k: (
                float(rel[k])
                if k in ("show_min", "confident_min", "guarantee_min")
                else int(rel[k])
            )
            for k in (
                "show_min",
                "confident_min",
                "strong_min_chars",
                "fragment_min_chars",
                "weak_min_keywords",
                "max_weak",
                "guarantee_min",
            )
            if isinstance(rel.get(k), int | float)
        },
        "generic_terms": [str(t) for t in terms],
        "search_pool": max(0, int(raw.get("search_pool") or 0)),
        "min_per_direction": {
            str(k): max(0, int(v))
            for k, v in (raw.get("min_per_direction") or {}).items()
            if isinstance(v, int)
        },
    }


def molit_config(settings: Settings) -> dict[str, Any]:
    """국토교통부 정책자료 수집 설정 (config/molit.yaml)."""
    return read_config("molit.yaml", settings)


def rnd_notice_config(settings: Settings) -> dict[str, Any]:
    """정부 R&D 공고(KAIA·IRIS) 스냅샷 수집 설정 (config/rnd_notice.yaml). 없으면 빈 dict."""
    return read_config("rnd_notice.yaml", settings)


def korail_web_config(settings: Settings) -> dict[str, Any]:
    """공사 홈페이지 스냅샷 수집 설정 (config/korail_web.yaml). 없으면 빈 dict."""
    return read_config("korail_web.yaml", settings)


# ── 데이터 폴더 (RRA_DATA_DIR) ───────────────────────────────
# 모든 실행 데이터(DB·크롤 스냅샷·캐시·vision_cache·inbox)는 레인 worktree 가 아니라 원 저장소의
# data/ 절대 경로에 둔다. worktree 를 지우면 그 안의 미커밋 데이터가 같이 사라지기 때문이다.
DATA_DIR_NAME = "data"
_GIT_TIMEOUT_SEC = 5
_announced: set[Path] = set()


@lru_cache(maxsize=16)
def _git_repo_root(cwd: str) -> Path | None:
    """`git rev-parse --git-common-dir` → 원 저장소 루트. 연결 worktree 에서도 본 체크아웃의
    `.git` 을 돌려주므로 그 부모가 원 저장소다. git 이 없거나 저장소 밖이면 None."""
    git = shutil.which("git")
    if git is None:
        return None
    try:
        proc = subprocess.run(  # nosec B603 - 절대 경로 실행 파일, 고정 인자, shell 없음  # noqa: S603
            [git, "rev-parse", "--git-common-dir"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SEC,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    common = Path(proc.stdout.strip())
    if not common.is_absolute():
        common = Path(cwd) / common
    common = common.resolve()
    if common.name != ".git":  # bare 저장소·서브모듈 — 어디가 루트인지 단정하지 않는다
        return None
    return common.parent


def resolve_data_dir(settings: Settings | None = None, *, cwd: Path | None = None) -> Path:
    """데이터 폴더 절대 경로. RRA_DATA_DIR(settings.data_dir) > 원 저장소/data > cwd/data.
    처음 정해질 때 경로 한 줄만 로그에 남긴다(값·비밀 없음)."""
    base = Path(cwd or Path.cwd()).resolve()
    override = settings.data_dir if settings is not None else None
    if override is not None:
        path = Path(override).expanduser()
        if not path.is_absolute():
            path = base / path
        path = path.resolve()
    else:
        root = _git_repo_root(str(base))
        path = (root if root is not None else base) / DATA_DIR_NAME
    if path not in _announced:
        _announced.add(path)
        logger.info("데이터 폴더: %s", path)
    return path


def data_path(settings: Settings | None, rel: str | Path, *, only_prefixed: bool = False) -> Path:
    """데이터 경로를 데이터 폴더 기준 절대 경로로. 절대 경로는 그대로.
    상대 경로는 앞의 `data/` 를 떼고 데이터 폴더 아래로 옮긴다
    (`data/korail_web` → <data_dir>/korail_web).
    only_prefixed=True 면 `data/` 로 시작하는 상대 경로만 옮기고 나머지 상대 경로(runs 등)는
    그대로 둔다."""
    path = Path(rel).expanduser()
    if path.is_absolute():
        return path
    parts = path.parts
    if parts and parts[0] == DATA_DIR_NAME:
        return resolve_data_dir(settings).joinpath(*parts[1:])
    if only_prefixed:
        return path
    return resolve_data_dir(settings) / path


# 데이터 위치 표 — 키: (설정을 읽는 함수, yaml 키, 기본값). composition 의 build_* 와 worktree 보호
# 테스트가 같은 표를 쓴다. 새 데이터 경로는 여기에 더한다 — 소스에 "data/…" 리터럴을 두지 않는다.
_DATA_LOCATIONS: dict[str, tuple[Callable[[Settings], Mapping[str, Any]], str, str]] = {
    "alio_catalog": (lambda s: source_config(s, "alio"), "catalog_dir", "data/catalog"),
    "alio_inbox": (lambda s: source_config(s, "alio"), "inbox_dir", "data/inbox/alio"),
    "alio_summary_inbox": (
        lambda s: source_config(s, "alio").get("summary") or {},
        "inbox_dir",
        "data/inbox/alio_summary",
    ),
    "own_projects_inbox": (lambda s: source_config(s, "own"), "projects_inbox", "data/inbox/own"),
    "own_docs_inbox": (lambda s: source_config(s, "own"), "docs_inbox", "data/inbox/own_docs"),
    "ntis_cache": (
        lambda s: source_config(s, "ntis").get("insights") or {},
        "cache_dir",
        "data/cache/ntis",
    ),
    "korail_web": (korail_web_config, "snapshot_dir", "data/korail_web"),
    "rnd_notice": (rnd_notice_config, "snapshot_dir", "data/rnd_notice"),
    "bai": (lambda s: read_config("bai.yaml", s), "snapshot_dir", "data/bai"),
    "molit": (molit_config, "store_dir", "data/molit"),
    "mofe": (lambda s: read_config("mofe.yaml", s), "store_dir", "data/mofe"),
    "datago": (lambda s: read_config("datago.yaml", s), "store_dir", "data/datago"),
    "vision_store": (
        lambda s: read_config(VISION_FILE, s).get("paths") or {},
        "store",
        "data/korail_web",
    ),
    "vision_snapshots": (
        lambda s: read_config(VISION_FILE, s).get("paths") or {},
        "snapshots",
        "data/korail_web/snapshots",
    ),
    "eval": (lambda s: {}, "", "data/eval"),
    # ② 유사과제 선택 기록(JSONL) — 임계치 조정용, doc_id·선택·점수·아이디어 해시만 (레인 A)
    "similar_choices": (
        lambda s: read_config("overlap.yaml", s).get("choices") or {},
        "log",
        "data/feedback/similar_choices.jsonl",
    ),
    # 문제 정의 카드 수정 짝(JSONL, ADR 0065) — 카드 내용·가명 ID 만, 이름·연락처 없음
    "card_edits": (
        lambda s: read_config("problem_card.yaml", s).get("paths") or {},
        "edits",
        "data/feedback/card_edits.jsonl",
    ),
    # 문제 정의 카드 재사용 캐시(계약 4.4절) — 카드만(입력 원문·식별값 없음), 고정 카드는 pinned/
    "problem_cards": (
        lambda s: read_config("problem_card.yaml", s).get("paths") or {},
        "cards",
        "data/cache/problem_cards",
    ),
    "bench": (lambda s: {}, "", "data/bench"),
    # 로그인 저장소(secret·staff.json·guest.json, 레인 A)·외부 LLM 일일 예산 카운터
    "auth": (lambda s: read_config("auth.yaml", s), "store_dir", "data/auth"),
    "llm_budget": (
        lambda s: read_config("llm.yaml", s).get("budget") or {},
        "counter",
        "data/cache/llm_budget.json",
    ),
    # 원격 LLM(Argon) 연결 상태 — 마지막 호출 결과 열거값·시각 (/healthz·화면 알림 띠, ADR 0055)
    "llm_status": (lambda s: {}, "", "data/cache/llm_status.json"),
    # 운영 상태(터널·로컬 모델) — `rra ops check`·`rra llm-check` 가 적고 /healthz 가 읽는다
    # (계약 docs/contracts/healthz-status.md, 열거값·시각만)
    "ops_status": (lambda s: {}, "", "data/cache/ops_status.json"),
    # 차별화 과제안 측정 줄(JSONL) — 호출마다 건수·시간·열거값만, 5 MB 넘으면 .1 로
    # (ADR 0055 덧붙임)
    "recommend_metrics": (lambda s: {}, "", "data/cache/recommend_metrics.jsonl"),
    "source_availability": (
        public_ip_config,
        "availability_file",
        "data/cache/source_availability.json",
    ),
    # 공용 계정 하루 AI 호출 카운터 {"date","count"} (ADR 0069)
    "guest_ai_calls": (lambda s: {}, "", "data/cache/guest_ai_calls.json"),
    # 배포 버전 파일 (tools/deploy.sh 가 쓰고 /healthz·화면 하단이 읽는다)
    "deploy_version": (lambda s: {}, "", "data/deploy/version.json"),
    # [G] 그림: Nano Banana 일일 상한 카운터·같은 명세 캐시
    # 정기 보고서 표지 그림의 하루 횟수 (ADR 0147) — 제안서 그림과 따로 센다
    "periodical_image_budget": (
        lambda s: _periodical_image(s),
        "budget_counter",
        "data/cache/periodical_image_budget.json",
    ),
    "figure_budget": (
        lambda s: read_config("figures.yaml", s),
        "budget_counter",
        "data/cache/figure_budget.json",
    ),
    "figure_cache": (lambda s: read_config("figures.yaml", s), "cache_dir", "data/cache/figures"),
    # [4] 실시간 자료 검색 캐시 (자료원+질의 해시 → 정규화 문서, 24시간)
    "live_search_cache": (
        lambda s: _live_search_raw(s),
        "cache_dir",
        "data/cache/live_search",
    ),
    # KIPRIS 일일 호출 카운터 {"date","count"} (live_search.yaml kipris_kr.daily_cap, 2026-11-09)
    "kipris_calls": (lambda s: {}, "", "data/cache/kipris_calls.json"),
    # 말뭉치 IDF 표 (ADR 0059, `rra db idf` 가 쓰고 스위치 idf_weighting 일 때 ② 판정이 읽는다)
    "idf_cache": (
        lambda s: read_config("overlap.yaml", s).get("idf_weighting") or {},
        "cache",
        "data/cache/idf.json",
    ),
    # 평가 체계(ADR 0058, 레인 D) — 봉인·연습 문제 묶음(문제 본문, 600), 평가용 Gemini 일일 카운터
    # (운영 llm_budget.json 과 별도 파일 — 운영 예산을 깎지 않는다)
    "eval_sealed": (lambda s: {}, "", "data/eval/sealed"),
    "eval_practice": (lambda s: {}, "", "data/eval/practice"),
    "eval_llm_budget": (lambda s: {}, "", "data/cache/eval_llm_budget.json"),
    # 양식 원본(별지 제2호서식 HWPX, 미커밋) — tools/build_form_template.py 의 입력,
    # `rra db backup` 이 DB 사본 옆에 함께 둔다 (2026-12-14)
    "form_templates": (lambda s: {}, "", "data/templates"),
    # 서식 등록(ADR 0090)의 양식 원본 폴더 — `config/forms/<id>.yaml` 의 original 파일 이름을 여기서
    # 찾는다(미커밋). 제안서 원본과 같은 폴더라 `rra db backup` 이 함께 백업한다
    "form_originals": (lambda s: {}, "", "data/templates"),
    # 현황 사진 저장본(ADR 0086) — <소유자>/staging·runs/<run>, 700/600.
    # `rra db backup` 이 runs/** 를 백업
    "photos": (lambda s: read_config(PHOTOS_FILE, s), "store_dir", "data/photos"),
    # 사용자별 사진 올리기 시각 {가명: [시각…]} (오늘·짧은 창 횟수 제한, 숫자뿐)
    "photo_uploads": (lambda s: {}, "", "data/cache/photo_uploads.json"),
    # 알림(ADR 0093) — 사용자별 알림함·알림 설정(<소유자>/inbox.jsonl·prefs.json), 관리자 알림함
    # (admin/inbox.jsonl), 메일 실패 기록(mail_failures.jsonl), 하루 한 번 할 일(jobs.json). 700/600
    "notifications": (lambda s: {}, "", "data/notifications"),
}
DATA_LOCATION_KEYS = ("db", *_DATA_LOCATIONS)


def data_location(settings: Settings, key: str, *, cfg: Mapping[str, Any] | None = None) -> Path:
    """표의 한 항목을 데이터 폴더 기준 절대 경로로. cfg 를 주면 그 매핑에서 읽는다(이미 읽은
    yaml)."""
    if key == "db":
        return data_path(settings, settings.db_path)
    loader, field, default = _DATA_LOCATIONS[key]
    table = cfg if cfg is not None else (loader(settings) or {})
    value = table.get(field) if field else None
    return data_path(settings, value or default)


def data_locations(settings: Settings) -> dict[str, Path]:
    """composition 이 쓰는 모든 데이터 경로 {키: 절대 경로}. 진단·보호 테스트용."""
    return {key: data_location(settings, key) for key in DATA_LOCATION_KEYS}


# ── LLM ────────────────────────────────────────────────────
# provider → .env 키 필드 (settings). mlx 는 키가 없다.
LLM_KEY_FIELDS: dict[str, str] = {"openai": "llm_api_key", "gemini": "gemini_api_key"}
REASONING_EFFORTS = ("low", "medium", "high")


def llm_config(
    settings: Settings,
    stage: str = DEFAULT_STAGE,
    *,
    provider: str | None = None,
    backup: bool = False,
) -> dict[str, Any]:
    """llm.yaml + 환경변수를 합쳐 단계별 LLM 설정을 만든다. 순수 딕셔너리 계산.

    provider 해석 순서: 인자 provider → stages[stage].provider → 환경변수 RRA_LLM_PROVIDER →
    yaml provider. 접속 정보(base_url·model·served_model·json_mode·reasoning_effort)는
    providers[provider] 에서, 없으면 예전 방식의 최상위 키에서. RRA_LLM_BASE_URL 은 기본 provider 를
    쓸 때만 base_url 을 덮는다.
    backup=True 면 그 단계를 **대신할** 모델의 설정(`backup_tier`·`backup_wait`, ADR 0146) — 단계에
    backup_tier 가 없으면 KeyError (있는지는 `backup_tier(settings, stage)` 로 먼저 본다).
    키 값은 돌려주지 않는다 — 어떤 settings 필드를 쓸지(api_key_field)만.
    """
    cfg = read_config("llm.yaml", settings)
    stages = cfg.get("stages") or {}
    if stage not in stages:
        raise KeyError(f"config/llm.yaml 의 stages 에 {stage!r} 가 없습니다: {sorted(stages)}")
    stage_cfg = stages[stage] or {}
    if backup:
        stage_cfg = _backup_stage(stage, stage_cfg)
    limits = cfg.get("limits") or {}
    timeout = cfg.get("timeout") or {}
    retries = cfg.get("retries") or {}
    default_provider = str(env_first(settings, "llm_provider", cfg.get("provider")) or "mlx")
    chosen = str(provider or stage_cfg.get("provider") or default_provider)
    table = dict((cfg.get("providers") or {}).get(chosen) or {})
    profile_name, profile = _model_profile(settings, cfg, table)
    table = {**table, **profile}  # 프로필 값이 provider 표의 같은 키를 덮는다
    base_url = table.get("base_url") or cfg.get("base_url")
    if chosen == default_provider and not stage_cfg.get("provider") and provider is None:
        base_url = env_first(settings, "llm_base_url", base_url)
    tier_name, tier = _model_tier(chosen, table, stage_cfg)
    effort = stage_cfg.get("reasoning_effort") or tier.get("reasoning_effort")
    if effort is None:
        effort = table.get("reasoning_effort")
    if effort is not None and str(effort) not in REASONING_EFFORTS:
        raise ValueError(
            f"providers.{chosen}.reasoning_effort 는 {'|'.join(REASONING_EFFORTS)} 중 하나입니다 "
            f"(none 금지): {effort!r}"
        )
    if "thinking_level" in table:
        raise ValueError(
            "thinking_level 은 reasoning_effort 와 함께 보낼 수 없습니다 — 설정에서 지우세요."
        )
    system_role = table.get("system_role", True)
    stop = [str(x) for x in (table.get("stop") or []) if str(x)]
    rate = _rate_config(chosen, table.get("rate"))
    return {
        "stage": stage,
        "provider": chosen,
        "profile": profile_name,
        "system_role": bool(system_role),
        "stop": stop,
        "context_length": int(table["context_length"]) if table.get("context_length") else None,
        "base_url": str(base_url),
        "model": stage_cfg.get("model")
        or tier.get("model")
        or table.get("model")
        or cfg.get("model")
        or "local",
        # 모델 이름표(models)를 쓰는 provider 는 요청 이름이 곧 실제 모델 이름이다 —
        # 단계마다 다를 수 있으므로 provider 표의 served_model 한 값으로 덮지 않는다
        "served_model": str(
            (stage_cfg.get("model") or tier.get("model") if tier else None)
            or table.get("served_model")
            or cfg.get("served_model")
            or ""
        ).strip()
        or None,
        # 이 단계가 쓰는 모델 이름표의 칸(main|fast…)과 화면에 보일 이름. 이름표가 없으면 None
        "tier": tier_name,
        "label": str(tier.get("label") or "").strip() or None,
        "api_key_field": LLM_KEY_FIELDS.get(chosen),
        "reasoning_effort": str(effort) if effort is not None else None,
        "max_tokens": int(stage_cfg.get("max_tokens", 1024)),
        # 추론 토큰이 max_tokens 안에 세어지는 모델의 여유 배수 (이름표마다, 상한은 max_tokens_cap)
        "max_tokens_factor": _token_factor(chosen, tier_name, tier.get("max_tokens_factor")),
        # 캐시 쓰기 — Gemini 만 끌 수 있다. 그 밖의 provider 는 모르는 칸이라 늘 True
        "cache_write": chosen != "gemini" or _flag(stage, "cache_write", stage_cfg),
        "max_tokens_cap": int(limits.get("max_tokens_cap", 4096)),
        "prompt_max_chars": int(limits.get("prompt_max_chars", 60_000)),
        "temperature": float(stage_cfg.get("temperature", cfg.get("temperature", 0.2))),
        "json_mode": str(table.get("json_mode") or cfg.get("json_mode", "auto")),
        "timeout": {
            "connect": float(timeout.get("connect", 5)),
            "read": float(timeout.get("read", 180)),
            "write": float(timeout.get("write", 10)),
            "pool": float(timeout.get("pool", 5)),
        },
        # 로컬 서버의 첫 요청(모델 적재) 읽기 제한 — 어댑터가 첫 호출에만 쓴다 (healthz-status §3)
        "first_request_timeout": float(timeout.get("first_request", 300)),
        "retry": {
            "attempts": int(retries.get("attempts", 3)),
            "backoff_sec": float(retries.get("backoff_sec", 0.5)),
            "max_backoff_sec": float(retries.get("max_backoff_sec", 8)),
        },
        # 원격 provider 의 공유 호출 제한기 설정. None 이면 제한기 없음 (로컬 mlx)
        "rate": rate,
        # 단계별 대기 상한(ADR 0089) — {seconds, retries}. seconds 가 없으면 상한 없음
        # (종전 read 안전선만)
        "wait": _stage_wait(stage, stage_cfg.get("wait")),
    }


def wait_total_seconds(settings: Settings) -> float | None:
    """llm.yaml wait_total_seconds — 판정·최종 검토 한 번의 전체 대기 상한(ADR 0089).
    없으면 None."""
    raw = read_config("llm.yaml", settings).get("wait_total_seconds")
    if raw is None:
        return None
    value = float(raw)
    if value <= 0:
        raise ValueError(f"llm.yaml wait_total_seconds 는 0 보다 커야 합니다: {raw!r}")
    return value


def _stage_wait(stage: str, raw: Any) -> dict[str, Any]:
    """stages.<단계>.wait: {seconds: 45, retries: 1} → 검증한 값. 원격 provider 만 어댑터가 쓴다."""
    if raw is None:
        return {"seconds": None, "retries": 1}
    if not isinstance(raw, dict):
        raise ValueError(f"stages.{stage}.wait 는 {{seconds, retries}} 표여야 합니다: {raw!r}")
    seconds = raw.get("seconds")
    retries = int(raw.get("retries", 1))
    if seconds is not None and float(seconds) <= 0:
        raise ValueError(f"stages.{stage}.wait.seconds 는 0 보다 커야 합니다: {seconds!r}")
    if retries < 0:
        raise ValueError(f"stages.{stage}.wait.retries 는 0 이상이어야 합니다: {retries!r}")
    return {"seconds": float(seconds) if seconds is not None else None, "retries": retries}


DEFAULT_TIER = "main"


def backup_tier(settings: Settings, stage: str) -> str | None:
    """stages.<단계>.backup_tier — 그 단계의 모델이 실패했을 때 한 번 대신할 이름표 칸(ADR 0146).
    없거나 단계의 tier 와 같으면 None(대신하지 않는다)."""
    stage_cfg = (read_config("llm.yaml", settings).get("stages") or {}).get(stage) or {}
    name = str(stage_cfg.get("backup_tier") or "").strip()
    return name if name and name != str(stage_cfg.get("tier") or DEFAULT_TIER) else None


def _backup_stage(stage: str, stage_cfg: dict[str, Any]) -> dict[str, Any]:
    """대신할 모델의 단계 설정 — 이름표만 backup_tier 로, 대기 상한은 backup_wait(없으면 wait)."""
    name = str(stage_cfg.get("backup_tier") or "").strip()
    if not name:
        raise KeyError(f"llm.yaml stages.{stage} 에 backup_tier 가 없습니다.")
    dropped = ("model", "reasoning_effort")  # 단계에 못 박은 값은 앞 모델의 것
    kept = {k: v for k, v in stage_cfg.items() if k not in dropped}
    return {**kept, "tier": name, "wait": stage_cfg.get("backup_wait", stage_cfg.get("wait"))}


def _token_factor(provider: str, tier: str | None, raw: Any) -> float:
    value = 1.0 if raw is None else float(raw)
    if value < 1:
        raise ValueError(
            f"providers.{provider}.models.{tier}.max_tokens_factor 는 1 이상이어야 합니다: {raw!r}"
        )
    return value


def _flag(stage: str, name: str, stage_cfg: dict[str, Any]) -> bool:
    value = stage_cfg.get(name, True)
    if not isinstance(value, bool):
        raise ValueError(f"llm.yaml stages.{stage}.{name} 는 true|false 입니다: {value!r}")
    return value


def _model_tier(
    provider: str, table: dict[str, Any], stage_cfg: dict[str, Any]
) -> tuple[str | None, dict[str, Any]]:
    """provider 표의 모델 이름표 `models: {main: {model, label, reasoning_effort}, fast: {…}}` 에서
    이 단계가 쓸 칸. 단계의 `tier`(없으면 main)로 고른다. 이름표가 없는 provider(로컬 mlx 등)는
    빈 값 — 종전처럼 provider 표의 model 을 쓴다. 외부 모델 이름은 이 표 한 곳에서만 바꾼다
    (ADR 0084)."""
    tiers = table.get("models")
    if not isinstance(tiers, dict) or not tiers:
        return None, {}
    name = str(stage_cfg.get("tier") or DEFAULT_TIER)
    if name not in tiers:
        raise KeyError(
            f"llm.yaml providers.{provider}.models 에 {name!r} 칸이 없습니다: {sorted(tiers)}"
        )
    tier = dict(tiers[name] or {})
    if not str(tier.get("model") or "").strip():
        raise ValueError(f"providers.{provider}.models.{name}.model 이 비어 있습니다.")
    return name, tier


def model_labels(settings: Settings, provider: str = "gemini") -> dict[str, str]:
    """화면에 보일 외부 모델 이름 — 이름표 칸마다 {칸: label}. label 이 없으면 모델 이름.
    이름표가 없으면 빈 값(화면은 모델 이름 없이 "AI" 로만 쓴다)."""
    table = (read_config("llm.yaml", settings).get("providers") or {}).get(provider) or {}
    tiers = table.get("models")
    if not isinstance(tiers, dict):
        return {}
    out: dict[str, str] = {}
    for name, tier in tiers.items():
        tier = tier or {}
        label = str(tier.get("label") or tier.get("model") or "").strip()
        if label:
            out[str(name)] = label
    return out


RATE_DEFAULT_PROVIDERS = ("gemini", "openai")
RATE_DEFAULTS = {"concurrency": 4, "per_minute": 60}


def _rate_config(provider: str, raw: Any) -> dict[str, int] | None:
    if raw is None and provider not in RATE_DEFAULT_PROVIDERS:
        return None
    table = raw if isinstance(raw, dict) else {}
    return {
        "concurrency": max(1, int(table.get("concurrency", RATE_DEFAULTS["concurrency"]))),
        "per_minute": max(0, int(table.get("per_minute", RATE_DEFAULTS["per_minute"]))),
    }


# ── 이미지 판독 (P3, config/vision.yaml) ───────────────────
VISION_FILE = "vision.yaml"


def vision_config(settings: Settings) -> dict[str, Any]:
    """config/vision.yaml → 거르기·상한·경로·순서. 값 객체(ImageFilterConfig)는 domain 에서
    만든다."""
    cfg = read_config(VISION_FILE, settings)
    paths = cfg.get("paths") or {}
    order = cfg.get("order") or {}
    ocr = cfg.get("ocr") or {}
    return {
        "filter": dict(cfg.get("filter") or {}),
        "photo": dict(cfg.get("photo") or {}),
        "cap": int(cfg.get("cap", 2000)),
        "concurrency": int(cfg.get("concurrency", 1)),
        "snapshots_dir": str(data_location(settings, "vision_snapshots", cfg=paths)),
        "store_dir": str(data_location(settings, "vision_store", cfg=paths)),
        "sample_dir": str(paths.get("sample", "docs/ocr-sample")),
        "order_keywords": {k: list(v) for k, v in order.items() if isinstance(v, list)},
        "attachments": {
            "formats": [
                str(x)
                for x in (
                    (cfg.get("attachments") or {}).get("formats")
                    or ["hwpx", "hwp", "pdf", "pptx", "xlsx"]
                )
            ],
            "max_images_per_file": int(
                (cfg.get("attachments") or {}).get("max_images_per_file", 200)
            ),
            "max_image_bytes": int(
                (cfg.get("attachments") or {}).get("max_image_bytes", 8 * 1024 * 1024)
            ),
            "min_pixels": int((cfg.get("attachments") or {}).get("min_pixels", 20_000)),
        },
        "ocr": {
            "languages": [str(x) for x in (ocr.get("languages") or ["ko-KR", "en-US"])],
            "max_bytes": int(ocr.get("max_bytes", 15 * 1024 * 1024)),
            "max_pixels": int(ocr.get("max_pixels", 40_000_000)),
            "timeout_sec": float(ocr.get("timeout_sec", 90)),
        },
        "image_max_bytes": int(cfg.get("image_max_bytes", 8 * 1024 * 1024)),
        "sample_per_type": int(cfg.get("sample_per_type", 30)),
    }


def _model_profile(
    settings: Settings, cfg: dict[str, Any], table: dict[str, Any]
) -> tuple[str | None, dict[str, Any]]:
    """provider 표의 model_profile(또는 RRA_LLM_PROFILE) → model_profiles[name]. 없으면 빈 값."""
    name = settings.llm_profile or table.get("model_profile")
    if not name:
        return None, {}
    profiles = cfg.get("model_profiles") or {}
    if name not in profiles:
        raise KeyError(
            f"config/llm.yaml 의 model_profiles 에 {name!r} 가 없습니다: {sorted(profiles)}"
        )
    profile = dict(profiles[name] or {})
    if "served_model" in profile and isinstance(profile["served_model"], str):
        profile["served_model"] = str(Path(profile["served_model"]).expanduser())
    return str(name), profile


def model_profiles(settings: Settings) -> dict[str, dict[str, Any]]:
    """llm.yaml model_profiles 전체 (벤치 보고용)."""
    return dict(read_config("llm.yaml", settings).get("model_profiles") or {})


def llm_fallback(settings: Settings, stage: str = DEFAULT_STAGE) -> str | None:
    """stages[stage].fallback — 그 단계가 실패했을 때 대신 쓸 provider 이름(ADR 0027, compose 만
    쓴다).
    없거나 빈 값·none 이면 None. providers 표에 없는 이름은 오류."""
    cfg = read_config("llm.yaml", settings)
    stage_cfg = (cfg.get("stages") or {}).get(stage) or {}
    name = str(stage_cfg.get("fallback") or "").strip()
    if not name or name.lower() == "none":
        return None
    if name not in (cfg.get("providers") or {}):
        raise ValueError(f"stages.{stage}.fallback={name!r} 가 providers 표에 없습니다.")
    return name


def llm_key_present(settings: Settings, cfg: dict[str, Any]) -> bool:
    """이 provider 의 키가 .env 에 있는지 (값은 돌려주지 않는다). 키가 없는 provider 는 True."""
    field = cfg.get("api_key_field")
    if not field:
        return True
    secret = getattr(settings, field, None)
    return bool(
        secret is not None and secret.get_secret_value().strip().lower() not in ("", "none")
    )


def review_policy(settings: Settings) -> dict[str, Any]:
    """llm.yaml 의 review·external_llm 정책 (기본: auto=true, first_pass=on, include_internal=true).

    first_pass: ③ Argon 1차 검토(v1→v2)를 자동으로 돌릴지 — Argon 이 초안을 쓰면 자기 검토라 끈다
    (ADR 0032). ⑤ 최종 검토는 이 값과 무관하다."""
    cfg = read_config("llm.yaml", settings)
    review = cfg.get("review") or {}
    external = cfg.get("external_llm") or {}
    return {
        "auto": bool(review.get("auto", True)),
        "first_pass": on_off(review.get("first_pass"), True),
        "include_internal": bool(external.get("include_internal", True)),
    }


def compose_policy(settings: Settings) -> dict[str, Any]:
    """llm.yaml compose — [3] 섹션 작성자(ADR 0032). 키가 없으면 예전 흐름(local).

    writer: gemini(Argon 먼저, 실패 섹션만 로컬) | local(로컬 먼저, 실패 섹션만
    stages.compose.fallback).
    concurrency: Argon 작성일 때 한 run 안에서 동시에 쓰는 섹션 수. local_check: L2 로컬 근거 대조
    (지지|부분|불일치, 시간 상한 없음 — ADR 0040)."""
    raw = read_config("llm.yaml", settings).get("compose") or {}
    return {
        "writer": parse_writer(raw.get("writer"), default="local"),
        "concurrency": max(1, int(raw.get("concurrency", 4))),
        "local_check": on_off(raw.get("local_check"), False),
    }


RUNS_FILE = "runs.yaml"


def runs_config(settings: Settings) -> dict[str, Any]:
    """config/runs.yaml — 동시에 도는 run 수(max_concurrent, Argon 작성일 때만 쓴다). 없으면 1."""
    raw = read_config(RUNS_FILE, settings)
    return {"max_concurrent": max(1, int(raw.get("max_concurrent", 1)))}


FIGURE_KINDS_DEFAULT = (
    "concept",
    "process",
    "schedule",
    "stat_chart",
    "comparison",
    "roadmap",
    "as_is_to_be",
    "technique",
)


def _figure_asset_dir(settings: Settings, value: str) -> Path:
    """그림 템플릿·번들 글꼴 폴더. 상대 경로("config/…")는 저장소 기준 — 설정 폴더 사본
    (RRA_CONFIG_DIR, 측정용)이면 사본 안("…/<사본>/templates/…") → 저장소 순서로 있는 곳을 고른다.
    2026-10-28 밤: 사본의 부모 기준으로만 찾아 글꼴이 없으면 밑그림이 글자 없이 그려졌다."""
    path = Path(value)
    if path.is_absolute():
        return path
    config_dir = Path(settings.config_dir)
    cands = [config_dir.parent / path]
    if path.parts and path.parts[0] == "config":
        cands.append(config_dir.joinpath(*path.parts[1:]))
    cands.append(Path(__file__).resolve().parents[2] / path)
    return next((c for c in cands if c.exists()), cands[0])


def llm_prices(settings: Settings):
    """llm.yaml prices → PriceTable (ADR 0147). 없으면 모든 모델을 넉넉히 어림한다."""
    from rra.domain.models.llm_price import PriceTable

    return PriceTable.model_validate(read_config("llm.yaml", settings).get("prices") or {})


def periodical_image_config(settings: Settings):
    """llm.yaml providers.gemini.periodical_image → PeriodicalImageSettings. 칸이 없으면 None."""
    from rra.domain.models.llm_price import PeriodicalImageSettings

    raw = _periodical_image(settings)
    return PeriodicalImageSettings.model_validate(raw) if raw else None


def _periodical_image(settings: Settings) -> Mapping[str, Any]:
    providers = read_config("llm.yaml", settings).get("providers") or {}
    return (providers.get("gemini") or {}).get("periodical_image") or {}


def figures_config(settings: Settings) -> dict[str, Any]:
    """config/figures.yaml ([G]) — 켜기·기본 개수·동시 수·크기·비율·팔레트·HWPX 배치·상한·경로."""
    raw = read_config("figures.yaml", settings)
    hwpx = raw.get("hwpx") or {}
    fit = raw.get("fit") or {}
    fill = raw.get("page_fill") or {}
    kinds = [str(k) for k in (raw.get("kinds") or FIGURE_KINDS_DEFAULT)]
    aspects = {str(k): str(v) for k, v in (raw.get("aspect") or {}).items()}
    template_dir = _figure_asset_dir(
        settings, str(raw.get("template_dir") or "config/templates/figures")
    )
    fonts_dir = _figure_asset_dir(
        settings, str(raw.get("fonts_dir") or "config/templates/figures/fonts")
    )
    return {
        "enabled": bool(raw.get("enabled", True)),
        "max_default": int(raw.get("max_default", 3)),
        "concurrency": int(raw.get("concurrency", 3)),
        "dpi": int(raw.get("dpi", 300)),
        "max_png_bytes": int(raw.get("max_png_bytes", 512_000)),
        "width_px": int(raw.get("width_px", 1600)),
        "image_size": str(raw.get("image_size", "2K")),
        "aspects": aspects,
        "kinds": kinds,
        "spec_stage": str(raw.get("spec_stage", "figures")),
        "daily_image_cap": int(raw.get("daily_image_cap", 150)),
        "budget_counter": data_location(settings, "figure_budget", cfg=raw),
        "cache_dir": data_location(settings, "figure_cache", cfg=raw),
        "template_dir": template_dir,
        "fonts_dir": fonts_dir,
        "palette": dict(raw.get("palette") or {}),
        "auto_aspect": bool(raw.get("auto_aspect", True)),
        "max_techniques": int(raw.get("max_techniques", 2)),
        "auto_kinds": [
            str(k) for k in (raw.get("auto_kinds") or ("as_is_to_be", "stat_chart", "schedule"))
        ],
        "techniques": str(raw.get("techniques") or "figures/techniques.yaml"),
        "fit": {
            "min_text_pt": float(fit.get("min_text_pt", 9.0)),
            "height_share": float(fit.get("height_share", 1 / 3)),
            "body_width_mm": float(fit.get("body_width_mm", 153.8)),
            "page_height_mm": float(fit.get("page_height_mm", 297.0)),
            "max_image_redraws": int(fit.get("max_image_redraws", 1)),
            "ocr": bool(fit.get("ocr", True)),
            "ocr_box_em": float(fit.get("ocr_box_em", 1.2)),
        },
        # HWPX 쪽 채우기 (ADR 0079) — 그림 앞까지 쪽에 남는 높이로 그림 크기를 정한다
        "page_fill": {
            "enabled": bool(fill.get("enabled", True)),
            "max_height_share": float(fill.get("max_height_share", 0.45)),
            "min_width_share": float(fill.get("min_width_share", 0.8)),
            "floor_width_share": float(fill.get("floor_width_share", 0.6)),
            "min_text_pt": float(fill.get("min_text_pt", 6.0)),
            "tolerance_share": float(fill.get("tolerance_share", 0.03)),
        },
        "hwpx": {
            "placement": str(hwpx.get("placement", "inline")),
            "max_width_hwp": int(hwpx.get("max_width_hwp", 43606)),
            "caption_prefix": str(hwpx.get("caption_prefix", "그림")),
        },
    }


def technique_catalog(settings: Settings):
    """[11] config/figures/techniques.yaml → TechniqueCatalog (없으면 빈 목록 = 추천 안 함)."""
    from rra.domain.rules.techniques import catalog_from

    return catalog_from(read_config(figures_config(settings)["techniques"], settings))


def pipeline_config(settings: Settings):
    """config/pipeline.yaml → PipelineConfig (파일이 없으면 기본값). 모르는 키는 오류."""
    from rra.domain.models import PipelineConfig

    try:
        cfg = read_config("pipeline.yaml", settings)
    except FileNotFoundError:
        return PipelineConfig()
    known = set(PipelineConfig.model_fields)
    unknown = set(cfg or {}) - known
    if unknown:
        raise ValueError(f"config/pipeline.yaml 에 모르는 키: {sorted(unknown)}")
    return PipelineConfig(**(cfg or {}))


def _live_search_raw(settings: Settings) -> dict[str, Any]:
    try:
        cfg = read_config("live_search.yaml", settings) or {}
    except FileNotFoundError:
        return {}
    if not isinstance(cfg, dict):
        raise ValueError("config/live_search.yaml 은 매핑이어야 합니다.")
    return cfg


def live_search_config(settings: Settings):
    """config/live_search.yaml → LiveSearchConfig ([4], ADR 0031). 파일이 없으면 꺼짐(종전 동작).
    모르는 키는 오류. cache_dir 는 data_location("live_search_cache") 로 따로 읽는다."""
    from rra.domain.models.live_search import LiveSearchConfig

    cfg = dict(_live_search_raw(settings))
    cfg.pop("cache_dir", None)
    known = set(LiveSearchConfig.model_fields)
    unknown = set(cfg) - known
    if unknown:
        raise ValueError(f"config/live_search.yaml 에 모르는 키: {sorted(unknown)}")
    return LiveSearchConfig(**cfg)


def novelty_config(settings: Settings):
    """config/novelty.yaml → NoveltyConfig (새 과제 추천 갈래의 새로움 확인·유추 검색, ADR 0057).
    파일이 없으면 기본값. 모르는 키는 오류(맨 위 단계만 — 아래 단계는 pydantic 이 막는다)."""
    from rra.domain.rules.novelty import NoveltyConfig

    cfg = read_config("novelty.yaml", settings) or {}
    unknown = set(cfg) - set(NoveltyConfig.model_fields)
    if unknown:
        raise ValueError(f"config/novelty.yaml 에 모르는 키: {sorted(unknown)}")
    return NoveltyConfig.model_validate(cfg)


def problem_card_config(settings: Settings):
    """config/problem_card.yaml → ProblemCardConfig (문제 정의 카드, ADR 0065). 파일이 없으면
    기본값(꺼짐). 모르는 키는 오류."""
    from rra.domain.models.problem_card import ProblemCardConfig

    cfg = read_config("problem_card.yaml", settings) or {}
    unknown = set(cfg) - set(ProblemCardConfig.model_fields)
    if unknown:
        raise ValueError(f"config/problem_card.yaml 에 모르는 키: {sorted(unknown)}")
    return ProblemCardConfig.model_validate(cfg)


PHOTOS_FILE = "photos.yaml"


def photos_config(settings: Settings):
    """config/photos.yaml → PhotoSettings (현황 사진, ADR 0086). 파일이 없으면 기본값. 모르는 키는
    오류. 저장 위치(store_dir)는 위치 표 `photos` 가 읽는다 — 여기서는 뺀다."""
    from rra.domain.rules.photo_intake import PhotoSettings

    cfg = dict(read_config(PHOTOS_FILE, settings) or {})
    cfg.pop("store_dir", None)
    unknown = set(cfg) - set(PhotoSettings.model_fields)
    if unknown:
        raise ValueError(f"config/photos.yaml 에 모르는 키: {sorted(unknown)}")
    return PhotoSettings.model_validate(cfg)


def eval_config(settings: Settings):
    """config/eval.yaml → EvalSuiteConfig (평가 체계, ADR 0058). 파일이 없으면 기본값. 모르는 키는
    오류."""
    from rra.domain.models.eval_problem import EvalSuiteConfig

    cfg = read_config("eval.yaml", settings) or {}
    unknown = set(cfg) - set(EvalSuiteConfig.model_fields)
    if unknown:
        raise ValueError(f"config/eval.yaml 에 모르는 키: {sorted(unknown)}")
    return EvalSuiteConfig.model_validate(cfg)


def eval_config_flags(settings: Settings) -> dict[str, bool | int | float | str]:
    """EvalResult.config_flags — 비교에 뜻이 있는 스위치만(overlap.yaml facets·idf_weighting·
    synonyms·
    judgment·rerank·series). 경로·키 없음."""
    cfg = read_config("overlap.yaml", settings) or {}

    def enabled(section: str, default: bool) -> bool:
        raw = cfg.get(section) or {}
        return bool(raw.get("enabled", default)) if isinstance(raw, dict) else default

    rerank = cfg.get("rerank") or {}
    return {
        "facets.enabled": enabled("facets", False),
        "idf_weighting.enabled": enabled("idf_weighting", False),
        "synonyms.enabled": enabled("synonyms", False),
        "judgment.enabled": enabled("judgment", True),
        "series.enabled": enabled("series", True),
        "rerank.threshold": (
            float(rerank.get("threshold", 0.5)) if isinstance(rerank, dict) else 0.5
        ),
    }


def usability_config(settings: Settings):
    """config/usability.yaml → UsabilityConfig (파일이 없으면 기본값 = 전부 켬). 모르는 키 오류."""
    from rra.domain.models import UsabilityConfig

    cfg = read_config("usability.yaml", settings) or {}
    known = set(UsabilityConfig.model_fields)
    unknown = set(cfg) - known
    if unknown:
        raise ValueError(f"config/usability.yaml 에 모르는 키: {sorted(unknown)}")
    return UsabilityConfig(**cfg)


def section_checklists(settings: Settings) -> dict[str, list[dict[str, Any]]]:
    """config/templates/section_checklists.yaml → {섹션: [{element, question, keywords[]}]}.
    파일이 없으면 빈 dict (U3 보완 질문 없음)."""
    data = read_config("templates/section_checklists.yaml", settings) or {}
    out: dict[str, list[dict[str, Any]]] = {}
    for key, items in (data.get("sections") or {}).items():
        rows = []
        for item in items or []:
            if not isinstance(item, dict) or not item.get("element"):
                continue
            rows.append(
                {
                    "element": str(item["element"]),
                    "question": str(
                        item.get("question") or f"{item['element']} 을(를) 적어 주십시오."
                    ),
                    "keywords": [str(k) for k in (item.get("keywords") or []) if str(k)],
                }
            )
        out[str(key)] = rows
    return out


def recommend_policy(settings: Settings) -> dict[str, Any]:
    """llm.yaml 의 recommend 정책 (기본: auto=true — precheck 뒤 자동 1회)."""
    cfg = read_config("llm.yaml", settings)
    rec = cfg.get("recommend") or {}
    mode = str(rec.get("self_overlap", "warn"))
    if mode not in ("warn", "exclude"):
        raise ValueError(f"llm.yaml recommend.self_overlap 은 warn|exclude 중 하나: {mode!r}")
    return {"auto": bool(rec.get("auto", True)), "self_overlap": mode}


def served_model_aliases(served: str | None) -> frozenset[str]:
    """선언한 모델 이름과 같은 것으로 볼 문자열. 로컬 경로로 띄웠으면 서버는 절대경로를 싣는다."""
    if not served:
        return frozenset()
    names = {served}
    path = Path(served).expanduser()
    if path.exists():
        names.add(str(path.resolve()))
    return frozenset(names)


# ── 자료원·기관 ─────────────────────────────────────────────
def institutions(settings: Settings) -> list[dict[str, Any]]:
    """대상 기관 목록 (sources.yaml 최상위). 예전 위치(alio.institutions)도 읽는다."""
    cfg = read_config("sources.yaml", settings)
    return list(cfg.get("institutions") or (cfg.get("alio") or {}).get("institutions") or [])


def own_unit(settings: Settings) -> OwnUnit | None:
    """own 티어 기준 (sources.yaml own_unit). 설정이 없으면 None → own 티어 없음."""
    cfg = read_config("sources.yaml", settings).get("own_unit")
    if not cfg:
        return None
    return OwnUnit(
        org=str(cfg.get("org") or "korail"),
        departments=frozenset(str(d).strip() for d in cfg.get("departments") or [] if d),
    )


def keyword_rule(settings: Settings) -> KeywordRule:
    """유사과제 차단의 키워드 조건 (config/overlap.yaml `keywords`). 파일이 없으면 도메인 기본값."""
    cfg = read_config("overlap.yaml", settings).get("keywords") or {}
    rule = KeywordRule(
        min_hits=int(cfg.get("min_hits") or 2), core_min_hits=int(cfg.get("core_min_hits") or 1)
    )
    extra = cfg.get("generic_terms") or []
    if not isinstance(extra, list):
        raise ValueError("overlap.yaml keywords.generic_terms 는 목록이어야 합니다.")
    return rule.with_extra_generic([str(t) for t in extra])


def rerank_rule(settings: Settings):
    """reranker 점수 중심 판정 (config/overlap.yaml `rerank`, 레인 A). 절이 없으면 도메인 기본값."""
    from rra.domain.rules.overlap import RerankRule

    cfg = read_config("overlap.yaml", settings).get("rerank") or {}
    if not isinstance(cfg, dict):
        raise ValueError("overlap.yaml rerank 는 매핑이어야 합니다.")
    keys = ("threshold", "near_ratio", "show_min_score", "show_min_keywords")
    return RerankRule.model_validate({k: cfg[k] for k in keys if k in cfg})


def series_rule(settings: Settings):
    """② 같은 연작 묶기 (config/overlap.yaml `series`, ADR 0043). 절이 없으면 켜짐·도메인 기본값."""
    from rra.domain.rules.series import SeriesRule

    cfg = read_config("overlap.yaml", settings).get("series") or {}
    if not isinstance(cfg, dict):
        raise ValueError("overlap.yaml series 는 매핑이어야 합니다.")
    keys = ("enabled", "fetch_multiplier", "rerank_per_series", "rerank_max")
    return SeriesRule.model_validate({k: cfg[k] for k in keys if k in cfg})


def same_judgment_config(settings: Settings) -> dict[str, Any]:
    """AI 같음 판정 (config/overlap.yaml `judgment`, 레인 A). 없으면 켜짐·review→clarify·10건."""
    cfg = read_config("overlap.yaml", settings).get("judgment") or {}
    if not isinstance(cfg, dict):
        raise ValueError("overlap.yaml judgment 는 매핑이어야 합니다.")
    return {
        "enabled": bool(cfg.get("enabled", True)),
        "stage": str(cfg.get("stage") or "review"),
        "local_stage": str(cfg.get("local_stage") or ""),
        "max_candidates": max(1, min(10, int(cfg.get("max_candidates", 10)))),
        # ② 차별화 과제안 카드 겹침 재판정 (ADR 0039) — 끄면 종전 자기 중복 검사(e5)
        "cards": bool(cfg.get("cards", True)),
    }


def relevance_floor(settings: Settings) -> RelevanceFloor:
    """생성 근거의 관련도 하한 (config/overlap.yaml `evidence_floor`). 없으면 도메인 기본값.
    출처별 최소 보장(min_per_source)은 config/retrieval_mix.yaml 이 있으면 그 값이 우선한다."""
    cfg = read_config("overlap.yaml", settings).get("evidence_floor") or {}
    if not isinstance(cfg, dict):
        raise ValueError("overlap.yaml evidence_floor 는 매핑이어야 합니다.")
    keys = ("min_similarity", "min_keyword_hits", "min_per_source", "search_multiplier")
    values = {k: cfg[k] for k in keys if k in cfg}
    mix = _retrieval_mix_raw(settings)
    if mix is not None and "min_per_source" in mix:
        values["min_per_source"] = mix["min_per_source"]
    return RelevanceFloor.model_validate(values)


def load_overlap_switches(settings: Settings) -> OverlapSwitches:
    """유사과제 고도화 1단계 기능 스위치 (config/overlap.yaml `facets`·`idf_weighting`·`synonyms` 의
    `enabled`, ADR 0059). 절이 없거나 enabled 가 없으면 false."""
    cfg = read_config("overlap.yaml", settings)
    values: dict[str, bool] = {}
    for key in ("facets", "idf_weighting", "synonyms"):
        section = cfg.get(key) or {}
        if not isinstance(section, dict):
            raise ValueError(f"overlap.yaml {key} 는 매핑이어야 합니다.")
        values[key] = bool(section.get("enabled", False))
    return OverlapSwitches(**values)


def idf_weighting_rule(settings: Settings) -> IdfWeightingRule:
    """config/overlap.yaml `idf_weighting` 절의 값(enabled·cache 제외). 없으면 도메인 기본값."""
    cfg = read_config("overlap.yaml", settings).get("idf_weighting") or {}
    if not isinstance(cfg, dict):
        raise ValueError("overlap.yaml idf_weighting 은 매핑이어야 합니다.")
    keys = ("min_weight_ratio", "min_doc_freq", "max_terms")
    return IdfWeightingRule.model_validate({k: cfg[k] for k in keys if k in cfg})


def synonym_config(settings: Settings) -> SynonymConfig:
    """config/overlap.yaml `synonyms` 절의 선별 값(enabled·candidates 제외)."""
    cfg = read_config("overlap.yaml", settings).get("synonyms") or {}
    if not isinstance(cfg, dict):
        raise ValueError("overlap.yaml synonyms 는 매핑이어야 합니다.")
    keys = ("min_doc_freq", "min_cooccur", "min_contain_extra")
    return SynonymConfig.model_validate({k: cfg[k] for k in keys if k in cfg})


def synonym_groups(settings: Settings) -> list[list[str]]:
    """`synonyms.candidates` 구역의 묶음(검토 전 후보) — 질의 확장용 [대표어, 구성원…]. 스위치가
    꺼져
    있으면 어디서도 쓰지 않는다."""
    cfg = read_config("overlap.yaml", settings).get("synonyms") or {}
    out: list[list[str]] = []
    for item in (cfg.get("candidates") if isinstance(cfg, dict) else None) or []:
        if not isinstance(item, dict):
            continue
        terms = [str(t) for t in (item.get("terms") or []) if t]
        canonical = str(item.get("canonical") or "")
        group = [canonical, *terms] if canonical else terms
        if len(group) >= 2:
            out.append(list(dict.fromkeys(group)))
    return out


def facets_config(settings: Settings) -> dict[str, Any]:
    """config/overlap.yaml `facets` 절의 값 — local_stage(분해에 쓰는 로컬 단계, 기본 clarify)."""
    cfg = read_config("overlap.yaml", settings).get("facets") or {}
    if not isinstance(cfg, dict):
        raise ValueError("overlap.yaml facets 는 매핑이어야 합니다.")
    return {"local_stage": str(cfg.get("local_stage") or "clarify")}


def overlap_candidates(settings: Settings):
    """config/overlap.yaml `candidates` → OverlapCandidateRule (ADR 0028). 절이 없으면 제한 없음."""
    from rra.domain.rules.overlap_candidates import OverlapCandidateRule, SourceMember

    cfg = read_config("overlap.yaml", settings).get("candidates") or {}
    if not isinstance(cfg, dict):
        raise ValueError("overlap.yaml candidates 는 매핑이어야 합니다.")

    def members(items: Any, where: str) -> tuple[SourceMember, ...]:
        if items is None:
            return ()
        if not isinstance(items, list):
            raise ValueError(f"overlap.yaml candidates.{where} 는 목록이어야 합니다.")
        out = []
        for item in items:
            if not isinstance(item, dict) or not item.get("source"):
                raise ValueError(f"overlap.yaml candidates.{where} 항목에는 source 가 필요합니다.")
            out.append(
                SourceMember(
                    source=str(item["source"]),
                    doc_types=tuple(str(x) for x in (item.get("doc_types") or [])),
                )
            )
        return tuple(out)

    research = cfg.get("research") or {}
    if not isinstance(research, dict):
        raise ValueError("overlap.yaml candidates.research 는 매핑이어야 합니다.")
    pool = cfg.get("pool") or {}
    if not isinstance(pool, dict):
        raise ValueError("overlap.yaml candidates.pool 은 매핑이어야 합니다.")
    return OverlapCandidateRule(
        project=members(cfg.get("project"), "project"),
        research=members(research.get("members"), "research.members"),
        research_k=int(research.get("k", 5)),
        per_source=int(pool.get("per_source", 0)),
        pool_size=int(pool.get("size", 30)),
    )


def _retrieval_mix_raw(settings: Settings) -> dict[str, Any] | None:
    if not (Path(settings.config_dir) / "retrieval_mix.yaml").is_file():
        return None
    cfg = read_config("retrieval_mix.yaml", settings)
    if not isinstance(cfg, dict):
        raise ValueError("retrieval_mix.yaml 은 매핑이어야 합니다.")
    return cfg


def retrieval_mix(settings: Settings):
    """config/retrieval_mix.yaml → RetrievalMix (파일이 없으면 None = 규칙 없음)."""
    from rra.domain.rules.retrieval_mix import RetrievalMix, SectionMix

    cfg = _retrieval_mix_raw(settings)
    if cfg is None:
        return None
    sections = {}
    for key, item in (cfg.get("sections") or {}).items():
        if not isinstance(item, dict):
            raise ValueError(f"retrieval_mix.yaml sections.{key} 는 매핑이어야 합니다.")
        sections[str(key)] = SectionMix(
            allow=tuple(str(x) for x in (item.get("allow") or [])),
            min_scholarly=int(item.get("min_scholarly", 0)),
            strict=bool(item.get("strict", False)),
        )
    only_in_raw = cfg.get("only_in") or {}
    if not isinstance(only_in_raw, dict):
        raise ValueError("retrieval_mix.yaml only_in 은 {doc_type: [섹션 키…]} 매핑이어야 합니다.")
    only_in = {str(k): tuple(str(x) for x in (v or [])) for k, v in only_in_raw.items()}
    return RetrievalMix(
        min_per_source=int(cfg.get("min_per_source", 6)),
        section_min_per_source=int(cfg.get("section_min_per_source", 2)),
        scholarly=tuple(str(x) for x in (cfg.get("scholarly") or ["paper", "report", "patent"])),
        sections=sections,
        overlap_exclude=tuple(str(x) for x in (cfg.get("overlap_exclude") or [])),
        only_in=only_in,
        candidates=overlap_candidates(settings),  # generate 의 판정도 같은 후보 집합(ADR 0028)
    )


# ── 양식 ───────────────────────────────────────────────────
def lint_rules(settings: Settings) -> LintRules:
    """config/templates/<TEMPLATE>.rules.yaml → LintRules. 섹션 순서 = sections."""
    data = read_config(f"templates/{TEMPLATE}.rules.yaml", settings)
    if not data.get("required_sections"):
        raise KeyError(f"templates/{TEMPLATE}.rules.yaml 에 required_sections 가 없습니다.")
    return LintRules.model_validate(data)


def strategy_source(settings: Settings) -> str:
    """config/strategy.yaml `source`: draft(초안 파일 사용) | confirmed(확정 파일, 기본)."""
    value = str(read_config("strategy.yaml", settings).get("source") or "confirmed")
    if value not in STRATEGY_SOURCES:
        raise ValueError(f"config/strategy.yaml source 는 draft|confirmed 중 하나: {value!r}")
    return value


def strategy_catalog(settings: Settings) -> StrategyCatalog:
    """코레일 전략체계. strategy.yaml source 가 draft 면 korail_strategy.draft.yaml(status=draft),
    confirmed 면 korail_strategy.yaml. 파일이 없거나 비면 빈 목록."""
    status = strategy_source(settings)
    data = read_config(STRATEGY_DRAFT_FILE if status == "draft" else STRATEGY_FILE, settings)
    return StrategyCatalog.model_validate(
        {
            "source": data.get("source") or "",
            "status": status,
            "directions": data.get("directions") or [],
        }
    )


def render_slots(settings: Settings) -> dict[str, Any]:
    """HWPX 자리표시자 선언 (config/templates/<TEMPLATE>.slots.yaml). 비어 있으면 KeyError."""
    data = read_config(SLOTS_FILE, settings)
    if not data.get("text"):
        raise KeyError(f"{SLOTS_FILE} 에 text 슬롯이 없습니다.")
    return data


def render_template_path(settings: Settings) -> Path | None:
    """실물 양식 HWPX 가 있으면 그 경로 (템플릿 모드), 없으면 None (생성 모드)."""
    path = Path(settings.config_dir) / FORM_FILE
    return path if path.is_file() else None


# ── 키 유무 (값은 절대 돌려주지 않는다) ─────────────────────
class MissingCredential(ValueError):
    """요청한 소스의 키가 .env 에 없다. 메시지에는 변수 이름만 (값 없음)."""


# 소스별 필요한 .env 변수 → Settings 필드
CREDENTIALS: dict[str, dict[str, str]] = {
    "scienceon": {
        "RRA_SCIENCEON_CLIENT_ID": "scienceon_client_id",
        "RRA_SCIENCEON_KEY": "scienceon_key",
        "RRA_SCIENCEON_MAC": "scienceon_mac",
    },
    "ntis": {"RRA_NTIS_KEY": "ntis_key"},
    "kipris": {"RRA_KIPRIS_KEY": "kipris_key"},
    "g2b": {"RRA_DATA_GO_KR_KEY": "data_go_kr_key"},  # 나라장터 입찰공고정보서비스 (공공데이터포털)
}
KEYED_SOURCES = tuple(CREDENTIALS)


def credential_status(settings: Settings, source: str) -> dict[str, bool]:
    """{변수 이름: 값이 있는지}. 값 자체는 돌려주지 않는다."""
    out = {}
    for env, field in CREDENTIALS.get(source, {}).items():
        secret = getattr(settings, field)
        out[env] = bool(secret is not None and secret.get_secret_value().strip())
    return out


def require_credentials(settings: Settings, source: str) -> None:
    missing = [env for env, ok in credential_status(settings, source).items() if not ok]
    if missing:
        raise MissingCredential(
            f"{source} 수집에 필요한 키가 .env 에 없습니다: {', '.join(missing)} "
            "(README 발급 절차 참고)"
        )


# ── 서식 등록 (ADR 0090) ───────────────────────────────────
FORMS_DIR = "forms"


def forms_config(settings: Settings):
    """config/forms/<id>.yaml → {id: FormSpec} (서식당 파일 하나, 파일 이름 = id, 이름순).

    서식을 더하는 일은 이 폴더에 파일 하나를 더하는 것뿐이다. 모르는 키·모양이 다른 값은 오류이고
    (어느 파일인지 알린다), 읽은 뒤 등록 정보 전체를 `domain/rules/forms.check_registry` 로 검사한다
    (항목 key 겹침, 이어받기 대상·원본 항목, 문서 종류 겹침). 폴더가 없으면 빈 dict.
    """
    from pydantic import ValidationError

    from rra.domain.models.form import FormSpec
    from rra.domain.rules import forms as form_rules

    root = Path(settings.config_dir) / FORMS_DIR
    specs: dict[str, FormSpec] = {}
    if not root.is_dir():
        return specs
    for path in sorted(root.glob("*.yaml")):
        where = f"config/{FORMS_DIR}/{path.name}"
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ValueError(f"{where}: 서식 등록 정보는 매핑이어야 합니다.")
        try:
            spec = FormSpec.model_validate(raw)
        except ValidationError as exc:
            lines = [
                ".".join(str(part) for part in err["loc"]) + ": " + err["msg"]
                for err in exc.errors()[:5]
            ]
            raise ValueError(f"{where}: " + "; ".join(lines)) from exc
        if spec.id != path.stem:
            raise ValueError(f"{where}: 파일 이름과 id 가 다릅니다: {spec.id}")
        specs[spec.id] = spec
    form_rules.check_registry(specs)
    return specs


# ── 기능 설정 (ADR 0092) ────────────────────────────────────
_FeatureModel = TypeVar("_FeatureModel", bound=BaseModel)
_FEATURE_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")


def feature_config(  # noqa: UP047 — 다른 모듈과 같은 TypeVar 표기
    settings: Settings, name: str, model: type[_FeatureModel]
) -> _FeatureModel:
    """`config/<name>.yaml` → model (pydantic). 새 기능은 파일별 함수를 더하지 않고 이것을 쓴다.

    - 파일이 없으면 기본값(`model()`), 모르는 키는 ValueError(오타를 조용히 넘기지 않는다).
    - 모든 기능 설정에는 `enabled` 칸이 있어야 한다 — 끄면 그 기능의 경로는 404, `/healthz features`
      에 false 로 나간다.
    - name 은 소문자·숫자·밑줄(파일 이름이 된다)."""
    if not _FEATURE_NAME.fullmatch(name or ""):
        raise ValueError(f"기능 이름은 소문자로 시작하는 소문자·숫자·밑줄입니다: {name!r}")
    fields = getattr(model, "model_fields", None)
    if not fields or "enabled" not in fields:
        raise TypeError(f"{getattr(model, '__name__', model)} 에 enabled 칸이 없습니다.")
    cfg = read_config(f"{name}.yaml", settings) or {}
    if not isinstance(cfg, dict):
        raise ValueError(f"config/{name}.yaml 은 키·값 표여야 합니다.")
    unknown = set(cfg) - set(fields) - {f.alias for f in fields.values() if f.alias}
    if unknown:
        raise ValueError(f"config/{name}.yaml 에 모르는 키: {sorted(unknown)}")
    return model.model_validate(cfg)


def feature_data_dir(settings: Settings, name: str) -> Path:
    """기능의 데이터 폴더 — 위치 표(`_DATA_LOCATIONS`)에 있는 키면 그 위치, 아니면
    `<데이터 폴더>/<name>`. 새 기능은 표를 고치지 않고 자기 이름의 폴더를 쓴다."""
    if name in DATA_LOCATION_KEYS:
        return data_location(settings, name)
    if not _FEATURE_NAME.fullmatch(name or ""):
        raise ValueError(f"데이터 폴더 이름은 소문자로 시작하는 소문자·숫자·밑줄입니다: {name!r}")
    return resolve_data_dir(settings) / name
