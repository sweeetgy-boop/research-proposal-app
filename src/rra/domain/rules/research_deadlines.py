"""연구과제 기한 계산 (ADR 0096) — 착수일·완료예정일 → 규정 기한. 순수 함수(표준 라이브러리만).

| 기한 | 산식 | 근거 조항 |
|---|---|---|
| 착수보고회 | 착수일 + 30일 | 세칙 제27조① |
| 분기 진도보고 | 분기마다 다음 달 5일 | 수행기준 제20조① |
| 중간보고회 | 연구기간 50% 경과 시점 + 30일 (6개월 이내 과제는 생략 가능) | 세칙 제29조① |
| 최종보고회 | 완료예정일 − 15일 | 세칙 제30조① |
| 연구완료보고서 제출 | 완료예정일 − 5일 | 세칙 제31조① |

규정이 정하지 않아 **앱이 정한 것**(화면·ADR 에 "앱의 해석"으로 밝힌다):

- 중간보고회의 방향 — 규정은 "50% 경과 시점 기준 30일 이내"라고만 한다. 앱은 그 시점 **뒤** 30일째
  날을 기한으로 본다(소유자 지시).
- 50% 경과 시점 — 착수일에서 `(완료예정일 − 착수일) // 2` 일 뒤의 날. 연구기간의 한가운데 순간이
  드는 날이고, 날 수가 짝수여서 두 날 사이에 떨어지면 앞의 날이다(기한이 하루 이른 쪽).
- "6개월 이내" — 달력 달로 센다. 착수일을 첫날로 넣어 여섯 달이 차는 날(`period_end`)까지가 6개월
  이내다. 여섯 달 뒤에 같은 날이 없으면 그 달 말일(민법 제160조의 역법 계산과 같은 방식).
- 분기 진도보고의 범위 — 착수일이 속한 분기부터, "다음 달 5일"이 완료예정일을 넘지 않는 분기까지.
  완료예정일이 속한 분기는 넣지 않는다(그 분기의 다음 달 5일은 과제가 끝난 뒤다).
- 주말·공휴일 보정 없음 — 규정에 보정 규칙이 없다. 계산한 날짜 그대로다.
- 공동연구·연구용역 과제는 협약일(최종보고회는 협약 종료일)이 기준이지만 앱에는 협약일 칸이 없어
  착수일·완료예정일로 계산한다.
- 여러 해 과제의 연구완료보고서는 "해당 연도 완료예정일"이 기준이지만 앱은 과제의 완료예정일
  하나로 계산한다.

착수일이나 완료예정일이 없어 셈할 수 없는 기한은 **내지 않는다**(지어내지 않는다) — 대신
`hint()` 가 무엇을 넣으면 되는지 알려 준다. 완료예정일이 착수일보다 앞이면 아무것도 내지 않는다.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable, Sequence
from datetime import date, timedelta

from rra.domain.models.research_deadline import DeadlineRule, ResearchDeadline

KICKOFF_DAYS = 30
MIDTERM_DAYS = 30
FINAL_BRIEFING_DAYS = 15
COMPLETION_REPORT_DAYS = 5
PROGRESS_REPORT_DAY = 5  # 분기 다음 달 5일
SHORT_PROJECT_MONTHS = 6  # 이 달 수 이내면 중간보고회 생략 가능
DEFAULT_NOTICE_DAYS: tuple[int, ...] = (14, 7, 1, 0)

KICKOFF_KEY = "kickoff"
MIDTERM_KEY = "midterm"
FINAL_BRIEFING_KEY = "final_briefing"
COMPLETION_REPORT_KEY = "completion_report"
PROGRESS_KEY_PREFIX = "progress_"

BASIS_KICKOFF = "세칙 제27조①"
BASIS_PROGRESS = "수행기준 제20조①"
BASIS_MIDTERM = "세칙 제29조①"
BASIS_FINAL_BRIEFING = "세칙 제30조①"
BASIS_COMPLETION_REPORT = "세칙 제31조①"

LABEL_KICKOFF = "착수보고회"
LABEL_PROGRESS = "분기 진도보고"
LABEL_MIDTERM = "중간보고회"
LABEL_FINAL_BRIEFING = "최종보고회"
LABEL_COMPLETION_REPORT = "연구완료보고서 제출"

NOTE_KICKOFF = "경영진 지시 과제·긴급한 수시과제 등은 생략할 수 있음(세칙 제27조②)."
NOTE_PROGRESS = "성과점검회의·중간보고회를 연 분기는 제출 생략 가능."
NOTE_MIDTERM_SHORT = "연구기간이 6개월 이내라 생략할 수 있음."
NOTE_FINAL_SHORT = "연구기간이 6개월 이하라 관계부서와 협의해 생략할 수 있음(수행기준 제22조①)."
NOTE_FINAL_UNKNOWN = "연구기간이 6개월 이하이면 관계부서와 협의해 생략할 수 있음(수행기준 제22조①)."
NOTE_COMPLETION = (
    "별지 제6호서식. 여러 해 과제는 해당 연도 완료예정일이 기준(앱은 완료예정일 하나로 계산)."
)
NOTE_OUTSIDE = "계산한 날이 연구기간 밖임(연구기간이 짧음)."

GENERAL_NOTES: tuple[str, ...] = (
    "주말·공휴일 보정 없음 — 규정에 보정 규칙이 없어 계산한 날짜 그대로 보여 줍니다.",
    "공동연구·연구용역 과제는 협약일(최종보고회는 협약 종료일)이 기준입니다. "
    "앱에는 협약일 칸이 없어 착수일·완료예정일로 계산합니다.",
    "계산한 날짜는 착수일·완료예정일에서 셈한 참고값입니다.",
)

HINT_BOTH = "착수일·완료예정일을 넣으면 기한을 계산합니다."
HINT_START = "착수일을 넣으면 착수보고회·분기 진도보고·중간보고회 기한을 계산합니다."
HINT_DUE = (
    "완료예정일을 넣으면 분기 진도보고·중간보고회·최종보고회·연구완료보고서 제출 기한을 계산합니다."
)
HINT_ORDER = "완료예정일이 착수일보다 앞입니다. 날짜를 확인해 주십시오."

RULES: tuple[DeadlineRule, ...] = (
    DeadlineRule(
        kind="kickoff",
        label=LABEL_KICKOFF,
        formula="착수일 + 30일",
        basis=BASIS_KICKOFF,
        needs=("started_on",),
    ),
    DeadlineRule(
        kind="progress",
        label=LABEL_PROGRESS,
        formula="분기마다 다음 달 5일 (1분기 → 4월 5일, 4분기 → 다음 해 1월 5일)",
        basis=BASIS_PROGRESS,
        needs=("started_on", "due_on"),
        app_reading=(
            "착수일이 속한 분기부터, 다음 달 5일이 완료예정일을 넘지 않는 분기까지 넣습니다. "
            "완료예정일이 속한 분기는 넣지 않습니다."
        ),
    ),
    DeadlineRule(
        kind="midterm",
        label=LABEL_MIDTERM,
        formula="연구기간 50% 경과 시점 + 30일 (연구기간 6개월 이내면 생략 가능)",
        basis=BASIS_MIDTERM,
        needs=("started_on", "due_on"),
        app_reading=(
            "규정은 '50% 경과 시점 기준 30일 이내'라고만 정합니다. 앱은 그 시점 뒤 30일째 날을 "
            "기한으로 봅니다. 50% 경과 시점은 연구기간의 한가운데 날(날 수가 짝수면 앞의 날), "
            "6개월은 달력 달로 셉니다."
        ),
    ),
    DeadlineRule(
        kind="final_briefing",
        label=LABEL_FINAL_BRIEFING,
        formula="완료예정일 − 15일",
        basis=BASIS_FINAL_BRIEFING,
        needs=("due_on",),
    ),
    DeadlineRule(
        kind="completion_report",
        label=LABEL_COMPLETION_REPORT,
        formula="완료예정일 − 5일",
        basis=BASIS_COMPLETION_REPORT,
        needs=("due_on",),
        app_reading=(
            "여러 해 과제도 과제의 완료예정일 하나로 계산합니다. 세칙 제30조②의 '종료 후 30일 이내 "
            "통보'는 제출과 다른 행위라 기한으로 넣지 않습니다."
        ),
    ),
)


# ── 날짜 셈 ────────────────────────────────────────────────
def period_end(started_on: date, months: int) -> date:
    """착수일을 첫날로 넣어 `months` 달이 차는 날 — 그 달 수 뒤의 같은 날의 전날. 같은 날이 없는
    달이면 그 달 말일(예: 8월 31일에서 6개월 → 2월 말일)."""
    if months < 1:
        raise ValueError("달 수는 1 이상입니다.")
    index = started_on.month - 1 + months
    year, month = started_on.year + index // 12, index % 12 + 1
    last = calendar.monthrange(year, month)[1]
    if started_on.day > last:
        return date(year, month, last)
    return date(year, month, started_on.day) - timedelta(days=1)


def within_months(started_on: date, due_on: date, months: int = SHORT_PROJECT_MONTHS) -> bool:
    """연구기간(착수일~완료예정일, 양 끝 포함)이 `months` 달 이내인가 — 꼭 그 달 수면 이내다."""
    return due_on <= period_end(started_on, months)


def halfway(started_on: date, due_on: date) -> date:
    """연구기간의 50% 경과 시점이 드는 날 — 날 수가 짝수여서 두 날 사이면 앞의 날."""
    return started_on + timedelta(days=(due_on - started_on).days // 2)


def quarter_of(day: date) -> tuple[int, int]:
    """(연도, 분기 1~4)."""
    return day.year, (day.month - 1) // 3 + 1


def progress_report_date(year: int, quarter: int) -> date:
    """그 분기 진도보고의 기한 — 분기 다음 달 5일(4분기는 다음 해 1월 5일)."""
    if quarter not in (1, 2, 3, 4):
        raise ValueError("분기는 1~4 입니다.")
    if quarter == 4:
        return date(year + 1, 1, PROGRESS_REPORT_DAY)
    return date(year, quarter * 3 + 1, PROGRESS_REPORT_DAY)


def progress_quarters(started_on: date, due_on: date) -> list[tuple[int, int]]:
    """진도보고를 낼 분기 — 착수일이 속한 분기부터, 다음 달 5일이 완료예정일을 넘지 않는
    분기까지."""
    out: list[tuple[int, int]] = []
    year, quarter = quarter_of(started_on)
    while progress_report_date(year, quarter) <= due_on:
        out.append((year, quarter))
        year, quarter = (year + 1, 1) if quarter == 4 else (year, quarter + 1)
    return out


def progress_key(year: int, quarter: int) -> str:
    return f"{PROGRESS_KEY_PREFIX}{year}q{quarter}"


def progress_label(year: int, quarter: int) -> str:
    return f"{LABEL_PROGRESS} ({year}년 {quarter}분기)"


# ── 기한 ───────────────────────────────────────────────────
MIDTERM_NOTE = (
    "규정은 50% 경과 시점 '기준 30일 이내'로만 정해 앞뒤를 못 박지 않았음. "
    "앱은 경과 시점 뒤 30일째 날로 계산(앱의 해석)."
)
REFERENCE_HALFWAY = "50% 경과 시점"  # 중간보고회 기준일의 이름 — 날짜 값은 따로 준다(화면이 표기)


def _notes(*parts: str) -> str:
    return " ".join(p for p in parts if p)


def _outside(day: date, started_on: date | None, due_on: date | None) -> str:
    """계산한 날이 연구기간 밖이면 그 사실을 덧붙인다(날짜는 고치지 않는다)."""
    if started_on is None or due_on is None:
        return ""
    return NOTE_OUTSIDE if day < started_on or day > due_on else ""


def research_deadlines(started_on: date | None, due_on: date | None) -> list[ResearchDeadline]:
    """착수일·완료예정일 → 규정 기한(날짜순, 같은 날은 key 순). 셈할 수 없는 기한은 내지 않는다.
    완료예정일이 착수일보다 앞이면 빈 목록."""
    if started_on is not None and due_on is not None and due_on < started_on:
        return []
    out: list[ResearchDeadline] = []
    short = (
        within_months(started_on, due_on) if started_on is not None and due_on is not None else None
    )
    if started_on is not None:
        day = started_on + timedelta(days=KICKOFF_DAYS)
        out.append(
            ResearchDeadline(
                key=KICKOFF_KEY,
                kind="kickoff",
                label=LABEL_KICKOFF,
                date=day,
                basis=BASIS_KICKOFF,
                note=_notes(NOTE_KICKOFF, _outside(day, started_on, due_on)),
            )
        )
    if started_on is not None and due_on is not None:
        for year, quarter in progress_quarters(started_on, due_on):
            out.append(
                ResearchDeadline(
                    key=progress_key(year, quarter),
                    kind="progress",
                    label=progress_label(year, quarter),
                    date=progress_report_date(year, quarter),
                    basis=BASIS_PROGRESS,
                    note=NOTE_PROGRESS,
                )
            )
        middle = halfway(started_on, due_on)
        day = middle + timedelta(days=MIDTERM_DAYS)
        out.append(
            ResearchDeadline(
                key=MIDTERM_KEY,
                kind="midterm",
                label=LABEL_MIDTERM,
                date=day,
                basis=BASIS_MIDTERM,
                optional=bool(short),
                reference_label=REFERENCE_HALFWAY,
                reference_date=middle,
                note=_notes(
                    NOTE_MIDTERM_SHORT if short else "",
                    MIDTERM_NOTE,
                    _outside(day, started_on, due_on),
                ),
            )
        )
    if due_on is not None:
        day = due_on - timedelta(days=FINAL_BRIEFING_DAYS)
        final_note = NOTE_FINAL_UNKNOWN if short is None else NOTE_FINAL_SHORT if short else ""
        out.append(
            ResearchDeadline(
                key=FINAL_BRIEFING_KEY,
                kind="final_briefing",
                label=LABEL_FINAL_BRIEFING,
                date=day,
                basis=BASIS_FINAL_BRIEFING,
                note=_notes(final_note, _outside(day, started_on, due_on)),
            )
        )
        day = due_on - timedelta(days=COMPLETION_REPORT_DAYS)
        out.append(
            ResearchDeadline(
                key=COMPLETION_REPORT_KEY,
                kind="completion_report",
                label=LABEL_COMPLETION_REPORT,
                date=day,
                basis=BASIS_COMPLETION_REPORT,
                note=_notes(NOTE_COMPLETION, _outside(day, started_on, due_on)),
            )
        )
    return sorted(out, key=lambda d: (d.date, d.key))


def hint(started_on: date | None, due_on: date | None) -> str:
    """날짜가 모자라 셈하지 못한 기한이 있을 때의 안내 — 다 셈했으면 빈칸."""
    if started_on is None and due_on is None:
        return HINT_BOTH
    if started_on is None:
        return HINT_START
    if due_on is None:
        return HINT_DUE
    if due_on < started_on:
        return HINT_ORDER
    return ""


def upcoming(deadlines: Iterable[ResearchDeadline], today: date) -> list[ResearchDeadline]:
    """오늘이거나 오늘 뒤의 기한만(날짜순)."""
    return sorted((d for d in deadlines if d.date >= today), key=lambda d: (d.date, d.key))


# ── 알림 시점 ──────────────────────────────────────────────
def notice_points(
    deadline: ResearchDeadline, today: date, days_before: Sequence[int] = DEFAULT_NOTICE_DAYS
) -> int | None:
    """오늘이 그 기한의 알림 시점이면 남은 날 수(0 = 당일), 아니면 None. 지난 기한은 알리지 않는다
    ("n일 지남"을 되풀이하지 않는다)."""
    left = (deadline.date - today).days
    return left if left >= 0 and left in days_before else None


def notices_due(
    deadlines: Iterable[ResearchDeadline],
    today: date,
    days_before: Sequence[int] = DEFAULT_NOTICE_DAYS,
) -> list[tuple[ResearchDeadline, int]]:
    """오늘 알릴 기한과 남은 날 수 — 기한 날짜순."""
    found = [(d, notice_points(d, today, days_before)) for d in deadlines]
    return sorted(
        ((d, n) for d, n in found if n is not None), key=lambda pair: (pair[0].date, pair[0].key)
    )


def notice_title(deadline: ResearchDeadline, days_left: int, project_title: str = "") -> str:
    """알림함에 보일 한 줄 — "<기한 이름> <n일 전|오늘>입니다" (+ 과제 제목). 알림함에만 보인다
    (메일에는 고정 문구만 나간다)."""
    name = deadline.shown_label
    when = "오늘" if days_left <= 0 else f"{days_left}일 전"
    head = f"{name} {when}입니다"
    title = " ".join((project_title or "").split())[:80]
    return f"{head} — {title}" if title else head


def days_left(deadline: ResearchDeadline, today: date) -> int:
    """오늘부터 남은 날 수(지났으면 음수) — 화면은 이 값만 쓴다(화면에서 날짜를 셈하지 않는다)."""
    return (deadline.date - today).days
