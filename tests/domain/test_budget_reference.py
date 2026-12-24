"""유사과제 연구비 참고 규칙 (ADR 0118) — 순수 함수. 제목·금액은 모두 지어낸 것이다."""

from __future__ import annotations

import json
from datetime import date

import pytest
from pydantic import ValidationError

from rra.domain.models import Document, OverlapAlert
from rra.domain.models.budget import ReferenceSettings
from rra.domain.rules import budget_reference as rules
from rra.domain.rules.budget_reference import PickedRow, SourceRow

MIN, MAX = 1_000_000, 100_000_000_000
NAMES = ["가람 침목", "나루 신호", "다솜 전차선", "라온 승강장", "마루 차륜", "바다 분기기"]


def own(key: str, title: str, won=None, *, end: int | None = 2024, **raw) -> Document:
    period = (date(end, 1, 1), date(end, 12, 31)) if end else None
    return Document(
        doc_id=f"own:{key}",
        source="own",
        doc_type="rnd_project",
        title=title,
        project_period=period,
        raw={"budget_krw": won, **raw},
    )


def summary(key: str, title: str, won=None, *, year: int = 2024, text: str = "") -> Document:
    return Document(
        doc_id=f"alio:{key}",
        source="alio",
        doc_type="internal_report",
        title=title,
        pub_date=date(year, 5, 1),
        raw={"origin": "own_docs", "budget_krw": won, "budget_text": text or None},
    )


def row(*docs: Document, similar: bool = True) -> SourceRow:
    return SourceRow(docs, similar)


def build(*rows: SourceRow, **kw):
    kw.setdefault("is_own", lambda d: True)
    return rules.build_reference(rows, min_krw=MIN, max_krw=MAX, found_at="2027-01-01", **kw)


def projects(*values, similar: bool = True, start: int = 0) -> list[SourceRow]:
    return [
        row(own(f"p{start + i}", f"{NAMES[start + i]} 시험", v), similar=similar)
        for i, v in enumerate(values)
    ]


# ── 3건 경계·통계 ────────────────────────────────────────
def test_two_projects_are_listed_without_a_range():
    ref = build(*projects(10_000_000, 20_000_000))
    assert ref.stats is None and [i.amount for i in ref.items] == [10_000, 20_000]
    view = rules.view(ref)
    assert view["headline"] == "참고할 과제가 3건보다 적어 범위를 내지 않습니다."
    assert view["stats"] is None and len(view["items"]) == 2


def test_three_projects_give_min_max_and_median():
    ref = build(*projects(30_000_000, 10_000_000, 500_000_000))
    assert ref.stats.model_dump() == {"count": 3, "min": 10_000, "max": 500_000, "median": 30_000}
    # 목록은 유사과제 표의 순서 그대로
    assert [i.amount for i in ref.items] == [30_000, 10_000, 500_000]
    view = rules.view(ref)
    assert view["headline"] == (
        "유사 과제 3건의 연구비: 최소 10,000 ~ 최대 500,000천원, 중간값 30,000천원"
    )
    assert "평균" not in json.dumps(view, ensure_ascii=False)
    assert any("정해 주는 것이 아니며" in c for c in view["cautions"])
    assert any("연구기간과 연도가 달라" in c for c in view["cautions"])


@pytest.mark.parametrize(
    ("values", "median"),
    [
        ([5_000_000, 1_000_000, 3_000_000], 3_000),
        ([1_000_000, 2_000_000, 4_000_000, 90_000_000], 3_000),  # 가운데 둘의 평균
        ([1_000_000, 2_000_000, 2_001_000, 9_000_000], 2_000),  # 2,000.5 → 천원 미만 버림
        ([1_001_999, 1_001_999, 1_002_999, 1_002_999], 1_002),  # 평균은 원 단위에서 낸다
    ],
)
def test_median_odd_even_and_floor(values, median):
    assert rules.stats_of(values).median == median


def test_amounts_drop_below_a_thousand_won():
    ref = build(*projects(1_999_999, 45_678_900, 7_000_001))
    assert [i.amount for i in ref.items] == [1_999, 45_678, 7_000]
    assert (ref.stats.min, ref.stats.max) == (1_999, 45_678)


