"""소식 모으기·글 검사·확정할 수 있는가 (ADR 0147). 글은 지어낸 것이다."""

from __future__ import annotations

import json
from datetime import date

import pytest

from rra.domain.models.periodical import (
    Cover,
    CoverTopic,
    FoundItem,
    LaneResult,
    NewsItem,
    Overflow,
    SourceDate,
    SourceFailure,
    SourceFind,
    WeekChoice,
)
from rra.domain.models.periodical_content import (
    AiProposal,
    BigFigure,
    DayLine,
    DeepArticle,
    Highlight,
    LeadArticle,
    MonthFlow,
    MonthlyContent,
    NewsRow,
    NoteBlock,
    ProjectProposal,
    Sentence,
    Stage,
    StageCase,
    WeeklyContent,
    WeekRow,
)
from rra.domain.models.periodical_diagram import Bar, Bars, Measure
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.models.principal import Principal
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_items as items
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.periodical_numbers import facts_in
from tests.periodicals import dated, issue, news, settings

CFG = settings()
ALIKE = items.sameness(CFG)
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


def test_a_joint_release_under_other_titles_is_told_not_merged():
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
    assert len(kept) == 4 and lanes[0].merged == 0
    told = items.look_alikes([k.item for k in kept], ALIKE)
    assert len(told) == 2 and "가 부처" in told[0] and "라 부처" in told[1]


@pytest.mark.parametrize(
    ("other", "n"),
    [
        ("「지어낸 노선」 고장, 1.5배 줄어", 1),  # 띄어쓰기·괄호·쉼표만 다르다
        ("지어낸 노선 고장 15배 줄어", 2),
        ("지어낸 노선 고장 1.5배 줄어?", 2),
        ("지어낸 노선 고장 1.5배 줄어들 듯", 2),
        ("지어낸 노선 고장 -1.5배 줄어", 2),
    ],
)
def test_only_an_equal_title_is_merged(other, n):
    kept, _ = choose(
        found("지어낸 노선 고장 1.5배 줄어", outlet="가 부처"), found(other, outlet="나 부처")
    )
    assert len(kept) == n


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
    done = items.joined(old, [new, again], [], "now", ALIKE, keep=old.picks)
    assert [i.id for i in done.items] == ["n4", "n1", "n2", "n3"] and done.next_item == 5


# ── 직접 넣기 ────────────────────────────────────────────
def entry(**update) -> items.Entry:
    base = {"url": "https://example.org/paper", "title": "지어낸 신문의 기사 제목",
            "outlet": "가상 신문", "published": "2027-01-06", "lane": "news",
            "text": "가상 노선이 최대 90분 걸린다."}  # fmt: skip
    return items.Entry(**{**base, **update})


def test_an_entered_item_keeps_numbers_but_not_its_text():
    done, item, _ = items.entered(issue(), entry(), "요약이다.", "safety", CFG)
    assert (item.origin, item.outside, item.field) == ("entered", False, "safety")
    assert [(f.text, f.conditions) for f in item.facts] == [("90분", ["at_most"])]
    assert done.picks == [item.id]
    assert "걸린다" not in done.model_dump_json()


def test_without_text_no_number_may_be_written():
    _, item, _ = items.entered(issue(), entry(text="", title="제3차 지어낸 계획 소식"), "", "", CFG)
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
    done, item, _ = items.entered(issue(), entry(published=published), "", "", CFG)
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


@pytest.mark.parametrize(
    "found_one",
    [{"url": "https://example.org/paper"}, {"title": "지어낸 신문의 기사 제목"}],
)
def test_an_entered_article_is_always_a_line_of_its_own(found_one):
    old = issue(items=[news(1, "역 3곳을 고쳤다.", **found_one)], next_item=2)
    done, item, told = items.entered(old, entry(), "새 요약", "", CFG)
    assert (item.id, item.origin, done.next_item) == ("n2", "entered", 3)
    assert done.items[0] == old.items[0]  # 찾은 자료에 신문의 수가 붙지 않는다
    assert len(told) == 1 and "같은 소식일 수" in told[0]
    # 다시 찾아도 둘은 따로 남는다
    again = items.joined(done, [old.items[0]], [], "now", ALIKE, keep=done.picks)
    assert {i.id: i.outlet for i in again.items} == {"n1": "가상 매체", "n2": "가상 신문"}


