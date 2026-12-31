"""정기 보고서를 만드는 흐름 (ADR 0147).

기간 → 자료 찾기 → 소식 고르기 → 표지 → 고치기 → 확정(= 발행). 월간은 앞의 두 걸음이 주간호 모으기와
핵심·심층 주제 고르기다. 화면의 단추(`start`)와 예약 실행(`do`)이 같은 걸음을 밟는다.

- AI·검색·그림은 뒤에서 도는 일이고 호마다 하나다. 도는 동안 사람의 저장은 받지 않는다.
- 걸음마다 저장하므로 중간에 끊기면 그 앞까지 남는다. 끊긴 일은 저절로 다시 돌지 않는다.
- 자료의 글과 직접 넣은 본문은 메모리에만 있다. 로그에는 호 번호와 까닭의 갈래만 적는다.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from rra.application.ports.clock import NewToken, Stamp, Today
from rra.application.ports.periodical_cover import CoverBrief, CoverPainterPort, PainterFailed
from rra.application.ports.periodical_print import (
    PeriodicalHwpxPort,
    PeriodicalPagesPort,
    PeriodicalPrinterPort,
    Printed,
)
from rra.application.ports.periodical_source import PeriodicalSourcePort
from rra.application.ports.periodical_store import (
    PeriodicalConflict,
    PeriodicalNotFound,
    PeriodicalReadOnly,
    PeriodicalStorePort,
    PeriodicalUnreadable,
)
from rra.application.ports.periodical_writer import (
    AiLimitReached,
    ItemSummary,
    PeriodicalWriterPort,
    Spending,
    WriteRequest,
    WriterFailed,
)
from rra.application.ports.run_store import RunClaim
from rra.application.ports.task_runner import TaskRunner
from rra.application.services.periodical_compare import PeriodicalComparer
from rra.application.services.periodical_fit import fitted
from rra.application.services.periodical_implied import ImpliedBoard, ImpliedView
from rra.application.services.periodical_records import PeriodicalRecords
from rra.application.services.periodical_studies import SeatView, StudyBoard, StudyRejected
from rra.domain.models.periodical import (
    ACTIVE_JOB,
    DEFAULT_COVER,
    FORMAT,
    Compared,
    Cover,
    CoverImage,
    CoverTopic,
    FoundItem,
    Issue,
    IssueKind,
    IssueLayout,
    JobKind,
    JobStatus,
    LaneResult,
    NewsItem,
    Period,
    PeriodicalJob,
    Problem,
    SourceFailure,
    SourceFind,
    Strip,
    WeekChoice,
)
from rra.domain.models.periodical_content import Content, MonthlyContent, WeeklyContent
from rra.domain.models.periodical_diagram import Diagram
from rra.domain.models.periodical_records import FailWhy
from rra.domain.models.periodical_settings import FieldSpec, PeriodicalSettings
from rra.domain.models.periodical_sheet import PeriodicalSheet
from rra.domain.models.periodical_studies import StudyQuery
from rra.domain.rules import periodical_changes as changes
from rra.domain.rules import periodical_choice as choice
from rra.domain.rules import periodical_compare as compare
from rra.domain.rules import periodical_costs as costs
from rra.domain.rules import periodical_days as days
from rra.domain.rules import periodical_field_text as field_text
from rra.domain.rules import periodical_field_write as writing
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_fit as fit
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_items as found_items
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_lowered as lowered
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_month_parts as parts
from rra.domain.rules import periodical_month_size as sizes
from rra.domain.rules import periodical_pairs as pairs
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_plans as plans
from rra.domain.rules import periodical_polish as polish
from rra.domain.rules import periodical_put as putting
from rra.domain.rules import periodical_relations as relations
from rra.domain.rules import periodical_spans as spans
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.periodical_colors import palette_of
from rra.domain.rules.periodical_cover_prompt import drawable
from rra.domain.rules.periodical_values import in_home_names

logger = logging.getLogger("rra.periodical")

BUSY = "지금 이 호에서 작업을 하고 있습니다. 끝난 뒤 다시 해 주십시오."
INTERRUPTED = "작업이 끊겼습니다. 저장된 데까지는 남아 있으니 다시 눌러 주십시오."
STOPPED = "멈췄습니다."
FAILED = "작업을 끝내지 못했습니다. 잠시 뒤 다시 눌러 주십시오."
HAND_WRITTEN = "직접 고친 글이 있습니다. 다시 쓰면 고친 글이 사라집니다."
DEEP_AGAIN = "심층 주제 두 쪽을 새로 씁니다. 그 두 쪽에서 직접 고친 글은 사라집니다."
ALL_WRITTEN = "글이 없는 묶음이 없습니다."
PAID_ANYWAY = "쓰지 못한 그림의 비용도 넣었습니다."
NEARLY_EMPTY = (
    "출처로 확인되는 {}의 글을 받지 못했습니다. 저장된 글은 그대로입니다. 다시 눌러 주십시오."
)
MAIN_PARTS = {"weekly": "핵심 기사나 한눈에", "monthly": "심층 주제나 이달의 핵심"}
LINES_STAY = "‘이번 주 한눈에’에서 고친 줄은 남습니다."
NOTHING_FOUND = "이 기간에 확인된 자료가 없습니다."
MONTHLY_OFF = "월간 보고서는 아직 쓸 수 없습니다."
AS_OF_STAYS = "아직 끝나지 않은 달이라 기준 시각을 지울 수 없습니다."
WRONG_KIND = "이 종류의 보고서에는 없는 단계입니다."
LAYOUT_OFF = "분야마다 한 쪽인 모양은 아직 쓸 수 없습니다."
NOT_BY_AI = "분야마다 한 쪽인 호의 글은 아직 AI 가 쓰지 않습니다. 직접 고쳐 주십시오."
PAINT_FAILED = "표지 그림을 그리지 못했습니다. 기본 표지로 발행할 수 있습니다."
NOT_SUMMARIZED = "일부 자료를 요약하지 못했습니다."
NOT_DRAWN = "그림 한 장을 그리지 못했습니다."
TOO_LONG = "{n}분이 넘어 멈췄습니다. 저장된 데까지는 남아 있으니 다시 눌러 주십시오."
NO_STUDIES = "이 모양의 호에는 연구 칸이 없습니다."
NO_IMPLIED = "이 모양의 호에는 시사점 쪽이 없습니다."
STUDY_NOT_FIT = "연구 칸을 넣어 쪽을 넘쳤을 수 있습니다. 미리보기에서 확인해 주십시오."
JOB_ID_BYTES = 8
NOT_READ = "본문을 다시 읽지 못해 요약과만 견준 소식이 {n}건 있습니다. 확정하기 전에 확인합니다."
COMPARE_OFF = "자료와 견주기가 꺼져 있습니다."
NOT_COMPARED = "자료와 견주지 못한 글이 {n}곳 있습니다. 확정하기 전에 확인해 주십시오."
SOURCE_GRACE = 10  # 초 — 자료원이 스스로 멈추기를 기다리는 여유


class PeriodicalRejected(ValueError):
    """지금 할 수 없는 일. 글은 화면에 그대로 보인다."""

    def __init__(self, text: str, code: str = "rejected"):
        super().__init__(text)
        self.code = code


class PeriodicalBusy(Exception):
    """이 호에서 다른 일이 돌고 있다."""

    def __init__(self) -> None:
        super().__init__(BUSY)


def why_failed(e: BaseException) -> FailWhy:
    """끝내지 못한 까닭의 갈래. 예외의 글은 보지 않는다."""
    if isinstance(e, TimeoutError):
        return "time"
    if isinstance(e, AiLimitReached):
        return "ai_limit"
    if isinstance(e, WriterFailed):
        return "ai"
    if isinstance(e, (PeriodicalUnreadable, OSError)):
        return "not_saved"
    return "other"


class CannotFix(Exception):
    """확정할 수 없다 — `problems` 에 까닭 모두."""

    def __init__(self, problems: Sequence[Problem]):
        super().__init__("아직 확정할 수 없습니다.")
        self.problems = list(problems)


@dataclass(frozen=True)
class Step:
    """뒤에서 도는 일 하나의 부탁."""

    kind: JobKind
    more: bool = False  # 월간 — 주간에 없던 자료도 이 달 전체에서 더 찾는다
    leave: bool = False  # 월간 — 담당자가 정하지 않은 주는 비워 두고 모은다(예약 실행)
    replace: bool = False  # 사람이 고친 글이 있어도 다시 쓴다
    fill: bool = False  # 월간 — 글이 없거나 주제가 바뀐 묶음만 이어 쓴다. 쓴 글은 그대로 둔다
    slot: str = ""  # 연구 — 이 자리만
    query: StudyQuery | None = None  # 연구 — 담당자가 고친 검색어
    # 찾기를 되풀이할 때 — 앞에서 본 소식과 관련이 있었는가. 여기 있는 것은 AI 에 다시 묻지 않는다
    seen: list[tuple[FoundItem, bool]] | None = None


@dataclass(frozen=True)
class Checked:
    problems: list[Problem]
    advice: list[str]


@dataclass(frozen=True)
class CoverChange:
    """표지에서 고치는 것 — None 은 그대로 둔다."""

    topic: str | None = None
    title: str | None = None
    subtitle: str | None = None
    image: str | None = None
    palette: str | None = None
    strip: Strip | None = None


@dataclass
class _Run:
    """도는 일 하나 — 진행을 적고 비용을 센다."""

    desk: PeriodicalDesk
    issue_id: str
    job: PeriodicalJob
    spending: Spending
    notices: list[str] = field(default_factory=list)

    def note(self, **update: Any) -> None:
        stored = self.desk.store.job(self.issue_id)
        if stored is not None and stored.id == self.job.id and stored.status == "stopping":
            update.setdefault("status", "stopping")
        update |= {
            "notices": list(dict.fromkeys(self.notices))[:50],
            "cost_usd": round(self.spending.spent_usd, 6),
            "updated_at": self.desk.clock(),
        }
        self.job = self.job.model_copy(update=update)
        self.desk.store.save_job(self.issue_id, self.job)

    def stopping(self) -> bool:
        stored = self.desk.store.job(self.issue_id)
        return stored is not None and stored.status == "stopping"


class PeriodicalDesk:
    def __init__(
        self,
        *,
        settings: PeriodicalSettings,
        store: PeriodicalStorePort,
        sources: Mapping[str, PeriodicalSourcePort],
        writer: PeriodicalWriterPort,
        painter: CoverPainterPort | None,
        pages: PeriodicalPagesPort,
        printer: PeriodicalPrinterPort,
        hwpx: PeriodicalHwpxPort,
        default_covers: Mapping[IssueKind, bytes],
        runner: TaskRunner,
        clock: Stamp,
        today: Today,
        new_token: NewToken,
        records: PeriodicalRecords,
        comparer: PeriodicalComparer | None = None,
        studies: StudyBoard | None = None,
        implied: ImpliedBoard | None = None,
    ):
        self.settings = settings
        self.store = store
        self.sources = dict(sources)
        self.clock = clock
        self.today = today
        self._writer = writer
        self._painter = painter
        self._pages = pages
        self._printer = printer
        self._hwpx = hwpx
        self._default_covers = dict(default_covers)
        self._runner = runner
        self._new_token = new_token
        self.records = records
        self._comparer = comparer if settings.compare.enabled else None
        self._studies, self._implied = studies, implied
        self._claims: dict[str, RunClaim] = {}

    # ── 읽기 ─────────────────────────────────────────────
    def _need_kind(self, kind: IssueKind) -> None:
        if kind == "monthly" and not self.settings.monthly.enabled:
            raise PeriodicalRejected(MONTHLY_OFF, "monthly_off")

    def get(self, issue_id: str) -> Issue:
        return self.store.get(issue_id)

    def published(self, issue_id: str, edition: int | None = None) -> Issue:
        """확정본 — 판을 주지 않으면 가장 새것. 없으면 `PeriodicalNotFound`."""
        return self.store.edition(issue_id, edition or self.store.get(issue_id).published)

    def issues(self) -> list[tuple[str, Issue | None]]:
        """있는 호 모두, 새것부터. 읽지 못한 호는 None — 목록에서 사라지지 않게."""
        out: list[tuple[str, Issue | None]] = []
        for issue_id in self.store.ids():
            try:
                out.append((issue_id, self.store.get(issue_id)))
            except PeriodicalUnreadable:
                logger.warning("periodical.unreadable issue=%s", issue_id)
                out.append((issue_id, None))
            except PeriodicalNotFound:
                continue
        return out

    def cost(self, issue: Issue) -> costs.IssueCost:
        return self.records.cost(issue)

    def cost_notice(self, issue: Issue) -> str:
        """만드는 화면에 눈에 띄게 보일 한 줄. 없으면 ""."""
        return costs.notice(self.cost(issue), self.settings)

    def cost_board(self) -> tuple[costs.CostBoard, int]:
        """호마다의 비용과 이번 달 합계, 읽지 못한 기록의 수."""
        rows, broken = self.records.payments()
        return costs.board(self.issues(), rows, self.today()), broken

    def periods(self, kind: IssueKind, n: int = 12) -> list[tuple[Period, bool]]:
        """고를 수 있는 기간과, 이미 만든 호가 있는지. 첫째가 기본이고, 오늘이 말일이면 이달이
        둘째다."""
        self._need_kind(kind)
        have = set(self.store.ids())
        rows = periods.recent(kind, self.today(), n)
        if now := periods.closing(kind, self.today()):
            rows.insert(1, now)
        return [(p, periods.issue_id(p) in have) for p in rows]

    def fixed_weeks(self, period: Period) -> dict[str, Issue]:
        """그 달의 확정한 주간호 — 가장 새 확정본."""
        have = set(self.store.ids())
        out = {}
        for issue_id in month.week_ids(period):
            if issue_id not in have:
                continue
            published = self.store.get(issue_id).published
            if published:
                out[issue_id] = self.store.edition(issue_id, published)
        return out

    def unfixed_weeks(self, period: Period) -> set[str]:
        """그 달의 주간호 가운데 만들었지만 아직 확정하지 않은 것 — 알리기만 하고 쓰지 않는다."""
        return set(month.week_ids(period)) & set(self.store.ids()) - set(self.fixed_weeks(period))

    def week_choices(self, issue: Issue) -> list[WeekChoice]:
        """확정한 주간호가 없는 주와 고른 것. 월간이 아니면 빈 목록."""
        if issue.kind != "monthly":
            return []
        return month.choices(issue, self.fixed_weeks(issue.period))

    # ── 만들기와 사람의 저장 ───────────────────────────────
    def open(self, owner: str, kind: IssueKind, day: date) -> tuple[Issue, bool]:
        """그 날이 든 기간의 호. 이미 있으면 있는 것을 준다. 끝나지 않은 달은 말일에만, 기준 시각을
        적고 만든다."""
        self._need_kind(kind)
        try:
            period = periods.period_of(kind, day)
        except periods.PeriodRejected as e:
            raise PeriodicalRejected(str(e), "period") from None
        early = period == periods.closing(kind, self.today())
        if not early and not periods.ended(period, self.today()):
            raise PeriodicalRejected(periods.NOT_OVER, "period")
        now = self.clock()
        return self.store.create(
            Issue(
                id=periods.issue_id(period),
                period=period,
                layout=fields.new_layout(self.settings),
                as_of=now if early else "",
                created_by=owner,
                updated_by=owner,
                created_at=now,
                updated_at=now,
            )
        )

    def _opened(self, issue_id: str) -> Issue:
        """고치려고 여는 호. 더 새 버전이 저장한 호는 진행 기록도 호수도 쓰기 전에 거절한다."""
        issue = self.store.get(issue_id)
        self._need_kind(issue.kind)
        if issue.format > FORMAT:
            raise PeriodicalReadOnly
        return issue

    def _editable(self, issue_id: str) -> Issue:
        issue = self._opened(issue_id)
        if issue.status == "fixed":
            raise PeriodicalRejected(flow.FIXED, "fixed")
        return issue

    def _for_person(self, issue_id: str, base_version: int) -> Issue:
        issue = self._editable(issue_id)
        if self.store.alive(issue_id):
            raise PeriodicalBusy
        if issue.version != base_version:
            raise PeriodicalConflict("그사이 다른 곳에서 고쳤습니다. 화면을 새로 고쳐 주십시오.")
        return issue

    def _save(self, issue: Issue, owner: str, **update: Any) -> Issue:
        changed = issue.model_copy(
            update={**update, "updated_by": owner, "updated_at": self.clock()}
        )
        return self.store.save(changed, base_version=issue.version)

    def pick(
        self, owner: str, issue_id: str, *, base_version: int, picks: Sequence[str], lead: str
    ) -> Issue:
        issue = self._for_person(issue_id, base_version)
        chosen = flow.clean_picks(issue, picks)
        if chosen is None or (lead and lead not in chosen):
            raise PeriodicalRejected(flow.UNKNOWN_PICK, "unknown_item")
        return self._save(issue, owner, picks=chosen, lead=lead)

    def choose_weeks(
        self, owner: str, issue_id: str, *, base_version: int, weeks: Sequence[WeekChoice]
    ) -> Issue:
        """월간 — 빠진 주를 새로 찾을지 뺄지."""
        issue = self._monthly(self._for_person(issue_id, base_version))
        known = {w.start for w in periods.weeks_of(issue.period)}
        if any(w.start not in known for w in weeks):
            raise PeriodicalRejected("이 달에 없는 주입니다.", "period")
        looked = {w.start for w in issue.weeks if w.looked}
        chosen = {w.start: w.model_copy(update={"looked": w.start in looked}) for w in weeks}
        return self._save(issue, owner, weeks=list(chosen.values()))

    def set_as_of(self, owner: str, issue_id: str, *, base_version: int, on: bool) -> Issue:
        """표지에 찍는 기준 시각을 지금으로 새로 하거나 지운다. 달이 끝나야 지울 수 있다."""
        issue = self._monthly(self._for_person(issue_id, base_version))
        if not on and not periods.ended(issue.period, self.today()):
            raise PeriodicalRejected(AS_OF_STAYS, "period")
        return self._save(issue, owner, as_of=self.clock() if on else "")

    def _weeks_now(self, issue: Issue) -> dict[str, Issue | None]:
        """재료로 쓴 주간호의 지금 — 읽을 수 없으면 None."""
        out: dict[str, Issue | None] = {}
        for m in issue.made_from:
            try:
                out[m.issue] = self.store.get(m.issue)
            except (PeriodicalNotFound, PeriodicalUnreadable):
                out[m.issue] = None
        return out

    def changed_weeks(self, issue: Issue) -> dict[str, str]:
        """재료로 모은 뒤에 달라진 주간호와 그 까닭. 확정한 호는 그때의 판 그대로다."""
        return {} if issue.status == "fixed" else month.changed(issue, self._weeks_now(issue))

    def keep_weeks(
        self, owner: str, issue_id: str, *, base_version: int, issues: Sequence[str]
    ) -> Issue:
        """월간 — 주간호가 바뀌었어도 모은 그대로 둔다. 어느 판을 썼는지는 `made_from` 에 남는다."""
        issue = self._monthly(self._for_person(issue_id, base_version))
        if not set(issues) <= self.changed_weeks(issue).keys():
            raise PeriodicalRejected("바뀐 주간호가 아닙니다.", "unknown_item")
        now = self._weeks_now(issue)
        made = [
            m.model_copy(update={"kept": month.state_of(now[m.issue])}) if m.issue in issues else m
            for m in issue.made_from
        ]
        return self._save(issue, owner, made_from=made)

    def put_back(self, owner: str, issue_id: str, piece: str, *, base_version: int) -> Issue:
        """쪽에 맞추느라 내린 글 하나를 제자리에 다시 넣는다. 넘치면 확정 전 점검이 칸을 알린다."""
        issue = self._monthly(self._for_person(issue_id, base_version))
        found = next((x for x in issue.lowered if x.id == piece), None)
        if found is None or not isinstance(issue.content, MonthlyContent):
            raise PeriodicalRejected("없는 글입니다. 화면을 새로 고쳐 주십시오.", "unknown_item")
        done = lowered.put_back(issue.content, found)
        if done is None or any(field_text.misfits(done, issue, self.settings)):
            raise PeriodicalRejected("이 글이 있던 칸이 이제 없습니다.", "no_slot")
        left = [x for x in issue.lowered if x is not found]
        return self._save(issue, owner, content=self._placed(done, issue, done), lowered=left)

    def choose_plan(
        self, owner: str, issue_id: str, *, base_version: int, picks: Sequence[str], topic: str
    ) -> Issue:
        """월간 — 이달의 핵심과 심층 주제."""
        issue = self._monthly(self._for_person(issue_id, base_version))
        plan = issue.plan
        picks = list(dict.fromkeys(picks))
        if (
            plan is None
            or not set(picks) <= {h.id for h in plan.highlights}
            or (topic and topic not in {t.id for t in plan.topics})
        ):
            raise PeriodicalRejected(
                "후보에 없는 것을 골랐습니다. 화면을 새로 고쳐 주십시오.", "unknown_item"
            )
        most = self.settings.monthly.highlights
        if len(picks) > most:
            raise PeriodicalRejected(f"핵심은 {most}가지까지 고를 수 있습니다.", "too_many")
        return self._save(
            issue, owner, plan=plan.model_copy(update={"picks": picks, "topic": topic})
        )

    def _monthly(self, issue: Issue) -> Issue:
        if issue.kind != "monthly":
            raise PeriodicalRejected(WRONG_KIND, "kind")
        return issue

    def set_cover(
        self, owner: str, issue_id: str, *, base_version: int, change: CoverChange
    ) -> Issue:
        issue = self._for_person(issue_id, base_version)
        cover, update = issue.cover, {}
        if change.topic is not None:
            topic = next((t for t in cover.topics if t.id == change.topic), None)
            if topic is None and change.topic:
                raise PeriodicalRejected("없는 주제입니다.", "unknown_item")
            update["topic"] = change.topic
            if topic is not None:  # 고른 후보의 글과 색에서 시작한다. 함께 보낸 것이 먼저다
                update |= {
                    "title": topic.title,
                    "subtitle": topic.subtitle,
                    "palette": topic.palette or cover.palette,
                }
        if change.image is not None and not flow.knows_image(issue, change.image):
            raise PeriodicalRejected("이 호에 없는 그림입니다.", "unknown_item")
        if change.palette and change.palette not in {p.id for p in self.settings.palettes}:
            raise PeriodicalRejected("없는 색 묶음입니다.", "unknown_item")
        for key in ("title", "subtitle", "image", "palette", "strip"):
            if (value := getattr(change, key)) is not None:
                update[key] = " ".join(value.split()) if isinstance(value, str) else value
        cover = cover.model_copy(update=update)
        limits = self.settings.text
        most = self.settings.cover_title_chars(issue.kind)
        if (cover.title != issue.cover.title and len(cover.title) > most) or (
            cover.subtitle != issue.cover.subtitle
            and len(cover.subtitle) > limits.cover_subtitle_chars
        ):
            raise PeriodicalRejected(
                f"표지 제목은 {most}자, 부제는 {limits.cover_subtitle_chars}자"
                "까지 적을 수 있습니다.",
                "too_long",
            )
        if (cover.title, cover.subtitle) != (issue.cover.title, issue.cover.subtitle):
            if found := texts.cover_problems(cover, self._ground(issue)):
                raise texts.TextRejected(found)
        return self._save(issue, owner, cover=cover)

    def _ground(self, issue: Issue, read: Mapping[str, str] | None = None) -> texts.Ground:
        return texts.ground(flow.basis(issue), self.settings, read, issue.content)

    def edit(self, owner: str, issue_id: str, *, base_version: int, content: Content) -> Issue:
        issue = self._for_person(issue_id, base_version)
        return self._save(issue, owner, content=self._checked(issue, content))

    def _checked(self, issue: Issue, content: Content) -> Content:
        """사람이 넣은 글을 자료와 견준다 — 걸리면 `TextRejected`."""
        if content.kind != issue.kind:
            raise PeriodicalRejected(WRONG_KIND, "kind")
        if found := list(field_text.misfits(content, issue, self.settings)):
            raise texts.TextRejected([Problem(code="field", slot=s, text=t) for s, t in found])
        now = issue.content and fields.arranged(issue.content, issue, self.settings)
        content = fields.arranged(content, issue, self.settings)
        base = self._ground(issue.model_copy(update={"content": content}))
        done = texts.edited(now, content, base, self.settings)
        if isinstance(done, MonthlyContent):
            items = issue.known
            known = month.event_days(issue.content)
            sure, unsure = month.told_days(done, items, known)
            known |= sure
            found = [texts.problem("event_day", *row) for row in unsure]
            if not found:
                off = month.misplaced(done, issue, items, known)
                found = [texts.problem("week", *row) for row in off]
            if found:
                raise texts.TextRejected(found)
            return month.with_weeks(done, issue, items, known)
        return done

    def _placed(self, content: Content, issue: Issue, checked: Content | None = None) -> Content:
        """`checked` 는 날짜를 자료에서 확인한 글 — 막 쓴 글이면 그것, 고친 글이면 저장된 글."""
        if isinstance(content, MonthlyContent):
            known = month.event_days(issue.content) | month.event_days(checked)
            content = month.with_weeks(content, issue, issue.known, known)
        return fields.arranged(content, issue, self.settings)

    def _need_layout(self, layout: IssueLayout) -> None:
        own = self.settings.field_pages
        if (layout and not own.enabled) or (layout == fields.STUDIED and not own.research):
            raise PeriodicalRejected(LAYOUT_OFF, "layout_off")

    async def put(
        self, owner: str, file: Issue, *, base_version: int, dry_run: bool = False
    ) -> tuple[Issue, putting.Changes]:
        """준비한 호를 새 버전의 초안으로 (ADR 0151) — 사람이 고칠 때와 같은 검사에, 확정할 때의
        검사와 넘침까지 지나야 저장한다. 확정하지 않는다. 앞의 초안은 따로 남긴다."""
        issue = self._for_person(file.id, base_version)
        if file.format > FORMAT:
            raise PeriodicalReadOnly
        self._need_layout(file.layout)
        if dry_run:
            made = await self._prepared(issue, file)
            return made, putting.changes(issue, made)
        with self._claimed(file.id):
            made = await self._prepared(issue, file)
            self.store.keep_draft(file.id, base_version=base_version)
            saved = self._save(made, owner)
        logger.info("periodical.put issue=%s version=%d", saved.id, saved.version)
        return saved, putting.changes(issue, made)

    async def _prepared(self, issue: Issue, file: Issue) -> Issue:
        turned, _ = fields.turned(issue, file.layout, self.settings)
        try:
            made, content = putting.merged(turned, file)
        except putting.PutRejected as e:
            raise PeriodicalRejected(str(e), "file") from None
        if made.cover.palette and made.cover.palette not in {p.id for p in self.settings.palettes}:
            raise PeriodicalRejected("없는 색 묶음입니다.", "unknown_item")
        made = made.model_copy(update={"content": self._checked(made, content)})
        found = texts.cover_problems(made.cover, self._ground(made))
        found += putting.blocking(flow.fix_problems(made, self.settings))
        if not found:
            found = flow.overflow_problems(made, (await self._printed(made)).overflows)
        if found:
            raise texts.TextRejected(found)
        return made

    def turn(
        self, owner: str, issue_id: str, *, base_version: int, layout: IssueLayout
    ) -> tuple[Issue, list[str]]:
        """초안을 다른 모양으로 바꾼다. 앞의 글은 호에 남아 있어 되돌리면 그대로 돌아온다."""
        issue = self._for_person(issue_id, base_version)
        self._need_layout(layout)
        done, told = fields.turned(issue, layout, self.settings)
        return (issue if done is issue else self._save(done, owner)), told

    def place_item(
        self,
        owner: str,
        issue_id: str,
        item: str,
        *,
        base_version: int,
        field: str,
        tags: Sequence[str] = (),
        related: Sequence[str] = (),
    ) -> Issue:
        """소식의 분야를 옮기고 꼬리표를 단다. 글의 자리는 옮기지 않는다."""
        issue = self._for_person(issue_id, base_version)
        done = found_items.placed(issue, item, field, tags, related, self.settings)
        if done is None:
            raise PeriodicalNotFound("없는 자료입니다.")
        return self._save(done, owner)

    def confirm(
        self, owner: str, issue_id: str, proposal: str, *, base_version: int, checked: bool
    ) -> Issue:
        """AI 제안을 확인했다는 표시 — `proposal` 은 자리 이름(`lead.meaning`·`proposals.<id>`)."""
        issue = self._for_person(issue_id, base_version)
        done = flow.confirmed(issue, proposal, checked)
        if done is None:
            raise PeriodicalRejected("없는 제안입니다.", "unknown_item")
        return self._save(issue, owner, content=done)

    @property
    def picture_usd(self) -> float | None:
        """표지 그림 한 장의 예상 비용. 그릴 수 없거나 단가를 모르면 None."""
        return self._painter.usd_each if self._painter else None

    def compared(self, issue: Issue) -> tuple[list[compare.Row], int]:
        """(다르거나 견주지 못한 글, 아직 견주지 않은 글의 수)."""
        if not self.settings.compare.enabled or issue.content is None:
            return [], 0
        rows, left = compare.review(issue, self._ground(issue))
        return rows, len(left)

    def confirm_compared(
        self, owner: str, issue_id: str, *, base_version: int, keys: Sequence[str], checked: bool
    ) -> Issue:
        """담당자가 자료를 보고 맞다고 한 글 — 글이나 자료가 바뀌면 확인이 풀린다."""
        issue = self._for_person(issue_id, base_version)
        done = compare.confirmed(issue, self._ground(issue), keys, checked)
        if done is None:
            raise PeriodicalRejected("없는 글입니다. 화면을 새로 고쳐 주십시오.", "unknown_item")
        return self._save(issue, owner, compared=done)

    def confirm_name(
        self, owner: str, issue_id: str, *, base_version: int, key: str, checked: bool
    ) -> Issue:
        """사람 이름으로 보인 말이 이름이 아니라는 확인 — 누가 언제 했는지 호에 남는다."""
        issue = self._for_person(issue_id, base_version)
        done = flow.with_name(issue, key, checked, owner, self.clock())
        if done is None:
            raise PeriodicalRejected("없는 말입니다. 화면을 새로 고쳐 주십시오.", "unknown_item")
        return self._save(done, owner)

    # ── 직접 넣는 자료 ────────────────────────────────────
    async def enter(
        self, owner: str, issue_id: str, entry: found_items.Entry, *, base_version: int
    ) -> tuple[Issue, NewsItem, list[str]]:
        """담당자가 넣은 자료 한 건. 링크는 열지 않고 본문은 요약과 수에만 쓴다. 요약하지 못해도
        자료는 담는다."""
        issue = self._for_person(issue_id, base_version)
        published = found_items.entry_checked(entry, self.settings, issue)
        found_items.entered_before(issue, entry)
        with self._claimed(issue_id):
            spending, notices, state = self._allowed(issue), [], ""
            spending.paid = self.records.payer(issue_id, "entry")
            summary = ItemSummary(summary="")
            if entry.text.strip():
                item = FoundItem(
                    source="entered",
                    lane=entry.lane,
                    title=entry.title.strip(),
                    outlet=entry.outlet.strip(),
                    published=published,
                    url=entry.url.strip(),
                    text=entry.text,
                )
                try:
                    summary = (await self._summaries([item], spending))[0] or summary
                except WriterFailed:
                    pass
                if summary.summary and self._comparer:
                    said, state = await self._same_as_body(item, summary.summary, spending)
                    summary = replace(summary, summary=said)
                    if state == "unknown":
                        notices.append("요약을 본문과 견주지 못했습니다. 확인해 주십시오.")
                if not summary.summary:
                    notices.append("요약하지 못했습니다. 제목과 본문의 수만 담았습니다.")
                if spending.reached:
                    notices.append(costs.CAP.format(most=self.settings.schedule.max_cost_usd))
            else:
                notices.append("참고 본문이 없어 이 소식을 바탕으로 한 글에는 수를 쓸 수 없습니다.")
            done, added, told = found_items.entered(
                issue, entry, summary.summary, summary.field, self.settings
            )
            notices += told
            if added.outside:
                notices.append("조사 기간 밖의 자료입니다. 마지막 쪽에 밝힙니다.")
            marks = compare.with_summary(done, added, state)
            saved = self._save(done, owner, compared=marks, **_cost(done, spending))
        return saved, added, notices

    def retitle(
        self, owner: str, issue_id: str, item: str, title: str, *, base_version: int
    ) -> Issue:
        """출처 제목에서 사람 이름과 직함을 뺀다 — 마지막 쪽에 찍히지 않게."""
        done = found_items.retitled(
            self._for_person(issue_id, base_version), item, title, self.settings
        )
        if done is None:
            raise PeriodicalNotFound("없는 자료입니다.")
        return self._save(done, owner)

    def remove_entry(self, owner: str, issue_id: str, item: str, *, base_version: int) -> Issue:
        done = found_items.without_entry(self._for_person(issue_id, base_version), item)
        if done is None:
            raise PeriodicalNotFound("직접 넣은 자료가 아닙니다.")
        return self._save(done, owner)

    # ── 연구 칸 ───────────────────────────────────────────
    def has_studies(self, issue: Issue) -> bool:
        return self._studies is not None and fields.by_ai(issue)

    def _board(self, issue: Issue) -> StudyBoard:
        if self._studies is None or not fields.by_ai(issue):
            raise PeriodicalRejected(NO_STUDIES, "layout")
        return self._studies

    def seats(self, issue: Issue) -> list[SeatView]:
        """자리마다의 후보 — 담당자만 본다."""
        return self._board(issue).view(issue)

    def pick_studies(self, issue_id: str, slot: str, picks: Sequence[str]) -> Issue:
        """담당자가 고른 연구. 빈 것은 그 칸을 뺀다는 뜻이다. 글은 [글 쓰기] 때 들어간다."""
        issue = self._editable(issue_id)
        board = self._board(issue)
        with self._claimed(issue_id):
            try:
                board.pick(issue, slot, picks)
            except StudyRejected as e:
                raise PeriodicalRejected(str(e), e.code) from None
        return issue

    def pick_first_studies(self, issue_id: str) -> dict[str, int]:
        """자리마다 규칙의 맨 앞 것 — 사람이 고르지 않는 시험 도구에서만 부른다."""
        issue = self._editable(issue_id)
        with self._claimed(issue_id):
            return self._board(issue).pick_first(issue)

    def _meaning(self, issue: Issue) -> ImpliedBoard:
        if self._implied is None or not fields.by_ai(issue):
            raise PeriodicalRejected(NO_IMPLIED, "layout")
        return self._implied

    def implied(self, issue: Issue) -> ImpliedView | None:
        """시사점 후보 — 담당자만 본다. 주간이거나 아직 찾지 않았으면 None."""
        return self._meaning(issue).view(issue)

    def pick_implied(
        self, owner: str, issue_id: str, *, base_version: int, picks: Sequence[str]
    ) -> Issue:
        """담당자가 고른 시사점을 쪽에 넣는다. 하나씩 확인해야 확정할 수 있다."""
        issue = self._for_person(issue_id, base_version)
        try:
            content = self._meaning(issue).picked(issue, picks)
        except StudyRejected as e:
            raise PeriodicalRejected(str(e), e.code) from None
        saved = self._save(issue, owner, content=content)
        self.records.wrote(issue, saved, "implied")  # 고르기만 했다 — 글은 AI 의 것이다
        return saved

    def pick_first_implied(self, owner: str, issue_id: str) -> int:
        """규칙의 맨 앞 시사점 — 시험 도구에서만 부른다. 넣은 수(모자라면 0)."""
        issue = self._editable(issue_id)
        if picks := self._meaning(issue).first(issue):
            self.pick_implied(owner, issue_id, base_version=issue.version, picks=picks)
        return len(picks)

    # ── 확정 ─────────────────────────────────────────────
    def advice(self, issue: Issue) -> list[str]:
        """막지 않고 알리는 것 — 글을 보아 아는 것에, 달라진 재료와 견주기가 꺼진 것을 더한다."""
        out = month.changed_text(issue, self.changed_weeks(issue))
        if issue.kind == "monthly" and issue.content is not None and self._comparer is None:
            out.append(flow.NOT_COMPARED)
        return out + flow.advice(issue, self.settings)

    async def check(self, issue_id: str) -> Checked:
        """확정하기 전에 볼 것 모두 — 저장하지 않는다."""
        issue = self.store.get(issue_id)
        overflows, advice = (), self.advice(issue)
        if issue.content is not None:
            sheet, _ = self._sheet(issue)
            overflows = (await self._printed(issue)).overflows
            advice += flow.missing_glyphs(
                sheet, await asyncio.to_thread(self._pages.missing, sheet)
            )
        return Checked(flow.fix_problems(issue, self.settings, overflows), advice)

    async def fix(self, owner: str, issue_id: str, *, base_version: int) -> Issue:
        """확정 = 발행. 문제가 하나라도 있으면 `CannotFix` 이고 호수를 쓰지 않는다."""
        issue = self._for_person(issue_id, base_version)
        with self._claimed(issue_id):
            if issue.version != self.store.get(issue_id).version:
                raise PeriodicalConflict(BUSY)
            if found := flow.fix_problems(issue, self.settings):
                raise CannotFix(found)
            if found := flow.overflow_problems(issue, (await self._printed(issue)).overflows):
                raise CannotFix(found)
            now = self.clock()
            issue = issue.model_copy(
                update={
                    "number": self.store.reserve_number(issue_id, issue.kind),
                    "fixed_at": now,
                    "updated_at": now,
                    "updated_by": owner,
                }
            )
            printed = await self._printed(issue)  # 호수가 찍힌 것
            if found := flow.overflow_problems(issue, printed.overflows):
                raise CannotFix(found)
            fixed = self.store.fix(issue, printed.pdf, base_version=base_version)
        logger.info("periodical.fixed issue=%s edition=%d", issue_id, fixed.edition)
        return fixed

    def reopen(self, owner: str, issue_id: str, *, base_version: int) -> Issue:
        """다음 판을 고치기 시작한다. 확정본은 그대로 보인다."""
        issue = self._opened(issue_id)
        if issue.status != "fixed":
            raise PeriodicalRejected(flow.NOT_FIXED, "not_fixed")
        if issue.version != base_version:
            raise PeriodicalConflict("그사이 다른 곳에서 고쳤습니다. 화면을 새로 고쳐 주십시오.")
        return self._save(flow.reopened(issue), owner)

    # ── 출력 ─────────────────────────────────────────────
    def cover_image(self, issue: Issue, name: str = "") -> bytes:
        name = name or issue.cover.image or DEFAULT_COVER
        if name == DEFAULT_COVER:
            return self._default_covers[issue.kind]
        return self.store.image(issue.id, name)

    def _sheet(self, issue: Issue) -> tuple[PeriodicalSheet, bytes]:
        return layout.sheet(issue, self.settings), self.cover_image(issue)

    async def html(self, issue: Issue) -> str:
        return await asyncio.to_thread(self._pages.html, *self._sheet(issue))

    async def _printed(self, issue: Issue) -> Printed:
        return await self._printer.pdf(await self.html(issue))

    async def pdf(self, issue: Issue) -> bytes:
        """확정본은 확정한 때의 파일, 고치는 중인 호는 지금 찍는다."""
        if issue.status == "fixed":
            return self.store.pdf(issue.id, issue.edition)
        return (await self._printed(issue)).pdf

    async def hwpx(self, issue: Issue) -> bytes:
        return await asyncio.to_thread(self._hwpx.render, *self._sheet(issue))

    async def aclose(self) -> None:
        """자료원의 연결을 닫는다 — API 가 꺼질 때와, 한 번 돌고 끝나는 예약 실행이 부른다."""
        for source in self.sources.values():
            if close := getattr(source, "aclose", None):
                try:
                    await close()
                except Exception as e:  # 하나가 닫히지 않아도 나머지는 닫는다
                    logger.warning(
                        "periodical.close source=%s kind=%s", source.id, type(e).__name__
                    )

    # ── 뒤에서 도는 일 ────────────────────────────────────
    def _claimed(self, issue_id: str) -> _Held:
        claim = self.store.claim(issue_id)
        if claim is None:
            raise PeriodicalBusy
        return _Held(claim)

    def _ready(self, issue: Issue, step: Step) -> None:
        """시작하기 전에 거절할 것."""
        monthly = issue.kind == "monthly"
        if step.kind == "plan" and not monthly:
            raise PeriodicalRejected(WRONG_KIND, "kind")
        if step.kind == "find":
            left = monthly and not step.leave
            if left and any(not w.choice for w in self.week_choices(issue)):
                raise PeriodicalRejected(month.UNDECIDED, "weeks")
            return
        if not issue.picks:
            raise PeriodicalRejected(flow.NO_PICKS, "no_picks")
        if step.kind == "compare":
            if self._comparer is None:
                raise PeriodicalRejected(COMPARE_OFF, "compare_off")
            if issue.content is None:
                raise PeriodicalRejected("아직 글을 쓰지 않았습니다.", "no_content")
        if step.kind == "write":
            if fields.by_field(issue.layout) and not fields.by_ai(issue):
                raise PeriodicalRejected(NOT_BY_AI, "layout")
            plan = issue.plan
            if monthly and not (plan and plan.picks and plan.topic):
                raise PeriodicalRejected("먼저 이달의 핵심과 심층 주제를 골라 주십시오.", "no_plan")
            if step.fill:
                self._can_fill(issue, step)
            elif not step.replace and texts.person_wrote(issue.content):
                raise PeriodicalRejected(
                    HAND_WRITTEN if monthly else f"{HAND_WRITTEN} {LINES_STAY}", "hand_written"
                )
        if step.kind in ("studies", "study_text", "implied"):
            board = self._board(issue)
            try:
                if step.kind == "implied":
                    self._meaning(issue).ready(issue)
                elif step.kind == "studies":
                    board.ready(issue, step.slot, step.query, step.replace)
                else:
                    board.ready_to_tell(issue, step.slot)
            except StudyRejected as e:
                raise PeriodicalRejected(str(e), e.code) from None
        if step.kind == "paint":
            if self._painter is None:
                raise PeriodicalRejected(PAINT_FAILED, "no_painter")
            if not issue.cover.topic:
                raise PeriodicalRejected(flow.NO_TOPIC, "no_topic")
            if not flow.pictures_left(issue, self.settings):
                most = self.settings.cover.max_images
                raise PeriodicalRejected(flow.NO_PICTURES_LEFT.format(max=most), "no_pictures")

    def _can_fill(self, issue: Issue, step: Step) -> None:
        content = self._monthly(issue).content
        if not flow.to_write(issue, self.settings):
            raise PeriodicalRejected(ALL_WRITTEN, "nothing_left")
        changed = parts.other_topic(content, issue.plan)
        if changed and texts.person_wrote(content) and not step.replace:
            raise PeriodicalRejected(DEEP_AGAIN, "hand_written")

    def _allowed(self, issue: Issue) -> Spending:
        """지금부터 쓸 수 있는 돈 — 호 하나에 든 것 모두(그림도)가 상한을 넘지 않게."""
        return Spending(costs.left(self.records.cost(issue), self.settings))

    def _begin(self, issue_id: str, step: Step) -> tuple[PeriodicalJob, RunClaim]:
        self.progress(issue_id)  # 끊긴 일을 정리한다
        issue = self._editable(issue_id)
        self._ready(issue, step)
        if self._allowed(issue).reached:
            most = self.settings.schedule.max_cost_usd
            raise PeriodicalRejected(costs.CAP.format(most=most), "cost_cap")
        claim = self.store.claim(issue_id)
        if claim is None:
            raise PeriodicalBusy
        now = self.clock()
        job = PeriodicalJob(
            id=self._new_token(JOB_ID_BYTES), kind=step.kind, started_at=now, updated_at=now
        )
        try:
            self.store.save_job(issue_id, job)
        except BaseException:
            claim.release()
            raise
        return job, claim

    def start(self, owner: str, issue_id: str, step: Step) -> PeriodicalJob:
        """뒤에서 시작하고 바로 돌아온다."""
        if self._runner.is_running(_key(issue_id)):
            raise PeriodicalBusy
        job, claim = self._begin(issue_id, step)
        spending = self._allowed(self.store.get(issue_id))
        self._claims[issue_id] = claim
        try:
            self._runner.submit(
                _key(issue_id), self._execute(owner, issue_id, step, job, claim, spending)
            )
        except BaseException:
            claim.release()
            raise
        return job

    async def do(
        self,
        owner: str,
        issue_id: str,
        step: Step,
        *,
        spending: Spending | None = None,
        failed: Callable[[FailWhy], None] = lambda _why: None,
    ) -> PeriodicalJob:
        """끝날 때까지 기다린다 — 예약 실행이 같은 걸음을 차례로 밟는다. 끝내지 못하면 까닭의
        갈래를 `failed` 로 알린다."""
        job, claim = self._begin(issue_id, step)
        spending = spending or self._allowed(self.store.get(issue_id))
        return await self._execute(owner, issue_id, step, job, claim, spending, failed)

    def progress(self, issue_id: str) -> PeriodicalJob | None:
        job = self.store.job(issue_id)
        if job is None or job.status not in ACTIVE_JOB:
            return job
        if not self._runner.is_running(_key(issue_id)) and (
            claim := self._claims.pop(issue_id, None)
        ):
            claim.release()  # 시작하기도 전에 취소된 일은 스스로 놓지 못한다
        if self.store.alive(issue_id):
            return job
        job = self.store.job(issue_id) or job  # 그사이 끝났을 수 있다
        if job.status not in ACTIVE_JOB:
            return job
        stopped = job.status == "stopping"
        job = job.model_copy(
            update={
                "status": "stopped" if stopped else "interrupted",
                "message": STOPPED if stopped else INTERRUPTED,
                "updated_at": self.clock(),
            }
        )
        if self.store.get(issue_id).format <= FORMAT:  # 더 새 버전의 호는 보이기만 한다
            self.store.save_job(issue_id, job)
        return job

    def stop(self, issue_id: str) -> PeriodicalJob | None:
        job = self.progress(issue_id)
        if job is None or job.status not in ACTIVE_JOB:
            return job
        job = job.model_copy(update={"status": "stopping", "updated_at": self.clock()})
        self.store.save_job(issue_id, job)
        self._runner.cancel(_key(issue_id))
        return job

    async def _execute(
        self,
        owner: str,
        issue_id: str,
        step: Step,
        job: PeriodicalJob,
        claim: RunClaim,
        spending: Spending,
        failed: Callable[[FailWhy], None] = lambda _why: None,
    ) -> PeriodicalJob:
        run = _Run(self, issue_id, job, spending)
        before = Spending(None, spending.spent_usd, spending.unpriced)
        spending.paid = self.records.payer(issue_id, step.kind)
        first: Issue | None = None
        steps: dict[JobKind, Callable[[str, Issue, Step, _Run], Awaitable[str]]] = {
            "find": self._find,
            "plan": self._plan,
            "write": self._write,
            "topics": self._topics,
            "paint": self._paint,
            "compare": self._compare,
            "studies": self._find_studies,
            "study_text": self._tell_studies,
            "implied": self._find_implied,
        }
        status: JobStatus = "failed"
        message = FAILED
        estimated = spending.estimated
        try:
            issue = first = self._editable(issue_id)
            # 어느 모양의 호든 — 오지 않는 답을 끝없이 기다리면 그 호를 아무도 고치지 못한다
            async with asyncio.timeout(self.settings.schedule.limit_minutes * 60):
                message = await steps[step.kind](owner, issue, step, run)
            status = "done"
        except (WriterFailed, PainterFailed, PeriodicalRejected) as e:
            if isinstance(e, PeriodicalRejected):
                message = str(e)
            else:
                message = _shown(e, PAINT_FAILED if isinstance(e, PainterFailed) else FAILED)
            failed(why_failed(e))
            logger.warning("periodical.failed step=%s kind=%s", step.kind, type(e).__name__)
        except asyncio.CancelledError:
            status = "stopped" if run.stopping() else "interrupted"
            message = STOPPED if status == "stopped" else INTERRUPTED
            raise
        except TimeoutError as e:
            failed(why_failed(e))
            message = TOO_LONG.format(n=round(self.settings.schedule.limit_minutes))
            logger.warning("periodical.too_long step=%s", step.kind)
        except (
            Exception
        ) as e:  # 뒤에서 도는 일이 까닭 없이 사라지지 않게. 글에는 내용이 있을 수 있다
            failed(why_failed(e))
            logger.error("periodical.crashed step=%s kind=%s", step.kind, type(e).__name__)
        finally:
            try:
                self._keep_cost(owner, issue_id, spending, before)
                if n := spending.estimated - estimated:
                    run.notices.append(f"AI 비용 가운데 {n}번은 어림한 값입니다.")
                run.note(status=status, message=message)
                self.records.ran(
                    first, self.store.get(issue_id), run.job, spending.spent_usd - before.spent_usd
                )
            except (PeriodicalUnreadable, PeriodicalConflict, PeriodicalNotFound) as e:
                failed(why_failed(e))
                logger.error("periodical.unsaved step=%s kind=%s", step.kind, type(e).__name__)
            finally:
                self._claims.pop(issue_id, None)
                claim.release()
        return run.job

    def _keep_cost(self, owner: str, issue_id: str, now: Spending, before: Spending) -> None:
        used = Spending(None, now.spent_usd - before.spent_usd, now.unpriced - before.unpriced)
        if used.spent_usd or used.unpriced:
            issue = self.store.get(issue_id)
            self._save(issue, owner, **_cost(issue, used))

    # ── 자료 찾기 ─────────────────────────────────────────
    async def _find(self, owner: str, issue: Issue, step: Step, run: _Run) -> str:
        items: list[NewsItem] = []
        lanes: list[LaneResult] = []
        choices: list[WeekChoice] = []
        update: dict[str, Any] = {}
        wanted: list[tuple[Period, periods.Span]] = [(issue.period, issue.period)]
        if issue.kind == "monthly":
            weeks = self.fixed_weeks(issue.period)
            items, lanes, made = month.collect(
                list(weeks.values()), issue.period, found_items.sameness(self.settings)
            )
            choices = month.choices(issue, weeks)
            # 그사이 확정이 풀릴 수는 없지만 늘 수는 있다
            if not step.leave and any(not w.choice for w in choices):
                raise PeriodicalRejected(month.UNDECIDED, "weeks")
            looked = [w.model_copy(update={"looked": w.choice == "find"}) for w in choices]
            update |= {"made_from": made, "weeks": looked}
            if not step.more:
                find = {w.start for w in choices if w.choice == "find"}
                spans = periods.weeks_of(issue.period)
                wanted = [(w.whole, w) for w in spans if w.start in find]
        collected = len(items)
        answered: set[date] = set()  # 자료원이 하나라도 답한 날들의 끝
        for period, span in wanted:
            new, found = await self._search(issue, period, span, items, run, step.seen)
            if any(set(x.asked) - {f.source for f in x.failed} for x in found):
                answered.add(span.end)
            items += new
            lanes = month.add_lanes(lanes, found)
        keep = set(issue.picks) if issue.kind == "weekly" else texts.cited_items(issue.content)
        done = found_items.joined(
            issue, items, lanes, self.clock(), found_items.sameness(self.settings), keep
        )
        have = {i.id for i in done.items}
        picks = [p for p in issue.picks if p in have]
        if issue.kind == "monthly":
            picks = month.picks(done, issue, collected, len(items), choices, self.settings)
            update["compared"] = compare.carried(done, weeks.values())
        update["picks"] = picks or flow.default_picks(done, self.settings)
        if issue.as_of:
            made_of = {m.issue for m in update.get("made_from", ())}
            update["as_of"] = self._as_of_now(issue, answered, made_of)
        if issue.lead not in have:
            update["lead"] = ""
        if own := fields.written_fields(self.settings, done):
            ids = [f.id for f in own]
            done = done.model_copy(
                update={"items": choice.into_fields(done.items, self.settings, ids)}
            )
            update["picks"] = picks or flow.default_picks(done, self.settings)
        saved = self._save(done, owner, **update)
        run.notices += self._lane_notices(saved.lanes)
        return f"자료 {len(saved.items)}건을 모았습니다." if saved.items else NOTHING_FOUND

    def _as_of_now(self, issue: Issue, answered: set[date], made_of: set[str]) -> str:
        """자료를 모은 뒤의 기준 시각. 달이 끝난 뒤에는 마지막 주까지 모았을 때만 지운다 — 그 주를
        새로 찾아 답을 받았거나, 그 주의 확정한 주간호를 썼을 때."""
        if not periods.ended(issue.period, self.today()):
            return self.clock() if answered else issue.as_of
        weeks = month.week_ids(issue.period)
        last = {name for name, w in weeks.items() if w.end == issue.period.end}
        return "" if issue.period.end in answered or last & made_of else issue.as_of

    async def _search(
        self,
        issue: Issue,
        period: Period,
        span: periods.Span,
        have: Sequence[NewsItem],
        run: _Run,
        seen: list[tuple[FoundItem, bool]] | None = None,
    ) -> tuple[list[NewsItem], list[LaneResult]]:
        """`period` 를 묻고 `span` 안의 것만 담는다 — 달의 첫 주와 마지막 주는 한 주보다 짧다."""
        cfg = self.settings
        own = fields.written_fields(cfg, issue)
        asks = [
            (lane.id, source)
            for lane in cfg.lanes
            for source in self.sources.values()
            if lane.id in source.lanes
        ]
        run.note(message="자료를 찾고 있습니다.", done=0, total=len(asks))
        finished = 0

        async def ask(lane: str, source: PeriodicalSourcePort) -> SourceFind:
            nonlocal finished
            found = await self._asked(lane, source, period)
            finished += 1
            run.note(done=finished)
            return found

        answers = await asyncio.gather(*(ask(lane, source) for lane, source in asks))
        finds: dict[str, list[SourceFind]] = {}
        for (lane, _), found in zip(asks, answers, strict=True):
            finds.setdefault(lane, []).append(found)
        chosen, lanes = found_items.choose(finds, span, cfg)
        alike = found_items.sameness(cfg)
        old = [*have, *(i for i in issue.items if i.summary)]
        chosen = [c for c in chosen if not any(alike.same(h, c.item) for h in have)]
        known = {
            n: twin
            for n, c in enumerate(chosen)
            if (twin := next((o for o in old if found_items.same_page(o, c.item)), None))
        }
        run.notices += found_items.look_alikes([*have, *(c.item for c in chosen)], alike)
        told = {
            n: related
            for n, c in enumerate(chosen)
            for item, related in seen or ()
            if n not in known and found_items.same_page(item, c.item)
        }
        unread = [n for n in range(len(chosen)) if n not in known and n not in told]
        most = cfg.monthly.summarize if issue.kind == "monthly" else 0
        fresh = choice.to_summarize(chosen, unread, cfg, most, [f.id for f in own])
        if later := sum(bool(chosen[n].item.text.strip()) for n in unread) - len(fresh):
            run.notices.append(
                f"{later}건은 요약하지 않고 제목만 보입니다. 고르면 글을 쓸 때 요약합니다."
            )
        run.note(message="찾은 자료를 요약하고 있습니다.", done=0, total=len(fresh))
        summaries: dict[int, ItemSummary | None] = {}
        size = cfg.find.summary_batch
        for at in range(0, len(fresh), size):
            batch = fresh[at : at + size]
            try:
                got = await self._summaries([chosen[n].item for n in batch], run.spending, own)
            except WriterFailed as e:
                run.notices.append(_shown(e, NOT_SUMMARIZED))
                got = [None] * len(batch)
            summaries |= dict(zip(batch, got, strict=True))
            run.note(done=at + len(batch))
        out, unrelated = [], 0
        for n, c in enumerate(chosen):
            if twin := known.get(n):
                out.append(found_items.news_item(c, twin.summary, twin.field, cfg))
                continue
            said = summaries.get(n)
            related = told.get(n, said is None or said.related)
            if seen is not None and n not in told:
                seen.append((c.item, related))
            if not related:
                unrelated += 1
                continue
            given = c.item.field if not own or c.item.field in {f.id for f in own} else ""
            field_id = given or (
                said.field if said else choice.guess_field(c.item.title, c.item.text, cfg)
            )
            item = found_items.news_item(c, said.summary if said else "", field_id, cfg)
            if own and not given and c.item.field in cfg.field_pages.tags:
                item = item.model_copy(update={"tags": [c.item.field]})
            out.append(item)
        if unrelated:
            run.notices.append(f"철도 연구와 관련이 없어 보이는 {unrelated}건은 뺐습니다.")
        return out, lanes

    async def _asked(self, lane: str, source: PeriodicalSourcePort, period: Period) -> SourceFind:
        try:
            # 자료원이 제 시간에 받은 데까지 돌려줄 틈을 둔다. 여기서 끊으면 받은 것이 사라진다
            async with asyncio.timeout(self.settings.find.seconds_per_source + SOURCE_GRACE):
                return await source.find(lane, period, self.settings.fields)
        except TimeoutError:
            reason = "timeout"
        except Exception as e:  # 한 자료원의 잘못이 다른 자료원을 막지 않게
            logger.warning("periodical.source source=%s kind=%s", source.id, type(e).__name__)
            reason = "bad_answer"
        return SourceFind(
            asked=[source.id], failed=[SourceFailure(source=source.id, reason=reason)]
        )

    async def _summaries(
        self, items: Sequence[FoundItem], spending: Spending, own: Sequence[FieldSpec] = ()
    ) -> list[ItemSummary | None]:
        """AI 요약 — 자료에 없는 말이 든 요약은 비운다. `own` 은 이 호의 분야(설정과 다를 때)."""
        among = {"fields": own} if own else {}
        got = await self._writer.summarize(items, spending=spending, **among)
        if len(got) != len(items):
            raise WriterFailed("요약을 받지 못했습니다.")
        known = {f.id for f in own or self.settings.fields}
        limit = self.settings.text.sentence_chars * 2
        return [
            None
            if said is None
            else ItemSummary(
                summary=texts.summary_or_blank(
                    said.summary,
                    item.title,
                    item.outlet,
                    item.text,
                    limit,
                    self.settings.text.copied_chars,
                ),
                field=said.field if said.field in known else "",
                related=said.related,
            )
            for item, said in zip(items, got, strict=True)
        ]

    def _lane_notices(self, lanes: Sequence[LaneResult]) -> list[str]:
        labels = {s.id: s.label for s in self.settings.sources}
        failed = dict.fromkeys(labels.get(f.source, f.source) for r in lanes for f in r.failed)
        capped = dict.fromkeys(labels.get(s, s) for r in lanes for s in r.capped)
        out = [f"{name}: 자료를 확인하지 못했습니다." for name in failed]
        out += [f"{name}: 자료가 많아 앞의 것만 받았습니다." for name in capped]
        if no_date := sum(r.no_date for r in lanes):
            out.append(f"발행일을 다 알 수 없는 {no_date}건은 뺐습니다. 직접 넣을 수 있습니다.")
        if over := sum(r.over for r in lanes):
            out.append(f"상한을 넘어 분야 검색어에 적게 걸린 {over}건은 뺐습니다.")
        return out

    # ── 쓰기 ─────────────────────────────────────────────
    async def _plan(self, owner: str, issue: Issue, _step: Step, run: _Run) -> str:
        cfg = self.settings.monthly
        run.note(message="이달의 핵심과 심층 주제를 고르고 있습니다.")
        news = {x.id for x in self.settings.lanes if x.reprinted}
        issue = self._with_leads(issue)
        got = await self._writer.plan(
            issue.period,
            flow.picked(issue),
            highlights=cfg.highlights,
            topics=cfg.topics,
            spending=run.spending,
        )
        plan = texts.usable_plan(got, self._ground(issue), self.settings)
        plan = parts.topics_in_order(plan, {i.id: i for i in issue.items}, news)
        if not plan.highlights or not plan.topics:
            raise WriterFailed("쓸 수 있는 후보를 받지 못했습니다. 다시 눌러 주십시오.")
        plan = parts.with_first_topic(parts.weighed(plan, flow.picked(issue), news, cfg.big_words))
        picks = parts.default_picks(plan, cfg.highlights)
        plan = plan.model_copy(update={"picks": picks})
        self._save(issue, owner, plan=plan)
        return "핵심과 심층 주제의 후보를 만들었습니다."

    def _with_leads(self, issue: Issue) -> Issue:
        """새로 찾은 주의 가장 큰 소식도 주간호의 핵심 기사처럼 지킨다."""
        if issue.kind != "monthly":
            return issue
        news = {x.id for x in self.settings.lanes if x.reprinted}
        big = self.settings.monthly.big_words
        items = sizes.with_leads(issue.period, issue.items, issue.picks, issue.weeks, news, big)
        return issue.model_copy(update={"items": items})

    async def _write(self, owner: str, issue: Issue, step: Step, run: _Run) -> str:
        issue = self._with_leads(issue)
        items = flow.picked(issue)
        run.note(message="고른 소식을 다시 읽고 있습니다.", total=len(items))
        read = dict(
            zip([i.id for i in items], await asyncio.gather(*map(self._read, items)), strict=True)
        )
        items = await self._summarized(items, read, run)
        before = issue.content
        if texts.person_wrote(before) and not step.fill:
            # 담당자가 [새로 쓰기]를 골랐다 — 고친 글이 든 초안은 따로 남긴다
            self.store.keep_draft(issue.id, base_version=self.store.get(issue.id).version)
        have = before if step.fill and isinstance(before, MonthlyContent) else None
        own_fields = fields.written_fields(self.settings, issue)
        asked = flow.to_write(issue, self.settings) if have is not None else []
        old_marks = issue.compared
        marks: list[Compared] = []
        if self._comparer:
            items, marks = await self._summaries_checked(issue, items, read, run)
        by_id = {i.id: i for i in items}
        issue = issue.model_copy(update={"items": [by_id.get(i.id, i) for i in issue.items]})
        run.note(message="글을 쓰고 있습니다.", done=len(items))
        got = await self._writer.write(
            WriteRequest(
                period=issue.period,
                items=items,
                texts=read,
                lead=issue.lead,
                plan=issue.plan,
                parts=asked,
                have=have,
                fields=own_fields,
                written_on=self.today(),
                tell=run.notices.append,
            ),
            spending=run.spending,
        )
        if got.kind != issue.kind:
            raise WriterFailed(FAILED)
        done, dropped = texts.checked(got, self._ground(issue, read), self.settings)
        if dropped:
            where = flow.left_out(done, (slot for slot, _ in dropped))
            run.notices.append(f"출처로 확인되지 않은 글을 뺐습니다: {where}")
            logger.info("periodical.dropped issue=%s n=%d", issue.id, len(dropped))
        if monthly := isinstance(done, MonthlyContent):
            # 앞 문장을 잃은 글을 견주기 전과 뒤에 — 앞에서 다듬으면 다듬은 글을 견준다
            limit = self.settings.text.sentence_chars
            own = polish.stored(items, self._ground(issue, read), limit)
            done, bare = polish.standing(done, own)
        figures = {h.id: h.figure.measure for h in done.highlights}
        if self._comparer:
            done, issue = await self._matched(done, issue, read, run, marks)
        if monthly:
            done, more = polish.standing(done, own)
            if bare + more:
                run.notices.append(f"본문이 자료로 확인되지 않아 뺀 칸이 {bare + more}곳 있습니다.")
            if parts.empty(done):
                raise WriterFailed("출처로 확인되는 글을 받지 못했습니다. 다시 눌러 주십시오.")
            stayed = [p for p in parts.names_of(done) if p not in asked]
            if have is None:
                done, stayed = self._parts_kept(done, before, run)
        elif not (done.highlights or done.news or done.field_pages):
            raise WriterFailed("출처로 확인되는 글을 받지 못했습니다. 다시 눌러 주십시오.")
        content = texts.trimmed(done, self.settings)
        if isinstance(done, WeeklyContent) and isinstance(content, WeeklyContent):
            if cut := len(done.lead.body) - len(content.lead.body):
                logger.info("periodical.lead_cut issue=%s n=%d", issue.id, cut)
        if isinstance(content, MonthlyContent):
            known = month.event_days(content)
            off = month.misplaced(content, issue, issue.known, known)
            if off:
                run.notices.append(f"흐름표에서 날짜와 주가 맞지 않는 글 {len(off)}곳을 뺐습니다.")
        if isinstance(content, WeeklyContent) and isinstance(issue.content, WeeklyContent):
            content, kept = fit.with_own_lines(content, issue.content)
            if kept:
                run.notices.append(
                    f"‘이번 주 한눈에’에서 직접 고친 {kept}줄은 그대로 두었습니다."
                    " 핵심 기사와 맞는지 확인해 주십시오."
                )
        labels = {f.id: f.label for f in fields.specs(self.settings, issue)}
        words = {i.id: labels[i.field] for i in issue.items if i.field in labels}
        content = relations.word_instead(content, words, read, figures)
        if isinstance(content, MonthlyContent):
            content = polish.openings(relations.month_settled(content, read))
            if have is not None:  # 이미 쓴 글은 위의 손질을 지나지 않는다
                content = parts.joined(have, content, asked)
                stayed += parts.halves(have)
                issue = issue.model_copy(update={"compared": [*issue.compared, *old_marks]})
        else:
            big = content.lead.figure.measure.text
            content = relations.settled(content, read)
            if big and not content.lead.figure.measure.value:
                run.notices.append(
                    f"핵심 기사의 큰 숫자({big})가 무엇인지 말하는 글이 없어 그 칸을 비웠습니다."
                )
        if own_fields:
            content = self._by_field(content, issue, before, run)
        content = self._placed(content, issue, content)
        run.note(message="쪽에 맞는지 재고 있습니다.")
        done_issue, told = await fitted(
            issue.model_copy(update={"content": content}),
            self._printed,
            self.settings.first_lanes,
            self.settings.weekly.lead_lines,
        )
        run.notices += told
        if own_fields:  # 쪽에 맞추느라 내린 글을 가리키지 않게
            seen = writing.seen_elsewhere(
                done_issue.content, done_issue.known, set(done_issue.picks)
            )
            done_issue = done_issue.model_copy(update={"content": seen})
        if isinstance(done_issue.content, MonthlyContent):
            last = polish.openings(done_issue.content)
            names = parts.fields_of(last)
            down = lowered.carried(issue.lowered, done_issue.lowered, stayed, names)
            done_issue = done_issue.model_copy(update={"content": last, "lowered": down})
            if self._comparer:  # 견준 뒤에 다듬거나 덜어 낸 글
                done_issue = await self._compared_again(done_issue, read, run)
        if bare := spans.missing(done_issue.content, read):
            said = ", ".join(dict.fromkeys(f"{where} {n}({p})" for where, n, p in bare))
            run.notices.append(f"집계 기간 없이 쓴 수가 있습니다. 기간을 적어 주십시오: {said}")
        if bold := plans.missing(done_issue.content, read):
            said = ", ".join(f"{where} ‘{title}’" for where, title in bold)
            run.notices.append(f"계획을 한 일처럼 읽을 수 있는 제목입니다. 확인해 주십시오: {said}")
        if isinstance(done_issue.content, MonthlyContent):
            run.notices += [
                f"{where}: 흐름표에서는 앞으로의 일인데 끝난 일로 읽힙니다."
                f" 확인해 주십시오: “{said}”"
                for where, said in plans.uneven(done_issue.content)
            ]
        run.notices += _doubts(done_issue.content, read)
        by_id = {i.id: i for i in items}
        run.notices += [
            f"{where}: 자료가 앞일로 적은 일입니다. ‘…할 예정이라고 밝혔다’처럼"
            f" 고쳐 주십시오: “{said}”"
            for where, said in changes.mistimed(done_issue.content, read, by_id, issue.period)
        ]
        run.notices += [
            f"자료가 앞일로 적은 날이 이 호의 기간 안입니다. 그대로 되었는지 다시 봐 주십시오:"
            f" ‘{title[:60]}’의 “{said}”"
            for title, said in days.due(items, read, issue.period)
        ]
        # 비용 상한에 닿았으면 이미 쓴 묶음은 남긴다 — 못 쓴 것만 이어 쓸 수 있게
        capped = isinstance(done_issue.content, MonthlyContent) and run.spending.reached
        if flow.nearly_empty(done_issue.content) and not capped and have is None:
            raise WriterFailed(NEARLY_EMPTY.format(MAIN_PARTS[issue.kind]))
        saved = self._save(done_issue, owner)
        run.notices += self.advice(saved)
        return "모자란 묶음을 썼습니다." if have is not None else "글을 썼습니다."

    def _by_field(
        self, content: Content, issue: Issue, before: Content | None, run: _Run
    ) -> Content:
        """분야 쪽의 마지막 손질 — 빠진 분야는 빈 쪽, 다른 쪽에 쓴 소식은 한 줄, 담당자가 고른 연구
        칸은 그대로."""
        content = fields.arranged(content, issue, self.settings)
        content, gone = writing.boxes_kept(content, before)
        if gone:
            run.notices.append(writing.BOXES_GONE.format(names=", ".join(gone)))
        return writing.seen_elsewhere(content, issue.known, set(issue.picks))

    def _parts_kept(
        self, done: MonthlyContent, before: Content | None, run: _Run
    ) -> tuple[MonthlyContent, list[str]]:
        """받지 못했거나 검사에서 모두 빠진 쪽 묶음은 앞에 쓴 글을 그대로 둔다."""
        done, kept, _ = parts.filled(done, before)
        if kept:
            run.notices.append(f"새로 쓰지 못해 앞의 글을 그대로 두었습니다: {', '.join(kept)}")
        return done, kept

    async def _same_as_body(
        self, item: FoundItem, summary: str, spending: Spending
    ) -> tuple[str, str]:
        """직접 넣는 기사 — 넣는 그때에만 본문이 있다. (남길 요약, 상태)."""
        about = item.model_dump(include={"source", "lane", "title", "outlet", "published", "url"})
        entered = NewsItem(id="n1", summary=summary, **about)
        return (await self._comparer.summaries([entered], {"n1": item.text}, spending))["n1"]

    async def _summaries_checked(
        self, issue: Issue, items: list[NewsItem], read: Mapping[str, str], run: _Run
    ) -> tuple[list[NewsItem], list[Compared]]:
        """고른 소식의 요약을 글을 쓰기 전에 본문과 견준다 — (소식들, 견준 표시). 나중에 고친 글은
        이 요약과 견준다. 월간은 주간호에서 이미 견준 요약을 다시 묻지 않는다."""
        monthly = issue.kind == "monthly"
        good = compare.trusted(issue) if monthly else set()
        done = {i.id for i in items if (i.url, compare.summary_key(i.summary)) in good}
        left = [i for i in items if i.id not in done]
        marked = {c.item for c in issue.compared}
        run.note(message="소식의 요약을 본문과 견주고 있습니다.")
        got = await self._comparer.summaries(left, read, run.spending)
        got |= {i.id: (i.summary, "same") for i in items if i.id in done}
        out, marks, emptied = [], [], 0
        for i in items:
            said, state = got.get(i.id, (i.summary, ""))
            emptied += state == "different"
            now = i.model_copy(update={"summary": said})
            out.append(now)
            entered = i.origin == "entered"  # 넣을 때 견주었고 그 표시는 `_matched` 가 잇는다
            if entered and (i.id in marked or not monthly):
                continue
            if state in ("same", "unknown"):
                marks.append(compare.item_mark(now, state))
            elif i.summary and not state:
                marks.append(compare.item_mark(now, "unread"))
        if emptied:
            run.notices.append(f"요약이 본문과 달라 비운 소식이 {emptied}건 있습니다.")
        return out, marks

    async def _matched(
        self,
        content: Content,
        issue: Issue,
        read: Mapping[str, str],
        run: _Run,
        marked: Sequence[Compared],
    ) -> tuple[Content, Issue]:
        """막 쓴 글의 뜻을 자료와 견준다 — (남은 글, 결과를 적은 호)."""
        run.note(message="쓴 글을 자료와 견주고 있습니다.")
        got = await self._comparer.written(content, self._ground(issue, read), run.spending)
        if got.dropped:
            where = flow.left_out(got.content, got.dropped)
            run.notices.append(f"자료와 뜻이 달라 뺀 글이 있습니다: {where}")
        base = self._ground(issue)
        have = [got.results.get(q.key) for q in compare.questions(got.content, base)]
        if unknown := sum(r is not None and r.state == "unknown" for r in have):
            run.notices.append(NOT_COMPARED.format(n=unknown))
        by_hand = {i.id for i in issue.items if i.origin == "entered"}
        marks = [*got.results.values(), *marked, *(c for c in issue.compared if c.item in by_hand)]
        issue = issue.model_copy(update={"content": got.content, "compared": marks})
        issue = issue.model_copy(update={"compared": compare.kept(issue, base, {})})
        unread = [r for r in compare.review(issue, base)[0] if r.result.state == "unread"]
        if unread:
            run.notices.append(NOT_READ.format(n=len(unread)))
        return got.content, issue

    async def _compared_again(self, issue: Issue, read: Mapping[str, str], run: _Run) -> Issue:
        """견준 뒤에 앱이 다듬은 글만 다시 견준다 — 담당자가 [견주기]를 따로 누르지 않게."""
        base, have = self._ground(issue), {c.key for c in issue.compared}
        asked = [q for q in compare.questions(issue.content, base) if q.key not in have]
        new = await self._comparer.ask(asked, self._ground(issue, read), run.spending)
        return issue.model_copy(update={"compared": compare.kept(issue, base, new)})

    async def _compare(self, owner: str, issue: Issue, _step: Step, run: _Run) -> str:
        """확정하기 전 — 아직 견주지 않은 글만 저장된 자료와 견준다. 글은 바꾸지 않는다."""
        base = self._ground(issue)
        asked = compare.to_ask(issue, base)
        run.note(message="고친 글을 자료와 견주고 있습니다.", total=len(asked))
        new = await self._comparer.ask(asked, base, run.spending)
        saved = self._save(issue, owner, compared=compare.kept(issue, base, new))
        look = sum(not r.result.confirmed for r in compare.review(saved, base)[0])
        if not look:
            return "자료와 뜻이 다른 글을 찾지 못했습니다."
        return f"확인할 글이 {look}곳 있습니다."

    async def _summarized(
        self, items: list[NewsItem], read: Mapping[str, str], run: _Run
    ) -> list[NewsItem]:
        """찾을 때 요약하지 않은 소식을 골랐으면 이제 요약한다."""
        late = [i for i in items if not i.summary and read.get(i.id, "").strip()]
        if not late:
            return items
        found = [
            FoundItem(
                source=i.source,
                lane=i.lane,
                title=i.title,
                outlet=i.outlet,
                published=i.published,
                url=i.url,
                text=read[i.id],
            )
            for i in late
        ]
        try:
            got = await self._summaries(found, run.spending)
        except WriterFailed as e:  # 제목과 본문만으로 쓴다
            run.notices.append(str(e))
            return items
        said = {i.id: s for i, s in zip(late, got, strict=True) if s is not None}
        return [
            i.model_copy(
                update={"summary": said[i.id].summary, "field": said[i.id].field or i.field}
            )
            if i.id in said
            else i
            for i in items
        ]

    async def _read(self, item: NewsItem) -> str:
        source = self.sources.get(item.source)
        if source is None:
            return ""
        try:
            async with asyncio.timeout(self.settings.find.seconds_per_source):
                return in_home_names(await source.read(item), self.settings.home_names)
        except Exception as e:  # 요약과 facts 만으로 쓴다
            logger.warning("periodical.read source=%s kind=%s", source.id, type(e).__name__)
            return ""

    # ── 연구 칸의 후보와 글 ───────────────────────────────
    async def _find_studies(self, _owner: str, issue: Issue, step: Step, run: _Run) -> str:
        message, told = await self._board(issue).look(
            issue,
            slot=step.slot,
            query=step.query,
            replace=step.replace,
            read=self._read,
            spending=run.spending,
            note=run.note,
        )
        run.notices += told
        return message

    async def _tell_studies(self, owner: str, issue: Issue, step: Step, run: _Run) -> str:
        """고른 연구의 글을 넣고 쪽에 맞춘다. 사람이 고친 글이 있으면 덜지 않고 알리기만 한다."""
        board = self._board(issue)
        done, read, told = await board.tell(
            issue, slot=step.slot, replace=step.replace, spending=run.spending, note=run.note
        )
        run.notices += told
        done = done.model_copy(update={"content": self._placed(done.content, done)})
        run.note(message="쪽에 맞는지 재고 있습니다.")
        if texts.person_wrote(done.content):
            if flow.overflow_problems(done, (await self._printed(done)).overflows):
                run.notices.append(STUDY_NOT_FIT)
        else:
            old = done.lowered
            done, less = await fitted(
                done, self._printed, self.settings.first_lanes, self.settings.weekly.lead_lines
            )
            run.notices += less
            if isinstance(done.content, MonthlyContent):  # 전에 내린 글도 다시 넣을 수 있게
                rows = lowered.renumbered([*old, *done.lowered])
                done = done.model_copy(update={"lowered": rows})
        if self._comparer:
            done = await self._compared_again(done, read, run)
        saved = self._save(done, owner)
        board.mark_told(saved)
        run.notices += self.advice(saved)
        return "고른 연구의 글을 넣었습니다."

    async def _find_implied(self, _owner: str, issue: Issue, _step: Step, run: _Run) -> str:
        run.note(message="이 호의 문장을 묶어 시사점을 찾고 있습니다.")
        message, told = await self._meaning(issue).find(issue, spending=run.spending)
        run.notices += told
        return message

    # ── 표지 ─────────────────────────────────────────────
    async def _topics(self, owner: str, issue: Issue, _step: Step, run: _Run) -> str:
        cfg = self.settings
        run.note(message="표지 주제를 찾고 있습니다.")
        got = await self._writer.topics(
            issue.period,
            fit.cover_items(issue),
            n=cfg.cover.topics,
            palettes=cfg.palettes,
            spending=run.spending,
        )
        new = texts.usable_topics(got, self._ground(issue), cfg, issue.kind)
        if not new:
            raise WriterFailed("쓸 수 있는 주제를 받지 못했습니다. 다시 눌러 주십시오.")
        old = issue.cover.topics
        kept = [t for t in old if t.id == issue.cover.topic]
        last = max((int(t.id[1:]) for t in old), default=0)
        new = [t.model_copy(update={"id": f"t{last + n}"}) for n, t in enumerate(new, 1)]
        update: dict[str, object] = {"topics": [*kept, *new]}
        if not issue.cover.title or flow.title_suggested(issue.cover):
            # 첫 후보로 초안의 제목을 채운다. 담당자가 골라야 확정된다
            update |= {"title": new[0].title, "subtitle": new[0].subtitle}
        self._save(issue, owner, cover=issue.cover.model_copy(update=update))
        return f"표지 주제 후보 {len(new)}개를 만들었습니다."

    async def _paint(self, owner: str, issue: Issue, _step: Step, run: _Run) -> str:
        cfg = self.settings
        if self._painter is None:
            raise PainterFailed(PAINT_FAILED)
        topic = next(t for t in issue.cover.topics if t.id == issue.cover.topic)
        n = min(cfg.cover.per_round, flow.pictures_left(issue, cfg))
        drawn = 0
        for at in range(n):
            if self._allowed(issue).reached:
                run.notices.append(costs.CAP.format(most=cfg.schedule.max_cost_usd))
                break
            run.note(message="표지 그림을 그리고 있습니다.", done=at, total=n)
            try:
                got = await self._painter.paint(self._brief(issue, topic))
            except PainterFailed as e:
                run.notices.append(_shown(e, NOT_DRAWN))
                if e.cost_usd:
                    run.spending.paid(e.cost_usd)
                    lost = round(issue.cover.lost_usd + e.cost_usd, 6)
                    cover = issue.cover.model_copy(update={"lost_usd": lost})
                    issue = self._save(issue, owner, cover=cover)
                    run.notices.append(PAID_ANYWAY)
                continue
            run.spending.paid(got.cost_usd)
            sha = self.store.put_image(issue.id, got.data)
            image = CoverImage(
                sha=sha,
                topic=topic.id,
                width=got.width,
                height=got.height,
                cost_usd=got.cost_usd,
                notices=list(got.notices),
                created_at=self.clock(),
            )
            issue = self._save(issue, owner, cover=_with_image(issue.cover, image))
            drawn += 1
        if not drawn:
            raise PainterFailed(PAINT_FAILED)
        return f"표지 그림 {drawn}장을 그렸습니다."

    def _brief(self, issue: Issue, topic: CoverTopic) -> CoverBrief:
        items = {i.id: i for i in issue.items}
        cfg = self.settings
        own = cfg.weekly if issue.kind == "weekly" else cfg.monthly
        # 전에 저장한 주제에도 못 그릴 장면이 있을 수 있다. 남는 장면이 없으면 주제 이름만으로
        scenes = [s for s in topic.scenes if drawable(s, cfg.cover.banned_names)]
        told = bool(scenes) or not topic.scenes
        return CoverBrief(
            title=issue.cover.title or topic.title,
            subtitle=issue.cover.subtitle or topic.subtitle,
            reason=topic.reason if told else "",
            summaries=[items[i].summary or items[i].title for i in topic.items if i in items]
            if told
            else [],
            palette=palette_of(cfg.palettes, issue.cover.palette, topic.palette, own.palette),
            variant=issue.cover.drawn + 1,
            scene=scenes[issue.cover.drawn % len(scenes)] if scenes else "",
        )


def _shown(e: Exception, instead: str) -> str:
    """화면에 보일 까닭 — 정해진 우리말 문장만. 예외의 글에는 자료나 답의 조각이 섞일 수 있다."""
    text = str(e)
    return text if len(text) <= 120 and _PLAIN.fullmatch(text) else instead


_PLAIN = re.compile(r"(?:(?:[가-힣 ,·()\[\]]|AI)+(?:니다|십시오)\. ?)+")


class _Held:
    """`with` 로 잡은 호 — 나오면 놓는다."""

    def __init__(self, claim: RunClaim):
        self._claim = claim

    def __enter__(self) -> None:
        return None

    def __exit__(self, *_: object) -> None:
        self._claim.release()


def _key(issue_id: str) -> str:
    return f"periodical:{issue_id}"


def _cost(issue: Issue, used: Spending) -> dict[str, Any]:
    return {
        "text_cost_usd": round(issue.text_cost_usd + used.spent_usd, 6),
        "unpriced_calls": issue.unpriced_calls + used.unpriced,
    }


def _diagrams(content: Content) -> list[Diagram | None]:
    return content.deep.diagrams if isinstance(content, MonthlyContent) else [content.lead.diagram]


def _doubts(content: Content, read: Mapping[str, str]) -> list[str]:
    """자료의 짜임과 다를 수 있는 문장 — 막지 않고 알린다."""
    out = [
        f"{where}: 자료가 까닭으로 잇지 않은 두 일을 ‘{link}’로 이은 것 같습니다."
        f" 확인해 주십시오: “{said}”"
        for where, link, said in relations.unjoined(content, read)
    ]
    out += [
        f"도해: 자료에서는 ‘{name}’의 값이 아닌 것 같습니다({value})."
        " 이름과 값이 바뀌지 않았는지 확인해 주십시오."
        for drawn in _diagrams(content)
        for name, value in pairs.swapped(drawn, read)
    ]
    out += [
        f"{where}: {value}은(는) 달라진 폭이 아니라 앞이나 뒤의 값인 것 같습니다."
        f" 확인해 주십시오: “{said}”"
        for where, said, value in changes.misread(content, read)
    ]
    return out + [
        f"{where}: 자료에서는 누군가의 설명인 글입니다. 누구의 설명인지 적어 주십시오: “{said}”"
        for where, said in relations.unattributed(content, read)
    ]


def _with_image(cover: Cover, image: CoverImage) -> Cover:
    images = [i for i in cover.images if i.sha != image.sha] + [image]
    return cover.model_copy(update={"images": images, "drawn": cover.drawn + 1})