# ── 뺀 값 ────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("raw", "text"),
    [
        (500_000, "500천원 — 연구비 값 확인 필요"),
        (0, "0천원 — 연구비 값 확인 필요"),
        (2_340, "2,340원 — 연구비 값 확인 필요"),  # 천원으로 버리면 다른 값으로 보인다
        (-5_000_000, "-5,000천원 — 연구비 값 확인 필요"),
        (MAX + 1000, "100,000,001천원 — 연구비 값 확인 필요"),
        ("3천만원", "읽을 수 없는 값"),
        (2.5e7, "읽을 수 없는 값"),
        (True, "읽을 수 없는 값"),
        (10**30, "읽을 수 없는 값"),
    ],
)
def test_excluded_values_show_what_is_written(raw, text):
    ref = build(*projects(raw))
    view = rules.view(ref)
    assert view["items"][0]["amount_text"] == text
    unreadable = text == "읽을 수 없는 값"
    assert (ref.excluded, ref.unreadable) == ((0, 1) if unreadable else (1, 0))
    assert any("숫자로 읽을 수 없어 뺀 과제 1건" in n for n in view["notes"]) is unreadable


@pytest.mark.parametrize("bad", [0, -5_000_000, 2_340, MIN - 1, MAX + 1])
def test_bad_values_stay_out_of_the_stats_but_are_shown(bad):
    ref = build(*projects(10_000_000, 20_000_000, bad))
    assert ref.stats is None and ref.excluded == 1 and ref.without_value == 0
    assert ref.items[2].state == "check" and ref.items[2].amount is None
    view = rules.view(ref)
    assert view["items"][2]["check"] is True and view["items"][2]["amount"] is None
    assert view["items"][2]["title"] == f"{NAMES[2]} 시험"  # 숨기지 않는다
    assert any("뺀 과제 1건" in n and "1,000천원보다 작거나" in n for n in view["notes"])


def test_limits_are_inclusive():
    ref = build(*projects(MIN, MAX, 5_000_000))
    assert ref.stats.count == 3 and ref.excluded == 0
    assert (ref.stats.min, ref.stats.max) == (1_000, 100_000_000)


def test_missing_value_is_counted_not_listed():
    ref = build(*projects(10_000_000, None))
    assert len(ref.items) == 1 and ref.without_value == 1 and ref.excluded == 0
    assert "연구비가 적혀 있지 않아 뺀 과제 1건" in rules.view(ref)["notes"]


# ── 같은 과제 한 번 ──────────────────────────────────────
def test_same_project_in_both_sources_counts_once_with_the_list_value():
    pair = row(
        summary("a", "가람 침목 시험", 9_000_000, year=2026, text="9,000천원"),  # 발행이 더 늦다
        own("a", "가람 침목 시험", 12_000_000, end=2024),
    )
    ref = build(pair)
    (item,) = ref.items
    assert (item.kind, item.amount, item.year) == ("사내 과제 목록", 12_000, 2024)
    assert [(o.kind, o.amount, o.budget_text) for o in item.others] == [
        ("공시 요약문", 9_000, "9,000천원")
    ]
    assert ref.similar_used == 1 and ref.stats is None


def test_same_amount_in_both_sources_is_shown_once():
    ref = build(
        row(own("a", "가람 침목 시험", 12_000_000), summary("a", "가람 침목 시험", 12_000_000))
    )
    assert ref.items[0].others == []


def test_summary_value_is_used_when_the_list_value_is_unusable():
    ref = build(row(own("a", "가람 침목 시험", 0), summary("a", "가람 침목 시험", 12_000_000)))
    (item,) = ref.items
    assert (item.kind, item.amount, ref.excluded) == ("공시 요약문", 12_000, 0)
    assert [o.state for o in item.others] == ["check"]


def test_same_title_in_separate_rows_is_one_project():
    ref = build(
        row(own("a", "가람 침목 시험", 12_000_000), similar=False),
        row(summary("a", "가람 침목 시험", 11_000_000), similar=True),
        *projects(20_000_000, 30_000_000, start=1),
    )
    assert ref.stats.count == 3 and ref.similar_used == 3 and ref.items[0].similar


def test_series_uses_the_latest_year_and_shows_the_other_years():
    ref = build(
        row(
            own("s1", "2022년도 가람 침목 조사 연구", 30_000_000, end=2022),
            own("s3", "2024년도 가람 침목 조사 연구", 50_000_000, end=2024),
            own("s2", "2023년도 가람 침목 조사 연구", 40_000_000, end=2023),
        ),
        *projects(10_000_000, 20_000_000, start=1),
    )
    assert ref.stats.count == 3 and ref.stats.max == 50_000
    first = ref.items[0]
    assert (first.year, [(o.year, o.amount) for o in first.others]) == (
        2024,
        [(2023, 40_000), (2022, 30_000)],
    )


