"""설정 로더 검증 — yaml 읽기·병합·환경변수 우선순위·domain 값 객체 변환.

어댑터·모델·네트워크를 만들지 않는다.
"""

from pathlib import Path

import pytest

from rra.config_loader import credential_status, llm_config, own_unit, served_model_aliases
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


def project_settings(**kw):
    return Settings(_env_file=None, **kw)


def test_stage_table_drives_model_and_max_tokens(config_dir):
    s = settings_for(config_dir)
    assert llm_config(s, "compose")["model"] == "local-14b"
    assert llm_config(s, "compose")["max_tokens"] == 2000
    assert llm_config(s, "critique")["model"] == "local-7b"
    assert llm_config(s, "critique")["max_tokens"] == 800


def test_unknown_stage_is_an_error(config_dir):
    with pytest.raises(KeyError, match="expand"):
        llm_config(settings_for(config_dir), "expand")


def test_limits_and_policies_come_from_yaml(config_dir):
    cfg = llm_config(settings_for(config_dir))
    assert cfg["max_tokens_cap"] == 1500
    assert cfg["prompt_max_chars"] == 900
    assert cfg["json_mode"] == "prompt"
    assert cfg["retry"] == {"attempts": 5, "backoff_sec": 0.25, "max_backoff_sec": 2.0}
    assert cfg["timeout"]["read"] == 2.0


def test_env_overrides_yaml_only_when_set(config_dir, monkeypatch):
    assert llm_config(settings_for(config_dir))["base_url"] == "http://127.0.0.1:8080/v1"
    monkeypatch.setenv("RRA_LLM_BASE_URL", "http://localhost:9999/v1")
    assert llm_config(settings_for(config_dir))["base_url"] == "http://localhost:9999/v1"


def test_missing_llm_yaml_reports_the_stage(tmp_path):
    with pytest.raises(KeyError):
        llm_config(settings_for(tmp_path), "compose")


def test_own_unit_absent_means_no_own_tier(tmp_path):

    (tmp_path / "sources.yaml").write_text("institutions: []\n", encoding="utf-8")
    assert own_unit(settings_for(tmp_path)) is None


def test_shipped_config_lists_own_departments():

    own = own_unit(settings_for(ROOT_CONFIG))
    assert {"경영연구처", "기술연구처"} <= own.departments


def test_project_config_allows_data_go_kr_for_catalog():
    from rra.config_loader import read_config

    assert (
        "www.data.go.kr"
        in read_config("security.yaml", Settings(_env_file=None))["allowed_domains"]
    )


def test_lint_rules_and_section_order_come_from_template():
    from rra.config_loader import lint_rules

    rules = lint_rules(Settings(_env_file=None))
    assert rules.template == "korail_rnd_proposal_v2024"
    assert rules.order[:3] == ["title", "task_type", "policy_importance"]
    assert rules.order[-1] == "overlap_review"
    assert set(rules.evidence_required) == {"tech_importance", "overlap_review"}
    assert rules.evidence_forbidden == ["policy_importance"]
    assert set(rules.choices) == {"task_type", "utilization", "strategy_alignment"}
    # 입력·목록이 비면 빈칸이 정상인 섹션은 필수가 아니다
    assert not {"policy_importance", "strategy_alignment"} & set(rules.required_sections)


