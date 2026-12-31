"""주간 사진 점검 규칙 (ADR 0144) — 사진 하나의 판정, 점검할 때인지, 관리자 알림 문구. 순수 함수.

사진마다 옆 기록(`<id>.json`)에 처음 저장한 크기와 내용 지문이 있다. 원본(`data/photos`)과 백업
창고(`data/backups/photos`)의 파일을 그것과 견줘 어느 쪽이 상했는지 가린다. **고치지 않는다.**
시각은 모두 서버의 벽시계(시간대 없는 datetime)이고 밖에서 준다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import PurePosixPath
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from rra.domain.models.photo import is_photo_id
from rra.domain.models.run import is_valid_run_id
from rra.domain.rules.backup_archive import PhotoRecord, inside_store
from rra.domain.rules.backup_schedule import FUTURE, clock
from rra.domain.rules.notify import in_quiet

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEK = timedelta(days=7)
UNREADABLE = PhotoRecord(-1, "")  # 있는데 읽지 못한 사진 — 어떤 기록과도 맞지 않는다


class PhotoAuditSettings(BaseModel):
    """config/photo_audit.yaml. 파일이 없으면 꺼짐."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    weekday: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"] = "sun"
    run_from: str = "04:30"
    run_until: str = "07:00"
    quiet_from: str = "02:30"
    quiet_to: str = "04:00"
    stale_days: int = Field(default=10, ge=7, le=60)
    late_days: int = Field(default=21, ge=8, le=180)
    check_minutes: int = Field(default=10, ge=1, le=60)
    wait_minutes: int = Field(default=180, ge=1, le=720)
    recheck_seconds: int = Field(default=60, ge=0, le=3600)
    chunk_kb: int = Field(default=256, ge=4, le=16384)
    pause_ms: int = Field(default=20, ge=0, le=5000)

    @field_validator("run_from", "run_until", "quiet_from", "quiet_to")
    @classmethod
    def _clock(cls, value: str) -> str:
        clock(value)
        return value.strip()

    @model_validator(mode="after")
    def _apart(self) -> Self:
        start, end = clock(self.run_from), clock(self.run_until)
        quiet = clock(self.quiet_from), clock(self.quiet_to)
        if start >= end or quiet[0] >= quiet[1]:
            raise ValueError("시작 시각이 끝 시각보다 앞이어야 합니다")
        if start <= quiet[1] and quiet[0] <= end:
            raise ValueError("점검 시간이 백업 시간과 겹칩니다")
        return self


# ── 사진 하나 ──────────────────────────────────────────────
@dataclass(frozen=True)
class Side:
    """한쪽(원본이나 백업)에 있는 것. photo 는 지금 파일의 크기와 지문, record 는 옆 기록."""

    photo: PhotoRecord | None = None
    record: PhotoRecord | None = None
    has_record: bool = False  # 기록 파일이 있다 — 있는데 record 가 None 이면 깨진 것


def place_of(owner: str, run_id: str, photo_id: str) -> str:
    """제안서가 쓰는 사진의 자리 — `photo_key` 와 같은 꼴."""
    return f"{owner}/runs/{run_id}/{photo_id}"


def photo_key(rel: str) -> str | None:
    """`<소유자>/runs/<제안서>/<id>.jpg|png|json` → 확장자를 뗀 자리. 쓰는 중인 조각은 None."""
    path = PurePosixPath(rel)
    if len(path.parts) != 4 or path.parts[1] != "runs" or not inside_store(rel):
        return None
    if path.suffix not in (".jpg", ".png", ".json"):
        return None
    known = is_valid_run_id(path.parts[2]) and is_photo_id(path.stem)
    return str(path.with_suffix("")) if known else None


