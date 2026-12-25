"""고른 예상 성과(안) → 실용화 계획 체크 제안·본문 줄 (ADR 0123). 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.composition import build_forms
from rra.config_loader import feature_config
from rra.domain.models.outcome_kinds import KindCandidate
from rra.domain.models.outcomes import (
    AppliedRecord,
    Candidate,
    CheckRecord,
    OutcomesContent,
    OutcomesSettings,
    ProposalRecord,
)
from rra.domain.models.selection import UTILIZATION
from rra.domain.rules import outcome_checks as checks
from rra.domain.rules import outcomes as rules
from rra.domain.rules import patents, plans, promo_stages, slides
from rra.domain.rules.outcomes_share import share_items, shared_content
from rra.domain.rules.planned_lines import (
    APPLIED_PREFIX,
    drop_planned,
    is_planned,
    without_planned,
)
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
    msg = checks.body_block({"utilization": ["글"]}, {"expected_technology": "3 기대효과"})
    assert "'3 기대효과'" in msg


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


@pytest.mark.parametrize("first", [LINE, f"  {LINE}  "])
def test_only_the_planned_line_of_a_long_text_is_dropped(first):
    """사용자가 여러 줄로 쓴 글의 첫 줄이 그 말로 시작해도 나머지 줄은 근거로 남는다."""
    key = "expected_technology"
    section = PROPOSAL.section(key)
    long = f"{first}\n감지 기술을 확보한다.\n점검 시간을 줄인다."
    rest = "감지 기술을 확보한다.\n점검 시간을 줄인다."
    assert plans._texts(long) == [rest] and plans._texts({"a": [long]}) == [rest]
    assert without_planned([long, LINE]) == [rest]
    assert drop_planned({"a": long, "n": 3}) == {"a": rest, "n": 3}
    assert drop_planned("글\n") == "글\n" and without_planned(["", 3]) == ["", 3]
    flat = rest.replace("\n", " ")
    assert slides.item_lines(section, [long]) == [flat]
    assert promo_stages._lines(section, [long], None) == rest.splitlines()
    (basis,) = patents.basis_from_values(PROPOSAL, {key: [long]}, [key], chars=500)
    assert basis.text == flat
    (basis,) = rules.basis_from_values(PROPOSAL, {key: [long]}, [key], chars=500)
    assert basis.text == flat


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


def rich():
    """남기지 않을 칸까지 모두 채운 문서 — 앞으로 더해질 칸도 하나."""
    c = content(more=("manual-1",), checked=[CheckRecord(target="plan", id="d-7", keys=["manual"])])
    raw = c.model_dump(mode="json")
    raw["source"] = {"origin": "run", "run_id": "비밀번호", "plan_doc_id": "d-8", "title": "과제"}
    raw["basis"] = [{"key": "goal", "title": "목적", "text": "공유하지 않은 제안 글"}]
    raw["search"] = {"queries": ["비밀 검색어"], "searched_at": "2026", "found": {"patent": 7}}
    raw["dropped"] = {"similar": 3}
    raw["asked"] = [{"key": "software", "label": "물은 종류", "ok": True}]
    raw["field_guess"] = {"field": "management", "why": "짐작한 까닭"}
    raw["applied"] = [{"plan_doc_id": "d-9", "plan_version": 2, "ids": ["patent-1"]}]
    raw["applied_proposals"] = [{"run_id": "비밀번호", "version": 2, "ids": ["patent-1"]}]
    raw["candidates"][0]["quote"] = "공유하지 않은 구절"
    raw["새 칸"] = "나중에 더해질 것"
    return raw


def test_shared_content_keeps_named_fields_of_chosen_outcomes_only():
    out = shared_content(rich())
    assert set(out) == {"source", "candidates", "chosen", "more", "more_chosen"}
    assert out["source"] == {"origin": "run", "title": "과제"}
    assert [c["id"] for c in out["candidates"]] == out["chosen"] == ["patent-1"]
    assert [c["id"] for c in out["more"]] == out["more_chosen"] == ["manual-1"]
    for hidden in ("비밀", "공유하지 않은", "배수 연구", "배수 개선", "옛것", "d-7", "d-8", "d-9"):
        assert hidden not in str(out), hidden
    assert "나중에" not in str(out) and "짐작" not in str(out) and "물은 종류" not in str(out)
    # 공유 화면의 항목은 거른 내용으로 만들어도 같다, 두 번 걸러도 같다
    assert share_items(out) == share_items(rich()) and shared_content(out) == out
    empty = shared_content(None)
    assert empty["candidates"] == empty["chosen"] == empty["more"] == []


# ── 전에 넣은 성과의 줄이 지금 글에 없을 때 ────────────────
def test_edited_line_is_not_put_in_again_unless_asked():
    c = content(chosen=("patent-1", "paper-1"), more=())
    first = checks.to_insert(CFG, c, ["본문."], [])
    assert first.count == 4 and first.ids == ("patent-1", "paper-1") and first.held == ()
    edited = [*first.effect[1:], *first.use, "예상 성과(안): 배수 장치 특허(고친 말)"]
    now = checks.to_insert(CFG, c, edited, ["patent-1", "paper-1"])
    assert now.count == 0 and now.held == ("특허 「배수 장치」",)
    again = checks.to_insert(CFG, c, edited, ["patent-1", "paper-1"], again=True)
    assert again.effect == (first.effect[0],) and again.use == () and again.held == ()
    # 새로 고른 것은 그대로 들어간다
    mixed = checks.to_insert(CFG, c, edited, ["patent-1"])
    assert mixed.count == 0 and mixed.held == ("특허 「배수 장치」",)
    fresh = checks.to_insert(CFG, c, [], ["patent-1"])
    assert fresh.ids == ("paper-1",) and fresh.count == 2 and len(fresh.held) == 1


def test_insert_records_belong_to_one_document():
    c = content().model_copy(
        update={
            "applied": [AppliedRecord(plan_doc_id="d-1", plan_version=1, ids=["patent-1"])],
            "applied_proposals": [ProposalRecord(run_id="r-1", version=2, ids=["manual-1"])],
        }
    )
    assert checks.inserted_in_plan(c, "d-1", {}) == {"patent-1"}
    assert checks.inserted_in_proposal(c, "r-1") == {"manual-1"}
    assert checks.inserted_in_plan(c, "d-2", None) == checks.inserted_in_proposal(c, "d-1") == set()


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        # 이어받은 뒤에 제안서에 넣은 것(5판)은 계획서에 온 적이 없다
        ({"origin": "run", "run_id": "r-1", "version": 3}, {"patent-1", "manual-1"}),
        ({"origin": "run", "run_id": "r-1", "version": 2}, {"patent-1", "manual-1"}),
        ({"origin": "run", "run_id": "r-1", "version": 5}, {"patent-1", "manual-1", "paper-1"}),
        ({"origin": "run", "run_id": "r-1", "version": 1}, {"patent-1"}),
        ({"origin": "run", "run_id": "r-1"}, {"patent-1", "manual-1", "paper-1"}),  # 버전 모름
        ({"origin": "run", "run_id": "r-1", "version": True}, {"patent-1", "manual-1", "paper-1"}),
        ({"origin": "run", "run_id": "r-9", "version": 9}, {"patent-1"}),  # 다른 제안서
        ({"origin": "plan", "run_id": "r-1", "version": 3}, {"patent-1"}),
        ("r-1", {"patent-1"}),
        (None, {"patent-1"}),
    ],
)
def test_a_plan_also_knows_what_its_proposal_had(source, expected):
    c = content().model_copy(
        update={
            "applied": [AppliedRecord(plan_doc_id="d-1", plan_version=1, ids=["patent-1"])],
            "applied_proposals": [
                ProposalRecord(run_id="r-1", version=2, ids=["manual-1"]),
                ProposalRecord(run_id="r-1", version=5, ids=["paper-1"]),
            ],
        }
    )
    assert checks.inserted_in_plan(c, "d-1", {"source": source}) == expected


def test_records_are_appended_and_only_the_last_forty_stay():
    rows = [CheckRecord(target="plan", id=f"d-{i}", keys=["manual"]) for i in range(40)]
    new = CheckRecord(target="proposal", id="r-1", keys=["other"])
    out = checks.with_record(rows, new)
    assert len(out) == 40 and out[0]["id"] == "d-1" and out[-1]["id"] == "r-1"
    assert [r["id"] for r in checks.with_record(rows[:1], new)] == ["d-0", "r-1"]


def test_proposal_records_do_not_break_the_old_parser_or_the_document():
    raw = content().model_dump(mode="json")
    raw["applied_proposals"] = [{"run_id": "r-1", "version": 2, "ids": ["patent-1"]}, {"x": 1}]
    assert [r.run_id for r in rules.read_content(raw).applied_proposals] == ["r-1"]
    assert [c.id for c in old.read_content(raw).candidates] == ["patent-1", "paper-1"]