def test_the_same_page_entered_again_is_asked_about():
    first, item, _ = items.entered(issue(), entry(), "", "", CFG)
    with pytest.raises(items.EntryRejected) as told:
        items.entered(first, entry(text="역 7곳을 고쳤다."), "", "", CFG)
    assert told.value.code == "same_entry"
    done, new, _ = items.entered(first, entry(text="역 7곳이다.", replace=True), "", "", CFG)
    assert [i.id for i in done.items] == [item.id] and [f.text for f in new.facts] == ["7곳"]
    # 한 쪽에 기사가 여럿이면 조각으로 나뉜다
    two, other, _ = items.entered(first, entry(url="https://example.org/paper#2"), "", "", CFG)
    assert other.id != item.id and len(two.items) == 2


def test_two_papers_of_one_article_stay_apart():
    first, _, _ = items.entered(issue(), entry(), "", "", CFG)
    done, _, told = items.entered(
        first, entry(url="https://other.example/a", outlet="다른 신문"), "", "", CFG
    )
    assert [i.outlet for i in done.items] == ["가상 신문", "다른 신문"] and told


def test_names_in_a_source_title_must_be_taken_out():
    title = "홍길동 가상공사 사장, 새 노선 3곳 발표"
    done, item, told = items.entered(issue(), entry(title=title), "", "", CFG)
    assert items.NAMED_TITLE in told
    assert [(p.code, p.slot) for p in flow.name_problems(done)] == [("item_title", "items.n1")]
    assert "item_title" in {p.code for p in flow.fix_problems(done, CFG)}
    for bad in (
        "홍길동 사장, 새 노선 발표",
        "가상공사, 새 노선 4곳 발표",
        "가상공사, 새 노선 발표",  # 수를 뺐다
        "가상공사, 낡은 노선 3곳 발표",
        "새 노선 3곳, 가상공사 발표",  # 차례를 바꿨다
        "  ",
        "…",
    ):
        with pytest.raises(items.EntryRejected):
            items.retitled(done, item.id, bad, CFG)
    better = items.retitled(done, item.id, "가상공사, 새 노선 3곳 발표", CFG)
    assert flow.name_problems(better) == []
    assert better.items[0].title_before == "○○○ 가상공사 사장, 새 노선 3곳 발표"
    assert any("출처 제목을 고침" in t for t in flow.advice(better, CFG))
    assert "홍길동" not in better.model_dump_json()
    again = items.retitled(better, item.id, "가상공사 사장, 새 노선 3곳 발표", CFG)
    assert again.items[0].title == "가상공사 사장, 새 노선 3곳 발표"  # 뺀 말을 되돌린다
    assert items.retitled(done, "n9", "제목", CFG) is None


@pytest.mark.parametrize(
    ("word", "ok"),
    [("연기", 0), ("취소", 0), ("검토", 0), ("부결", 0), ("미정", 0), ("일부", 0), ("안", 0),
     ("못", 0), ("없어", 0), ("최대", 0), ("앞둔", 0), ("홍길동", 1), ("검토위원장", 1),
     ("안전", 1)],
)  # fmt: skip
def test_a_word_that_turns_the_news_stays_in_the_title(word, ok):
    old = issue(items=[news(1, title=f"가상공사 새 노선 {word} 소식")], next_item=2)
    if ok:
        assert items.retitled(old, "n1", "가상공사 새 노선 소식", CFG).items[0].retitled
    else:
        with pytest.raises(items.EntryRejected, match=word):
            items.retitled(old, "n1", "가상공사 새 노선 소식", CFG)


