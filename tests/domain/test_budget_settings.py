"""`config/budget.yaml` (ADR 0115) — 실제 설정 파일이 계산 규칙과 맞는지, 근거·개정일 칸, 어긋난
설정은 읽을 때 분명한 문구로 실패하는지. 규정 원문은 시험에 없다(조항 번호·날짜만)."""

from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from rra.domain.models.budget import (
    ENGINE_CATEGORIES,
    FORMULA_OF,
    INPUT_OF,
    UNPAID_KEY,
    BudgetSettings,
)
from rra.domain.models.plans import ACTIVITY_KEYS, NONE_KEYS, PlansSettings
from rra.domain.rules import plan_budget as pb

ROOT = Path(__file__).parents[2]
RAW = yaml.safe_load((ROOT / "config" / "budget.yaml").read_text(encoding="utf-8"))
DATE = re.compile(r"\d{4}\. \d{1,2}\. \d{1,2}\.")


def changed(fn) -> dict:
    raw = copy.deepcopy(RAW)
    fn(raw)
    return raw


def test_real_config_matches_the_engine():
    cfg = BudgetSettings.model_validate(RAW)
    assert cfg.enabled is True
    # 세목 key = 계산 엔진의 총괄표 줄 key (서식 순서), 입력 묶음 = 엔진의 '해당 없음' key
    line_keys = [key for key, _ in pb.LINE_TITLES]
    assert [c.key for c in cfg.categories] == [k for k, _, _ in ENGINE_CATEGORIES]
    assert all(c.key in line_keys for c in cfg.categories)
    assert set(INPUT_OF.values()) == set(NONE_KEYS) == set(pb.CATEGORY_LABELS)
    assert [c.formula for c in cfg.categories] == [FORMULA_OF[c.key] for c in cfg.categories]
    # 이름은 엔진이 쓰던 이름과 같다(연구계획서 화면·서식과 같은 말)
    assert {c.key: c.name for c in cfg.categories} == {
        k: v for k, v in pb.LINE_TITLES if k in INPUT_OF
    }
    assert [c.key for c in cfg.categories if c.unpaid] == [UNPAID_KEY]
    assert [r.key for r in cfg.activity_rows] == list(ACTIVITY_KEYS)
    assert cfg.max_amount_thousand == pb.MAX_AMOUNT


def test_real_config_uses_the_same_cap_as_the_plan_config():
    plans = yaml.safe_load((ROOT / "config" / "plans.yaml").read_text(encoding="utf-8"))
    cfg = BudgetSettings.model_validate(RAW)
    assert cfg.indirect_rate_percent == PlansSettings.model_validate(plans).indirect_rate_percent
    assert cfg.max_rows == PlansSettings.model_validate(plans).max_budget_rows


def test_real_config_names_the_articles_and_dated_revisions():
    cfg = BudgetSettings.model_validate(RAW)
    assert cfg.basis is not None
    standard, bylaw = cfg.basis.sources
    assert standard.document == "연구개발 수행기준"
    assert "제18조 제2항" in standard.article and "별표 5" in standard.article
    assert bylaw.document == "연구개발 규정 시행세칙" and "별지 제3호서식 7" in bylaw.article
    for source in cfg.basis.sources:
        # 확인한 날짜만 — 빈칸이거나 날짜 꼴이고, 조항 자체의 개정 표기가 아니라 문서의 최종 개정일
        assert source.revised == "" or DATE.fullmatch(source.revised), source.revised
        assert source.revised_scope == "document"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", cfg.basis.checked_on)
    for c in cfg.categories:
        assert "별표 5" in c.basis and c.formula_text and len(c.rule) <= 60  # 요지 한 줄


def test_config_text_does_not_carry_long_regulation_sentences():
    """규정 원문을 옮기지 않는다 — 설정의 글 칸은 모두 짧다."""
    for c in RAW["categories"]:
        for key in ("formula_text", "basis", "rule"):
            assert len(str(c.get(key, ""))) <= 60, (c["key"], key)


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (lambda r: r["categories"][0].update(key="research_allowance"), "모르는 세목"),
        (lambda r: r["categories"].__setitem__(1, dict(r["categories"][0])), "두 번"),
        (lambda r: r["categories"].reverse(), "순서"),
        (lambda r: r["categories"][2].update(formula="amount"), "계산식 이름"),
        (lambda r: r["categories"][0].update(unpaid=False), "미지급"),
        (lambda r: r["categories"][1].update(unpaid=True), "미지급"),
        (lambda r: r["activity_rows"].pop(), "연구활동비 구분"),
        (lambda r: r["activity_rows"][0].update(key="overseas_travel"), "연구활동비 구분"),
        (lambda r: r.pop("basis"), "근거"),
        (lambda r: r.update(categories=[]), "세목"),
    ],
)
def test_config_that_disagrees_with_the_engine_fails_with_a_clear_message(change, words):
    with pytest.raises(ValidationError) as caught:
        BudgetSettings.model_validate(changed(change))
    text = str(caught.value)
    assert words in text and "config/budget.yaml" in text


def test_rate_in_the_descriptions_follows_the_setting():
    """상한율을 바꾸면 설명 글도 그 숫자로 — 글에 다른 비율을 직접 적으면 실패한다."""
    cfg = BudgetSettings.model_validate(changed(lambda r: r.update(indirect_rate_percent=7)))
    indirect = cfg.category("indirect")
    assert "7% 이하" in indirect.formula_text and "7% 이하" in indirect.rule
    assert "{rate}" not in cfg.model_dump_json() and "5%" not in cfg.model_dump_json()
    now = BudgetSettings.model_validate(RAW).category("indirect")
    assert "5% 이하" in now.formula_text and "5% 이하" in now.rule
    for key in ("formula_text", "rule"):
        with pytest.raises(ValidationError, match="상한율"):
            BudgetSettings.model_validate(
                changed(lambda r, k=key: r["categories"][5].update({k: "인건비의 6% 이하"}))
            )


def test_a_category_may_be_left_out_but_not_reordered():
    cfg = BudgetSettings.model_validate(
        changed(
            lambda r: r.update(categories=[c for c in r["categories"] if c["key"] != "indirect"])
        )
    )
    assert not cfg.has("indirect") and cfg.has("commissioned")


def test_unknown_keys_and_out_of_range_values_are_refused():
    for change in (
        lambda r: r.update(indirect_rate_percent=0),
        lambda r: r.update(max_rows=0),
        lambda r: r.update(max_amount_thousand=pb.MAX_AMOUNT + 1),
        lambda r: r["categories"][0].update(vat="10%"),
    ):
        with pytest.raises(ValidationError):
            BudgetSettings.model_validate(changed(change))


def test_missing_file_means_the_feature_is_off_not_a_crash():
    """비목·근거는 코드에 기본값이 없다 — 설정이 없으면 기능이 꺼진다."""
    assert BudgetSettings.model_validate({}).enabled is False
    assert BudgetSettings.model_validate({"enabled": False}).categories == []
    with pytest.raises(ValidationError, match="근거"):
        BudgetSettings.model_validate({"enabled": True})
    off = BudgetSettings.model_validate(changed(lambda r: r.update(enabled=False)))
    assert off.enabled is False and len(off.categories) == 6
