"""정기 백업이 빠졌는지 판정하는 규칙 (ADR 0129). 순수 함수 — 시계·파일은 밖에서 준다.

시각은 모두 **서버의 벽시계**(시간대 없는 datetime)다. 사본 이름의 시각도, launchd 의 정기 시각도
벽시계라서 날짜끼리 견주면 서머타임으로 하루가 23·25시간이 되어도 날 수가 어긋나지 않는다.

- 하루의 몫: 그날 정기 시각(5분 앞까지 봐준다)부터 다음 날 정기 시각 앞까지 만든 온전한 사본.
- 빠진 날: 정기 시각 + 여유가 지났는데 그 몫의 사본이 없는 날. `seen`(지난번에 살펴본 때의 마지막
  온전한 사본) 뒤로만 본다 — 그보다 앞선 옛 구멍은 다시 알리지 않는다. 처음이면 마지막 온전한
  사본부터 본다.
- 지금 백업할지: 가장 최근에 지나간 정기 시각 뒤로 온전한 사본이 하나도 없을 때.
- 시계가 앞으로 갔던 때의 사본(지금보다 2시간 넘게 뒤의 시각)은 날을 세는 데 쓰지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator

EARLY = timedelta(minutes=5)  # 정기 시각보다 이만큼 앞선 사본까지는 그날 것으로 본다
FUTURE = timedelta(hours=2)  # 이보다 더 앞날의 시각이 적힌 사본은 믿지 않는다
ONE_DAY = timedelta(days=1)
SPACE_FACTOR = 1.2


def clock(value: str) -> time:
    """ "03:30" → time. 꼴이 다르면 ValueError."""
    return datetime.strptime(value.strip(), "%H:%M").time()


class BackupSettings(BaseModel):
    """config/backup.yaml — 자동 백업의 스위치, 정기 백업의 약속(저장소의 launchd 설정과 같은 값)과
    따라잡기. enabled 는 launchd 등록을 바꾸지 않는다(ADR 0154)."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False  # 파일이 없으면 꺼짐
    folder: str = Field(default="backups", min_length=1)  # 데이터 폴더 기준
    run_at: str = "03:30"
    keep: int = Field(default=7, ge=1, le=60)
    grace_minutes: int = Field(default=45, ge=5, le=720)
    check_minutes: int = Field(default=30, ge=1, le=720)
    retry_minutes: int = Field(default=60, ge=1, le=1440)
    timeout_minutes: int = Field(default=20, ge=1, le=240)
    damaged_retry_minutes: int = Field(default=1440, ge=1, le=10080)
    busy_minutes: int = Field(default=60, ge=1, le=1440)
    min_free_mb: int = Field(default=2048, ge=0)

    @field_validator("run_at")
    @classmethod
    def _clock(cls, value: str) -> str:
        clock(value)
        return value.strip()


@dataclass(frozen=True)
class BackupCopy:
    """정기 백업 폴더의 사본 하나 — whole 은 DB 와 제안서 폴더 묶음이 모두 온전하다는 뜻."""

    name: str
    at: datetime
    whole: bool


@dataclass(frozen=True)
class Verdict:
    last: datetime | None  # 마지막 온전한 사본의 시각
    missed: tuple[date, ...]
    due: bool  # 지금 백업해야 한다