def test_a_corrected_title_stays_when_found_again():
    before = "가상공사 홍길동 사장 새 노선 발표"
    old = issue(items=[news(1, title=before)], picks=["n1"], next_item=2)
    old = items.retitled(old, "n1", "가상공사 새 노선 발표", CFG)
    # 그쪽이 제목을 바꿨으면("연기") 고친 제목으로 덮지 않는다
    for title, kept in ((before, "가상공사 새 노선 발표"), (f"{before} 연기", f"{before} 연기")):
        found_now = [news(9, title=title, url="https://example.org/1")]
        done = items.joined(old, found_now, [], "now", ALIKE, ["n1"])
        assert [(i.id, i.title, i.retitled) for i in done.items] == [("n1", kept, kept != title)]


# ── 같은 소식인가 ────────────────────────────────────────
@pytest.mark.parametrize("word", ["연기", "중단", "취소", "철회", "재개", "무산", "재추진", "보류"])
def test_news_that_turned_is_other_news(word):
    title = "지어낸 노선의 둘째 구간 개통식 개최"
    for after, told in ((word, 0), ("안내", 1)):
        kept, _ = choose(
            found(title, outlet="가 부처"), found(f"{title} {after}", outlet="나 부처")
        )
        assert len(kept) == 2
        assert len(items.look_alikes([k.item for k in kept], ALIKE)) == told, after


@pytest.mark.parametrize("lane", ["patent", "domestic", "overseas"])
def test_papers_and_patents_are_the_same_only_by_number(lane):
    def one(url, **update):
        return found("궤도 점검 장치와 그 방법", lane=lane, url=url, **update)

    kept, _ = choose(
        one("https://doi.org/10.8080/1020270000001"),
        one("https://doi.org/10.8080/1020270000002"),  # 제목이 같은 다른 출원
        one("https://openalex.org/W1"),
        one("https://openalex.org/W2"),
        lane=lane,
    )
    assert len(kept) == 4
    kept, _ = choose(
        one("https://doi.org/10.1234/abc", text="짧다"),
        one("https://publisher.example/doi/10.1234/ABC", text="더 긴 글이다"),
        lane=lane,
    )
    assert len(kept) == 1


def test_a_picked_line_keeps_its_own_source():
    """같은 소식을 다른 매체에서 다시 찾아도 고른 줄의 출처와 수가 바뀌지 않는다."""
    old = issue(items=[news(1, "역 3곳이다.")], picks=["n1"], next_item=2)
    other = news(9, "역 9곳이다.", title=news(1).title, url="https://b.example/1", outlet="나")
    done = items.joined(old, [other], [], "now", ALIKE, keep=["n1"])
    assert done.items == old.items
    free = items.joined(old, [other], [], "now", ALIKE, keep=[])
    assert [(i.id, i.outlet) for i in free.items] == [("n2", "나")]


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


# ── 사람이 고친 표시 ─────────────────────────────────────
def monthly_content() -> MonthlyContent:
    one = s("점검이 최대 90분 걸린다.", "n1")
    row = WeekRow(start=date(2027, 1, 4), end=date(2027, 1, 10), lines=[DayLine(text=one)])
    chart = Bars(title="점검 시간", condition="최대", sources=["n1"], bars=[
        Bar(label="이전", measure=Measure(value="90", unit="분")),
        Bar(label="이후", measure=Measure(value="30", unit="분")),
    ])  # fmt: skip
    return MonthlyContent(
        highlights=[Highlight(id="h1", figure=BigFigure(item="n2", word="새 레일"), title=one,
                              body=[one])],
        flow=MonthFlow(lead=[one], weeks=[row]),
        deep=DeepArticle(title=one, body=[one], diagrams=[chart],
                         dark=NoteBlock(id="dark", title=one, body=[one]),
                         stages=[Stage(id="s1", name="점검", note="점검이 바뀐다.",
                                       cases=[StageCase(name="가상 노선", text=one)])],
                         notes=[NoteBlock(id="b1", title=one, body=[one])]),
        news=[NewsRow(id="r1", lane="news", title=one, body=[one])],
        insights=[one],
        proposals=[ProjectProposal(id="p1", title="점검 줄이기", work="자료를 모은다.",
                                   use="점검에 쓴다.", basis=[one])],
    )  # fmt: skip


