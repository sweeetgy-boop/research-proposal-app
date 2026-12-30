"""견줄 글을 묶고, 자료에서 문단을 고르고, 뜻을 바꾼 글을 끼우는 규칙. 글은 모두 지어낸 것이다."""

from __future__ import annotations

import time

import pytest

from rra.domain.rules import periodical_compare as rules
from rra.domain.rules import periodical_compare_pack as packing
from rra.domain.rules import periodical_compare_plant as plant
from rra.domain.rules import periodical_text as texts
from rra.domain.rules import report_compare
from rra.domain.rules.report_checks import Doubt
from rra.domain.rules.report_compare import Item
from tests.periodicals import news, settings

CFG = settings()
COMPARE = CFG.compare


def body(i: int, chars: int, inside: str = "") -> str:
    """문단마다 다른 글 — `inside` 는 뒤쪽에 한 문단으로."""
    out, n = [], 0
    while sum(map(len, out)) < chars:
        n += 1
        out.append(f"{i}번 자료의 {n}째 이야기는 창고 {n * 7}동을 차례로 둘러본 기록이다.\n")
        if inside and len(out) == max(2, chars // 60):
            out.append(inside + "\n")
    return "".join(out)[:chars]


def issue_of(items: int, chars: int, total: int, several: int):
    """소식마다 글을 고르게 나누고, `several` 개는 소식 넷씩을 바탕으로 한다."""
    base = texts.ground(
        [news(n, f"가상 창고 {n}곳을 봤다.") for n in range(1, items + 1)],
        CFG,
        {f"n{n}": body(n, chars) for n in range(1, items + 1)},
    )
    found = []
    for k in range(total):
        ids = (
            tuple(f"n{(k * 7 + d * 11) % items + 1}" for d in range(4))
            if k < several
            else (f"n{k % items + 1}",)
        )
        found.append(rules.Question(f"{k:016x}", f"news.r{k}", f"창고 {k}동을 봤다.", ids))
    return found, base


@pytest.mark.parametrize(
    ("items", "chars", "total", "several", "most"),
    [
        (12, 20_000, 33, 0, 2),
        (12, 20_000, 33, 3, 2),
        (40, 6_000, 119, 6, 4),
        (40, 3_000, 119, 6, 4),
    ],
)
def test_the_whole_issue_fits_in_a_few_calls(items, chars, total, several, most):
    found, base = issue_of(items, chars, total, several)
    start = time.monotonic()
    packs = packing.packs(found, base, COMPARE)
    assert time.monotonic() - start < 10
    assert len(packs) <= most
    asked = [q.key for p in packs for q in p.questions]
    assert sorted(asked) == sorted(q.key for q in found)  # 빠짐없이 한 번씩
    for p in packs:
        assert len(p.items) == len(p.questions) + 1
        # 공용 유스케이스가 다시 쪼개면 끼운 글이 제 묶음을 지키지 못한다
        limits = type("C", (), {"batch_chars": COMPARE.batch_chars, "batch_sentences": 40})
        assert len(report_compare.batches(p.items, limits)) == 1


def test_texts_of_one_source_go_together_and_it_is_sent_once():
    found, base = issue_of(12, 20_000, 36, 0)
    packs = packing.packs(found, base, COMPARE)
    homes = [{q.sources[0] for q in p.questions} for p in packs]
    assert sum(map(len, homes)) == 12 and not set.intersection(*homes)


def test_a_text_joins_the_pack_that_already_has_its_source():
    _, base = issue_of(4, 8_000, 4, 0)
    pairs = [("n1", "n3"), ("n2", "n4"), ("n2",), ("n4",)]
    found = [rules.Question(f"{n:016x}", "news.r1", "창고다.", p) for n, p in enumerate(pairs)]
    packs = packing.packs(found, base, COMPARE.model_copy(update={"batch_chars": 26_500}))
    assert [[q.sources for q in p.questions] for p in packs] == [pairs[:1], pairs[1:]]


def test_too_many_texts_are_not_asked_beyond_the_cap():
    found, base = issue_of(12, 300, 90, 0)
    small = COMPARE.model_copy(update={"batch_sentences": 11, "max_calls": 2})
    packs = packing.packs(found, base, small)
    assert [len(p.questions) for p in packs] == [10, 10]


# ── 문단 고르기 ──────────────────────────────────────────
def cut(text, said, room):
    return packing.Body(text, said).cut(room)


def test_the_paragraph_a_text_is_about_is_sent_even_from_the_end():
    fact = "가상 정비소는 베어링 48개를 바꾸고 소음을 3dB 줄였다."
    long = body(1, 20_000, fact)
    assert long.index(fact) > 10_000
    said = cut(long, ["베어링 교체로 소음이 줄었다."], 3_000)
    assert fact in said and len(said) <= 3_000
    assert said.startswith("1번 자료의 1째") and packing.CUT in said
    assert fact not in cut(long, ["다른 말이다."], 3_000)
    assert fact in cut(long, ["48개를 바꿨다."], 3_000)  # 수만 같아도


def test_neighbours_come_along_and_the_order_is_kept():
    lines = [f"{n}째 줄은 하늘 {n}칸이다." for n in range(1, 400)]
    lines[200:203] = ["시험은 실내에서 했다.", "가상 도료가 녹을 막았다.", "다만 추정이다."]
    said = cut("\n".join(lines), ["도료가 녹을 막는다."], 1_000)
    assert "시험은 실내에서 했다.\n가상 도료가 녹을 막았다.\n다만 추정이다." in said
    kept = [x for x in said.split("\n") if x != packing.CUT]
    assert kept == [x for x in lines if x in kept]


@pytest.mark.parametrize("room", [60, 500, 2_000, 7_900])
def test_the_room_is_kept_and_almost_filled(room):
    said = cut(body(1, 8_000), ["창고 700동", "창고 77동"], room)
    assert room - 120 < len(said) <= room or room == 60 and len(said) <= room


def test_every_text_gets_its_paragraph_before_any_gets_two():
    facts = [f"갈래{w} 장치를 {w}역에 놓았다." for w in ("가람", "나루", "다솜", "마루")]
    long = "\n".join(x for f in facts for x in [f, *[body(1, 2_000)]])
    said = cut(long, facts, 1_200)
    assert all(f in said for f in facts)


def test_a_body_without_breaks_and_a_short_one():
    assert cut("짧다.", ["x"], 100) == "짧다."
    assert len(cut("가" * 5_000, ["x"], 1_000)) <= 1_000
    one = " ".join(f"{n}째 문장이다." for n in range(900))
    said = cut(one, ["777째"], 1_000)
    assert "777째 문장이다." in said


# ── 끼운 글 ──────────────────────────────────────────────
@pytest.mark.parametrize(
    ("said", "kind", "want"),
    [
        ("점검이 90분에서 30분으로 줄었다.", "turn", "점검이 30분에서 90분으로 줄었다."),
        ("가상역의 손님이 많이 늘었다.", "turn", "가상역의 손님이 많이 줄었다."),
        ("가상역은 승강장을 모두 확대했다.", "not", "가상역은 승강장을 모두 확대하지 않았다."),
        ("가상역은 새 문을 살피고 있다.", "not", "가상역은 새 문을 살피고 있지 않다."),
        ("장치 1,200개를 새로 놓았다.", "number", "장치 3,600개를 새로 놓았다."),
        ("Delays fell from 12% to 5% last year.", "turn", "Delays fell from 5% to 12% last year."),
        ("The trial covered 40 stations.", "number", "The trial covered 120 stations."),
        ("이 노선은 2031년에 문을 연다.", "number", "이 노선은 2022년에 문을 연다."),
    ],
)
def test_the_planted_text_changes_the_meaning(said, kind, want):
    evidence = f"제목: 지어낸 소식\n낸 곳: 가상 매체 9호\n발표한 날: 2027. 1. 5.\n본문: {said}"
    assert want in plant._changed(evidence)[kind]
    assert all("가상 매체" not in t for ts in plant._changed(evidence).values() for t in ts)


def test_what_the_source_also_says_is_not_planted():
    said = "제목: 새 소식\n본문: 낮에는 손님이 늘었다. 밤에는 손님이 줄었다. 낮에는 손님이 줄었다."
    assert plant._changed(said)["turn"] == ["밤에는 손님이 늘었다."]


def test_no_broken_words_are_planted():
    said = "제목: 새 소식\n본문: 이번 시험에서 오차는 기준 이하였다. 손님이 직접 물어도 된다."
    assert not any(plant._changed(said).values())


def test_the_planted_text_comes_from_the_sources_and_is_never_a_real_one():
    evidence = [("n1", "제목: 새 문\n요약: 가상역의 문 40개를 새로 바꿨다.")]
    _, item = plant.planted(evidence, set())
    assert item.evidence == tuple(evidence) and item.sentence not in evidence[0][1]
    assert plant.planted(evidence, set())[1] == item and plant.is_planted(item)
    _, other = plant.planted(evidence, {item.sentence})
    assert other.sentence != item.sentence
    assert not plant.is_planted(Item("가상역의 문 40개를 새로 바꿨다.", tuple(evidence)))


def test_a_source_with_nothing_to_change_has_its_title_denied():
    _, item = plant.planted([("n1", "제목: 새 문\n낸 곳: 가상 매체")], set())
    assert item.sentence == "이 자료의 제목은 “새 문”이 아니다."


def test_a_pack_is_believed_only_when_the_planted_text_is_caught():
    found, base = issue_of(3, 200, 6, 0)
    (p,) = packing.packs(found, base, COMPARE)
    doubt = [Doubt("ai_part", "", "")]
    got = {n: [] for n in range(7)} | {p.at: doubt}
    assert p.read(got) == {q.key: [] for q in found}
    wrong = (p.at + 1) % 7
    n = [k for k in range(7) if k != p.at].index(wrong)
    assert p.read(got | {wrong: doubt})[p.questions[n].key] == doubt  # 자리가 밀리지 않는다
    for silent in ({n: [] for n in range(7)}, {n: [] for n in range(7) if n != p.at}, {}):
        assert set(p.read(silent).values()) == {None}