def test_series_without_dates_orders_by_the_year_in_the_title():
    ref = build(
        row(
            own("s1", "2022년도 가람 침목 조사 연구", 30_000_000, end=None),
            own("s2", "2024년도 가람 침목 조사 연구", 50_000_000, end=None),
        )
    )
    assert (ref.items[0].amount, ref.items[0].year) == (50_000, 2024)


def test_a_late_publication_year_does_not_pick_the_representative():
    """발행 연도는 연구 연도가 아니다 — 요약문이 늦게 나왔다고 최근 과제가 되지 않는다."""
    listed = own("x", "2024년도 가람 침목 조사", 50_000_000, end=2024)
    # 제목의 연도가 발행 연도보다 먼저다
    ref = build(row(summary("x", "2023년도 가람 침목 조사", 30_000_000, year=2025), listed))
    assert (ref.items[0].year, ref.items[0].amount) == (2024, 50_000)
    assert [(o.year, o.amount) for o in ref.items[0].others] == [(2023, 30_000)]
    # 발행 연도뿐인 요약문은 쓸 수 있는 목록 값을 앞서지 못한다
    ref = build(row(summary("x", "가람 침목 조사", 1_515_000, year=2025), listed))
    assert (ref.items[0].kind, ref.items[0].amount) == ("사내 과제 목록", 50_000)


@pytest.mark.parametrize(
    ("listed", "late"),
    [
        (
            own("x", "가람철도 수송수요 예측 연구", 50_000_000, end=2024),
            summary("x", "2045년 가람철도 수송수요 예측 연구", 3_000_000, year=2022),
        ),
        (
            own("x", "가람철도 수송수요 예측(2025~2045)", 50_000_000, end=2024),
            summary("x", "가람철도 수송수요 예측(2030~2050)", 3_000_000, year=2021),
        ),
    ],
)
def test_forecast_years_in_a_title_are_not_research_years(listed, late):
    (item,) = build(row(late, listed)).items
    assert (item.kind, item.amount, item.year) == ("사내 과제 목록", 50_000, 2024)
    assert [o.amount for o in item.others] == [3_000]


@pytest.mark.parametrize(
    ("title", "published", "year"),
    [
        ("2050 탄소중립 철도 시험 연구", None, None),
        ("2027년도 가람 시험", None, 2027),  # 찾은 해까지는 연구 연도로 본다
        ("2028년도 가람 시험", None, None),
        ("2023년도 가람 시험", 2022, 2022),
        ("2022년도 가람 시험", 2022, 2022),
        ("가람 수요 예측(2025∼2045)", None, None),
        ("가람 수요 예측(2020-25)", None, None),
        ("2020년부터 2025년 가람 수요", None, None),
        ("2024년도 가람 수요 예측(2020~2045)", None, 2024),  # 범위 밖의 연도는 그대로
    ],
)
def test_title_years_stop_at_publication_or_the_search_year(title, published, year):
    pub = date(published, 5, 1) if published else None
    doc = Document(doc_id="own:t", source="own", doc_type="rnd_project", title=title, pub_date=pub)
    assert rules.year_of(doc, 2027) == year


def test_an_unusable_list_value_does_not_hold_back_a_published_summary():
    """목록 값이 쓸 수 없는 것뿐이면 발행 연도뿐인 요약문도 연도 순서대로 견준다."""
    ref = build(
        row(
            own("x", "2024년도 가람 침목 조사", 0, end=2024),
            summary("old", "2020년도 가람 침목 조사", 5_000_000, year=2021),
            summary("new", "가람 침목 조사", 9_000_000, year=2025),
        )
    )
    assert (ref.items[0].amount, ref.partly_checked, ref.excluded) == (9_000, 1, 0)


def test_equal_unusable_values_are_both_listed():
    ref = build(row(own("a", "가람 침목 시험", 2_340), summary("a", "가람 침목 시험", 2_340)))
    assert [o.checked_krw for o in ref.items[0].others] == [2_340]
    # 쓸 값이 하나도 없는 과제는 '뺀 과제'이지 '다른 연도 값만 확인할 과제'가 아니다
    assert (ref.excluded, ref.partly_checked) == (1, 0)


def test_summaries_without_a_list_document_keep_their_own_years():
    ref = build(
        row(
            summary("p", "가람 침목 조사", 10_000_000, year=2020),
            summary("q", "가람 침목 조사", 90_000_000, year=2024),
        )
    )
    assert (ref.items[0].year, ref.items[0].amount) == (2024, 90_000)


