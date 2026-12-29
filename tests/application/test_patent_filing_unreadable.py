"""읽지 못하면 홍보문 주의 쪽으로 (E1 검토 반영, ADR 0104 덧붙임) — 실제 파일 저장소(FileRunStore,
tmp_path)에 지어낸 과제·문서를 두고 파일을 일부러 깨뜨린다.

- 특허 문서 `doc.json` 이 깨져도 저장된 과제 연결이 남아 `patent_filing` 은 (True, False).
- 출원 표시 파일이 깨지면 문서 없이 표시만 켰던 과제도 (True, False).
- 과제 파일이 깨지면 (True, False), 없는 과제는 (False, False).
- 연결된 예상 성과(안) 문서를 읽지 못하면 `chose_patent` 은 True.
- 제안서에서 옮긴 과제는 되돌린 뒤 같은 제안서로 다시 옮겨지면 표시가 다시 붙는다.
"""

from __future__ import annotations

from datetime import date

import pytest

from rra.adapters.patents import FilePatentFilingStore
from rra.adapters.runs import FileRunStore
from rra.application.services.patent_filing import PatentFiling
from rra.application.services.project_manager import ProjectManager
from rra.application.services.run_titles import StoredRuns
from rra.application.usecases.outcomes import OutcomeDesk
from rra.domain.models import ProposalRequest
from rra.domain.models.project import ProjectSettings

OWNER = "u1"
TODAY = date(2026, 12, 21)
REQ = dict(
    current_state="지어낸 선로 배수 불량",
    root_cause="배수로 막힘",
    limitation="점검 주기가 길다",
    goal="배수 개선",
)
CANDS = [
    {"id": "patent-1", "branch": "patent", "title": "지어낸 특허 후보"},
    {"id": "paper-1", "branch": "paper", "title": "지어낸 논문 후보"},
]


class Clock:
    def __init__(self):
        self.n = 0

    def __call__(self) -> str:
        self.n += 1
        return f"2026-12-21T00:00:{self.n:02d}+00:00"


@pytest.fixture
def env(tmp_path):
    store = FileRunStore(tmp_path / "runs")
    tokens = iter(f"{i:012d}" for i in range(1, 10_000))
    manager = ProjectManager(
        store,
        StoredRuns(store),
        settings=ProjectSettings(),
        clock=Clock(),
        today=lambda: TODAY,
        new_token=lambda _size: next(tokens),
    )
    marks = FilePatentFilingStore(tmp_path / "data" / "patents" / "filing")
    filing = PatentFiling(marks, manager, project_store=store, today=lambda: TODAY)
    outcomes = OutcomeDesk.__new__(OutcomeDesk)  # chose_patent 은 과제 폴더·저장소만 쓴다
    outcomes.projects, outcomes.project_store = manager, store
    return tmp_path, store, manager, filing, outcomes


def doc_json(tmp_path, doc_id: str):
    return tmp_path / "runs" / OWNER / "_docs" / doc_id / "doc.json"


def test_broken_patent_doc_keeps_the_caution(env):
    tmp_path, store, manager, filing, _ = env
    pid = manager.create_project(OWNER, "지어낸 과제").id
    doc = manager.create_doc(OWNER, kind="prior_art", title="조사서", project_id=pid)
    assert filing.patent_filing(OWNER, pid) == (True, False)

    doc_json(tmp_path, doc.id).write_text("{broken", encoding="utf-8")
    # 정리된 과제는 못 읽은 문서의 연결을 버리지만, 저장된 과제 파일의 연결은 그대로다
    assert "prior_art" not in manager.get_project(OWNER, pid).kinds()
    assert [d.kind for d in store.load_project(OWNER, pid).documents] == ["prior_art"]
    assert filing.patent_filing(OWNER, pid) == (True, False)
    assert filing.status(OWNER, manager.get_project(OWNER, pid)).has_patent_docs is True

    # 표시를 켜면 (True, True) — 문서가 깨져 있어도
    filing.set(OWNER, manager.get_project(OWNER, pid), filed=True)
    assert filing.patent_filing(OWNER, pid) == (True, True)


def test_deleted_patent_doc_is_not_counted(env):
    _, _, manager, filing, _ = env
    pid = manager.create_project(OWNER, "지어낸 과제").id
    doc = manager.create_doc(OWNER, kind="patent_spec", title="명세서", project_id=pid)
    manager.delete_doc(OWNER, doc.id)  # 연결을 끊는다
    assert filing.patent_filing(OWNER, pid) == (False, False)


