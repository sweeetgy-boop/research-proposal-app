"""처음 상태로 되돌리기 규칙 (ADR 0112) — 상태 × 되돌리기, 되돌린 적 있는 요약문은 채우기가 고른
것만 채움, 고른 채움·손으로 켜고 끈 뒤 기록 지움, 멱등. 순수 함수만, 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.domain.models.promo_disclosure import AlioRef, DisclosureEvidence
from rra.domain.rules import promo as R
from rra.domain.rules import promo_disclosure as D
from tests.fakes_promo_disclosure import DAY, TODAY, alio_summary, catalog_row, own

REF = AlioRef(kind="summary", id="alio:sum-1", year=2024, basis="period")
ALIO_ON = DisclosureEvidence(source="alio", status="open", alio=REF, at="2026-12-20")
LOCKED = DisclosureEvidence(source="alio", status="closed", alio=REF, at="2026-12-20")
ADMIN_ON = DisclosureEvidence(source="admin", status="open", at="2026-12-20")
ADMIN_OFF = DisclosureEvidence(source="admin", status="closed", at="2026-12-20")
ADMIN_OFF_ALIO = DisclosureEvidence(source="admin", status="closed", alio=REF, at="2026-12-20")
SINCE = "2026-12-20"
EARLIER = "2026-12-01"  # 전에 되돌린 날

# (이름, 켬 목록의 날짜, 근거 기록) — 처음 상태가 아닌 모든 상태
STATES = [
    ("관리자가 켬", SINCE, ADMIN_ON),
    ("관리자가 켬(근거 없음 — 이 기능 전에 켠 것)", SINCE, None),
    ("알리오로 켬", SINCE, ALIO_ON),
    ("관리자가 끔", None, ADMIN_OFF),
    ("관리자가 끔(알리오에서는 공개)", None, ADMIN_OFF_ALIO),
    ("직전 버전에서 끔(켠 기록만 남음)", None, ALIO_ON),
    ("잠김(알리오 비공개)", None, LOCKED),
    ("잠겼는데 켬 목록에 남음(옛 코드에서 손으로 켬)", SINCE, LOCKED),
]


def items_of(*docs):
    return [item for d in docs if (item := D.summary_item(d)) is not None]


def apply(plan, on, evidence, marks):
    """계획을 반영한 뒤의 (켬 목록, 근거 기록, 되돌린 기록) — 유스케이스가 하는 일과 같다."""
    on = {**on, **dict.fromkeys(plan.turn_on, DAY)}
    for doc_id in plan.turn_off:
        on.pop(doc_id, None)
    marks = {k: v for k, v in marks.items() if k not in plan.reset_done}
    return on, {**evidence, **plan.evidence}, marks


# ── 상태 × 되돌리기 ───────────────────────────────────────
@pytest.mark.parametrize(("name", "since", "evidence"), STATES, ids=[s[0] for s in STATES])
@pytest.mark.parametrize("mark", [None, EARLIER])
def test_reset_from_any_state_goes_to_the_initial_state(name, since, evidence, mark):
    step = D.reset_step(since, evidence, mark, DAY)
    assert step.changed is True
    assert step.drop_on is (since is not None)
    assert step.drop_evidence is (evidence is not None)
    assert step.mark == DAY  # 되돌린 기록은 오늘 날짜(전에 되돌린 날을 덮는다)
    # 되돌린 뒤: 켬 목록·근거 기록에서 지워졌다 → 처음 상태(기본 제외·출처 없음·잠금 없음)
    after = D.row_state(None, None, step.mark)
    assert (after.on, after.source, after.locked) == (False, None, False)
    assert after.reset_at == DAY and after.note == D.NOTE_RESET.format(day=DAY)
    assert not D.is_locked(None) and not D.held_off(None, None)


def test_reset_of_an_initial_row_changes_nothing_and_adds_no_mark():
    assert D.reset_step(None, None, None, DAY) == D.ResetStep(False, False, False, None)
    # 이미 되돌린 요약문을 다시 되돌려도 그대로다(날짜도 처음 되돌린 날 그대로) — 멱등
    assert D.reset_step(None, None, EARLIER, DAY) == D.ResetStep(False, False, False, EARLIER)
    assert D.row_state(None, None) == D.RowState(False, None, False, None)
    assert D.row_state(None, None, None).reset_at is None


@pytest.mark.parametrize(("name", "since", "evidence"), STATES, ids=[s[0] for s in STATES])
def test_a_mark_counts_only_while_the_row_is_still_initial(name, since, evidence):
    """되돌린 기록이 남아 있어도 지금 처음 상태가 아니면(손으로 켜거나 끔·골라 채움·되돌린 옛 코드가
    채움) 세지 않는다 — 줄의 상태는 기록이 없을 때와 같다."""
    assert D.reset_since(since, evidence, EARLIER) is None
    assert D.row_state(since, evidence, EARLIER) == D.row_state(since, evidence)
    assert D.reset_since(None, None, EARLIER) == EARLIER
    assert D.reset_since(None, None, None) is None and D.reset_since(None, None, "") is None


def test_reset_does_not_open_the_summary_in_the_final_stage_list():
    """잠금이 풀려도 켜지는 것이 아니다 — 켬 목록·잠금 목록 어디에도 없으면 기본 제외."""
    doc = own(1, "지어낸 과제 하나")
    assert R.ineligible(doc, TODAY, frozenset(), frozenset({doc.doc_id})) == "closed_original"
    assert R.ineligible(doc, TODAY, frozenset({doc.doc_id}), frozenset()) is None
    # 되돌린 뒤의 두 목록(둘 다 비었다)
    assert R.ineligible(doc, TODAY, frozenset(), frozenset()) == "unknown_disclosure"
    assert D.locked_ids({}) == frozenset()


# ── 채우기: 되돌린 적 있는 것은 고른 것만 ─────────────────────
def scene():
    summaries = [own(1, "지어낸 과제 하나"), own(2, "지어낸 과제 둘"), own(3, "지어낸 과제 셋")]
    items = [
        # 셋 다 연구기간 끝 연도로 맞는다(되돌린 적이 없으면 그냥 채워지는 줄)
        *items_of(
            alio_summary(1, "지어낸 과제 하나"),
            alio_summary(2, "지어낸 과제 둘", status="비공개"),
            alio_summary(3, "지어낸 과제 셋"),
        ),
    ]
    targets = [d.doc_id for d in summaries]
    return targets, D.match_all(summaries, items)


def test_fill_holds_reset_rows_until_picked_even_when_matched_by_research_year():
    targets, matches = scene()
    assert not any(D.by_published(matches[t]) for t in targets)  # 공시 연도 기준이 아니다
    marks = {"alio:own-1": EARLIER, "alio:own-2": EARLIER}
    plan = D.plan_fill(targets, matches, {}, {}, DAY, reset=frozenset(marks))
    # 되돌린 적 없는 own-3 만 그냥 채운다. 공개(own-1)도 비공개(own-2)도 고르기 전에는 그대로
    assert plan.turn_on == ("alio:own-3",) and plan.new_locks == () and plan.turn_off == ()
    assert set(plan.evidence) == {"alio:own-3"}
    assert plan.pending == ("alio:own-1", "alio:own-2")
    assert plan.reset_pending == ("alio:own-1", "alio:own-2") and plan.reset_done == ()
    assert D.open_action("alio:own-1", plan) == D.ACTION_PICK_ON
    assert D.closed_action("alio:own-2", plan) == D.ACTION_PICK_LOCK
    assert D.fill_counts(plan)["awaiting_pick"] == 2
    notice = D.fill_notice(plan, applied=False)
    assert "처음 상태로 되돌린 적이 있어 골라야 채우는 것 2건" in notice
    assert "공시 연도 기준" not in notice
    # 다시 불러도 같다(고르지 않으면 계속 남는다)
    assert D.plan_fill(targets, matches, {}, {}, DAY, reset=frozenset(marks)) == plan


def test_picked_reset_rows_are_filled_and_their_marks_dropped():
    targets, matches = scene()
    marks = {"alio:own-1": EARLIER, "alio:own-2": EARLIER}
    first = D.plan_fill(
        targets, matches, {}, {}, DAY, chosen={"alio:own-2"}, reset=frozenset(marks)
    )
    assert first.new_locks == ("alio:own-2",) and first.reset_done == ("alio:own-2",)
    assert first.pending == ("alio:own-1",) and first.reset_pending == ("alio:own-1",)
    assert first.evidence["alio:own-2"].status == "closed"
    on, evidence, marks = apply(first, {}, {}, marks)
    assert marks == {"alio:own-1": EARLIER}  # 골라 채운 것의 기록만 지웠다
    assert D.row_state(on.get("alio:own-2"), evidence["alio:own-2"], None).locked
    # 반영한 뒤 고르지 않고 다시 — 잠근 것은 그대로, 남은 것은 계속 고를 것
    again = D.plan_fill(targets, matches, on, evidence, DAY, reset=frozenset(marks))
    assert not again.changes and again.pending == ("alio:own-1",) and again.reset_done == ()
    # 나머지도 고른다(공개 쪽)
    second = D.plan_fill(
        targets, matches, on, evidence, DAY, chosen={"alio:own-1"}, reset=frozenset(marks)
    )
    assert second.turn_on == ("alio:own-1",) and second.reset_done == ("alio:own-1",)
    on, evidence, marks = apply(second, on, evidence, marks)
    assert marks == {}
    done = D.plan_fill(targets, matches, on, evidence, DAY, reset=frozenset(marks))
    assert not done.changes and done.pending == () and done.reset_pending == ()


def test_reset_row_matched_by_publication_year_is_one_pick_not_two():
    summaries = [own(1, "지어낸 과제 하나"), own(2, "지어낸 과제 둘")]
    items = [
        catalog_row("F-1", "지어낸 과제 하나", year=2025),  # 공시 연도 기준 + 되돌린 적 있음
        catalog_row("F-2", "지어낸 과제 둘", year=2025),  # 공시 연도 기준만
    ]
    targets = [d.doc_id for d in summaries]
    matches = D.match_all(summaries, items)
    plan = D.plan_fill(targets, matches, {}, {}, DAY, reset={"alio:own-1"})
    assert plan.pending == ("alio:own-1", "alio:own-2")
    assert plan.reset_pending == ("alio:own-1",)
    notice = D.fill_notice(plan, applied=False)
    assert "공시 연도 기준이라 골라야 채우는 것 1건" in notice
    assert "처음 상태로 되돌린 적이 있어 골라야 채우는 것 1건" in notice
    picked = D.plan_fill(targets, matches, {}, {}, DAY, chosen={"alio:own-1"}, reset={"alio:own-1"})
    assert picked.turn_on == ("alio:own-1",) and picked.reset_done == ("alio:own-1",)


def test_unmatched_reset_row_keeps_its_mark_and_nothing_is_pending():
    summaries = [own(1, "지어낸 과제 하나")]
    targets = ["alio:own-1"]
    plan = D.plan_fill(targets, D.match_all(summaries, []), {}, {}, DAY, reset={"alio:own-1"})
    assert not plan.changes and plan.pending == () and plan.reset_pending == ()
    assert plan.reset_done == () and plan.unmatched == ("alio:own-1",)


@pytest.mark.parametrize(("name", "since", "evidence"), STATES, ids=[s[0] for s in STATES])
def test_a_stale_mark_does_not_change_the_fill_plan(name, since, evidence):
    """되돌린 기록이 남았는데 지금은 처음 상태가 아닌 요약문 — 채우기 계획은 기록이 없을 때와
    같다(고른 것만 채우는 줄로 바뀌지 않는다)."""
    targets, matches = scene()
    on = {"alio:own-1": since} if since else {}
    ev = {"alio:own-1": evidence} if evidence else {}
    with_mark = D.plan_fill(targets, matches, on, ev, DAY, reset={"alio:own-1"})
    without = D.plan_fill(targets, matches, on, ev, DAY)
    assert with_mark == without
    assert "alio:own-1" not in with_mark.reset_pending + with_mark.reset_done


# ── 손으로 켜고 끈 뒤 ──────────────────────────────────────
def test_turning_a_reset_row_on_or_off_by_hand_wins_and_the_mark_goes():
    assert D.manual_clears_reset(EARLIER) is True and D.manual_clears_reset(None) is False
    # 켜기: 관리자가 켬
    on = D.manual_evidence(True, None, None, DAY, reset=True)
    assert (on.source, on.status, on.at) == ("admin", "open", DAY)
    # 끄기: 되돌린 요약문은 '관리자가 끔'으로 남는다 — 기록을 지운 뒤 채우기가 한 번에 켜지 않게
    off = D.manual_evidence(False, None, None, DAY, reset=True)
    assert (off.source, off.status, off.alio, off.at) == ("admin", "closed", None, DAY)
    assert D.held_off(None, off) and D.row_state(None, off).note == D.NOTE_ADMIN_OFF
    targets, matches = scene()
    plan = D.plan_fill(targets, matches, {}, {"alio:own-1": off}, DAY)  # 기록은 지워졌다
    assert "alio:own-1" in plan.kept_off and "alio:own-1" not in plan.turn_on
    # 되돌린 적 없는 처음 상태를 끄는 것은 종전 그대로(기록을 남기지 않는다)
    assert D.manual_evidence(False, None, None, DAY) is None
    assert D.manual_evidence(False, None, None, DAY, reset=False) is None


# ── 결과 문구 ─────────────────────────────────────────────
def test_reset_notice_counts_only():
    assert D.reset_notice(2, 0, {"not_unknown": 0, "missing": 0}) == (
        "2건을 처음 상태(기본 제외)로 되돌렸습니다. 알리오 자료로 채울 때는 다시 골라야 채워집니다."
    )
    assert D.reset_notice(0, 1, {}) == (
        "처음 상태로 되돌린 요약문이 없습니다. 이미 처음 상태인 것 1건."
    )
    assert D.reset_notice(1, 1, {"not_unknown": 2, "missing": 1, "locked": 9}) == (
        "1건을 처음 상태(기본 제외)로 되돌렸습니다. 알리오 자료로 채울 때는 다시 골라야 "
        "채워집니다. 이미 처음 상태인 것 1건. 건너뛴 것 — 이 목록의 요약문이 아님 2건, "
        "없는 요약문 1건."
    )
