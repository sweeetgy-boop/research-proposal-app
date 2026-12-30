"""조립 지점 검증. 임베딩·DB·네트워크를 만들지 않는다."""

from pathlib import Path

import httpx
import pytest

from rra.adapters.llm.errors import InsecureLLMEndpoint
from rra.composition import build_llm, build_prompt_library
from rra.settings import Settings

ROOT_CONFIG = Path(__file__).parents[1] / "config"

YAML = """
provider: mlx
base_url: http://127.0.0.1:8080/v1
json_mode: prompt
temperature: 0.1
timeout: {connect: 1, read: 2, write: 3, pool: 4}
retries: {attempts: 5, backoff_sec: 0.25, max_backoff_sec: 2}
limits: {max_tokens_cap: 1500, prompt_max_chars: 900}
stages:
  compose:  {model: local-14b, max_tokens: 2000}
  critique: {model: local-7b, max_tokens: 800}
"""


@pytest.fixture
def config_dir(tmp_path):
    (tmp_path / "llm.yaml").write_text(YAML, encoding="utf-8")
    return tmp_path


def settings_for(config_dir, **kw):
    return Settings(_env_file=None, config_dir=config_dir, **kw)


def test_build_llm_binds_stage_settings(config_dir):
    llm = build_llm(settings_for(config_dir), stage="critique")
    assert llm.model == "local-7b"
    assert llm.max_tokens == 800
    assert llm.max_tokens_cap == 1500
    assert llm.json_mode == "prompt"
    assert llm.retry.attempts == 5
    assert isinstance(llm._client.timeout, httpx.Timeout)


def test_build_llm_refuses_remote_base_url_for_local_provider(config_dir):
    (config_dir / "llm.yaml").write_text(
        YAML.replace("http://127.0.0.1:8080/v1", "http://gpu.example.com/v1"), encoding="utf-8"
    )
    with pytest.raises(InsecureLLMEndpoint):
        build_llm(settings_for(config_dir))


def test_api_key_is_read_from_settings_not_yaml(config_dir):
    llm = build_llm(settings_for(config_dir))
    assert "Authorization" not in llm._headers  # 기본 api_key 는 자리표시자 "none"


def test_prompt_library_prefers_config_override(config_dir):
    prompts_dir = config_dir / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "system.md").write_text("현장 프롬프트", encoding="utf-8")
    assert build_prompt_library(settings_for(config_dir)).system() == "현장 프롬프트"


def test_prompt_library_falls_back_to_package(config_dir):
    assert "<doc" in build_prompt_library(settings_for(config_dir)).system()


# ── sources ───────────────────────────────────────────────
def test_openalex_source_reads_allowlist_and_policy(tmp_path):
    from rra.composition import build_openalex_source

    (tmp_path / "security.yaml").write_text(
        "allowed_domains: [api.openalex.org]\ninput_limits: {query_max_chars: 42}\n",
        encoding="utf-8",
    )
    (tmp_path / "sources.yaml").write_text(
        "openalex: {rate_limit: 5, per_page: 50, default_query: tram, lookback_days: 3,"
        " max_response_mb: 1, max_redirects: 2}\n",
        encoding="utf-8",
    )
    src = build_openalex_source(settings_for(tmp_path))
    assert src.client.allowed == {"api.openalex.org"}
    assert src.client.min_interval == pytest.approx(0.2)
    assert src.client.max_response_bytes == 1024 * 1024
    assert src.client.max_redirects == 2
    assert (src.per_page, src.default_query, src.lookback_days) == (50, "tram", 3)
    assert src.query_max_chars == 42
    assert src.mailto is None
    assert src.queries == [] and src.per_query_limit == 200 and src.require_abstract is True


def test_openalex_queries_and_mailto_from_env_or_yaml(tmp_path):
    from rra.composition import build_openalex_source

    (tmp_path / "security.yaml").write_text(
        "allowed_domains: [api.openalex.org]\n", encoding="utf-8"
    )
    (tmp_path / "sources.yaml").write_text(
        "openalex:\n  mailto: yaml@example.org\n  backfill_years: 5\n  per_query_limit: 50\n"
        "  require_abstract: false\n  queries:\n    - {field: 궤도, query: track geometry}\n"
        "    - {query: ''}\n",
        encoding="utf-8",
    )
    src = build_openalex_source(settings_for(tmp_path))
    assert src.mailto == "yaml@example.org" and src.backfill_years == 5
    assert src.per_query_limit == 50 and src.require_abstract is False
    assert src.queries == [{"field": "궤도", "query": "track geometry"}]  # 빈 질의는 버린다
    env = build_openalex_source(settings_for(tmp_path, openalex_mailto="env@example.org"))
    assert env.mailto == "env@example.org"  # 환경변수가 yaml 을 이긴다


def test_missing_security_yaml_means_nothing_is_allowed(tmp_path):
    from rra.composition import build_openalex_source

    assert build_openalex_source(settings_for(tmp_path)).client.allowed == set()


def test_unknown_source_is_rejected(tmp_path):
    from rra.composition import build_sources

    with pytest.raises(KeyError):
        build_sources(["dart"], settings_for(tmp_path))


def test_project_config_allows_openalex():
    from rra.composition import build_openalex_source

    src = build_openalex_source(Settings(_env_file=None))
    assert "api.openalex.org" in src.client.allowed
    assert src.base_url == "https://api.openalex.org"


