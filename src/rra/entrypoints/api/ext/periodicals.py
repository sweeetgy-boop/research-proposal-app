"""주간·월간 정기 보고서 REST (ADR 0147, 계약 docs/contracts/periodicals.md) — 서비스는
`PeriodicalDesk`.

읽기 — 로그인한 모두. 관리자가 아니면 찍힌 쪽과 내려받기뿐이다. 확정 전 초안은
`staff_sees_draft` 일 때 직원만 읽는다(남에게는 없는 호와 같은 404)
- GET  /v1/periodicals/about                        만들 수 있는가. 관리자에게는 고를 것들도
- GET  /v1/periodicals                              지난 호 목록(표지 그림 주소)
- GET  /v1/periodicals/{id}?edition=                한 호. edition 을 주면 확정본
- GET  /v1/periodicals/{id}/images/{name} · /pages · /pdf · /hwpx

만들기 — 관리자만. 값이 틀려도 403 이 먼저다(`gated`). AI·검색·그림을 부르는 것은 `/ai/`
아래이고 202 로 바로 돌아온다
- GET  /v1/periodicals/costs                        호마다 든 AI 비용과 이번 달 합계
- GET  /v1/periodicals/periods?kind=                끝난 기간
- POST /v1/periodicals `{kind, day}`
- POST /v1/periodicals/{id}/ai/find|plan|write|topics|cover|compare
- POST /v1/periodicals/{id}/ai/items                직접 넣는 자료 한 건(끝날 때까지 기다린다)
- PUT · DELETE /v1/periodicals/{id}/items/{item}   출처 제목 고치기 · 직접 넣은 자료 빼기
- PUT  /v1/periodicals/{id}/layout · /items/{item}/field   초안의 모양 · 소식의 분야
- PUT  /v1/periodicals/{id}/picks|weeks|plan|cover|content · /proposals · /compared
- GET · PUT /v1/periodicals/{id}/studies            연구 칸의 후보 · 고르기(빈 것은 칸을 뺀다)
- POST /v1/periodicals/{id}/ai/studies|study-text    후보 찾기(검색어를 고쳐서도) · 고른 것의 글
- POST /v1/periodicals/{id}/ai/implied · PUT …/implied  월간의 시사점 후보 찾기 · 두세 개 고르기
- GET  /v1/periodicals/{id}/progress · POST …/stop
- POST /v1/periodicals/{id}/check|fix|reopen        확정 = 발행

응답에는 만든 사람·고친 사람·자료를 넣은 사람이 없다.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import HTTPException, Request, Response
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from rra.application.ports.periodical_print import PrintFailed
from rra.application.ports.periodical_store import (
    PeriodicalConflict,
    PeriodicalNotFound,
    PeriodicalReadOnly,
    PeriodicalUnreadable,
)
from rra.application.services.periodical_desk import (
    CannotFix,
    CoverChange,
    PeriodicalBusy,
    PeriodicalDesk,
    PeriodicalRejected,
    Step,
)
from rra.application.services.periodical_implied import ImpliedView
from rra.application.services.periodical_studies import SeatView, words_of
from rra.domain.models.periodical import (
    DEFAULT_COVER,
    ISSUE_ID,
    Issue,
    IssueLayout,
    PeriodicalJob,
    Strip,
    WeekChoice,
)
from rra.domain.models.periodical_content import Content
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_costs as costs
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_items as found_items
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_lowered as lowered
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_research as research
from rra.domain.rules.periodical_schedule import may_watch
from rra.domain.rules.periodical_text import TextRejected
from rra.entrypoints.api.cancellable import cancel_on_disconnect
from rra.entrypoints.api.context import ADMIN_ONLY, ApiProblem
from rra.entrypoints.api.gated import gated
from rra.entrypoints.views import content_disposition

NEEDS_PROJECTS = False
PREFIXES = ("/v1/periodicals",)
HWPX = "application/hwp+zip"
NOT_FOUND = "없는 호입니다."
PRINT_FAILED = "파일을 만들지 못했습니다. 잠시 뒤 다시 시도해 주십시오."

LOWERED = {
    "news": "분야별 소식",
    "deep.notes": "심층 주제 짧은 글",
    "deep.diagrams": "심층 주제 도해",
    "proposals": "과제 제안",
}

IssueIdIn = Annotated[str, PathParam(pattern=ISSUE_ID)]
Kind = Literal["weekly", "monthly"]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Versioned(_In):
    base_version: int = Field(ge=1, le=10_000_000)


class PeriodicalNewIn(_In):
    kind: Kind
    day: date  # 그 기간에 드는 아무 날


class PeriodicalFindIn(_In):
    more: bool = False


class PeriodicalWriteIn(_In):
    replace: bool = False
    fill: bool = False  # 월간 — 모자란 묶음만


class PeriodicalPicksIn(_Versioned):
    picks: list[str] = Field(max_length=1000)
    lead: str = Field(default="", max_length=10)


class PeriodicalWeekIn(_In):
    start: date
    choice: Literal["", "find", "skip"]


class PeriodicalWeeksIn(_Versioned):
    weeks: list[PeriodicalWeekIn] = Field(max_length=6)


class PeriodicalKeepIn(_Versioned):
    issues: list[Annotated[str, Field(pattern=ISSUE_ID)]] = Field(min_length=1, max_length=6)


class PeriodicalLayoutIn(_Versioned):
    layout: IssueLayout


class PeriodicalFieldIn(_Versioned):
    field: str = Field(max_length=40)
    tags: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=5)
    related: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=5)


class PeriodicalPutBackIn(_Versioned):
    piece: str = Field(max_length=10)


class PeriodicalPlanIn(_Versioned):
    picks: list[str] = Field(max_length=20)
    topic: str = Field(default="", max_length=10)


class PeriodicalCoverIn(_Versioned):
    topic: str | None = Field(default=None, max_length=10)
    title: str | None = Field(default=None, max_length=60)
    subtitle: str | None = Field(default=None, max_length=120)
    image: str | None = Field(default=None, max_length=64)
    palette: str | None = Field(default=None, max_length=40)
    strip: Strip | None = None


class PeriodicalContentIn(_Versioned):
    content: Content


class PeriodicalProposalIn(_Versioned):
    slot: str = Field(max_length=60)
    checked: bool


class PeriodicalComparedIn(_Versioned):
    keys: list[Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]] = Field(
        min_length=1, max_length=500
    )
    checked: bool


class PeriodicalAsOfIn(_Versioned):
    on: bool  # 지금으로 새로 하기 / 지우기


class PeriodicalNameIn(_Versioned):
    key: str = Field(pattern=r"^[0-9a-f]{16}$")
    checked: bool  # 사람 이름이 아니다


class PeriodicalEntryIn(_Versioned):
    url: str = Field(max_length=2000)
    title: str = Field(min_length=1, max_length=1000)
    outlet: str = Field(min_length=1, max_length=300)
    published: str = Field(max_length=60)
    lane: str = Field(max_length=40)
    field: str = Field(default="", max_length=40)
    why: str = Field(default="", max_length=100)
    text: str = Field(default="", max_length=100_000, repr=False)  # 저장하지 않는다
    replace: bool = False  # 같은 주소로 이미 넣은 기사를 바꾼다


class PeriodicalTitleIn(_Versioned):
    title: str = Field(min_length=1, max_length=1000)


class PeriodicalVersionIn(_Versioned):
    pass


Slot = Annotated[str, Field(pattern=r"^$|^(?:lead|fields\.[a-z0-9_]{1,40})\.research$")]
Word = Annotated[str, Field(min_length=1, max_length=60)]


class PeriodicalStudyPicksIn(_In):
    slot: Slot
    picks: list[Annotated[str, Field(pattern=r"^c[1-9]\d{0,5}$")]] = Field(max_length=4)


class PeriodicalStudiesIn(_In):
    slot: Slot = ""  # 비면 아직 찾지 않은 자리 모두
    topic: str = Field(default="", max_length=30)
    ko: list[Word] = Field(default_factory=list, max_length=4)
    en: list[Word] = Field(default_factory=list, max_length=4)
    replace: bool = False


class PeriodicalImpliedIn(_Versioned):
    picks: list[Annotated[str, Field(pattern=r"^i[1-9]$")]] = Field(max_length=3)


class PeriodicalStudyTextIn(_In):
    slot: Slot = ""
    replace: bool = False


# ── 응답 모양 ───────────────────────────────────────────
def _image_url(prefix: str, issue: Issue, name: str) -> str:
    return f"{prefix}/periodicals/{issue.id}/images/{name or DEFAULT_COVER}"


def _head(prefix: str, issue: Issue) -> dict[str, Any]:
    return {
        "id": issue.id,
        "kind": issue.kind,
        "kind_label": periods.KIND_LABELS[issue.kind],
        "period_label": periods.label(issue.period),
        "range_label": layout.range_of(issue),
        "number": issue.number,
        "edition": issue.edition,
        "published": issue.published,
        "status": issue.status,
        "layout": issue.layout,
        "fixed_at": issue.fixed_at,
        "title": issue.cover.title,
        "subtitle": issue.cover.subtitle,
        "cover": _image_url(prefix, issue, issue.cover.image),
    }


def _reader(prefix: str, issue: Issue, desk: Any) -> dict[str, Any]:
    """읽는 사람의 응답 — 종이에 찍힌 글뿐. 후보·고르지 않은 소식·비용은 없다. 확정 전 초안이면
    `status` 가 draft 다."""
    sheet = layout.sheet(issue, desk.settings)
    return {
        **_head(prefix, issue),
        "editable": False,
        "sheet": sheet.model_dump(mode="json"),
        "trust": "untrusted",
    }


def _maker(prefix: str, issue: Issue, desk: Any) -> dict[str, Any]:
    cfg = desk.settings
    spent, unpriced = flow.cost(issue)
    weeks = desk.fixed_weeks(issue.period) if issue.kind == "monthly" else {}
    choices = {w.start: w.choice for w in desk.week_choices(issue)}
    names = month.week_ids(issue.period) if issue.kind == "monthly" else {}
    unfixed = desk.unfixed_weeks(issue.period) if names else set()
    cover = issue.cover.model_dump(mode="json")
    for image in cover["images"]:
        image["url"] = _image_url(prefix, issue, image["sha"])
    job = desk.progress(issue.id)
    changed = desk.changed_weeks(issue)
    slots = layout.slots(issue.content) if issue.content else {}
    rows, left = desk.compared(issue)
    return {
        **_head(prefix, issue),
        "editable": issue.status == "draft",
        "version": issue.version,
        "can_convert": (issue.status == "draft" and not issue.layout and cfg.field_pages.enabled),
        "field_specs": [
            {"id": f.id, "label": f.label, "about": f.about} for f in fields.specs(cfg, issue)
        ],
        "scheduled": flow.scheduled(issue),
        "as_of": periods.as_of_label(issue.as_of) if issue.as_of else "",
        "over": periods.ended(issue.period, desk.today()),
        "steps": [{"key": s.key, "label": s.label, "state": s.state} for s in flow.steps(issue)],
        "lanes": [r.model_dump(mode="json") for r in issue.lanes],
        "items": [
            {
                # 자료의 수(`facts`)는 서버가 글과 견줄 때만 쓴다
                **i.model_dump(mode="json", exclude={"terms", "facts"}),
                "date_label": periods.date_label(i.published),
                "source_line": layout.source_line(i),
            }
            for i in issue.items
        ],
        "studies": [
            {
                **i.model_dump(mode="json", exclude={"terms", "facts", "study"}),
                "date_label": periods.date_label(i.published),
                "source_line": layout.source_line(i),
            }
            for i in issue.studies
        ],
        "picks": issue.picks,
        "lead": issue.lead,
        "weeks": [
            {
                "start": week.start.isoformat(),
                "end": week.end.isoformat(),
                "label": f"{week.name} ({periods.range_label(week)})",
                "issue": name if name in weeks else "",
                "number": weeks[name].number if name in weeks else None,
                "edition": weeks[name].edition if name in weeks else None,
                "state": "fixed" if name in weeks else "draft" if name in unfixed else "none",
                "choice": choices.get(week.start, ""),
            }
            for name, week in names.items()
        ],
        "made_from": [
            {
                **m.model_dump(mode="json", exclude={"kept"}),
                "kept": bool(m.kept),
                "changed": changed.get(m.issue, ""),
            }
            for m in issue.made_from
        ],
        "plan": issue.plan.model_dump(mode="json") if issue.plan else None,
        "cover_work": cover,
        "cover_suggested": flow.title_suggested(issue.cover),
        "pictures_left": flow.pictures_left(issue, cfg),
        "cost": {
            "pictures_usd": spent,
            "pictures": issue.cover.drawn,
            "unpriced_pictures": unpriced,
            "text_usd": issue.text_cost_usd,
            "unpriced_calls": issue.unpriced_calls,
            "total_usd": desk.cost(issue).usd,
            "notice": desk.cost_notice(issue),
        },
        "content": issue.content.model_dump(mode="json") if issue.content else None,
        "slots": slots,
        "to_write": flow.to_write(issue, desk.settings),
        "lowered": [
            {
                "id": x.id,
                "label": slots.get(x.slot, LOWERED.get(x.slot, "")),
                "text": lowered.text_of(x),
            }
            for x in issue.lowered
        ],
        "problems": [p.model_dump() for p in flow.fix_problems(issue, cfg)],
        "compare": {
            "enabled": cfg.compare.enabled,
            "needed": left,
            "rows": [
                {
                    "key": r.key,
                    "slot": r.slot,
                    "label": r.label,
                    "text": r.text,
                    "by": r.by,
                    "state": r.result.state,
                    "found": [f.model_dump() for f in r.result.found],
                    "confirmed": r.result.confirmed,
                    "sources": list(r.sources),
                }
                for r in rows
            ],
        },
        "not_names": [{"label": label, **n.model_dump()} for label, n in flow.cleared_names(issue)],
        "advice": desk.advice(issue),
        "has_studies": desk.has_studies(issue),
        "job": _job(job),
        "trust": "untrusted",
    }


def _seat(view: SeatView) -> dict[str, Any]:
    """연구 칸 한 자리의 후보 — 까닭·장단점·걸리는 점까지. 담당자만 본다."""
    seat = view.seat
    head = {"slot": view.slot, "label": view.label, "searched": bool(seat and seat.at)}
    if seat is None:
        return {**head, "stale": False, "candidates": [], "picks": [], "chosen": False}
    rows = []
    for c in seat.candidates:
        study = c.item.study
        usable, notes = view.notes.get(c.id, (False, ()))
        rows.append(
            {
                "id": c.id,
                "side": study.side if study else "",
                "title": c.item.title,
                "label": research.kind_label(study) if study else "",
                "line": research.said_study(c.item).line,
                "source_line": layout.source_line(c.item),
                "url": c.item.url,
                "summary": c.item.summary,
                "fit": study.fit.model_dump() if study and study.fit else None,
                "usable": usable,
                "notes": list(notes),
                "written": c.id in seat.written,
            }
        )
    return {
        **head,
        "stale": view.stale,
        "query": seat.query.model_dump(),
        "found": seat.found,
        "left_out": seat.left_out,
        "failed": [f.model_dump() for f in seat.failed],
        "candidates": rows,
        "picks": seat.picks,
        "chosen": seat.chosen,
    }


def _implied(view: ImpliedView | None) -> dict[str, Any] | None:
    """시사점 후보 — 사실은 이 호의 문장 그대로다."""
    if view is None:
        return None
    rows = []
    for c in view.found.rows:
        usable, notes = view.notes.get(c.row.id, (False, ()))
        facts = [{"label": f.label, **f.text.model_dump(include={"text", "sources"})}
                 for f in c.row.facts]  # fmt: skip
        own = c.row.model_dump(include={"id", "title", "reading"})
        rows.append(
            {
                **own,
                "facts": facts,
                "reason": c.reason,
                "usable": usable,
                "notes": list(notes),
                "picked": c.row.id in view.picked,
            }
        )
    return {"lead": view.found.lead, "point": view.found.point, "rows": rows}


def _studies(desk: PeriodicalDesk, issue: Issue) -> dict[str, Any]:
    return {
        "seats": [_seat(r) for r in desk.seats(issue)],
        "implied": _implied(desk.implied(issue)),
        "trust": "untrusted",
    }


def _costs(
    board: costs.CostBoard, broken: int, have: set[str], cfg: PeriodicalSettings
) -> dict[str, Any]:
    """호 번호와 금액뿐이다 — 글과 사람은 없다."""
    return {
        "month": f"{board.month.year}년 {board.month.month}월",
        "month_usd": board.month_usd,
        "month_unpriced": board.month_unpriced,
        "before_usd": board.before,
        "before_note": costs.BEFORE_NOTE if board.before else "",
        "unread": broken,
        "cap_usd": cfg.schedule.max_cost_usd,
        "notice_usd": cfg.schedule.notice_cost_usd,
        "issues": [
            {
                "issue": r.issue,
                "exists": r.issue in have,  # 자료가 없어 없앤 빈 호의 비용도 남는다
                "kind_label": periods.KIND_LABELS[periods.period_of_id(r.issue).kind],
                "label": periods.label(periods.period_of_id(r.issue)),
                "usd": r.usd,
                "before_usd": r.before,
                "unpriced": r.unpriced,
                "high": bool(costs.notice(r, cfg)),
                "by_kind": [
                    {"label": costs.KIND_LABELS.get(kind, "그 밖"), "usd": usd}
                    for kind, usd in r.by_kind
                ],
            }
            for r in board.rows
        ],
    }


def _job(job: PeriodicalJob | None) -> dict[str, Any] | None:
    return None if job is None else job.model_dump(mode="json")


def register(app, ctx) -> None:
    desk = ctx.services["periodicals"]
    base = f"{ctx.prefix}/periodicals"

    def with_problems(status: int, text: str, code: str, problems: list) -> JSONResponse:
        found = ctx.problem(status, text, code=code)
        body = json.loads(found.body) | {
            "problems": ctx.clean_data([p.model_dump() for p in problems])
        }
        return JSONResponse(body, status_code=status, media_type=found.media_type)

    @contextlib.contextmanager
    def told() -> Iterator[None]:
        """서비스의 거절 → 응답. 글은 화면에 보이는 말이다."""
        try:
            yield
        except PeriodicalNotFound as e:
            raise ApiProblem(404, str(e) or NOT_FOUND) from None
        except PeriodicalConflict as e:
            raise ApiProblem(409, str(e), code="version_conflict") from None
        except PeriodicalBusy as e:
            raise ApiProblem(409, str(e), code="busy") from None
        except PeriodicalReadOnly as e:
            raise ApiProblem(409, str(e), code="read_only") from None
        except PeriodicalUnreadable as e:
            raise ApiProblem(409, str(e), code="periodical_unreadable") from None
        except PeriodicalRejected as e:
            raise ApiProblem(422, str(e), code=e.code) from None
        except found_items.EntryRejected as e:
            raise ApiProblem(422, str(e), code=e.code) from None
        except PrintFailed as e:
            raise ApiProblem(503, str(e) or PRINT_FAILED, code="print_failed") from None

    def maker(request: Request) -> str:
        """만들기와 작업용 읽기는 관리자만 — 직원은 보기만."""
        if not flow.allows(ctx.require_login(request), "make"):
            raise HTTPException(403, ADMIN_ONLY)
        return ctx.owner_key(request)

    only = gated(app, maker)  # 바꾸는 주소는 모두 이것으로 단다

    def seen(request: Request, issue_id: str, edition: int | None) -> Issue:
        """볼 수 있는 호 — 판을 주지 않으면 만드는 사람에게는 지금 것, 남에게는 가장 새 확정본.
        한 번도 확정하지 않은 초안은 설정이 허락한 직원만 읽는다."""
        who = ctx.require_login(request)
        with told():
            if edition is None:
                issue = desk.get(issue_id)
                if flow.allows(who, "make") or flow.reads_draft(who, issue, desk.settings):
                    return issue
            try:
                return desk.published(issue_id, edition)
            except PeriodicalNotFound:
                # 만들지 않는 사람에게는 초안이 있다는 것도 말하지 않는다 — 없는 호와 같은 말
                raise PeriodicalNotFound(NOT_FOUND) from None

    def view(issue: Issue) -> dict[str, Any]:
        with told():
            return ctx.clean_data(_maker(ctx.prefix, issue, desk))

    # ── 읽기 ─────────────────────────────────────────────
    @app.get(f"{base}/about")
    async def periodical_about(request: Request) -> dict[str, Any]:
        who = ctx.require_login(request)
        cfg = desk.settings
        board = ctx.services.get("periodical_schedule")
        notify: dict[str, Any] = {}  # 없으면 화면이 [초안 알림 받기]를 보이지 않는다
        if board is not None and may_watch(who, cfg):
            with contextlib.suppress(PeriodicalUnreadable):
                notify = {"notify": board.watching(ctx.owner_key(request))}
        if not flow.allows(who, "make"):  # 읽는 사람에게는 만들 때 고를 것들이 없다
            return notify | {"can_make": False}
        return {
            "can_make": True,
            "kinds": [
                {
                    "id": k,
                    "label": label,
                    # 담당자가 고르지 않았을 때의 색 묶음과 머리 띠 자리
                    "palette": getattr(cfg, k).palette,
                    "strip": getattr(cfg, k).strip.model_dump(),
                }
                for k, label in periods.KIND_LABELS.items()
                if k == "weekly" or cfg.monthly.enabled
            ],
            "lanes": [{"id": x.id, "label": x.label} for x in cfg.lanes],
            "fields": [{"id": x.id, "label": x.label} for x in cfg.fields],
            "sources": [
                {"id": s.id, "label": s.label, "enabled": s.id in desk.sources} for s in cfg.sources
            ],
            "palettes": [p.model_dump() for p in cfg.palettes],
            "limits": {
                "cover_title": cfg.cover_title_chars("monthly"),
                "cover_title_weekly": cfg.cover_title_chars("weekly"),
                "cover_subtitle": cfg.text.cover_subtitle_chars,
                "word": cfg.text.word_chars,
                "entry_text": cfg.entry.max_text_chars,
                "pictures": cfg.cover.max_images,
                "pictures_per_round": cfg.cover.per_round,
                **({"picture_usd": each} if (each := desk.picture_usd) else {}),
                "month_highlights": cfg.monthly.highlights,
                "month_proposals": cfg.monthly.proposals,
                "field_others": cfg.field_pages.others,
            },
        }

    @only("GET", f"{base}/periods")
    async def periodical_periods(request: Request, kind: Kind = "weekly") -> dict[str, Any]:
        maker(request)
        with told():
            rows = desk.periods(kind)
        return {
            "periods": [
                {
                    "id": periods.issue_id(p),
                    "start": p.start.isoformat(),
                    "end": p.end.isoformat(),
                    "label": periods.label(p),
                    "range_label": periods.range_label(p),
                    "over": periods.ended(p, desk.today()),
                    "exists": exists,
                }
                for p, exists in rows
            ]
        }

    @only("GET", f"{base}/costs")
    async def periodical_costs() -> dict[str, Any]:
        with told():
            board, broken = desk.cost_board()
            return _costs(board, broken, set(desk.store.ids()), desk.settings)

    @app.get(base)
    async def periodical_list(request: Request) -> dict[str, Any]:
        who = ctx.require_login(request)
        making = flow.allows(who, "make")
        rows: list[dict[str, Any]] = []
        with told():
            for issue_id, issue in desk.issues():
                shown = issue
                if issue is not None and issue.published and issue.status != "fixed":
                    try:
                        shown = desk.published(issue_id)  # 다시 고치는 동안에는 전의 확정본
                    except (PeriodicalUnreadable, PeriodicalNotFound):
                        shown = None  # 이 판만 깨졌다 — 나머지는 보인다
                if issue is None or shown is None:
                    if making:
                        rows.append({"id": issue_id, "unreadable": True})
                    continue
                if not (issue.published or making or flow.reads_draft(who, issue, desk.settings)):
                    continue
                row = _head(ctx.prefix, shown)
                row["edition_url"] = (
                    f"{base}/{issue_id}?edition={shown.edition}" if shown.published else ""
                )
                if making:
                    row["working"] = issue.status == "draft"
                    row["scheduled"] = flow.scheduled(issue)
                rows.append(row)
        return {"issues": ctx.clean_data(rows)}

    @app.get(f"{base}/{{issue_id}}")
    async def periodical_one(
        request: Request, issue_id: IssueIdIn, edition: int | None = None
    ) -> dict[str, Any]:
        issue = seen(request, issue_id, edition)
        if edition is None and flow.allows(ctx.who(request), "make"):
            return view(issue)
        return ctx.clean_data(_reader(ctx.prefix, issue, desk))

    @app.get(f"{base}/{{issue_id}}/images/{{name}}")
    async def periodical_image(request: Request, issue_id: IssueIdIn, name: str) -> Response:
        who = ctx.require_login(request)
        with told():
            issue = desk.get(issue_id)
            if not flow.allows(who, "make"):
                used = set()
                if flow.reads_draft(who, issue, desk.settings):
                    used.add(issue.cover.image or DEFAULT_COVER)
                for n in range(1, issue.published + 1):
                    with contextlib.suppress(PeriodicalUnreadable):  # 깨진 판의 그림만 빠진다
                        used.add(desk.published(issue_id, n).cover.image or DEFAULT_COVER)
                if name not in used:
                    raise PeriodicalNotFound("없는 그림입니다.")
            data = desk.cover_image(issue, name)
        return Response(data, media_type="image/jpeg")

    @app.get(f"{base}/{{issue_id}}/pages")
    async def periodical_pages(
        request: Request, issue_id: IssueIdIn, edition: int | None = None
    ) -> Response:
        issue = seen(request, issue_id, edition)
        with told():
            page = await desk.html(issue)
        # 앱이 만든 온전한 HTML 하나 — 스크립트를 막는 헤더는 보안 미들웨어가 붙인다(PAGES_HEADERS)
        return Response(page, media_type="text/html; charset=utf-8")

    def download(issue: Issue, data: bytes, kind: str, suffix: str) -> Response:
        label = f"{periods.KIND_LABELS[issue.kind]} {periods.label(issue.period)}"
        name = f"{desk.settings.masthead} {label}.{suffix}"
        headers = {"Content-Disposition": content_disposition(name, f"{issue.id}.{suffix}")}
        return Response(data, media_type=kind, headers=headers)

    @app.get(f"{base}/{{issue_id}}/pdf")
    async def periodical_pdf(
        request: Request, issue_id: IssueIdIn, edition: int | None = None
    ) -> Response:
        issue = seen(request, issue_id, edition)
        with told():
            return download(issue, await desk.pdf(issue), "application/pdf", "pdf")

    @app.get(f"{base}/{{issue_id}}/hwpx")
    async def periodical_hwpx(
        request: Request, issue_id: IssueIdIn, edition: int | None = None
    ) -> Response:
        issue = seen(request, issue_id, edition)
        with told():
            return download(issue, await desk.hwpx(issue), HWPX, "hwpx")

    # ── 만들기 ───────────────────────────────────────────
    @only("POST", base, status_code=201)
    async def periodical_open(
        request: Request, response: Response, body: PeriodicalNewIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue, new = desk.open(owner, body.kind, body.day)
        if not new:
            response.status_code = 200
        return view(issue)

    def begin(request: Request, issue_id: str, step: Step) -> dict[str, Any]:
        owner = maker(request)
        with told():
            return {"job": _job(desk.start(owner, issue_id, step))}

    @only("POST", f"{base}/{{issue_id}}/ai/find", status_code=202)
    async def periodical_find(
        request: Request, issue_id: IssueIdIn, body: PeriodicalFindIn
    ) -> dict[str, Any]:
        return begin(request, issue_id, Step("find", more=body.more))

    @only("POST", f"{base}/{{issue_id}}/ai/plan", status_code=202)
    async def periodical_plan(request: Request, issue_id: IssueIdIn) -> dict[str, Any]:
        return begin(request, issue_id, Step("plan"))

    @only("POST", f"{base}/{{issue_id}}/ai/write", status_code=202)
    async def periodical_write(
        request: Request, issue_id: IssueIdIn, body: PeriodicalWriteIn
    ) -> dict[str, Any]:
        return begin(request, issue_id, Step("write", replace=body.replace, fill=body.fill))

    @only("POST", f"{base}/{{issue_id}}/ai/topics", status_code=202)
    async def periodical_topics(request: Request, issue_id: IssueIdIn) -> dict[str, Any]:
        return begin(request, issue_id, Step("topics"))

    @only("POST", f"{base}/{{issue_id}}/ai/cover", status_code=202)
    async def periodical_paint(request: Request, issue_id: IssueIdIn) -> dict[str, Any]:
        return begin(request, issue_id, Step("paint"))

    @only("POST", f"{base}/{{issue_id}}/ai/compare", status_code=202)
    async def periodical_compare(request: Request, issue_id: IssueIdIn) -> dict[str, Any]:
        return begin(request, issue_id, Step("compare"))

    # ── 연구 칸 ───────────────────────────────────────────
    @only("GET", f"{base}/{{issue_id}}/studies")
    async def periodical_studies(request: Request, issue_id: IssueIdIn) -> dict[str, Any]:
        maker(request)
        with told():
            return ctx.clean_data(_studies(desk, desk.get(issue_id)))

    @only("PUT", f"{base}/{{issue_id}}/studies")
    async def periodical_pick_studies(
        request: Request, issue_id: IssueIdIn, body: PeriodicalStudyPicksIn
    ) -> dict[str, Any]:
        maker(request)
        with told():
            issue = desk.pick_studies(issue_id, body.slot, body.picks)
            return ctx.clean_data(_studies(desk, issue))

    @only("POST", f"{base}/{{issue_id}}/ai/implied", status_code=202)
    async def periodical_find_implied(request: Request, issue_id: IssueIdIn) -> dict[str, Any]:
        return begin(request, issue_id, Step("implied"))

    @only("PUT", f"{base}/{{issue_id}}/implied")
    async def periodical_pick_implied(
        request: Request, issue_id: IssueIdIn, body: PeriodicalImpliedIn
    ) -> dict[str, Any]:
        who = maker(request)
        with told():
            return view(
                desk.pick_implied(who, issue_id, base_version=body.base_version, picks=body.picks)
            )

    @only("POST", f"{base}/{{issue_id}}/ai/studies", status_code=202)
    async def periodical_find_studies(
        request: Request, issue_id: IssueIdIn, body: PeriodicalStudiesIn
    ) -> dict[str, Any]:
        query = words_of(body.topic, body.ko, body.en) if body.ko or body.en else None
        if query is not None and not body.slot:
            maker(request)
            raise ApiProblem(422, "검색어를 고칠 자리를 골라 주십시오.", code="no_slot")
        step = Step("studies", slot=body.slot, query=query, replace=body.replace)
        return begin(request, issue_id, step)

    @only("POST", f"{base}/{{issue_id}}/ai/study-text", status_code=202)
    async def periodical_tell_studies(
        request: Request, issue_id: IssueIdIn, body: PeriodicalStudyTextIn
    ) -> dict[str, Any]:
        return begin(request, issue_id, Step("study_text", slot=body.slot, replace=body.replace))

    @only("POST", f"{base}/{{issue_id}}/ai/items", status_code=201)
    async def periodical_enter(
        request: Request, issue_id: IssueIdIn, body: PeriodicalEntryIn
    ) -> dict[str, Any]:
        owner = maker(request)
        entry = found_items.Entry(**body.model_dump(exclude={"base_version"}))
        with told():
            issue, item, notices = await cancel_on_disconnect(
                request, desk.enter(owner, issue_id, entry, base_version=body.base_version)
            )
        return {**view(issue), "entered": item.id, "notices": notices}

    @only("PUT", f"{base}/{{issue_id}}/items/{{item}}")
    async def periodical_retitle(
        request: Request, issue_id: IssueIdIn, item: str, body: PeriodicalTitleIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.retitle(owner, issue_id, item, body.title, base_version=body.base_version)
        return view(issue)

    @only("DELETE", f"{base}/{{issue_id}}/items/{{item}}")
    async def periodical_remove(
        request: Request, issue_id: IssueIdIn, item: str, base_version: int
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.remove_entry(owner, issue_id, item, base_version=base_version)
        return view(issue)

    @only("GET", f"{base}/{{issue_id}}/progress")
    async def periodical_progress(request: Request, issue_id: IssueIdIn) -> dict[str, Any]:
        maker(request)
        with told():
            job = _job(desk.progress(issue_id))
            issue = desk.get(issue_id)
        return {"version": issue.version, "job": job, "cost_notice": desk.cost_notice(issue)}

    @only("POST", f"{base}/{{issue_id}}/stop")
    async def periodical_stop(request: Request, issue_id: IssueIdIn) -> dict[str, Any]:
        maker(request)
        with told():
            return {"job": _job(desk.stop(issue_id))}

    # ── 고르기와 고치기 ───────────────────────────────────
    @only("PUT", f"{base}/{{issue_id}}/picks")
    async def periodical_picks(
        request: Request, issue_id: IssueIdIn, body: PeriodicalPicksIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.pick(owner, issue_id, **body.model_dump())
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/weeks")
    async def periodical_weeks(
        request: Request, issue_id: IssueIdIn, body: PeriodicalWeeksIn
    ) -> dict[str, Any]:
        owner = maker(request)
        weeks = [WeekChoice(start=w.start, choice=w.choice) for w in body.weeks]
        with told():
            issue = desk.choose_weeks(owner, issue_id, base_version=body.base_version, weeks=weeks)
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/weeks/kept")
    async def periodical_keep_weeks(
        request: Request, issue_id: IssueIdIn, body: PeriodicalKeepIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.keep_weeks(owner, issue_id, **body.model_dump())
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/as-of")
    async def periodical_as_of(
        request: Request, issue_id: IssueIdIn, body: PeriodicalAsOfIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.set_as_of(owner, issue_id, **body.model_dump())
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/layout")
    async def periodical_layout(
        request: Request, issue_id: IssueIdIn, body: PeriodicalLayoutIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue, notices = desk.turn(owner, issue_id, **body.model_dump())
        return {**view(issue), "notices": notices}

    @only("PUT", f"{base}/{{issue_id}}/items/{{item}}/field")
    async def periodical_field(
        request: Request, issue_id: IssueIdIn, item: str, body: PeriodicalFieldIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.place_item(owner, issue_id, item, **body.model_dump())
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/lowered")
    async def periodical_put_back(
        request: Request, issue_id: IssueIdIn, body: PeriodicalPutBackIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.put_back(owner, issue_id, body.piece, base_version=body.base_version)
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/plan")
    async def periodical_choose_plan(
        request: Request, issue_id: IssueIdIn, body: PeriodicalPlanIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.choose_plan(owner, issue_id, **body.model_dump())
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/cover")
    async def periodical_cover(request: Request, issue_id: IssueIdIn, body: PeriodicalCoverIn):
        owner = maker(request)
        change = CoverChange(
            topic=body.topic,
            title=body.title,
            subtitle=body.subtitle,
            image=body.image,
            palette=body.palette,
            strip=body.strip,
        )
        try:
            with told():
                issue = desk.set_cover(
                    owner, issue_id, base_version=body.base_version, change=change
                )
        except TextRejected as e:
            return with_problems(422, str(e), "text_rejected", e.problems)
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/content")
    async def periodical_content(request: Request, issue_id: IssueIdIn, body: PeriodicalContentIn):
        owner = maker(request)
        try:
            with told():
                issue = desk.edit(
                    owner, issue_id, base_version=body.base_version, content=body.content
                )
        except TextRejected as e:
            return with_problems(422, str(e), "text_rejected", e.problems)
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/proposals")
    async def periodical_proposal(
        request: Request, issue_id: IssueIdIn, body: PeriodicalProposalIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.confirm(
                owner, issue_id, body.slot, base_version=body.base_version, checked=body.checked
            )
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/compared")
    async def periodical_compared(
        request: Request, issue_id: IssueIdIn, body: PeriodicalComparedIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.confirm_compared(owner, issue_id, **body.model_dump())
        return view(issue)

    @only("PUT", f"{base}/{{issue_id}}/names")
    async def periodical_name(
        request: Request, issue_id: IssueIdIn, body: PeriodicalNameIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.confirm_name(owner, issue_id, **body.model_dump())
        return view(issue)

    # ── 확정 ─────────────────────────────────────────────
    @only("POST", f"{base}/{{issue_id}}/check")
    async def periodical_check(request: Request, issue_id: IssueIdIn) -> dict[str, Any]:
        maker(request)
        with told():
            found = await cancel_on_disconnect(request, desk.check(issue_id))
        return ctx.clean_data(
            {"problems": [p.model_dump() for p in found.problems], "advice": found.advice}
        )

    @only("POST", f"{base}/{{issue_id}}/fix")
    async def periodical_fix(request: Request, issue_id: IssueIdIn, body: PeriodicalVersionIn):
        owner = maker(request)
        try:
            with told():
                issue = await desk.fix(owner, issue_id, base_version=body.base_version)
        except CannotFix as e:
            return with_problems(409, str(e), "cannot_fix", e.problems)
        return view(issue)

    @only("POST", f"{base}/{{issue_id}}/reopen")
    async def periodical_reopen(
        request: Request, issue_id: IssueIdIn, body: PeriodicalVersionIn
    ) -> dict[str, Any]:
        owner = maker(request)
        with told():
            issue = desk.reopen(owner, issue_id, base_version=body.base_version)
        return view(issue)