def places(x, at=()):
    """저장 모양의 글 모두 — [(가는 길, 글)]."""
    pairs = x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ()
    for k, v in pairs:
        if isinstance(v, str):
            yield (*at, k), v
        else:
            yield from places(v, (*at, k))


@pytest.mark.parametrize("make", [weekly, monthly_content])
def test_every_change_by_a_person_is_remembered(make):
    now = make()
    assert not texts.person_wrote(texts.edited(now, now, BASE, CFG))
    raw = now.model_dump(mode="json")
    fixed = {"kind", "id", "type", "lane", "item", "start", "end", "issue", "by", "value", "unit"}
    fixed.add("about")  # 서버가 적는다
    free = [p for p, text in places(raw) if p[-1] not in fixed and "sources" not in p]
    assert len(free) > 8
    for path in free:
        changed = json.loads(json.dumps(raw))
        at = changed
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = {"condition": "최대로", "word": "새 말"}.get(path[-1], "새로 적은 말")
        done = texts.edited(now, type(now).model_validate(changed), BASE, CFG)
        assert texts.person_wrote(done), path
        # 한 번 고쳤으면 다음 저장에서도, 보내온 표시와 관계없이 남는다
        said_no = done.model_copy(update={"hand_edited": False})
        assert texts.person_wrote(texts.edited(done, said_no, BASE, CFG)), path


def test_removing_a_line_is_also_a_change():
    now = weekly()
    assert texts.person_wrote(texts.edited(now, weekly(highlights=[]), BASE, CFG))


def test_ai_writing_clears_the_mark():
    done, _ = texts.checked(weekly(hand_edited=True), BASE, CFG)
    assert not texts.person_wrote(done)


# ── 요약 ─────────────────────────────────────────────────
def test_a_summary_copied_from_the_article_is_blanked():
    body = (
        "가상 노선의 새 점검 방식은 밤에만 하던 일을 낮으로 옮겨 일하는 사람의 부담을 덜고 비용도"
        " 줄인다."
    )
    title = "가상 노선, 점검 방식 바꿔"

    def summary(text, title=title):
        return texts.summary_or_blank(text, title, "가상 신문", body, 200)

    assert summary(body) == ""
    assert summary("점검을 바꿨다. " + body.replace(" ", "  ")) == ""  # 띄어쓰기만 다른 것도
    assert summary("점검 시간을 밤에서 낮으로 바꿔 부담과 비용을 줄였다.") != ""
    assert summary(body, title=body) == body  # 제목과 겹치는 것은 괜찮다
    assert summary("짧은 요약이다. " * 200) == ""  # 너무 길면 그 건만 비운다


# ── 막지 않고 알리는 것 ──────────────────────────────────
def test_boasts_that_are_not_in_the_source_are_told_not_blocked():
    now = weekly()
    changed = now.model_copy(deep=True)
    changed.highlights[0].body = [s("세계 최초로 레일을 놓았다.", "n2")]
    done = texts.edited(now, changed, BASE, CFG)
    told = flow.advice(full(content=done), CFG)
    assert any("세계 최초" in t for t in told) and codes(full(content=done)) == set()
    # 자료의 글에 그 말이 있으면 조용하다
    known = [i if i.id != "n2" else i.model_copy(update={"terms": ["세계 최초"]})
             for i in BASE.items.values()]  # fmt: skip
    assert not any("세계 최초" in t for t in flow.advice(full(content=done, items=known), CFG))
    cover = Cover(title="유일한 점검", image="default")
    assert any("표지 제목" in t and "유일" in t for t in flow.advice(full(cover=cover), CFG))


