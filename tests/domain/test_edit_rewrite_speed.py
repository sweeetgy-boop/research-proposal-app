"""고친 글 검사가 이상한 글에서도 글 길이에 어울리는 시간만 쓴다 (ADR 0134).

모두 `assess` 로 잰다 — 실제 입구이고, 판정·알림·차이를 모두 지난다. CPU 시간으로, 글이 네 배일
때의 비율을 본다: 비례하면 4배, 제곱이면 16배, 되풀이가 겹친 정규식이면 끝나지 않는다. 짧게 끝나면
비율을 보지 않는다(지금은 모두 0.2초 안, 고치기 전에는 1~7초). 짧은 문장이 아주 많은 글은 공용
검사가 문장마다 허용 글을 다시 훑어 상한 글자 수에서 1~3초가 걸리고 제곱보다 조금 느리게 는다(약
10배) — 제곱을 넘지 않는지만 본다. 초로 재면 CI 기계의 빠르기에 따라 실패한다.
"""

from __future__ import annotations

import gc
import time

import pytest

from rra.domain.models.edit_doc import EditAllow, EditParagraph, EditRun, RewriteAction
from rra.domain.rules import (
    edit_asks,
    edit_compare,
    edit_marks,
    edit_meaning,
    edit_measures,
    edit_names,
    edit_rewrite,
    edit_swaps,
    edit_tense,
    edit_words,
)

ALLOW = EditAllow(blocks=["paragraph"], bold=True, max_blocks=10, max_chars=9000)
ACTION = RewriteAction(label="고치기", prompt="고친다", min_ratio=0.0, max_ratio=5.0)
SMALL, LARGE = 1000, 4000  # 4000 = config/editor.yaml ai.max_chars


@pytest.fixture(autouse=True)
def no_collection():
    """재는 동안 메모리 정리가 끼어들지 않게 — 다른 시험이 남긴 객체의 수에 흔들린다."""
    gc.collect()
    gc.disable()
    yield
    gc.enable()


def forget():
    modules = (
        edit_marks, edit_meaning, edit_measures, edit_names, edit_rewrite, edit_swaps, edit_tense,
        edit_words,
    )  # fmt: skip
    for module in modules:
        for made in vars(module).values():
            if hasattr(made, "cache_clear"):
                made.cache_clear()


def fits(small: float, large: float) -> bool:
    return large < 0.5 or large < small * 9


def spent(before: str, after: str) -> tuple[float, edit_rewrite.Assessed]:
    source = edit_rewrite.Source(id="s1:x:0", text=before)
    paragraph = EditParagraph(id=source.id, runs=[EditRun(text=before)])
    best = 9e9
    for _ in range(3):
        forget()
        start = time.thread_time()
        out = edit_rewrite.assess(
            {0: [after]}, [source], [paragraph],
            allow=ALLOW, action=ACTION, room=10, max_pieces=4, mark="t",
        )  # fmt: skip
        best = min(best, time.thread_time() - start)
    return best, out


UNITS = ["가", "가 ", "구축", "1", "1 ", "1,", "1.", "한 번", "10kV ", "5mm 이상 ", "늘린다 ",
         "줄지 않", "보다 ", "하고 있", "A-", "연구 ", "기준 ", "김", "1조", "수 ", "약 1", "국내 ",
         "매일 ", " ", "점검 체계를 구축한다. ",
         "배수로 5mm 이상이면 교체를 추진한다. "]  # fmt: skip


@pytest.mark.parametrize("unit", UNITS)
@pytest.mark.parametrize("ended", [False, True])
def test_time_grows_with_the_size(unit, ended):
    """같은 글자의 되풀이 — 한 덩어리로, 또 문장으로 끊어서(그래야 버려지지 않고 알림까지 간다)."""

    def text(size: int) -> str:
        block = (unit * 60)[:60] + "다. " if ended else unit
        return (block * size)[:size]

    small, _ = spent(text(SMALL), text(SMALL) + " 점검한다.")
    large, out = spent(text(LARGE), text(LARGE) + " 점검한다.")
    assert out.changes[0].notices != [] or out.changes[0].dropped or out.changes[0].diff
    assert "too_long" not in {n.code for n in out.changes[0].notices}  # 검사를 건너뛰지 않았다
    assert fits(small, large)


@pytest.mark.parametrize("unit", ["가", "구축", "을", "하고", "연구"])
def test_plain_answer_to_a_solid_source(unit):
    """띄어쓰기 없이 이어진 원문에 멀쩡한 답 — 답이 짧아 버려지지 않고 원문을 끝까지 읽는다."""
    answer = "배수로 점검 체계를 2곳에 구축할 계획이다."
    small, _ = spent((unit * SMALL)[:SMALL], answer)
    large, _ = spent((unit * LARGE)[:LARGE], answer)
    assert fits(small, large)


@pytest.mark.parametrize(
    "line",
    ["{i}건은 {n}명이 본다. ", "제{i}구간은 {n}mm 이상이면 갈고 {i}일마다 살핀다. "],
)
def test_many_different_numbers(line):
    def text(size: int) -> str:
        return "".join(line.format(i=i, n=i * 7) for i in range(1, size))[:size]

    small, _ = spent(text(SMALL), text(SMALL).replace("다.", "는 것이다."))
    large, out = spent(text(LARGE), text(LARGE).replace("다.", "는 것이다."))
    assert out.changes[0].state == "changed"
    assert large < small * (LARGE / SMALL) ** 2


def test_splitting_a_solid_run_never_changes_the_text():
    solid = "가" * 300
    _, out = spent(solid, f"{solid}. 점검한다.")
    assert out.changes[0].before == solid
    assert out.changes[0].blocks[0].runs[0].text.startswith(solid)


def test_diff_of_one_repeated_word():
    """같은 낱말만 되풀이한 글은 흔한 낱말을 짝짓지 않는다 — 이어 붙이면 여전히 두 글이 된다."""
    before = "가 " * 8000
    after = f"나 {before[:8000]}다 {before[8000:]}"
    start = time.thread_time()
    parts = edit_rewrite.diff(before, after)
    assert time.thread_time() - start < 2
    assert "".join(p.text for p in parts if p.op != "add") == before
    assert "".join(p.text for p in parts if p.op != "del") == after


@pytest.mark.parametrize("unit", [*UNITS, "출처를 ", "빼 ", "넣어 ", "200자로 ", "완료로 "])
def test_asks_and_questions_take_little_time(unit):
    text = (unit * LARGE)[:LARGE]
    _, found = spent(text, text + " 새로운 말을 넣는다.")
    source = edit_rewrite.Source(id="s1:x:0", text=text)
    forget()
    start = time.thread_time()
    edit_compare.questions(found, [source], [text])
    edit_asks.unfollowed(text[:500], text, text, [text])
    edit_asks.facts(text[:500])
    edit_asks.length_note(text[:500], text, text)
    assert time.thread_time() - start < 1.0
