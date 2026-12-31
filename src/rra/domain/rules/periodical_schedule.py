"""예약 실행의 차례 (ADR 0147) — 순수 함수. 지금 시각은 받는다(시간대가 있는 것).

launchd 는 "그 달 마지막 주가 끝난 뒤 첫 수요일"을 알지 못한다. 매일 01:00 과 컴퓨터가 켜질 때
부르기만 하고, 지금 할 차례가 있는지는 여기서 정한다. 시각은 서버의 시간대와 관계없이 한국 시간이다.

- 차례 = 기간이 끝난 뒤 처음 오는 정해진 요일·시각. 2027년 1월호(1월 1~31일)는 2월 3일 수요일이다.
- 시작은 `schedule.window` 안에서만 한다. 밖에서 불리면 차례가 남아 다음 날 창이 열릴 때 한다.
- 종류마다 가장 최근에 지나간 차례 하나만 본다. 그보다 앞의 것은 놓쳤어도 하지 않는다.
- 한 번 해 본 차례는 실패했어도 다시 하지 않는다. `catch_up_days` 를 넘긴 것과 `starts_on` 앞의 것도
  하지 않는다. 끝내 못 한 차례는 화면에 보인다(`missed`).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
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
from rra.domain.models.periodical_records import FailWhy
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
# 끝내지 못한 까닭 — 화면과 관리자 알림함에만. 코드·예외의 글·모델 이름은 내지 않는다
FAIL_LABELS: dict[FailWhy, str] = {
    "time": "정해 둔 시간을 넘겨 멈췄습니다.",
    "sources": "자료를 찾는 곳에 연결하지 못했습니다.",
    "ai": "AI 가 답하지 않았거나 쓸 수 있는 답을 주지 않았습니다.",
    "ai_limit": "AI 사용 한도에 닿았습니다.",
    "cut_off": "만드는 중에 컴퓨터나 프로그램이 꺼졌습니다.",
    "not_saved": "저장하지 못했습니다. 디스크를 확인해 주십시오.",
    "other": "앱에 문제가 있었습니다. 화면에서 이어 만들 수 있습니다.",
}
MISSED = "컴퓨터가 꺼져 있었거나 다른 작업이 길어 만들지 못했습니다."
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
    why: str = ""  # 끝내지 못한 까닭
    missed: str = ""  # 끝내 시작하지 못한 차례의 호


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


def _passed(kind: IssueKind, cfg: PeriodicalSettings, now: datetime) -> list[Turn]:
    """시각이 지난 차례 — 가장 최근 것부터 둘."""
    # 끝난 지 이레가 안 된 기간은 차례가 아직일 수 있다 — 하나 더 본다
    turns = (turn_of(p, cfg) for p in periods.recent(kind, now.date(), 3))
    return [t for t in turns if t.at - EARLY <= now and _allowed(t, cfg)][:2]


def _too_late(turn: Turn, cfg: PeriodicalSettings, now: datetime) -> bool:
    """날짜로 센다 — 이레째의 01:00 이 몇 초 늦게 불려도 엿새째로 치지 않게."""
    return (now.date() - turn.at.date()).days > cfg.schedule.catch_up_days


def open_now(cfg: PeriodicalSettings, now: datetime) -> bool:
    """지금 시작해도 되는 때인가."""
    window, now = cfg.schedule.window, now.astimezone(KST)
    opens, closes = time.fromisoformat(window.opens), time.fromisoformat(window.closes)
    return (now + EARLY).time() >= opens and now.time() < closes


def left(cfg: PeriodicalSettings, now: datetime, tries: Iterable[ScheduledTry]) -> list[Turn]:
    """아직 하지 않은 차례(시작할 수 있는 때가 아니어도) — 종류마다 많아야 하나, 주간이 먼저."""
    now = now.astimezone(KST)
    tried = {t.issue for t in tries}
    latest = [_passed(k, cfg, now)[:1] for k in ISSUE_KINDS if switched_on(k, cfg)]
    return [t for row in latest for t in row if t.issue not in tried and not _too_late(t, cfg, now)]


def due(cfg: PeriodicalSettings, now: datetime, tries: Iterable[ScheduledTry]) -> list[Turn]:
    """지금 시작할 차례."""
    return left(cfg, now, tries) if open_now(cfg, now) else []


def missed(kind: IssueKind, cfg: PeriodicalSettings, now: datetime, known: Collection[str]) -> str:
    """끝내 하지 못한 차례의 호 — 최근 두 차례 가운데 새것. `known` 은 해 본 차례와 있는 호다
    (사람이 만들었으면 못 만든 것이 아니다)."""
    if not switched_on(kind, cfg):
        return ""
    now = now.astimezone(KST)
    late = (t.issue for t in _passed(kind, cfg, now) if _too_late(t, cfg, now))
    return next((i for i in late if i not in known), "")


def upcoming(
    kind: IssueKind,
    cfg: PeriodicalSettings,
    now: datetime,
    tries: Iterable[ScheduledTry] = (),
) -> datetime | None:
    """다음 실행 시각. 미룬 차례가 있으면 다음에 창이 열리는 때다. 꺼져 있으면 None."""
    if not switched_on(kind, cfg):
        return None
    now, tries = now.astimezone(KST), list(tries)
    opens = datetime.combine(now.date(), time.fromisoformat(cfg.schedule.window.opens), KST)
    opens = opens if now < opens else opens + timedelta(days=1)
    waiting = {t.issue for t in left(cfg, now, tries) if t.period.kind == kind}
    if waiting & {t.issue for t in left(cfg, opens, tries)}:
        return opens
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


def inbox_title(result: TryResult, unwritten: str = "", why: str = "") -> str:
    """앱 안 알림함의 글 — 비용 상한이면 글이 없는 묶음도, 끝내지 못했으면 까닭도 적는다. 메일은
    `letter` 의 글로 나간다."""
    if result == "cost_cap":
        said = "정기 보고서 초안이 AI 비용 상한에 닿아 멈췄습니다."
        return f"{said} {unwritten or '화면에서 이어 만들 수 있습니다.'}"
    text = LETTER_TEXT[_LETTERS[result]]
    return f"{text} {fail_label(why)}" if result == "failed" and why else text


def fail_label(why: str) -> str:
    """더 새 버전이 적은 까닭이면 빈칸 — 결과는 그대로 보인다."""
    return FAIL_LABELS.get(why, "")


def link(issue: str, exists: bool) -> str:
    return f"{LIST_LINK}/{issue}" if exists else LIST_LINK


NOTICES_OFF = "초안 알림은 관리자에게만 갑니다."


def may_watch(who: Principal, cfg: PeriodicalSettings) -> bool:
    """직원이 자기 초안 알림을 켜고 끌 수 있는가. 관리자 토큰과 공용 계정에는 받을 사람이 없다 —
    관리자에게는 켜지 않아도 간다."""
    return cfg.schedule.staff_notices and who.kind == "staff"