def test_a_shortened_title_does_not_back_a_boast():
    title = "세계 가상연구원 최초 점검 장치 소개"
    old = full(items=[BASE.items["n1"], news(2, "레일을 새로 놓았다.", title=title)])
    shorter = items.retitled(old, "n2", "세계 최초 점검 장치 소개", CFG)
    now = weekly()
    now.highlights[0].body = [s("세계 최초로 레일을 놓았다.", "n2")]
    done = texts.edited(weekly(), now, BASE, CFG)
    told = flow.advice(shorter.model_copy(update={"content": done}), CFG)
    assert any("자료에서 찾지 못한 말" in t and "세계 최초" in t for t in told)


def test_the_terms_of_an_article_hold_no_names():
    assert items.terms_in("홍길동 가상공사 사장은 세계 최초로 가상연구원과 놓았다고 했다.") == [
        "세계 최초", "가상공사", "가상연구원",
    ]  # fmt: skip
    # 꼬리말이 없는 이름은 사람일 수 있다. 회사 표시가 있으면 회사다
    assert items.terms_in(
        "홍길동이 개발한 장치를 임꺽정과 함께 살폈다. ㈜가상기술이 만들었다."
    ) == ["가상기술"]
    many = " ".join(f"{a}{b}가상공단" for a in "가나다라마바" for b in "가나다라마바사")
    assert len(items.terms_in(many)) == 30
    _, item, _ = items.entered(issue(), entry(), "", "", CFG)
    assert item.terms == []  # 직접 넣은 기사는 담지 않는다


def test_the_place_of_a_dropped_text_is_told():
    now = weekly()
    slot = f"highlights.{now.highlights[0].id}"
    assert flow.left_out(now, [slot, "lead.body", "lead.body", "news.r9"]) == (
        "한눈에 1번째 소식 1곳, 핵심 기사 글 2곳, 실리지 않은 분야별 소식 1곳"
    )


def test_a_thin_issue_is_told_not_blocked():
    told = flow.advice(full(), CFG)
    assert "핵심 소식: 3가지 가운데 1가지만 있습니다." in told
    assert any("비어 있는 칸" in t and "분야별 소식" in t for t in told)
    whole = " ".join(flow.thin(MonthlyContent(), CFG))
    for word in ("핵심 소식: 5", "단계: 4", "시사점이 없", "과제 제안이 없"):
        assert word in whole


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
    assert all(flow.allows(who, "see_fixed") for who in (guest, staff, admin))
    assert [flow.allows(who, "make") for who in (guest, staff, admin)] == [False, False, True]
    draft = issue(content=weekly())
    on = settings(staff_sees_draft=True)
    assert not PeriodicalSettings().staff_sees_draft
    assert flow.reads_draft(staff, draft, on) and not flow.reads_draft(staff, draft, settings())
    assert not flow.reads_draft(guest, draft, on)
    for more in ({"published": 1}, {"content": None}):  # 확정본을 읽거나, 읽을 글이 없다
        assert not flow.reads_draft(staff, draft.model_copy(update=more), on)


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
def whole_month():
    return periods.period_of("monthly", date(2027, 1, 5))


