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
    ("a", "b"),
    [
        ("지어낸 1.5단계 연구", "지어낸 15단계 연구"),  # 숫자 사이의 점
        ("지어낸 3-1공구 연구", "지어낸 31공구 연구"),  # 숫자 사이의 줄표
        ("지어낸 1·2호선 연구", "지어낸 12호선 연구"),  # 숫자 사이의 가운뎃점
        ("지어낸 1.5단계 연구", "지어낸 1-5단계 연구"),  # 기호가 다르면 다른 제목
        ("지어낸 2024 2단계 연구", "지어낸 20242단계 연구"),  # 숫자 사이의 공백
        ("지어낸 C++ 연구", "지어낸 C# 연구"),
        ("지어낸 C++ 연구", "지어낸 C 연구"),
        ("지어낸 C# 연구", "지어낸 C 연구"),
    ],
)
def test_title_key_keeps_signs_that_change_the_meaning(a, b):
    assert D.title_key(a) != D.title_key(b)


def test_title_key_still_ignores_spacing_around_kept_signs():
    assert D.title_key("지어낸 1.5 단계 연구") == D.title_key("지어낸 1. 5단계 연구")
    assert D.title_key("지어낸 3-1 공구") == D.title_key("지어낸 3–1공구")  # 줄표 종류는 하나로
    assert D.title_key("지어낸 1·2호선") == D.title_key("지어낸 1ㆍ2 호선")  # 가운뎃점 종류도
    # 가운뎃점으로 쓰는 아래아(ㆍ)는 글자가 아니라 문장부호로 본다
    assert D.title_key("지어낸 선로ㆍ배수 연구") == D.title_key("지어낸 선로·배수 연구")
    assert D.title_key("지어낸 선로ㆍ배수 연구") == D.title_key("지어낸 선로 배수 연구")
    assert D.title_key("지어낸 C++ 연구") == D.title_key("지어낸 c++연구.")
    assert D.title_key("(2024) 지어낸 연구") == D.title_key(
        "2024 지어낸 연구"
    )  # 숫자-글자 사이는 무시


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("공개", "open"),
        (" 공 개 ", "open"),
        ("전체공개", "open"),
        ("원문공개", "open"),
        ("비공개", "closed"),
        ("비 공개", "closed"),
        ("원문비공개", "closed"),
        ("비공개(정보공개법 제9조)", "closed"),  # 사유가 괄호로 붙은 것
        ("비공개 [영업기밀]", "closed"),
        # 두 낱말이 함께 든 값·부정·부분은 읽지 않는다(잠그지도 켜지도 않는다)
        ("비공개 아님", None),
        ("공개/비공개", None),
        ("공개(일부 비공개)", None),
        ("비공개(일부 공개)", None),
        ("비공개(해당 없음)", None),
        ("비공개 해제", None),
        ("부분공개", None),  # 추측하지 않는다
        ("미공개", None),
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


def test_catalog_rows_sharing_a_number_never_use_only_the_first_row():
    from datetime import date

    from rra.domain.models.catalog import CatalogEntry

    entry = CatalogEntry(
        catalog_id="F-1", institution_tag="korail", title=TITLE, published=date(2024, 3, 5)
    )
    assert [i.status for i in D.catalog_items(entry, ["공개"])] == ["open"]
    assert [i.status for i in D.catalog_items(entry, [])] == [None]  # 공개 여부 열이 없는 파일
    same = D.catalog_items(entry, ["공개", "공개"])
    assert len(same) == 1 and same[0].status == "open" and not same[0].conflict
    # 같은 공시 번호의 두 줄이 엇갈린다 — 첫 줄("공개")만 쓰지 않는다
    for rows in (["공개", "비공개"], ["비공개", "공개"], ["공개", ""], ["공개", "부분공개"]):
        clash = D.catalog_items(entry, rows)
        assert len(clash) == 1 and clash[0].conflict and clash[0].status is None, rows
        got = one([own(1, TITLE)], clash)
        assert (got.result, got.reason) == ("ambiguous", "conflict"), rows
    # 앱이 만든 번호(번호 열 없음)가 겹친 줄은 같은 공시라고 볼 근거가 없다 — 항목 둘
    made = entry.model_copy(update={"catalog_id": "h0123456789abcde"})
    two = D.catalog_items(made, ["공개", "비공개"], made=True)
    assert [(i.status, i.number) for i in two] == [("open", ""), ("closed", "")]
    assert len({i.key for i in two}) == 2 and len(D.merge_items(two)) == 2
    got = one([own(1, TITLE)], two)
    assert (got.result, got.reason) == ("ambiguous", "many_items")
    both_open = D.catalog_items(made, ["공개", "공개"], made=True)
    assert one([own(1, TITLE)], both_open).reason == "many_items"  # 값이 같아도 항목 둘
    assert len(D.catalog_items(made, ["공개"], made=True)) == 1  # 한 줄이면 그대로 한 항목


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
    # 연구기간 끝 연도가 있는 항목은 같은 해여야 한다 — 다음 해로 넘어가지 않는다
    assert one([own(1, TITLE, end=2024)], items_of(alio_summary(1, TITLE, end=2025))).result == (
        "none"
    )


