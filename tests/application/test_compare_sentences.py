"""고친 문장을 견주는 포트 (ADR 0145) — 진짜 구현과 가짜가 같은 약속을 지킨다."""

from __future__ import annotations

import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from rra.application.ports.sentence_compare import SentenceComparePort
from rra.application.usecases.compare_sentences import CompareSentences
from rra.domain.models.final_report_settings import CompareSettings
from rra.domain.rules import edit_compare
from rra.domain.rules.report_compare import Item
from tests.application.test_rewrite_passage import Compare

ITEMS = [Item(f"창구 {n}을 연다.", (("p1:text", "창구를 주말에만 연다."),)) for n in "가나다"]


class Ai:
    """받은 문장마다 답하는 가짜 AI — skip 번째 부름은 실패한다."""

    def __init__(self, *, skip=(), odd=False):
        self.prompts, self.skip, self.odd = [], skip, odd
        self.now = self.most = 0

    async def ask(self, prompt, *, system, check, max_tokens=None):
        assert system == "지시문"
        self.prompts.append(prompt)
        turn = len(self.prompts) - 1
        self.now += 1
        self.most = max(self.most, self.now)
        await asyncio.sleep(0)
        self.now -= 1
        if turn in self.skip:
            raise RuntimeError("비밀 글")
        ids = re.findall(r'<s id="(s\d+)"', prompt)
        row = {"kind": "part", "mine": "창구", "quote": "주말에만"}
        rows = [{"s": s, "found": [row] if s == "s1" else []} for s in ids]
        value, _ = check("말" if self.odd else json.dumps({"answers": rows}, ensure_ascii=False))
        return SimpleNamespace(value=value)


def made(ai, *, sentences=20, calls=4):
    cfg = CompareSettings(batch_chars=9000, batch_sentences=sentences, max_calls_per_chapter=calls)
    return CompareSentences(
        ai, "지시문", cfg, kinds=edit_compare.KINDS, look_for=edit_compare.LOOK_FOR
    )


@pytest.mark.parametrize("port", [made(Ai()), Compare()], ids=["real", "fake"])
async def test_contract(port):
    assert isinstance(port, SentenceComparePort)
    found = await port.compare(ITEMS)
    assert set(found) <= set(range(len(ITEMS)))
    assert found[1] == [] and list(await port.compare([])) == []


@pytest.mark.parametrize(
    "port", [made(Ai(skip=(0,))), made(Ai(odd=True)), Compare(None)], ids=["error", "odd", "fake"]
)
async def test_contract_no_answer_is_empty_not_an_error(port, caplog):
    assert dict(await port.compare(ITEMS)) == {}
    assert "비밀" not in caplog.text and "창구" not in caplog.text


async def test_difference_has_both_places():
    (d,) = (await made(Ai()).compare(ITEMS))[0]
    assert (d.code, d.mine, d.theirs) == ("ai_part", "창구", "주말에만")


async def test_batches_go_together_and_stop_at_the_limit():
    ai = Ai()
    found = await made(ai, sentences=1, calls=2).compare(ITEMS)
    assert len(ai.prompts) == 2 and ai.most == 2 and set(found) == {0, 1}


async def test_one_failed_batch_leaves_the_others():
    found = await made(Ai(skip=(0,)), sentences=1).compare(ITEMS)
    assert set(found) == {1, 2}