def test_published_only_summary_is_used_when_the_list_has_no_usable_value():
    ref = build(
        row(
            own("x", "2024년도 가람 침목 조사", 0, end=2024),
            summary("x", "가람 침목 조사", 9_000_000, year=2025),
        )
    )
    assert (ref.items[0].kind, ref.items[0].amount) == ("공시 요약문", 9_000)


@pytest.mark.parametrize(
    ("doc", "year"),
    [
        (own("a", "가", end=2024), 2024),
        (own("a", "가", end=None, start="2021-03-01", **{"end_": 1}), 2021),
        (Document(doc_id="own:x", source="own", doc_type="rnd_project", title="가",
                  raw={"start": "2021-03-01", "end": "2023-02-01"}), 2023),
        (summary("a", "가", year=2020), 2020),
        (own("a", "2019년도 가", end=None), 2019),
        (summary("a", "2019년도 가", year=2021), 2019),
        (own("a", "가", end=None), None),
    ],
)  # fmt: skip
def test_year_prefers_the_end_of_the_period(doc, year):
    assert rules.year_of(doc, 2027) == year


# ── [유사함]이 모자랄 때 넓히기 ──────────────────────────
def test_widens_to_other_rows_when_similar_projects_are_few():
    ref = build(*projects(10_000_000, 20_000_000), *projects(30_000_000, 0, similar=False, start=2))
    assert ref.widened and (ref.similar_used, ref.table_used, ref.excluded) == (2, 1, 1)
    assert ref.stats.count == 3
    view = rules.view(ref)
    assert "유사하다고 고른 과제 2건 + 표에 나온 사내 과제 1건" in view["notes"][0]
    assert view["headline"].startswith(
        "유사하다고 고른 과제 2건과 표에 나온 사내 과제 1건의 연구비: 최소 10,000"
    )
    assert [i["similar_label"] for i in view["items"]] == [
        "유사함",
        "유사함",
        "표에 나온 사내 과제",
        "표에 나온 사내 과제",
    ]


def test_does_not_widen_when_similar_projects_are_enough():
    ref = build(
        *projects(10_000_000, 20_000_000, 30_000_000),
        *projects(900_000_000, None, similar=False, start=3),
    )
    assert not ref.widened and len(ref.items) == 3 and ref.stats.max == 30_000
    assert (ref.table_used, ref.without_value) == (0, 0)
    assert rules.view(ref)["notes"] == ["유사하다고 고른 과제 3건입니다."]


def test_headline_when_every_value_comes_from_the_rest_of_the_table():
    view = rules.view(build(*projects(10_000_000, 20_000_000, 30_000_000, similar=False)))
    assert view["headline"].startswith("표에 나온 사내 과제 3건의 연구비: 최소 10,000")


def test_only_similar_rows_with_few_values_do_not_claim_widening():
    ref = build(*projects(10_000_000, 20_000_000))
    assert not ref.widened and rules.view(ref)["notes"] == ["유사하다고 고른 과제 2건입니다."]


def test_projects_whose_other_years_need_checking_are_announced():
    ref = build(
        row(
            own("s1", "2023년도 가람 침목 조사", 2_340, end=2023),
            own("s2", "2024년도 가람 침목 조사", 50_000_000, end=2024),
        ),
        *projects(20_000_000, start=1),
    )
    assert (ref.partly_checked, ref.excluded) == (1, 0)
    assert any("확인이 필요한 과제 1건" in n for n in rules.view(ref)["notes"])


def test_lists_over_the_limit_say_how_many_are_hidden():
    years = [own(f"y{y}", f"{y}년도 가람 침목 조사", y * 10_000, end=y) for y in range(2008, 2021)]
    many = [row(own(f"n{i}", f"{chr(0xAC00 + i * 28)} 고유한 시험", 2_000_000)) for i in range(31)]
    ref = build(row(*years), *many)
    assert len(ref.items) == rules.MAX_ITEMS and ref.items_hidden == 2
    assert ref.stats.count == 32  # 통계에는 모두 든다
    assert (len(ref.items[0].others), ref.items[0].others_hidden) == (rules.MAX_OTHERS, 2)
    view = rules.view(ref)
    assert view["items"][0]["others_hidden"] == 2
    assert "과제가 많아 30건만 보입니다(외 2건)." in view["notes"]