@pytest.mark.parametrize(
    ("published", "result"),
    [
        (2024, "matched_open"),  # 끝난 해에 공시
        (2025, "matched_open"),  # 12월 종료 → 다음 해 공시(한 건짜리)
        (2026, "none"),  # 두 해 뒤
        (2023, "none"),  # 끝나기 전 해
        (None, "none"),  # 공시일이 없는 줄
    ],
)
def test_catalog_row_with_only_a_publication_year(published, result):
    """공시 목록 줄(공시 연도만) — 요약문 끝 연도이거나 그 다음 해이고, 그 제목이 양쪽에서 모든
    연도를 통틀어 하나뿐일 때만 맞춘다."""
    got = one([own(1, TITLE, end=2024)], [catalog_row("F-1", TITLE, year=published)])
    assert got.result == result
    if result == "matched_open":
        assert (got.item.year, got.item.year_basis) == (published, "published")


@pytest.mark.parametrize(
    ("summaries", "items", "result", "reason"),
    [
        # 검토자 재현 1: 목록에 같은 제목 두 줄 — 2024 공시·공개(실제로는 전년도 과제),
        # 2025 공시·비공개
        (
            [own(1, TITLE, end=2024)],
            [
                catalog_row("F-1", TITLE, year=2024, status="공개"),
                catalog_row("F-2", TITLE, year=2025, status="비공개"),
            ],
            "ambiguous",
            "many_items",
        ),
        # 같은 제목의 먼 해 줄이 하나 더 있어도(전전년도 과제) 가를 수 없다
        (
            [own(1, TITLE, end=2024)],
            [
                catalog_row("F-1", TITLE, year=2024, status="공개"),
                catalog_row("F-0", TITLE, year=2021, status="비공개"),
            ],
            "ambiguous",
            "other_years",
        ),
        # 검토자 재현 2: 요약문 쪽에 같은 제목의 다른 해 과제가 있다 — 목록 줄이 누구 것인지 모른다
        (
            [own(1, TITLE, end=2024), own(2, TITLE, end=2023)],
            [catalog_row("F-1", TITLE, year=2024, status="공개")],
            "ambiguous",
            "many_summaries",
        ),
        # 같은 제목의 요약문에 연구기간이 없는 것이 있어도 마찬가지
        (
            [own(1, TITLE, end=2024), own(2, TITLE, end=None)],
            [catalog_row("F-1", TITLE, year=2025, status="공개")],
            "ambiguous",
            "many_summaries",
        ),
        # 알리오 쪽에 같은 제목의 연구기간 끝 연도가 다른 항목이 있다(다른 해 과제)
        (
            [own(1, TITLE, end=2024)],
            [catalog_row("F-1", TITLE, year=2025), alio_summary(9, TITLE, end=2022)],
            "ambiguous",
            "other_years",
        ),
        # 연구기간 끝 연도로 맞은 항목이 있어도, 같은 제목에 공시 연도만 가진 줄이 있으면
        # 맞추지 않는다
        (
            [own(1, TITLE, end=2024)],
            [
                alio_summary(1, TITLE, end=2024),
                catalog_row("F-9", TITLE, year=2026, status="비공개"),
            ],
            "ambiguous",
            "other_years",
        ),
        # 연구기간 끝 연도로 맞은 항목 + 같은 제목의 **연구기간이 다른** 항목 — 연도가 확실해 맞춘다
        (
            [own(1, TITLE, end=2024)],
            [alio_summary(1, TITLE, end=2024), alio_summary(2, TITLE, end=2022, status="비공개")],
            "matched_open",
            "matched",
        ),
        # 요약문 쪽 같은 제목·다른 해 + 알리오 쪽 연구기간 끝 연도가 같은 항목 — 연도가 확실해
        # 맞춘다
        (
            [own(1, TITLE, end=2024), own(2, TITLE, end=2023)],
            [alio_summary(1, TITLE, end=2024, status="비공개")],
            "matched_closed",
            "matched",
        ),
        # 12월 종료 → 다음 해 공시, 비공개
        (
            [own(1, TITLE, end=2024)],
            [catalog_row("F-1", TITLE, year=2025, status="비공개")],
            "matched_closed",
            "matched",
        ),
    ],
)
def test_publication_year_is_matched_only_when_the_title_is_unique_everywhere(
    summaries, items, result, reason
):
    flat = [i if not hasattr(i, "doc_id") else D.summary_item(i) for i in items]
    got = one(summaries, flat)
    assert (got.result, got.reason) == (result, reason)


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
        "awaiting_pick": 0,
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


