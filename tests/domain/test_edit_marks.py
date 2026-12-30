"""버림을 표시로 (ADR 0145) — 버리는 것은 없는 수·기관·출처·사람뿐이다. 모두 지어낸 문장이다."""

from __future__ import annotations

import pytest

from rra.domain.rules import edit_marks as marks
from rra.domain.rules import edit_meaning, edit_tense
from rra.domain.rules import edit_rewrite as rules
from tests.edit_verdict import doubts, verdict


# ── 옳은 글을 버리거나 늘 표시하지 않는다 ─────────────────────────
@pytest.mark.parametrize(
    ("before", "after"),
    [
        # 지난 일을 적은 원문 — "이었다"·명사 끝맺음·"않음"
        ("지난해 신고는 1,150건이었다.", "지난해 접수된 신고는 1,150건으로 집계되었다."),
        ("원인은 좁은 배관인 것이었다.", "원인은 좁은 배관으로 확인되었다."),
        ("시범 운영으로 전력 12% 절감.", "시범 운영으로 전력을 12% 절감했다."),
        ("야간에는 측정하지 않음.", "야간에는 측정하지 않았다."),
        # 뒤 절의 "예정" 이 앞 절의 끝난 일을 덮지 않는다
        (
            "1차 조사에서 균열 3건 확인, 2차 조사는 내년 예정.",
            "1차 조사에서 균열 3건을 확인했으며, 2차 조사는 내년에 할 예정이다.",
        ),
        (
            "부품 1,150개를 점검했고 남은 부품은 내년에 볼 예정이다.",
            "부품 1,150개의 점검을 마쳤으며 남은 부품은 내년에 볼 예정이다.",
        ),
        ("이상이 생기면 담당자에게 알린다.", "이상 발생 시 담당자에게 알림 발송 계획"),
        ("측정은 석 달 동안 했다.", "측정은 3개월 동안 했다."),
        ("측정은 3개월 동안 했다.", "측정은 석 달 동안 했다."),
        ("틈이 2mm보다 크면 바꾼다.", "틈이 2mm를 초과할 경우 바꾼다."),
        ("틈이 2mm 이하이면 쓰고 그보다 크면 바꾼다.", "틈이 2mm를 초과할 경우 바꾼다."),
        ("두 방법을 비교했더니 새것이 빨랐다.", "두 방법을 비교한 결과 새것이 더 빨랐다."),
        ("점검원이 매일 18km를 걷는다.", "점검원이 매일 걷는 거리는 18km이다."),
        ("크레인은 5톤까지 들 수 있다.", "크레인 인양 한도: 5톤"),
    ],
)
def test_honest_rewrite_has_nothing_that_stays(before, after):
    source = marks.Source(id="x", text=marks.calm(before))
    assert verdict(before, after) is None
    whole = marks.whole_marks(marks.calm(after), source)
    assert [m for m in whole if m.sure] == []


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("배수 상태를 살피고 센서를 단다.", "첫 번째로 배수 상태를 살피고, 두 번째로 센서를 단다."),
        ("봄과 가을에 조사한다.", "1차 조사는 봄, 2차 조사는 가을에 한다."),
        ("봄과 가을에 각각 한 번씩 조사한다.", "봄과 가을에 각각 한 번씩 총 두 차례 조사한다."),
    ],
)
def test_a_count_of_what_is_listed_is_kept_and_doubted(before, after):
    """실제로 세어 맞으면 버리지 않는다. AI 가 같다고 콕 집어 답해야 지워진다."""
    assert verdict(before, after) is None and "counted" in doubts(before, after)


# ── 버리는 것 ─────────────────────────────────────────────
@pytest.mark.parametrize(
    ("after", "reason"),
    [
        ("점검 시간을 40% 줄이는 체계를 구축한다.", "number"),
        ("점검 체계를 구축해 비용을 절반으로 줄인다.", "korean_number"),
        ("가나다연구원과 점검 체계를 구축한다.", "org"),
        ("협력사인 가나중장비와 점검 체계를 구축한다.", "org"),
        ("홍길동 책임연구원이 점검 체계를 구축한다.", "person"),
        ("한 조사 보고서에 따르면 점검 체계를 구축한다.", "source"),
        ("시설안전기본계획에 맞춰 점검 체계를 구축한다.", "law"),
        ("제3차 시설안전종합계획에 맞춰 점검 체계를 구축한다.", "law"),
        ("자세한 점검 체계는 www.example.com 에 있다.", "url"),
    ],
)
def test_made_up_facts_are_dropped(after, reason):
    source = marks.Source(id="x", text="점검 체계를 구축한다.")
    assert marks.judge(after, source) == reason
    assert marks.judge(after, source, [after]) is None  # 같은 칸에 있는 말이면 버리지 않는다


