"""원문공개 확인 채우기 규칙 (ADR 0107) — 과제명·연도로 맞추기, 채우기 계획(멱등·손으로 한 것 보존),
목록 한 줄의 상태, 고르기 규칙의 잠금. 순수 함수만, 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.domain.models.promo_disclosure import AlioRef, DisclosureEvidence
from rra.domain.rules import promo as R
from rra.domain.rules import promo_disclosure as D
from tests.fakes_promo_disclosure import DAY, TODAY, alio_summary, catalog_row, own

TITLE = "지어낸 선로 배수 점검 방법 연구"


def items_of(*docs):
    return [item for d in docs if (item := D.summary_item(d)) is not None]


def one(summaries, items, doc_id="alio:own-1"):
    return D.match_all(summaries, items)[doc_id]


# ── 정규화 ────────────────────────────────────────────────
@pytest.mark.parametrize(
    "other",
    [
        "지어낸 선로 배수 점검 방법 연구",
        "지어낸  선로배수 점검방법 연구 ",  # 공백
        "지어낸 선로 배수 점검 방법 연구.",  # 문장부호
        "「지어낸 선로·배수 점검 방법 연구」",
        "지어낸　선로　배수　점검　방법　연구",  # 전각 공백
    ],
)
def test_title_key_ignores_only_spaces_punctuation_width_and_case(other):
    assert D.title_key(other) == D.title_key(TITLE)


def test_title_key_keeps_every_word():
    assert D.title_key("ＡＩ 기반 Track 점검(Ⅱ)") == D.title_key("ai 기반 track 점검 (II)")
    for different in (
        "지어낸 선로 배수 점검 방법",  # '연구' 꼬리말을 지우지 않는다
        "지어낸 선로 배수 점검 방법에 관한 연구",
        "지어낸 선로 배수 점검 방법 연구 (2단계)",  # 괄호 속 부제를 지우지 않는다
        "지어낸 선로 배수 점검 방법 연구 2",
    ):
        assert D.title_key(different) != D.title_key(TITLE), different
    assert D.title_key(" ·-() ") == "" and D.title_key(None) == ""


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("공개", "open"),
        (" 공 개 ", "open"),
        ("전체공개", "open"),
        ("비공개", "closed"),
        ("비공개(정보공개법 제9조)", "closed"),
        ("부분공개", None),  # 추측하지 않는다
        ("Y", None),
        ("", None),
        (None, None),
        (3, None),
    ],
)
def test_read_status(text, want):
    assert D.read_status(text) == want


# ── 알리오 항목 ────────────────────────────────────────────
def test_summary_item_is_only_an_alio_summary_with_a_disclosure_field():
    item = D.summary_item(alio_summary(1, TITLE, status="비공개", number="A-2024-7"))
    assert (item.kind, item.id, item.number) == ("summary", "alio:A-2024-7", "A-2024-7")
    assert (item.year, item.year_basis, item.status) == (2024, "period", "closed")
    assert D.summary_item(own(1, TITLE)) is None  # 사내 공시완료 폴더의 요약문은 상대가 아니다
    full = alio_summary(2, TITLE).model_copy(update={"raw": {"fmt": "pdf"}})
    assert D.summary_item(full) is None  # 공개 여부 칸 자체가 없는 문서(원문 파일 적재)
    dated = D.summary_item(alio_summary(3, TITLE, end=None, published=2025))
    assert (dated.year, dated.year_basis) == (2025, "published")
    assert D.summary_item(alio_summary(4, TITLE, end=None)).year is None


def test_catalog_item_and_merge_by_public_number():
    row = catalog_row("A-2024-7", TITLE, year=2025, status="공개")
    assert (row.kind, row.id, row.number, row.year, row.year_basis) == (
        "catalog",
        "A-2024-7",
        "A-2024-7",
        2025,
        "published",
    )
    same = D.summary_item(alio_summary(1, TITLE, end=2024, status=None, number="A-2024-7"))
    merged = D.merge_items([row, same])
    assert len(merged) == 1  # 같은 공시 — 하나로
    assert (merged[0].kind, merged[0].year, merged[0].year_basis) == ("summary", 2024, "period")
    assert merged[0].status == "open" and not merged[0].conflict  # 읽힌 값이 하나
    clash = D.summary_item(alio_summary(1, TITLE, status="비공개", number="A-2024-7"))
    merged = D.merge_items([row, clash])
    assert merged[0].conflict and merged[0].status is None
    assert D.usable_count(merged) == 0
    assert D.usable_count(D.merge_items([row, catalog_row("B-1", "다른 과제", status="")])) == 1


# ── 맞추기 표 ─────────────────────────────────────────────
def test_exact_title_and_year_matches_open_and_closed():
    me = [own(1, TITLE)]
    got = one(me, items_of(alio_summary(1, TITLE)))
    assert (got.result, got.reason, got.candidates) == ("matched_open", "matched", 1)
    assert got.item.id == "alio:sum-1"
    got = one(me, items_of(alio_summary(1, TITLE, status="비공개")))
    assert got.result == "matched_closed"
    got = one(me, [catalog_row("A-1", "지어낸 선로배수 점검방법 연구.")])  # 공백·문장부호 차이
    assert got.result == "matched_open" and got.item.kind == "catalog"


@pytest.mark.parametrize(
    ("summaries", "items", "result", "reason"),
    [
        # 연도 다름
        ([own(1, TITLE, end=2024)], [alio_summary(1, TITLE, end=2023)], "none", "no_item"),
        # 요약문에 연도가 없다
        ([own(1, TITLE, end=None)], [alio_summary(1, TITLE)], "none", "no_year"),
        # 알리오 항목에 연도가 없다
        ([own(1, TITLE)], [alio_summary(1, TITLE, end=None)], "none", "no_item"),
        # 제목이 조금 다르다(꼬리말)
        ([own(1, TITLE)], [alio_summary(1, TITLE + " 보고서")], "none", "no_item"),
        # 제목이 비었다
        ([own(1, " · ")], [alio_summary(1, " · ")], "none", "no_title"),
        # 제목·연도가 같은 요약문이 둘
        (
            [own(1, TITLE), own(2, TITLE + ".")],
            [alio_summary(1, TITLE)],
            "ambiguous",
            "many_summaries",
        ),
        # 제목·연도가 같은 알리오 항목이 둘
        (
            [own(1, TITLE)],
            [alio_summary(1, TITLE), alio_summary(2, TITLE, status="비공개")],
            "ambiguous",
            "many_items",
        ),
        # 같은 공개 여부여도 항목이 둘이면 맞추지 않는다
        (
            [own(1, TITLE)],
            [alio_summary(1, TITLE), alio_summary(2, TITLE)],
            "ambiguous",
            "many_items",
        ),
        # 공개 여부가 읽히지 않는 항목 하나
        ([own(1, TITLE)], [alio_summary(1, TITLE, status="부분공개")], "none", "no_status"),
        # 다른 기관의 같은 제목
        ([own(1, TITLE)], [alio_summary(1, TITLE, orgs=("krri",))], "none", "no_item"),
    ],
)
def test_match_table(summaries, items, result, reason):
    got = one(summaries, items_of(*items))
    assert (got.result, got.reason) == (result, reason)


def test_same_notice_with_clashing_statuses_is_not_matched():
    me = [own(1, TITLE)]
    clash = [
        catalog_row("A-2024-7", TITLE, status="공개"),
        *items_of(alio_summary(1, TITLE, status="비공개", number="A-2024-7")),
    ]
    got = one(me, clash)
    assert (got.result, got.reason) == ("ambiguous", "conflict")


def test_year_uses_the_alio_period_before_its_publication_year():
    # 알리오 항목: 연구기간 끝 2023, 공시 2024 — 끝 연도가 2024 인 요약문과 맞지 않는다
    item = items_of(alio_summary(1, TITLE, end=2023, published=2024))
    assert one([own(1, TITLE, end=2024)], item).result == "none"
    assert one([own(1, TITLE, end=2023)], item).result == "matched_open"
    # 연구기간이 없는 목록 행은 공시 연도로 견준다
    assert one([own(1, TITLE, end=2024)], [catalog_row("A-1", TITLE, year=2024)]).result == (
        "matched_open"
    )
    assert one([own(1, TITLE, end=2024)], [catalog_row("A-1", TITLE, year=2025)]).result == "none"


def test_uniqueness_counts_every_own_summary_not_only_unknown_ones():
    # 같은 제목·연도의 요약문 가운데 하나는 원문공개 칸이 있다 — 그래도 둘이라 맞추지 않는다
    me = [own(1, TITLE), own(2, TITLE, status="공개")]
    assert one(me, items_of(alio_summary(1, TITLE))).reason == "many_summaries"


# ── 채우기 계획 ────────────────────────────────────────────
def scene():
    summaries = [
        own(1, "지어낸 과제 하나"),
        own(2, "지어낸 과제 둘"),
        own(3, "지어낸 과제 셋"),
        own(4, "지어낸 과제 넷"),
        own(5, "지어낸 과제 다섯", end=None),
    ]
    items = [
        *items_of(
            alio_summary(1, "지어낸 과제 하나"),
            alio_summary(2, "지어낸 과제 둘", status="비공개"),
            alio_summary(3, "지어낸 과제 셋"),
            alio_summary(33, "지어낸 과제 셋"),
            alio_summary(5, "지어낸 과제 다섯", end=None),
        ),
    ]
    return summaries, items


def apply(plan, on, evidence):
    on = {**on, **dict.fromkeys(plan.turn_on, DAY)}
    for doc_id in plan.turn_off:
        on.pop(doc_id, None)
    return on, {**evidence, **plan.evidence}


def test_plan_fills_only_certain_matches_and_is_idempotent():
    summaries, items = scene()
    targets = [d.doc_id for d in summaries]
    matches = D.match_all(summaries, items)
    plan = D.plan_fill(targets, matches, {}, {}, DAY)
    assert plan.turn_on == ("alio:own-1",) and plan.turn_off == ()
    assert plan.new_locks == ("alio:own-2",)
    assert plan.ambiguous == ("alio:own-3",)
    assert set(plan.unmatched) == {"alio:own-4", "alio:own-5"}
    assert D.fill_counts(plan) == {
        "matched_open": 1,
        "matched_closed": 1,
        "ambiguous": 1,
        "unmatched": 2,
        "turned_on": 1,
        "locked": 1,
        "turned_off": 0,
        "admin_conflict": 0,
        "kept_off": 0,
    }
    opened = plan.evidence["alio:own-1"]
    assert (opened.source, opened.status, opened.at) == ("alio", "open", DAY)
    assert opened.alio == AlioRef(kind="summary", id="alio:sum-1", year=2024, basis="period")
    assert "title" not in opened.model_dump()["alio"]  # 알리오 항목의 제목은 저장하지 않는다
    assert plan.evidence["alio:own-2"].status == "closed"
    on, evidence = apply(plan, {}, {})
    again = D.plan_fill(targets, matches, on, evidence, "2027-01-05")
    assert not again.changes and again.turn_on == () and again.new_locks == ()
    assert again.matched_open == ("alio:own-1",)  # 맞는 것은 그대로 맞는다고 센다


def test_plan_never_overrides_what_the_admin_did_by_hand():
    summaries, items = scene()
    targets = [d.doc_id for d in summaries]
    matches = D.match_all(summaries, items)
    admin_on = DisclosureEvidence(source="admin", status="open", at="2026-12-21")
    # 관리자가 켠 것: 알리오가 공개여도 출처를 바꾸지 않고, 비공개여도 끄지 않는다(알리기만)
    on = {"alio:own-1": "2026-12-21", "alio:own-2": "2026-12-21"}
    evidence = {"alio:own-1": admin_on}  # own-2 는 근거 없이 켜져 있다(이 기능 전에 켠 것)
    plan = D.plan_fill(targets, matches, on, evidence, DAY)
    assert not plan.changes
    assert plan.admin_conflict == ("alio:own-2",)
    # 알리오로 켜진 것을 관리자가 끈 것: 다시 켜지 않는다
    first = D.plan_fill(targets, matches, {}, {}, DAY)
    on, evidence = apply(first, {}, {})
    turned_off = D.manual_evidence(False, on.pop("alio:own-1"), evidence["alio:own-1"], DAY)
    assert (turned_off.source, turned_off.status) == ("admin", "closed")
    assert turned_off.alio == evidence["alio:own-1"].alio
    evidence["alio:own-1"] = turned_off
    plan = D.plan_fill(targets, matches, on, evidence, DAY)
    assert not plan.changes and plan.kept_off == ("alio:own-1",)
    # 직전 버전 코드에서 끈 것(근거 기록은 '알리오로 켬'인데 꺼져 있다)도 다시 켜지 않는다
    evidence["alio:own-1"] = first.evidence["alio:own-1"]
    plan = D.plan_fill(targets, matches, on, evidence, DAY)
    assert not plan.changes and plan.kept_off == ("alio:own-1",)


def test_plan_follows_alio_when_its_own_entry_flips_and_keeps_entries_without_data():
    summaries, items = scene()
    targets = [d.doc_id for d in summaries]
    first = D.plan_fill(targets, D.match_all(summaries, items), {}, {}, DAY)
    on, evidence = apply(first, {}, {})
    # 알리오 자료가 사라져도 전에 채운 것을 되돌리지 않는다
    gone = D.plan_fill(targets, D.match_all(summaries, []), on, evidence, DAY)
    assert not gone.changes
    # 알리오가 반대로 말하면 알리오로 채운 것만 따라간다
    flipped = items_of(
        alio_summary(1, "지어낸 과제 하나", status="비공개"), alio_summary(2, "지어낸 과제 둘")
    )
    plan = D.plan_fill(targets, D.match_all(summaries, flipped), on, evidence, DAY)
    assert plan.turn_off == ("alio:own-1",) and plan.new_locks == ("alio:own-1",)
    assert plan.turn_on == ("alio:own-2",)
    assert plan.evidence["alio:own-2"].status == "open"


# ── 목록 한 줄의 상태 · 손으로 켜고 끄기 ───────────────────
def test_row_state_and_manual_evidence():
    ref = AlioRef(kind="catalog", id="A-1", number="A-1", year=2024, basis="published")
    alio_open = DisclosureEvidence(source="alio", status="open", alio=ref, at=DAY)
    alio_closed = DisclosureEvidence(source="alio", status="closed", alio=ref, at=DAY)
    admin_on = DisclosureEvidence(source="admin", status="open", at=DAY)
    admin_off = DisclosureEvidence(source="admin", status="closed", alio=ref, at=DAY)
    state = D.row_state
    assert state(None, None) == D.RowState(False, None, False, None)
    assert state(DAY, None) == D.RowState(True, "admin", False, D.NOTE_ADMIN_ON)  # 옛 버전에서 켬
    assert state(DAY, admin_on).source == "admin"
    assert state(DAY, alio_open) == D.RowState(True, "alio", False, D.NOTE_ALIO_OPEN)
    assert state(None, alio_closed) == D.RowState(False, "alio", True, D.NOTE_ALIO_CLOSED)
    assert state(DAY, alio_closed).on is False  # 잠금이 이긴다(옛 버전에서 켜 놓았어도)
    assert state(None, admin_off) == D.RowState(False, "admin", False, D.NOTE_ADMIN_OFF)
    assert state(None, alio_open).note == D.NOTE_ADMIN_OFF  # 옛 버전에서 끔
    assert state(None, admin_on) == D.RowState(False, None, False, None)  # 낡은 기록
    assert D.locked_ids({"a:1": alio_closed, "a:2": alio_open, "a:3": admin_off}) == {"a:1"}

    manual = D.manual_evidence
    assert manual(True, None, None, DAY) == admin_on
    assert manual(False, DAY, admin_on, DAY) is None
    assert manual(False, None, None, DAY) is None
    assert manual(True, DAY, alio_open, DAY) is alio_open  # 이미 알리오로 켜져 있다
    assert manual(False, DAY, alio_open, DAY) == admin_off
    assert manual(False, None, admin_off, DAY) is admin_off
    assert manual(True, None, admin_off, DAY) == admin_on  # 끈 것을 다시 손으로 켠다
    assert manual(False, None, alio_closed, DAY) is alio_closed  # 잠금은 손으로 풀리지 않는다
    assert D.evidence_alio_status(admin_off) == "open"
    assert D.evidence_alio_status(alio_closed) == "closed"
    assert D.evidence_alio_status(admin_on) is None


# ── 고르기 규칙: 알리오 비공개는 켬 목록보다 앞선다 ─────────
def test_ineligible_takes_the_alio_closed_list_as_an_argument():
    unknown = own(1, TITLE)
    ok, closed = {unknown.doc_id}, {unknown.doc_id}
    assert R.ineligible(unknown, TODAY) == "unknown_disclosure"
    assert R.ineligible(unknown, TODAY, ok) is None
    assert R.ineligible(unknown, TODAY, ok, closed) == "closed_original"  # 잠금이 이긴다
    assert R.ineligible(unknown, TODAY, frozenset(), closed) == "closed_original"
    assert R.ineligible(unknown, TODAY, ok, {"alio:other"}) is None
    # 요약문에 원문공개 칸이 있으면 그 칸이 정한다
    assert R.ineligible(own(2, TITLE, status="공개"), TODAY, (), {"alio:own-2"}) is None
    # 다른 이유는 그대로
    internal = own(3, TITLE, visibility="internal")
    assert R.ineligible(internal, TODAY, (), {internal.doc_id}) == "internal"


def test_notices_carry_counts_only():
    assert D.alio_notice(0, 0) == D.NO_ALIO
    assert "3건" in D.alio_notice(3, 0)
    assert D.alio_notice(3, 1) is None
    assert D.alio_notice(0, 0, failed=True) == D.ALIO_UNREADABLE
    text = D.bulk_notice(True, 2, 1, {"locked": 1, "not_unknown": 0, "missing": 2})
    assert text == (
        "공개 확인 2건을 켰습니다. 이미 그 상태인 것 1건. "
        "건너뛴 것 — 알리오에서 비공개로 확인됨 1건, 없는 요약문 2건."
    )
    assert D.bulk_notice(False, 1, 0, {}) == "공개 확인 1건을 껐습니다."


def test_alio_view_shows_no_document_number_and_no_made_up_number():
    ref = AlioRef(kind="summary", id="alio:sum-1", number="A-2024-7", year=2024, basis="period")
    view = D.alio_view(ref, "open", title="지어낸 제목")
    assert view == {
        "kind": "summary",
        "kind_label": "알리오 요약 자료",
        "number": "A-2024-7",
        "year": 2024,
        "status": "open",
        "status_label": "공개",
        "title": "지어낸 제목",
    }
    assert "alio:sum-1" not in str(view)  # 적재된 문서 번호는 화면에 나가지 않는다
    made = AlioRef(kind="catalog", id="h0123456789abcde", number="h0123456789abcde", year=2024)
    assert D.alio_view(made, "closed")["number"] == ""  # 번호 열이 없어 앱이 만든 값
    assert D.alio_view(None, None) is None