def test_plan_turns_off_a_locked_summary_left_on_by_the_previous_version():
    """되돌린 옛 코드에서 관리자가 잠긴 요약문을 손으로 켠 경우 — 켬 목록에 남은 것을 채우기가 끈다
    (맞는 알리오 자료가 지금 있든 없든). 알리오가 공개로 바뀌었으면 켜진 채 잠금만 푼다."""
    summaries, items = scene()
    targets = [d.doc_id for d in summaries]
    matches = D.match_all(summaries, items)
    on, evidence = apply(D.plan_fill(targets, matches, {}, {}, DAY), {}, {})
    assert "alio:own-2" not in on and D.is_locked(evidence["alio:own-2"])
    on["alio:own-2"] = "2026-12-23"  # 옛 코드에서 켬(그 코드는 잠금을 모른다)
    plan = D.plan_fill(targets, matches, on, evidence, DAY)
    assert plan.turn_off == ("alio:own-2",) and plan.turn_on == () and not plan.evidence
    on, evidence = apply(plan, on, evidence)
    assert not D.plan_fill(targets, matches, on, evidence, DAY).changes  # 멱등
    # 맞는 알리오 자료가 사라진 뒤에도 끈다
    on["alio:own-2"] = "2026-12-23"
    gone = D.plan_fill(targets, D.match_all(summaries, []), on, evidence, DAY)
    assert gone.turn_off == ("alio:own-2",) and gone.unmatched.count("alio:own-2") == 1
    # 알리오가 공개로 바뀌었다 — 끄지 않고 잠금을 푼다
    opened = items_of(alio_summary(2, "지어낸 과제 둘"))
    flipped = D.plan_fill(targets, D.match_all(summaries, opened), on, evidence, DAY)
    assert flipped.turn_off == () and flipped.turn_on == ()
    assert flipped.evidence["alio:own-2"].status == "open"


# ── 목록 한 줄의 상태 · 손으로 켜고 끄기 ───────────────────
def test_row_state_and_manual_evidence():
    ref = AlioRef(kind="catalog", id="A-1", number="A-1", year=2024, basis="published")
    alio_open = DisclosureEvidence(source="alio", status="open", alio=ref, at=DAY)
    alio_closed = DisclosureEvidence(source="alio", status="closed", alio=ref, at=DAY)
    admin_on = DisclosureEvidence(source="admin", status="open", at=DAY)
    admin_off = DisclosureEvidence(source="admin", status="closed", alio=ref, at=DAY)
    plain_off = DisclosureEvidence(source="admin", status="closed", at=DAY)
    state = D.row_state
    assert state(None, None) == D.RowState(False, None, False, None)
    assert state(DAY, None) == D.RowState(True, "admin", False, D.NOTE_ADMIN_ON)  # 옛 버전에서 켬
    assert state(DAY, admin_on).source == "admin"
    assert state(DAY, alio_open) == D.RowState(True, "alio", False, D.NOTE_ALIO_OPEN)
    assert state(None, alio_closed) == D.RowState(False, "alio", True, D.NOTE_ALIO_CLOSED)
    assert state(DAY, alio_closed).on is False  # 잠금이 이긴다(옛 버전에서 켜 놓았어도)
    assert state(None, admin_off) == D.RowState(False, "admin", False, D.NOTE_ADMIN_OFF_ALIO)
    assert state(None, plain_off) == D.RowState(False, "admin", False, D.NOTE_ADMIN_OFF)
    assert state(None, alio_open).note == D.NOTE_ADMIN_OFF_ALIO  # 옛 버전에서 끔(알리오로 켠 것)
    assert state(None, admin_on).note == D.NOTE_ADMIN_OFF  # 옛 버전에서 끔(손으로 켠 것)
    assert D.NOTE_ADMIN_OFF == "관리자가 끔"
    assert (
        D.held_off(None, plain_off) and D.held_off(None, admin_on) and D.held_off(None, alio_open)
    )
    assert not D.held_off(DAY, admin_on) and not D.held_off(None, None)
    assert not D.held_off(None, alio_closed)
    assert D.locked_ids({"a:1": alio_closed, "a:2": alio_open, "a:3": admin_off}) == {"a:1"}

    manual = D.manual_evidence
    assert manual(True, None, None, DAY) == admin_on
    # 손으로 켰다 끈 것도 '관리자가 끔'으로 남는다 — 다음 채우기가 켜지 않는다
    assert manual(False, DAY, admin_on, DAY) == plain_off
    assert manual(False, DAY, None, DAY) == plain_off  # 이 기능 전에 켠 것(근거 기록 없음)을 끔
    assert manual(False, None, admin_on, DAY) == plain_off  # 옛 버전에서 이미 꺼 놓은 것
    assert manual(False, None, None, DAY) is None  # 켜진 적이 없다 — 기록 없음
    assert manual(False, None, plain_off, DAY) is plain_off
    assert manual(True, None, plain_off, DAY) == admin_on
    assert manual(True, DAY, alio_open, DAY) is alio_open  # 이미 알리오로 켜져 있다
    assert manual(False, DAY, alio_open, DAY) == admin_off
    assert manual(False, None, admin_off, DAY) is admin_off
    assert manual(True, None, admin_off, DAY) == admin_on  # 끈 것을 다시 손으로 켠다
    assert manual(False, None, alio_closed, DAY) is alio_closed  # 잠금은 손으로 풀리지 않는다
    assert D.evidence_alio_status(admin_off) == "open"
    assert D.evidence_alio_status(alio_closed) == "closed"
    assert D.evidence_alio_status(admin_on) is None
    assert D.evidence_alio_status(plain_off) is None


