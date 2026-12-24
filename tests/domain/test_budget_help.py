"""산출근거 작성 도움말 (ADR 0119) — 문구·출처·시행일은 설정에서만 온다.

**이 시험은 실제 문구를 적지 않는다**(고시·매뉴얼 파일이 들어오면 설정만 바꾼다). 자리·날짜 꼴·
빈칸·링크 검사를 본다.
"""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from rra.domain.models.budget import BudgetSettings
from rra.domain.rules.budget_estimate import config_view
from rra.domain.rules.budget_help import EFFECTIVE_UNKNOWN, help_view, place_names

ROOT = Path(__file__).parents[2]
RAW = yaml.safe_load((ROOT / "config" / "budget.yaml").read_text(encoding="utf-8"))


def view(change=lambda h: None) -> dict:
    raw = copy.deepcopy(RAW)
    change(raw["help"])
    return help_view(BudgetSettings.model_validate(raw))


def source(**over):
    return lambda h: h["national_standard"].update(over)


def test_real_help_covers_configured_places_only():
    cfg = BudgetSettings.model_validate(RAW)
    shown = config_view(cfg)["help"]
    places = place_names(cfg)
    assert [t["name"] for t in shown["tips"]] == [places[t["key"]] for t in shown["tips"]]
    assert {t["key"] for t in shown["tips"]} <= set(places)
    assert not {"labor_internal", "labor_external"} & {t["key"] for t in shown["tips"]}
    assert shown["sources"][0]["title"] == RAW["help"]["national_standard"]["title"]
    # 조문을 읽지 못한 채로 조문 번호를 적지 않는다 — 적으려면 확인한 날도 있어야 한다
    if any(ln["article"] for t in shown["tips"] for ln in t["lines"]):
        assert shown["sources"][0]["checked_label"]


def test_changing_only_the_config_changes_everything_shown():
    def change(h):
        h["national_standard"] = {
            "title": "지어낸 기준",
            "notice_no": "지어낸 고시",
            "effective_on": "2031-11-02",
            "checked_on": "2031-12-01",
            "url": "https://example.com/a",
        }
        h["manuals"] = [{"title": "지어낸 매뉴얼"}]
        h["note"] = "지어낸 안내"
        h["tips"] = [{"key": "printing", "lines": [{"text": "지어낸 요령", "article": "제0조"}]}]

    assert view(change) == {
        "sources": [
            {
                "title": "지어낸 기준",
                "notice_no": "지어낸 고시",
                "effective_label": "시행 2031. 11. 2.",
                "checked_label": "2031-12-01 확인",
                "url": "https://example.com/a",
            },
            {
                "title": "지어낸 매뉴얼",
                "notice_no": "",
                "effective_label": EFFECTIVE_UNKNOWN,
                "checked_label": "",
                "url": "",
            },
        ],
        "note": "지어낸 안내",
        "tips": [
            {
                "key": "printing",
                "name": "연구활동비(인쇄비)",
                "lines": [{"text": "지어낸 요령", "article": "제0조"}],
            }
        ],
    }


def test_effective_on_the_checked_day_is_allowed():
    shown = view(source(effective_on="2026-12-24", checked_on="2026-12-24"))
    assert shown["sources"][0]["effective_label"].startswith("시행")


@pytest.mark.parametrize("blank", ["", None])
def test_unknown_effective_date_is_said_not_guessed(blank):
    shown = view(source(effective_on=blank))["sources"][0]
    assert shown["effective_label"] == EFFECTIVE_UNKNOWN == "시행일 확인 필요"


def test_unquoted_yaml_date_is_the_same_date():
    assert view(source(effective_on=date(2026, 5, 6))) == view(source(effective_on="2026-05-06"))


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (source(effective_on="2026. 5. 6."), "YYYY-MM-DD"),
        (source(effective_on="2026-13-01"), "YYYY-MM-DD"),
        (source(checked_on="20261224"), "YYYY-MM-DD"),
        (source(url="javascript:alert(1)"), "http"),
        (source(effective_on="2027-01-01", checked_on="2026-12-24"), "보다 뒤"),
        (source(effective_on="2026-05-06", checked_on=""), "확인한 날"),
        (lambda h: h["tips"][0].update(key="labor_internal"), "help.tips"),
        (lambda h: h["tips"][0].update(key="labor_external"), "help.tips"),
        (lambda h: h["tips"][0].update(lines=[{"text": "   "}]), "text"),
        (source(title=" \t"), "title"),
        (lambda h: h["tips"][0].update(key="overseas_travel"), "help.tips"),
        (lambda h: h["tips"].append(h["tips"][0]), "help.tips"),
        (lambda h: h["tips"][0].update(lines=[]), "lines"),
        (lambda h: h.update(limit="지어낸 칸"), "limit"),
    ],
)
def test_wrong_help_stops_the_app_with_a_clear_message(change, words):
    with pytest.raises(ValidationError, match=words):
        view(change)


def test_wrong_suggest_place_stops_the_app():
    raw = copy.deepcopy(RAW)
    raw["suggest"]["targets"][0]["key"] = "labor_internal"
    with pytest.raises(ValidationError, match=r"suggest\.targets"):
        BudgetSettings.model_validate(raw)


def test_help_of_a_category_left_out_is_not_shown_and_help_may_be_absent():
    raw = copy.deepcopy(RAW)
    raw["categories"] = [c for c in raw["categories"] if c["key"] != "direct_activity"]
    keys = {t["key"] for t in help_view(BudgetSettings.model_validate(raw))["tips"]}
    assert "domestic_travel" not in keys and "direct_equipment" in keys
    raw.pop("help")
    assert help_view(BudgetSettings.model_validate(raw)) is None
