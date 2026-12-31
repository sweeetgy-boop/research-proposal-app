"""연구 칸·쪽 아래 출처·시사점의 규칙 (ADR 0150). 글·기관·번호는 모두 지어낸 것이다."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from rra.domain.models.periodical import Issue, SourceDate, Study
from rra.domain.models.periodical_content import (
    FieldPage,
    Implication,
    Implications,
    ImpliedFact,
    LeadArticle,
    MonthlyContent,
    Research,
    Sentence,
    StudyEntry,
    WeeklyContent,
)
from rra.domain.rules import periodical_field_text as boxes
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_research as research
from rra.domain.rules import periodical_text as texts
from tests.periodicals import issue, news, settings

CFG = settings()


def on(day: date | None) -> SourceDate:
    return SourceDate(raw=str(day or ""), value=day, precision="day")


def study(n: int, kind: str = "paper", side: str = "home", text: str = "", **more):
    end = issue("monthly").period.end
    if kind == "patent":
        more = {"status": "opened", "opened": end} | more
    own = Study(kind=kind, side=side, number=f"{kind}-{n}", org="가상대학교", **more)
    base = news(n, text or "지어낸 장비 7대를 다뤘다.", outlet="가상학술지")
    return base.model_copy(update={"study": own, "published": on(end), "short_title": "짧은 이름"})


def s(text: str, *ids: str) -> Sentence:
    return Sentence(text=text, sources=list(ids))


def entry(n: int, text: str = "장비 7대를 분석했다.", *more: str) -> StudyEntry:
    me = f"n{n}"
    return StudyEntry(id=f"e{n}", item=me, title=s("지어낸 연구", me), body=[s(text, me, *more)])


def month(*entries: StudyEntry, studies=(), **content) -> Issue:
    page = FieldPage(
        field="track", title=s("제목", "n1"), research=Research(topic="주제", entries=list(entries))
    )
    made = MonthlyContent(field_pages=[page], **content)
    return issue(
        "monthly", layout="research6", items=[news(1, "역은 4곳이다.", field="track")],
        picks=["n1"], studies=list(studies), content=made,
    )  # fmt: skip


def why(one: Issue) -> set[str]:
    return {text for _, text in boxes.misfits(one.content, one, CFG)}


# ── 찍는 연구와 번호 ─────────────────────────────────────
def test_fewer_than_two_studies_are_not_printed_and_take_no_number():
    both = (study(5), study(6, "project", started=date(2026, 1, 1)))
    assert layout.sheet(month(entry(5), entry(6), studies=both), CFG).numbers.keys() == {
        "n1", "n5", "n6"
    }  # fmt: skip
    alone = month(entry(5), studies=both)
    assert layout.sheet(alone, CFG).numbers.keys() == {"n1"}
    assert any("두 건보다 적어" in x for x in boxes.advice(alone, CFG))


def test_the_foot_of_a_page_holds_exactly_the_sources_of_that_page():
    one = month(
        entry(5), entry(6, "장비 7대를 분석했다.", "n7"), studies=[study(5), study(6), study(7)]
    )
    made = layout.sheet(one, CFG)
    page = next(f.page for f in made.fields if f.field == "track")
    assert {f.number for f in made.feet[page]} == {
        made.numbers[i] for i in ("n1", "n5", "n6", "n7")
    }
    assert set(made.feet) == {page}


def test_a_page_with_many_sources_keeps_only_the_outlet_and_the_day():
    items = {f"n{n}": news(n).model_copy(update={"short_title": "짧은"}) for n in (1, 2)}
    numbers = {"n1": 1, "n2": 2}
    few = research.feet({2: ["n2", "n1"]}, items, numbers, 2)[2]
    many = research.feet({2: ["n2", "n1"]}, items, numbers, 1)[2]
    assert [f.number for f in few] == [1, 2]
    assert all("짧은" in f.text for f in few) and not any("짧은" in f.text for f in many)


def test_older_shapes_have_no_foot():
    one = month().model_copy(update={"layout": "fields6"})
    one.content.field_pages[0].research = None
    assert layout.sheet(one, CFG).feet == {}


# ── 서지에서 나오는 말 ───────────────────────────────────
def test_the_line_under_a_study_comes_from_its_record():
    end = {"started": date(2026, 4, 1), "ended": date(2027, 1, 31)}
    told = research.said_study(study(1, "project", **end))
    assert (told.label, told.line) == ("국가 과제", "가상대학교 · 2026. 4.~2027. 1.")
    day = date(2027, 1, 7)
    dates = {"opened": date(2026, 5, 1), "registered": day, "announced": date(2027, 1, 9)}
    granted = study(2, "patent", **dates, status="registered")
    told = research.said_study(granted)
    assert (told.label, told.line) == ("등록 특허", "가상대학교 · 2027. 1. 7. 등록")
    assert research.foot_line(granted) == "등록특허 patent-2, 2027. 1. 7."
    assert research.said_study(study(3, "patent", **dates)).line.endswith("2026. 5. 1. 공개")


def test_a_study_known_only_by_its_year():
    made = study(5).model_copy(
        update={"published": SourceDate(raw="2027", value=date(2027, 1, 1), precision="year")}
    )
    assert research.said_study(made).line.endswith(" · 2027년")
    assert research.foot_line(made).endswith(", 2027")


def test_an_announced_day_is_not_a_registered_day():
    with pytest.raises(ValidationError):
        study(1, "patent", status="registered", announced=date(2027, 1, 9))


@pytest.mark.parametrize(
    ("kind", "side", "more", "day", "fine"),
    [
        ("paper", "world", {}, date(2026, 9, 1), True),
        ("paper", "world", {}, date(2026, 5, 1), False),
        ("paper", "home", {}, date(2026, 5, 1), True),
        ("paper", "home", {}, date(2025, 12, 1), False),
        ("project", "home", {"started": date(2022, 1, 1), "ended": date(2025, 3, 1)}, None, True),
        ("project", "home", {"started": date(2022, 1, 1), "ended": date(2024, 12, 1)}, None, False),
        ("project", "home", {"started": date(2022, 1, 1)}, None, True),
        ("project", "home", {}, None, False),
        ("patent", "home", {"opened": date(2025, 6, 1)}, date(2027, 1, 5), False),
    ],
)
def test_how_old_a_study_may_be_in_a_month(kind, side, more, day, fine):
    period = issue("monthly").period  # 2027년 1월
    assert period.end == date(2027, 1, 31)
    own = study(1, kind, side, **more).study
    assert (research.too_old(own, on(day), period) == "") is fine


def test_a_week_takes_only_what_came_out_in_it():
    period = issue().period
    paper, project = study(1).study, study(2, "project", started=date(2026, 1, 1)).study
    assert not research.too_old(paper, on(period.start), period)
    assert research.too_old(paper, on(date(2016, 1, 1)), period)
    assert research.too_old(project, on(period.start), period)


# ── 받을 수 없는 글 ──────────────────────────────────────
OVER = {"started": date(2024, 1, 1), "ended": date(2026, 3, 31)}


@pytest.mark.parametrize(
    ("kind", "more", "text", "told"),
    [
        ("project", OVER, "시험 체계를 개발하고 있다.", research.UNDER_WAY),
        ("project", OVER, "시험 체계를 만드는 과제로 2026년 3월에 끝났다.", ""),
        ("project", {"started": date(2026, 1, 1)}, "과제가 끝났다.", research.CLAIMS["project"][1]),
        ("patent", {}, "등록된 특허다.", research.CLAIMS["patent"][1]),
        ("patent", {"status": "registered", "registered": date(2027, 1, 7)}, "등록된 특허다.", ""),
        ("patent", {}, "이미 상용화했다.", research.IN_USE),
        ("paper", {}, "모의실험으로 확인했다.", "다르게 적었습니다"),
        ("paper", {"method": "모의실험", "method_basis": "x"}, "모의실험으로 확인했다.", ""),
        ("paper", {"method": "모의실험", "method_basis": "x"}, "현장 시험을 했다.", "다르게"),
        ("project", OVER, "특허 7건을 냈다.", research.COUNTED),
        ("paper", {}, "획기적인 방법이다.", research.OPINION),
    ],
)
def test_words_that_do_not_fit_the_record_are_refused(kind, more, text, told):
    found = why(month(entry(5, text), entry(6), studies=[study(5, kind, **more), study(6)]))
    assert any(told in x for x in found) if told else not found, found


def test_a_method_needs_its_own_words_in_the_abstract():
    own = Study(
        kind="paper",
        side="world",
        number="1",
        method="최적화 계산",
        method_basis="solved to Optimality",
    )
    assert not research.unfounded(own, "The model is\nsolved to optimality here.")
    assert research.unfounded(own, "We looked at it.")
    assert research.unfounded(own.model_copy(update={"method_basis": ""}), "anything")
    assert research.unfounded(own.model_copy(update={"method": ""}), "solved to optimality")
    assert not research.unfounded(Study(kind="paper", side="world", number="1"), "")


def test_every_line_of_a_study_cites_that_study():
    studies = [study(5), study(6), study(7)]
    assert not why(month(entry(5, "장비 7대다.", "n7"), entry(6), studies=studies))
    wrong = entry(5).model_copy(update={"body": [s("장비 7대다.", "n7")]})
    assert why(month(wrong, entry(6), studies=studies)) == {research.ONE_SOURCE}
    from_news = entry(5, "장비 7대다.", "n1")  # 연구가 아닌 소식은 받치는 자료가 못 된다
    assert why(month(from_news, entry(6), studies=studies)) == {research.ONE_SOURCE}
    twice = entry(5).model_copy(update={"id": "e9"})
    assert why(month(entry(5), twice, studies=studies)) == {research.TWICE}


def test_a_number_that_is_not_in_the_abstract_is_refused():
    one = month(studies=[study(5), study(6)])
    base = texts.ground(flow.basis(one), CFG)
    sent = month(entry(5, "장비 9대를 분석했다."), entry(6), studies=one.studies).content
    with pytest.raises(texts.TextRejected) as told:
        texts.edited(one.content, sent, base, CFG)
    assert [(p.code, p.slot) for p in told.value.problems] == [
        ("number", "fields.track.research.e5")
    ]


def test_the_term_of_a_project_is_a_fact_of_its_record():
    one = month(studies=[study(5, "project", **OVER)])
    base = texts.ground(flow.basis(one), CFG)
    assert not base.unknown("2026년 3월에 끝났다.", ["n5"])
    assert base.unknown("2026년 5월에 끝났다.", ["n5"])


# ── 시사점 ───────────────────────────────────────────────
def implied(**more) -> Implications:
    fact = ImpliedFact(label="국내", text=s("역은 4곳이다.", "n1"))
    base = {"id": "i1", "title": "지어낸 뜻", "facts": [fact], "reading": "4곳이 함께 바뀐다."}
    return Implications(lead="앞글이다.", rows=[Implication(**(base | more))])


def test_an_implication_waits_for_the_editor_and_loses_the_check_when_changed():
    one = month(implications=implied(checked=True))
    assert not any(p.slot == "implications.i1" for p in flow.fix_problems(one, CFG))
    base = texts.ground(flow.basis(one), CFG)
    sent = month(implications=implied(checked=True, reading="함께 보아야 한다.")).content
    done = texts.edited(one.content, sent, base, CFG)
    assert done.implications.rows[0].checked is False
    now = one.model_copy(update={"content": done})
    assert ("implications.i1", "unchecked") in {
        (p.slot, p.code) for p in flow.fix_problems(now, CFG)
    }


@pytest.mark.parametrize(
    ("more", "told"),
    [
        ({"reading": "9곳이 바뀐다."}, "9"),
        ({"reading": "우리 연구원은 이것을 해야 한다."}, research.DUTY),
        ({"reading": "할 일: 조사"}, research.DUTY),
        ({"reading": "두 가지를 함께 보아야 한다."}, ""),
    ],
)
def test_a_reading_uses_only_the_facts_above_it(more, told):
    found = why(month(implications=implied(**more)))
    assert any(told in x for x in found) if told else not found, found


def test_a_word_that_binds_the_news_is_not_a_count():
    said = implied().model_copy(update={"lead": "지어낸 이야기는 한곳에 모인다."})
    assert not why(month(implications=said))
    assert why(month(implications=implied(reading="아홉 곳이 바뀐다.")))


def test_the_last_page_says_that_studies_may_be_older_than_the_month():
    def told(day):
        old = study(5).model_copy(update={"published": on(day)})
        made = month(entry(5), entry(6), studies=(old, study(6)))
        return CFG.wording.older_studies in layout.sheet(made, CFG).notes

    assert told(date(2026, 1, 5)) and not told(issue("monthly").period.end)


# ── 모양 바꾸기 ──────────────────────────────────────────
def test_turning_between_three_shapes_loses_nothing():
    rows = WeeklyContent(lead=LeadArticle(title=s("제목", "n1")))
    one = issue(items=[news(1)], picks=["n1"], content=rows)
    six, _ = fields.turned(one, "fields6", CFG)
    new, told = fields.turned(six, "research6", CFG)
    assert fields.NEW_BOXES in told and not list(boxes.misfits(new.content, new, CFG))
    assert fields.turned(new, "fields6", CFG)[0].content == six.content
    assert fields.turned(new, "", CFG)[0].content == rows


def test_the_writing_an_older_app_kept_aside_is_still_there():
    old = issue(layout="fields6", content=WeeklyContent()).model_dump(mode="json")
    old.pop("shelves"), old.pop("studies")
    old["shelved"] = WeeklyContent(hand_edited=True).model_dump(mode="json")
    read = Issue.model_validate(old)
    assert read.shelves.keys() == {""} and read.shelves[""].hand_edited


@pytest.mark.parametrize("kept", ["", "fields6"])
def test_new_boxes_are_refused_in_older_shapes(kept):
    one = month(entry(5), entry(6), studies=[study(5), study(6)])
    assert boxes.OTHER_LAYOUT in why(one.model_copy(update={"layout": kept}))