class WatchState(BaseModel):
    """살펴본 자리와 아직 끝나지 않은 일 — 앱을 다시 띄워도 같은 구멍을 두 번 알리지 않게."""

    model_config = ConfigDict(extra="ignore")

    seen: datetime | None = None  # 여기까지는 살펴봤다(그때의 마지막 온전한 사본)
    missed: list[date] = Field(default_factory=list)  # 채웠다고 아직 알리지 않은 빠진 날
    none_left: bool = False  # 온전한 사본이 하나도 없었다(아직 알리지 않았다)
    told: list[date] = Field(default_factory=list)  # 백업하지 못했다고 이미 알린 날
    told_none: bool = False
    told_why: list[str] = Field(default_factory=list)  # 이미 알린 까닭 — 까닭마다 한 번
    tried_at: datetime | None = None  # 마지막으로 실패한 시각
    tried_why: str = ""  # 그때의 까닭 — 다시 해 보는 간격이 다르다
    busy_since: datetime | None = None  # 다른 백업 때문에 기다리기 시작한 시각

    @field_validator("seen", "tried_at", "busy_since")
    @classmethod
    def _wall_clock(cls, value: datetime | None) -> datetime | None:
        """시간대가 붙은 값은 앱이 적은 것이 아니다 — 벽시계와 견줄 수 없으므로 버린다."""
        return None if value is None or value.tzinfo is not None else value

    @property
    def open(self) -> bool:
        return bool(self.missed) or self.none_left or bool(self.told_why)


def judge(
    copies: Iterable[BackupCopy], now: datetime, cfg: BackupSettings, *, seen: datetime | None
) -> Verdict:
    """빠진 날과 지금 백업할지. now 는 시간대 없는 로컬 시각."""
    whole = sorted(c.at for c in copies if c.whole and c.at <= now + FUTURE)
    last = whole[-1] if whole else None
    if last is None:
        return Verdict(None, (), True)
    run_at = clock(cfg.run_at)

    def slot(day: date) -> datetime:
        return datetime.combine(day, run_at)

    due_day = now.date()
    while slot(due_day) + timedelta(minutes=cfg.grace_minutes) > now:  # 아직 때가 아니다
        due_day -= ONE_DAY
    start = last if seen is None or seen > now + FUTURE else min(seen, last)
    if len(whole) >= cfg.keep:  # 보관 수가 차면 더 앞의 사본은 지워진 것 — 빠졌는지 알 수 없다
        start = max(start, whole[0])
    missed = []
    day = start.date()
    while day <= due_day:
        begin = slot(day) - EARLY
        if begin > start and not any(begin <= at < begin + ONE_DAY for at in whole):
            missed.append(day)
        day += ONE_DAY
    return Verdict(last, tuple(missed), last < slot(due_day) - EARLY)


def retry_every(why: str, cfg: BackupSettings) -> int:
    """다시 해 보는 간격(분). 사본이 온전하지 않으면 원본 자료가 손상된 것이라 자주 해도 같다."""
    if why == "busy":
        return cfg.check_minutes
    return cfg.damaged_retry_minutes if why == "damaged" else cfg.retry_minutes


def may_try(state: WatchState, now: datetime, cfg: BackupSettings) -> bool:
    """실패한 뒤 다시 해 볼 때가 됐는가 (시계가 되돌아가 앞날로 적혀 있으면 바로)."""
    if state.tried_at is None or state.tried_at > now:
        return True
    return now - state.tried_at >= timedelta(minutes=retry_every(state.tried_why, cfg))


def waiting_since(state: WatchState, now: datetime) -> datetime:
    """다른 백업을 기다리기 시작한 시각 — 처음이거나 앞날로 적혀 있으면 지금."""
    return now if state.busy_since is None or state.busy_since > now else state.busy_since


def stuck(since: datetime, now: datetime, cfg: BackupSettings) -> bool:
    """다른 백업이 끝나지 않는 것으로 볼 만큼 기다렸는가."""
    return now - since >= timedelta(minutes=cfg.busy_minutes)


def why_no_copy(before: Iterable[BackupCopy], after: Iterable[BackupCopy]) -> str:
    """백업은 끝났다는데 쓸 만한 새 사본이 없다 — 온전하지 않은 사본이 새로 생겼으면 damaged."""
    had = {c.name for c in before}
    return "damaged" if any(c.name not in had and not c.whole for c in after) else "failed"