def test_strategy_catalog_rejects_bad_or_duplicate_ids(tmp_path):
    from pydantic import ValidationError

    from rra.config_loader import strategy_catalog

    (tmp_path / "templates").mkdir()
    path = tmp_path / "templates" / "korail_strategy.yaml"
    settings = Settings(_env_file=None, config_dir=tmp_path)
    path.write_text(
        "directions:\n  - id: D1\n    name: 안전\n    tasks:\n"
        "      - {id: D1-1, name: 예방정비}\n      - {id: D1-1, name: 중복}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        strategy_catalog(settings)
    path.write_text(
        "directions:\n  - id: D1\n    name: 안전\n    tasks:\n      - {id: D1-1, name: 예방정비}\n",
        encoding="utf-8",
    )
    assert strategy_catalog(settings).options() == {"D1-1": "안전 > 예방정비"}


def test_blank_env_values_count_as_missing():
    from rra.config_loader import credential_status

    assert credential_status(project_settings(ntis_key="  "), "ntis") == {"RRA_NTIS_KEY": False}
    assert credential_status(project_settings(ntis_key="k"), "ntis") == {"RRA_NTIS_KEY": True}


def test_keyword_rule_from_overlap_yaml_reaches_precheck_and_generate(tmp_path):
    from rra.config_loader import keyword_rule
    from rra.domain.rules.keywords import DEFAULT_GENERIC_TERMS

    (tmp_path / "overlap.yaml").write_text(
        "keywords:\n  min_hits: 3\n  generic_terms: [안전성을, ' Data ']\n", encoding="utf-8"
    )
    rule = keyword_rule(settings_for(tmp_path))
    assert rule.min_hits == 3
    assert {"안전성", "data"} <= rule.generic_terms and DEFAULT_GENERIC_TERMS <= rule.generic_terms


def test_keyword_rule_defaults_without_overlap_yaml(tmp_path):
    from rra.config_loader import keyword_rule
    from rra.domain.rules.keywords import KeywordRule

    assert keyword_rule(settings_for(tmp_path)) == KeywordRule()


def test_shipped_overlap_yaml_loads():
    from rra.config_loader import keyword_rule
    from rra.settings import load_settings

    rule = keyword_rule(load_settings())
    assert rule.min_hits == 2 and "안전" in rule.generic_terms


def test_served_model_is_optional(config_dir):
    assert llm_config(settings_for(config_dir), "compose")["served_model"] is None


def test_served_model_aliases_add_the_resolved_local_path(tmp_path, monkeypatch):
    model_dir = tmp_path / "models" / "qwen"
    model_dir.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    assert served_model_aliases("models/qwen") == {"models/qwen", str(model_dir.resolve())}
    assert served_model_aliases("mlx-community/x") == {"mlx-community/x"}
    assert served_model_aliases(None) == frozenset()


def test_credential_status_never_returns_values():
    status = credential_status(project_settings(ntis_key="NTIS-SECRET"), "ntis")
    assert status == {"RRA_NTIS_KEY": True} and "NTIS-SECRET" not in repr(status)
    assert credential_status(project_settings(), "openalex") == {}  # 키 없는 소스


# ── [4] provider 표·단계별 provider·Gemini (2026-10-26) ─────────────────
PROVIDER_YAML = """
provider: mlx
providers:
  mlx:
    base_url: http://127.0.0.1:8080/v1
    model: default_model
    served_model: mlx-community/Q
    json_mode: prompt
  gemini:
    base_url: https://generativelanguage.googleapis.com/v1beta/openai/
    model: gemini-4-argon
    served_model: gemini-4-argon
    json_mode: auto
    reasoning_effort: low
json_mode: auto
stages:
  compose: {max_tokens: 2000}
  review:  {provider: gemini, max_tokens: 6000}
review: {auto: false}
external_llm: {include_internal: false}
"""


@pytest.fixture
def provider_dir(tmp_path):
    (tmp_path / "llm.yaml").write_text(PROVIDER_YAML, encoding="utf-8")
    return tmp_path


def test_stage_provider_resolves_table_entry(provider_dir):
    from rra.config_loader import llm_key_present, review_policy

    s = settings_for(provider_dir)
    compose = llm_config(s, "compose")
    assert compose["provider"] == "mlx" and compose["model"] == "default_model"
    assert compose["json_mode"] == "prompt" and compose["api_key_field"] is None
    assert compose["reasoning_effort"] is None and llm_key_present(s, compose)  # 키 불필요
    review = llm_config(s, "review")
    assert review["provider"] == "gemini" and review["model"] == "gemini-4-argon"
    assert review["base_url"].startswith("https://generativelanguage.googleapis.com/")
    assert review["json_mode"] == "auto" and review["reasoning_effort"] == "low"
    assert review["api_key_field"] == "gemini_api_key" and not llm_key_present(s, review)
    with_key = settings_for(provider_dir, gemini_api_key="k")
    assert llm_key_present(with_key, llm_config(with_key, "review"))
    assert review_policy(s) == {"auto": False, "first_pass": True, "include_internal": False}


def test_provider_argument_overrides_stage_and_env_base_url_only_touches_default(
    provider_dir, monkeypatch
):
    s = settings_for(provider_dir)
    forced = llm_config(s, "compose", provider="gemini")
    assert forced["provider"] == "gemini" and forced["model"] == "gemini-4-argon"
    monkeypatch.setenv("RRA_LLM_BASE_URL", "http://localhost:9999/v1")
    s2 = settings_for(provider_dir)
    assert llm_config(s2, "compose")["base_url"] == "http://localhost:9999/v1"  # 기본 provider 만
    assert llm_config(s2, "review")["base_url"].startswith("https://generativelanguage")


def test_reasoning_effort_none_and_thinking_level_are_rejected(provider_dir):
    bad = PROVIDER_YAML.replace("reasoning_effort: low", "reasoning_effort: none")
    (provider_dir / "llm.yaml").write_text(bad, encoding="utf-8")
    with pytest.raises(ValueError, match="none 금지"):
        llm_config(settings_for(provider_dir), "review")
    both = PROVIDER_YAML.replace(
        "reasoning_effort: low", "reasoning_effort: low\n    thinking_level: 2"
    )
    (provider_dir / "llm.yaml").write_text(both, encoding="utf-8")
    with pytest.raises(ValueError, match="thinking_level"):
        llm_config(settings_for(provider_dir), "review")


def test_shipped_llm_yaml_routes_review_to_gemini_and_compose_to_mlx():
    from rra.config_loader import allowed_domains, review_policy

    s = project_settings()
    compose, review = llm_config(s, "compose"), llm_config(s, "review")
    assert compose["provider"] == "mlx" and compose["base_url"] == "http://127.0.0.1:8080/v1"
    assert compose["served_model"] == "mlx-community/Qwen2.5-7B-Instruct-4bit"
    # 외부 모델 이름은 이름표(providers.gemini.models)에서 — test_llm_model_tiers.py 가 본다
    assert review["provider"] == "gemini" and review["tier"] == "main"
    assert review["served_model"] == review["model"] and review["reasoning_effort"] == "low"
    assert review["json_mode"] == "auto"
    assert "generativelanguage.googleapis.com" in allowed_domains(s)
    assert review_policy(s) == {"auto": True, "first_pass": False, "include_internal": True}


# ── [L] model_profiles ────────────────────────────────────
PROFILE_YAML = """
provider: mlx
providers:
  mlx: {base_url: http://127.0.0.1:8080/v1, model_profile: qwen}
model_profiles:
  qwen:
    served_model: mlx-community/Qwen2.5-7B-Instruct-4bit
    model: default_model
    json_mode: prompt
    system_role: true
    stop: []
    context_length: 32768
  midm:
    served_model: ~/models/midm-2.0-base-4bit
    model: default_model
    json_mode: prompt
    system_role: false
    stop: ["<|eot_id|>", "<|end_of_text|>"]
    context_length: 32768
stages:
  compose: {max_tokens: 2000}
"""


def test_model_profile_from_provider_table_and_env_override(tmp_path, monkeypatch):
    from pathlib import Path as _P

    from rra.config_loader import model_profiles

    (tmp_path / "llm.yaml").write_text(PROFILE_YAML, encoding="utf-8")
    cfg = llm_config(settings_for(tmp_path), "compose")
    assert cfg["profile"] == "qwen" and cfg["system_role"] is True and cfg["stop"] == []
    assert cfg["served_model"] == "mlx-community/Qwen2.5-7B-Instruct-4bit"
    assert cfg["context_length"] == 32768 and cfg["json_mode"] == "prompt"
    monkeypatch.setenv("RRA_LLM_PROFILE", "midm")
    cfg = llm_config(settings_for(tmp_path), "compose")
    assert cfg["profile"] == "midm" and cfg["system_role"] is False
    assert cfg["stop"] == ["<|eot_id|>", "<|end_of_text|>"]
    assert cfg["served_model"] == str(_P("~/models/midm-2.0-base-4bit").expanduser())  # ~ 확장
    monkeypatch.setenv("RRA_LLM_PROFILE", "nope")
    with pytest.raises(KeyError, match="model_profiles"):
        llm_config(settings_for(tmp_path), "compose")
    assert set(model_profiles(settings_for(tmp_path))) == {"qwen", "midm"}


def test_shipped_llm_yaml_has_qwen_midm_ax_profiles_and_defaults_to_qwen(monkeypatch):
    from rra.config_loader import model_profiles

    monkeypatch.delenv("RRA_LLM_PROFILE", raising=False)
    s = project_settings()
    assert {"qwen", "midm", "ax_light"} <= set(model_profiles(s))
    cfg = llm_config(s, "compose")
    assert cfg["profile"] in {"qwen", "midm", "ax_light"} and cfg["provider"] == "mlx"
    assert cfg["json_mode"] == "prompt" and isinstance(cfg["stop"], list)


def test_relevance_floor_from_overlap_yaml_and_defaults(tmp_path):
    from rra.config_loader import relevance_floor
    from rra.domain.rules.relevance import RelevanceFloor

    assert relevance_floor(settings_for(tmp_path)) == RelevanceFloor()  # 파일 없음 → 기본값
    (tmp_path / "overlap.yaml").write_text(
        "evidence_floor:\n  min_similarity: 0.85\n  min_keyword_hits: 2\n  min_per_source: 0\n",
        encoding="utf-8",
    )
    assert relevance_floor(settings_for(tmp_path)) == RelevanceFloor(
        min_similarity=0.85, min_keyword_hits=2, min_per_source=0
    )
    (tmp_path / "overlap.yaml").write_text("evidence_floor: [1]\n", encoding="utf-8")
    with pytest.raises(ValueError):
        relevance_floor(settings_for(tmp_path))


def test_project_overlap_yaml_floor_equals_the_golden_measurement():
    """config/overlap.yaml 값이 바뀌면 tests/domain/test_relevance 의 골든셋 판정도 다시 본다."""
    from rra.config_loader import relevance_floor
    from rra.domain.rules.relevance import RelevanceFloor

    assert relevance_floor(project_settings()) == RelevanceFloor()


def test_retrieval_mix_loads_sections_and_overrides_min_per_source(tmp_path):
    from rra.config_loader import relevance_floor, retrieval_mix
    from rra.settings import Settings

    (tmp_path / "overlap.yaml").write_text(
        "evidence_floor: {min_similarity: 0.5, min_per_source: 9}\n", encoding="utf-8"
    )
    settings = Settings(_env_file=None, config_dir=tmp_path)
    assert retrieval_mix(settings) is None and relevance_floor(settings).min_per_source == 9
    (tmp_path / "retrieval_mix.yaml").write_text(
        "min_per_source: 4\nsection_min_per_source: 1\nscholarly: [paper]\n"
        "sections:\n  method: {allow: [paper, rnd_project], min_scholarly: 2}\n"
        "overlap_exclude: [policy]\n",
        encoding="utf-8",
    )
    mix = retrieval_mix(settings)
    assert mix.min_per_source == 4 and relevance_floor(settings).min_per_source == 4
    assert mix.sections["method"].allow == ("paper", "rnd_project")
    assert mix.sections["method"].min_scholarly == 2 and mix.overlap_exclude == ("policy",)
    assert mix.scholarly == ("paper",)


def test_retrieval_mix_from_repo_config_covers_core_sections():
    from pathlib import Path

    from rra.config_loader import retrieval_mix
    from rra.settings import Settings

    mix = retrieval_mix(Settings(_env_file=None, config_dir=Path(__file__).parents[1] / "config"))
    assert mix is not None and mix.sections["tech_importance"].min_scholarly >= 2
    assert mix.sections["method"].min_scholarly >= 2 and "policy" in mix.overlap_exclude
    assert "paper" in mix.sections["tech_importance"].allow


# ── U1~U8 usability.yaml · section_checklists.yaml ───────────
def test_usability_config_defaults_on_and_rejects_unknown_keys(tmp_path):
    from rra.config_loader import section_checklists, usability_config

    cfg = usability_config(settings_for(tmp_path))  # 파일 없음 → 전부 켬
    assert cfg.evidence_view and cfg.brief and cfg.strategy_source == "confirmed"
    (tmp_path / "usability.yaml").write_text(
        "brief: false\nstrategy_source: draft\n", encoding="utf-8"
    )
    cfg = usability_config(settings_for(tmp_path))
    assert not cfg.brief and cfg.evidence_view and cfg.strategy_source == "draft"
    (tmp_path / "usability.yaml").write_text("nope: true\n", encoding="utf-8")
    with pytest.raises(ValueError, match="모르는 키"):
        usability_config(settings_for(tmp_path))
    assert section_checklists(settings_for(tmp_path)) == {}


def test_shipped_usability_and_checklists_load():
    from rra.config_loader import llm_config, section_checklists, usability_config

    cfg = usability_config(project_settings())
    assert len(cfg.enabled()) == 12
    lists = section_checklists(project_settings())
    assert "method" in lists and all(r["question"] and r["keywords"] for r in lists["method"])
    assert llm_config(project_settings(), "brief")["provider"] == "gemini"


def test_source_config_falls_back_to_named_yaml_and_g2b_credentials(tmp_path):
    from pathlib import Path as _P

    from rra.config_loader import KEYED_SOURCES, credential_status, source_config
    from rra.settings import Settings

    settings = Settings(_env_file=None, config_dir=_P(__file__).parent.parent / "config")
    assert source_config(settings, "g2b")["path"].endswith("getBidPblancListInfoServcPPSSrch")
    assert source_config(settings, "kipris")["key_param"] == "accessKey"  # sources.yaml 우선
    assert "g2b" in KEYED_SOURCES and credential_status(settings, "g2b") == {
        "RRA_DATA_GO_KR_KEY": False
    }


# ── 대체 작성 provider (ADR 0027) ──────────────────────────
def test_llm_fallback_reads_stage_fallback_and_rejects_unknown_provider(tmp_path):
    from rra.config_loader import llm_fallback

    with_fallback = YAML.replace(
        "stages:\n  compose:  {model: local-14b, max_tokens: 2000}",
        "providers:\n  gemini: {base_url: https://generativelanguage.googleapis.com/"
        "v1beta/openai/, model: gemini-4-argon}\n"
        "stages:\n  compose:  {model: local-14b, max_tokens: 2000, fallback: gemini}",
    )
    (tmp_path / "llm.yaml").write_text(with_fallback, encoding="utf-8")
    s = settings_for(tmp_path)
    assert llm_fallback(s, "compose") == "gemini"
    assert llm_fallback(s, "critique") is None  # fallback 을 안 적은 단계
    cfg = llm_config(s, "compose", provider="gemini")  # 대체 provider 로 같은 단계 설정
    assert cfg["provider"] == "gemini" and cfg["max_tokens"] == 2000
    # stage 의 model 이 provider 표보다 앞선다 — 조립이 served_model 로 보완한다
    assert cfg["model"] == "local-14b"
    (tmp_path / "llm.yaml").write_text(
        YAML.replace("max_tokens: 2000}", "max_tokens: 2000, fallback: nowhere}"), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        llm_fallback(settings_for(tmp_path), "compose")
    (tmp_path / "llm.yaml").write_text(
        YAML.replace("max_tokens: 2000}", "max_tokens: 2000, fallback: none}"), encoding="utf-8"
    )
    assert llm_fallback(settings_for(tmp_path), "compose") is None


def test_project_llm_yaml_fallback_is_gemini_and_pipeline_has_prompt_limits():
    from rra.config_loader import llm_fallback, pipeline_config

    s = project_settings()
    assert llm_fallback(s, "compose") == "gemini"
    p = pipeline_config(s)
    assert p.chunk_max_chars == 500 and p.base_chunk_limit == 10


def test_overlap_candidates_from_overlap_yaml_and_absent_section(tmp_path):
    from rra.config_loader import overlap_candidates, retrieval_mix

    (tmp_path / "overlap.yaml").write_text(
        "candidates:\n"
        "  project:\n"
        "    - {source: own}\n"
        "    - {source: ntis, doc_types: [rnd_project]}\n"
        "  pool: {per_source: 3, size: 12}\n"
        "  research:\n"
        "    k: 2\n"
        "    members:\n"
        "      - {source: scienceon}\n",
        encoding="utf-8",
    )
    rule = overlap_candidates(settings_for(tmp_path))
    assert rule.project_sources() == ["own", "ntis"] and rule.project[1].doc_types == (
        "rnd_project",
    )
    assert rule.research_sources() == ["scienceon"] and rule.research_k == 2
    assert rule.per_source == 3 and rule.pool_size == 12
    (tmp_path / "retrieval_mix.yaml").write_text("overlap_exclude: [policy]\n", encoding="utf-8")
    assert retrieval_mix(settings_for(tmp_path)).candidates == rule  # generate 도 같은 후보 집합
    (tmp_path / "overlap.yaml").write_text("keywords: {min_hits: 2}\n", encoding="utf-8")
    assert not overlap_candidates(settings_for(tmp_path)).restricts  # 절이 없으면 제한 없음


def test_shipped_overlap_candidates_are_project_sources_only():
    """config/overlap.yaml candidates — 과제형 자료원(own·alio·ntis 과제·g2b)만, 논문·보고서는
    관련 연구."""
    from rra.config_loader import overlap_candidates
    from rra.domain.models import Document
    from rra.settings import load_settings

    rule = overlap_candidates(load_settings())
    assert rule.project_sources() == ["own", "alio", "ntis", "g2b", "korail_web"]
    # 공사 사전정보공표 연구용역(사내 발주)만 과제, 정책 자료는 판정 밖 (ADR 0040)
    assert rule.is_project(
        Document(doc_id="korail_web:r", source="korail_web", doc_type="procurement", title="t")
    )
    assert not rule.is_project(
        Document(doc_id="korail_web:p", source="korail_web", doc_type="policy", title="t")
    )
    assert rule.is_project(
        Document(doc_id="ntis:p", source="ntis", doc_type="rnd_project", title="t")
    )
    assert not rule.is_project(
        Document(doc_id="ntis:r", source="ntis", doc_type="report", title="t")
    )
    assert not rule.is_project(
        Document(doc_id="scienceon:a", source="scienceon", doc_type="paper", title="t")
    )
    assert rule.is_research(Document(doc_id="ntis:r", source="ntis", doc_type="report", title="t"))
    assert rule.is_research(
        Document(doc_id="openalex:W", source="openalex", doc_type="paper", title="t")
    )
    assert rule.per_source > 0 and rule.pool_size >= rule.per_source and rule.research_k > 0


def test_figure_fonts_are_found_from_a_config_copy(tmp_path):
    """설정 폴더 사본(RRA_CONFIG_DIR, 측정용)에서도 번들 글꼴을 찾는다 — 못 찾으면 밑그림이
    글자 없이 그려졌다(2026-10-28 밤)."""
    import shutil
    from pathlib import Path

    from rra.config_loader import figures_config
    from rra.settings import Settings

    repo_config = Path(__file__).resolve().parents[1] / "config"
    copy = tmp_path / "evalcfg"
    shutil.copytree(repo_config, copy)
    s = Settings(_env_file=None, config_dir=copy, data_dir=tmp_path / "data")
    assert sorted(p.name for p in Path(figures_config(s)["fonts_dir"]).glob("*.otf"))
    # 사본에 글꼴 폴더가 없어도 저장소의 번들 글꼴로
    shutil.rmtree(copy / "templates" / "figures" / "fonts")
    assert sorted(Path(figures_config(s)["fonts_dir"]).glob("*.otf"))


def test_figures_config_has_page_fill_rules_with_defaults(tmp_path):
    """HWPX 쪽 채우기(ADR 0079) — 최소·최대 크기와 허용 오차는 설정이다. 구획이 없으면 기본값."""
    import shutil
    from pathlib import Path

    import yaml

    from rra.config_loader import figures_config
    from rra.settings import Settings

    repo_config = Path(__file__).resolve().parents[1] / "config"
    fill = figures_config(Settings(_env_file=None, data_dir=tmp_path / "data"))["page_fill"]
    assert fill == {
        "enabled": True,
        "max_height_share": 0.45,
        "min_width_share": 0.8,
        "floor_width_share": 0.6,
        "min_text_pt": 6.0,
        "tolerance_share": 0.03,
    }
    copy = tmp_path / "cfg"
    shutil.copytree(repo_config, copy)
    raw = yaml.safe_load((copy / "figures.yaml").read_text(encoding="utf-8"))
    del raw["page_fill"]
    (copy / "figures.yaml").write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    s = Settings(_env_file=None, config_dir=copy, data_dir=tmp_path / "data")
    assert figures_config(s)["page_fill"] == fill