# ── alio ──────────────────────────────────────────────────
ALIO_SOURCES = """
alio:
  institutions:
    - {{code: C0268, name: 한국철도공사, tag: korail}}
  inbox_dir: {inbox}
  catalog_dir: {catalog}
  summary:
    inbox_dir: {summary}
    max_file_kb: 64
    default_org: korail
    labels: {{title: [과제명칭]}}
  catalog:
    fetch_url: https://www.data.go.kr/f.csv
    max_response_mb: 1
    columns: {{title: [보고서제목]}}
"""


@pytest.fixture
def alio_config(tmp_path):
    (tmp_path / "security.yaml").write_text(
        "allowed_domains: [www.data.go.kr]\n"
        "file_limits: {parse_timeout_sec: 7, parse_mem_mb: 512, max_file_mb: 3,"
        " max_output_mb: 4, max_zip_entries: 9}\n",
        encoding="utf-8",
    )
    (tmp_path / "sources.yaml").write_text(
        ALIO_SOURCES.format(
            inbox=tmp_path / "inbox", catalog=tmp_path / "cat", summary=tmp_path / "summary"
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_sandbox_limits_from_security_yaml(alio_config):
    from rra.composition import sandbox_limits

    lim = sandbox_limits(settings_for(alio_config))
    assert (lim.timeout_sec, lim.mem_mb, lim.max_input_mb) == (7, 512, 3)
    assert (lim.max_output_mb, lim.max_zip_entries, lim.test_mode) == (4, 9, False)


def test_alio_source_is_wired_with_inbox_catalog_and_limits(alio_config):
    from rra.composition import build_sources

    [src] = build_sources(["alio"], settings_for(alio_config))
    assert src.source == "alio" and src.inbox == alio_config / "inbox"
    assert src.limits.mem_mb == 512
    assert src.catalog.catalog_dir == alio_config / "cat"
    assert src.catalog.columns["title"] == ["보고서제목"]
    assert src.catalog.institutions[0]["tag"] == "korail"


def test_alio_summary_source_is_wired(alio_config):
    from rra.composition import build_sources

    [src] = build_sources(["alio_summary"], settings_for(alio_config))
    assert src.source == "alio_summary" and src.inbox == alio_config / "summary"
    assert src.max_bytes == 64 * 1024 and src.limits.mem_mb == 512
    assert src.labels["title"] == ["과제명칭"]
    assert src.labels["purpose"] == ["연구목적"]  # 나머지는 기본값
    assert src.institutions[0]["tag"] == "korail"
    assert src.catalog.catalog_dir == alio_config / "cat"
    assert src.default_org == "korail"


def test_own_unit_from_sources_yaml_reaches_precheck_and_ingest(tmp_path):
    from rra.composition import build_ingest, build_precheck, own_unit
    from tests.fakes import InMemoryRepository

    (tmp_path / "sources.yaml").write_text(
        "own_unit:\n  org: korail\n  departments: [경영연구처, ' 기술연구처 ', '']\n",
        encoding="utf-8",
    )
    settings = settings_for(tmp_path)
    own = own_unit(settings)
    assert own.org == "korail" and own.departments == {"경영연구처", "기술연구처"}
    repo = InMemoryRepository()
    assert build_precheck(settings, repo=repo).own == own
    ingest = build_ingest(settings, sources=[], repo=repo)
    assert ingest.own == own
    assert ingest.limit == 5000  # 기본 상한 — 200 이면 사내 과제 기록이 잘린다 (ADR 0073)
    assert build_ingest(settings, sources=[], repo=repo, limit=7).limit == 7


async def test_alio_catalog_fetcher_goes_through_guarded_client(alio_config):
    from rra.composition import build_alio_catalog_fetcher

    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, content=b"a,b\n", headers={"content-type": "text/csv"})

    fetcher = build_alio_catalog_fetcher(
        settings_for(alio_config),
        transport=httpx.MockTransport(handler),
        resolver=lambda host: False,  # DNS 없이
    )
    assert fetcher.client.allowed == {"www.data.go.kr"} and fetcher.max_bytes == 1024 * 1024
    path = await fetcher.fetch()
    assert seen == ["https://www.data.go.kr/f.csv"]
    assert path.parent == alio_config / "cat" and path.read_bytes() == b"a,b\n"


def test_alio_catalog_fetcher_requires_url(tmp_path):
    from rra.composition import build_alio_catalog_fetcher

    with pytest.raises(ValueError, match="fetch_url"):
        build_alio_catalog_fetcher(settings_for(tmp_path))


# ── generate · RunManager ─────────────────────────────────


def test_generate_is_wired_with_the_relevance_floor():
    from rra.composition import build_generate, relevance_floor
    from rra.domain.rules.relevance import RelevanceFloor

    settings = project_settings()
    gen = build_generate(settings, repo=object(), llm=object())
    assert gen.relevance == relevance_floor(settings) == RelevanceFloor()


def test_strategy_catalog_uses_draft_until_promoted():
    """strategy.yaml source: draft — 공사 홈페이지에서 뽑은 초안(15 전략과제)이 선택지가 되고
    초안 표시가 붙는다. 확정 파일(korail_strategy.yaml)은 아직 비어 있다."""
    from rra.composition import build_generate, strategy_catalog
    from rra.config_loader import STRATEGY_FILE, read_config

    settings = Settings(_env_file=None)
    catalog = strategy_catalog(settings)
    assert catalog.status == "draft" and catalog.label == "전략체계 초안(확인 전)"
    assert len(catalog.options()) == 15 and len(catalog.directions) == 5
    assert read_config(STRATEGY_FILE, settings).get("directions") in (None, [])
    gen = build_generate(settings, repo=object(), llm=object())
    assert gen.check_overlap and gen.section_keys == gen.rules.order
    assert gen.choice_options()["strategy_alignment"] == catalog.options()
    assert list(gen.choice_options()["task_type"]) == ["basic", "applied", "development"]


def test_every_section_has_a_prompt():
    from rra.composition import build_prompt_library, lint_rules

    settings = Settings(_env_file=None)
    prompts = build_prompt_library(settings)
    for key in lint_rules(settings).order:
        assert prompts.section(key).strip(), key


def test_run_manager_wiring_does_not_load_the_model(tmp_path, monkeypatch):
    """상태 조회(`rra runs list`)만으로는 임베딩 모델을 올리지 않는다.

    __getattr__ 프록시 없이 어댑터가 첫 호출까지 로드를 미룬다.
    """
    import sys
    import types

    import rra.composition as comp
    from rra.application.ports import DocumentRepository, EmbeddingPort, LLMPort

    def boom(*a, **k):
        raise AssertionError("상태 조회만 하는데 모델을 띄웠다")

    monkeypatch.setitem(
        sys.modules, "sentence_transformers", types.SimpleNamespace(SentenceTransformer=boom)
    )
    settings = Settings(_env_file=None, runs_dir=tmp_path / "runs", db_path=tmp_path / "db.sqlite")
    mgr = comp.build_run_manager(settings)
    assert mgr.list_runs(comp.LOCAL_USER) == []
    # 포트 타입이 그대로 보인다 (__getattr__ 프록시 없음)
    assert isinstance(mgr.generate.repo, DocumentRepository)
    assert isinstance(mgr.generate.llm, LLMPort)
    assert isinstance(mgr.generate.repo.embedding, EmbeddingPort)
    assert not mgr.generate.repo.embedding.loaded
    assert mgr.max_queued == 30  # config/security.yaml max_queued_runs (ADR 0070)
    # manifest 에는 선언된 실제 모델명, 요청은 default_model
    assert mgr.model == "mlx-community/Qwen2.5-7B-Instruct-4bit"
    assert comp.llm_config(settings, "compose")["model"] == "default_model"
    assert mgr.store.root == tmp_path / "runs"
    assert mgr.slot.path == tmp_path / "runs" / ".generate.lock"
    assert mgr.generate.section_keys[0] == "title"


# ── Step 7: 키 관리·ScienceON·NTIS 조립 ─────────────────
SCIENCEON_KEYS = {
    "scienceon_client_id": "CID-1",
    "scienceon_key": "0123456789abcdef0123456789abcdef",
    "scienceon_mac": "AA-BB-CC-DD-EE-FF",
}


def project_settings(**kw):
    return Settings(_env_file=None, **kw)


def test_missing_credentials_name_variables_not_values():
    from rra.composition import MissingCredential, build_sources

    with pytest.raises(MissingCredential) as info:
        build_sources(["ntis"], project_settings())
    assert "RRA_NTIS_KEY" in str(info.value)
    with pytest.raises(MissingCredential) as info:
        build_sources(
            ["scienceon"], project_settings(scienceon_key=SCIENCEON_KEYS["scienceon_key"])
        )
    msg = str(info.value)
    assert "RRA_SCIENCEON_CLIENT_ID" in msg and "RRA_SCIENCEON_MAC" in msg
    assert "RRA_SCIENCEON_KEY" not in msg and "0123456789abcdef" not in msg


def test_scienceon_wiring_uses_rate_limit_policy():
    from rra.composition import build_scienceon_source

    src = build_scienceon_source(project_settings(**SCIENCEON_KEYS))
    assert src.client.min_interval == pytest.approx(1.0)  # 초당 1회
    assert src.client.max_requests == 48 and src.max_consecutive_429 == 2  # 토큰 1 + 13×3 + 여유
    assert src.client.max_backoff_sec == 30
    assert "apigateway.kisti.re.kr" in src.client.allowed
    assert src.targets == ["ARTI", "REPORT", "PATENT"]
    assert src.row_count == 100 and src.per_query_limit == 80 and len(src.queries) == 13
    assert "CID-1" not in repr(src) and "CID-1" not in repr(src.tokens)


def test_ntis_wiring_and_shared_institutions():
    from rra.composition import build_ntis_source, institutions

    settings = project_settings(ntis_key="NTIS-K")
    src = build_ntis_source(settings)
    assert src.url.startswith("https://www.ntis.go.kr/")
    assert src.client.max_requests == 60
    tags = {i["tag"]: i for i in institutions(settings)}
    assert "한국철도시설공단" in tags["kr"]["aliases"]
    assert src.institutions == institutions(settings)
    assert "NTIS-K" not in repr(src)


def test_alio_still_reads_institutions_after_move(tmp_path):
    from rra.composition import build_alio_catalog, institutions

    settings = project_settings()
    assert [i["tag"] for i in institutions(settings)] == ["korail", "krri", "kr"]
    assert build_alio_catalog(settings).institutions == institutions(settings)
    # 예전 위치(alio.institutions)만 있는 설정도 읽는다
    (tmp_path / "sources.yaml").write_text(
        "alio:\n  institutions:\n    - {code: C0268, name: 한국철도공사, tag: korail}\n",
        encoding="utf-8",
    )
    assert institutions(settings_for(tmp_path))[0]["tag"] == "korail"


async def test_sources_check_wiring_reports_without_values():
    from rra.composition import build_sources_check

    def handler(request):
        if request.url.path == "/tokenrequest.do":
            return httpx.Response(200, json={"access_token": "A", "refresh_token": "R"})
        return httpx.Response(
            200,
            content=b"<MetaData><resultSummary><TotalCount>7</TotalCount></resultSummary></MetaData>",
            headers={"content-type": "text/xml"},
        )

    settings = project_settings(**SCIENCEON_KEYS)
    check = build_sources_check(
        settings,
        ["scienceon", "ntis"],
        transport=httpx.MockTransport(handler),
        resolver=lambda h: False,
    )
    sci_t, ntis_t = check.targets
    assert sci_t.ready and not ntis_t.ready and ntis_t.connect is None  # 키 없으면 연결 공장 없음
    rows = await check()
    sci, ntis = rows
    assert sci["roundtrip"] == "ok" and sci["result"] == {
        "auth": "ok",
        "totals": {"ARTI": 7, "REPORT": 7, "PATENT": 7},
    }
    assert ntis["roundtrip"] == "skipped" and ntis["credentials"] == {"RRA_NTIS_KEY": False}
    import json as _json

    dumped = _json.dumps(rows, ensure_ascii=False)
    assert "CID-1" not in dumped and "0123456789abcdef" not in dumped and "AA-BB-CC" not in dumped


def test_sources_check_rejects_unknown_source():
    from rra.composition import build_sources_check

    with pytest.raises(KeyError, match="openalex"):
        build_sources_check(project_settings(), ["openalex"])


def test_served_model_check_is_wired_from_llm_yaml(config_dir):
    from rra.composition import build_served_model_check
    from tests.fakes import ListingLLM

    (config_dir / "llm.yaml").write_text(YAML + "served_model: a/b\n", encoding="utf-8")
    settings = settings_for(config_dir)
    check = build_served_model_check(settings, ListingLLM(["a/b"]))
    import asyncio

    assert asyncio.run(check) is None
    warned = asyncio.run(build_served_model_check(settings, ListingLLM(["x/y"])))
    assert "목록에 없습니다" in warned


# ── [4] Gemini 연결 (2026-10-26) ─────────────────────────────────
GEMINI_YAML = """
provider: mlx
providers:
  mlx:    {base_url: http://127.0.0.1:8080/v1, model: default_model, json_mode: prompt}
  gemini:
    base_url: https://generativelanguage.googleapis.com/v1beta/openai/
    model: gemini-4-argon
    image_model: image-model-x
    json_mode: auto
    reasoning_effort: low
stages:
  compose: {max_tokens: 2000}
  review:  {provider: gemini, max_tokens: 6000}
"""
SECURITY_YAML = "allowed_domains: [generativelanguage.googleapis.com]\n"


@pytest.fixture
def gemini_dir(tmp_path):
    (tmp_path / "llm.yaml").write_text(GEMINI_YAML, encoding="utf-8")
    (tmp_path / "security.yaml").write_text(SECURITY_YAML, encoding="utf-8")
    return tmp_path


def test_review_stage_without_gemini_key_is_unavailable_and_names_the_variable(gemini_dir):
    from rra.composition import LLMUnavailable, llm_available

    s = settings_for(gemini_dir)
    assert llm_available(s, stage="compose") and not llm_available(s, stage="review")
    with pytest.raises(LLMUnavailable, match="RRA_GEMINI_API_KEY") as exc:
        build_llm(s, stage="review")
    assert "gemini" in str(exc.value)


def test_review_stage_with_key_binds_gemini_and_bearer(gemini_dir):
    from rra.composition import llm_available

    s = settings_for(gemini_dir, gemini_api_key="gk-test-not-real")
    assert llm_available(s, stage="review")
    llm = build_llm(s, stage="review")
    assert llm.provider == "gemini" and llm.model == "gemini-4-argon"
    assert llm.base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert llm.reasoning_effort == "low" and llm.json_mode == "auto"
    assert llm._headers["Authorization"] == "Bearer gk-test-not-real"
    assert "gk-test-not-real" not in repr(llm)
    forced = build_llm(s, stage="compose", provider="gemini")  # llm-check --provider gemini
    assert forced.provider == "gemini"


def test_gemini_llm_records_argon_status_in_the_data_dir_and_mlx_does_not(gemini_dir, tmp_path):
    """ADR 0055 — gemini 어댑터만 상태 기록기를 받고, /healthz 값은 그 파일의 열거값·시각만."""
    from rra.adapters.llm.status_file import FileLLMStatus
    from rra.composition import build_llm_health, build_llm_status

    s = settings_for(gemini_dir, gemini_api_key="gk-test-not-real", data_dir=tmp_path / "d")
    status = build_llm_status(s)
    assert isinstance(status, FileLLMStatus)
    assert status.path == tmp_path / "d" / "cache" / "llm_status.json"
    assert build_llm_status(s) is status  # 프로세스 안에서 하나
    llm = build_llm(s, stage="review")
    assert llm.status is status and llm.stage == "review"
    assert build_llm(s, stage="compose").status is None  # 로컬 mlx 는 기록하지 않는다
    health = build_llm_health(s)
    assert health() == {"gemini": "unknown", "since": None}
    status.record("gemini", "key_invalid")
    view = health()
    assert view["gemini"] == "key_invalid" and set(view) == {"gemini", "since"}


def test_healthz_llm_carries_the_model_names_from_the_table(tmp_path):
    """ADR 0084 — 화면이 보일 외부 모델 이름은 설정의 이름표(label)에서 온다. 저장소 설정에는
    이름표가 있고, 이름표가 없는 설정이면 models 칸 자체가 없다."""
    from rra.composition import build_llm_health
    from rra.settings import Settings

    shipped = Settings(_env_file=None, data_dir=tmp_path / "d")
    view = build_llm_health(shipped)()
    assert set(view) == {"gemini", "since", "models"}
    assert set(view["models"]) == {"main", "fast", "light"} and all(view["models"].values())


def test_image_generator_is_off_when_the_config_names_no_image_model(gemini_dir, tmp_path, caplog):
    """그림 모델 이름은 설정에만 둔다 — 비어 있으면 생성기 없이(기본 그림만) 경고 한 줄."""
    import yaml

    from rra.composition import build_image_generator

    cfg = yaml.safe_load((gemini_dir / "llm.yaml").read_text(encoding="utf-8"))
    cfg["providers"]["gemini"].pop("image_model", None)
    (gemini_dir / "llm.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    s = settings_for(gemini_dir, gemini_api_key="gk-test-not-real", data_dir=tmp_path / "d")
    with caplog.at_level("WARNING"):
        assert build_image_generator(s) is None
    assert any("figures.image_model_missing" in r.getMessage() for r in caplog.records)


def test_image_generator_and_recommend_stage_share_the_argon_status_file(gemini_dir, tmp_path):
    """ADR 0055 덧붙임 — 그림 생성기도 같은 상태 기록기(stage=figure_image)를 받고, 추천 단계 LLM 은
    openai_compat(+ 일일 예산) 이라 실패 줄·상태 기록을 어댑터가 이미 한다(유스케이스는 다시 하지
    않는다)."""
    from rra.composition import build_image_generator, build_llm_status

    (gemini_dir / "llm.yaml").write_text(
        GEMINI_YAML + "  recommend: {provider: gemini}\n", encoding="utf-8"
    )
    s = settings_for(gemini_dir, gemini_api_key="gk-test-not-real", data_dir=tmp_path / "d")
    status = build_llm_status(s)
    images = build_image_generator(s)
    assert images.status is status and images.stage == "figure_image"
    recommend = build_llm(s, stage="recommend")
    assert recommend.provider == "gemini" and recommend.status is status
    assert recommend.stage == "recommend"


def test_gemini_host_outside_allowed_domains_refuses_startup(gemini_dir):
    (gemini_dir / "security.yaml").write_text(
        "allowed_domains: [api.openalex.org]\n", encoding="utf-8"
    )
    with pytest.raises(InsecureLLMEndpoint, match="allowed_domains"):
        build_llm(settings_for(gemini_dir, gemini_api_key="gk-test-not-real"), stage="review")


def test_own_sources_are_wired_from_sources_yaml(tmp_path):
    from rra.composition import build_sources

    (tmp_path / "sources.yaml").write_text(
        "own:\n  projects_inbox: inbox/own\n  docs_inbox: inbox/docs\n  default_org: korail\n"
        "alio:\n  summary:\n    labels: {title: [과제명칭]}\n"
        "institutions:\n  - {code: C0268, name: 한국철도공사, tag: korail}\n",
        encoding="utf-8",
    )
    projects, docs = build_sources(
        ["own_projects", "own_docs"], settings_for(tmp_path, data_dir=tmp_path / "data")
    )
    # 상대 경로는 데이터 폴더(RRA_DATA_DIR) 아래 절대 경로로 — worktree 의 cwd 에 데이터를 두지
    # 않는다
    assert (
        projects.source == "own_projects" and projects.inbox == tmp_path / "data" / "inbox" / "own"
    )
    assert docs.source == "own_docs" and docs.inbox == tmp_path / "data" / "inbox" / "docs"
    assert docs.labels["title"] == ["과제명칭"] and docs.labels["purpose"] == ["연구목적"]
    assert docs.institutions[0]["tag"] == "korail" and docs.default_org == "korail"
    assert projects.limits.max_input_mb == docs.limits.max_input_mb


def test_differentiator_uses_gemini_with_key_and_falls_back_to_local_without(gemini_dir):
    from pydantic import SecretStr

    from rra.composition import build_differentiator

    (gemini_dir / "llm.yaml").write_text(
        (gemini_dir / "llm.yaml").read_text(encoding="utf-8")
        + "  differentiate: {provider: gemini, max_tokens: 2000}\n",
        encoding="utf-8",
    )
    without = build_differentiator(settings_for(gemini_dir), repo=object(), llm=object())
    assert without.fallback_local is True and without.provider == "mlx"
    with_key = build_differentiator(
        settings_for(gemini_dir, gemini_api_key=SecretStr("k")), repo=object(), llm=object()
    )
    assert with_key.fallback_local is False and with_key.provider == "gemini"
    assert with_key.include_internal is True


def test_differentiator_without_stage_in_llm_yaml_falls_back_to_compose(config_dir):
    from rra.composition import build_differentiator

    d = build_differentiator(settings_for(config_dir), repo=object(), llm=object())
    assert d.fallback_local is True


def test_kipris_wiring_requires_key_and_reads_sources_yaml():
    from pydantic import SecretStr

    from rra.composition import MissingCredential, build_sources, credential_status

    assert credential_status(project_settings(), "kipris") == {"RRA_KIPRIS_KEY": False}
    with pytest.raises(MissingCredential, match="RRA_KIPRIS_KEY"):
        build_sources(["kipris"], project_settings())
    [src] = build_sources(["kipris"], project_settings(kipris_key=SecretStr("k")))
    assert src.source == "kipris" and src.url.startswith("https://plus.kipris.or.kr/openapi/rest/")
    assert src.record_tag == "PatentUtilityInfo" and src.key_param == "accessKey"
    assert "plus.kipris.or.kr" in src.client.allowed and src.docs_count == 50


async def test_sources_check_covers_kipris():
    from rra.composition import build_sources_check

    rows = await build_sources_check(project_settings())()
    by = {r["source"]: r for r in rows}
    assert set(by) == {"scienceon", "ntis", "kipris", "g2b"}
    assert by["kipris"]["host_allowed"] and by["kipris"]["roundtrip"] == "skipped"
    assert by["kipris"]["credentials"] == {"RRA_KIPRIS_KEY": False}


def test_available_sources_skip_missing_keys_but_reject_unknown_names():
    from rra.composition import build_available_sources

    sources, skipped = build_available_sources(["openalex", "ntis", "kipris"], project_settings())
    assert [s.source for s in sources] == ["openalex"]
    assert [name for name, _ in skipped] == ["ntis", "kipris"]
    assert all("RRA_" in reason and "=" not in reason for _, reason in skipped)  # 변수 이름만
    with pytest.raises(KeyError):
        build_available_sources(["nope"], project_settings())


# ── [Q] 품질 단계 조립 ─────────────────────────────────────
def test_build_reranker_returns_none_when_model_folder_is_missing_and_caches_instances(tmp_path):
    from rra import composition

    missing = tmp_path / "no-such-model"
    (tmp_path / "llm.yaml").write_text(
        YAML + f"reranker: {{model: {missing}, max_length: 256, device: cpu}}\n", encoding="utf-8"
    )
    assert composition.build_reranker(settings_for(tmp_path)) is None
    present = tmp_path / "present-model"
    present.mkdir()
    (tmp_path / "llm.yaml").write_text(
        YAML + f"reranker: {{model: {present}, max_length: 256, device: cpu}}\n", encoding="utf-8"
    )
    first = composition.build_reranker(settings_for(tmp_path))
    assert first is not None and not first.loaded and first.max_length == 256
    assert composition.build_reranker(settings_for(tmp_path)) is first  # 한 프로세스에 한 번


def test_build_clarifier_and_outliner_take_an_injected_llm():
    from rra.application.usecases.clarify_input import ClarifyInput
    from rra.application.usecases.outline import OutlineSections
    from rra.composition import build_clarifier, build_outliner
    from tests.fakes import FakeLLM

    settings = Settings(_env_file=None, config_dir=ROOT_CONFIG)
    assert isinstance(build_clarifier(settings, llm=FakeLLM()), ClarifyInput)
    outliner = build_outliner(settings, llm=FakeLLM())
    assert isinstance(outliner, OutlineSections) and "method" in outliner.section_keys


# ── 표 사실(P2-8)·용어 후보(P2-9) 조립 ───────────────────────
def test_build_table_source_by_name_and_unknown_is_key_error(tmp_path):
    from rra.adapters.tables import DocumentTables, SnapshotTables, VisionTables
    from rra.adapters.vision.store import MemoryVisionStore
    from rra.composition import build_table_source
    from tests.fakes import InMemoryRepository

    settings = settings_for(ROOT_CONFIG, db_path=tmp_path / "x.sqlite")
    repo = InMemoryRepository()
    snap = build_table_source(settings, source="korail_web", snapshot="2026-10-27")
    assert isinstance(snap, SnapshotTables) and snap.snapshot_day == "2026-10-27"
    assert isinstance(build_table_source(settings, source="molit", repo=repo), DocumentTables)
    vision = build_table_source(settings, source="vision", repo=repo, store=MemoryVisionStore())
    assert isinstance(vision, VisionTables)
    with pytest.raises(KeyError):
        build_table_source(settings, source="alio", repo=repo)


def test_build_extract_facts_and_term_candidates_with_given_repo(tmp_path):
    from rra.application.usecases.extract_facts import ExtractTableFacts
    from rra.application.usecases.term_candidates import ExtractTermCandidates
    from rra.composition import build_extract_facts, build_term_candidates
    from tests.fakes import InMemoryRepository

    settings = settings_for(ROOT_CONFIG, db_path=tmp_path / "x.sqlite")
    repo = InMemoryRepository()
    usecase = build_extract_facts(settings, source="molit", repo=repo)
    assert isinstance(usecase, ExtractTableFacts) and usecase.source.name == "molit"
    terms, write = build_term_candidates(settings, repo=repo)
    assert isinstance(terms, ExtractTermCandidates) and callable(write)
    assert "안전" in terms.rule.generic_terms  # config/overlap.yaml generic_terms 반영


# ── 자료원 IP 확인 (레인 I) ───────────────────────────────
def test_shipped_sources_yaml_holds_no_registered_ips():
    """공개 저장소의 sources.yaml 에는 서버 IP 를 적지 않는다(ADR 0067) — 값은 .env 에서만."""
    from rra.config_loader import source_ip_policy

    blank = source_ip_policy(project_settings(), "ntis", label="NTIS")
    assert blank.restricted and blank.registered_ips == ()
    import re

    text = (ROOT_CONFIG / "sources.yaml").read_text(encoding="utf-8")
    assert "registered_ips: []" in text.split("\nntis:\n", 1)[1]
    assert not re.search(r"registered_ips:.*\d+\.\d+\.\d+\.\d+", text)


def test_ntis_ip_policy_reads_registered_ips_from_env_and_is_wired_into_check():
    from rra.composition import build_sources_check
    from rra.config_loader import source_ip_policy

    settings = project_settings(ntis_registered_ips="198.51.100.10, 198.51.100.11")
    ntis = source_ip_policy(settings, "ntis", label="NTIS")
    assert ntis.restricted and ntis.registered_ips == ("198.51.100.10", "198.51.100.11")
    assert ntis.source_label == "NTIS"
    assert not source_ip_policy(settings, "scienceon").restricted
    assert not source_ip_policy(settings, "kipris").restricted
    assert not source_ip_policy(settings, "g2b").restricted
    check = build_sources_check(settings, ["ntis", "ntis_reports", "scienceon", "ntis_insights"])
    policies = {t.name: t.ip_policy for t in check.targets}
    assert policies["ntis_insights"].restricted
    insights_target = [t for t in check.targets if t.name == "ntis_insights"][0]
    assert insights_target.credentials == {"RRA_NTIS_KEY": False} and not insights_target.ready
    assert policies["ntis"].restricted and policies["ntis_reports"].registered_ips == (
        "198.51.100.10",
        "198.51.100.11",
    )
    assert policies["ntis"].source_label == "NTIS 국가R&D 과제"
    assert policies["scienceon"].restricted is False
    assert check.public_ip is not None and check.availability is not None


def test_public_ip_probe_requires_allowlisted_host(tmp_path, config_dir):
    from rra.composition import build_public_ip_probe

    assert build_public_ip_probe(project_settings()).url == "https://api.ipify.org"
    (config_dir / "sources.yaml").write_text(
        "public_ip: {lookup_url: https://evil.example/ip}\n", encoding="utf-8"
    )
    assert build_public_ip_probe(settings_for(config_dir)) is None
    (config_dir / "sources.yaml").write_text("public_ip: {lookup_url: ''}\n", encoding="utf-8")
    assert build_public_ip_probe(settings_for(config_dir)) is None


async def test_sources_check_ip_lookup_uses_the_same_transport_and_reports_notice():
    from rra.composition import build_sources_check

    def handler(request):
        if request.url.host == "api.ipify.org":
            return httpx.Response(
                200, content=b"203.0.113.9", headers={"content-type": "text/plain"}
            )
        return httpx.Response(
            200,
            content=b"<error>\xec\xa0\x91\xea\xb7\xbc \xed\x97\x88\xec\x9a\xa9 IP\xea\xb0\x80 "
            b"\xec\x95\x84\xeb\x8b\x99\xeb\x8b\x88\xeb\x8b\xa4.</error>",
            headers={"content-type": "text/plain;charset=UTF-8"},
        )

    class Store:
        data = {}

        def record(self, source, notice):
            self.data[source] = notice

        def notice(self, source):
            return self.data.get(source)

        def notices(self):
            return dict(self.data)

    check = build_sources_check(
        project_settings(ntis_key="NTIS-SECRET"),
        ["ntis"],
        transport=httpx.MockTransport(handler),
        resolver=lambda h: False,
    )
    check.availability = Store()
    (row,) = await check()
    assert row["roundtrip"] == "NtisIpBlocked" and row["current_ip"] == "203.0.113.9"
    assert row["ip_notice"] == (
        "현재 IP 203.0.113.9 가 NTIS 국가R&D 과제 등록 IP 에 없습니다. 활용신청에 추가하세요"
    )
    assert "NTIS-SECRET" not in str(row)
    assert check.availability.data == {"ntis": row["ip_notice"]}


def test_source_availability_path_follows_data_dir():
    from rra.composition import build_source_availability
    from rra.config_loader import data_location

    settings = project_settings()
    store = build_source_availability(settings)
    assert store.path == data_location(settings, "source_availability")
    assert store.path.name == "source_availability.json"


def test_shipped_auth_config_guest_password_floor_and_longer_guest_lock():
    """배포 설정(ADR 0068): 공용 계정 비밀번호 최소 길이는 설정값, 대신 공용 계정 잠금이 사번보다
    길고 반복되면 늘어난다. 사번 계정 잠금·IP 창은 그대로."""
    from rra.composition import build_login
    from rra.config_loader import auth_config

    settings = project_settings()
    assert auth_config(settings)["min_password_length"] == 4
    policy = build_login(settings, store=object()).guard.policy
    assert policy.account_failures == 5 and policy.account_lock_sec == 600
    assert policy.ip_failures == 20 and policy.ip_window_sec == 600
    assert policy.guest_lock_sec == 1800 and policy.guest_lock_max_sec == 14400
    assert policy.lock_seconds("guest:x") > policy.lock_seconds("staff:x")
    assert policy.lock_seconds("guest:x", 1) == 2 * policy.lock_seconds("guest:x")
    assert policy.guest_ip_failures == 10 and policy.guest_ip_lock_seconds() == 3600
    assert policy.guest_ip_lock_seconds(1) == 7200 and policy.guest_ip_lock_seconds(9) == 86400


def test_shipped_guest_ai_counter_counts_without_a_cap_and_is_off_in_fake_mode(tmp_path):
    """배포 설정(ADR 0070, 2026-12-14 소유자 결정): 공용 계정의 하루 AI 호출·생성 건수 상한이 없다
    (둘 다 0). 카운터는 막지 않고 세기만 하며 데이터 폴더 cache/ 아래. 가짜 모드(e2e)에는 카운터가
    없다. 미들웨어는 인증보다 안쪽(목록의 첫 항목)이다."""
    from rra.adapters.security import GuestAiCapMiddleware, TokenAuthMiddleware
    from rra.composition import api_middlewares, build_guest_ai_budget, build_usage_reader
    from rra.config_loader import auth_config

    settings = project_settings(data_dir=tmp_path)
    limits = auth_config(settings)["limits"]
    assert limits["guest_ai_calls_per_day"] == 0 and limits["guest_runs_per_day"] == 0
    assert limits["staff_runs_per_day"] == 20
    budget = build_guest_ai_budget(settings)
    assert budget is not None and budget.count_only
    for _ in range(3):
        assert budget.try_spend()
    assert budget.used() == 3 and not budget.exhausted()
    assert budget.path == tmp_path / "cache" / "guest_ai_calls.json"
    # /healthz usage: 하루 카운터 파일의 오늘 값(숫자만). 파일이 없으면 0
    usage = build_usage_reader(settings)
    assert usage() == {
        "guest_ai_calls": 3,
        "gemini_calls": 0,
        "figure_images": 0,
        "kipris_calls": 0,
    }
    assert build_usage_reader(project_settings(data_dir=tmp_path, fake_llm=True)) is None
    assert build_guest_ai_budget(settings) is budget  # 미들웨어와 /healthz 가 같은 카운터
    assert build_guest_ai_budget(project_settings(data_dir=tmp_path, fake_llm=True)) is None
    stack = [cls for cls, _ in api_middlewares(settings, "t" * 32, guest_ai_budget=budget)]
    assert stack[0] is GuestAiCapMiddleware and stack[1] is TokenAuthMiddleware


def test_shipped_policy_suggest_config_and_scorer_wiring(tmp_path, monkeypatch):
    """배포 설정(2026-12-11 실측): 관련도 기준·일반어·후보 수. 가짜 모드는 재순위 모델을 올리지 않고
    가짜 점수를 쓴다(첫 문구가 '확실한 추천' 기준을 넘는다)."""
    from rra.adapters.fake import ScriptedTextScorer
    from rra.composition import build_policy_suggest
    from rra.config_loader import policy_suggest_config

    settings = project_settings(data_dir=tmp_path)
    cfg = policy_suggest_config(settings)
    assert cfg["relevance"] == {
        "show_min": 0.08,
        "confident_min": 0.30,
        "strong_min_chars": 20,
        "fragment_min_chars": 30,
        "weak_min_keywords": 2,
        "max_weak": 3,
        "guarantee_min": 0.015,
    }
    assert cfg["min_per_direction"] == {"government": 2, "company": 1, "audit": 1}
    assert {"있어", "수도권"} <= set(cfg["generic_terms"]) and cfg["search_pool"] == 60
    fake = build_policy_suggest(project_settings(data_dir=tmp_path, fake_llm=True), repo=object())
    assert isinstance(fake.scorer, ScriptedTextScorer)
    assert fake.relevance.confident_min == 0.30 and fake.search_multiplier == 12
    assert fake.min_per_direction == {"government": 2, "company": 1, "audit": 1}
    assert "수도권" in fake.keywords.generic_terms
    monkeypatch.setattr("rra.composition.build_reranker", lambda s=None: None)
    plain = build_policy_suggest(settings, repo=object())
    assert plain.scorer is None  # 모델이 없으면 등급 없이 종전 순위


def test_db_backup_takes_the_form_original_along(tmp_path):
    """양식 원본(data/templates/*.hwpx)은 저장소에 없다 — 백업이 DB 사본 옆에 함께 둔다
    (ADR 0077)."""
    import asyncio

    from rra.composition import build_db_maintenance

    data = tmp_path / "data"
    (data / "templates").mkdir(parents=True)
    form = data / "templates" / "proposal_form_original.hwpx"
    form.write_bytes(b"PK-form")
    (data / "templates" / "notes.txt").write_text("x")

    class Repo:
        async def backup(self, target):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"db")
            return target

    settings = Settings(_env_file=None, data_dir=data, runs_dir=tmp_path / "runs")
    _, backup = build_db_maintenance(settings, repo=Repo())
    assert form in backup.extra_files
    assert backup.runs is not None and backup.runs.root == tmp_path / "runs"  # ADR 0087
    report = asyncio.run(backup(tmp_path / "backups", keep=7))
    copies = [p for p in report.extras if p.name.endswith(".templates.proposal_form_original.hwpx")]
    assert len(copies) == 1 and copies[0].read_bytes() == b"PK-form"
    assert not any(p.name.endswith("notes.txt") for p in report.extras)  # hwpx 만


def test_renderer_gets_page_fill_rules_and_the_switch_turns_them_off(tmp_path):
    """HWPX 쪽 채우기(ADR 0079) — 설정이 렌더러까지 간다. `enabled: false` 면 종전 크기."""
    import shutil
    from pathlib import Path

    from rra.composition import build_renderer
    from rra.settings import Settings

    assert build_renderer(Settings(_env_file=None)).page_fill["tolerance_share"] == 0.03
    copy = tmp_path / "cfg"
    shutil.copytree(Path(__file__).resolve().parents[1] / "config", copy)
    path = copy / "figures.yaml"
    text = path.read_text(encoding="utf-8")
    assert "page_fill:\n  enabled: true" in text
    path.write_text(text.replace("page_fill:\n  enabled: true", "page_fill:\n  enabled: false"))
    assert build_renderer(Settings(_env_file=None, config_dir=copy)).page_fill is None