def is_news(state: WatchState, why: str) -> bool:
    """못 했다고 알릴 새 소식이 있는가 — 새로 빠진 날, 사본이 하나도 없음, 새 까닭."""
    return bool(
        set(state.missed) - set(state.told)
        or (state.none_left and not state.told_none)
        or why not in state.told_why
    )


def enough_space(free: int, size: int, cfg: BackupSettings) -> bool:
    """남은 자리가 새 사본 하나(어림 + 2할)와 늘 비워 둘 자리를 감당하는가."""
    return free >= size * SPACE_FACTOR + (cfg.min_free_mb << 20)


def to_remove(family: Sequence[tuple[str, bool]], keep: int, *, current: str) -> list[str]:
    """보관 수를 넘은 만큼 지울 사본 이름 — [(이름, 온전함)]. **잘못된 사본부터**, 그다음 오래된
    것부터. 방금 만든 사본(current)은 지우지 않는다. **current 가 온전하지 않으면 온전한 옛 사본은
    하나도 지우지 않는다** — 잘못된 사본끼리만 자리를 바꾸므로 보관 수보다 하나까지만 늘어난다."""
    extra = len(family) - keep
    if keep <= 0 or extra <= 0:
        return []
    spare_whole = (current, False) in family
    order = sorted(
        (whole, name) for name, whole in family if name != current and not (whole and spare_whole)
    )
    return sorted(name for _, name in order[:extra])


# ── 관리자 알림 문구 ───────────────────────────────────────
MAX_RANGES = 5
WHY = {
    "disk": "저장 공간이 모자랍니다",
    "timeout": "정한 시간 안에 끝나지 않았습니다",
    "failed": "백업 중에 오류가 났습니다",
    "damaged": "사본이 온전하지 않습니다 — 자료 점검이 필요합니다",
    "busy": "다른 백업이 끝나지 않고 있습니다",
}


def days_text(days: Iterable[date]) -> str:
    """ "12월 25일", "12월 25일~27일(3일)", "12월 30일~1월 2일(4일), 1월 5일"."""
    ranges: list[list[date]] = []
    for day in sorted(set(days)):
        if ranges and day - ranges[-1][1] == ONE_DAY:
            ranges[-1][1] = day
        else:
            ranges.append([day, day])
    out = []
    for first, last in ranges[:MAX_RANGES]:
        text = f"{first.month}월 {first.day}일"
        if last != first:
            month = f"{last.month}월 " if last.month != first.month else ""
            text += f"~{month}{last.day}일({(last - first).days + 1}일)"
        out.append(text)
    rest = sum((last - first).days + 1 for first, last in ranges[MAX_RANGES:])
    return ", ".join(out) + (f" 외 {rest}일" if rest else "")


def _what(state: WatchState) -> str:
    if state.missed:
        return f"정기 백업이 빠졌습니다: {days_text(state.missed)}."
    if state.none_left:
        return "정기 백업 사본이 하나도 없었습니다."
    return "정기 백업이 있는지 확인하지 못했습니다."


def done_text(state: WatchState, last: datetime) -> str:
    when = f"{last.month}월 {last.day}일 {last:%H:%M}"
    if not state.missed and not state.none_left:  # 못 보던 폴더를 다시 읽었다 — 빠진 날은 없었다
        return f"정기 백업을 다시 확인했습니다. 마지막 백업은 {when}입니다."
    return f"{_what(state)} {when}에 백업을 마쳤습니다."


def every_text(minutes: int) -> str:
    """ "60분마다", "하루에 한 번", "2일에 한 번"."""
    if minutes % 1440:
        return f"{minutes}분마다"
    return "하루에 한 번" if minutes == 1440 else f"{minutes // 1440}일에 한 번"


def failed_text(state: WatchState, why: str, cfg: BackupSettings) -> str:
    return (
        f"{_what(state)} 지금 백업하지 못했습니다 — {WHY.get(why, WHY['failed'])}. "
        f"{every_text(retry_every(why, cfg))} 다시 하고, 되면 알립니다."
    )
