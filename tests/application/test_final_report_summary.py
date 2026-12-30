"""요약문을 쓰는 흐름 — 문장마다 본문 문단 하나, 의심은 AI 가 지우지 못한다 (ADR 0137)."""

from __future__ import annotations

import json
import re

from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.compare_report import CompareReport
from rra.application.usecases.compose_report import Budget, ComposeReport
from rra.composition import load_settings
from rra.config_loader import feature_config
from rra.domain.models.final_report import Chapter, FinalReport, Paragraph, Ref, Section
from rra.domain.models.final_report_settings import FinalReportSettings

CFG = feature_config(load_settings(), "final_report", FinalReportSettings)
JOINED = "비 온 뒤 막힘이 늘고 낡은 받침에서 소음이 컸다."


def written() -> FinalReport:
    def chapter(n: int, text: str, source: str) -> Chapter:
        ref = Ref(source=source, block="b0002")
        block = Paragraph(id=f"p{n}", text=text, refs=[ref])
        return Chapter(id=f"c{n}", title="장", sections=[Section(id=f"s{n}", blocks=[block])])

    return FinalReport(
        chapters=[
            chapter(1, "비 온 뒤 막힘이 늘었다.", "src1"),
            chapter(2, "낡은 받침에서 소음이 컸다.", "src2"),
            chapter(3, "받침을 바꾸면 소음이 줄 수 있다.", "src2"),
        ]
    )


class Summarizer:
    """두 문단을 이은 문장을 낸다. fixes 면 다시 물었을 때 한 문단의 문장으로 고친다."""

    def __init__(self, fixes: bool, text: str = JOINED, refs: tuple[str, ...] = ("p1", "p2")):
        self.fixes, self.text, self.refs = fixes, text, refs
        self.asked: list[tuple[str, str]] = []

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        self.asked.append((system, prompt))
        if "[견줄 문장]" in prompt:  # 모두 같다고 한다
            ids = re.findall(r'<s id="(s\d+)"', prompt)
            return json.dumps({"answers": [{"s": i, "found": []} for i in ids]})
        one = {"text": self.text, "refs": list(self.refs)}
        if self.fixes and "[다시 쓸 문단" in prompt:
            one = {"text": "비 온 뒤 막힘이 늘었다.", "refs": ["p1"]}
        return json.dumps({"paragraphs": [one]}, ensure_ascii=False)


async def summarize(llm: Summarizer):
    ask = ArgonFirst(None, llm)
    compare = CompareReport(ask, "견주기", CFG.compare)
    compose = ComposeReport(ask, "쓰기", CFG, compare, "요약")
    return await compose.summary(written(), Budget(100))


async def test_a_joined_sentence_is_asked_again_and_mended():
    llm = Summarizer(fixes=True)
    summary, _, why = await summarize(llm)
    [p] = summary.content
    assert not why and p.text == "비 온 뒤 막힘이 늘었다."
    assert [r.source for r in p.refs] == ["src1"]
    assert {system for system, _ in llm.asked} == {"요약"}  # 본문 그대로인 문장은 견주지 않는다


async def test_a_sentence_that_stays_joined_is_left_out_with_its_reason():
    summary, missing, _ = await summarize(Summarizer(fixes=False))
    assert not summary.content
    assert any(m.name == JOINED and "여러 문단" in m.reason for m in missing)


async def test_no_answer_of_the_ai_clears_a_doubt_in_the_summary():
    # 원문에 없는 범위의 말 — 규칙으로는 의심일 뿐이다
    llm = Summarizer(False, "비 온 뒤 모든 막힘이 늘었다.", ("p1",))
    summary, _, _ = await summarize(llm)
    assert any("[견줄 문장]" in prompt for _, prompt in llm.asked)
    assert summary.content[0].checks
