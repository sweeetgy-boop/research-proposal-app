"""알림의 두 단계 (ADR 0148) — 경고와 옅은 표시, 그리고 띄우지 않는 같은 뜻. 예문은 모두 지어낸 것이다."""

# ruff: noqa: E501 — 예문은 한 줄에 둔다
from __future__ import annotations

import pytest

from rra.domain.rules import edit_compare, edit_levels, edit_marks, edit_rewrite

SAME = [
    ("벽 두께가 3cm보다 얇으면 덧댄다.", "벽 두께가 3cm 미만이면 덧댄다."),
    ("짐이 20kg보다 무거울 때는 둘이 든다.", "짐이 20kg을 초과할 때는 둘이 든다."),
    ("물 온도는 40도를 넘지 않게 한다.", "물 온도는 40도 이하로 한다."),
    ("한 사람이 세 번 넘게 신청하지 못한다.", "한 사람이 세 번까지만 신청한다."),
    ("넘어진 손님은 한 명도 없었다.", "넘어진 손님이 없었다."),
    ("유리가 깨진 적은 없었다.", "유리는 깨지지 않았다."),
    ("약 30분이 걸렸다.", "30분쯤 걸렸다."),
    ("창고는 15분가량 걸어야 나온다.", "창고까지는 걸어서 15분 정도이다."),
    ("회비는 해마다 두 번 걷는다.", "회비는 연 2회 걷는다."),
    ("차례는 정하지 않았다.", "차례는 미정이다."),
    ("표가 없는 사람은 들어가지 못한다.", "표가 있는 사람만 들어간다."),
    ("소리가 바뀌지 않았다.", "소리는 그대로였다."),
    ("문을 닫은 뒤에 불을 끈다.", "문을 닫기 전에는 불을 끄지 않는다."),
    ("의자 40개 가운데 6개가 부러졌다.", "부러진 의자는 40개 중 6개이다."),
    ("1호기는 5분, 2호기는 9분이 걸렸다.", "걸린 시간은 1호기가 5분, 2호기가 9분이었다."),
    ("먼저 A관은 12명, B관은 30명이 썼다.", "B관은 30명, A관은 12명이 먼저 썼다."),
    ("화분마다 물통을 하나씩 둔다.", "화분마다 물통을 한 개씩 둔다."),
    ("값이 3만 원에서 2만 원으로 내렸다.", "값이 3만 원에서 2만 원으로 낮아졌다."),
    ("지붕은 다음 달에 고친다.", "지붕은 다음 달에 수리한다."),
    ("비가 온 날에는 45분쯤 늦었다.", "우천 시에는 45분 정도 지연되었다."),
    ("재료는 두 가지를 쓴다. 하나는 나무이고 하나는 돌이다.", "재료는 나무와 돌 두 가지를 쓴다."),
    ("가게는 9시부터 6시까지 연다.", "가게는 9시에 열어 6시에 닫는다."),
    ("이 약은 하루에 최대 3알 먹는다.", "이 약은 하루 3알까지 먹는다."),
    ("손님 절반이 만족했다.", "손님의 반이 만족했다."),
    ("키가 1m보다 작은 아이는 탈 수 없다.", "키 1m 미만 어린이는 탑승할 수 없다."),
    ("방은 5개인데 3개는 비어 있다.", "방 5개 가운데 3개는 비어 있다."),
    ("감기에 걸린 사람은 오지 않는다.", "감기에 걸린 사람은 참석하지 않는다."),
    ("고장은 줄었으나 비용은 줄지 않았다.", "고장은 감소하였으나 비용은 감소하지 않았다."),
    ("책은 2주 안에 돌려준다.", "책은 2주 이내에 반납한다."),
    ("보름마다 필터를 간다.", "필터는 보름에 한 번 교체한다."),
]  # fmt: skip