@pytest.mark.parametrize(
    ("status", "label"),
    [("completed", "완료"), ("stopped", "중단"), ("이상한 값", ""), (None, ""), (3, "")],
)
def test_status_is_a_known_label_or_blank(status, label):
    ref = build(row(own("a", "가람 침목 시험", 5_000_000, status=status)))
    assert ref.items[0].status == label


def test_unusable_similar_values_do_not_count_toward_enough():
    ref = build(
        *projects(10_000_000, 20_000_000, 2_340), *projects(30_000_000, similar=False, start=3)
    )
    assert ref.widened and ref.stats.count == 3


# ── 사내 자료만·빈 결과 ──────────────────────────────────
def test_only_in_house_documents_are_used():
    outside = Document(
        doc_id="ntis:1",
        source="ntis",
        doc_type="rnd_project",
        title="바깥 과제 시험",
        raw={"budget_krw": 70_000_000},
    )
    ref = build(row(outside), *projects(10_000_000))
    assert [i.doc_id for i in ref.items] == ["own:p0"]
    ref = build(*projects(10_000_000, 20_000_000), is_own=lambda d: d.doc_id == "own:p1")
    assert [i.doc_id for i in ref.items] == ["own:p1"]


def test_empty_results_say_why():
    assert rules.view(build())["headline"] == "연구비 값이 있는 유사 과제가 없습니다."
    assert rules.view(build(any_rows=False))["headline"] == (
        "유사과제 확인에서 비슷한 과제를 찾지 못했습니다."
    )
    only_bad = rules.view(build(*projects(0)))
    assert only_bad["headline"] == "연구비 값이 있는 유사 과제가 없습니다."
    assert len(only_bad["items"]) == 1


# ── 어느 행을 보는가 ─────────────────────────────────────
def alert(key: str, **kw) -> OverlapAlert:
    base = {"tier": "own", "similarity": 0.85, "blocking": False, "title": key}
    return OverlapAlert(doc_id=f"own:{key}", **{**base, **kw})


def test_pick_rows_skips_folded_and_user_rejected_rows_only():
    alerts = [
        alert("sim", merged_ids=["alio:sim"]),
        alert("weak", weak=True),
        alert("weak-sim", weak=True),
        alert("user-no", merged_ids=["own:old"]),
        alert("ai-no"),
        alert("plain"),
        alert("block-weak", weak=True, blocking=True),  # 차단 행은 접히지 않는다
    ]
    choices = {"own:old": "unrelated", "own:ai-no": "unrelated"}
    picked = rules.pick_rows(
        alerts, {"own:sim", "own:weak-sim"}, choices, {"own:ai-no": "ai_prefill"}
    )
    assert picked == [
        PickedRow(("own:sim", "alio:sim"), True),
        PickedRow(("own:weak-sim",), True),
        PickedRow(("own:ai-no",), False),
        PickedRow(("own:plain",), False),
        PickedRow(("own:block-weak",), False),
    ]


# ── 저장된 값 읽기·화면 ──────────────────────────────────
def test_view_never_carries_document_numbers():
    ref = build(
        row(
            own("secret-1", "가람 침목 시험", 12_000_000),
            summary("secret-2", "가람 침목 시험", 9_000_000),
        )
    )
    assert "secret" in json.dumps(ref.model_dump())
    text = json.dumps(rules.view(ref), ensure_ascii=False)
    assert "secret" not in text and "doc_id" not in text


def test_read_reference_survives_unknown_fields_and_rejects_broken_ones():
    ref = build(*projects(10_000_000))
    saved = ref.model_dump(mode="json")
    assert rules.read_reference({rules.META_KEY: saved}) == ref
    assert rules.read_reference({rules.META_KEY: {**saved, "later": 1}}) == ref
    for broken in (None, {}, {rules.META_KEY: "글"}, {rules.META_KEY: {"items": 3}}):
        assert rules.read_reference(broken) is None
    assert rules.view(None) is None


def test_long_untrusted_text_is_cut():
    ref = build(row(summary("a", "가" * 400, 9_000_000, text="1 천원 " * 50)))
    assert len(ref.items[0].title) == rules.MAX_TITLE
    assert len(ref.items[0].budget_text) == rules.MAX_TEXT


def test_settings_reject_reversed_limits():
    assert (ReferenceSettings().min_krw, ReferenceSettings().max_krw) == (MIN, MAX)
    with pytest.raises(ValidationError, match="상한보다"):
        ReferenceSettings(min_krw=10, max_krw=5)
