"""막 쓴 호를 쪽에 맞춘다 (ADR 0147) — 찍어 재고, 넘치면 뒤의 소식부터 내려 다시 잰다."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection, Sequence

from rra.application.ports.periodical_print import Printed, PrintFailed
from rra.domain.models.periodical import Issue, Overflow
from rra.domain.models.periodical_content import MonthlyContent
from rra.domain.rules import periodical_fit as fit
from rra.domain.rules import periodical_month_fit as month_fit

MAX_ROUNDS = 12
MONTH_ROUNDS = 40  # 여덟 쪽 — 한 번에 넘친 쪽마다 하나씩 던다
NOT_MEASURED = "쪽을 넘치는지 재지 못했습니다. 미리보기에서 확인해 주십시오."


async def fitted(
    issue: Issue, measure: Callable[[Issue], Awaitable[Printed]], first: Collection[str] = ()
) -> tuple[Issue, list[str]]:
    """넘침 없는 호와 알릴 말. `first` 는 먼저 싣는 갈래. 덜 것이 없으면
    넘친 채로 둔다 — 확정 전 점검이 칸을 알린다."""
    if issue.content is None:
        return issue, []
    if isinstance(issue.content, MonthlyContent):
        return await _month(issue, measure)
    notices, before = [], issue.content
    over: Sequence[Overflow] = ()
    at_first: set[str] = set()
    try:
        for _ in range(MAX_ROUNDS):
            over = (await measure(issue)).overflows
            at_first = at_first or {o.slot for o in over}
            less = fit.lighter(issue.content, over, first) if over else None
            if less is None:
                break
            issue = issue.model_copy(update={"content": less})
    except PrintFailed:
        notices.append(NOT_MEASURED)
    now = issue.content
    if {o.slot for o in over if o.slot.startswith("highlights.")} & at_first:
        # 문장을 덜어도 그대로 넘친 칸은 글이 길어서가 아니다 — 덜어 낸 문장을 돌려놓는다
        now = now.model_copy(update={"highlights": before.highlights})
        issue = issue.model_copy(update={"content": now})
    if (now.highlights, now.lead) != (before.highlights, before.lead):
        notices.append("쪽에 넘친 글의 뒤 문장을 덜어 냈습니다.")
    picks = fit.printed_picks(issue, now)
    if down := len(issue.picks) - len(picks):
        notices.append(f"쪽에 싣지 못한 소식 {down}건은 후보로 내렸습니다. 다시 고를 수 있습니다.")
    return issue.model_copy(update={"picks": picks}), notices


async def _month(
    issue: Issue, measure: Callable[[Issue], Awaitable[Printed]]
) -> tuple[Issue, list[str]]:
    """월간 — 고른 소식은 그대로 두고 칸에서만 내린다. 어느 칸에서 내렸는지 알린다."""
    before, notices = issue.content, []
    first: Sequence[Overflow] | None = None
    over: Sequence[Overflow] = ()
    try:
        for _ in range(MONTH_ROUNDS):
            over = (await measure(issue)).overflows
            first = over if first is None else first
            less = month_fit.lighter(issue.content, over) if over else None
            if less is None:
                break
            issue = issue.model_copy(update={"content": less})
    except PrintFailed:
        notices.append(NOT_MEASURED)
    whole = month_fit.restored(before, issue.content, first or (), over)
    issue = issue.model_copy(update={"content": whole})
    if down := month_fit.lowered(before, issue.content):
        notices.append(f"쪽에 넘쳐 내린 글이 있습니다: {', '.join(down)}. 다시 넣을 수 있습니다.")
    return issue, notices
