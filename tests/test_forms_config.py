"""서식 등록 설정 (ADR 0090) — config/forms/*.yaml 읽기·검증, "서식 추가 = 설정만".

어댑터는 조립(composition)을 거쳐서만 만든다. 실제 양식·규정 문구는 쓰지 않는다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from rra.config_loader import data_location, forms_config, read_config
from rra.domain.rules import forms as form_rules
from rra.settings import Settings
from tests.form_helpers import body_paragraphs, fake_form, spec_of, tables

ROOT_CONFIG = Path(__file__).parents[1] / "config"
FORM_IDS = [
    "bylaw_annex02",
    "bylaw_annex03",
    "bylaw_annex06",
    "bylaw_annex07",
    "bylaw_annex08",
    "bylaw_annex09",
    "standard_annex02",
    "standard_annex04",
    "standard_annex08",
    "standard_annex38",
]


def _settings(config_dir, **kw) -> Settings:
    return Settings(_env_file=None, config_dir=config_dir, **kw)


def _dump(spec) -> str:
    return yaml.safe_dump(
        spec.model_dump(mode="json", by_alias=True, exclude_none=True), allow_unicode=True
    )


def _write(config_dir: Path, spec, name: str | None = None) -> None:
    (config_dir / "forms").mkdir(parents=True, exist_ok=True)
    (config_dir / "forms" / f"{name or spec.id}.yaml").write_text(_dump(spec), encoding="utf-8")


# ── 저장소의 등록 정보 10종 ─────────────────────────────────
@pytest.fixture(scope="module")
def registry():
    return forms_config(_settings(ROOT_CONFIG))


def test_repository_registers_the_ten_forms(registry):
    assert list(registry) == FORM_IDS  # 파일 이름순 = id
    assert form_rules.registry_problems(registry) == []
    for form_id, spec in registry.items():
        assert spec.id == form_id
        assert spec.number and spec.name and spec.regulation and spec.basis, form_id
        assert spec.sections, form_id


def test_revision_dates_are_only_those_printed_on_the_form(registry):
    # 서식 머리에 개정 표시가 있는 것은 두 종뿐 — 나머지는 빈칸(지어내지 않는다)
    dated = {form_id for form_id, spec in registry.items() if spec.revised}
    assert dated == {"bylaw_annex02", "bylaw_annex06"}


def test_renderers_and_originals(registry):
    kinds = {form_id: spec.renderer for form_id, spec in registry.items()}
    assert kinds["bylaw_annex02"] == "proposal"  # 제안서는 기존 렌더러가 만든다
    assert kinds["standard_annex08"] == "outline"  # 채워 넣는 양식이 아니다
    assert all(
        v == "form_fill" for k, v in kinds.items() if k not in ("bylaw_annex02", "standard_annex08")
    )
    assert registry["bylaw_annex02"].original == "proposal_form_original.hwpx"
    for form_id, spec in registry.items():
        if form_id != "bylaw_annex02":
            assert spec.original == f"{form_id}_original.hwpx"


def test_proposal_registry_matches_the_proposal_sections(registry):
    """별지 제2호서식의 항목 key·필수 여부는 제안서 규칙 파일과 같다 (다른 서식이 이어받는다)."""
    rules = read_config("templates/proposal_korail.rules.yaml", _settings(ROOT_CONFIG))
    spec = registry["bylaw_annex02"]
    assert set(rules["sections"]) <= set(spec.keys())
    required = {s.key for s in spec.sections if s.required}
    assert required == set(rules["required_sections"])
    assert spec.doc_kind == "proposal"


def test_signature_and_grade_cells_are_registered_as_blank(registry):
    blanks = {form_id: form_rules.blank_keys(spec) for form_id, spec in registry.items()}
    assert blanks["standard_annex02"] == ["grade"]  # 검토결과 등급은 검토자가 정한다
    assert blanks["bylaw_annex02"] == ["seal"] and blanks["bylaw_annex03"] == ["seal"]
    assert blanks["standard_annex04"] == ["security_grade", "total_score", "verdict", "signature"]
    assert blanks["standard_annex38"] == ["signed"]


def test_inherits_point_at_registered_items(registry):
    by_kind = {spec.doc_kind: spec for spec in registry.values() if spec.doc_kind}
    assert set(by_kind) == {
        "proposal",
        "research_plan",
        "report",
        "feasibility_review",
        "plan_self_eval",
    }
    review = registry["standard_annex02"]
    out = form_rules.carry_over(
        review,
        {
            "proposal": {
                "title": "시험 과제",
                "department": "시험부서",
                "objective": ["목적 문장."],
                "policy_importance": ["정책 문장."],
                "tech_importance": ["기술 문장."],
            }
        },
    )
    assert out["project_title"] == "시험 과제"
    assert out["proposer_department"] == ["시험부서"]
    assert out["research_objective"] == ["목적 문장."]
    assert out["proposal_reason"] == ["정책 문장.", "기술 문장."]
    assert out["grade"] == "" and out["review_background"] == []


def test_registry_holds_names_not_regulation_text(registry):
    """등록 정보에는 칸 이름만 — 긴 문장(규정 본문·작성요령)을 옮기지 않는다."""
    for spec in registry.values():
        for section in spec.sections:
            texts = [section.title, section.group, *(o.label for o in section.options)]
            texts += [c.title for c in section.columns] + [r.title for r in section.rows]
            assert all(len(t) <= 45 for t in texts), (spec.id, section.key)


def test_every_registered_form_renders_an_outline(registry, tmp_path):
    from rra.composition import build_form_renderer

    renderer = build_form_renderer(_settings(ROOT_CONFIG, data_dir=tmp_path))
    for spec in registry.values():
        assert not renderer.has_original(spec)
        if spec.renderer == "proposal":
            continue
        out = renderer.render(spec, {})
        assert body_paragraphs(out)[1] == f"{spec.number} {spec.name}"


# ── 읽기 규칙 ──────────────────────────────────────────────
def test_missing_folder_means_no_forms(tmp_path):
    assert forms_config(_settings(tmp_path)) == {}


def test_unknown_keys_are_rejected_with_the_file_name(tmp_path):
    _write(tmp_path, spec_of())
    path = tmp_path / "forms" / "test_form.yaml"
    path.write_text(path.read_text(encoding="utf-8") + "surprise: 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"config/forms/test_form.yaml: surprise"):
        forms_config(_settings(tmp_path))


def test_file_name_must_equal_the_id(tmp_path):
    _write(tmp_path, spec_of(), name="another_name")
    with pytest.raises(ValueError, match="파일 이름과 id 가 다릅니다"):
        forms_config(_settings(tmp_path))


def test_registry_rules_run_on_load(tmp_path):
    _write(tmp_path, spec_of(inherits=[{"from": "proposal", "map": {"title": "nope"}}]))
    with pytest.raises(form_rules.FormSpecError, match="대상 항목이 없습니다"):
        forms_config(_settings(tmp_path))
    (tmp_path / "forms" / "test_form.yaml").write_text("- not a mapping\n", encoding="utf-8")
    with pytest.raises(ValueError, match="매핑이어야"):
        forms_config(_settings(tmp_path))


def test_originals_folder_lives_under_the_data_dir(tmp_path):
    settings = _settings(ROOT_CONFIG, data_dir=tmp_path / "D")
    assert data_location(settings, "form_originals") == (tmp_path / "D").resolve() / "templates"


# ── 서식 추가 = 설정만 ──────────────────────────────────────
def test_adding_a_form_takes_one_yaml_file_and_no_code(tmp_path):
    from rra.composition import build_form_renderer, build_forms, build_list_forms

    config, data = tmp_path / "config", tmp_path / "data"
    settings = _settings(config, data_dir=data)
    assert build_forms(settings) == {}

    _write(config, spec_of())  # 파일 하나를 넣는다 — 코드는 그대로
    forms = build_forms(settings)
    assert list(forms) == ["test_form"]
    listing = build_list_forms(settings)()
    assert [(r.id, r.number, r.has_original) for r in listing] == [
        ("test_form", "시험 별지 제99호서식", False)
    ]
    assert listing[0].original_status == "양식 원본 필요"

    renderer = build_form_renderer(settings)
    out = renderer.render(forms["test_form"], {"title": "새 서식 과제"})
    assert body_paragraphs(out)[0] == "양식 원본 없음 — 항목 정리본"
    assert ["과제명", "새 서식 과제"] in tables(out)[0]

    # 양식 원본을 원본 폴더에 두면(역시 코드 변경 없음) 그 칸을 채운다
    (data / "templates").mkdir(parents=True)
    (data / "templates" / "test_form_original.hwpx").write_bytes(fake_form())
    listing = build_list_forms(settings)()
    assert listing[0].has_original and listing[0].unfilled == []
    assert listing[0].original_status == "원본 있음"
    out = renderer.render(forms["test_form"], {"title": "새 서식 과제"})
    assert body_paragraphs(out)[2] == "과제명: 새 서식 과제"
