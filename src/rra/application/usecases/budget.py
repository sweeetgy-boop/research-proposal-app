"""제안서 "예상 연구비(안)" — 산출내역 문서와 본문 금액 (ADR 0115).

    desk = BudgetDesk(projects=parts.projects, runs=parts.runs, settings=BudgetSettings(...))
    opened = await desk.open_for_run(owner, run_id)          # 그 제안서의 산출내역(없으면 만든다)
    result = desk.compute(raw_budget)                        # 계산만 (저장 없음, AI 없음)
    saved = await desk.save(owner, doc, base_version=…, budget=…, body_basis=…, account=…, attach=…)
    state = await desk.body_state(owner, doc)                # 본문 금액이 제안서에 들어가 있는가
    estimate = desk.estimate_for_run(owner, run_id)          # 다른 기능이 읽는 값(없으면 None)

- 문서는 과제 폴더 작업 문서 `budget_estimate` — 제안서 하나에 하나(`meta.run_id`). 표식
  `budget.estimate`(ADR 0108)를 달아 이 저장 규칙을 모르는 코드에서는 잠긴다.
- 계산·검증·문구는 `domain/rules/budget_estimate`(순수 함수). 여기는 저장과 제안서 쪽 연결만.
- **본문 금액 써 넣기**: 저장할 때 고른 기준(net|gross)의 금액과 예산과목을 제안서 요청의 양식 칸
  (`budget.amount_thousand_krw`·`budget.account`)에 맞춘다. 지금은 RunManager 의 기존 길 —
  `regenerate(mode="sections")` 의 "양식 칸만 바뀜 → 입력만 저장" 갈래 — 를 쓴다. 부르기 전에 같은
  요청으로 `request_change_preview` 를 불러 **다시 쓸 섹션이 없고 바뀐 칸이 소요예산뿐**임을 확인한
  다(아니면 부르지 않는다 — AI 로 섹션을 다시 쓰는 길로 새지 않게). 그 길이 거절하는 상태(초안 전·
  검토 중·임시 편집 있음·이전 양식)에서는 산출내역 저장은 그대로 두고 까닭을 돌려준다. 넣는 동안
  제안서를 잡는다(`store.claim`) — 섹션 다시 쓰기는 끝에 자기가 받은 입력을 통째로 저장하므로 그
  사이에 넣은 금액은 사라진다. 이미 잡혀 있으면(다시 쓰는 중) 넣지 않고 알린다.
- **잠긴 산출내역**(ADR 0108)이 있는 제안서에는 새로 만들지 않는다(`EstimateLocked`).
소유 확인은 부르는 쪽(REST `ctx.own_run`·`own_doc`) 몫이다.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Protocol

from rra.application.ports.run_store import RunBusy, RunNotFound
from rra.domain.models.budget import BudgetSettings, EstimateContent, EstimateResult
from rra.domain.models.project import WorkDoc
from rra.domain.models.request import Budget, ProposalRequest
from rra.domain.rules import budget_estimate as rules
from rra.domain.rules import doc_lock
from rra.domain.rules import plan_budget as pb

logger = logging.getLogger("rra.budget")

KIND = rules.DOC_KIND
BUDGET_FIELD = "budget"  # `request_change.FIELD_SECTIONS` 의 소요예산 칸 이름(다시 쓸 섹션 없음)


class NotAnEstimate(ValueError):
    """산출내역 문서가 아니다."""


class EstimateLocked(ValueError):
    """그 제안서의 산출내역이 잠겨 있다 — 새로 만들지 않는다. `doc` 은 겉만(내용·meta 없음)."""

    def __init__(self, doc: WorkDoc, reason: str):
        super().__init__(doc_lock.lock_message(reason))
        self.doc, self.reason = doc, reason


class RunSide(Protocol):
    """RunManager 가운데 이 유스케이스가 쓰는 것."""

    store: Any  # RunStorePort — `claim`(다시 쓰기와 겹치지 않게)만 쓴다

    async def status(self, user: str, run_id: str) -> Any: ...

    def is_legacy(self, state: Any) -> bool: ...

    def run_title(self, state: Any) -> str: ...

    async def load_request(self, user: str, run_id: str) -> ProposalRequest: ...

    async def load_working(self, user: str, run_id: str) -> Any: ...

    async def request_change_preview(
        self, user: str, run_id: str, req: ProposalRequest
    ) -> dict[str, Any]: ...

    async def regenerate(
        self, user: str, run_id: str, req: ProposalRequest, *, mode: str = "sections"
    ) -> Any: ...


@dataclass(frozen=True)
class Opened:
    doc: WorkDoc
    created: bool


@dataclass(frozen=True)
class BodySync:
    """본문 금액 맞추기의 결과. applied = 제안서 요청이 지금 고른 값과 같다(바꿨거나 이미 같았다),
    changed = 이번에 실제로 고쳐 썼다, code = 넣지 못한 까닭(없으면 빈 값), message = 바꾼 내용
    한 줄 또는 넣지 못한 까닭."""

    applied: bool
    changed: bool = False
    code: str = ""
    message: str = ""
    note: str = ""  # 넣었지만 알려 둘 것(마무리한 제안서 등)

    def view(self) -> dict[str, Any]:
        return {
            "applied": self.applied,
            "changed": self.changed,
            "message": self.message,
            "note": self.note,
        }


@dataclass(frozen=True)
class Saved:
    doc: WorkDoc
    saved: bool
    sync: BodySync


@dataclass(frozen=True)
class Estimate:
    """다른 기능(별첨·연구계획서로 넘기기)이 읽는 산출내역 — 지금 버전."""

    doc_id: str
    version: int
    run_id: str
    content: EstimateContent

    @property
    def result(self) -> EstimateResult:
        return self.content.budget_result


class BudgetDesk:
    suggester: Any = None  # AI 품목·산출근거 제안 `BudgetSuggester` (ADR 0119) — 조립이 단다

    def __init__(self, *, projects: Any, runs: RunSide, settings: BudgetSettings):
        self.projects = projects  # ProjectManager
        self.runs = runs
        self.settings = settings
        self._opening = asyncio.Lock()  # 같은 제안서에 두 요청이 겹쳐도 문서는 하나

    # ── 읽기 ──────────────────────────────────────────────
    @staticmethod
    def run_id_of(doc: WorkDoc) -> str:
        value = doc.meta.get("run_id") if isinstance(doc.meta, dict) else None
        return value if isinstance(value, str) else ""

    def content(self, doc: WorkDoc) -> EstimateContent:
        if doc.kind != KIND:
            raise NotAnEstimate(doc.id)
        return rules.read_content(doc.content, self.settings)

    async def has_run(self, owner: str, run_id: str) -> bool:
        """그 사람에게 그 제안서가 있는가 — 남의 것·없는 것은 False."""
        try:
            await self.runs.status(owner, run_id)
        except (RunNotFound, ValueError):
            return False
        return True

    def find_for_run(self, owner: str, run_id: str) -> WorkDoc | None:
        """그 제안서의 산출내역 문서 — 없으면 None. 잠긴 문서는 목록에 없다(`locked_for_run`)."""
        found = [
            d for d in self.projects.list_docs(owner, kind=KIND) if self.run_id_of(d) == run_id
        ]
        found.sort(key=lambda d: d.created_at)
        return found[0] if found else None

    async def locked_for_run(self, owner: str, run_id: str) -> EstimateLocked | None:
        """그 제안서의 산출내역이 잠겨 있는가. 잠긴 문서는 겉(종류·제목·과제)만 볼 수 있어 어느
        제안서의 것인지는 과제로 안다 — 한 과제에 제안서가 여럿이면 제목이 **다른** 제안서의 것인
        문서는 뺀다(가릴 수 없으면 잠긴 것으로 본다 — 산출내역이 둘이 되지 않게)."""
        locked = [d for d in self.projects.locked_docs(owner) if d.doc.kind == KIND]
        if not locked:
            return None
        project = self.projects.project_of_run(owner, run_id)
        linked = [d.doc_id for d in project.documents if d.source == "run"] if project else []
        titles: dict[str, str] = {}
        for rid in {run_id, *linked}:
            try:
                state = await self.runs.status(owner, rid)
            except (RunNotFound, ValueError):
                continue
            titles[rid] = rules.title_for(self.runs.run_title(state))
        mine = titles.pop(run_id, None)
        for found in locked:
            title, home = found.doc.title, found.doc.project_id
            here = project is not None and home == project.id
            if (here or home is None) and title == mine:
                return EstimateLocked(found.doc, found.reason)
            if here and title not in titles.values():
                return EstimateLocked(found.doc, found.reason)
        return None

    def estimate_for_run(self, owner: str, run_id: str) -> Estimate | None:
        doc = self.find_for_run(owner, run_id)
        if doc is None:
            return None
        return Estimate(doc.id, doc.version, run_id, self.content(doc))

    def compute(self, raw: Any) -> EstimateResult:
        """입력 → 계산 결과. 저장하지 않는다. 받지 않는 입력은 `EstimateRejected`."""
        return rules.compute(rules.clean_input(raw, self.settings), self.settings)

    def guard(self, doc: WorkDoc | None, content: dict[str, Any]) -> dict[str, Any]:
        """공용 문서 경로의 저장 규칙(부작용 없음) — `ctx.add_doc_guard` 에 건다."""
        return rules.guard(self.settings, doc.content if doc is not None else None, content)

    # ── 만들기 ────────────────────────────────────────────
    async def open_for_run(self, owner: str, run_id: str) -> Opened:
        """그 제안서의 산출내역을 연다 — 이미 있으면 그것, 없으면 제안서의 과제에 하나 만든다.
        초안이 없어도 된다(예산은 초안과 무관). 없는 제안서는 RunNotFound, 산출내역이 잠겨 있으면
        EstimateLocked(새로 만들지 않는다)."""
        async with self._opening:
            return await self._open(owner, run_id)

    async def _open(self, owner: str, run_id: str) -> Opened:
        state = await self.runs.status(owner, run_id)  # 없으면 RunNotFound
        req = await self._request(owner, run_id)
        found = self.find_for_run(owner, run_id)
        if found is not None:
            return Opened(found, False)
        locked = await self.locked_for_run(owner, run_id)
        if locked is not None:
            raise locked
        project = self.projects.ensure_project_for_run(owner, run_id)
        budget = req.budget if req is not None else None
        months = pb.period_months(
            getattr(project, "started_on", None), getattr(project, "due_on", None)
        )
        content = rules.new_content(
            self.settings,
            months=months,
            account=budget.account if budget is not None else "",
            has_amount=budget is not None and budget.amount_thousand_krw is not None,
        )
        doc = self.projects.create_doc(
            owner,
            kind=KIND,
            title=rules.title_for(self.runs.run_title(state)),
            project_id=project.id,
            content=content,
            meta=doc_lock.with_needs({"run_id": run_id}, rules.CAP),
        )
        return Opened(doc, True)

    async def _request(self, owner: str, run_id: str) -> ProposalRequest | None:
        try:
            return await self.runs.load_request(owner, run_id)
        except (RunNotFound, ValueError, OSError):
            return None

    # ── 저장 ──────────────────────────────────────────────
    async def save(
        self,
        owner: str,
        doc: WorkDoc,
        *,
        base_version: int,
        budget: Any,
        body_basis: Any,
        account: Any,
        attach: Any,
    ) -> Saved:
        """저장 + 다시 계산 + 본문 금액 맞추기. 받지 않는 값은 `EstimateRejected`, 버전이 다르면
        `DocConflict`. 본문 금액을 넣지 못해도 산출내역 저장은 그대로다(`sync.code` 에 까닭)."""
        if doc.kind != KIND:
            raise NotAnEstimate(doc.id)
        incoming = {
            "budget": budget,
            "body_basis": body_basis,
            "account": account,
            "attach": attach,
        }
        content = rules.build_content(self.settings, doc.content, incoming)
        out = self.projects.save_doc(owner, doc.id, base_version=base_version, content=content)
        sync = await self.sync_body(owner, out.doc)
        return Saved(out.doc, out.saved, sync)

    # ── 본문 "소요예산(추정액)" ───────────────────────────
    async def body_state(self, owner: str, doc: WorkDoc) -> dict[str, Any]:
        content = self.content(doc)
        req = await self._request(owner, self.run_id_of(doc))
        budget = req.budget if req is not None else None
        return rules.body_state(
            content,
            run_found=req is not None,
            run_amount=budget.amount_thousand_krw if budget is not None else None,
            run_account=budget.account if budget is not None else "",
        )

    async def sync_body(self, owner: str, doc: WorkDoc) -> BodySync:
        """고른 금액·예산과목을 제안서 요청의 양식 칸에 맞춘다. 고른 금액을 낼 수 없거나 '넣지
        않음'이면 금액은 그대로 두고, 예산과목은 넣은 값이 있을 때만 맞춘다(빈 값으로 지우지
        않는다)."""
        run_id = self.run_id_of(doc)
        content = self.content(doc)
        wanted = rules.body_amount(content.budget_result, content.body_basis)
        try:
            state = await self.runs.status(owner, run_id)
            old = await self.runs.load_request(owner, run_id)
        except (RunNotFound, ValueError, OSError):
            return BodySync(False, code="no_run", message=rules.block_message("no_run"))
        now = old.budget or Budget()
        amount = wanted.amount if wanted.amount is not None else now.amount_thousand_krw
        account = now.account
        if content.account and not rules.same_account(content.account, now.account):
            account = content.account
        unknown = wanted.reason if content.body_basis != "none" and wanted.amount is None else ""
        if (amount, account) == (now.amount_thousand_krw, now.account):
            # 이미 같다(또는 넣을 것이 없다) — 제안서를 건드리지 않는다
            return BodySync(not unknown, message=unknown)
        try:
            working = await self.runs.load_working(owner, run_id) is not None
        except (RunNotFound, ValueError, OSError):
            working = False
        code = rules.body_block(
            status=state.status,
            draft_version=int(getattr(state, "draft_version", 0) or 0),
            legacy=self.runs.is_legacy(state),
            working=working,
        )
        if code is not None:
            return BodySync(False, code=code, message=rules.block_message(code))
        try:
            claim = self.runs.store.claim(owner, run_id)  # 다시 쓰는 중이면 RunBusy
        except RunBusy:
            return BodySync(False, code="busy", message=rules.block_message("busy"))
        except (RunNotFound, ValueError, OSError):
            return BodySync(False, code="no_run", message=rules.block_message("no_run"))
        new = Budget(account=account, amount_thousand_krw=amount)
        try:
            old = await self.runs.load_request(owner, run_id)  # 잡은 뒤의 요청에서
            now = old.budget or Budget()
            req = old.model_copy(update={"budget": new})
            preview = await self.runs.request_change_preview(owner, run_id, req)
            only_budget = set(preview.get("fields") or []) <= {BUDGET_FIELD}
            if not preview.get("can_regenerate") or preview.get("sections") or not only_budget:
                # 양식 칸만 바뀌는 저장이 아니다 — 섹션을 다시 쓰는 길로 가지 않는다
                logger.warning("budget.body_sync_refused run=%s", run_id)
                return BodySync(False, code="failed", message=rules.block_message("failed"))
            result = await self.runs.regenerate(owner, run_id, req, mode="sections")
        except RunBusy:
            return BodySync(False, code="busy", message=rules.block_message("busy"))
        except RunNotFound:
            return BodySync(False, code="no_run", message=rules.block_message("no_run"))
        except Exception as exc:  # noqa: BLE001 — 본문 금액 실패가 산출내역 저장을 되돌리지 않는다
            logger.warning("budget.body_sync_failed run=%s error=%s", run_id, type(exc).__name__)
            return BodySync(False, code="failed", message=rules.block_message("failed"))
        finally:
            claim.release()
        if not getattr(result, "saved_only", False):  # 입력이 저장되지 않았다
            logger.warning("budget.body_sync_unexpected run=%s", run_id)
            return BodySync(False, code="failed", message=rules.block_message("failed"))
        told = rules.sync_message(now, new)
        note = rules.FINALIZED_NOTE if state.status == "finalized" else ""
        return BodySync(not unknown, changed=True, message=f"{told} {unknown}".strip(), note=note)