def test_broken_mark_file_turns_into_caution_even_without_patent_docs(env):
    tmp_path, _, manager, filing, _ = env
    project = manager.create_project(OWNER, "앱 밖에서 출원한 지어낸 과제")
    filing.set(OWNER, project, filed=True)
    assert filing.patent_filing(OWNER, project.id) == (False, True)
    path = tmp_path / "data" / "patents" / "filing" / OWNER / f"{project.id}.json"
    path.write_text("{깨짐", encoding="utf-8")
    assert filing.patent_filing(OWNER, project.id) == (True, False)
    # 옮긴 파일이 남아 있는 동안 계속 주의 쪽
    assert filing.patent_filing(OWNER, project.id) == (True, False)


def test_broken_project_file_is_caution_missing_project_is_not(env):
    tmp_path, _, manager, filing, outcomes = env
    pid = manager.create_project(OWNER, "지어낸 과제").id
    (tmp_path / "runs" / OWNER / "_projects" / f"{pid}.json").write_text("{x", encoding="utf-8")
    assert filing.patent_filing(OWNER, pid) == (True, False)
    assert outcomes.chose_patent(OWNER, pid) is True
    assert filing.patent_filing(OWNER, "p-zzzzzzzzzzzz") == (False, False)
    assert outcomes.chose_patent(OWNER, "p-zzzzzzzzzzzz") is False
    assert filing.patent_filing("u2", pid) == (False, False)  # 남의 과제
    assert outcomes.chose_patent("u2", pid) is False


def test_unreadable_linked_outcomes_doc_counts_as_chosen_patent(env):
    tmp_path, _, manager, _, outcomes = env
    pid = manager.create_project(OWNER, "지어낸 과제").id
    doc = manager.create_doc(
        OWNER,
        kind="expected_outcomes",
        project_id=pid,
        content={"candidates": CANDS, "chosen": ["paper-1"]},
    )
    assert outcomes.chose_patent(OWNER, pid) is False  # 논문만 고름
    doc_json(tmp_path, doc.id).write_text("{broken", encoding="utf-8")
    assert outcomes.chose_patent(OWNER, pid) is True  # 읽지 못하면 주의 쪽
    doc_json(tmp_path, doc.id).unlink()  # 연결만 남은 문서(없음)는 세지 않는다
    assert outcomes.chose_patent(OWNER, pid) is False


def test_readable_linked_outcomes_doc_still_needs_a_chosen_patent(env):
    _, _, manager, _, outcomes = env
    pid = manager.create_project(OWNER, "지어낸 과제").id
    manager.create_doc(
        OWNER,
        kind="expected_outcomes",
        project_id=pid,
        content={"candidates": CANDS, "chosen": ["patent-1"]},
    )
    assert outcomes.chose_patent(OWNER, pid) is True


def test_mark_comes_back_when_the_same_proposal_is_adopted_again(env):
    """제안서에서 옮긴 과제(auto)는 id·만든 시각이 제안서에서 정해진다 — 되돌린 뒤 같은 제안서로
    다시 옮겨지면 같은 과제·같은 주인이 켠 표시가 다시 붙는다(해롭지 않다)."""
    _, store, manager, filing, _ = env
    state = store.create(
        OWNER, ProposalRequest(**REQ, title_hint="지어낸 제안"), ["x"], "2026-12-01"
    )
    state.status = "drafted"
    store.save_state(state)
    project = manager.list_projects(OWNER)[0]
    assert project.origin == "auto"
    filing.set(OWNER, project, filed=True)
    report = manager.revert()
    assert report.removed == 1
    assert manager.adopt_orphan_runs(OWNER) == 1
    again = manager.get_project(OWNER, project.id)
    assert again.created_at == project.created_at
    assert filing.patent_filing(OWNER, project.id) == (False, True)


def test_a_new_project_with_a_reused_id_does_not_inherit_the_mark(env):
    """사용자가 만든 과제를 지운 뒤 같은 id 로 새로 만든 과제 — 만든 시각이 달라 붙지 않는다."""
    _, store, manager, filing, _ = env
    old = manager.create_project(OWNER, "지어낸 옛 과제")
    filing.set(OWNER, old, filed=True)
    manager.delete_project(OWNER, old.id)
    reborn = old.model_copy(update={"created_at": "2026-12-22T00:00:00+00:00", "documents": []})
    assert store.create_project(reborn)
    assert filing.patent_filing(OWNER, old.id) == (False, False)
