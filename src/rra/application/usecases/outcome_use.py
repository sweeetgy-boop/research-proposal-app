"""고른 예상 성과(안)를 제안서·연구계획서에 쓰기 (ADR 0123) — 체크 제안·체크하기·본문에 넣기.

    use = OutcomeUse(settings=…, projects=ProjectManager, runs=RunManager, clock=…)
    view = await use.proposal_checks(owner, doc, run_id)      # 제안할 항목·까닭·이미 체크된 것
    out = await use.check_proposal(owner, doc, run_id, keys)  # 고른 항목만 확정값에 합친다
    out = await use.apply_proposal(owner, doc, run_id, base_version=3)   # 본문에 넣어 새 버전

- AI 를 부르지 않는다. 사용자가 단추를 눌렀을 때만 저장하고, 무엇을 제안하는지는
  `rules/outcome_checks`.
- 제안서의 체크는 확정값(`RunManager.add_confirmed` — 있던 체크를 지우지 않는다), 본문은 ④ 편집과
  같은 길(`RunManager.apply_edits` — 새 버전). 마무리했거나 검토·생성 중이면 막고 까닭을 준다.
- 연구계획서는 그 문서의 저장 규칙(`guard`)을 지나 `base_version` 으로 저장한다.
- 무엇을 체크했고 어느 제안서에 넣었는지는 예상 성과 문서의 새 칸 `checked`·`applied_proposals`
  에만 남긴다 — 확정값·계획서 값의 꼴은 그대로다(직전 코드로 되돌려도 그대로 열린다).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from rra.application.ports.run_store import RunBusy
from rra.application.services.run_manager import ConfirmRejected, EditRejected, VersionConflict
from rra.application.usecases.outcomes import (
    CONFLICT,
    NOT_A_PLAN,
    NotAPlan,
    PlanConflict,
    ProjectMismatch,
)
from rra.domain.models.outcomes import PLAN_KIND, CheckRecord, OutcomesSettings, ProposalRecord
from rra.domain.models.review import EditRequest, SectionEdit
from rra.domain.rules import outcome_checks as checks
from rra.domain.rules import outcomes as rules
from rra.domain.rules.utilization import UTILIZATION_KEY

PLAN_CHECKS = "utilization_methods"  # 별지 제3호서식의 체크 칸
EDIT_NOTE = "예상 성과(안)에서 고른 것을 기대효과·활용계획에 넣음"
CANNOT_SAVE = "지금은 제안서에 저장할 수 없습니다. 잠시 뒤 다시 시도해 주십시오."


class ProposalBlocked(ValueError):
    """지금 제안서에 저장할 수 없다(마무리됨·검토 중·초안 없음 …) — REST 는 409."""


@dataclass
class ChecksView:
    target: str  # proposal | plan
    version: int  # 대상 문서의 지금 버전
    rows: list[checks.CheckRow]
    left: list[str] = field(default_factory=list)  # 전에 여기서 체크했는데 지금 고른 것과 무관
    blocked: str | None = None  # 체크를 저장할 수 없는 까닭
    body_blocked: str | None = None  # 본문에 넣을 수 없는 까닭
    to_add: int = 0  # 넣기를 누르면 들어갈 줄 수
    held: list[str] = field(default_factory=list)  # 전에 넣었는데 그 줄이 지금 글에 없는 성과


@dataclass
class CheckResult:
    view: ChecksView
    outcomes: Any  # 기록을 더한 예상 성과 문서
    added: list[str]  # 새로 체크한 항목 key


@dataclass
class ProposalApplied:
    outcomes: Any
    version: int
    added: int
    over: list[dict[str, Any]]  # 상한을 넘은 항목 {title, chars, limit} — 막지 않고 알린다
    held: list[str] = field(default_factory=list)  # 전에 넣은 성과라 다시 넣지 않은 것


def _values(plan_doc: Any) -> dict[str, Any]:
    values = (plan_doc.content or {}).get("values")
    return dict(values) if isinstance(values, Mapping) else {}


def _checked(values: Mapping[str, Any]) -> list[str]:
    raw = values.get(PLAN_CHECKS)
    return [k for k in raw if isinstance(k, str)] if isinstance(raw, list) else []


class OutcomeUse:
    def __init__(
        self,
        *,
        settings: OutcomesSettings,
        projects: Any,  # ProjectManager
        runs: Any,  # RunManager
        clock: Callable[[], str],
    ):
        self.settings = settings
        self.projects = projects
        self.runs = runs
        self.clock = clock

    # ── 제안서 ───────────────────────────────────────────
    async def _proposal(self, owner: str, doc: Any, run_id: str) -> Any:
        """그 제안서의 지금 초안. 예상 성과 문서가 다른 과제의 것이면 ProjectMismatch."""
        view = await self.runs.get_draft(owner, run_id)
        project = self.projects.ensure_project_for_run(owner, run_id)
        if doc.project_id and doc.project_id != project.id:
            raise ProjectMismatch(run_id)
        return view

    async def proposal_checks(self, owner: str, doc: Any, run_id: str) -> ChecksView:
        view = await self._proposal(owner, doc, run_id)
        content = rules.read_content(doc.content)
        confirmed = dict(view.confirmation.choices) if view.confirmation else {}
        checked = list(confirmed.get(UTILIZATION_KEY) or [])
        blocked = checks.proposal_block(view.state.status, legacy=view.legacy)
        texts = _texts(view.sections)
        insert = checks.to_insert(
            self.settings, content, _flat(texts), checks.inserted_in_proposal(content, run_id)
        )
        return ChecksView(
            target="proposal",
            version=view.version,
            rows=checks.check_rows(self.settings, content, checked),
            left=checks.left_over(self.settings, content, "proposal", run_id, checked),
            blocked=blocked,
            body_blocked=blocked
            or (checks.UNSAVED if view.has_working else None)
            or checks.body_block(texts, self.runs.generate.rules.titles),
            to_add=insert.count,
            held=list(insert.held),
        )

    async def check_proposal(
        self, owner: str, doc: Any, run_id: str, keys: Sequence[str]
    ) -> CheckResult:
        """고른 항목을 제안서의 확정값에 더한다. 있던 체크는 그대로다."""
        view = await self.proposal_checks(owner, doc, run_id)
        if view.blocked:
            raise ProposalBlocked(view.blocked)
        wanted = checks.picked_keys(view.rows, keys)
        try:
            added = await self.runs.add_confirmed(owner, run_id, UTILIZATION_KEY, wanted)
        except ConfirmRejected as exc:
            raise ProposalBlocked(CANNOT_SAVE) from exc
        mine = self._record(owner, doc, "proposal", run_id, added)
        return CheckResult(await self.proposal_checks(owner, mine, run_id), mine, added)

    async def apply_proposal(
        self, owner: str, doc: Any, run_id: str, *, base_version: int, again: bool = False
    ) -> ProposalApplied:
        """고른 성과의 줄을 기대효과(기술혁신 측면)·실용화 계획 끝에 덧붙여 새 버전으로. 전에 넣은
        성과는 `again` 일 때만 다시 넣는다."""
        view = await self._proposal(owner, doc, run_id)
        content = rules.read_content(doc.content)
        if not content.all_chosen():
            raise rules.OutcomesInputError(rules.NOTHING_CHOSEN)
        texts = _texts(view.sections)
        blocked = (
            checks.proposal_block(view.state.status, legacy=view.legacy)
            or (checks.UNSAVED if view.has_working else None)
            or checks.body_block(texts, self.runs.generate.rules.titles)
        )
        if blocked:
            raise ProposalBlocked(blocked)
        if base_version != view.version:
            raise PlanConflict(CONFLICT)
        insert = checks.to_insert(
            self.settings,
            content,
            _flat(texts),
            checks.inserted_in_proposal(content, run_id),
            again=again,
        )
        new = dict(zip(checks.PROPOSAL_KEYS, (insert.effect, insert.use), strict=True))
        version, sections, mine = view.version, view.sections, doc
        if insert.count:
            edits = EditRequest(
                sections=[
                    SectionEdit(section=key, texts=[*texts[key], *ls])
                    for key, ls in new.items()
                    if ls
                ],
                base_version=base_version,
                note=EDIT_NOTE,
            )
            try:
                saved = await self.runs.apply_edits(owner, run_id, edits)
            except VersionConflict as exc:
                raise PlanConflict(CONFLICT) from exc
            except (EditRejected, RunBusy) as exc:
                raise ProposalBlocked(CANNOT_SAVE) from exc
            version, sections = saved.version, saved.sections
            record = ProposalRecord(
                run_id=run_id, version=version, ids=list(insert.ids), at=self.clock()
            )
            mine = self._append(owner, doc.id, "applied_proposals", record)
        return ProposalApplied(
            mine, version, insert.count, self._over(sections), list(insert.held)
        )

    def _over(self, sections: Sequence[Any]) -> list[dict[str, Any]]:
        lint = self.runs.generate.rules
        out = []
        for s in sections:
            limit = lint.max_chars.get(s.key)
            if s.key in checks.PROPOSAL_KEYS and limit and len(s.text) > limit:
                title = lint.titles.get(s.key, "")
                out.append({"title": title, "chars": len(s.text), "limit": limit})
        return out

    # ── 연구계획서 ────────────────────────────────────────
    def plan_checks(self, doc: Any, plan_doc: Any) -> ChecksView:
        if getattr(plan_doc, "kind", None) != PLAN_KIND:
            raise NotAPlan(NOT_A_PLAN)
        content = rules.read_content(doc.content)
        values = _values(plan_doc)
        checked = _checked(values)
        insert = checks.to_insert(
            self.settings,
            content,
            rules.plan_lines(plan_doc.content),
            checks.inserted_in_plan(content, plan_doc.id, plan_doc.content),
        )
        return ChecksView(
            target="plan",
            version=plan_doc.version,
            rows=checks.check_rows(self.settings, content, checked),
            left=checks.left_over(self.settings, content, "plan", plan_doc.id, checked),
            to_add=insert.count,
            held=list(insert.held),
        )

    def check_plan(
        self,
        owner: str,
        doc: Any,
        plan_doc: Any,
        keys: Sequence[str],
        *,
        base_version: int,
        guard: Callable[[dict[str, Any]], dict[str, Any]],
    ) -> tuple[CheckResult, Any]:
        """고른 항목을 연구계획서의 '실용화방안(해당 항목)' 칸에 더한다 → (결과, 계획서 문서)."""
        view = self.plan_checks(doc, plan_doc)
        if base_version != plan_doc.version:
            raise PlanConflict(CONFLICT)
        wanted = checks.picked_keys(view.rows, keys)
        values = _values(plan_doc)
        have = _checked(values)
        added = [k for k in wanted if k not in have]
        plan = plan_doc
        if added:
            content = {
                **dict(plan_doc.content or {}),
                "values": {**values, PLAN_CHECKS: checks.merged(have, added)},
            }
            plan = self.projects.save_doc(
                owner, plan_doc.id, base_version=base_version, content=guard(content)
            ).doc
        mine = self._record(owner, doc, "plan", plan_doc.id, added)
        return CheckResult(self.plan_checks(mine, plan), mine, added), plan

    # ── 기록 ──────────────────────────────────────────────
    def _record(self, owner: str, doc: Any, target: str, target_id: str, added: list[str]) -> Any:
        """새로 체크한 것이 있을 때만 예상 성과 문서에 남긴다(그 사이 바뀐 문서를 덮지 않게 새로
        읽는다)."""
        if not added:
            return doc
        record = CheckRecord(target=target, id=target_id, keys=added, at=self.clock())  # type: ignore[arg-type]
        return self._append(owner, doc.id, "checked", record)

    def _append(self, owner: str, doc_id: str, key: str, record: Any) -> Any:
        now = self.projects.get_doc(owner, doc_id)
        rows = getattr(rules.read_content(now.content), key)
        return self.projects.save_doc(
            owner,
            now.id,
            base_version=now.version,
            content={**dict(now.content or {}), key: checks.with_record(rows, record)},
        ).doc


def _texts(sections: Sequence[Any]) -> dict[str, list[str]]:
    return {s.key: [x.text for x in s.sentences] for s in sections}


def _flat(texts: Mapping[str, Sequence[str]]) -> list[str]:
    return [t for lines in texts.values() for t in lines]
