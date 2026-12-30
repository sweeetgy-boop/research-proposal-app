"""숫자를 고른 뒤 — 걸린 문장만 바뀌고 관계없는 문장은 글자까지 그대로다 (ADR 0137)."""

from __future__ import annotations

import json
import random

import pytest

from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.compose_report import ComposeReport
from rra.application.usecases.report_calls import Budget
from rra.composition import load_settings
from rra.config_loader import feature_config
from rra.domain.models.final_report import CheckNote, Paragraph, Ref
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import NumberConflict, NumberSide, ReportWork
from rra.domain.rules import report_status, report_swap
from tests.tools.report_docs import doc

CFG = feature_config(load_settings(), "final_report", FinalReportSettings)
OTHERS = [
    "난간은 바닷바람이 닿는 곳에서 먼저 상했다.",
    "조명은 켜 둔 시간이 길수록 빨리 어두워졌다.",
    "손잡이는 “어른과 아이가 함께 쓰기에 알맞은 높이로 두 줄을 달았다”.",
    "안내 방송은 하루 14번 나갔다.",
    "계단 폭은 1.2m로 좁았다.",
    "창문을 연 칸에서는 소음이 4.5dB 컸다!",
    "승강장 바닥은 비가 와도 미끄럽지 않았다.",
    "상자 52건을 창고로 옮겼다.",  # 값만 같은 다른 이야기
    "이러한 일은 겨울에 드물었다.",
]
LOSERS = [
    "셋째 해의 막힘 건수는 52건이다.",
    "막힘 건수는 셋째 해에 52건으로 가장 많았다.",
]
GOOD = "셋째 해의 막힘 건수는 56건으로 가장 많았다."
DOCS = {
    "src1": doc("1. 배수로", "셋째 해의 막힘 건수는 52건이다.", *OTHERS),
    "src2": doc("1. 배수로", "셋째 해의 막힘 건수는 56건으로 가장 많았다."),
}


def refs(source: str) -> list[Ref]:
    return [Ref(source=source, block=b.id) for b in DOCS[source].blocks if b.kind == "paragraph"]


CONFLICT = NumberConflict(
    id="n1",
    item="배수로 — 셋째 해의 막힘 건수",
    sides=[
        NumberSide(value="52건", refs=refs("src1")[:1]),
        NumberSide(value="56건", refs=refs("src2")[:1]),
    ],
    chosen="56건",
)
ANSWERS = [
    [GOOD],  # 바르게
    [GOOD, "막힘은 줄었다."],
    [f"{GOOD} 조명은 켜 둔 시간이 길수록 빨리 어두워졌다."],  # 다른 말까지
    ["셋째 해의 막힘 건수는 52건이다."],  # 고르지 않은 값
    ["막힘은 987건이었다."],  # 지어낸 값
    ["56건이다."],  # 옛 문장의 말을 잃었다
    [],
]


class Answers:
    def __init__(self, *texts: list[str]):
        self.texts, self.prompts = list(texts), []

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        self.prompts.append(prompt)
        texts = self.texts[len(self.prompts) % len(self.texts)]
        return json.dumps(
            {"paragraphs": [{"text": t, "refs": ["p1"]} for t in texts]}, ensure_ascii=False
        )


async def again(p: Paragraph, llm, where: str = "s1"):
    compose = ComposeReport(ArgonFirst(None, llm), "쓰기", CFG)
    return await compose.again(p, where, "장", "절", [], DOCS, [CONFLICT], ["n1"], Budget(100))


def paragraph(sentences: list[str], **more) -> Paragraph:
    return Paragraph(id="p1", text=" ".join(sentences), refs=refs("src1"), **more)


def split(text: str) -> list[str]:
    return [text[a:b] for a, b in report_swap.sentences(text)]


