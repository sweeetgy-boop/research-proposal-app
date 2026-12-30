"""사용 실적 집계 규칙 (ADR 0101) — 순수 함수. 기간 자르기·묶기·종류→기능 표·시험 계정 제외.

- 날짜는 **한국 날짜**(UTC+9, 서머타임 없음), 기간은 양끝 포함. 시각에 시간대가 없으면 UTC 로 본다
  (앱의 시계는 늘 UTC ISO 문자열을 쓴다).
- 사용자 수 = 그 칸에 제안서·작업 문서를 만들거나 고친(마무리 포함) **서로 다른 소유자 키의 수**.
  소유자 키는 세기만 한다 — 결과에 담지 않는다.
- 시험 계정(배포 확인용 임시 사번)의 사건은 기본으로 뺀다(`include_test=True` 면 넣는다 —
  `rra feedback stats --include-test` 와 같은 규칙). 선택 기록은 줄의 `test: true` 로 가린다.
- 계정 종류는 소유자 키의 앞머리로 안다(`auth_policy.run_user`: `staff-…`·`guest-…`·관리자 `local`).
- 계정 종류 × 문서 종류 같은 교차표는 만들지 않는다(몇 명뿐인 칸에서 사람이 드러날 수 있다).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

from rra.domain.models.project import DOC_KIND_LABEL, DocKind
from rra.domain.models.usage_stats import (
    GROUPS,
    AccountKind,
    DocCount,
    FeatureCount,
    Period,
    ProposalCounts,
    SeriesRow,
    UsageGroup,
    UsageMark,
    UsageSummary,
    UserCounts,
)
from rra.domain.rules.auth_policy import ADMIN_RUN_USER
from rra.domain.rules.card_edits import EVENT_CARD_EDIT
from rra.domain.rules.similar_choice import EVENTS as CHOICE_EVENTS

KST = timezone(timedelta(hours=9))  # 한국 시각(서머타임 없음)
PROPOSAL = DocKind.PROPOSAL.value
OTHER_KIND = "other"
OTHER_KIND_LABEL = "기타 문서"

# ── 화면 문구 (내부 코드·설정 파일 이름을 담지 않는다) ─────────
BAD_ORDER = "기간이 맞지 않습니다. 시작일이 끝일보다 늦습니다."
TOO_LONG = "기간이 너무 깁니다. 한 번에 {n}일까지 볼 수 있습니다."
BAD_GROUP = "묶음은 일·주·월 가운데 하나입니다."
BAD_DATE = "날짜를 2026-12-01 꼴로 넣어 주십시오."
BAD_FLAG = "시험 계정 포함 값이 맞지 않습니다."


class PeriodRejected(ValueError):
    """받을 수 없는 기간 — `message` 는 화면에 그대로 보일 말."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


# ── 종류 → 기능 표 (한 곳) ─────────────────────────────────
# (기능 id, 화면 이름, 무엇에서 세는가, 서버 스위치 이름 — 없으면 늘 켜진 기본 기능).
# 순서 = 화면 표의 순서. 스위치 이름은 조립 확장 모듈 이름(`/healthz features`)이다. 그 기능이
# 꺼져 있거나 아직 없으면 칸은 None(빈칸).
#   runs:created   제안서를 만든 건수        runs:finalized 제안서를 마무리한 건수
#   choices        ② 유사과제 확인 횟수(선택 기록)   deadline  착수일·완료예정일을 정한 과제
#   docs           아래 DOC_FEATURE 로 그 기능에 묶인 작업 문서를 만든 건수
FEATURES: tuple[tuple[str, str, str, str | None], ...] = (
    ("proposal", "새 제안서", "runs:created", None),
    ("similar", "유사과제 확인", "choices", None),
    ("finalize", "제안서 마무리", "runs:finalized", None),
    ("deadlines", "기한 관리", "deadline", "deadlines"),
    ("feasibility", "타당성 검토", "docs", "feasibility"),
    ("self_check", "자가 점검", "docs", "feasibility"),  # 타당성 검토 기능이 함께 만든다
    ("plans", "연구계획서", "docs", "plans"),
    ("outcomes", "예상 성과", "docs", "outcomes"),
    ("refine", "문서 다듬기", "docs", "refine"),
    ("trends", "연구동향보고서", "docs", "trends"),
    ("patents", "특허 문서", "docs", "patents"),
    ("slides", "보고회 발표자료", "docs", "slides"),
    ("promo", "연구과제 홍보문", "docs", "promo"),
    ("final_report", "연구보고서", "docs", "final_report"),
    ("report", "보고서", "docs", None),  # 만드는 기능이 따로 없다 — 늘 센다
)
DOC_FEATURE: dict[str, str] = {
    DocKind.FEASIBILITY_REVIEW.value: "feasibility",
    DocKind.SELF_CHECK.value: "self_check",
    DocKind.RESEARCH_PLAN.value: "plans",
    DocKind.PLAN_SELF_EVAL.value: "plans",
    DocKind.EXPECTED_OUTCOMES.value: "outcomes",
    DocKind.REFINED_PROPOSAL.value: "refine",
    DocKind.TREND_REPORT.value: "trends",
    DocKind.PRIOR_ART.value: "patents",
    DocKind.INVENTION_DISCLOSURE.value: "patents",
    DocKind.PATENT_SPEC.value: "patents",
    DocKind.SLIDES.value: "slides",
    DocKind.PROMO.value: "promo",
    DocKind.REPORT.value: "report",
    DocKind.FINAL_REPORT.value: "final_report",
    # 제안서의 "예상 연구비(안)"(ADR 0115) — 제안서 기능에 딸린 문서라 기능 줄을 따로 두지 않는다
    # (문서 종류별 표에는 "연구개발비 산출내역(안)"으로 센다. 제안서 줄은 제안서 건수만 센다)
    DocKind.BUDGET_ESTIMATE.value: "proposal",
}
FEATURE_LABEL: dict[str, str] = {fid: label for fid, label, _, _ in FEATURES}