def test_a_week_over_two_months_gives_each_month_its_own_days():
    rows = [
        news(1, published=dated(2026, 12, 31), title="지어낸 연말의 소식", url="https://x.example/1"),
        news(2, published=dated(2027, 1, 1), title="가상 새해의 다른 일", url="https://x.example/2"),
        news(3, published=SourceDate(raw="2027-01", value=date(2027, 1, 1), precision="month"),
             title="달까지만 아는 기사", url="https://x.example/3", origin="entered", outside=True),
    ]  # fmt: skip
    lane = LaneResult(lane="news", asked=["a"], found=2)
    week = issue(
        day=date(2026, 12, 30), items=rows, picks=["n1", "n2", "n3"], number=5, lanes=[lane]
    )

    def of(day):
        got, lanes, made = month.collect([week], periods.period_of("monthly", day), ALIKE)
        assert len(made) == 1
        return [(i.title, i.outside) for i in got], lanes[0].found

    assert of(date(2026, 12, 10)) == ([("지어낸 연말의 소식", False)], 1)
    told, found = of(date(2027, 1, 10))
    assert told == [("가상 새해의 다른 일", False), ("달까지만 아는 기사", False)] and found == 1


def test_a_month_counts_what_is_outside_by_the_month():
    week = issue(
        items=[
            news(1, published=dated(2027, 1, 20), outside=True, origin="entered"),
            news(2, published=SourceDate(raw="모름"), outside=True, origin="entered"),
        ],
        picks=["n1", "n2"],
    )
    got, _, _ = month.collect([week], whole_month(), ALIKE)
    assert [i.outside for i in got] == [False, True]


def test_merged_weeks_keep_the_numbers_of_one_source_only():
    a = issue(items=[news(1, "역 3곳이다.")], picks=["n1"], number=1)
    twin = news(1, "역 9곳이다.", url="https://b.example/1", outlet="나 매체")
    b = issue(day=date(2027, 1, 12), items=[twin], picks=["n1"], number=2)
    (got,), _, _ = month.collect([a, b], whole_month(), ALIKE)
    assert [f.text for f in got.facts] == ["3곳"] and got.also[0].outlet == "나 매체"
    # 직접 넣은 기사는 찾은 자료와 합치지 않고, 다시 모아도 늘지 않는다
    hand = news(1, "역 9곳이다.", origin="entered", url="https://example.org/1")
    c = issue(day=date(2027, 1, 12), items=[hand], picks=["n1"], number=2)
    got, _, _ = month.collect([a, c], whole_month(), ALIKE)
    assert len(got) == 2
    once = items.joined(issue("monthly"), got, [], "now", ALIKE, [])
    twice = items.joined(once, got, [], "now", ALIKE, [])
    assert [i.id for i in twice.items] == [i.id for i in once.items]


@pytest.mark.parametrize(
    ("body", "day", "sure"),
    [
        ("가상 역은 지난 4일 문을 열었다.", date(2027, 1, 4), True),
        ("가상 역은 1월 4일 문을 열었다.", date(2027, 1, 4), True),
        ("가상 역은 지난 4일 문을 열었다.", date(2027, 1, 3), False),
        ("가상 역은 지난 4일 문을 열었다.", date(2026, 12, 4), False),  # 이미 이달 4일이 지났다
        ("가상 지침을 30일 고시한다.", date(2027, 1, 30), True),
        ("가상 역은 지난 30일 문을 열었다.", date(2026, 12, 30), True),
        ("가상 역은 지난 30일 문을 열었다.", date(2026, 11, 30), False),
        ("가상 역은 2026년 1월 4일 문을 열었다.", date(2027, 1, 4), False),
        ("가상 역을 4일 동안 고쳤다.", date(2027, 1, 4), False),
        ("가상 역을 14일 이내에 고친다.", date(2027, 1, 14), False),
        ("가상 역을 고쳤다.", date(2027, 1, 4), False),
    ],
)
def test_a_day_written_by_a_person_must_be_in_the_facts(body, day, sure):
    item = news(1, body, published=dated(2027, 1, 13))
    row = periods.period_of("weekly", day)
    line = DayLine(text=s("소식이다.", "n1"), day=day, happened=True)
    page = MonthlyContent(
        flow=MonthFlow(weeks=[WeekRow(start=row.start, end=row.end, lines=[line])])
    )
    known, unsure = month.told_days(page, {"n1": item}, set())
    assert (known, bool(unsure)) == (({(day, "n1")}, False) if sure else (set(), True))
    # 전에 확인해 둔 날은 다시 묻지 않는다
    assert month.told_days(page, {"n1": item}, {(day, "n1")}) == (set(), [])


