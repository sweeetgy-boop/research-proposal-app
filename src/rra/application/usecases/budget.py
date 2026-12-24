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
  (`budget.amount_thousand_krw`·`budget.account`)에 맞춘다 — `RunManager.set_budget`(ADR 0116). 새
  버전도 AI 도 없고 작성 상태와 무관하다(초안 전·임시 편집 중·마무리 뒤에도 된다). 쓰기·검토가
  제안서를 잡고 있을 때(`RunBusy`)와 이전 양식의 제안서(조회 전용)에서만 넣지 못하고, 그때도
  산출내역 저장은 그대로 두고 까닭을 돌려준다.
- **별첨**(ADR 0117): `BudgetAppendixSource` 가 산출내역을 별첨 표로 바꿔 RunManager 에 내놓는다.
- **잠긴 산출내역**(ADR 0108)이 있는 제안서에는 새로 만들지 않는다(`EstimateLocked`).
소유 확인은 부르는 쪽(REST `ctx.own_run`·`own_doc`) 몫이다.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Protocol

from rra.application.ports.run_store import RunBusy, RunNotFound
from rra.domain.models.appendix import Appendix
from rra.domain.models.budget import BudgetSettings, EstimateContent, EstimateResult
from rra.domain.models.project import WorkDoc
from rra.domain.models.request import Budget, ProposalRequest
from rra.domain.rules import budget_appendix as appendix_rules
from rra.domain.rules import budget_estimate as rules
from rra.domain.rules import doc_lock
from rra.domain.rules import plan_budget as pb

logger = logging.getLogger("rra.budget")

KIND = rules.DOC_KIND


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

    async def set_budget(self, user: str, run_id: str, **change: Any) -> ProposalRequest: ...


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
        self.reference: Any = None  # ReferenceFinder — 조립이 단다 (ADR 0118)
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

    # ── 별첨·연구계획서로 (ADR 0117) ──────────────────────
    def appendix_outcome(self, content: EstimateContent) -> appendix_rules.AppendixOutcome:
        return appendix_rules.appendix_of(content.budget, content.budget_result, self.settings)

    def appendix_state(self, content: EstimateContent) -> dict[str, Any]:
        """지금 마무리하면 별첨이 붙는가 — 화면 문구와 함께."""
        return appendix_rules.attach_state(self.appendix_outcome(content), attach=content.attach)

    def appendix_problem(self, raw: Any) -> str:
        """저장하기 전의 입력으로 별첨을 만들 수 없으면 그 까닭(만들 수 있거나 비었으면 빈 글)."""
        inp = rules.clean_input(raw, self.settings)
        result = rules.compute(inp, self.settings)
        out = appendix_rules.appendix_of(inp, result, self.settings)
        return "" if out.empty else out.message

    def budget_for_plan(self, owner: str, run_id: str) -> dict[str, Any] | None:
        """연구계획서로 넘길 입력(`PlanBudgetPort`) — 없거나 잠겼거나 채운 내용이 없으면 None."""
        found = self.estimate_for_run(owner, run_id)
        if found is None or appendix_rules.is_blank(found.content.budget, found.result):
            return None
        return rules.for_plan(found.content.budget, self.settings)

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

    def set_attach(self, owner: str, doc: WorkDoc, *, base_version: int, attach: bool) -> WorkDoc:
        """별첨으로 붙일지만 바꾼다(마무리 화면의 켬·끔) — 표·본문 금액은 건드리지 않는다."""
        if doc.kind != KIND:
            raise NotAnEstimate(doc.id)
        content = rules.build_content(self.settings, doc.content, {"attach": attach})
        return self.projects.save_doc(owner, doc.id, base_version=base_version, content=content).doc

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
        if self.runs.is_legacy(state):  # 이전 양식의 제안서는 조회 전용이다
            return BodySync(False, code="legacy", message=rules.block_message("legacy"))
        unknown = wanted.reason if content.body_basis != "none" and wanted.amount is None else ""
        change: dict[str, Any] = {}
        if wanted.amount is not None:
            change["amount_thousand_krw"] = wanted.amount
        now = old.budget or Budget()
        if content.account and not rules.same_account(content.account, now.account):
            change["account"] = content.account
        if all(getattr(now, key) == value for key, value in change.items()):
            # 이미 같다(또는 넣을 것이 없다) — 제안서를 건드리지 않는다
            return BodySync(not unknown, message=unknown)
        try:
            updated = await self.runs.set_budget(owner, run_id, **change)  # 제안서를 스스로 잡는다
        except RunBusy:
            return BodySync(False, code="busy", message=rules.block_message("busy"))
        except RunNotFound:
            return BodySync(False, code="no_run", message=rules.block_message("no_run"))
        except Exception as exc:  # noqa: BLE001 — 본문 금액 실패가 산출내역 저장을 되돌리지 않는다
            logger.warning("budget.body_sync_failed run=%s error=%s", run_id, type(exc).__name__)
            return BodySync(False, code="failed", message=rules.block_message("failed"))
        note = rules.FINALIZED_NOTE if state.status == "finalized" else ""
        told = rules.sync_message(now, updated.budget or Budget())
        return BodySync(not unknown, changed=True, message=f"{told} {unknown}".strip(), note=note)


class AppendixUnavailable(ValueError):
    """붙이기로 한 산출내역을 별첨 표로 만들 수 없다 — 메시지는 화면 문구."""


class BudgetAppendixSource:
    """제안서 한글 파일의 별첨 원천(`ports/appendix.AppendixSource`, ADR 0117). 산출내역이 없거나
    잠겼거나, 빼기로 했거나, 채운 내용이 없으면 빈 목록. 표로 만들 수 없으면 예외 — RunManager 가
    별첨 없이 내보내고 "붙이지 못했습니다"를 알린다(말없이 빠지지 않게)."""

    def __init__(self, desk: BudgetDesk):
        self.desk = desk

    async def appendices(self, user: str, run_id: str) -> list[Appendix]:
        # 파일 읽기와 표 만들기가 이벤트 루프를 막으면 RunManager 의 시간 상한이 듣지 않는다
        return await asyncio.to_thread(self._build, user, run_id)

    def _build(self, user: str, run_id: str) -> list[Appendix]:
        found = self.desk.estimate_for_run(user, run_id)
        if found is None or not found.content.attach:
            return []
        out = self.desk.appendix_outcome(found.content)
        if out.appendix is not None:
            return [out.appendix]
        if out.empty:
            return []
        raise AppendixUnavailable(out.message)
