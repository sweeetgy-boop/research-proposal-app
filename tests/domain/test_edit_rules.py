"""고친 글 검사의 부품 (ADR 0134) — 수·단위·주기·조건, 시제, 뒤집힘, 낱말. 모두 지어낸 문장이다."""

from __future__ import annotations

import pytest

from rra.domain.rules import edit_meaning, edit_measures, edit_tense, edit_words
from rra.domain.rules import edit_rewrite as rules


def judge(before, after, **kw):
    return rules.judge(after, rules.Source(id="x", text=before), **kw)


def codes(before, after):
    found = rules.notices(after, rules.Source(id="x", text=before))
    return {n.code: n.items for n in found}


# ── 수·단위·주기 ───────────────────────────────────────────
@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("절연 저항은 10MΩ이다.", "절연 저항은 10kΩ이다."),
        ("전압은 25kV이다.", "전압은 25V이다."),
        ("진동은 5mm/s이다.", "진동은 5m/s이다."),
        ("속도는 80km/h이다.", "거리는 80km이다."),
        ("먼지는 50㎍이다.", "먼지는 50㎎이다."),
        ("넓이는 30㎡이다.", "넓이는 30㎢이다."),
        ("온도는 40℃이다.", "온도는 40℉이다."),
        ("오차는 ±3mm이다.", "오차는 3mm이다."),
        ("점검은 월 1회 한다.", "점검은 주 1회 한다."),
        ("점검은 매월 한다.", "점검은 매주 한다."),
        ("비용은 3억 원이다.", "비용은 3조 원이다."),
        ("기간은 3년이다.", "기간은 3개월이다."),
        ("성공률이 15% 올랐다.", "성공률이 15%p 올랐다."),
    ],
)
def test_changed_unit_is_dropped(before, after):
    assert judge(before, after) in ("unit", "number")  # 억 → 조 는 다른 수다
    assert judge(before, before.replace("이다.", "임.")) is None


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("비용은 5,000만 원이다.", "비용은 5천만 원이다."),
        ("비용은 1.2억 원이다.", "비용은 1억 2천만 원이다."),
        ("거리는 1.5km이다.", "거리는 1500m이다."),
        ("점검은 한 달에 한 번 한다.", "점검은 월 1회 한다."),
        ("점검은 6개월마다 한다.", "점검은 6개월에 한 번씩 한다."),
        ("청소는 하루 두 번 한다.", "청소는 1일 2회 한다."),
        ("빌리는 데 이틀이 걸린다.", "빌리는 데 2일이 걸린다."),
        ("두 사람이 함께 민다.", "2명이 함께 민다."),
        ("한 번에 200kg까지 싣는다.", "1회 최대 200kg까지 싣는다."),
        ("비율은 50%이다.", "비율은 절반이다."),
    ],
)
def test_same_value_in_other_words_is_kept(before, after):
    assert judge(before, after) is None
    assert not {"number_lost", "bound_changed"} & set(codes(before, after))


@pytest.mark.parametrize(
    "after",
    ["세 사람이 함께 민다.", "사흘이 걸린다.", "열에 하나는 고장이다.", "비율은 30%이다."],
)
def test_new_number_is_dropped(after):
    assert judge("두 사람이 함께 밀며 이틀이 걸린다. 일부는 고장이다.", after) == "number"


