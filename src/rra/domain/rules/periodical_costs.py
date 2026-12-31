"""한 호에 든 AI 비용 (ADR 0153) — 글쓰기·연구·시사점·견주기·표지 그림을 모두 더한다. 순수 함수.

호의 파일에는 누계만, 돈 기록(`Payment`)에는 날짜가 있다. 누계가 기록보다 크면 그 차이는 언제 쓴
돈인지 알 수 없다 — 대개 기록을 시작하기 전의 것이다. 기록이 더 크면(누계를 저장하기 전에 꺼졌다)
기록을 믿는다.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from rra.domain.models.periodical import Issue
from rra.domain.models.periodical_records import Payment
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules.periodical_flow import cost as pictures
from rra.domain.rules.periodical_period import KST

CENT = 0.005  # 화면에 보이지 않는 차이
KIND_LABELS = {
    "find": "자료 찾기와 요약",
    "plan": "핵심과 심층 주제",
    "write": "글과 도해",
    "topics": "표지 주제",
    "paint": "표지 그림",
    "compare": "원문과 견주기",
    "studies": "연구 후보",
    "study_text": "연구 글",
    "implied": "시사점 후보",
    "entry": "직접 넣은 자료",
}
CAP = (
    "이 호에 든 AI 비용이 상한({most:g}달러)에 닿아 AI 작업을 더 하지 않습니다. "
    "직접 고치고 기본 표지로 확정할 수 있습니다."
)
HIGH = (
    "이 호에 든 AI 비용이 {line:g}달러를 넘었습니다. 지금까지 {spent:.2f}달러입니다. "
    "{most:g}달러에 닿으면 AI 작업을 멈춥니다."
)
UNPRICED = "값을 모르는 AI 호출 {n}건은 이 금액에 들어 있지 않습니다."
BEFORE_NOTE = (
    "‘기록 전 비용’은 날짜를 적기 시작하기 전에 쓴 돈입니다. 언제 썼는지 알 수 없어 "
    "이번 달 합계에 넣지 않았습니다."
)


@dataclass(frozen=True)
class IssueCost:
    issue: str
    usd: float
    before: float  # 돈 기록에 없는 것
    unpriced: int
    by_kind: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class CostBoard:
    month: date  # 그 달 1일
    month_usd: float
    month_unpriced: int
    before: float
    rows: tuple[IssueCost, ...]


def of_issue(issue_id: str, issue: Issue | None, payments: Iterable[Payment]) -> IssueCost:
    """`issue` 가 None 이면 없어졌거나 읽지 못한 호 — 기록만으로 센다."""
    mine = [p for p in payments if p.issue == issue_id]
    kinds: dict[str, float] = {}
    for p in mine:
        kinds[p.kind] = kinds.get(p.kind, 0) + p.usd
    written, unpriced = sum(kinds.values()), sum(p.unpriced for p in mine)
    tally = 0.0
    if issue is not None:
        drawn, unknown = pictures(issue)
        tally = issue.text_cost_usd + drawn
        unpriced = max(unpriced, issue.unpriced_calls + unknown)
    before = tally - written if tally - written >= CENT else 0.0
    return IssueCost(
        issue=issue_id,
        usd=round(max(tally, written), 6),
        before=round(before, 6),
        unpriced=unpriced,
        by_kind=tuple(sorted(((k, round(v, 6)) for k, v in kinds.items()), key=lambda x: -x[1])),
    )


def left(cost: IssueCost, cfg: PeriodicalSettings) -> float:
    return max(0.0, round(cfg.schedule.max_cost_usd - cost.usd, 6))


def notice(cost: IssueCost, cfg: PeriodicalSettings) -> str:
    """만드는 화면의 한 줄 — 알릴 것이 없으면 "". 막는 것은 상한이다."""
    most, line = cfg.schedule.max_cost_usd, cfg.schedule.notice_cost_usd
    if cost.usd >= most:
        said = CAP.format(most=most)
    elif cost.usd > line:
        said = HIGH.format(line=line, spent=cost.usd, most=most)
    else:
        return ""
    return f"{said} {UNPRICED.format(n=cost.unpriced)}" if cost.unpriced else said


def board(
    issues: Sequence[tuple[str, Issue | None]], payments: Sequence[Payment], today: date
) -> CostBoard:
    """호마다의 비용과 이번 달(한국 시간) 합계. 만들다 없앤 빈 호의 비용도 남는다."""
    now = [p for p in payments if month_of(p.at) == (today.year, today.month)]
    known = {i for i, _ in issues}
    gone = dict.fromkeys(p.issue for p in payments if p.issue not in known)
    rows = [of_issue(i, issue, payments) for i, issue in (*issues, *((i, None) for i in gone))]
    return CostBoard(
        month=today.replace(day=1),
        month_usd=round(sum(p.usd for p in now), 6),
        month_unpriced=sum(p.unpriced for p in now),
        before=round(sum(r.before for r in rows), 6),
        rows=tuple(r for r in rows if r.usd or r.unpriced),
    )


def month_of(at: str) -> tuple[int, int] | None:
    try:
        day = datetime.fromisoformat(at).astimezone(KST)
    except ValueError:
        return None
    return day.year, day.month