def judge(
    source: Side, backup: Side, *, listed: bool, used: bool = False, backed_up: bool = True
) -> str:
    """`ok`·`source`(원본이 상함)·`backup`(백업이 상함)·`both`(둘 다 상했거나 없음)·`lost`(제안서가
    쓰는데 원본이 없음 — 백업은 온전)·`missing`(백업에 있어야 하는데 없음)·`no_record`(기록이 어느
    쪽에도 없어 견줄 수 없음). listed 는 남은 사본의 목록에, used 는 지금 있는 제안서에 있다는 뜻.

    쓰는 제안서가 없는데 원본도 없는 것은 지운 제안서라 정상이다(기록만 남았으면 사진을 잃은 것).
    백업에 없고 목록에도 없으면 아직 백업하기 전의 새 사진이다. backed_up 이 False 면 백업을 보지
    않는 때다(ADR 0154) — 원본만으로 가린다."""
    if used and source.photo is None and not source.has_record:
        whole = backup.photo is not None and backup.photo == backup.record
        return "lost" if whole or not backed_up else "both"
    if (source.photo or backup.photo) and not (source.record or backup.record):
        return "no_record"
    kept = backup.record if backup.has_record else source.record
    bad_source = bool(source.photo or source.has_record) and (
        source.record is None or source.photo != source.record
    )
    bad_backup = backup.photo is not None and (kept is None or backup.photo != kept)
    missing = listed and backup.photo is None
    if bad_source:
        return "both" if bad_backup or missing else "source"
    return "backup" if bad_backup else "missing" if missing else "ok"


def count(verdicts: Iterable[str]) -> dict[str, int]:
    """문제만 센다."""
    return dict(Counter(v for v in verdicts if v != "ok"))


def whole_loss(
    state: PhotoAuditState,
    *,
    photos: int,
    stored: int,
    has_source: bool,
    broken_lists: int,
    backed_up: bool = True,
) -> dict[str, int]:
    """한 장씩 봐서는 모르는 것 — 폴더나 목록이 통째로 없어졌는가. photos 는 어디에든 있는 사진,
    stored 는 창고의 사진, has_source 는 원본 폴더가 있는가(앱은 이 폴더를 지우지 않는다).
    backed_up 이 False(백업을 보지 않음)면 창고가 빈 것은 문제가 아니다."""
    lost = {
        "lists": broken_lists,
        "no_source": int(photos > 0 and not has_source),
        "no_store": int(backed_up and photos > 0 and state.stored > 0 and not stored),
        "all_gone": 0 if photos else state.photos,
    }
    return {kind: n for kind, n in lost.items() if n}


# ── 때 ─────────────────────────────────────────────────────
class PhotoAuditState(BaseModel):
    """마지막 점검과 아직 넣지 못한 알림 — 건수와 시각만."""

    model_config = ConfigDict(extra="ignore")

    since: datetime | None = None  # 처음 살펴본 때 — 한 번도 점검하지 못했을 때 날을 센다
    done_at: datetime | None = None
    photos: int = 0
    stored: int = 0  # 그때 백업 창고에 있던 사진 수
    found: dict[str, int] = Field(default_factory=dict)
    failed_on: date | None = None  # 점검하다 오류가 난 날 — 그날은 다시 하지 않는다
    told_failed: bool = False
    told_late: bool = False
    told_doubtful: int = 0  # 백업이 찾은 것 중 이미 알린 건수
    pending: list[str] = Field(default_factory=list)  # 알림함에 넣지 못한 글

    @field_validator("since", "done_at")
    @classmethod
    def _wall_clock(cls, value: datetime | None) -> datetime | None:
        """시간대가 붙은 값은 앱이 적은 것이 아니다."""
        return None if value is None or value.tzinfo is not None else value


def is_quiet(now: datetime, cfg: PhotoAuditSettings) -> bool:
    """정기 백업 시간인가."""
    return in_quiet(now.time(), clock(cfg.quiet_from), clock(cfg.quiet_to))


def last_done(state: PhotoAuditState, now: datetime) -> datetime | None:
    """시계가 앞으로 갔던 때 적힌 앞날은 믿지 않는다."""
    return None if state.done_at is None or state.done_at > now + FUTURE else state.done_at


def _without(state: PhotoAuditState, now: datetime) -> timedelta:
    """점검하지 못한 지 얼마나 됐는가."""
    return now - min(last_done(state, now) or state.since or now, now)