def feature_of(doc_kind: str) -> str | None:
    """작업 문서 종류 → 기능 id. 제안서는 작업 문서가 아니다(제안서 기능은 run 에서 센다)."""
    return DOC_FEATURE.get(doc_kind)


# ── 날짜 ──────────────────────────────────────────────────
def kst_day(stamp: object) -> date | None:
    """ISO 시각 → 한국 날짜. 시간대가 없으면 UTC 로 본다. 읽을 수 없거나 비면 None."""
    if not isinstance(stamp, str) or not stamp.strip():
        return None
    try:
        at = datetime.fromisoformat(stamp.strip())
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return at.astimezone(KST).date()


def check_period(
    since: date | None,
    until: date | None,
    *,
    today: date,
    default_days: int = 30,
    max_days: int = 366,
) -> Period:
    """기간 정하기 — 둘 다 없으면 오늘까지 최근 default_days 일, 하나만 있으면 다른 끝을 그 길이로
    채운다. 시작 > 끝, 최대 기간 초과는 PeriodRejected."""
    span = max(1, int(default_days))
    if since is None and until is None:
        until = today
    if until is None:
        until = since + timedelta(days=span - 1)  # type: ignore[operator]
    if since is None:
        since = until - timedelta(days=span - 1)
    if since > until:
        raise PeriodRejected(BAD_ORDER)
    period = Period(since, until)
    if period.days > max_days:
        raise PeriodRejected(TOO_LONG.format(n=max_days))
    return period


def check_group(group: str | None, default: UsageGroup = "day") -> UsageGroup:
    value = default if group is None or group == "" else group
    if value not in GROUPS:
        raise PeriodRejected(BAD_GROUP)
    return value  # type: ignore[return-value]


def parse_day(text: str | None) -> date | None:
    """주소의 날짜 글자 → date. 비면 None, 꼴이 틀리면 PeriodRejected(한국어 문구)."""
    if text is None or not str(text).strip():
        return None
    value = str(text).strip()
    if len(value) != 10:
        raise PeriodRejected(BAD_DATE)
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise PeriodRejected(BAD_DATE) from None


def parse_flag(text: str | None) -> bool:
    """주소의 참·거짓 글자(true·false·1·0, 대소문자 무관). 비면 False."""
    if text is None or not str(text).strip():
        return False
    value = str(text).strip().lower()
    if value in ("true", "1", "yes", "on"):
        return True
    if value in ("false", "0", "no", "off"):
        return False
    raise PeriodRejected(BAD_FLAG)


def _bucket_start(day: date, group: UsageGroup) -> date:
    if group == "week":
        return day - timedelta(days=day.weekday())  # 월요일 시작
    if group == "month":
        return day.replace(day=1)
    return day


