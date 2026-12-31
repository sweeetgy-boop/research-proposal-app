"""예약 실행의 차례 (ADR 0147) — 순수 함수. 지금 시각은 받는다(시간대가 있는 것).

launchd 는 "그 달 마지막 주가 끝난 뒤 첫 수요일"을 알지 못한다. 월·수 05:30 과 컴퓨터가 켜질 때
부르기만 하고, 지금 할 차례가 있는지는 여기서 정한다. 시각은 서버의 시간대와 관계없이 한국 시간이다.

- 차례 = 기간이 끝난 뒤 처음 오는 정해진 요일·시각. 2027년 1월호(1월 4~31일)는 2월 3일 수요일이다.
- 종류마다 가장 최근에 지나간 차례 하나만 본다. 그보다 앞의 것은 놓쳤어도 하지 않는다.
- 한 번 해 본 차례는 실패했어도 다시 하지 않는다. `catch_up_days` 를 넘긴 것과 `starts_on` 앞의 것도
  하지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from rra.domain.models.notification import Letter
from rra.domain.models.periodical import (
    ISSUE_KINDS,
    IssueKind,
    LaneResult,
    Period,
    ScheduledTry,
    TryResult,
)
from rra.domain.models.periodical_settings import PeriodicalSettings, ScheduleSlot
from rra.domain.models.principal import Principal
from rra.domain.rules import periodical_period as periods
from rra.domain.rules.notify import LETTER_TEXT

KST = timezone(timedelta(hours=9))
EARLY = timedelta(seconds=30)  # launchd 가 시계를 맞추다 조금 일찍 불러도 그 차례로 본다
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
LIST_LINK = "/trends/periodicals"
# 관리자 알림함에만 적는 글. 메일은 정해진 넷 가운데 하나로 나간다
NO_WATCHERS_READ = " 초안 알림을 받을 직원을 읽지 못해 관리자에게만 알립니다."
BOOK_BROKEN = (
    "정기 보고서의 예약 기록을 읽거나 쓰지 못해 초안을 만들지 못했습니다. "
    "고칠 때까지 예약은 만들지 않습니다. 화면의 단추로는 만들 수 있습니다."
)

RESULT_LABELS: dict[TryResult, str] = {
    "running": "만들고 있습니다",
    "made": "초안을 만들었습니다",
    "existed": "이미 호가 있어 만들지 않았습니다",
    "taken": "담당자가 이어받아 멈췄습니다",
    "no_items": "쓸 수 있는 자료가 없어 만들지 않았습니다",
    "no_weeklies": "확정된 주간호가 없어 글을 쓰지 않았습니다",
    "cost_cap": "AI 비용 상한에 닿아 멈췄습니다",
    "failed": "끝내지 못했습니다",
}
# 메일의 글은 넷뿐이고 까닭이 없다. 여기 없는 결과는 알리지 않는다
_LETTERS: dict[TryResult, Letter] = {
    "made": "periodical_ready",
    "no_items": "periodical_nothing",
    "no_weeklies": "periodical_no_weeklies",
    "cost_cap": "periodical_unfinished",
    "failed": "periodical_unfinished",
}


@dataclass(frozen=True)
class Turn:
    period: Period
    at: datetime  # 한국 시간

    @property
    def issue(self) -> str:
        return periods.issue_id(self.period)


@dataclass(frozen=True)
class KindStatus:
    """화면에 보이는 한 종류의 예약 — 다음 시각과 지난 결과."""

    kind: IssueKind
    enabled: bool
    next_at: datetime | None
    last: ScheduledTry | None


def _slot(kind: IssueKind, cfg: PeriodicalSettings) -> ScheduleSlot:
    return cfg.schedule.weekly if kind == "weekly" else cfg.schedule.monthly


def switched_on(kind: IssueKind, cfg: PeriodicalSettings) -> bool:
    ready = cfg.enabled and (kind == "weekly" or cfg.monthly.enabled)
    return ready and _slot(kind, cfg).enabled


def turn_of(period: Period, cfg: PeriodicalSettings) -> Turn:
    slot = _slot(period.kind, cfg)
    first = period.end + timedelta(days=1)
    day = first + timedelta(days=(WEEKDAYS.index(slot.weekday) - first.weekday()) % 7)
    return Turn(period, datetime.combine(day, time.fromisoformat(slot.at), KST))


def _allowed(turn: Turn, cfg: PeriodicalSettings) -> bool:
    start = cfg.schedule.starts_on
    return start is None or turn.at.date() >= start


def due(cfg: PeriodicalSettings, now: datetime, tries: Iterable[ScheduledTry]) -> list[Turn]:
    """지금 할 차례 — 종류마다 많아야 하나, 주간이 먼저."""
    now = now.astimezone(KST)
    tried = {t.issue for t in tries}
    out = []
    for kind in ISSUE_KINDS:
        if not switched_on(kind, cfg):
            continue
        # 끝난 지 이레가 안 된 기간은 차례가 아직일 수 있다 — 그러면 그 앞의 것이 최근 차례다
        turns = (turn_of(p, cfg) for p in periods.recent(kind, now.date(), 2))
        last = next((t for t in turns if t.at - EARLY <= now), None)
        if (
            last is not None
            and last.issue not in tried
            and _allowed(last, cfg)
            and now - last.at <= timedelta(days=cfg.schedule.catch_up_days)
        ):
            out.append(last)
    return out


def upcoming(kind: IssueKind, cfg: PeriodicalSettings, now: datetime) -> datetime | None:
    """다음 실행 시각. 꺼져 있으면 None."""
    if not switched_on(kind, cfg):
        return None
    now = now.astimezone(KST)
    day = max(now.date(), cfg.schedule.starts_on or now.date())
    turn = turn_of(periods.recent(kind, day, 2)[1], cfg)
    while turn.at <= now or not _allowed(turn, cfg):
        turn = turn_of(periods.period_of(kind, turn.period.end + timedelta(days=1)), cfg)
    return turn.at


def last_try(kind: IssueKind, tries: Iterable[ScheduledTry]) -> ScheduledTry | None:
    """그 종류의 가장 새 기간의 것."""
    rows = {t.issue: t for t in tries if t.issue.startswith(f"{kind}-")}
    return rows[max(rows)] if rows else None


def nothing_found(lanes: Sequence[LaneResult]) -> TryResult:
    """소식이 하나도 없을 때 — 물은 자료원이 모두 실패했으면 '없음'이 아니라 실패다."""
    asked = {(r.lane, s) for r in lanes for s in r.asked}
    failed = {(r.lane, f.source) for r in lanes for f in r.failed}
    return "failed" if asked and asked <= failed else "no_items"


def letter(result: TryResult) -> Letter | None:
    return _LETTERS.get(result)


def inbox_title(result: TryResult, unwritten: str = "") -> str:
    """앱 안 알림함의 글 — 비용 상한이면 까닭과 글이 없는 묶음도 적는다. 메일은 `letter` 의 글로
    나간다."""
    if result == "cost_cap":
        said = "정기 보고서 초안이 AI 비용 상한에 닿아 멈췄습니다."
        return f"{said} {unwritten or '화면에서 이어 만들 수 있습니다.'}"
    return LETTER_TEXT[_LETTERS[result]]


def link(issue: str, exists: bool) -> str:
    return f"{LIST_LINK}/{issue}" if exists else LIST_LINK


NOTICES_OFF = "초안 알림은 관리자에게만 갑니다."


def may_watch(who: Principal, cfg: PeriodicalSettings) -> bool:
    """직원이 자기 초안 알림을 켜고 끌 수 있는가. 관리자 토큰과 공용 계정에는 받을 사람이 없다 —
    관리자에게는 켜지 않아도 간다."""
    return cfg.schedule.staff_notices and who.kind == "staff"
