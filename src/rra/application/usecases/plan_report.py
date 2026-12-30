"""새 보고서의 목차 제안 (ADR 0137) — AI 에게 묻고, 답이 쓸 만하지 않으면 자료의 차례로 짠다."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from rra.application.usecases.argon_first import ArgonFirst
from rra.domain.models.final_report_settings import OutlineSettings
from rra.domain.models.final_report_work import ReportPlan, SourceUnit
from rra.domain.models.source_doc import SourceDoc
from rra.domain.rules import report_titles, trust
from rra.domain.rules import source_outline as rules
from rra.domain.rules.llm_output import parse_object

NOTE = "AI 의 답을 받지 못해 자료의 장·절 차례대로 목차를 만들었습니다."
CUT_NOTE = (
    "자료가 길어 뒤쪽의 일부는 AI 에게 보이지 못했습니다. 쓰이지 않은 자료를 확인해 주십시오."
)


class PlanReport:
    def __init__(self, ask: ArgonFirst, system: str, cfg: OutlineSettings):
        self._ask, self._system, self._cfg = ask, system, cfg

    async def __call__(
        self,
        units: Sequence[SourceUnit],
        docs: Mapping[str, SourceDoc],
        names: Mapping[str, str],
        title: str = "",
    ) -> ReportPlan:
        cfg = self._cfg
        listing, codes, cut = rules.catalog(units, docs, names, cfg.prompt_chars)
        if not codes:
            return rules.rule_plan(units, docs, cfg)
        head = f"[과제명] {trust.escape_untrusted(title[:300])}\n\n" if title else ""
        prompt = (
            f"{head}[서론의 절] {' / '.join(cfg.intro_sections)}\n"
            f"[장은 {cfg.max_chapters}개까지]\n\n[자료 목록]\n{trust.escape_untrusted(listing)}"
        )

        def check(raw: str) -> tuple[Any, str | None]:
            plan = rules.read_answer(parse_object(raw), codes)
            return (plan, None) if plan is not None else (None, "invalid")

        answer = await self._ask.ask(prompt, system=self._system, check=check)
        if answer.value is None:
            return rules.rule_plan(units, docs, cfg).model_copy(update={"note": NOTE})
        plan = report_titles.grounded(answer.value, units, docs, cfg)
        plan = rules.arrange(plan, units, docs, cfg)
        return plan.model_copy(update={"by": "ai", "note": CUT_NOTE if cut else ""})