def _next_start(start: date, group: UsageGroup) -> date:
    if group == "week":
        return start + timedelta(days=7)
    if group == "month":
        return (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    return start + timedelta(days=1)


def buckets(period: Period, group: UsageGroup) -> list[tuple[date, date]]:
    """기간을 묶음 칸으로 나눈다 — 주는 월요일 시작, 월은 1일 시작. 첫 칸·끝 칸은 기간에 맞춰
    자른다."""
    out: list[tuple[date, date]] = []
    start = _bucket_start(period.since, group)
    while start <= period.until:
        nxt = _next_start(start, group)
        out.append((max(start, period.since), min(nxt - timedelta(days=1), period.until)))
        start = nxt
    return out


# ── 계정 종류 ─────────────────────────────────────────────
def account_of(owner: str) -> AccountKind:
    """소유자 키 → 계정 종류. 키는 `auth_policy.run_user` 가 만든 꼴이다."""
    if owner == ADMIN_RUN_USER:
        return "admin"
    if owner.startswith("staff-"):
        return "staff"
    if owner.startswith("guest-"):
        return "guest"
    return "other"


# ── 저장된 기록 → 사건 ─────────────────────────────────────
def _mark(stamp: object, kind: str, doc_kind: str, owner: str | None) -> list[UsageMark]:
    day = kst_day(stamp)
    return [] if day is None else [UsageMark(day=day, kind=kind, doc_kind=doc_kind, owner=owner)]  # type: ignore[arg-type]


def run_marks(owner: str, *, created_at: object, finalized_at: object = None) -> list[UsageMark]:
    """제안서 하나 → 만든 날·마무리한 날. **마지막 저장 시각(`updated_at`)은 쓰지 않는다** — 앱이
    사람 손 없이 고쳐 쓰는 경우가 있다(멈춘 생성을 '중단'으로 바꿀 때 지금 시각을 쓴다). 그 시각으로
    세면 아무도 쓰지 않은 날에 사용자가 생긴다(ADR 0101 — 덜 세는 쪽을 고른다)."""
    return [
        *_mark(created_at, "created", PROPOSAL, owner),
        *_mark(finalized_at, "finalized", PROPOSAL, owner),
    ]


def doc_marks(
    owner: str, kind: str, *, created_at: object, saved_at: Iterable[object] = ()
) -> list[UsageMark]:
    """작업 문서 하나 → 만든 날 + 버전을 저장한 날마다(`versions/vN.json` 의 저장 시각 — 사람이
    저장해야 생긴다). 문서의 마지막 저장 시각 칸은 쓰지 않는다."""
    marks = _mark(created_at, "created", kind, owner)
    seen: set[object] = set()
    for stamp in saved_at:
        day = kst_day(stamp)
        if day is not None and day not in seen:
            seen.add(day)
            marks.append(UsageMark(day=day, kind="touched", doc_kind=kind, owner=owner))
    return marks


def project_marks(
    owner: str, *, has_dates: bool, created_at: object, updated_at: object = None
) -> list[UsageMark]:
    """과제 하나 → 착수일·완료예정일을 정했으면 마지막 저장 날에 '기한' 한 번. 과제 자체를 만든 것은
    사람 수에 넣지 않는다(제안서를 만들면 앱이 과제를 함께 만든다)."""
    if not has_dates:
        return []
    return _mark(updated_at or created_at, "deadline", "", owner)


def is_test_line(row: Mapping[str, Any]) -> bool:
    return row.get("test") is True


def choice_marks(
    rows: Iterable[Mapping[str, Any]], *, include_test: bool = False
) -> list[UsageMark]:
    """② 선택 기록 줄 → 유사과제 확인 사건. 한 번의 [선택 적용]·생성 요청이 행마다 한 줄씩 남기므로
    (같은 시각·같은 시점·같은 아이디어 해시) 묶음 하나를 한 번으로 센다. 문제 정의 카드 수정 줄·
    모르는 시점의 줄은 세지 않는다. 시험 계정 줄은 include_test 일 때만."""
    seen: set[tuple[str, str, str]] = set()
    out: list[UsageMark] = []
    for row in rows:
        if is_test_line(row) and not include_test:
            continue
        event = row.get("event")
        if event == EVENT_CARD_EDIT or (event is not None and event not in CHOICE_EVENTS):
            continue
        at = row.get("at")
        key = (str(at or ""), str(event or ""), str(row.get("idea") or ""))
        if key in seen:
            continue
        day = kst_day(at)
        if day is None:
            continue
        seen.add(key)
        out.append(UsageMark(day=day, kind="similar"))
    return out


def drop_test_owners(
    marks: Iterable[UsageMark], is_test: Callable[[str], bool], *, include_test: bool = False
) -> list[UsageMark]:
    """시험 계정의 사건을 뺀다(include_test 면 그대로). 소유자 모르는 사건은 둔다."""
    rows = list(marks)
    if include_test:
        return rows
    owners = {m.owner for m in rows if m.owner}
    tests = {o for o in owners if is_test(o)}
    return [m for m in rows if m.owner not in tests]


# ── 집계 ──────────────────────────────────────────────────
def _users(marks: Iterable[UsageMark]) -> set[str]:
    return {m.owner for m in marks if m.owner and m.kind in ("created", "finalized", "touched")}


def user_counts(owners: Iterable[str]) -> UserCounts:
    kinds = Counter(account_of(o) for o in set(owners))
    return UserCounts(
        total=sum(kinds.values()),
        staff=kinds.get("staff", 0),
        guest=kinds.get("guest", 0),
        admin=kinds.get("admin", 0),
    )


def summarize(
    marks: Sequence[UsageMark],
    period: Period,
    group: UsageGroup,
    *,
    work_docs: bool = True,
    choices_found: bool = True,
    include_test: bool = False,
    switches: Mapping[str, bool] | None = None,
) -> UsageSummary:
    """사건 목록(시험 계정은 이미 뺀 것) → 기간 요약. 기간 밖 사건은 버린다.

    work_docs=False(과제 폴더 꺼짐)면 작업 문서·기한 칸은 None(빈칸), choices_found=False(선택 기록
    파일 없음)면 유사과제 확인 칸이 None. 제안서 칸은 늘 센다. switches(서버 스위치 {이름: 켜짐},
    `/healthz features`)를 주면 꺼졌거나 없는 기능의 칸도 None — 0 과 '셀 수 없음'을 섞지 않는다.
    문서 종류별 칸은 스위치와 무관하게 저장된 문서를 센다."""
    inside = [m for m in marks if period.holds(m.day)]
    created = Counter(m.doc_kind for m in inside if m.kind == "created")
    finalized = sum(1 for m in inside if m.kind == "finalized")
    similar = sum(1 for m in inside if m.kind == "similar")
    deadline = sum(1 for m in inside if m.kind == "deadline")

    documents = [DocCount(kind=PROPOSAL, label=DOC_KIND_LABEL[PROPOSAL], count=created[PROPOSAL])]
    known = [k for k in DOC_KIND_LABEL if k != PROPOSAL]
    for kind in known:
        documents.append(
            DocCount(
                kind=kind, label=DOC_KIND_LABEL[kind], count=created[kind] if work_docs else None
            )
        )
    other = sum(n for k, n in created.items() if k not in DOC_KIND_LABEL)
    if work_docs and other:
        documents.append(DocCount(kind=OTHER_KIND, label=OTHER_KIND_LABEL, count=other))

    by_feature: Counter[str] = Counter()
    for kind, n in created.items():
        fid = feature_of(kind)
        if fid:
            by_feature[fid] += n
    features: list[FeatureCount] = []
    for fid, label, source, switch in FEATURES:
        if switch is not None and switches is not None and not switches.get(switch, False):
            features.append(FeatureCount(feature=fid, label=label, count=None))
            continue
        if source == "runs:created":
            count: int | None = created[PROPOSAL]
        elif source == "runs:finalized":
            count = finalized
        elif source == "choices":
            count = similar if choices_found else None
        elif source == "deadline":
            count = deadline if work_docs else None
        else:
            count = by_feature[fid] if work_docs else None
        features.append(FeatureCount(feature=fid, label=label, count=count))

    series: list[SeriesRow] = []
    for start, end in buckets(period, group):
        cell = [m for m in inside if start <= m.day <= end]
        made = [m for m in cell if m.kind == "created"]
        series.append(
            SeriesRow(
                start=start,
                end=end,
                users=len(_users(cell)),
                proposals=sum(1 for m in made if m.doc_kind == PROPOSAL),
                documents=sum(1 for m in made if m.doc_kind != PROPOSAL) if work_docs else None,
            )
        )
    return UsageSummary(
        since=period.since,
        until=period.until,
        group=group,
        include_test=include_test,
        users=user_counts(_users(inside)),
        proposals=ProposalCounts(created=created[PROPOSAL], finalized=finalized),
        documents=documents,
        features=features,
        series=series,
        work_docs=work_docs,
    )
