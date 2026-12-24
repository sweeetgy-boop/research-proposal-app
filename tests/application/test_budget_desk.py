"""예상 연구비(안) 유스케이스(ADR 0115) — 본문 금액 써 넣기의 갈래. 가짜 RunManager·가짜 과제 폴더
(실제 저장·AI 없음). 숫자는 지어낸 것이다.

본문 금액은 RunManager 의 "양식 칸만 바뀜 → 입력만 저장" 갈래로만 넣는다 — 섹션을 다시 쓰는 길로
새지 않는지, 넣지 못하는 상태에서 제안서를 건드리지 않는지를 본다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from rra.application.ports.run_store import RunBusy, RunNotFound
from rra.application.usecases.budget import KIND, BudgetDesk, EstimateLocked, NotAnEstimate
from rra.domain.models.budget import BudgetSettings
from rra.domain.models.project import WorkDoc
from rra.domain.models.request import Budget, ProposalRequest
from rra.domain.rules import budget_estimate as rules
from rra.domain.rules import request_change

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
    """RunManager 가운데 유스케이스가 쓰는 것 — 진짜와 같은 규칙으로 바뀐 칸을 센다."""

    req: ProposalRequest | None = field(default_factory=request)
    status_name: str = "drafted"
    draft_version: int = 1
    legacy: bool = False
    working: Any = None
    busy: bool = False
    extra_sections: list[str] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    saved_only: bool = True
    claimed: bool = False  # 다시 쓰기가 제안서를 잡고 있다

    @property
    def store(self) -> Any:
        return self

    def claim(self, user: str, run_id: str) -> Any:
        if self.claimed:
            raise RunBusy(run_id)
        self.claimed = True
        return SimpleNamespace(release=lambda: setattr(self, "claimed", False))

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

    async def load_working(self, user: str, run_id: str) -> Any:
        return self.working

    async def request_change_preview(self, user, run_id, req) -> dict[str, Any]:
        self.calls.append("preview")
        fields = request_change.changed_fields(
            self.req.model_dump(mode="json"), req.model_dump(mode="json")
        )
        return {"fields": fields, "sections": list(self.extra_sections), "can_regenerate": True}

    async def regenerate(self, user, run_id, req, *, mode: str = "sections") -> Any:
        self.calls.append(f"regenerate:{mode}")
        assert self.claimed  # 제안서를 잡은 채로 넣는다
        if self.busy:
            raise RunBusy(run_id)
        if self.saved_only:
            self.req = req
        return SimpleNamespace(saved_only=self.saved_only)


class FakeProjects:
    def __init__(self) -> None:
        self.docs: dict[str, WorkDoc] = {}
        self.locked: list[Any] = []
        self.run_ids = [RUN]

    def list_docs(self, user: str, *, project_id=None, kind=None) -> list[WorkDoc]:
        return [
            d for d in self.docs.values() if d.user == user and (kind is None or d.kind == kind)
        ]

    def locked_docs(self, user: str) -> list[Any]:
        return list(self.locked)

    def project_of_run(self, user: str, run_id: str) -> Any:
        links = [SimpleNamespace(source="run", doc_id=r) for r in self.run_ids]
        return SimpleNamespace(id="p-aaaaaaaaaaaa", documents=links)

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


async def test_save_writes_the_chosen_amount_through_the_form_only_path():
    runs = FakeRuns()
    desk, doc = await desk_with(runs)
    out = await save(desk, doc, account="연구개발비")
    assert out.saved is True and out.sync.applied is True and out.sync.changed is True
    assert runs.calls == ["preview", "regenerate:sections"]
    assert runs.req.budget == Budget(account="연구개발비", amount_thousand_krw=NET)
    # 다른 입력 칸은 그대로다
    assert runs.req.goal == "지어낸 목표"
    # 같은 값이면 제안서를 다시 건드리지 않는다
    runs.calls.clear()
    again = await save(desk, out.doc, account="연구개발비")
    assert again.saved is False and again.sync.applied is True and again.sync.changed is False
    assert runs.calls == []


async def test_never_takes_the_path_that_rewrites_sections():
    """미리 보기가 다시 쓸 섹션을 알리면(양식 칸만 바뀐 것이 아니면) 저장 길을 부르지 않는다."""
    runs = FakeRuns(extra_sections=["objective"])
    desk, doc = await desk_with(runs)
    out = await save(desk, doc)
    assert out.saved is True  # 산출내역은 저장됐다
    assert out.sync.applied is False and out.sync.code == "failed"
    assert runs.calls == ["preview"] and runs.req.budget is None


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"status_name": "final_reviewing"}, "reviewing"),
        ({"status_name": "draft_reviewing"}, "reviewing"),
        ({"status_name": "running", "draft_version": 0}, "busy"),
        ({"status_name": "failed", "draft_version": 0}, "no_draft"),
        ({"status_name": "interrupted"}, "not_editable"),
        ({"working": {"sections": []}}, "working"),
        ({"legacy": True}, "legacy"),
    ],
)
async def test_blocked_states_leave_the_proposal_untouched(change, code):
    runs = FakeRuns()
    desk, doc = await desk_with(runs)
    for key, value in change.items():
        setattr(runs, key, value)
    out = await save(desk, doc)
    assert out.saved is True and out.doc.version == 2
    assert (out.sync.applied, out.sync.changed, out.sync.code) == (False, False, code)
    assert out.sync.message == rules.block_message(code)
    assert runs.calls == [] and runs.req.budget is None
    state = await desk.body_state(OWNER, out.doc)
    assert state["state"] == "differs" and state["wanted"] == NET and state["current"] is None


async def test_busy_run_and_missing_run_are_told():
    runs = FakeRuns(busy=True)
    desk, doc = await desk_with(runs)
    out = await save(desk, doc)
    assert out.sync.code == "busy" and runs.req.budget is None
    runs.req = None  # 제안서가 지워졌다
    gone = await desk.sync_body(OWNER, out.doc)
    assert gone.applied is False and gone.code == "no_run"
    assert (await desk.body_state(OWNER, out.doc))["state"] == "no_run"


async def test_amount_is_not_written_while_the_proposal_is_being_rewritten():
    """다시 쓰기는 끝에 자기가 받은 입력을 통째로 저장한다 — 그 사이에 넣으면 사라지므로 넣지
    않고 알린다. 끝난 뒤 다시 저장하면 들어간다."""
    runs = FakeRuns(claimed=True)
    desk, doc = await desk_with(runs)
    out = await save(desk, doc)
    assert out.saved is True and (out.sync.applied, out.sync.code) == (False, "busy")
    assert "끝난 뒤 다시 저장" in out.sync.message
    assert runs.calls == [] and runs.req.budget is None
    runs.claimed = False
    again = await save(desk, out.doc)
    assert again.saved is False and again.sync.applied is True
    assert runs.req.budget.amount_thousand_krw == NET
    assert runs.claimed is False  # 놓아 준다


async def test_a_result_that_did_not_save_is_not_a_success():
    runs = FakeRuns(saved_only=False)
    desk, doc = await desk_with(runs)
    out = await save(desk, doc)
    assert (out.sync.applied, out.sync.changed, out.sync.code) == (False, False, "failed")
    assert runs.claimed is False


async def test_account_with_extra_spaces_is_left_alone():
    runs = FakeRuns(req=request(account="연구  개발비", amount_thousand_krw=NET))
    desk, doc = await desk_with(runs)
    out = await save(desk, doc, account="연구 개발비")
    assert out.sync.applied is True and runs.calls == []
    assert (await desk.body_state(OWNER, out.doc))["state"] == "matched"


async def test_replacing_an_amount_is_told_in_one_line():
    runs = FakeRuns(req=request(amount_thousand_krw=4_000))
    desk, doc = await desk_with(runs)
    out = await save(desk, doc)
    assert out.sync.message == "본문 소요예산을 4,000천원에서 1,000천원으로 바꿨습니다."
    again = await save(desk, out.doc)
    assert again.sync.changed is False and again.sync.message == ""


# ── 잠긴 산출내역 ───────────────────────────────────────────
OTHER = "20270101000000-00000002"


def locked_doc(title: str, project_id: str | None = "p-aaaaaaaaaaaa", kind: str = KIND) -> Any:
    doc = WorkDoc(id="d-999999999999", user=OWNER, kind=kind, title=title, project_id=project_id)
    return SimpleNamespace(doc=doc, reason="unknown_need")


class TwoRuns(FakeRuns):
    """한 과제에 제안서가 둘 — 제목이 다르다."""

    async def status(self, user: str, run_id: str) -> Any:
        if run_id == OTHER:
            return SimpleNamespace(status="drafted", draft_version=1, title="다른 제안서")
        return await super().status(user, run_id)

    def run_title(self, state: Any) -> str:
        return getattr(state, "title", "지어낸 과제 제목")


MINE = rules.title_for("지어낸 과제 제목")


@pytest.mark.parametrize(
    ("locked", "blocked"),
    [
        (locked_doc(MINE), True),
        (locked_doc("제목을 고친 산출내역"), True),  # 어느 제안서의 것인지 모른다 — 막는 쪽
        (locked_doc(rules.title_for("다른 제안서")), False),
        (locked_doc(MINE, None), True),  # 과제에서 떨어진 문서
        (locked_doc("남의 과제의 산출내역", "p-bbbbbbbbbbbb"), False),
        (locked_doc(MINE, kind="report"), False),
    ],
)
async def test_a_locked_estimate_stops_a_second_one(locked, blocked):
    desk = BudgetDesk(projects=FakeProjects(), runs=TwoRuns(), settings=SETTINGS)
    desk.projects.run_ids = [RUN, OTHER]
    desk.projects.locked = [locked]
    found = await desk.locked_for_run(OWNER, RUN)
    assert (found is not None) is blocked
    if not blocked:
        assert (await desk.open_for_run(OWNER, RUN)).created is True
        return
    with pytest.raises(EstimateLocked, match="지금 버전에서 열 수 없습니다"):
        await desk.open_for_run(OWNER, RUN)
    assert desk.projects.docs == {}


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