def test_plan_does_not_turn_on_what_was_switched_on_and_off_by_hand():
    summaries, items = scene()
    targets = [d.doc_id for d in summaries]
    matches = D.match_all(summaries, items)
    held = D.manual_evidence(False, DAY, D.manual_evidence(True, None, None, DAY), DAY)
    plan = D.plan_fill(targets, matches, {}, {"alio:own-1": held}, DAY)
    assert plan.kept_off == ("alio:own-1",) and plan.turn_on == ()
    assert "alio:own-1" not in plan.evidence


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
    assert "공시 목록(CSV)" in D.NO_ALIO and "요약 자료" not in D.NO_ALIO  # 권하는 길은 CSV 하나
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
        "basis": "period",
        "year_label": "연구 종료 2024",
        "years_line": None,
        "check_note": None,  # 연구기간 끝 연도로 맞춘 것에는 확인 안내가 없다
        "status": "open",
        "status_label": "공개",
        "title": "지어낸 제목",
    }
    assert "alio:sum-1" not in str(view)  # 적재된 문서 번호는 화면에 나가지 않는다
    made = AlioRef(kind="catalog", id="h0123456789abcde", number="h0123456789abcde", year=2024)
    assert D.alio_view(made, "closed")["number"] == ""  # 번호 열이 없어 앱이 만든 값
    assert D.alio_view(None, None) is None


def test_alio_view_says_which_year_it_is_and_warns_on_a_publication_year():
    by_period = AlioRef(kind="summary", id="alio:sum-1", year=2024, basis="period")
    by_published = AlioRef(kind="catalog", id="F-1", number="F-1", year=2025, basis="published")
    view = D.alio_view(by_published, "open", summary_year=2024)
    assert (view["basis"], view["year_label"]) == ("published", "공시 2025")
    assert view["years_line"] == "요약문 연구 종료 2024 · 알리오 공시 2025"
    assert view["check_note"] == (
        "공시 연도 기준 — 같은 제목의 다른 해 과제가 아닌지 확인해 주십시오"
    )
    same = D.alio_view(by_period, "closed", summary_year=2024)
    assert same["years_line"] == "요약문 연구 종료 2024 · 알리오 연구 종료 2024"
    assert same["check_note"] is None
    undated = D.alio_view(AlioRef(kind="catalog", id="F-2"), "open", summary_year=2024)
    assert (undated["year_label"], undated["years_line"], undated["check_note"]) == ("", None, None)


