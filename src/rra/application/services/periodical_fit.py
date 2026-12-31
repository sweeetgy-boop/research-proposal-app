"""막 쓴 호를 쪽에 맞춘다 (ADR 0147) — 찍어 재고, 넘치면 뒤의 소식부터 내려 다시 잰다."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence

from rra.application.ports.periodical_print import Printed, PrintFailed
from rra.domain.models.periodical import Issue, Overflow
from rra.domain.models.periodical_content import MonthlyContent
from rra.domain.rules import periodical_fit as fit
from rra.domain.rules import periodical_month_fit as month_fit
from rra.domain.rules.periodical_lowered import pieces

MAX_ROUNDS = 12
MONTH_ROUNDS = 40  # 여덟 쪽 — 한 번에 넘친 쪽마다 하나씩 던다
MORE_ROUNDS = 14  # 남은 자리에 다시 넣어 재는 번수 — 한 번에 쪽마다 하나씩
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
    if issue.content is None:
        return issue, []
    if isinstance(issue.content, MonthlyContent):
        return await _month(issue, measure)
    notices, before = [], issue.content
    over: Sequence[Overflow] = ()
    long = 0
    at_first: set[str] = set()
    try:
        for _ in range(MONTH_ROUNDS if before.field_pages else MAX_ROUNDS):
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
    if any(getattr(now, x) != getattr(before, x) for x in ("highlights", "lead", "field_pages")):
        notices.append("넘친 글의 뒤 문장을 덜어 냈습니다.")
    if long:
        notices.append(f"핵심 기사 본문이 {long}줄입니다. 정한 {lead_lines}줄보다 깁니다.")
    picks = fit.printed_picks(issue, now)
    if down := len(issue.picks) - len(picks):
        notices.append(f"쪽에 싣지 못한 소식 {down}건은 후보로 내렸습니다. 다시 고를 수 있습니다.")
    return issue.model_copy(update={"picks": picks}), notices


async def _month(
    issue: Issue, measure: Callable[[Issue], Awaitable[Printed]]
) -> tuple[Issue, list[str]]:
    """월간 — 고른 소식은 그대로 두고 칸에서만 내린다. 어느 칸에서 내렸는지 알린다."""
    before, notices = issue.content, []
    over: Sequence[Overflow] = ()
    held = {i.id for i in issue.items if i.weight == 2}  # 주간호의 핵심 기사
    try:
        for _ in range(MONTH_ROUNDS):
            over = (await measure(issue)).overflows
            less = month_fit.lighter(issue.content, over, held) if over else None
            if less is None:
                break
            issue = issue.model_copy(update={"content": less})
        whole = month_fit.restored(before, issue.content, over)
        issue = await _refilled(before, issue.model_copy(update={"content": whole}), measure, over)
    except PrintFailed:
        notices.append(NOT_MEASURED)
    if down := month_fit.lowered(before, issue.content):
        notices.append(
            f"쪽에 넘쳐 내린 글이 있습니다: {', '.join(down)}. [고치기]에서 다시 넣을 수 있습니다."
        )
    return issue.model_copy(update={"lowered": pieces(before, issue.content)}), notices


async def _refilled(
    before: MonthlyContent,
    issue: Issue,
    measure: Callable[[Issue], Awaitable[Printed]],
    left: Sequence[Overflow],
) -> Issue:
    """덜고 나서 자리가 남은 쪽에 내린 글을 하나씩 다시 넣는다 — 한 걸음이 필요한 것보다 크거나,
    뒤에 덜린 글 때문에 앞에서 내린 것이 다시 들어갈 수 있다. 재다가 실패하면 넣기 전의 것."""
    tried: set[str] = set()
    known = {o.slot for o in left}  # 덜어도 넘친 곳 — 넣어서 넘친 것이 아니다
    for _ in range(MORE_ROUNDS):
        now = issue.content
        step: dict[int, month_fit.Offer] = {}
        for offer in month_fit.offers(before, now):
            if offer.key not in tried:
                step.setdefault(offer.page, offer)
        if not step:
            break
        tried |= {o.key for o in step.values()}
        try:
            over = (await measure(issue.model_copy(update={"content": _put(now, step)}))).overflows
        except PrintFailed:
            break
        bad = month_fit.refused(list(step.values()), now, [o for o in over if o.slot not in known])
        good = {page: o for page, o in step.items() if o not in bad}
        issue = issue.model_copy(update={"content": _put(now, good)})
    return issue


def _put(content: MonthlyContent, step: Mapping[int, month_fit.Offer]) -> MonthlyContent:
    for offer in step.values():
        content = offer.put(content)
    return content
