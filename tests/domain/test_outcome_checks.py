"""고른 예상 성과(안) → 실용화 계획 체크 제안·본문 줄 (ADR 0123). 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.composition import build_forms
from rra.config_loader import feature_config
from rra.domain.models.outcome_kinds import KindCandidate
from rra.domain.models.outcomes import Candidate, CheckRecord, OutcomesContent, OutcomesSettings
from rra.domain.models.selection import UTILIZATION
from rra.domain.rules import outcome_checks as checks
from rra.domain.rules import outcomes as rules
from rra.domain.rules import patents, plans, promo_stages, slides
from rra.domain.rules.outcomes_share import share_items
from rra.domain.rules.planned_lines import APPLIED_PREFIX, is_planned, without_planned
from rra.domain.rules.utilization import proposable, proposed, unchecked
from rra.settings import Settings
from tests import outcomes_c6caa599 as old

CFG = feature_config(Settings(_env_file=None), "outcomes", OutcomesSettings)
FORMS = build_forms()
PROPOSAL = FORMS[rules.PROPOSAL_FORM]
LINE = f"{APPLIED_PREFIX} 특허 「배수 장치」"


def content(*, chosen=("patent-1",), more=("facility-1", "manual-1"), checked=()):
    return OutcomesContent(
        candidates=[
            Candidate(id="patent-1", branch="patent", title="배수 장치"),
            Candidate(id="paper-1", branch="paper", title="배수 연구"),
        ],
        chosen=list(chosen),
        more=[
            KindCandidate(id="manual-1", kind="manual", kind_label="매뉴얼·지침", title="점검 책"),
            KindCandidate(id="facility-1", kind="facility", kind_label="설비", title="배수 개선"),
            KindCandidate(id="gone-1", kind="gone", kind_label="없앤 종류", title="옛것"),
        ],
        more_chosen=list(more),
        checked=list(checked),
    )


def keys(rows):
    return [r.key for r in rows]


def test_rows_follow_the_form_order_and_say_which_outcome():
    rows = checks.check_rows(CFG, content(), ["manual", "commercialization"])
    assert keys(rows) == ["facility_method", "rolling_stock", "manual", "other"]  # 마·바·아·자
    by = {r.key: r for r in rows}
    assert by["manual"].because == ("매뉴얼·지침 「점검 책」",) and by["manual"].checked
    assert by["other"].because == ("특허 「배수 장치」",) and not by["other"].checked
    assert by["facility_method"].label == UTILIZATION["facility_method"]
    # 고르지 않은 논문은 까닭에 없다, 설정에서 뺀 종류는 제안이 없다
    assert "배수 연구" not in str(rows)
    assert checks.check_rows(CFG, content(chosen=(), more=("gone-1",)), []) == []
    assert checks.check_rows(CFG, content(chosen=(), more=()), ["manual"]) == []


def test_two_outcomes_share_one_row():
    (row,) = checks.check_rows(CFG, content(chosen=("patent-1", "paper-1"), more=()), [])
    assert row.key == "other" and row.because == ("특허 「배수 장치」", "논문 「배수 연구」")


def test_commercialization_is_never_suggested_for_any_kind():
    for kind in CFG.kinds:
        assert "commercialization" not in kind.checks


def test_only_suggested_keys_can_be_picked():
    rows = checks.check_rows(CFG, content(), [])
    assert checks.picked_keys(rows, ["manual", "facility_method", "manual"]) == [
        "facility_method",
        "manual",
    ]
    for bad in (["commercialization"], ["manual", "regulation"], []):
        with pytest.raises(rules.OutcomesInputError):
            checks.picked_keys(rows, bad)


def test_merge_keeps_everything_already_checked():
    assert checks.merged(["commercialization", "manual"], ["facility_method"]) == [
        "facility_method",
        "manual",
        "commercialization",
    ]
    assert checks.merged(["옛값", "manual"], []) == ["manual", "옛값"]


def test_left_over_only_for_what_was_checked_here_and_still_is():
    rec = [
        CheckRecord(target="plan", id="d-1", keys=["manual", "facility_method"]),
        CheckRecord(target="proposal", id="r-1", keys=["regulation"]),
    ]
    c = content(more=(), checked=rec)  # 매뉴얼·설비를 뺐다
    assert checks.left_over(CFG, c, "plan", "d-1", ["manual", "software"]) == ["manual"]
    assert checks.left_over(CFG, c, "plan", "d-1", []) == []
    assert checks.left_over(CFG, c, "plan", "d-2", ["manual"]) == []
    assert checks.left_over(CFG, c, "proposal", "d-1", ["manual"]) == []
    assert checks.left_over(CFG, content(checked=rec), "plan", "d-1", ["manual"]) == []


def test_lines_for_every_chosen_kind_and_missing_once():
    effect, use = checks.chosen_lines(CFG, content())
    assert effect[0] == LINE and use[0] == f"{LINE} 출원 검토"
    assert len(effect) == len(use) == 3 and all(is_planned(x) for x in [*effect, *use])
    assert "점검 책" in effect[1] and "배수 연구" not in " ".join(effect)
    have = ["본문.", "  예상 성과(안):  특허 「배수 장치」 "]
    assert checks.missing_lines(have, effect) == effect[1:]
    assert checks.missing_lines([], [LINE, LINE]) == [LINE]


def test_plan_merge_looks_at_every_cell():
    lines = {rules.EFFECT_KEY: [LINE], rules.USE_KEY: [f"{LINE} 출원 검토"]}
    carried = {"utilization_plan": [f"{LINE} 출원 검토"], "effect_technical": [LINE]}
    assert rules.merge_plan_values(carried, lines) == (carried, 0)


@pytest.mark.parametrize(
    ("status", "legacy", "want"),
    [
        ("drafted", False, None),
        ("editing", False, None),
        ("final_reviewed", False, None),
        ("done", False, None),  # 옛 이름
        ("finalized", False, checks.FINALIZED),
        ("final_reviewing", False, checks.UNDER_REVIEW),
        ("draft_reviewing", False, checks.UNDER_REVIEW),
        ("running", False, checks.NOT_WRITTEN),
        ("failed", False, checks.NOT_WRITTEN),
        ("drafted", True, checks.OLD_FORM),
    ],
)
def test_proposal_block(status, legacy, want):
    assert checks.proposal_block(status, legacy=legacy) == want


def test_body_block_when_a_target_section_is_empty():
    full = {"expected_technology": ["글"], "utilization": ["글"]}
    assert checks.body_block(full, {}) is None
    msg = checks.body_block({**full, "utilization": []}, {"utilization": "4 활용계획"})
    assert "'4 활용계획'" in msg


def test_broken_records_do_not_break_the_document_and_the_old_code_ignores_them():
    raw = content().model_dump(mode="json")
    raw["checked"] = [{"target": "plan", "id": "d-1", "keys": ["manual"]}, {"target": "x"}, 3]
    now = rules.read_content(raw)
    assert [r.id for r in now.checked] == ["d-1"] and len(now.candidates) == 2
    before = old.read_content(raw)  # 직전 운영 버전의 파서
    assert [c.id for c in before.candidates] == ["patent-1", "paper-1"]
    assert before.chosen == ["patent-1"]


def test_records_are_kept_by_the_shared_save_rule():
    current = content(checked=[CheckRecord(target="plan", id="d-1", keys=["manual"])])
    saved = rules.guard_content(current.model_dump(mode="json"), {"chosen": [], "checked": []})
    assert saved["checked"][0]["keys"] == ["manual"]


# ── "차"는 AI 가 제안하지 않는다 ───────────────────────────
def test_commercialization_is_dropped_from_ai_proposals_only():
    assert proposed("utilization", ["software", "commercialization"]) == ["software"]
    assert proposed("task_type", ["applied"]) == ["applied"]
    assert "commercialization" not in proposable("utilization", UTILIZATION)
    assert len(proposable("utilization", UTILIZATION)) == 9
    assert unchecked("utilization", {}) and unchecked("utilization", {"utilization": []})
    assert not unchecked("utilization", {"utilization": ["commercialization"]})


# ── 넣은 줄은 다른 기능의 근거가 아니다 ─────────────────────
def test_planned_lines_are_not_evidence_elsewhere():
    key = "expected_technology"
    section = PROPOSAL.section(key)
    value = ["감지 기술을 확보한다.", LINE]
    assert without_planned(value) == value[:1]
    assert slides.item_lines(section, value) == value[:1]
    assert promo_stages._lines(section, value, None) == value[:1]
    assert plans._texts({"a": [LINE, "글"], "b": LINE}) == ["글"]
    (basis,) = patents.basis_from_values(PROPOSAL, {key: value}, [key], chars=500)
    assert basis.text == value[0]
    assert patents.basis_from_values(PROPOSAL, {key: [LINE]}, [key], chars=500) == []


# ── 공유 본문은 고른 것만 ──────────────────────────────────
def test_share_body_has_only_what_was_chosen():
    items = share_items(content(more=("manual-1",)).model_dump(mode="json"))
    assert [(i.key, i.title) for i in items] == [("patent", "특허"), ("manual", "매뉴얼·지침")]
    text = " ".join(i.text for i in items)
    assert "배수 장치" in text and "점검 책" in text
    assert not any(t in text for t in ("배수 연구", "배수 개선", "옛것"))
    # 설정에서 없앤 종류도 받을 때의 이름으로 읽는다
    (gone,) = share_items(content(chosen=(), more=("gone-1",)).model_dump(mode="json"))
    assert gone.title == "없앤 종류" and "옛것" in gone.text


def test_share_body_when_nothing_is_chosen():
    for raw in (content(chosen=(), more=()).model_dump(mode="json"), {}, None, {"candidates": 3}):
        (only,) = share_items(raw)
        assert only.text == "고른 성과 없음"