@pytest.mark.parametrize("where", ["s1", "summary.result"])
async def test_what_does_not_say_the_number_stays_to_the_letter(where):
    changed = 0
    for seed in range(400):
        rng = random.Random(seed)
        rest = rng.sample(OTHERS, rng.randint(0, len(OTHERS)))
        lost = rng.sample(LOSERS, rng.randint(1, len(LOSERS)))
        mixed = [*rest, *lost]
        rng.shuffle(mixed)
        noted = [CheckNote(text=s, reason="원문과 견주어 보십시오.") for s in rest if "창문" in s]
        p = paragraph(
            mixed, bold=["바닷바람"] if "바닷바람" in " ".join(rest) else [], checks=noted
        )
        llm = Answers(*(rng.choice(ANSWERS) for _ in range(4)))
        got = await again(p, llm, where)
        assert not got.why
        new = got.paragraph or p
        if got.paragraph is None or got.left:
            new = report_status.left_to_hand(new, ["n1"], [CONFLICT])
        now = split(new.text)
        assert len(now) == len(mixed), seed
        for old, made in zip(mixed, now, strict=True):
            if old in rest:
                assert made == old, seed
            else:
                assert made in (old, GOOD), seed
        assert new.bold == p.bold and [n for n in new.checks if n in noted] == noted
        if rest:
            assert {r.block for r in p.refs} <= {r.block for r in new.refs if r.source == "src1"}
        # 바꾸지 못한 문장은 사람에게 알린다
        for s in now:
            assert s not in LOSERS or any(n.text == s for n in new.checks), seed
        work = ReportWork(number_conflicts=[CONFLICT])
        assert not report_status.number_targets(_report(new), work), seed
        changed += new.text != p.text
    assert changed > 100


def _report(p: Paragraph):
    from rra.domain.models.final_report import Chapter, FinalReport, Section

    return FinalReport(chapters=[Chapter(id="c1", sections=[Section(id="s1", blocks=[p])])])


async def test_the_unchosen_number_is_not_sent():
    llm = Answers([GOOD])
    got = await again(paragraph([OTHERS[0], LOSERS[1], OTHERS[1]]), llm)
    assert got.paragraph.text == f"{OTHERS[0]} {GOOD} {OTHERS[1]}" and not got.left
    assert all("52건" not in p and report_swap.BLANK in p for p in llm.prompts)


async def test_a_sentence_that_would_lose_another_fact_is_left_to_the_user():
    old = "셋째 해의 막힘 건수는 52건이고 안내 방송은 하루 14번 나갔다."
    got = await again(paragraph([old, OTHERS[0]]), Answers([GOOD]))
    assert got.paragraph is None and got.left


async def test_half_a_quote_is_not_taken_out():
    texts = ["앞 문장은 “길다.", "막힘 건수는 셋째 해에 52건이다” 라고 적었다."]
    llm = Answers([GOOD])
    got = await again(paragraph(texts), llm)
    assert got.paragraph is None and got.left and not llm.prompts


async def test_no_answer_changes_nothing():
    class Silent:
        async def complete(self, *_a, **_k):
            raise RuntimeError("답이 없다")

    got = await again(paragraph([LOSERS[0], OTHERS[0]]), Silent())
    assert got.why and got.paragraph is None


def test_unchoosing_empties_only_what_said_it():
    open_ = CONFLICT.model_copy(update={"chosen": None, "cleared": True})
    p = paragraph([OTHERS[7], OTHERS[2], LOSERS[0], OTHERS[5]])
    kept, blank = report_status.emptied(p, ["n1"], [open_], {"p1"})
    assert kept.text == " ".join([OTHERS[7], OTHERS[2], OTHERS[5]])
    assert not blank.text and blank.needs == ["number:n1"]


