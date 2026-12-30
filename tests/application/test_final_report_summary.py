"""요약문을 쓰는 흐름 — 문장마다 본문 문단 하나, 의심은 AI 가 지우지 못한다 (ADR 0137)."""

from __future__ import annotations

import json
import re

import pytest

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


async def summarize(llm: Summarizer, report: FinalReport | None = None, **compare):
    cfg = CFG.model_copy(update={"compare": CFG.compare.model_copy(update=compare)})
    ask = ArgonFirst(None, llm)
    judge = CompareReport(ask, "견주기", cfg.compare)
    compose = ComposeReport(ask, "쓰기", cfg, judge, "요약")
    return await compose.summary(report or written(), Budget(100))


async def test_a_joined_sentence_is_asked_again_and_mended():
    llm = Summarizer(fixes=True)
    summary, _, why = await summarize(llm)
    [p] = summary.purpose
    assert not why and p.text == "비 온 뒤 막힘이 늘었다."
    assert [r.source for r in p.refs] == ["src1"]
    # 본문 그대로인 문장은 견주지 않는다 — 딴 문단을 가리켜 낱말이 겹치지 않는 문장만 묻는다
    [judged] = [prompt for system, prompt in llm.asked if system == "견주기"]
    assert judged.count("<s ") == 1 and "낡은 받침에서" in judged and 'look="new"' in judged
    assert summary.content  # 되풀이뿐이어도 칸을 비우지는 않는다


async def test_a_sentence_that_stays_joined_is_left_out_with_its_reason():
    summary, missing, _ = await summarize(Summarizer(fixes=False))
    assert not summary.content
    assert any(m.name == JOINED and "여러 문단" in m.reason for m in missing)


@pytest.mark.parametrize("clears", [True, False])
async def test_a_doubt_the_ai_calls_equal_is_shown_only_when_asked_to(clears):
    # 원문에 없는 범위의 말 — 규칙으로는 의심일 뿐이다
    llm = Summarizer(False, "비 온 뒤 모든 막힘이 늘었다.", ("p1",))
    summary, _, _ = await summarize(llm, clears_summary_doubts=clears)
    assert any("[견줄 문장]" in prompt for _, prompt in llm.asked)
    assert bool(summary.purpose[0].checks) is not clears


class Copier(Summarizer):
    """본문 문단마다 한 문장씩 그대로 옮긴다 — 뒤 문단부터."""

    async def complete(self, prompt, **kw) -> str:
        found = re.findall(r'<p id="(p\d+)"[^>]*>(.*?)</p>', prompt, re.DOTALL)
        rows = [{"text": text.strip(), "refs": [code]} for code, text in reversed(found)]
        return json.dumps({"paragraphs": rows}, ensure_ascii=False)


async def test_each_chapter_has_its_own_paragraph_in_order():
    summary, _, _ = await summarize(Copier(False))
    assert [p.text for p in summary.content] == ["낡은 받침에서 소음이 컸다."]
    assert [p.text for p in summary.result] == ["받침을 바꾸면 소음이 줄 수 있다."]
    report = written()
    report.chapters.append(Chapter(id="c4", title="결론", sections=[]))
    summary, _, _ = await summarize(Copier(False), report)
    assert [p.text for p in summary.content] == [
        "낡은 받침에서 소음이 컸다.",
        "받침을 바꾸면 소음이 줄 수 있다.",
    ]


async def test_our_own_words_are_not_quoted_but_a_whole_copied_sentence_is():
    report = written()
    [ours, copied] = (c.sections[0].blocks[0] for c in report.chapters[:2])
    ours.text = "막힘은 “비 온 뒤에 크게 늘었고 겨울에는 거의 나타나지 않는” 것으로 보인다."
    copied.text = "“낡은 받침을 그대로 둔 자리에서는 소음이 다른 자리보다 컸다”."
    summary, _, _ = await summarize(Copier(False), report)
    assert "“" not in summary.purpose[0].text and not summary.purpose[0].quote
    assert summary.content[0].text == copied.text and summary.content[0].quote