def is_due(state: PhotoAuditState, now: datetime, cfg: PhotoAuditSettings) -> bool:
    """정한 요일의 새벽 뒤로 아직 못 했으면 새벽마다, 열흘(stale_days) 넘게 못 했으면 낮에라도."""
    if is_quiet(now, cfg) or state.failed_on == now.date():
        return False
    if _without(state, now) > timedelta(days=cfg.stale_days):
        return True
    start = clock(cfg.run_from)
    back = (now.weekday() - WEEKDAYS.index(cfg.weekday)) % 7
    slot = datetime.combine(now.date() - timedelta(days=back), start)
    if slot > now:
        slot -= WEEK
    done = last_done(state, now)
    return start <= now.time() < clock(cfg.run_until) and (done is None or done < slot)


def is_late(state: PhotoAuditState, now: datetime, cfg: PhotoAuditSettings) -> bool:
    return not state.told_late and _without(state, now) > timedelta(days=cfg.late_days)


def is_more(doubtful: int, state: PhotoAuditState) -> bool:
    """백업이 찾은 것이 이미 알린 것보다 많은가 — 주간 점검이 알린 것도 알린 것이다."""
    return doubtful > max(
        state.told_doubtful, sum(state.found.get(kind, 0) for kind in PHOTO_KINDS)
    )


# ── 문구 (건수와 어느 쪽인지만 — 제안서·사진 번호는 넣지 않는다) ────
PHOTO_KINDS = {
    "source": "원본의 사진이나 기록이 상한 것 {}장",
    "backup": "백업의 사진이나 기록이 상한 것 {}장",
    "both": "원본과 백업 모두 상했거나 없는 것 {}장",
    "lost": "제안서의 원본이 없는 것 {}장",
    "missing": "백업에서 없어진 것 {}장",
    "no_record": "기록이 없는 것 {}장",
}
FOUND = PHOTO_KINDS | {
    "no_source": "원본 폴더가 없음",
    "no_store": "백업 창고가 비어 있음",
    "lists": "읽히지 않는 백업 목록 {}개",
    "all_gone": "지난번 {}장이 모두 없음(제안서를 모두 지웠다면 정상)",
}
BACKUP_KINDS = ("backup", "missing", "no_store", "lists")  # 백업 쪽만의 문제
FAILED = "주간 사진 점검을 하지 못했습니다 — 자료 폴더를 읽지 못했습니다. 내일 다시 합니다."


def _counts(found: Mapping[str, int]) -> str:
    return ", ".join(label.format(found[k]) for k, label in FOUND.items() if found.get(k))


def found_text(found: Mapping[str, int]) -> str:
    return f"주간 사진 점검: {_counts(found)}. 고치지는 않았습니다."


def late_text(state: PhotoAuditState, now: datetime, cfg: PhotoAuditSettings) -> str:
    failing = state.failed_on is not None and state.failed_on >= now.date() - timedelta(days=1)
    why = (
        "자료 폴더를 읽지 못하고 있습니다."
        if failing
        else "작성 중인 일이 이어졌거나 앱이 꺼져 있었습니다."
    )
    return f"주간 사진 점검을 {cfg.late_days}일 넘게 하지 못했습니다. {why}"


def doubtful_text(doubtful: int) -> str:
    return (
        f"백업하면서 기록과 맞지 않는 사진 {doubtful}장을 찾았습니다. 백업에 있던 것은 덮지 "
        "않았습니다."
    )


def status_text(state: PhotoAuditState, *, backed_up: bool = True) -> str:
    """관리자 화면의 한 줄. 백업을 보지 않으면 전에 찾아 둔 백업 쪽 문제도 보이지 않는다."""
    if state.done_at is None:
        return "아직 점검하지 않았습니다."
    at = state.done_at
    hidden = () if backed_up else BACKUP_KINDS
    result = _counts({k: n for k, n in state.found.items() if k not in hidden}) or "이상 없음"
    return f"{at.year}년 {at.month}월 {at.day}일 {at:%H:%M} · 사진 {state.photos}장 · {result}"
