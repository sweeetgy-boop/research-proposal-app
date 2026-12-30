"""소식 모으기·글 검사·확정할 수 있는가 (ADR 0147). 글은 지어낸 것이다."""

from __future__ import annotations

from datetime import date

import pytest

from rra.domain.models.periodical import (
    Cover,
    CoverTopic,
    FoundItem,
    LaneResult,
    Overflow,
    SourceDate,
    SourceFailure,
    SourceFind,
    WeekChoice,
)
from rra.domain.models.periodical_content import (
    AiProposal,
    BigFigure,
    Highlight,
    LeadArticle,
    MonthlyContent,
    NewsRow,
    ProjectProposal,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Bar, Bars, Measure
from rra.domain.models.principal import Principal
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_items as items
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_text as texts
from tests.periodicals import dated, issue, news, settings

CFG = settings()
WEEK = periods.period_of("weekly", date(2027, 1, 5))


def found(title="지어낸 철도 소식의 제목", day=5, **update) -> FoundItem:
    base = {"source": "a", "lane": "news", "title": title, "published": dated(2027, 1, day),
            "url": f"https://example.org/{title}"}  # fmt: skip
    return FoundItem(**{**base, **update})


def s(text: str, *ids: str) -> Sentence:
    return Sentence(text=text, sources=list(ids))


# ── 거르고 합치기 ────────────────────────────────────────
def choose(*rows, cfg=CFG, lane="news"):
    return items.choose({lane: [SourceFind(items=list(rows), asked=["a"])]}, WEEK, cfg)


def test_only_items_known_to_be_inside_the_period_are_kept():
    kept, lanes = choose(
        found("첫째 소식의 긴 제목", 4),
        found("둘째 소식의 긴 제목", 11),
        found("셋째 소식의 긴 제목", published=SourceDate()),
        found("넷째 소식의 긴 제목",
              published=SourceDate(value=date(2027, 1, 1), precision="month")),
    )  # fmt: skip
    assert [k.item.title for k in kept] == ["첫째 소식의 긴 제목"]
    news_lane = lanes[0]
    assert (news_lane.found, news_lane.outside, news_lane.no_date) == (1, 1, 2)


def test_the_same_news_is_one_and_keeps_where_else_it_ran():
    kept, lanes = choose(
        found(url="https://www.example.org/a/", outlet="가 매체", text="짧다"),
        found(url="http://example.org/a#top", outlet="나 매체", text="더 긴 글이다"),
        found(url="https://other.example/b", outlet="다 매체", day=6),
        found(url="https://other.example/c", outlet="라 매체", day=10),  # 닷새 뒤는 다른 소식
        found("인사", url="https://example.org/x"),
        found("인사", url="https://example.org/y"),  # 짧은 제목은 같아도 합치지 않는다
    )
    assert lanes[0].merged == 2 and len(kept) == 4
    assert kept[0].item.text == "더 긴 글이다"
    assert [a.outlet for a in kept[0].also] == ["다 매체"]


def test_one_source_does_not_fill_the_lane():
    cfg = CFG.model_copy(update={"find": CFG.find.model_copy(update={"max_items_per_lane": 3})})
    many = [found(f"많이 주는 곳의 소식 {i}번", url=f"https://a.example/{i}") for i in range(5)]
    one = found("적게 주는 곳의 소식", source="b", url="https://b.example/1")
    finds = {"news": [SourceFind(items=many), SourceFind(items=[one])]}
    kept, lanes = items.choose(finds, WEEK, cfg)
    assert [k.item.source for k in kept] == ["a", "b", "a"] and lanes[0].over == 3


def test_a_joint_release_under_other_titles_is_one():
    body = "".join(
        f"가상 노선 {n}구간의 점검 방식을 바꾸는 계획을 함께 밝혔다. "
        for n in "가나다라마바사아자차카타파하"
    )
    kept, lanes = choose(
        found("지어낸 노선 안전 점검 계획 발표", outlet="가 부처"),
        found("[자료] 지어낸 노선 안전 점검 계획 발표 - 곧 시행", outlet="나 부처", source="b"),
        found("새 점검 계획으로 더 안전하게", outlet="다 부처", source="b", text="머리글. " + body),
        found("안전한 철도를 위해 힘을 모은다", outlet="라 부처", source="b", text=body),
    )  # fmt: skip
    assert len(kept) == 2 and lanes[0].merged == 2
    assert {len(k.also) for k in kept} == {1}


@pytest.mark.parametrize(
    ("other", "update"),
    [
        ("지어낸 노선 제2차 안전 점검 계획 발표", {"outlet": "나 부처"}),  # 수가 다르다
        ("다른 노선 제1차 안전 점검 계획 발표", {"outlet": "나 부처"}),
        ("지어낸 노선 제1차 안전 점검 계획 발표 후속", {}),  # 한 기관이 낸 다른 글
        ("지어낸 노선 제1차 안전 점검 계획 발표 후속", {"outlet": "나 부처", "day": 10}),
    ],
)
def test_similar_releases_that_are_not_the_same(other, update):
    kept, _ = choose(
        found("지어낸 노선 제1차 안전 점검 계획 발표", outlet="가 부처"),
        found(other, **{"outlet": "가 부처", **update}),
    )
    assert len(kept) == 2


def test_papers_with_a_longer_title_are_other_papers():
    long = "지어낸 노선의 궤도 점검 방법과 비용"
    rows = [
        found("지어낸 노선의 궤도 점검 방법", outlet="가 학술지"),
        found(long, outlet="나 학술지"),
    ]
    assert len(choose(*rows, lane="overseas")[0]) == 2


def test_over_the_limit_the_ones_closest_to_our_fields_stay():
    cfg = CFG.model_copy(update={"find": CFG.find.model_copy(update={"max_items_per_lane": 2})})
    rows = [
        found("A trail through the hills", lane="overseas"),
        found("A study of something else", lane="overseas", text="railway track and bogie"),
        found("Bogie wear on a railway track", lane="overseas"),
    ]
    kept, lanes = choose(*rows, cfg=cfg, lane="overseas")
    assert [k.item.title[:7] for k in kept] == ["Bogie w", "A study"]
    result = next(x for x in lanes if x.lane == "overseas")
    assert (result.found, result.over) == (2, 1)


def test_refinding_keeps_numbers_picks_and_entered_items():
    old = issue(
        items=[news(1), news(2, url="https://example.org/2"), news(3, origin="entered")],
        picks=["n2"],
        next_item=4,
    )
    again = news(9, url="https://example.org/1")
    new = news(9, title="새로 나온 다른 소식의 제목", url="https://example.org/new")
    done = items.joined(old, [new, again], [], "now", 3, keep=old.picks)
    assert [i.id for i in done.items] == ["n4", "n1", "n2", "n3"] and done.next_item == 5


# ── 직접 넣기 ────────────────────────────────────────────
def entry(**update) -> items.Entry:
    base = {"url": "https://example.org/paper", "title": "지어낸 신문의 기사 제목",
            "outlet": "가상 신문", "published": "2027-01-06", "lane": "news",
            "text": "가상 노선이 최대 90분 걸린다."}  # fmt: skip
    return items.Entry(**{**base, **update})


def test_an_entered_item_keeps_numbers_but_not_its_text():
    done, item = items.entered(issue(), entry(), "요약이다.", "safety", CFG)
    assert (item.origin, item.outside, item.field) == ("entered", False, "safety")
    assert [(f.text, f.conditions) for f in item.facts] == [("90분", ["at_most"])]
    assert done.picks == [item.id]
    assert "걸린다" not in done.model_dump_json()


def test_without_text_no_number_may_be_written():
    _, item = items.entered(issue(), entry(text="", title="제3차 지어낸 계획 소식"), "", "", CFG)
    assert item.facts == []
    base = texts.ground([item], CFG)
    assert texts.person_problem("3건이 나왔다.", [item.id], base, "x").code == "number"
    assert texts.person_problem("새 계획이 나왔다.", [item.id], base, "x") is None


@pytest.mark.parametrize(
    ("published", "outside", "note"),
    [("2027. 1. 6.", False, None), ("2026-12-20", True, "조사 기간 밖(2026. 12. 20.)"),
     ("2027-01", True, "2027. 1.까지만")],
)  # fmt: skip
def test_items_outside_the_period_are_told_on_the_last_page(published, outside, note):
    done, item = items.entered(issue(), entry(published=published), "", "", CFG)
    assert item.outside is outside
    content = WeeklyContent(highlights=[Highlight(id="h1", title=s("소식이다", item.id))])
    said = layout.sheet(done.model_copy(update={"content": content}), CFG).notes
    assert any(note in n for n in said) if note else not any("[1]" in n for n in said)


@pytest.mark.parametrize(
    "bad",
    [{"url": "javascript:alert(1)"}, {"url": "ftp://example.org/a"}, {"published": "어제"},
     {"published": "2027-13-01"}, {"lane": "none"}, {"outlet": " "}, {"field": "none"},
     {"text": "가" * 20_001}, {"outlet": "가상 신문 홍길동 연구원"}],
)  # fmt: skip
def test_entries_that_are_refused(bad):
    with pytest.raises(items.EntryRejected):
        items.entry_checked(entry(**bad), CFG)


def test_entering_a_found_item_adds_its_numbers_to_the_same_number():
    old = issue(items=[news(1, url="https://example.org/paper")], next_item=2)
    done, item = items.entered(old, entry(), "새 요약", "", CFG)
    assert (item.id, item.origin, done.next_item) == ("n1", "found", 2)
    assert [f.text for f in item.facts] == ["90분"] and item.summary == "새 요약"
    assert items.without_entry(done, "n1") is None


# ── 글 검사 ──────────────────────────────────────────────
BASE = texts.ground(
    [news(1, "가상 노선의 점검이 최대 90분에서 30분으로 줄었다."), news(2, "레일을 새로 놓았다.")],
    CFG,
)


def weekly(**update) -> WeeklyContent:
    lead = LeadArticle(
        title=s("점검 방식이 바뀌었다", "n1"),
        body=[s("점검이 30분으로 줄었다.", "n1")],
        diagram=Bars(title="점검 시간", condition="최대", sources=["n1"], bars=[
            Bar(label="이전", measure=Measure(value="90", unit="분")),
            Bar(label="이후", measure=Measure(value="30", unit="분")),
        ]),
        figure=BigFigure(item="n1", measure=Measure(value="30", unit="분")),
        meaning=AiProposal(id="m", sentences=[s("작게 시험해 볼 수 있다.", "n1")], checked=True),
    )  # fmt: skip
    high = Highlight(id="h1", figure=BigFigure(item="n2", word="새 레일"),
                     title=s("레일 소식", "n2"), body=[s("레일을 새로 놓았다.", "n2")])  # fmt: skip
    return WeeklyContent(**{"highlights": [high], "lead": lead, **update})


def test_ai_text_without_ground_is_dropped():
    bad = weekly(news=[
        NewsRow(id="r1", lane="news", title=s("점검 소식", "n1"), body=[
            s("점검이 30분으로 줄었다.", "n1"), s("점검이 31분으로 줄었다.", "n1"),
            s("출처가 없다."), s("없는 소식이다.", "n9"), s("홍길동 연구원이 만들었다.", "n1"),
        ]),
        NewsRow(id="r2", lane="news", title=s("40분짜리 제목", "n1")),
    ])  # fmt: skip
    done, dropped = texts.checked(bad, BASE, CFG)
    assert [x.text for x in done.news[0].body] == ["점검이 30분으로 줄었다."]
    assert len(done.news) == 1 and len(dropped) == 5
    assert done.lead.meaning.checked is False


def test_ai_figures_step_back_to_a_word():
    lead = weekly().lead.model_copy(
        update={"figure": BigFigure(item="n1", measure=Measure(value="31", unit="분"),
                                    word="빠른 점검")}
    )  # fmt: skip
    done, _ = texts.checked(weekly(lead=lead), BASE, CFG)
    assert done.lead.figure == BigFigure(item="n1", word="빠른 점검")


def test_person_edits_are_refused_with_the_place():
    now = weekly()
    bad = now.model_copy(
        update={"highlights": [now.highlights[0].model_copy(
            update={"body": [s("레일을 5km 놓았다.", "n2")]})]}
    )  # fmt: skip
    with pytest.raises(texts.TextRejected) as told:
        texts.edited(now, bad, BASE, CFG)
    (problem,) = told.value.problems
    assert (problem.code, problem.slot) == ("number", "highlights.h1")
    assert "5km" in problem.text and problem.quote == "레일을 5km 놓았다."


def test_changing_a_proposal_takes_its_check_away():
    now = weekly()
    assert texts.edited(now, now, BASE, CFG).lead.meaning.checked is True
    meaning = now.lead.meaning.model_copy(update={"sentences": [s("크게 해 볼 수 있다.", "n1")]})
    changed = now.model_copy(update={"lead": now.lead.model_copy(update={"meaning": meaning})})
    done = texts.edited(now, changed, BASE, CFG)
    assert done.lead.meaning.checked is False
    assert done.lead.meaning.sentences[0].by == "person" and texts.person_wrote(done)
    # 확인 표시를 직접 보내도 듣지 않는다
    plain = now.model_copy(deep=True)
    plain.lead.meaning.checked = False
    assert texts.edited(plain, now, BASE, CFG).lead.meaning.checked is False


def test_bold_phrases_stay_only_while_they_are_in_the_text():
    text = "점검이 30분으로 줄고 레일을 새로 놓았다."
    assert texts.bold_in(text, ["30분", "없는 말", text, "30분으로", " 새로 ", "점검이"]) == [
        "30분", "새로",
    ]  # fmt: skip
    now = weekly()
    bold = now.model_copy(deep=True)
    bold.lead.body[0].bold = ["30분", "줄었다"]
    bold.lead.meaning.sentences[0].bold = ["작게"]
    done = texts.edited(now, bold, BASE, CFG)
    assert done.lead.body[0].bold == ["30분", "줄었다"] and done.lead.body[0].by == "ai"
    assert done.lead.meaning.checked is True  # 굵기만 바꾼 것은 글이 바뀐 것이 아니다
    again = done.model_copy(deep=True)
    again.lead.body[0].text = "점검이 30분으로 바뀌었다."
    assert texts.edited(done, again, BASE, CFG).lead.body[0].bold == ["30분"]


def test_letters_the_font_lacks_are_told_with_their_place():
    now = weekly()
    now.lead.body = [s("점검이 𠮷 달라졌다.", "n1")]
    sheet = layout.sheet(full(content=now, cover=Cover(title="빠른 𠮷 점검")), CFG)
    told = flow.missing_glyphs(sheet, ["𠮷"])
    assert len(told) == 2 and told[0].startswith("표지: ") and "𠮷" in told[1]
    assert flow.missing_glyphs(sheet, []) == []


def test_recheck_covers_every_kind_of_text():
    assert texts.recheck(weekly(), Cover(title="빠른 점검"), BASE, CFG) == []
    now = weekly()
    lead = now.lead.model_copy(update={
        "body": [s("점검이 90분 걸렸다.", "n1")],
        "diagram": now.lead.diagram.model_copy(update={"condition": ""}),
        "figure": BigFigure(item="n1", measure=Measure(value="31", unit="분")),
    })  # fmt: skip
    cover = Cover(title="90분 점검", subtitle="45분이 줄다", topic="t1",
                  topics=[CoverTopic(id="t1", title="점검", items=["n1"])])  # fmt: skip
    told = texts.recheck(now.model_copy(update={"lead": lead}), cover, BASE, CFG)
    assert {(p.code, p.slot) for p in told} == {
        ("condition", "lead.body"), ("condition", "lead.diagram"), ("figure", "lead.figure"),
        ("condition", "cover.title"), ("number", "cover.subtitle"),
    }  # fmt: skip
    assert all(p.label for p in told)


def test_a_proposals_plan_may_use_only_the_numbers_of_its_ground():
    def told(**update):
        p = ProjectProposal(**{"id": "p1", "title": "점검 줄이기", "work": "자료를 모은다.",
                               "use": "점검에 쓴다.", "basis": [s("30분으로 줄었다.", "n1")],
                               **update})  # fmt: skip
        return [x.code for x in texts.recheck(MonthlyContent(proposals=[p]), Cover(), BASE, CFG)]

    assert told() == []
    assert told(work="30분 안에 마친다.") == []
    assert told(work="10분 안에 마친다.") == ["number"]


# ── 확정 ─────────────────────────────────────────────────
def full(**update):
    return issue(**{
        "items": list(BASE.items.values()), "picks": ["n1", "n2"], "content": weekly(),
        "cover": Cover(title="빠른 점검", image="default"), **update,
    })  # fmt: skip


def codes(i, overflows=()):
    return {p.code for p in flow.fix_problems(i, CFG, overflows)}


def test_what_keeps_an_issue_from_being_fixed():
    assert codes(full()) == set()
    assert codes(full(cover=Cover())) == {"no_cover", "no_cover_title"}
    assert codes(full(picks=["n1"])) == {"dropped_source"}
    assert codes(full(picks=[])) == {"no_picks", "dropped_source"}
    assert codes(full(content=None)) == {"no_content"}
    assert codes(full(), [Overflow(slot="lead.body", by_px=3)]) == {"overflow"}
    pushed = Overflow(slot="lead.meaning", by_px=3, longest="lead.body")
    alone = Overflow(slot="lead.body", by_px=3, longest="lead.body")
    told = [p.text for p in flow.overflow_problems(full(), [pushed, alone])]
    assert "가장 긴 칸은 ‘핵심 기사 글’" in told[0] and "가장 긴" not in told[1]
    now = weekly()
    now.lead.meaning.checked = False
    assert codes(full(content=now)) == {"unchecked"}
    bare = now.lead.model_copy(update={"body": [s("출처가 없다.")]})
    assert "no_source" in codes(full(content=now.model_copy(update={"lead": bare})))


def test_who_may_do_what():
    guest, staff, admin = (Principal(kind=k, id="x") for k in ("guest", "staff", "admin"))
    assert flow.allows(guest, "see_fixed") and not flow.allows(guest, "see_draft")
    assert not flow.allows(guest, "make")
    assert all(flow.allows(w, a) for w in (staff, admin) for a in ("see_draft", "make"))


def test_numbers_go_on_and_stay():
    taken = {1: "weekly-20270104", 2: "weekly-20270111"}
    assert flow.next_number(taken, "weekly-20270118") == 3
    assert flow.next_number(taken, "weekly-20270104") == 1
    assert flow.next_number({}, "x") == 1


def test_empty_lanes_say_nothing_found_or_not_reached():
    failed = SourceFailure(source="b", reason="connection")
    now = full(lanes=[
        LaneResult(lane="news", asked=["a"], found=2),
        LaneResult(lane="domestic", asked=["a"]),
        LaneResult(lane="overseas", asked=["b"], failed=[failed]),
        LaneResult(lane="patent", asked=["a"], found=3),
    ])  # fmt: skip
    assert {g.lane: g.text for g in layout.gaps(now, CFG)} == {
        "domestic": "이번 주 확인된 자료 없음",
        "overseas": "이번 주 자료를 확인하지 못함",
        "patent": "이번 주 고른 소식 없음",
    }


def test_numbers_are_printed_in_the_order_they_appear():
    sheet = layout.sheet(full(), CFG)
    assert sheet.numbers == {"n2": 1, "n1": 2}
    assert [x.number for x in sheet.sources] == [1, 2]
    assert sheet.issue_label == "호수 미정" and sheet.palette.id == "navy"
    assert sheet.sources[0].text.startswith("가상 매체, ")


# ── 월간의 재료 ──────────────────────────────────────────
def test_a_month_gathers_its_weeks_and_tells_the_missing_ones():
    first = issue(items=[news(1), news(2, url="https://x.example/2")], picks=["n1"],
                  number=1, lanes=[LaneResult(lane="news", asked=["a"], found=2)])  # fmt: skip
    second = issue(
        day=date(2027, 1, 12), number=2, picks=["n1", "n2"],
        items=[news(1, published=dated(2027, 1, 7)),
               news(2, title="둘째 주의 새 소식 제목", url="https://x.example/9")],
        lanes=[LaneResult(lane="news", asked=["a", "b"], found=1)],
    )  # fmt: skip
    items_, lanes, made = month.collect([second, first], days=3)
    assert [i.title for i in items_] == [news(1).title, "둘째 주의 새 소식 제목"]
    assert (lanes[0].found, lanes[0].asked) == (3, ["a", "b"])
    assert {m.number for m in made} == {1, 2}
    whole = issue("monthly", weeks=[WeekChoice(start=date(2027, 1, 18), choice="skip")])
    left = month.choices(whole, {first.id, second.id})
    assert [(w.start.day, w.choice) for w in left] == [(18, "skip"), (25, "")]


def test_the_app_writes_the_weeks_of_the_flow_table():
    whole = issue("monthly", day=date(2026, 12, 10))
    done = month.with_weeks(MonthlyContent(), whole, {})
    assert [w.start.isoformat() for w in done.flow.weeks] == [
        "2026-11-30", "2026-12-07", "2026-12-14", "2026-12-21", "2026-12-28",
    ]  # fmt: skip


def test_only_the_month_has_words_for_a_week_without_news():
    assert CFG.wording.empty_week == "확인된 소식 없음"
    assert layout.sheet(issue("monthly"), CFG).empty_week == CFG.wording.empty_week
    assert layout.sheet(full(), CFG).empty_week == ""