# ── 조건 ──────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("소음이 65dB 이상이면 멈춘다.", "소음이 65dB 이하이면 멈춘다."),
        ("속도가 45km/h를 초과하면 멈춘다.", "속도가 45km/h 미만이면 멈춘다."),
        ("3초 이내에 연다.", "3초를 넘겨 연다."),
        ("기준치 이하이면 쓴다.", "기준치를 초과하면 쓴다."),
        ("두께가 5mm를 넘지 않으면 쓴다.", "두께가 5mm를 넘으면 쓴다."),
        (
            "5mm 이상이면 교체하고 5mm 미만이면 쓴다.",
            "5mm 이상이면 쓰고 5mm 미만이면 교체한다.",
        ),
    ],
)
def test_reversed_bound_is_dropped(before, after):
    assert judge(before, after) == "bound"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("소음이 65dB 이상이면 멈춘다.", "소음이 65dB을 밑돌지 않으면 멈춘다."),
        ("두께가 5mm 이하이면 쓴다.", "두께가 5mm를 넘지 않으면 쓴다."),
        ("답을 되풀이하고 있다. 5명 이상이다.", "답을 되풀이하고 있다. 5명 이상이다."),
    ],
)
def test_same_bound_in_other_words(before, after):
    assert judge(before, after) is None
    assert "bound_changed" not in codes(before, after)


def test_bound_that_appears_or_disappears_is_told():
    assert codes("재고를 50% 이상 줄인다.", "재고를 50% 줄인다.")["bound_changed"]
    assert codes("재고를 50% 줄인다.", "재고를 50% 이상 줄인다.")["bound_changed"]
    assert codes("약 40곳이다.", "40곳이다.")["bound_changed"]


def test_order_is_told_only_when_the_owner_may_have_changed():
    before = "갑 역은 20건, 을 역은 35건이다."
    assert "number_order" in codes(before, "갑 역은 35건, 을 역은 20건이다.")
    assert "number_order" not in codes(before, "을 역은 35건, 갑 역은 20건이다.")


# ── 시제·잘림 ─────────────────────────────────────────────
PLAN = "진단 방법을 개발하고 현장에 적용하는 방안을 마련하고자 한다."


@pytest.mark.parametrize(
    "after",
    [
        "진단 방법을 개발한 바 있다.",
        "진단 방법 확보.",
        "진단 방법을 현장에 적용 중이다.",
        "진단 방법을 현장에 적용하고 있다.",
        "진단 방안을 마련하여 쓰고 있다.",
        "진단 방법을 밝혔다.",
        "진단 방법을 현장에 썼다.",
        "진단 방법을 현장에 두었다.",
        "진단 방법 개발을 마친 상태이다.",
        "진단 방안을 검토한 결과 효과가 있었다.",
    ],
)
def test_plan_told_as_done_is_dropped(after):
    assert judge(PLAN, after) == "achieved"


def test_past_of_one_sentence_does_not_open_the_others():
    before = "지난해 배수로 상태를 조사했다. 올해는 감지 장치를 개발할 계획이다."
    assert judge(before, "지난해 배수로 상태를 조사하였다.") is None
    assert judge(before, "올해 감지 장치를 개발하였다.") == "achieved"


def test_past_of_another_paragraph_does_not_open_this_one():
    near = ["지난해 역 두 곳에 감지기를 설치했다."]
    after = "지난해 역 두 곳에 점검 체계를 설치했다."
    assert judge("신호 설비 점검 체계를 구축한다.", after, cell_texts=near) == "achieved"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("시설을 점검한다. 순찰은 매일 한다.", "시설 점검을 수행하고 있다. 순찰은 매일 한다."),
        ("문이 막혔는지 살핀다.", "문이 막혔는지를 살핀다."),
        ("청소 직후에는 미끄럽다.", "청소를 마친 뒤에는 미끄럽다."),
        ("고장은 일부였다.", "고장은 일부에 그쳤다."),
    ],
)
def test_present_and_conditional_are_not_results(before, after):
    for s in rules.sentences(after):
        assert not edit_tense.achieved(s, before)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("감지 장치를 개발할 계획이다.", "감지 장치를 개발."),
        ("효과가 있다고 보기 어렵다.", "효과가 있다."),
        ("모든 역에 두지 않는다.", "모든 역에 두."),
    ],
)
def test_cut_tail_is_dropped(before, after):
    assert edit_tense.cut(after, before)
    assert not edit_tense.cut(before, before)