# ── 묶인 자료 가운데 읽히지 않은 공개 여부 글 (재검토 A) ──────────────
@pytest.mark.parametrize(
    ("summary_text", "catalog_text"),
    [
        (
            "비공개, 영업비밀",
            "공개",
        ),  # 요약 문서의 글이 읽히지 않는다 — 목록 줄의 "공개"만 믿지 않는다
        ("공개", "비공개 - 사유"),  # 목록 줄의 글이 읽히지 않는다
        ("부분공개", "공개"),
        ("공개", "부분공개"),
        ("공개", "비공개"),  # 읽힌 값이 엇갈림(처음부터 막던 것)
    ],
)
def test_merged_materials_with_an_unreadable_status_text_are_a_conflict(summary_text, catalog_text):
    summary = D.summary_item(alio_summary(1, TITLE, status=summary_text, number="N1"))
    row = catalog_row("N1", TITLE, status=catalog_text)
    merged = D.merge_items([summary, row])
    assert len(merged) == 1 and merged[0].conflict and merged[0].status is None
    got = one([own(1, TITLE)], [summary, row])
    assert (got.result, got.reason) == ("ambiguous", "conflict")
    assert D.usable_count(merged) == 0
    # 순서를 바꿔도 같다
    assert one([own(1, TITLE)], [row, summary]).reason == "conflict"


def test_unread_text_is_not_the_same_as_no_text():
    assert D.unread_text("비공개, 영업비밀") and D.unread_text("부분공개")
    assert not D.unread_text("") and not D.unread_text(None) and not D.unread_text("  ")
    assert not D.unread_text("공개") and not D.unread_text("비공개(정보공개법 제9조)")
    # 글이 아예 없는 자료(정보 없음) + 읽힌 자료 → 읽힌 값을 쓴다
    empty = D.summary_item(alio_summary(1, TITLE, status=None, number="N1"))
    merged = D.merge_items([empty, catalog_row("N1", TITLE, status="비공개")])
    assert (merged[0].status, merged[0].conflict, merged[0].unread) == ("closed", False, False)
    # 묶이지 않은 한 건의 읽히지 않은 글은 '읽지 못함'(맞추지 않음)
    alone = D.summary_item(alio_summary(2, TITLE, status="비공개, 영업비밀"))
    assert alone.unread and alone.status is None
    assert one([own(1, TITLE)], [alone]).reason == "no_status"


# ── 공시 연도 기준으로 맞춘 것은 골라야 채운다 (재검토 B) ─────────────
def test_publication_year_matches_are_applied_only_when_picked():
    summaries = [own(1, "지어낸 과제 하나"), own(2, "지어낸 과제 둘"), own(3, "지어낸 과제 셋")]
    items = [
        catalog_row("F-1", "지어낸 과제 하나", year=2025, status="공개"),  # 공시 연도 기준
        catalog_row("F-2", "지어낸 과제 둘", year=2024, status="비공개"),  # 공시 연도 기준
        *items_of(alio_summary(3, "지어낸 과제 셋")),  # 연구기간 끝 연도 기준
    ]
    targets = [d.doc_id for d in summaries]
    matches = D.match_all(summaries, items)
    assert [D.by_published(matches[t]) for t in targets] == [True, True, False]
    plan = D.plan_fill(targets, matches, {}, {}, DAY)
    assert plan.turn_on == ("alio:own-3",) and plan.new_locks == ()
    assert plan.pending == ("alio:own-1", "alio:own-2")
    assert set(plan.evidence) == {"alio:own-3"}  # 고르지 않은 것은 기록도 남기지 않는다
    assert (D.open_action("alio:own-1", plan), D.closed_action("alio:own-2", plan)) == (
        D.ACTION_PICK_ON,
        D.ACTION_PICK_LOCK,
    )
    assert D.fill_counts(plan)["awaiting_pick"] == 2
    assert "공시 연도 기준이라 골라야 채우는 것 2건" in D.fill_notice(plan, applied=False)
    # 하나만 고른다
    picked = D.plan_fill(targets, matches, {}, {}, DAY, chosen={"alio:own-1"})
    assert picked.turn_on == ("alio:own-1", "alio:own-3") and picked.pending == ("alio:own-2",)
    assert picked.evidence["alio:own-1"].alio.basis == "published"
    on, evidence = apply(picked, {}, {})
    # 반영한 뒤: 고른 것은 다시 고르지 않아도 그대로이고(이미 반영됨), 안 고른 것은 계속 남는다
    again = D.plan_fill(targets, matches, on, evidence, DAY)
    assert not again.changes and again.pending == ("alio:own-2",)
    both = D.plan_fill(targets, matches, on, evidence, DAY, chosen={"alio:own-2", "alio:none"})
    assert both.new_locks == ("alio:own-2",) and both.pending == ()
    # 공시 연도 기준으로 켠 것이 나중에 비공개로 바뀌어도 고르지 않으면 그대로다
    flipped = [catalog_row("F-1", "지어낸 과제 하나", year=2025, status="비공개")]
    later = D.plan_fill(targets, D.match_all(summaries, flipped), on, evidence, DAY)
    assert not later.changes and later.pending == ("alio:own-1",)
