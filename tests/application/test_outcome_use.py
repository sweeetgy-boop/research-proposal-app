"""고른 예상 성과(안) → 연구계획서 체크 (ADR 0123) — 저장은 그 문서의 저장 규칙을 지난다."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from rra.application.ports.run_store import RunBusy
from rra.application.usecases.outcome_use import PLAN_CHECKS, OutcomeUse, ProposalBlocked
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


# ── 제안서 ────────────────────────────────────────────────
KEYS = ("expected_technology", "utilization")


def section(key, *texts):
    return SimpleNamespace(
        key=key, sentences=[SimpleNamespace(text=t) for t in texts], text="\n".join(texts)
    )


class Runs:
    """제안서 하나 — 편집은 새 버전."""

    def __init__(self, *, limit=1000, **texts):
        rules = SimpleNamespace(
            titles={"expected_technology": "기술혁신 측면", "utilization": "활용계획"},
            max_chars={KEYS[0]: limit, "objective": 1},
        )
        self.generate = SimpleNamespace(rules=rules)
        body = {"objective": ["목적."], **{k: ["본문."] for k in KEYS}, **texts}
        self.sections = [section(k, *v) for k, v in body.items()]
        self.version, self.fail = 1, None

    def _view(self):
        return SimpleNamespace(
            state=SimpleNamespace(status="drafted"),
            legacy=False,
            has_working=False,
            confirmation=None,
            version=self.version,
            sections=self.sections,
        )

    async def get_draft(self, owner, run_id):
        return self._view()

    async def apply_edits(self, owner, run_id, edits):
        if self.fail:
            raise self.fail
        new = {e.section: e.texts for e in edits.sections}
        self.sections = [section(s.key, *new[s.key]) if s.key in new else s for s in self.sections]
        self.version += 1
        return self._view()

    def lines(self, key):
        return [x.text for s in self.sections if s.key == key for x in s.sentences]


def proposal(**kw):
    _, projects, outcomes, _ = setup()
    projects.ensure_project_for_run = lambda owner, run_id: SimpleNamespace(id="p-1")
    runs = Runs(**kw)
    use = OutcomeUse(settings=CFG, projects=projects, runs=runs, clock=lambda: "t")
    return use, projects, runs, outcomes


@pytest.mark.parametrize("empty", KEYS)
async def test_an_empty_section_blocks_the_body_with_its_name(empty):
    use, projects, runs, doc_ = proposal(**{empty: []})
    view = await use.proposal_checks("u", doc_, "r-1")
    assert view.blocked is None and runs.generate.rules.titles[empty] in view.body_blocked
    with pytest.raises(ProposalBlocked, match=runs.generate.rules.titles[empty]):
        await use.apply_proposal("u", doc_, "r-1", base_version=1)
    assert runs.version == 1 and projects.saves == []


async def test_over_the_limit_is_told_for_the_two_sections_only():
    use, _, runs, doc_ = proposal(limit=20)
    out = await use.apply_proposal("u", doc_, "r-1", base_version=1)
    chars = len("\n".join(runs.lines("expected_technology")))
    assert out.over == [{"title": "기술혁신 측면", "chars": chars, "limit": 20}]  # 목적은 아니다
    use, _, _, doc_ = proposal(limit=len("\n".join(runs.lines("expected_technology"))))
    assert (await use.apply_proposal("u", doc_, "r-1", base_version=1)).over == []  # 딱 상한


async def test_a_busy_proposal_is_blocked_and_leaves_no_record():
    use, projects, runs, doc_ = proposal()
    runs.fail = RunBusy("r-1")
    with pytest.raises(ProposalBlocked, match="지금은 제안서에 저장할 수 없습니다"):
        await use.apply_proposal("u", doc_, "r-1", base_version=1)
    assert projects.saves == []


async def test_an_edited_line_is_held_and_a_revert_can_be_filled_again():
    use, projects, runs, doc_ = proposal()
    one = content(chosen=(), more=("manual-1",)).model_dump(mode="json")
    doc_ = projects.docs["d-o"] = doc("d-o", "expected_outcomes", one)
    before = runs.sections
    out = await use.apply_proposal("u", doc_, "r-1", base_version=1)
    assert out.added == 2 and out.held == []
    assert out.outcomes.content["applied_proposals"][0] == {
        "run_id": "r-1",
        "version": 2,
        "ids": ["manual-1"],
        "at": "t",
    }
    # 사용자가 기대효과 줄을 고쳤다 — 다시 넣지 않고 이름을 알린다
    runs.sections = [
        section(s.key, "본문.", "매뉴얼을 만든다.") if s.key == KEYS[0] else s
        for s in runs.sections
    ]
    view = await use.proposal_checks("u", out.outcomes, "r-1")
    assert view.to_add == 0 and view.held == ["매뉴얼·지침 「점검 책」"]
    held = await use.apply_proposal("u", out.outcomes, "r-1", base_version=2)
    assert (held.added, held.version, held.held) == (0, 2, view.held)
    # 전 버전으로 되돌렸다 — 알린 뒤 사용자가 누르면 다시 들어간다
    runs.sections = before
    again = await use.apply_proposal("u", out.outcomes, "r-1", base_version=2, again=True)
    assert again.added == 2 and runs.lines(KEYS[0])[-1].startswith("예상 성과(안):")
    # 다른 제안서에는 기록이 없다
    runs.sections = before
    other = await use.proposal_checks("u", again.outcomes, "r-2")
    assert other.to_add == 2 and other.held == []


async def test_the_record_names_only_what_went_in():
    """고른 것이 모두가 아니라 이번에 실제로 넣은 것만 — 이미 글에 있던 성과는 기록하지 않는다."""
    use, projects, runs, _ = proposal()
    one = content(chosen=(), more=("manual-1",)).model_dump(mode="json")
    first = await use.apply_proposal("u", doc("d-o", "x", one), "r-1", base_version=1)
    assert first.added == 2
    both = content(chosen=("patent-1",), more=("manual-1",)).model_dump(mode="json")
    now = projects.docs["d-o"] = doc("d-o", "expected_outcomes", both)
    out = await use.apply_proposal("u", now, "r-1", base_version=2)
    assert out.added == 2 and out.held == []
    assert [r["ids"] for r in out.outcomes.content["applied_proposals"]] == [["patent-1"]]


async def test_the_record_does_not_overwrite_what_changed_meanwhile():
    use, projects, runs, doc_ = proposal()
    newer = {**doc_.content, "more_chosen": ["manual-1", "facility-1"]}  # 그 사이 다른 창에서 고름
    projects.save_doc("u", "d-o", base_version=1, content=newer)
    out = await use.apply_proposal("u", doc_, "r-1", base_version=1)  # 옛 문서로 눌렀다
    assert out.outcomes.content["more_chosen"] == ["manual-1", "facility-1"]
    assert out.outcomes.version == 3 and out.outcomes.content["applied_proposals"]


def test_plan_insert_records_every_kind_and_holds_edited_lines():
    from rra.application.usecases.outcomes import OutcomeDesk

    _, projects, _, plan = setup()
    body = content(more=("manual-1",)).model_dump(mode="json")
    outcomes = projects.docs["d-o"] = doc("d-o", "expected_outcomes", body)
    desk = OutcomeDesk.__new__(OutcomeDesk)
    desk.settings, desk.projects, desk.clock = CFG, projects, lambda: "t"
    put = lambda o, p, **kw: desk.apply(  # noqa: E731
        "u", o, p, base_version=p.version, guard=lambda c: c, **kw
    )
    out = put(outcomes, plan)
    assert out.added == 4 and out.held == []
    assert out.outcomes.content["applied"][-1]["ids"] == ["patent-1", "manual-1"]  # 새 종류도
    values = dict(out.plan.doc.content["values"])
    values["effect_technical"] = ["고친 줄", values["effect_technical"][1]]
    saved = projects.save_doc("u", "d-p", base_version=2, content={"values": values}).doc
    held = put(out.outcomes, saved)
    assert held.added == 0 and held.held == ["특허 「배수 장치」"]
    assert held.plan.doc is saved and held.outcomes is out.outcomes  # 새 버전을 만들지 않았다
    again = put(out.outcomes, saved, again=True)
    assert again.added == 1 and again.plan.doc.version == saved.version + 1
