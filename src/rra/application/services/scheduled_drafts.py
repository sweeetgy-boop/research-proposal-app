"""정기 보고서의 예약 실행 (ADR 0147) — 차례가 되면 초안까지 만들고 알린다.

자료 찾기(월간은 확정한 주간호 모으기와 핵심·심층 고르기) → 글과 도해 → 표지 주제 후보.
걸음은 화면의 단추와 같은 `PeriodicalDesk.do` 다. 그림을 그리거나 AI 제안을
확인하거나 확정하지 않는다.

- 한 번에 하나만 돈다. 차례는 시작하기 **전에** 적는다 — 중간에 꺼져도 다시 만들지 않고, 다음 실행이
  끝내지 못했다고 알린다. 실패한 차례를 저절로 되풀이해 돈을 쓰지 않는다.
- 정한 시간 안에, 다른 큰 작업(백업·배포·제안서와 보고서 만들기)이 없을 때만 시작한다. 기다리다
  시간이 지나면 차례를 적지 않고 끝낸다 — 다음 날 같은 시간에 한다.
- 끝내지 못한 까닭의 갈래를 따로 남긴다. 화면과 관리자 알림함에만 우리말로 보인다.
- 월간은 확정된 주간호만 쓴다. 확정되지 않은 주는 새로 찾지 않고 남겨 담당자가 고르게 하고, 확정된
  주간호가 하나도 없으면 호만 만들어 두고 AI 를 부르지 않는다.
- 이미 있는 호는 건드리지 않는다. 도는 중에 담당자가 고치거나 멈추면 그 자리에서 손을 뗀다.
- 알림이 실패해도 다음 차례는 한다. 받을 직원을 읽지 못하거나 모두 지운 사번이면 관리자에게 알린다.
- 예약 기록을 읽지 못하면 만들지 않는다(같은 호를 거듭 만들 수 있다). 관리자에게 하루 한 번 알린다.
- 걸음마다 저장된다. 비용이 상한에 닿으면 다음 AI 호출 전에 멈춘다.
- 로그에는 호 번호와 결과의 이름만 적는다.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import date

from rra.application.ports.clock import Clock, Stamp
from rra.application.ports.notifier import NotifierPort
from rra.application.ports.periodical_schedule import PeriodicalSchedulePort
from rra.application.ports.periodical_store import (
    PeriodicalConflict,
    PeriodicalNotFound,
    PeriodicalUnreadable,
)
from rra.application.ports.periodical_writer import Spending
from rra.application.ports.server_work import ServerWorkPort
from rra.application.services.periodical_desk import (
    PeriodicalBusy,
    PeriodicalDesk,
    PeriodicalRejected,
    Step,
    why_failed,
)
from rra.domain.models.notification import Notification
from rra.domain.models.periodical import (
    ISSUE_KINDS,
    FoundItem,
    Issue,
    IssueKind,
    NoticeState,
    ScheduledTry,
    TryResult,
)
from rra.domain.models.periodical_records import FailWhy
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_schedule as rules

logger = logging.getLogger("rra.periodical")
Sleep = Callable[[float], Awaitable[None]]
Create = Callable[[str, IssueKind, date], tuple[Issue, bool]]

LOOK_EVERY = 30  # 초 — 다른 작업이 끝났는지
STOP_EVERY = 2  # 초 — 담당자가 [멈춤]을 눌렀는지. 화면은 다른 프로세스라 기록으로만 안다
ADMIN = "admin"  # 받는 사람 자리 — 직원의 소유자 키와 겹치지 않는다
GRABS = 5  # 화면이 잠금을 들여다보는 순간과 겹치면 못 잡는다 — 1초 간격으로 다시
AGAIN = {"connection", "timeout"}  # 잠시 뒤 다시 물어볼 만한 까닭


class _Taken(Exception):
    """담당자가 이 호를 이어받았다."""


class ScheduleBusy(Exception):
    """다른 예약 실행이 도는 중이다."""


@dataclass
class _Going:
    """하고 있는 차례 하나 — 쓴 돈, 끝내지 못한 까닭, 이미 AI 에 물은 소식."""

    spending: Spending
    why: FailWhy = "other"
    seen: list[tuple[FoundItem, bool]] = field(default_factory=list)

    def failed(self, why: FailWhy) -> None:
        self.why = why

    def stopped(self) -> TryResult:
        return "cost_cap" if self.spending.reached else "failed"


class ScheduledDrafts:
    def __init__(
        self,
        *,
        desk: PeriodicalDesk,
        create: Create,  # desk 의 호 만들기 — 이미 있으면 있는 것과 False
        book: PeriodicalSchedulePort,
        others: ServerWorkPort,
        notifier: NotifierPort,
        registered: Callable[[str], bool],  # 소유자 키가 지금 등록된 사번의 것인가
        now: Clock,  # 시간대가 있는 시각
        clock: Stamp,
        sleep: Sleep,
        drain: Callable[[], Awaitable[object]],  # 뒤에서 보내는 메일이 끝날 때까지
        stop_every: float = STOP_EVERY,
    ):
        self.desk, self.book, self.others, self.notifier = desk, book, others, notifier
        self._create, self._registered = create, registered
        self._now, self._clock, self._sleep, self._drain = now, clock, sleep, drain
        self._stop_every = stop_every

    def due(self) -> list[rules.Turn]:
        return rules.due(self.desk.settings, self._now(), self.book.tries())

    def put_off(self) -> bool:
        """할 차례가 남아 있는데 지금 하지 않았다 — 시작할 시간이 아니거나 다른 작업이 돌았다."""
        return bool(rules.left(self.desk.settings, self._now(), self.book.tries()))

    async def wait(self) -> bool:
        """지금 할 차례가 있는 동안(시작할 시간이 지나면 없다) 다른 작업이 끝나기를 기다린다.
        기다리는 사이에 배포가 끝났으면 True — 코드가 바뀌었으니 부른 쪽이 다시 띄운다."""
        deployed = False
        try:
            while self.due() and (busy := self.others.running()):
                deployed = deployed or "deploy" in busy
                await self._sleep(LOOK_EVERY)
        except PeriodicalUnreadable:
            return False  # `run` 이 알린다
        return deployed and "deploy" not in self.others.running()

    async def run(self) -> list[ScheduledTry]:
        """지금 할 차례를 모두 한다. 다른 실행이 돌고 있으면 `ScheduleBusy`, 예약 기록을 읽지
        못하면 관리자에게 알리고 `PeriodicalUnreadable`."""
        done = []
        try:
            claim = await self._grab(self.book.hold)
            if claim is None:
                raise ScheduleBusy
            try:
                await self._tell_left()
                for turn in self.due():
                    # 앞 차례가 오래 걸렸을 수 있다. 기다리지 않는다 — 배포는 우리를 기다린다
                    if turn not in self.due() or self.others.running():
                        break
                    if (found := await self._try(turn)) is not None:
                        done.append(found)
            finally:
                claim.release()
        except PeriodicalUnreadable:
            await self._warn()
            raise
        finally:
            try:
                await self.desk.aclose()
            finally:
                await self._drain()
        return done

    async def _grab[T](self, take: Callable[[], T | None]) -> T | None:
        for n in range(GRABS):
            if n:
                await self._sleep(1)
            if (got := take()) is not None:
                return got
        return None

    # ── 한 차례 ───────────────────────────────────────────
    async def _try(self, turn: rules.Turn) -> ScheduledTry | None:
        found = ScheduledTry(issue=turn.issue, at=self._clock())
        if not self.book.begin(found):
            return None
        going = _Going(Spending(limit_usd=self.desk.settings.schedule.max_cost_usd))
        result: TryResult = "failed"
        try:
            async with asyncio.timeout(self.desk.settings.schedule.limit_minutes * 60):
                result = await self._draft(turn, going)
        except (_Taken, PeriodicalBusy, PeriodicalConflict, PeriodicalNotFound):
            result = "taken"
        except Exception as e:  # noqa: BLE001 — 어떤 까닭이든 기록하고 알린다. 글에는 내용이 있을 수 있다
            going.failed(why_failed(e))
            logger.error("periodical.schedule.crashed kind=%s", type(e).__name__)
        if result not in ("existed", "taken", "no_weeklies"):
            self._drop_empty(turn.issue)
        found = found.model_copy(
            update={
                "result": result,
                "cost_usd": round(going.spending.spent_usd, 6),
                "told": rules.letter(result) is None,
            }
        )
        if result == "failed":
            self._explain(found.issue, going.why)
        self._write_down(found)
        logger.info("periodical.schedule issue=%s result=%s", found.issue, result)
        return found if found.told else await self._tell(found)

    async def _draft(self, turn: rules.Turn, going: _Going) -> TryResult:
        desk, name = self.desk, turn.issue
        issue, new = self._create(flow.SCHEDULE_OWNER, turn.period.kind, turn.period.start)
        if not new:
            return "existed"
        monthly = issue.kind == "monthly"
        if monthly and not desk.fixed_weeks(issue.period):
            return "no_weeklies"
        if stopped := await self._step(name, Step("find", leave=monthly, seen=going.seen), going):
            return stopped
        if not monthly:  # 월간은 주간호만 모아서 다시 물을 자료원이 없다
            if stopped := await self._ask_again(name, going):
                return stopped
        issue = self._mine(name)
        if not issue.items:
            going.failed("sources")
            return rules.nothing_found(issue.lanes)
        if monthly:
            if stopped := await self._step(name, Step("plan"), going):
                return stopped
            issue = self._mine(name)
            desk.choose_plan(
                flow.SCHEDULE_OWNER,
                name,
                base_version=issue.version,
                picks=issue.plan.picks,  # 후보가 하나도 없으면 plan 걸음이 이미 실패했다
                topic=issue.plan.topics[0].id,
            )
        for step in ("write", "topics"):
            if stopped := await self._step(name, Step(step), going):
                return stopped
        if self.desk.has_studies(self.desk.get(name)):  # 고르기는 담당자가 한다
            await self._step(name, Step("studies"), going)  # 못 찾아도 초안은 만든 것이다
        return "made"

    async def _ask_again(self, issue_id: str, going: _Going) -> TryResult | None:
        """연결하지 못한 자료원이 있으면 잠시 뒤 다시 찾는다 — 켜진 직후에는 통신망이 아직 없을 수
        있다. 앞에서 본 소식은(요약하지 못한 것도) AI 에 다시 보내지 않고 새로 온 것만 요약한다."""
        cfg = self.desk.settings
        for _ in range(cfg.schedule.source_retries):
            issue = self._mine(issue_id)
            if not any(f.reason in AGAIN for r in issue.lanes for f in r.failed):
                break
            await self._sleep(cfg.schedule.retry_minutes * 60)
            if stopped := await self._step(issue_id, Step("find", seen=going.seen), going):
                return stopped
            issue = self._mine(issue_id)
            if issue.items:  # 새로 온 것까지 놓고 기본 선택을 다시 한다
                self.desk.pick(
                    flow.SCHEDULE_OWNER,
                    issue_id,
                    base_version=issue.version,
                    picks=flow.default_picks(issue, cfg),
                    lead="",
                )
        return None

    def _mine(self, issue_id: str) -> Issue:
        issue = self.desk.get(issue_id)
        if issue.updated_by != flow.SCHEDULE_OWNER:
            raise _Taken
        return issue

    async def _step(self, issue_id: str, step: Step, going: _Going) -> TryResult | None:
        """걸음 하나. 다음으로 가도 되면 None."""
        for n in range(GRABS):
            if n:
                await self._sleep(1)
            self._mine(issue_id)
            if step.kind != "find" and going.spending.reached:
                return "cost_cap"
            try:
                job = await self._stoppable(issue_id, step, going)
                break
            except PeriodicalBusy:
                continue
            except PeriodicalRejected:
                self._mine(issue_id)  # 그사이 담당자가 고쳐서 거절됐는가
                logger.warning("periodical.schedule.refused step=%s", step.kind)
                return going.stopped()
        else:
            raise _Taken
        if job.status == "done":
            return None
        return going.stopped()

    async def _stoppable(self, issue_id: str, step: Step, going: _Going):
        """끝날 때까지 기다리되, 담당자가 화면에서 멈추면 멈춘다."""
        task = asyncio.ensure_future(
            self.desk.do(
                flow.SCHEDULE_OWNER, issue_id, step, spending=going.spending, failed=going.failed
            )
        )
        try:
            while not (await asyncio.wait({task}, timeout=self._stop_every))[0]:
                job = self.desk.store.job(issue_id)
                if job is not None and job.status == "stopping":
                    raise _Taken
            return task.result()
        finally:
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    def _drop_empty(self, issue_id: str) -> None:
        """자료를 하나도 담지 못한 호는 없앤다 — 빈 초안이 목록에 남지 않게."""
        try:
            issue = self._mine(issue_id)
            claim = None if issue.items else self.desk.store.claim(issue_id)
            if claim is not None:
                try:
                    self.desk.store.discard(issue_id, base_version=issue.version)
                finally:
                    claim.release()
        except PeriodicalNotFound:
            pass
        except Exception as e:  # noqa: BLE001 — 빈 호가 남을 뿐이다
            logger.warning("periodical.schedule.not_dropped kind=%s", type(e).__name__)

    # ── 알림 ─────────────────────────────────────────────
    async def _tell_left(self) -> None:
        """지난 실행이 끝맺지 못한 것 — 도는 중에 꺼졌거나 알리기 전에 꺼졌다."""
        for found in self.book.tries():
            if found.told:
                continue
            spent = self.desk.records.spent_since(found.issue, found.at)
            if found.result == "running" and (over := self._left(found.issue)) is not None:
                self._write_down(over.model_copy(update={"at": found.at, "cost_usd": spent}))
                continue
            if found.result == "running":
                self._drop_empty(found.issue)
                found = found.model_copy(update={"result": "failed", "cost_usd": spent})
                self._explain(found.issue, "cut_off")
                self._write_down(found)
            await self._tell(found)

    def _left(self, issue_id: str) -> ScheduledTry | None:
        """기록은 도는 중인데 할 일은 끝나 있다 — 결과를 적지 못했을 뿐이다."""
        try:
            issue = self.desk.get(issue_id)
        except Exception:  # noqa: BLE001 — 호가 없거나 읽지 못하면 끝내지 못한 것이다
            return None
        if issue.created_by != flow.SCHEDULE_OWNER:
            result: TryResult = "existed"
        elif issue.content is not None and issue.cover.topics:
            result = "made"
        else:
            return None
        return ScheduledTry(issue=issue_id, result=result, told=True)

    async def _tell(self, found: ScheduledTry) -> ScheduledTry:
        """실패해도 다음 차례를 막지 않는다 — 알리지 못한 것은 다음 실행이 다시 알린다."""
        try:
            notices = await self._send(found)
        except Exception as e:  # noqa: BLE001
            logger.error("periodical.schedule.not_told kind=%s", type(e).__name__)
            return found
        told = all(state == "done" for state in notices.values())
        found = found.model_copy(update={"told": told, "notices": notices})
        self._write_down(found)
        return found

    async def _send(self, found: ScheduledTry) -> dict[str, NoticeState]:
        """받는 사람마다 어디까지 갔는가. 앞 실행에서 알림함에 넣은 사람에게는 다시 보내지 않고,
        메일만 나갔던 사람에게는 알림함에만 넣는다."""
        letter = rules.letter(found.result)
        if letter is None:
            return {}
        notices, unread = self._receivers(found.notices)
        note = Notification(
            audience="admin",
            kind="system",
            title=rules.inbox_title(
                found.result, self._unwritten(found), self.book.whys().get(found.issue, "")
            )
            + (rules.NO_WATCHERS_READ if unread else ""),
            link=rules.link(found.issue, found.issue in self.desk.store.ids()),
            letter=letter,
        )
        for who, state in notices.items():
            if state == "done":
                continue
            to = {} if who == ADMIN else {"audience": "user", "user": who}
            notices[who] = await self._put(
                note.model_copy(update={**to, "inbox_only": state == "mailed"}), state
            )
        return notices

    def _unwritten(self, found: ScheduledTry) -> str:
        """비용 상한에 닿은 월간에서 글이 없는 묶음."""
        if found.result != "cost_cap":
            return ""
        try:
            return flow.unwritten(self.desk.get(found.issue), self.desk.settings)
        except Exception as e:  # noqa: BLE001 — 호를 읽지 못해도 알림은 보낸다
            logger.warning("periodical.schedule.unread kind=%s", type(e).__name__)
            return ""

    def _receivers(self, before: dict[str, NoticeState]) -> tuple[dict[str, NoticeState], bool]:
        """초안 알림을 켰고 지금도 등록된 직원, 그리고 읽지 못했는가. 비면 관리자에게 간다.
        앞 실행이 정한 사람이 있으면 그 사람들이다. 직원 알림이 꺼져 있으면(`staff_notices`) 켜 둔
        기록이 있어도 관리자에게만 간다."""
        if ADMIN in before:
            return dict(before), False
        if not self.desk.settings.schedule.staff_notices:
            return {u: s for u, s in before.items() if s == "done"} or {ADMIN: ""}, False
        try:
            people = before or dict.fromkeys(self.book.watchers(), "")
            kept = {u: s for u, s in people.items() if s == "done" or self._registered(u)}
        except Exception as e:  # noqa: BLE001
            logger.error("periodical.schedule.no_watchers kind=%s", type(e).__name__)
            return {ADMIN: ""}, True
        return kept or {ADMIN: ""}, False

    async def _put(self, note: Notification, before: NoticeState = "") -> NoticeState:
        try:
            sent = await self.notifier.notify(note)
        except Exception as e:  # noqa: BLE001 — 한 사람의 실패가 다른 사람의 알림을 막지 않는다
            logger.error("periodical.schedule.not_put kind=%s", type(e).__name__)
            return before
        boxes = [d.status for d in sent if d.channel != "mail"]
        if not boxes or set(boxes) != {"failed"}:
            return "done"
        mailed = any(d.channel == "mail" and d.status in ("sent", "queued") for d in sent)
        return "mailed" if mailed else before

    def _write_down(self, found: ScheduledTry) -> None:
        """결과를 적지 못해도 이어 간다. 다음 실행이 끝맺지 못한 것으로 보고 다시 알린다."""
        try:
            self.book.finish(found)
        except Exception as e:  # noqa: BLE001
            logger.error("periodical.schedule.not_written kind=%s", type(e).__name__)

    def _explain(self, issue_id: str, why: FailWhy) -> None:
        """까닭을 적지 못해도 결과는 적는다."""
        try:
            self.book.explain(issue_id, why)
        except Exception as e:  # noqa: BLE001
            logger.error("periodical.schedule.not_explained kind=%s", type(e).__name__)

    async def _warn(self) -> None:
        """예약 기록이 깨졌다 — 관리자에게 하루 한 번."""
        day = self._now().astimezone(rules.KST).date().isoformat()
        try:
            if self.book.warned_on() == day:
                return
            note = Notification(
                audience="admin",
                kind="system",
                title=rules.BOOK_BROKEN,
                link=rules.LIST_LINK,
                letter="periodical_unfinished",
            )
            if await self._put(note):  # 메일만 나갔어도 그날은 다시 보내지 않는다
                self.book.warned(day)
        except Exception as e:  # noqa: BLE001
            logger.error("periodical.schedule.not_warned kind=%s", type(e).__name__)


class ScheduleBoard:
    """화면이 보는 예약 — 다음 시각과 지난 결과, 초안 알림을 받는가."""

    def __init__(
        self,
        book: PeriodicalSchedulePort,
        settings: PeriodicalSettings,
        *,
        now: Clock,
        issues: Callable[[], Iterable[str]],  # 있는 호 — 사람이 만든 것은 못 만든 것이 아니다
        spent: Callable[[str, str], float],  # 그 때부터 그 호에 낸 돈
    ):
        self.book, self.settings, self._now = book, settings, now
        self._issues, self._spent = issues, spent

    def status(self) -> list[rules.KindStatus]:
        tries, whys = self.book.tries(), self.book.whys()
        if not self.book.held():  # 도는 실행이 없는데 도는 중으로 남은 것은 끊긴 것이다
            cut = {t.issue: self._cut(t) for t in tries if t.result == "running"}
            tries = [cut.get(t.issue, t) for t in tries]
            whys |= dict.fromkeys(cut, "cut_off")
        known = {t.issue for t in tries} | set(self._issues())
        return [self._row(kind, tries, whys, known) for kind in ISSUE_KINDS]

    def _cut(self, found: ScheduledTry) -> ScheduledTry:
        spent = self._spent(found.issue, found.at)
        return found.model_copy(update={"result": "failed", "cost_usd": spent})

    def _row(
        self, kind: IssueKind, tries: list[ScheduledTry], whys: dict[str, str], known: set[str]
    ) -> rules.KindStatus:
        now, last = self._now(), rules.last_try(kind, tries)
        failed = last is not None and last.result == "failed"
        return rules.KindStatus(
            kind=kind,
            enabled=rules.switched_on(kind, self.settings),
            next_at=rules.upcoming(kind, self.settings, now, tries),
            last=last,
            why=rules.fail_label(whys.get(last.issue, "")) if failed else "",
            missed=rules.missed(kind, self.settings, now, known),
        )

    def watching(self, owner: str) -> bool:
        return owner in self.book.watchers()

    def watch(self, owner: str, on: bool) -> bool:
        self.book.watch(owner, on)
        return on