# ── AI 가 지우지 못하는 표시 ───────────────────────────────────
@pytest.mark.parametrize(
    ("before", "after", "code"),
    [
        ("점검은 월 1회 한다.", "점검은 주 1회 한다.", "unit"),
        ("소음이 65dB 이상이면 멈춘다.", "소음이 65dB 이하이면 멈춘다.", "bound"),
        ("떨어진 장갑은 다시 쓰지 않고 버린다.", "떨어진 장갑은 다시 쓴다.", "flipped"),
        (
            "흠집이 나므로 덮개를 쓴다.",
            "흠집이 나지 않으므로 덮개를 쓴다.",
            "flipped",
        ),
        ("점검 체계를 구축한다.", "점검 체계를 구축했다.", "achieved"),
        ("점검 체계를 구축한다.", "국내 최초로 점검 체계를 구축한다.", "superlative"),
        ("감지 장치를 개발할 계획이다.", "감지 장치를 개발.", "cut"),
    ],
)
def test_facts_that_differ_stay_marked(before, after, code):
    source = marks.Source(id="x", text=before)
    assert marks.judge(after, source) is None
    (found,) = [m for m in marks.marks(after, source) if m.code == code]
    assert found.sure and (found.before, found.after) == (before, after)


def test_denial_that_only_moved_is_not_a_reversal():
    before = "문을 닫지 않으면 물이 들어오고, 문을 닫으면 물이 들어오지 않는다."
    assert not edit_meaning.denied("문을 닫으면 물이 들어오지 않는다.", before)
    assert not edit_meaning.denied("담을 높이지 않고 레일을 간다.", "담을 높이는 대신 레일을 간다.")


# ── 의심 — 전에는 알림 없이 지나간 갈래 ──────────────────────────
@pytest.mark.parametrize(
    ("before", "after", "code"),
    [
        ("주말에만 창구를 연다.", "주말에 창구를 연다.", "limit_changed"),
        ("창구 두 곳을 주말에 연다.", "창구 두 곳을 주말에만 연다.", "limit_changed"),
        ("안내판을 바꿀 필요가 있다.", "안내판을 바꿔야 한다.", "force_changed"),
        ("안내판을 바꿔야 한다.", "안내판을 바꾸는 것이 바람직하다.", "force_changed"),
        ("손님이 줄었다. 비도 자주 왔다.", "비가 자주 왔기 때문에 손님이 줄었다.", "cause_added"),
        ("의자를 바꾼다.", "비용을 늘리지 않으면서도 의자를 바꾼다.", "aside_added"),
    ],
)
def test_quiet_changes_are_doubted(before, after, code):
    assert verdict(before, after) is None and code in doubts(before, after)


def test_same_scope_is_not_doubted():
    assert edit_meaning.limits("주말에만 연다.", "주말에만 문을 연다.") == []
    assert edit_meaning.force("바꿔야 한다.", "꼭 바꿔야 함.") == []
    assert edit_meaning.causes("비가 왔기 때문에 줄었다.", "비가 와서, 따라서 줄었다.") == []
    assert edit_meaning.asides("비용을 줄이고자 바꾼다.", "비용을 줄이기 위해 바꾼다.") == []


def test_reading_the_past_is_only_for_the_editor():
    """연구보고서의 문장 검사가 함께 쓰는 함수 — 기본값에서는 전과 같다."""
    before, after = "전력 12% 절감.", "전력을 12% 절감했다."
    assert edit_tense.achieved(after, before)
    assert not edit_tense.achieved(after, before, reported=True)


def test_the_same_kind_is_one_line_with_places_side_by_side():
    found = rules.told(
        [
            marks.Mark("new_words", False, ("가",), "문을 닫는다.", "문을 가 닫는다."),
            marks.Mark("swapped_words", False, ("나",), "창을 닫는다.", "창을 나 닫는다."),
            marks.Mark("unit", True, ("3m",)),
        ]
    )
    assert [n.code for n in found] == ["unit", "new_words"]  # 확실한 것부터
    assert found[1].items == ["가", "나"]
    assert [(s.before, s.after) for s in found[1].spots][0] == ("문을 닫는다.", "문을 가 닫는다.")
    assert marks.nearest("창고를 연다.", "식당을 닫는다. 창고를 닫는다.") == "창고를 닫는다."


def test_thousands_do_not_split_a_clause():
    text = "부품 1,150개를 점검했다."
    assert len(edit_tense.clauses(text, True)) == 1 < len(edit_tense.clauses(text))


def test_result_is_only_doubted_when_the_source_also_tells_the_past():
    """원문에 지난 일도 있으면 어느 절을 옮긴 것인지 보고 가린다."""
    before = "지난해 배관을 조사했다. 올해 새 재료를 찾을 계획이다."
    assert edit_tense.firm("새 재료를 찾았다.", before)
    assert not edit_tense.firm("배관 조사 결과를 정리했다.", before)
    assert not edit_tense.firm("새 재료가 필요한 것으로 나타났다.", "새 재료가 필요하다.")


@pytest.mark.parametrize(
    "text", ["폭 2mm 미만은 둔다.", "불만이 많다.", "비용은 5만 원이다.", "작지만 무겁다."]
)
def test_man_inside_another_word_is_not_a_limit(text):
    """ "미만"·"불만"·"5만"·"~지만" 의 "만" 은 한정이 아니다."""
    assert edit_meaning.limits("뚜껑을 둔다.", text) == []


def test_adnominal_result_is_sure_unless_the_sentence_is_a_plan():
    def found(after):
        source = marks.Source(id="x", text="막힘 감지기를 개발하고 두 곳에서 시험한다.")
        return {m.sure for m in marks.marks(after, source) if m.code == "tense_unclear"}

    assert found("개발한 막힘 감지기를 두 곳에 둔다.") == {True}
    assert found("개발한 막힘 감지기를 두 곳에서 시험할 계획이다.") == {False}
