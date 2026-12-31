"""분야마다 한 쪽인 호 (ADR 0149) — 모양 바꾸기, 글 자리마다의 대조, 쪽 번호. 글은 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.domain.models.periodical import Issue
from rra.domain.models.periodical_content import (
    AiProposal,
    BigFigure,
    FieldPage,
    Highlight,
    LeadArticle,
    NewsRow,
    SeenElsewhere,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Bar, Bars, BeforeAfter, Measure, Side
from rra.domain.rules import periodical_field_text as boxes
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.periodical_numbers import facts_in, unknown_numbers
from tests.periodicals import issue, news, settings

CFG = settings()
N1 = news(1, "지어낸 노선은 37km다. 역은 4곳이다.", field="track")
N2 = news(2, "지어낸 장비는 7대다.", field="vehicle")


def s(text: str, *ids: str) -> Sentence:
    return Sentence(text=text, sources=list(ids or ("n1",)))


def bars(value: str, about: str = "약") -> Bars:
    made = [Bar(label="하나", measure=Measure(value=v, unit="km")) for v in (value, "37")]
    made[0].about = about
    return Bars(title="지어낸 길이", condition="", sources=["n1"], bars=made)


def sides(about: str = "약") -> BeforeAfter:
    a, b = (
        Side(label=label, about=about, measure=Measure(value="37", unit="km"), lines=["지어낸 글"])
        for label in ("앞", "뒤")
    )
    return BeforeAfter(title="지어낸 길이", condition="", sources=["n1"], before=a, after=b)


def page(**update) -> FieldPage:
    base = {
        "field": "track",
        "summary": s("지어낸 요약이다."),
        "title": s("지어낸 제목"),
        "body": [s("노선은 37km다.")],
        "meaning": AiProposal(id="meaning", heading="의미", sentences=[s("뜻이다.")]),
    }
    return FieldPage(**{**base, **update})


def by_field(*pages: FieldPage, lead: LeadArticle | None = None):
    made = WeeklyContent(field_pages=list(pages), lead=lead or LeadArticle())
    one = issue(layout="fields6", items=[N1, N2], picks=["n1", "n2"])
    return one.model_copy(update={"content": fields.arranged(made, one, CFG)})


@pytest.mark.parametrize(
    ("part", "wrong"),
    [
        ("summary", {"summary": s("노선은 99km다.")}),
        ("figure", {"figure": BigFigure(item="n1", measure=Measure(value="99", unit="km"))}),
        ("figure", {"figure_note": [s("노선은 99km다.")]}),
        ("main", {"title": s("99km 노선")}),
        ("main", {"body": [s("노선은 99km다.")]}),
        ("diagram", {"diagram": bars("99")}),
        ("diagram", {"diagram": bars("37", about="99배인")}),
        ("diagram", {"diagram": sides(about="99배인")}),
        ("others.r1", {"others": [NewsRow(id="r1", title=s("99km"), body=[s("글.")])]}),
        ("others.r1", {"others": [NewsRow(id="r1", title=s("글"), body=[s("99km다.")])]}),
        ("elsewhere", {"elsewhere": [SeenElsewhere(text=s("99km"), where="lead")]}),
        ("meaning", {"meaning": AiProposal(id="meaning", sentences=[s("99km다.")])}),
    ],
)
def test_a_wrong_number_anywhere_on_a_field_page_stops_the_issue(part, wrong):
    slot = f"fields.track.{part}"
    fine = flow.fix_problems(by_field(page()), CFG)
    assert slot not in {p.slot for p in fine if p.code != "unchecked"}
    found = {(p.slot, p.code) for p in flow.fix_problems(by_field(page(**wrong)), CFG)}
    assert [c for at, c in found if at == slot and c != "unchecked"], found


@pytest.mark.parametrize("made", [bars("37"), sides(), sides("")])
def test_a_word_before_the_value_of_a_picture_is_fine(made):
    found = flow.fix_problems(by_field(page(diagram=made)), CFG)
    assert "fields.track.diagram" not in {p.slot for p in found}


def test_every_field_has_a_page_in_the_order_of_the_settings():
    one = by_field(page(field="vehicle"), page())
    order = [p.field for p in one.content.field_pages]
    assert order == list(CFG.field_pages.fields)
    assert fields.pages(one.content) == dict(zip(order, range(4, 10), strict=True))
    assert fields.last_page(one.content) == 10


def test_turning_keeps_the_writing_and_turning_back_returns_it():
    rows = [
        NewsRow(id=f"r{n}", field="track", title=s(f"제목 {n}"), body=[s("글.")]) for n in (1, 2)
    ]
    old = issue(items=[N1, N2], picks=["n1"], content=WeeklyContent(news=rows))
    new, _ = fields.turned(old, "fields6", CFG)
    own = next(p for p in new.content.field_pages if p.field == "track")
    assert (own.title.text, [r.title.text for r in own.others]) == ("제목 1", ["제목 2"])
    assert new.content.news == [] and new.shelves == {"": old.content}
    back, told = fields.turned(new, "", CFG)
    assert back.content == old.content and back.layout == "" and told
    again, _ = fields.turned(back, "fields6", CFG)
    assert again.content == new.content


def test_an_issue_stored_before_field_pages_opens_as_it_was():
    raw = issue(content=WeeklyContent(news=[NewsRow(id="r1", field="track")])).model_dump()
    for key in ("layout", "shelves", "studies"):
        raw.pop(key)
    raw["content"].pop("field_pages")
    read = Issue.model_validate(raw)
    assert read.layout == "" and read.content.field_pages == [] and len(read.content.news) == 1


def test_each_kind_takes_only_the_boxes_of_its_layout():
    one = by_field(page())
    row = WeeklyContent(news=[NewsRow(id="r1", field="track")])
    assert list(boxes.misfits(row, one, CFG))
    assert list(boxes.misfits(one.content, issue(), CFG))
    assert list(boxes.misfits(one.content, one, CFG)) == []


def test_a_page_number_in_the_text_must_be_the_real_page():
    lead = LeadArticle(title=s("핵심 제목"), body=[s("핵심 글.")])
    row = {"id": "r1", "title": s("제목")}
    for text, fine in (("3쪽에서 다뤘다.", True), ("8쪽에서 다뤘다.", False)):
        one = by_field(page(others=[NewsRow(**row, body=[s(text)])]), lead=lead)
        bad = {p.slot for p in flow.fix_problems(one, CFG)}
        assert ("fields.track.others.r1" not in bad) is fine, text


def test_the_arrow_points_at_the_page_of_the_news_own_field():
    both = page(field="vehicle", title=s("n1 을 빌린 제목"), body=[s("글.")])
    one = by_field(both, page())
    one.content.highlights = [Highlight(id="h1", title=s("한눈에 볼 소식"))]
    assert layout._pages(one.content, {"n1": N1, "n2": N2}) == {"h1": 6}


@pytest.mark.parametrize(
    ("source", "said", "known"),
    [
        ("걷는 시간이 7분대로 준다", "7분대로 준다", True),
        ("걷는 시간이 7분대로 준다", "8분대로 준다", False),
        ("’11) 350건 → ’19) 90건", "2011년 350건", True),
        ("’11) 350건 → ’19) 90건", "2012년 350건", False),
        ("7조 5교대로 바꾼다", "7조 5교대", True),
        ("7조 5교대로 바꾼다", "7조 6교대", False),
        ("연간 두 번 이상", "한 해 두 번 이상", True),
        ("58%가 그렇다", "절반 이상이 그렇다", True),
        ("45%가 그렇다", "절반 이상이 그렇다", False),
    ],
)
def test_the_same_number_said_another_way(source, said, known):
    base = texts.ground([news(1, source)], CFG)
    problem = texts.person_problem(said, ["n1"], base, "x")
    assert (problem is None) is known, (facts_in(source), unknown_numbers(said, [source]))
