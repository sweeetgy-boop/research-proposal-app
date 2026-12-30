"""막 쓴 주간호를 쪽에 맞춘다 (ADR 0147) — 찍어 재고, 넘치면 뒤의 소식부터 내려 다시 잰다."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection, Sequence

from rra.application.ports.periodical_print import Printed, PrintFailed
from rra.domain.models.periodical import Issue, Overflow
from rra.domain.rules import periodical_fit as fit

MAX_ROUNDS = 12
NOT_MEASURED = "쪽을 넘치는지 재지 못했습니다. 미리보기에서 확인해 주십시오."


async def fitted(
    issue: Issue,
    measure: Callable[[Issue], Awaitable[Printed]],
    first: Collection[str] = (),
    lead_lines: int = 0,
) -> tuple[Issue, list[str]]:
    """넘침 없는 호와 알릴 말. `first` 는 먼저 싣는 갈래. 덜 것이 없으면
    넘친 채로 둔다 — 확정 전 점검이 칸을 알린다. `lead_lines` 는 핵심 기사 본문이 찍힌 줄 수의
    상한(0 이면 없음) — 쪽을 넘치지 않아도 뒤 문장부터 덜되 확정을 막지는 않는다."""
    if issue.content is None or issue.kind != "weekly":
        return issue, []
    notices, before = [], issue.content
    over: Sequence[Overflow] = ()
    long = 0
    at_first: set[str] = set()
    try:
        for _ in range(MAX_ROUNDS):
            printed = await measure(issue)
            over = printed.overflows
            at_first = at_first or {o.slot for o in over}
            long = printed.lead_lines if 0 < lead_lines < printed.lead_lines else 0
            if long and len(issue.content.lead.body) > fit.LEAD_LEAST:
                over = [*over, Overflow(slot="lead.body")]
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
        notices.append("넘친 글의 뒤 문장을 덜어 냈습니다.")
    if long:
        notices.append(f"핵심 기사 본문이 {long}줄입니다. 정한 {lead_lines}줄보다 깁니다.")
    picks = fit.printed_picks(issue, now)
    if down := len(issue.picks) - len(picks):
        notices.append(f"쪽에 싣지 못한 소식 {down}건은 후보로 내렸습니다. 다시 고를 수 있습니다.")
    return issue.model_copy(update={"picks": picks}), notices