def test_a_line_in_the_wrong_week_is_refused_and_left_out():
    known = {"n1": news(1), "n2": news(2, published=dated(2027, 1, 13))}
    whole = issue("monthly", items=list(known.values()), picks=["n1", "n2"])

    def flow_of(start, end, *ids):
        lines = [DayLine(text=s("소식이다.", i)) for i in ids]
        return MonthlyContent(flow=MonthFlow(weeks=[WeekRow(start=start, end=end, lines=lines)]))

    first = flow_of(date(2027, 1, 4), date(2027, 1, 10), "n1", "n2")
    assert month.misplaced(first, whole, known) == [("flow.2027-01-04", "소식이다.")]
    done = month.with_weeks(first, whole, known)
    assert [x.day for x in done.flow.weeks[1].lines] == [date(2027, 1, 5)]
    told = flow.fix_problems(whole.model_copy(update={"content": first}), CFG)
    assert "week" in {p.code for p in told}
    other = flow_of(date(2026, 11, 2), date(2026, 11, 8), "n1")  # 이 달에 없는 주
    assert len(month.misplaced(other, whole, known)) == 1


def test_a_month_gathers_its_weeks_and_tells_the_missing_ones():
    first = issue(items=[news(1), news(2, url="https://x.example/2")], picks=["n1"],
                  number=1, lanes=[LaneResult(lane="news", asked=["a"], found=2)])  # fmt: skip
    second = issue(
        day=date(2027, 1, 12), number=2, picks=["n1", "n2"],
        items=[news(1, published=dated(2027, 1, 7)),
               news(2, title="둘째 주의 새 소식 제목", url="https://x.example/9")],
        lanes=[LaneResult(lane="news", asked=["a", "b"], found=1)],
    )  # fmt: skip
    items_, lanes, made = month.collect([second, first], whole_month(), ALIKE)
    assert [i.title for i in items_] == [news(1).title, "둘째 주의 새 소식 제목"]
    assert (lanes[0].found, lanes[0].asked) == (3, ["a", "b"])
    assert {m.number for m in made} == {1, 2}
    whole = issue("monthly", weeks=[WeekChoice(start=date(2027, 1, 18), choice="skip")])
    left = month.choices(whole, {first.id, second.id})
    assert [(w.start.day, w.choice) for w in left] == [(1, ""), (18, "skip"), (25, "")]


def test_the_app_writes_the_weeks_of_the_flow_table():
    whole = issue("monthly", day=date(2026, 12, 10))
    done = month.with_weeks(MonthlyContent(), whole, {})
    assert [w.start.isoformat() for w in done.flow.weeks] == [
        "2026-12-01", "2026-12-07", "2026-12-14", "2026-12-21", "2026-12-28",
    ]  # fmt: skip


def test_only_the_month_has_words_for_a_week_without_news():
    assert CFG.wording.empty_week == "확인된 소식 없음"
    assert layout.sheet(issue("monthly"), CFG).empty_week == CFG.wording.empty_week
    assert layout.sheet(full(), CFG).empty_week == ""


def test_a_dropped_trial_from_an_english_source_blocks_fixing():
    text = "In laboratory tests, cost fell by 41%, and noise fell by 23%."
    facts = facts_in(text, conditions=CFG.conditions)
    issue = full()
    items = [i.model_copy(update={"summary": "", "facts": facts}) for i in issue.items]
    for said, blocked in (("소음이 23% 줄었다.", True), ("시험에서 소음이 23% 줄었다.", False)):
        now = weekly()
        now.lead.body = [s(said, "n1")]
        made = issue.model_copy(update={"items": items, "content": now})
        told = {(p.code, p.slot) for p in flow.fix_problems(made, CFG)}
        assert (("condition", "lead.body") in told) is blocked


