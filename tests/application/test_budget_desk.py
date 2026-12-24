"""예상 연구비(안) 유스케이스(ADR 0115) — 본문 금액 써 넣기의 갈래. 가짜 RunManager·가짜 과제 폴더
(실제 저장·AI 없음). 숫자는 지어낸 것이다.

본문 금액은 `RunManager.set_budget`(ADR 0116) 하나로만 넣는다 — 어떤 작성 상태에서든 들어가고, 쓰기·
검토가 제안서를 잡고 있을 때와 이전 양식에서만 까닭을 알리고 건드리지 않는지를 본다. 별첨 원천
(ADR 0117)이 언제 별첨을 내놓고 언제 빠지는지도 여기서 본다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from rra.application.ports.appendix import AppendixSource
from rra.application.ports.plan_budget import PlanBudgetPort
from rra.application.ports.run_store import RunBusy, RunNotFound
from rra.application.usecases.budget import (
    KIND,
    AppendixUnavailable,
    BudgetAppendixSource,
    BudgetDesk,
    NotAnEstimate,
)
from rra.domain.models.budget import BudgetSettings
from rra.domain.models.project import WorkDoc
from rra.domain.models.request import Budget, ProposalRequest
from rra.domain.rules import budget_estimate as rules

ROOT = Path(__file__).parents[2]
SETTINGS = BudgetSettings.model_validate(
    yaml.safe_load((ROOT / "config" / "budget.yaml").read_text(encoding="utf-8"))
)
OWNER, RUN = "staff:aaaaaaaaaaaa", "20270101000000-00000001"
# 장비 4 × 250 = 1,000 · 내부인건비만 모른다(넣지도 '해당 없음'도 아니다)
BUDGET = {
    "equipment": [{"item": "센서", "quantity": "4", "price": "250"}],
    "none": ["external", "activity", "commissioned", "indirect"],
}
NET = 1_000


def request(**budget: Any) -> ProposalRequest:
    return ProposalRequest(
        current_state="지어낸 현재 상황",
        root_cause="지어낸 원인",
        limitation="지어낸 한계",
        goal="지어낸 목표",
        budget=Budget(**budget) if budget else None,
    )


@dataclass
class FakeRuns:
    """RunManager 가운데 유스케이스가 쓰는 것 — `set_budget` 은 준 칸만 바꾼다(진짜와 같다)."""

    req: ProposalRequest | None = field(default_factory=request)
    status_name: str = "drafted"
    draft_version: int = 1
    legacy: bool = False
    busy: bool = False
    calls: list[dict[str, Any]] = field(default_factory=list)

    async def status(self, user: str, run_id: str) -> Any:
        if self.req is None or (user, run_id) != (OWNER, RUN):
            raise RunNotFound(run_id)
        return SimpleNamespace(status=self.status_name, draft_version=self.draft_version)

    def is_legacy(self, state: Any) -> bool:
        return self.legacy

    def run_title(self, state: Any) -> str:
        return "지어낸 과제 제목"

    async def load_request(self, user: str, run_id: str) -> ProposalRequest:
        await self.status(user, run_id)
        return self.req  # type: ignore[return-value]

    async def set_budget(self, user: str, run_id: str, **change: Any) -> ProposalRequest:
        await self.status(user, run_id)
        self.calls.append(change)
        if self.busy:
            raise RunBusy(run_id)
        now = self.req.budget or Budget()  # type: ignore[union-attr]
        self.req = self.req.model_copy(  # type: ignore[union-attr]
            update={"budget": Budget.model_validate(now.model_dump() | change)}
        )
        return self.req


class FakeProjects:
    def __init__(self) -> None:
        self.docs: dict[str, WorkDoc] = {}

    def list_docs(self, user: str, *, project_id=None, kind=None) -> list[WorkDoc]:
        return [
            d for d in self.docs.values() if d.user == user and (kind is None or d.kind == kind)
        ]

    def ensure_project_for_run(self, user: str, run_id: str) -> Any:
        return SimpleNamespace(id="p-aaaaaaaaaaaa", started_on=None, due_on=None)

    def create_doc(self, user: str, *, kind, title="", project_id=None, content=None, meta=None):
        doc = WorkDoc(
            id=f"d-{len(self.docs):012d}",
            user=user,
            kind=kind,
            title=title,
            project_id=project_id,
            content=dict(content or {}),
            meta=dict(meta or {}),
            created_at=f"2027-01-01T00:00:{len(self.docs):02d}+00:00",
        )
        self.docs[doc.id] = doc
        return doc

    def save_doc(self, user: str, doc_id: str, *, base_version: int, content: dict) -> Any:
        doc = self.docs[doc_id]
        assert base_version == doc.version
        changed = content != doc.content
        if changed:
            doc = doc.model_copy(update={"content": content, "version": doc.version + 1})
            self.docs[doc_id] = doc
        return SimpleNamespace(doc=doc, saved=changed)


async def desk_with(runs: FakeRuns) -> tuple[BudgetDesk, WorkDoc]:
    desk = BudgetDesk(projects=FakeProjects(), runs=runs, settings=SETTINGS)
    opened = await desk.open_for_run(OWNER, RUN)
    assert opened.created is True
    return desk, opened.doc


async def save(desk: BudgetDesk, doc: WorkDoc, **change: Any):
    body = {"budget": BUDGET, "body_basis": "net", "account": "", "attach": True, **change}
    return await desk.save(OWNER, doc, base_version=doc.version, **body)


async def test_open_twice_returns_the_same_document_with_the_lock_mark():
    runs = FakeRuns()
    desk, doc = await desk_with(runs)
    again = await desk.open_for_run(OWNER, RUN)
    assert again.created is False and again.doc.id == doc.id
    assert doc.kind == KIND and doc.meta == {"run_id": RUN, "needs": [rules.CAP]}
    assert doc.title == "연구개발비 산출내역(안) — 지어낸 과제 제목"
    with pytest.raises(RunNotFound):
        await desk.open_for_run("staff:bbbbbbbbbbbb", RUN)  # 남의 제안서


async def test_two_requests_at_once_still_make_one_document():
    import asyncio

    class SlowRuns(FakeRuns):
        async def load_request(self, user: str, run_id: str) -> ProposalRequest:
            await asyncio.sleep(0)  # 다른 요청이 끼어들 틈
            return await super().load_request(user, run_id)

    desk = BudgetDesk(projects=FakeProjects(), runs=SlowRuns(), settings=SETTINGS)
    a, b = await asyncio.gather(desk.open_for_run(OWNER, RUN), desk.open_for_run(OWNER, RUN))
    assert a.doc.id == b.doc.id and sorted([a.created, b.created]) == [False, True]
    assert len(desk.projects.docs) == 1


async def test_save_writes_the_chosen_amount_through_set_budget():
    runs = FakeRuns()
    desk, doc = await desk_with(runs)
    out = await save(desk, doc, account="연구개발비")
    assert out.saved is True and out.sync.applied is True and out.sync.changed is True
    assert runs.calls == [{"amount_thousand_krw": NET, "account": "연구개발비"}]
    assert runs.req.budget == Budget(account="연구개발비", amount_thousand_krw=NET)
    # 다른 입력 칸은 그대로다
    assert runs.req.goal == "지어낸 목표"
    # 같은 값이면 제안서를 다시 건드리지 않는다
    runs.calls.clear()
    again = await save(desk, out.doc, account="연구개발비")
    assert again.saved is False and again.sync.applied is True and again.sync.changed is False
    assert runs.calls == []


@pytest.mark.parametrize(
    ("status", "version"),
    [
        ("interrupted", 0),  # 초안 전에 멈췄다
        ("failed", 0),
        ("drafted", 1),
        ("editing", 2),  # 저장하지 않은 임시 편집이 있어도 같다
        ("final_reviewed", 2),
        ("finalized", 3),
    ],
)
async def test_every_resting_state_takes_the_amount(status, version):
    runs = FakeRuns(status_name=status, draft_version=version)
    desk, doc = await desk_with(runs)
    out = await save(desk, doc)
    assert (out.sync.applied, out.sync.changed, out.sync.code) == (True, True, "")
    assert runs.req.budget == Budget(account="", amount_thousand_krw=NET)
    assert ("[최종 마무리]를 다시" in out.sync.note) is (status == "finalized")


async def test_busy_legacy_and_missing_proposals_are_told_and_untouched():
    runs = FakeRuns(busy=True)  # 쓰는 중·검토 중 — 제안서가 잡혀 있다
    desk, doc = await desk_with(runs)
    out = await save(desk, doc)
    assert out.saved is True and out.doc.version == 2  # 산출내역은 저장됐다
    assert (out.sync.applied, out.sync.changed, out.sync.code) == (False, False, "busy")
    assert out.sync.message == rules.block_message("busy") and runs.req.budget is None
    state = await desk.body_state(OWNER, out.doc)
    assert state["state"] == "differs" and state["wanted"] == NET and state["current"] is None
    runs.busy, runs.legacy, runs.calls = False, True, []
    old = await desk.sync_body(OWNER, out.doc)
    assert old.applied is False and old.code == "legacy" and runs.calls == []
    runs.req = None  # 제안서가 지워졌다
    gone = await desk.sync_body(OWNER, out.doc)
    assert gone.applied is False and gone.code == "no_run"
    assert (await desk.body_state(OWNER, out.doc))["state"] == "no_run"


async def test_unexpected_failure_keeps_the_estimate_and_says_try_again():
    class Broken(FakeRuns):
        async def set_budget(self, user: str, run_id: str, **change: Any) -> ProposalRequest:
            raise OSError("지어낸 디스크 오류")

    desk, doc = await desk_with(Broken())
    out = await save(desk, doc)
    assert out.saved is True and out.sync.code == "failed"
    assert "디스크" not in out.sync.message


async def test_unknown_amount_keeps_the_typed_amount_and_explains():
    runs = FakeRuns(req=request(account="연구개발비", amount_thousand_krw=30_000))
    desk, doc = await desk_with(runs)
    assert desk.content(doc).body_basis == "none"  # 손으로 적은 금액이 있다 — 덮지 않는 쪽에서 시작
    out = await save(desk, doc, body_basis="gross")  # 내부인건비를 몰라 총계를 낼 수 없다
    assert out.sync.applied is False and out.sync.changed is False
    assert "바꾸지 않았습니다" in out.sync.message and runs.calls == []
    assert runs.req.budget == Budget(account="연구개발비", amount_thousand_krw=30_000)


async def test_account_is_filled_but_never_cleared():
    runs = FakeRuns(req=request(account="기존 과목", amount_thousand_krw=5))
    desk, doc = await desk_with(runs)
    out = await save(desk, doc, body_basis="none", account="")
    assert runs.calls == [] and runs.req.budget.account == "기존 과목"  # 빈 값으로 지우지 않는다
    out = await save(desk, out.doc, body_basis="none", account="새 과목")
    assert runs.req.budget == Budget(account="새 과목", amount_thousand_krw=5)  # 금액은 그대로


async def test_estimate_for_run_gives_other_features_the_current_values():
    runs = FakeRuns()
    desk, doc = await desk_with(runs)
    assert desk.estimate_for_run(OWNER, "no-such-run") is None
    saved = await save(desk, doc, attach=False)
    found = desk.estimate_for_run(OWNER, RUN)
    assert found is not None and found.doc_id == doc.id and found.version == saved.doc.version
    assert found.content.attach is False and found.result.net_total.amount == NET
    assert await desk.has_run(OWNER, RUN) and not await desk.has_run(OWNER, "no-such-run")
    other = WorkDoc(id="d-999999999999", user=OWNER, kind="report")
    with pytest.raises(NotAnEstimate):
        desk.content(other)


# ── 별첨 원천 (ADR 0117) ─────────────────────────────────
async def test_appendix_source_follows_the_saved_estimate():
    desk, doc = await desk_with(FakeRuns())
    source = BudgetAppendixSource(desk)
    assert isinstance(source, AppendixSource)
    assert await source.appendices(OWNER, "no-such-run") == []  # 산출내역이 없다
    assert await source.appendices("staff:bbbbbbbbbbbb", RUN) == []  # 남의 것
    assert await source.appendices(OWNER, RUN) == []  # 막 만들었다 — 채운 내용이 없다
    assert desk.appendix_state(desk.content(doc)) == {
        "will_attach": False,
        "state": "empty",
        "message": "채운 내용이 없어 붙지 않습니다.",
    }
    saved = await save(desk, doc)
    (one,) = await source.appendices(OWNER, RUN)
    assert one.title == "연구개발비 산출내역(안)"
    assert desk.appendix_state(desk.content(saved.doc))["will_attach"] is True
    off = desk.set_attach(OWNER, saved.doc, base_version=saved.doc.version, attach=False)
    assert await source.appendices(OWNER, RUN) == []
    assert desk.appendix_state(desk.content(off))["state"] == "off"


async def test_set_attach_changes_nothing_else():
    runs = FakeRuns()
    desk, doc = await desk_with(runs)
    saved = await save(desk, doc, account="연구개발비", body_basis="gross")
    runs.calls.clear()
    off = desk.set_attach(OWNER, saved.doc, base_version=saved.doc.version, attach=False)
    assert off.version == saved.doc.version + 1
    assert off.content == saved.doc.content | {"attach": False} and runs.calls == []
    same = desk.set_attach(OWNER, off, base_version=off.version, attach=False)
    assert same.version == off.version  # 같은 값이면 버전이 오르지 않는다


async def test_estimate_that_cannot_become_a_table_raises_so_the_user_is_told():
    """말없이 빠지지 않는다 — RunManager 가 예외를 "붙이지 못했습니다" 알림으로 바꾼다."""
    desk, doc = await desk_with(FakeRuns())
    lines = "\n".join(f"{n}회" for n in range(11))  # 한 칸은 10줄까지
    budget = {"activity": {"printing": {"basis": lines, "amount": "5"}}}
    saved = await save(desk, doc, budget=budget)
    assert saved.saved is True
    with pytest.raises(AppendixUnavailable, match="인쇄비 산출근거"):
        await BudgetAppendixSource(desk).appendices(OWNER, RUN)
    assert "인쇄비 산출근거" in desk.appendix_problem(budget)
    state = desk.appendix_state(desk.content(saved.doc))
    assert (state["will_attach"], state["state"]) == (False, "refused")
    assert desk.appendix_problem({}) == "" and desk.appendix_problem(BUDGET) == ""


# ── 연구계획서로 넘길 값 ─────────────────────────────────
async def test_budget_for_plan_is_none_until_something_is_filled():
    desk, doc = await desk_with(FakeRuns())
    assert isinstance(desk, PlanBudgetPort)
    assert desk.budget_for_plan(OWNER, "no-such-run") is None
    assert desk.budget_for_plan(OWNER, RUN) is None  # 채운 내용이 없다
    await save(desk, doc)
    given = desk.budget_for_plan(OWNER, RUN)
    assert given["equipment"][0]["amount"] == str(NET)  # 4 × 250 — 산식 금액이 금액 칸에
    assert given["none"] == BUDGET["none"]
