"""막 쓴 주간호를 쪽에 맞춘다 (ADR 0147) — 찍어 재고, 넘치면 뒤의 소식부터 내려 다시 잰다."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection

from rra.application.ports.periodical_print import Printed, PrintFailed
from rra.domain.models.periodical import Issue
from rra.domain.rules import periodical_fit as fit

MAX_ROUNDS = 12
NOT_MEASURED = "쪽을 넘치는지 재지 못했습니다. 미리보기에서 확인해 주십시오."


async def fitted(
    issue: Issue, measure: Callable[[Issue], Awaitable[Printed]], first: Collection[str] = ()
) -> tuple[Issue, list[str]]:
    """넘침 없는 호와 알릴 말. `first` 는 먼저 싣는 갈래. 덜 것이 없으면
    넘친 채로 둔다 — 확정 전 점검이 칸을 알린다."""
    if issue.content is None or issue.kind != "weekly":
        return issue, []
    notices, before = [], issue.content
    try:
        for _ in range(MAX_ROUNDS):
            over = (await measure(issue)).overflows
            less = fit.lighter(issue.content, over, first) if over else None
            if less is None:
                break
            issue = issue.model_copy(update={"content": less})
    except PrintFailed:
        notices.append(NOT_MEASURED)
    now = issue.content
    if (now.highlights, now.lead) != (before.highlights, before.lead):
        notices.append("쪽에 넘친 글의 뒤 문장을 덜어 냈습니다.")
    picks = fit.printed_picks(issue, now)
    if down := len(issue.picks) - len(picks):
        notices.append(f"쪽에 싣지 못한 소식 {down}건은 후보로 내렸습니다. 다시 고를 수 있습니다.")
    return issue.model_copy(update={"picks": picks}), notices