CHANGED = [
    ("벽 두께가 3cm보다 얇으면 덧댄다.", "벽 두께가 3cm 이하이면 덧댄다."),
    ("짐이 20kg보다 무거울 때는 둘이 든다.", "짐이 20kg보다 가벼울 때는 둘이 든다."),
    ("물 온도는 40도를 넘지 않게 한다.", "물 온도는 40도를 넘게 한다."),
    ("한 사람이 세 번 넘게 신청하지 못한다.", "한 사람이 세 번 넘게 신청한다."),
    ("한 사람이 세 번 넘게 신청하지 못한다.", "한 사람이 두 번까지만 신청한다."),
    ("유리가 깨진 적은 없었다.", "유리가 깨진 적이 있었다."),
    ("문을 닫은 뒤에 불을 끈다.", "문을 닫기 전에 불을 끈다."),
    ("의자 40개 가운데 6개가 부러졌다.", "의자 6개 가운데 40개가 부러졌다."),
    ("1호기는 5분, 2호기는 9분이 걸렸다.", "걸린 시간은 1호기가 9분, 2호기가 5분이었다."),
    ("A관은 12명, B관은 30명이 썼다.", "B관은 12명, A관은 30명이 썼다."),
    ("값이 3만 원에서 2만 원으로 내렸다.", "값이 2만 원에서 3만 원으로 올랐다."),
    ("표가 없는 사람은 들어가지 못한다.", "표가 없는 사람만 들어간다."),
    ("소리가 바뀌지 않았다.", "소리가 바뀌었다."),
    ("고장은 줄었으나 비용은 줄지 않았다.", "고장은 줄지 않았으나 비용은 줄었다."),
    ("손님이 30명보다 많으면 문을 닫는다.", "손님이 30명 이상이면 문을 닫는다."),
    ("표는 매주 새로 뽑는다.", "표는 매주 새로 뽑을 예정이다."),
    ("김치는 15통, 두부는 70모보다 적었다.", "김치는 15통, 두부는 70모보다 많았다."),
    ("점수가 60점을 넘으면 합격이고, 넘지 않으면 다시 본다.", "점수가 60점 이상이면 합격이고, 미만이면 다시 본다."),
    ("어제 표지판을 세웠다. 울타리는 봄에 세운다.", "어제 표지판을 세웠다. 울타리도 세웠다."),
    ("문을 닫지 않고 불을 끈다.", "문을 닫고 불을 끄지 않는다."),
    ("사고는 확인하지 못했다.", "사고는 없었다."),
]  # fmt: skip


def known(before: str, after: str) -> tuple[list[str], list[str], list[str]]:
    """(버린 까닭, 규칙이 바뀌었다고 아는 표시, AI 가 콕 집어 같다고 해야 지워지는 것까지)."""
    src = edit_marks.Source(id="s", text=edit_marks.calm(before))
    kept, dropped = [], []
    for s in edit_marks.sentences(after):
        why = edit_marks.judge(s, src)
        (dropped if why else kept).append(why or s)
    m = edit_rewrite.mark_up(kept, src)
    each = [x for marks in (*m.each, m.whole) for x in marks]
    return (
        dropped,
        [x.code for x in each if x.sure],
        [x.code for x in each if x.sure or edit_compare.guarded(x)],
    )


@pytest.mark.parametrize(("before", "after"), SAME)
def test_the_same_meaning_is_never_a_known_change(before, after):
    """규칙이 안다고 하면 AI 가 같다고 해도 뜬다 — 같은 뜻에는 그러지 않는다."""
    assert known(before, after)[:2] == ([], [])


@pytest.mark.parametrize(("before", "after"), CHANGED)
def test_a_changed_condition_or_denial_does_not_go_quietly(before, after):
    dropped, _, marks = known(before, after)
    assert dropped or marks
    assert all(edit_levels.level_of(c) == "warn" for c in marks)


def test_level_of_every_notice():
    faint = {c for c in edit_rewrite.NOTICE_MESSAGES if edit_levels.level_of(c) == "faint"}
    assert faint == {"from_instruction", "split_grounds", "length_off"}
    assert {k for k in edit_levels.KINDS if edit_levels.level_of(f"ai_{k}") == "faint"} == {
        "decor", "omitted", "nuance",
    }  # fmt: skip
    assert edit_levels.level_of("처음 보는 갈래") == "warn"


BEFORE = "화분은 비가 그치면 마당에 내놓는다. 측정은 아침에 한다."


@pytest.mark.parametrize(
    ("kind", "mine", "theirs", "sentence", "want"),
    [
        ("decor", "직접", "", "화분은 비가 그치면 직접 마당에 내놓는다.", "decor"),
        ("decor", "더욱 꼼꼼히", "", "측정은 아침에 더욱 꼼꼼히 한다.", "decor"),
        ("decor", "수레로", "", "화분은 비가 그치면 수레로 마당에 내놓는다.", "new"),
        ("decor", "두 번", "", "측정은 아침에 두 번 한다.", "new"),
        ("omitted", "", "비가 그치면", "", "lost"),
        ("omitted", "", "마당에", "", "omitted"),
        ("nuance", "내놓지 않는다", "내놓는다", "", "negation"),
        ("nuance", "꺼내 둔다", "내놓는다", "", "nuance"),
        ("target", "화분을", "측정은", "", "target"),
    ],
)
def test_the_rules_weigh_what_the_ai_called_light(kind, mine, theirs, sentence, want):
    assert edit_levels.weigh(kind, mine, theirs, sentence, BEFORE, [BEFORE]) == want


def test_a_word_spelled_out_is_not_a_new_thing():
    assert not edit_levels.brings_fact("작업", "측정 작업은 아침에 한다.", BEFORE, [BEFORE])
