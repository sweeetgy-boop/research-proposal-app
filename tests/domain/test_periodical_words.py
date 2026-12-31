"""정식 이름과 앞으로의 일 (ADR 0150). 글과 기관은 지어낸 것이다."""

import pytest

from rra.domain.models.periodical import Cover, NewsItem, SourceDate
from rra.domain.models.periodical_content import Highlight, Sentence, WeeklyContent
from rra.domain.rules import periodical_ahead as ahead
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.periodical_proper import proper, shortened
from tests.periodicals import issue, settings

NAMES = settings().proper_names
FULL = "한국철도기술연구원"


@pytest.mark.parametrize("short", ["철도연", "철기연", "철도기술연구원", "한국 철도기술연구원"])
@pytest.mark.parametrize("after", ["", "이 밝혔다", "의 시험", "과 함께", ", 새 장치", "에서"])
def test_a_shortened_name_is_written_in_full(short, after):
    assert proper(f"{short}{after}", NAMES) == f"{FULL}{after}"
    assert shortened(f"{short}{after}", NAMES) == [(short, FULL)]


@pytest.mark.parametrize(
    "text",
    [
        "철도연구원", "철도연구원이 시험했다", "우리 철도연구원 기술연구처", "철도연구 동향", FULL,
        f"{FULL}이 밝혔다", "철도연결 사업", "철도연장", "철도연도별 통계", "도시철도연 구간",
    ],
)  # fmt: skip
def test_our_own_institute_and_longer_words_stay(text):
    assert proper(text, NAMES) == text and not shortened(text, NAMES)


def item(n=1, **more) -> NewsItem:
    given = {"title": "지어낸 소식", "published": SourceDate(raw="2027-01-05")} | more
    return NewsItem(id=f"n{n}", lane="domestic", summary="지어낸 요약이다.", **given)


def week(text: str, *items: NewsItem, by="person"):
    row = Highlight(id="h1", title=Sentence(text=text, sources=[i.id for i in items], by=by))
    return issue(
        items=list(items), picks=[i.id for i in items], content=WeeklyContent(highlights=[row])
    )


def test_the_writer_is_corrected_and_a_person_is_told():
    one = item(title="철도연, 새 장치 시험")
    base = texts.ground([one], settings(), {"n1": "철도연이 새 장치를 시험했다."})
    made = week("철도연이 새 장치를 시험했다", one).content
    done, dropped = texts.checked(made, base, settings())
    assert not dropped and done.highlights[0].title.text == f"{FULL}이 새 장치를 시험했다"
    said = flow.advice(week("철도연이 새 장치를 시험했다", one), settings())
    assert any("‘철도연’" in x and FULL in x for x in said)
    # 정식 이름으로 고친 글을 자료에 없는 이름이라고 하지 않는다
    said = flow.advice(week(f"{FULL}이 새 장치를 시험했다", one), settings())
    assert not any(FULL in x for x in said)


def test_the_original_title_of_an_article_is_kept():
    one = item(title="철도연, 새 장치 시험")
    assert one.title in flow.layout.source_line(one)


# ── 앞으로의 일 ──────────────────────────────────────────
@pytest.mark.parametrize("text, words", [
    ("새 계획을 30일 고시할 예정이다.", ["고시"]),
    ("노선을 착공하기로 했다.", ["착공"]),
    ("내년에 개통될 전망이다.", ["개통"]),
    ("시험을 재개할 방침이다. 역을 개량할 계획이다.", ["재개", "개량"]),
    ("새 역의 개통 예정일은 정하지 않았다.", ["개통"]),
    ("새 계획을 고시했다.", []),
    ("내일 발표할 예정이다.", []),
])  # fmt: skip
def test_what_is_still_to_come(text, words):
    assert sorted(ahead.ahead_in(text)) == sorted(words)


@pytest.mark.parametrize("text, words", [
    ("새 계획을 확정·고시했다.", ["고시"]),
    ("새 계획이 고시됐다.", ["고시"]),
    ("고시된 계획에 따르면", ["고시"]),
    ("새 장치 설치를 완료했다.", ["설치"]),
    ("새 장치 설치를 마쳤다.", ["설치"]),
    ("새 장치 설치를 완료할 예정이다.", []),
    ("노선을 고시한 뒤 착공할 예정이다.", []),
    ("고시할 예정이라고 밝혔다.", []),
    ("완공했을 때 쓴다.", []),
])  # fmt: skip
def test_what_is_already_done(text, words):
    assert ahead.done_in(text) == words


def codes(one) -> set[str]:
    return {p.code for p in flow.fix_problems(one, settings())}


def test_a_plan_told_as_done_stops_the_issue():
    plan = item(ahead=["고시"])
    assert "ahead" in codes(week("새 계획이 고시됐다", plan))
    assert "ahead" in codes(week("새 계획이 고시됐다", plan, by="ai"))
    assert "ahead" not in codes(week("새 계획을 고시할 예정이다", plan))
    assert "ahead" not in codes(week("새 계획을 발표했다", plan))


def test_a_source_that_says_it_was_done_is_enough():
    plan, done = item(ahead=["고시"]), item(2, done=["고시"])
    assert "ahead" not in codes(week("새 계획이 고시됐다", plan, done))
    assert "ahead" not in codes(week("새 계획이 고시됐다", item(ahead=["고시"], done=["고시"])))


def test_an_older_item_is_told_from_its_summary_but_does_not_stop():
    old = item().model_copy(update={"summary": "새 계획을 고시할 예정이라고 밝혔다."})
    one = week("새 계획이 고시됐다", old)
    assert "ahead" not in codes(one)
    assert any("앞으로의 일" in x and "‘고시’" in x for x in flow.advice(one, settings()))
    known = old.model_copy(update={"done": ["고시"]})
    said = flow.advice(week("새 계획이 고시됐다", known), settings())
    assert not any("앞으로의 일" in x for x in said)


def test_the_cover_follows_its_topic():
    from rra.domain.models.periodical import CoverTopic

    base = texts.ground([item(ahead=["개통"])], settings())
    cover = Cover(
        title="새 노선 개통했다", topic="t1", topics=[CoverTopic(id="t1", title="가", items=["n1"])]
    )
    assert [p.code for p in texts.cover_problems(cover, base, conditions=True)] == ["ahead"]