# ── 뒤집힘 ────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("환기량을 늘린다.", "환기량을 줄인다."),
        ("문이 늦게 열린다.", "문이 빨리 열린다."),
        ("불량품을 재사용하지 않는다.", "불량품을 재사용한다."),
        ("장비를 점검한다.", "장비를 점검하지 않는다."),
        ("상반기에 시험한다.", "하반기에 시험한다."),
        ("작년에 조명을 바꾼다.", "올해 조명을 바꾼다."),
        ("고장은 일부이다.", "고장은 대부분이다."),
        ("갑보다 을이 크다.", "을보다 갑이 크다."),
        ("고장을 찾기 어렵다.", "고장을 찾을 수 있다."),
        ("2m이면 켜지고 1m이면 꺼진다.", "2m이면 꺼지고 1m이면 켜진다."),
    ],
)
def test_reversed_meaning_is_dropped(before, after):
    assert judge(before, after) == "flipped"
    assert not edit_meaning.flipped(before, before)


def test_replacing_instead_of_is_not_a_reversal():
    before = "방음벽을 높이는 대신 레일을 간다."
    assert not edit_meaning.flipped("방음벽을 높이지 않고 레일을 간다.", before)


@pytest.mark.parametrize(
    ("after", "reason"),
    [
        ("국내 제일의 점검 체계를 구축한다.", "superlative"),
        ("여러 연구에서 입증된 점검 체계를 구축한다.", "source"),
        ("철도시설기준에 따라 점검 체계를 구축한다.", "policy_name"),
        ("한국점검기술협회와 점검 체계를 구축한다.", "org"),
        ("김가나 팀장이 점검 체계를 구축한다.", "person"),
    ],
)
def test_new_claim_is_dropped(after, reason):
    assert judge("점검 체계를 구축한다.", after) == reason


@pytest.mark.parametrize("what", ["강화", "축소", "교체", "검토", "수립"])
def test_a_plan_to_do_something_is_not_a_policy_name(what):
    before = f"안전 점검 {what}를 추진한다."
    assert judge(before, f"안전 점검 {what} 계획") is None


# ── 낱말 ──────────────────────────────────────────────────
def test_only_noun_like_new_words():
    pool = ["선로 점검은 작업자가 걸어서 수행한다."]
    text = "선로 점검은 작업자가 드론과 함께 천천히 걸으면서 이루어진다."
    assert edit_words.new_nouns(text, pool) == ["드론"]
    assert edit_words.new_nouns("점검은 최근에 한다.", pool) == ["최근"]


def test_one_word_swap_is_shown():
    before = "용량이 큰 배터리는 무거워서 작업자가 어깨에 멘다."
    after = "용량이 큰 배터리는 무거워서 작업자가 허리에 멘다."
    assert "허리" in str(codes(before, after))
    assert edit_words.swapped_words("전혀 다른 문장을 새로 썼다.", [before]) == []
    assert edit_words.swapped_words(before, [before]) == []


def test_measure_reading():
    (m,) = edit_measures.measures("하루 평균 1,200건")
    assert (m.value, m.unit, m.per) == (1200, "건", "day")
    assert edit_measures.measures("차량 2차로를 지난다")[0].unit != "ord"


