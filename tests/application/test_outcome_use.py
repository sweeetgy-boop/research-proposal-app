"""고른 예상 성과(안) → 연구계획서 체크 (ADR 0123) — 저장은 그 문서의 저장 규칙을 지난다."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from rra.application.usecases.outcome_use import PLAN_CHECKS, OutcomeUse
from rra.application.usecases.outcomes import NotAPlan, PlanConflict
from tests.domain.test_outcome_checks import CFG, content


class Projects:
    def __init__(self, *docs):
        self.docs = {d.id: d for d in docs}
        self.saves: list[str] = []

    def get_doc(self, owner, doc_id):
        return self.docs[doc_id]

    def save_doc(self, owner, doc_id, *, base_version, content):
        old = self.docs[doc_id]
        assert base_version == old.version
        new = SimpleNamespace(**{**vars(old), "content": content, "version": old.version + 1})
        self.docs[doc_id] = new
        self.saves.append(doc_id)
        return SimpleNamespace(doc=new)


def doc(id_, kind, body, version=1):
    return SimpleNamespace(id=id_, kind=kind, content=body, version=version, project_id="p-1")


def setup(checked=("commercialization",)):
    outcomes = doc("d-o", "expected_outcomes", content(more=("manual-1",)).model_dump(mode="json"))
    plan = doc("d-p", "research_plan", {"values": {PLAN_CHECKS: list(checked)}, "budget": 1})
    projects = Projects(outcomes, plan)
    use = OutcomeUse(settings=CFG, projects=projects, runs=None, clock=lambda: "t")
    return use, projects, outcomes, plan


def test_plan_checks_pass_the_save_rule_of_the_plan():
    use, projects, outcomes, plan = setup()

    def guard(body):
        assert body["values"][PLAN_CHECKS] == ["manual", "commercialization"]
        return {**body, "seen": True}

    result, saved = use.check_plan("u", outcomes, plan, ["manual"], base_version=1, guard=guard)
    assert result.added == ["manual"] and saved.version == 2
    assert saved.content["seen"] is True and saved.content["budget"] == 1  # 규칙이 돌려준 것을 저장
    assert projects.docs["d-o"].content["checked"][0]["keys"] == ["manual"]


def test_nothing_new_saves_nothing_and_an_old_version_is_refused():
    use, projects, outcomes, plan = setup(checked=("manual",))
    args = ("u", outcomes, plan, ["manual"])
    result, saved = use.check_plan(*args, base_version=1, guard=lambda c: c)
    assert result.added == [] and saved is plan and projects.saves == []
    with pytest.raises(PlanConflict):
        use.check_plan(*args, base_version=0, guard=lambda c: c)
    with pytest.raises(NotAPlan):
        use.plan_checks(outcomes, doc("d-x", "report", {}))
