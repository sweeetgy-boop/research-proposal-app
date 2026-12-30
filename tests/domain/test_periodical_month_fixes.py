"""만들어 본 월간호에서 보인 것들 (ADR 0147) — 이름, 때, 폭, 무게. 글은 모두 지어낸 것이다."""

from datetime import date

import pytest

from rra.adapters.rendering._periodical_html import esc
from rra.domain.models.periodical import (
    Cover,
    FoundItem,
    LaneResult,
    MonthPlan,
    Overflow,
    Suggestion,
    WeekChoice,
)
from rra.domain.models.periodical_content import (
    BigFigure,
    DayLine,
    Highlight,
    LeadArticle,
    MonthlyContent,
    NewsRow,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Measure
from rra.domain.rules import periodical_answers as answers
from rra.domain.rules import periodical_changes as changes
from rra.domain.rules import periodical_choice as choice
from rra.domain.rules import periodical_days as days
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_items as items
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_month_answers as month_answers
from rra.domain.rules import periodical_month_fit as month_fit
from rra.domain.rules import periodical_month_parts as parts
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_relations as relations
from rra.domain.rules.periodical_names import unnamed
from rra.domain.rules.periodical_values import in_home_names, tight_units
from tests.periodical_sample import month as whole
from tests.periodicals import dated, issue, news, settings

CFG = settings()
ALIKE = items.sameness(CFG)
MONTH = periods.period_of("monthly", date(2027, 1, 5))
NAMED = "[차관동정] 홍길동 제2차관, 가상역 공사 현장 점검"
BARE = "[차관동정] 제2차관, 가상역 공사 현장 점검"


def s(text, *ids, by="ai"):
    return Sentence(text=text, sources=list(ids), by=by)


def found(title, day=5, text="", **update):
    base = {"source": "a", "lane": "news", "title": title, "published": dated(2027, 1, day),
            "url": "https://example.org/a", "text": text}  # fmt: skip
    return FoundItem(**{**base, **update})


# ── 제목의 사람 이름 ──────────────────────────────────────
@pytest.mark.parametrize(
    ("title", "made"),
    [
        (NAMED, BARE),
        ("홍길동 가상부 제1차관 “안전 먼저”", "가상부 제1차관 “안전 먼저”"),
        ("장관 홍길동, 가상역 방문", "장관, 가상역 방문"),
        ("홍길동사장 새 노선 발표", "사장 새 노선 발표"),
        ("사장 홍길동은 말했다", "사장 ○○○은 말했다"),
        ("김가상 이사장·박지어 원장 협약", "이사장·원장 협약"),
        ("가상역 승강장 확장", "가상역 승강장 확장"),
        ("국토교통부 제2차관 가상역 점검", "국토교통부 제2차관 가상역 점검"),
    ],
)
def test_a_title_loses_its_names(title, made):
    assert unnamed(title) == made


def test_a_found_title_is_stored_without_the_name():
    got = items.news_item(items.Chosen(found(NAMED), []), "", "", CFG)
    assert got.title == BARE and got.retitled and "홍길동" not in got.model_dump_json()
    # 다시 찾아도 같은 소식이고, 담당자가 더 고친 제목은 그대로다
    old = issue(items=[got], picks=["n1"], next_item=2)
    old = items.retitled(old, "n1", "[차관동정] 가상역 공사 현장 점검", CFG)
    again = items.joined(old, [got], [], "", ALIKE, set())
    assert again.items[0].title == "[차관동정] 가상역 공사 현장 점검"
    assert ALIKE.same_title(got, found(NAMED, 6, url="https://other.example/a"))


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_no_name_is_ever_printed_in_the_sources(kind):
    """전에 담은 호의 제목에 이름이 남아 있어도."""
    page = (
        WeeklyContent(news=[NewsRow(id="r1", lane="news", title=s("점검", "n1"))])
        if kind == "weekly"
        else MonthlyContent(news=[NewsRow(id="r1", lane="news", title=s("점검", "n1"))])
    )
    old = issue(kind, items=[news(1, title=NAMED)], picks=["n1"], content=page)
    sheet = layout.sheet(old, CFG)
    assert BARE in sheet.sources[0].text and "홍길동" not in sheet.model_dump_json()
    assert [p.code for p in flow.title_problems(old)] == ["item_title"]


def test_an_old_weekly_title_comes_to_the_month_without_the_name():
    week = issue(items=[news(1, title=NAMED)], picks=["n1"])
    (got,), _, _ = month.collect([week], MONTH, ALIKE)
    assert got.title == BARE


@pytest.mark.parametrize(
    ("title", "last"),
    [
        ("[차관동정] 가상역 현장 점검", True),
        ("장관 동정 안내", True),
        ("[인사] 가상부 과장급", True),
        ("[부고] 가상 단체 소식", True),
        ("전동차 자동정비 장치", False),
        ("경부고속철도 가상 구간 보강", False),
        ("[인사이트] 가상 노선 분석", False),
    ],
)
def test_news_about_people_goes_last(title, last):
    rows = [choice.Row("news", "a", "", t, "", True) for t in (title, "가상 노선 이야기")]
    rows[1] = choice.Row("news", "a", "", "a plain title", "", False)
    assert choice.chosen(rows, 1, CFG, capped=False) == [1 if last else 0]


# ── 마지막 쪽 ─────────────────────────────────────────────
def test_a_lane_that_was_found_but_not_used_is_not_called_empty():
    lanes = [
        LaneResult(lane="news", asked=["a"], found=1),
        LaneResult(lane="patent", asked=["a"], found=3),
        LaneResult(lane="domestic", asked=["a"]),
    ]
    page = MonthlyContent(news=[NewsRow(id="r1", lane="news", title=s("점검", "n1"))])
    weeks = [WeekChoice(start=date(2027, 1, 25), choice="find", looked=True)]
    now = issue("monthly", items=[news(1)], picks=["n1"], lanes=lanes, content=page,
                weeks=weeks, found_at="2027-02-01")  # fmt: skip
    notes = "\n".join(layout.sheet(now, CFG).notes)
    assert "자료는 찾았으나 싣지 않은 갈래: 특허." in notes
    assert "확인된 자료가 없는 갈래: 국내 연구." in notes
    assert "찾지 않은 갈래: 국외 연구." in notes
    assert "4주는 주간호가 없어 자료를 새로 찾았습니다." in notes


# ── 큰 숫자 ───────────────────────────────────────────────
def test_a_removed_big_number_leaves_no_empty_box():
    read = {"n1": "가상 문 40개를 놓고 창 7개를 고쳤다."}
    h = Highlight(id="h1", title=s("가상 역의 새 문", "n1"),
                  body=[s("문 40개를 놓고 창 7개를 고쳤다.", "n1")])  # fmt: skip
    page = MonthlyContent(highlights=[h])

    def made(gone=None, body=None):
        now = page if body is None else MonthlyContent(
            highlights=[h.model_copy(update={"body": body})])  # fmt: skip
        got = relations.word_instead(now, {"n1": "안전"}, read, {"h1": gone or Measure()})
        return got.highlights[0].figure

    assert made().measure.text == "40 개"
    assert made(Measure(value="40", unit="개")).measure.text == "7 개"  # 뺀 수는 다시 넣지 않는다
    assert made(body=[s("문을 놓았다.", "n1")]) == BigFigure(item="n1", word="안전")
    by_hand = [s("문을 놓았다.", "n1", by="person")]
    assert made(body=by_hand) == BigFigure()


# ── 폭과 때 ───────────────────────────────────────────────
SAID = "가상 구간의 시간이 3시간 5분에서 2시간 20분으로 줄어 45분을 줄였다."


@pytest.mark.parametrize(
    ("text", "source", "wrong"),
    [
        ("가상 구간 약 2시간대 단축", SAID, "2시간"),
        ("가상 구간 2시간 20분 단축", SAID, "2시간 20분"),
        ("가상 구간 45분 단축", SAID, ""),
        ("가상 구간 2시간 20분으로 단축", SAID, ""),
        ("비용 30% 감소", "비용이 70%에서 30%로 줄었다.", "30%"),
        ("비용 30% 감소", "비용이 70%에서 30%로, 곧 30% 감소했다.", ""),
        ("비용 30% 감소", "비용이 30% 줄었다.", ""),
        ("시간 40분 단축", "시간이 80분에서 40분으로 줄었다.", ""),  # 폭도 40분이다
    ],
)
def test_what_is_left_is_not_told_as_what_was_cut(text, source, wrong):
    assert changes.wrong_change(text, source) == wrong
    row = NewsRow(id="r1", lane="news", title=s(text, "n1"))
    got = changes.misread(MonthlyContent(news=[row]), {"n1": source})
    assert [v for _, _, v in got] == ([wrong] if wrong else [])


AHEAD = "가상부는 가상 계획을 9일 고시한다. 앞서 공청회를 8일 연다."


@pytest.mark.parametrize(
    ("text", "source", "told"),
    [
        ("가상 계획을 확정·고시했다", AHEAD, True),
        ("가상부는 가상 계획을 9일 고시한다.", AHEAD, True),
        ("가상부는 9일 고시할 예정이라고 밝혔다.", AHEAD, False),
        ("가상부는 9일 고시한다고 밝혔다.", AHEAD, False),
        ("가상 계획을 고시했다", "가상부는 9일 고시했다. 다음 계획은 20일 고시한다.", False),
        ("가상 노선이 2월 20일 개통한다.", "가상 노선이 2월 20일 개통한다.", False),
    ],
)
def test_a_day_ahead_is_not_told_as_done(text, source, told):
    assert days.mistimed(text, source, date(2027, 1, 7), MONTH.end) is told
    row = NewsRow(id="r1", lane="news", title=s(text, "n1"))
    item = news(1, published=dated(2027, 1, 7))
    got = changes.mistimed(MonthlyContent(news=[row]), {"n1": source}, {"n1": item}, MONTH)
    assert bool(got) is told


@pytest.mark.parametrize(
    ("text", "made"),
    [
        ("가상 성과 공개 예정 발표", "가상 성과 공개 예고"),
        ("가상 노선 개통 계획 발표", "가상 노선 개통 예고"),
        ("가상 기본계획 발표", "가상 기본계획 발표"),
        ("가상 역 확장 계획 발표", "가상 역 확장 계획 발표"),
    ],
)
def test_words_told_twice_are_told_once(text, made):
    assert month_answers.plainly_told(DayLine(text=s(text, "n1"))).text.text == made


# ── 도해·단위·이름 ────────────────────────────────────────
def test_the_same_small_word_under_every_bar_is_said_once():
    bars = [{"label": x, "note": "기존 방식", "fact": f"n1.f{n}"} for n, x in enumerate("가나", 1)]
    raw = {"kind": "bars", "title": "시간", "caption": "가상 시험", "sources": ["n1"], "bars": bars}
    base = {"n1": news(1, "가는 30분, 나는 20분이다.")}
    (got,) = answers.diagrams([raw], base)
    assert got.caption == "가상 시험 · 기존 방식" and {b.note for b in got.bars} == {""}
    bars[0]["note"] = "새 방식"
    (got,) = answers.diagrams([raw], base)
    assert got.caption == "가상 시험" and got.bars[1].note == "기존 방식"


def test_a_number_and_its_unit_stay_on_one_line():
    assert tight_units("길이 12.5 ㎞, 폭 3㎜") == "길이 12.5km, 폭 3mm"
    assert esc("길이 12.5 km") == "길이 12.5\u00a0km" and esc("문 40 개") == "문 40\u00a0개"
    assert esc("2027 가상 보고") == "2027 가상 보고"
    (got,) = answers.highlights([{"figure": {"fact": "n1.f1"}, "title": {"text": "길이",
        "sources": ["n1"]}, "body": []}], {"n1": news(1, "가상 길 12.5㎞를 놓았다.")})  # fmt: skip
    assert got.figure.measure.unit == "km"


@pytest.mark.parametrize(
    ("text", "made"),
    [
        ("on Seoul Subway Line 9 trains", "on 서울 지하철 9호선 trains"),
        ("Gwangju Metro Line 2", "광주 도시철도 2호선"),
        ("Line 1 of the Incheon Subway", "인천 도시철도 1호선"),
        ("Seoul Metro said", "Seoul Metro said"),  # 회사 이름일 수 있다
        ("Lindau Metro Line 3", "Lindau Metro Line 3"),
    ],
)
def test_lines_at_home_are_named_in_korean(text, made):
    assert in_home_names(text, CFG.home_names) == made


# ── 주간의 무게 ───────────────────────────────────────────
def weighty(n, weight, day=5, **update):
    return news(n, weight=weight, published=dated(2027, 1, day), **update)


def test_the_month_knows_what_the_week_put_first():
    page = WeeklyContent(
        lead=LeadArticle(title=s("핵심", "n2")),
        highlights=[Highlight(id=f"h{n}", title=s("줄", f"n{n}")) for n in (2, 3)],
    )
    week = issue(items=[news(1), news(2), news(3)], picks=["n1", "n2", "n3"], content=page)
    got, _, _ = month.collect([week], MONTH, ALIKE)
    assert [i.weight for i in got] == [0, 2, 1]
    # 다시 모아도 무게는 새로 모은 것의 것
    old = issue("monthly", items=[news(1), news(2)], next_item=3)
    done = items.joined(old, got[:2], [], "", ALIKE, {"n2"})
    assert [i.weight for i in done.items] == [0, 2]


def test_the_leads_of_the_weeks_come_first_among_the_highlights():
    rows = [weighty(1, 0), weighty(2, 1), weighty(3, 2), weighty(4, 2, title="Imagined rails",
            summary="가상 레일을 놓았다. 길다.")]  # fmt: skip
    plan = MonthPlan(
        highlights=[Suggestion(id=f"h{n}", title=f"줄 {n}", items=[f"n{n}"]) for n in (1, 2, 3)]
    )
    got = parts.weighed(plan, rows)
    assert [h.items for h in got.highlights] == [["n3"], ["n4"], ["n2"], ["n1"]]
    assert got.highlights[1].title == "가상 레일을 놓았다" and got.highlights[1].id == "h4"
    assert parts.default_picks(got, 2) == ["h3", "h4"]


def test_the_leads_are_never_cut_for_the_page_of_sources():
    rows = [weighty(n, 2 if n == 7 else 0, 5 if n < 6 else 12) for n in range(1, 9)]
    got = parts.within_sources(rows, MONTH, ["n1"], [], 1, 3, 2)
    # 핵심 기사, 핵심, 그다음 주마다 둘째
    assert [i.id for i in got] == ["n1", "n2", "n7"]
    assert "n7" in [i.id for i in parts.within_sources(rows, MONTH, ["n1"], ["n2"], 1, 1, 2)]


def test_a_full_page_gives_up_other_lines_before_a_lead():
    page = whole(4)
    row = page.flow.weeks[0]
    row.lines = [DayLine(text=s(f"줄 {n}", f"n{n}"), strong=n == 1) for n in (1, 2, 3)]
    over = [Overflow(slot=f"flow.{row.start}", by_px=9)]
    while [w for w in page.flow.weeks if w.start == row.start][0].lines != row.lines[2:]:
        page = month_fit.lighter(page, over, {"n3"})  # 굵은 줄보다도 핵심 기사가 남는다
        assert page and page.flow.weeks[0].lines[-1].text.text == "줄 3"
    done = month_fit.lighter(page, over, {"n3"})
    assert done is None or done.flow.weeks[0].lines == row.lines[2:]


def test_a_lead_that_is_not_in_the_month_is_told_with_the_reason():
    plan = MonthPlan(highlights=[Suggestion(id="h1", title="줄", items=["n2"])], picks=["h1"])
    page = MonthlyContent(
        highlights=[Highlight(id="h1", title=s("줄", "n3"), body=[s("글", "n3")])]
    )
    page.flow.weeks = whole().flow.weeks[:1]
    page.flow.weeks[0].lines = [DayLine(text=s("다른 줄", "n3"))]
    now = issue("monthly", items=[weighty(1, 2), weighty(2, 2), weighty(3, 0), weighty(4, 2)],
                picks=["n1", "n2", "n3"], plan=plan, content=page, cover=Cover())  # fmt: skip
    told = [(i.id, why) for i, why in month.unused_leads(now)]
    assert told == [
        ("n1", "이달의 핵심에 없습니다(고르지 않았습니다)"),
        ("n1", f"흐름표에 없습니다({month.UNPROVEN})"),
        ("n2", f"이달의 핵심에 없습니다({month.UNPROVEN})"),
        ("n2", f"흐름표에 없습니다({month.UNPROVEN})"),
        ("n4", "고른 소식에서 빠져 있습니다"),
    ]
    assert any("주간호의 핵심 기사" in t for t in flow.advice(now, CFG))