async def test_a_neighbour_from_the_unchosen_side_is_marked_not_removed():
    """바꾼 값의 방법·조건을 말하는 이웃 문장은 고른 값의 것이 아닐 수 있다."""
    how = "막힘 건수는 청소 기록이 없는 날을 빼고 셌다."
    lost = doc("1. 배수로", f"셋째 해의 막힘 건수는 52건이다. {how}", OTHERS[0])
    docs = {"src1": lost, "src2": DOCS["src2"]}
    both = [
        r for r in (Ref(source="src1", block=b.id) for b in lost.blocks if b.kind == "paragraph")
    ]
    conflict = CONFLICT.model_copy(
        update={"sides": [NumberSide(value="52건", refs=both[:1]), CONFLICT.sides[1]]}
    )
    p = Paragraph(id="p1", text=f"{LOSERS[1]} {how} {OTHERS[0]}", refs=both)
    compose = ComposeReport(ArgonFirst(None, Answers([GOOD])), "쓰기", CFG)
    got = await compose.again(p, "s1", "장", "절", [], docs, [conflict], ["n1"], Budget(100))
    assert got.paragraph.text == f"{GOOD} {how} {OTHERS[0]}"
    assert [(n.text, n.reason) for n in got.paragraph.checks if n.text != GOOD] == [
        (how, report_swap.BESIDE)
    ]


@pytest.mark.parametrize(
    ("old", "new", "ok"),
    [
        ("셋째 해의 막힘 건수는 52건이다.", "셋째 해의 막힘 건수는 56건이다.", True),
        ("셋째 해의 막힘 건수는 52건으로 크게 늘었다.", "셋째 해의 막힘 건수는 56건이다.", False),
        ("셋째 해의 막힘 건수는 52건 이상이다.", "셋째 해의 막힘 건수는 56건이다.", False),
        ("비가 오면 셋째 해의 막힘 건수는 52건이다.", "셋째 해의 막힘 건수는 56건이다.", False),
        ("셋째 해의 막힘 건수는 약 52건이다.", "셋째 해의 막힘 건수는 56건이다.", False),
        (
            "18곳에서 셋째 해의 막힘 건수는 52건이다.",
            "여러 곳에서 셋째 해의 막힘 건수는 56건이다.",
            False,
        ),
        (
            "셋째 해의 막힘 건수는 52건으로 크게 늘었다.",
            "셋째 해의 막힘 건수는 56건으로 크게 늘었다.",
            True,
        ),
    ],
)
def test_changing_the_number_must_not_lose_the_rest(old, new, ok):
    spot = report_swap.Spot(0, len(old), old, ("n1",))
    blocks = [("src2", refs("src2")[0].block)]
    assert report_swap.fits(spot, new, blocks, [CONFLICT]) is ok


def test_a_quoted_sentence_ends_at_its_closing_mark():
    text = "그는 “막힘이 늘었다.” 셋째 해의 막힘 건수는 52건이다."
    assert split(text) == ["그는 “막힘이 늘었다.”", "셋째 해의 막힘 건수는 52건이다."]


@pytest.mark.parametrize(
    ("old", "new", "ok"),
    [
        ("비 온 뒤 막힘은 52건이다.", "막힘은 56건이다.", False),
        ("비 온 뒤 막힘은 52건이다.", "비 온 뒤 막힘은 56건이다.", True),
        ("큰 막힘은 52건이다.", "막힘은 56건이다.", False),
        ("막힘은 52건이 더 나왔다.", "막힘은 56건이 나왔다.", False),
        ("막힘은 52건을 넘었다.", "막힘은 56건을 넘었다.", True),  # 수에 붙은 조사는 낱말이 아니다
        ("막힘은 52건이다.", "막힘은 56건으로 나타났다.", True),
    ],
)
def test_a_one_letter_word_is_not_lost(old, new, ok):
    assert (not report_swap.dropped_words(old.replace("52건", report_swap.BLANK), new)) is ok


async def test_not_compared_stays_with_the_paragraph():
    """견주지 못했다는 표시가 달린 문장이 바뀌어도 문단에 남는다."""
    why = report_swap.report_checks.reason([report_swap.report_checks.Doubt("uncompared")])
    p = paragraph([LOSERS[0], OTHERS[0]], checks=[CheckNote(text=LOSERS[0], reason=why)])
    got = await again(p, Answers([GOOD]))
    assert got.paragraph is not None and OTHERS[0] in got.paragraph.text
    left = [c for c in got.paragraph.checks if report_swap.report_checks.UNCOMPARED in c.reason]
    assert [c.text for c in left] == [OTHERS[0]]
