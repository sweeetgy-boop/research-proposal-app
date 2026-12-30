"""정기 보고서 AI 글쓰기 시험의 공용 도우미 — 소식은 모두 지어낸 것이다."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import yaml

from rra.adapters.llm.cost_meter import LLMCostMeter, note
from rra.application.usecases.write_monthly import MonthlyPrompts, WriteMonthly
from rra.application.usecases.write_periodical import WritePeriodical, WriterVoices
from rra.domain.models.llm_price import PriceTable, TokenPrice
from rra.domain.models.periodical import NewsItem, SourceDate
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules.periodical_numbers import facts_in
from rra.domain.rules.periodical_period import period_of

CONFIG = Path(__file__).resolve().parents[1] / "config"
CFG = PeriodicalSettings.model_validate(
    yaml.safe_load((CONFIG / "periodicals.yaml").read_text(encoding="utf-8"))
)
WEEK = period_of("weekly", date(2027, 1, 5))
MONTH = period_of("monthly", date(2027, 1, 14))
CALL = 0.012  # 아래 단가로 셈한 답 한 번


def item(n: int, text: str, title: str = "", **update) -> NewsItem:
    base = {
        "id": f"n{n}", "lane": "news", "field": "track", "source": "fake",
        "title": title or f"지어낸 소식 {'가나다라마바'[n % 6]}", "outlet": "가상 매체",
        "published": SourceDate(raw="2027-01-05", value=date(2027, 1, 5), precision="day"),
        "summary": text, "facts": facts_in(text, conditions=CFG.conditions),
    }  # fmt: skip
    return NewsItem(**{**base, **update})


class ScriptedLLM:
    """정해 둔 답을 차례로 준다 — 예외를 넣으면 던진다. 부른 만큼 비용이 든다."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts: list[str] = []

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        self.prompts.append(prompt)
        got = self.answers.pop(0)
        usage = {"prompt_tokens": 1000, "completion_tokens": 400}
        note("gemini", {"model": "m", "max_tokens": 1000}, {"usage": usage})
        if isinstance(got, Exception):
            raise got
        return got if isinstance(got, str) else json.dumps(got, ensure_ascii=False)


def writer(llm, cfg: PeriodicalSettings = CFG) -> WritePeriodical:
    prices = PriceTable(models={"m": TokenPrice(input=4, output=20)})
    voices = WriterVoices(llm, llm, llm, *(["지시"] * 5))
    return WritePeriodical(voices, LLMCostMeter(prices), cfg)


def monthly_writer(llm, cfg: PeriodicalSettings = CFG) -> WriteMonthly:
    prices = PriceTable(models={"m": TokenPrice(input=4, output=20)})
    voices = WriterVoices(llm, llm, llm, *(["지시"] * 5))
    names = ("glance", "flow", "stages", "figures", "news", "ideas")
    asks = MonthlyPrompts(rules="지킬 것", **{n: f"묶음 {n}" for n in names})
    return WriteMonthly(voices, asks, LLMCostMeter(prices), cfg)