ABROAD = (
    "Lindau University and the Valensk Institute of Track Research tested a first rail pad. "
    "The National Railway Act and AI were discussed by the railway institute, and the Ministry of "
    "Transport agreed."
)


def _abroad():
    foreign = [
        NewsItem(
            id=f"n{n}", lane="overseas", source="fake", title="A rail pad", outlet="Example",
            published=SourceDate(raw="2027-01-05", value=date(2027, 1, 5), precision="day"),
        )
        for n in (1, 2)
    ]  # fmt: skip
    return texts.ground(foreign, CFG, {"n1": ABROAD, "n2": "A rail pad was tested."})


def _kept(said: str, source: str = "n1") -> bool:
    body = [s(said, source)]
    done, _ = texts.checked(WeeklyContent(lead=LeadArticle(body=body)), _abroad(), CFG)
    return bool(done.lead.body)


@pytest.mark.parametrize(
    "said",
    [
        "린다우대학교(Lindau University)가 시험했다.",
        "린다우대학교 (Lindau University)가 시험했다.",
        "발렌스크(Valensk)의 한 대학이 시험했다.",
        "발렌스크 선로연구소(Valensk Institute of Track Research)가 시험했다.",
        "교통부(Ministry of Transport)가 받아들였다.",
        "레일 접합부(joint)를 시험했다.",
    ],
)
def test_a_translated_name_with_its_original_stays(said):
    assert _kept(said)
    assert texts.summary_or_blank(said, "A rail pad", "Example", ABROAD, 120) == said


@pytest.mark.parametrize(
    "said",
    [
        "가짜대학교(Fake University)가 시험했다.",  # 자료에 없는 원어
        "가짜연구원(Institute)이 시험했다.",  # 갈래 말 하나
        "가짜연구원(railway institute)이 시험했다.",  # 이름이 아니라 흔한 말
        "가짜연구원(Railway Institute)이 시험했다.",  # 대소문자가 다르다
        "가짜대학교(Lindau Univers)가 시험했다.",  # 낱말의 앞부분
        "가짜공사(Lindau University)가 시험했다.",  # 갈래가 다르다
        "가짜대학교(AI)가 시험했다.",
        "가짜대학교(영국)가 시험했다.",
        "가짜진흥원(Lindau University)이 시험했다.",  # 짝을 모르는 끝말
        "세계 최초(first)로 시험했다.",
        "세계최초(first) 시험이다.",
        "국가철도법(National Railway Act)을 다뤘다.",
        "선로혁신계획(National Railway Act)을 다뤘다.",
        "린다우대학교는 발렌스크에 있다.",  # 원어가 없으면 전처럼 버린다
        "린다우대학교(Lindau University)에 따르면 가짜연구원은 시험했다.",
    ],
)
def test_an_original_in_brackets_lets_nothing_invented_through(said):
    assert not _kept(said)
    assert texts.summary_or_blank(said, "A rail pad", "Example", ABROAD, 120) == ""


def test_the_original_must_be_in_the_cited_item_and_frees_no_other_line():
    first, then = "린다우대학교(Lindau University)가 시험했다.", "린다우대학교는 넓다."
    assert _kept(first) and not _kept(first, "n2")
    body = [s(first, "n1"), s(then, "n1")]
    done, _ = texts.checked(WeeklyContent(lead=LeadArticle(body=body)), _abroad(), CFG)
    assert [x.text for x in done.lead.body] == [first]


def test_a_person_writing_a_name_with_brackets_is_told():
    mine = s("가짜대학교(가상)가 시험했다.", "n1").model_copy(update={"by": "person"})
    now = WeeklyContent(lead=LeadArticle(body=[mine]), hand_edited=True)
    assert ("lead.body", "가짜대학교") in texts.unsupported(now, Cover(), _abroad())