# ── 한두 군데만 바뀐 문장 ──────────────────────────────────
@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("작업 전에 전원을 차단한다.", "작업 후에 전원을 차단한다."),
        ("작업을 마친 뒤 문을 연다.", "작업을 마치기 전 문을 연다."),
        ("작업 전 구간을 살핀다.", "작업 후 구간을 살핀다."),
        ("점검을 마친 뒤 전원을 넣는다.", "전원을 넣은 뒤 점검을 마친다."),
        ("앞쪽 차량부터 살핀다.", "뒤쪽 차량부터 살핀다."),
        ("점검을 먼저 하고 청소한다.", "점검을 나중에 하고 청소한다."),
        ("측정값은 매우 정확하다.", "측정값은 매우 부정확하다."),
        ("작업을 완료한 역을 표시한다.", "작업을 미완료한 역을 표시한다."),
        ("비상등이 위험할 때 켜진다.", "비상등이 안전할 때 켜진다."),
        ("벨이 울리면 문을 닫는다.", "벨이 울리면 문을 연다."),
    ],
)
def test_order_and_denying_prefix_are_dropped(before, after):
    assert judge(before, after) == "flipped"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("출발하기 전에 제동을 점검한다.", "제동을 점검한 뒤 출발한다."),
        ("작업이 끝난 후 장비를 점검한다.", "작업이 끝난 뒤 장비를 점검한다."),
        ("고장이 난 뒤에 고친다.", "고장이 난 다음에 수리한다."),
        ("전 직원이 교육을 받는다.", "모든 직원이 교육을 받는다."),
        ("열차가 계속 멈춘다.", "열차가 계속하여 정지한다."),
        ("이수하지 않은 직원은 제외한다.", "미이수 직원은 제외한다."),
        ("문이 열리면 경보가 울린다.", "문이 개방되면 경보가 울린다."),
    ],
)
def test_same_order_in_other_words_is_kept(before, after):
    assert judge(before, after) is None


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("창고 문을 잠근다.", "창고 문을 푼다."),
        ("밤에 환풍기를 돌린다.", "낮에 환풍기를 돌린다."),
        ("물이 차면 펌프가 돈다.", "물이 빠지면 펌프가 돈다."),
        ("하차 뒤에 청소를 시작한다.", "하차 전에 청소를 시작한다."),
        ("균열은 대체로 해롭다.", "균열은 대체로 이롭다."),
        ("측정값은 일정하다.", "측정값은 불일정하다."),
        ("이 약품은 물에 녹는다.", "이 약품은 물에 뜬다."),
        ("현장 직원이 먼저 신고한다.", "현장 직원이 나중에 신고한다."),
        ("표지는 앞에 붙인다.", "표지는 뒤에 붙인다."),
        ("이 구간은 평탄하다.", "이 구간은 가파르다."),
        ("승인된 부품만 쓴다.", "미승인된 부품만 쓴다."),
        ("전기를 넣기 전에 덮개를 닫는다.", "전기를 넣은 뒤 덮개를 닫는다."),
        ("습도는 결과에 영향을 준다.", "습도는 결과에 도움을 준다."),
        ("관리자가 기록을 지운다.", "관리자가 기록을 남긴다."),
        ("시험은 실내에서 한다.", "시험은 실외에서 한다."),
        ("새 방식은 기존 방식과 비슷하다.", "새 방식은 기존 방식과 다르다."),
        ("정비 이전에 사진을 찍는다.", "정비 이후에 사진을 찍는다."),
        ("두 신호가 동시에 켜진다.", "두 신호가 번갈아 켜진다."),
        ("검사에 합격한 부품을 단다.", "검사에 불합격한 부품을 단다."),
        ("내년에 자료를 모으고 분석 도구를 만든다.", "자료 확보·분석 도구 제작"),
    ],
)
def test_one_changed_word_is_never_silent(before, after):
    """처음 쟀을 때 조용히 지나간 것이 없던 표본 — 짧은 문장에서 한 군데만 바꿨다."""
    assert judge(before, after) or codes(before, after)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("고장이 난 후 원인을 찾는다.", "고장이 난 뒤 원인을 찾는다."),
        ("부품 수를 줄여 비용을 낮춘다.", "부품 수를 줄이고 비용을 낮춘다."),
        ("기록을 살펴 원인을 찾는다.", "기록을 점검하여 원인을 찾는다."),
        ("온도를 매일 재는 장치를 단다.", "온도를 매일 측정하는 장치를 단다."),
        ("청소 도구를 바꾸는 방법을 찾는다.", "청소 도구를 교체하는 방법을 찾는다."),
        ("표지판이 어두워 보기 어렵다.", "표지판이 어두워 보기 곤란하다."),
        ("직원이 문을 닫은 후 이동한다.", "직원이 문을 닫은 뒤 이동합니다."),
        ("사고가 늘어 점검을 강화한다.", "사고가 증가하여 점검을 강화한다."),
        ("전등을 고치는 데 하루가 걸린다.", "전등을 수리하는 데 하루가 걸린다."),
    ],
)
def test_same_word_and_ending_are_not_reported(before, after):
    assert judge(before, after) is None and codes(before, after) == {}


def test_words_are_one_line():
    """바뀐 말과 없던 말은 한 줄로 알린다."""
    found = codes("센서가 온도를 천천히 잰다.", "센서가 습도를 빠르게 잰다.")
    assert len(found) <= 1
    both = codes("펌프가 물을 퍼낸다. 표지를 붙인다.", "펌프가 흙을 밀어낸다. 형광판을 붙인다.")
    assert "swapped_words" not in both
    assert {"밀어낸다", "형광판"} <= set(both["new_words"])


def test_two_changed_spots_are_reported():
    found = codes("작은 창고에서 자재를 천천히 옮긴다.", "넓은 창고에서 자재를 서둘러 옮긴다.")
    assert found == {"new_words": ["서둘러", "넓은"]}


def test_two_of_three_words_changed_is_still_a_pair():
    assert codes("문을 천천히 닫는다.", "문을 세게 당긴다.") != {}


def test_after_and_next_are_the_same_word():
    assert codes("고장이 난 뒤에 원인을 찾는다.", "고장이 난 다음에 원인을 찾는다.") == {}


def test_words_moved_from_the_next_sentence_are_not_reported():
    """두 문장을 이은 것 — 옆 문장의 말은 바뀐 말이 아니다. 한 낱말만 갈아 끼웠으면 보인다."""
    before = "직원이 아침에 창고를 청소한다. 직원이 저녁에 자재를 옮긴다."
    assert codes(before, "직원이 아침에 창고를 청소하고 저녁에 자재를 옮긴다.") == {}
    two = "작업자가 부품을 상자에 담는다. 점검자가 상자를 창고로 나른다."
    assert codes(two, "작업자가 상자에 담아 창고로 나른다.") == {"swapped_words": ["담아"]}
    swapped = "직원이 저녁에 창고를 청소한다. 직원이 저녁에 자재를 옮긴다."
    assert codes(before, swapped) == {"swapped_words": ["저녁에"]}


# ── 이어 주는 말 앞의 완료 명사 ─────────────────────────────
PLAN_TWO = "올해 예측 방법을 만들고, 내년에 두 역에 적용한다."


@pytest.mark.parametrize("link", [" 및 ", " 그리고 ", "·", "와 ", ", ", " 또는 "])
def test_done_noun_before_a_link_is_dropped(link):
    assert judge(PLAN_TWO, f"예측 방법 확보{link}두 역 적용") == "achieved"
    assert judge(PLAN_TWO, f"예측 방법 구축함{link}두 역 적용") is not None


def test_planned_noun_before_a_link_is_kept():
    assert judge(PLAN_TWO, "예측 방법 확보 및 두 역 적용 예정") is None


# ── 앞으로의 일이라는 말 ───────────────────────────────────
def test_lost_future_is_reported_in_bullets_only():
    before = "운영 시간을 조정하는 방안을 제안하고자 한다."
    assert "will_lost" in codes(before, "운영 시간을 조정하는 방안을 제안")
    assert "will_lost" not in codes(before, "운영 시간을 조정하는 방안을 제안한다.")
    assert "will_lost" not in codes(before, "운영 시간 조정 방안 제안 예정")
    later = "도면을 옮기면 찾는 시간이 줄어들 것이다."
    assert "will_lost" in codes(later, "도면을 옮기면 찾는 시간 감소")
    assert "will_lost" not in codes("새로 산 것이다.", "새로 산 것")
