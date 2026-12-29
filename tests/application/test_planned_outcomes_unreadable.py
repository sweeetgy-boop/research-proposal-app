"""읽지 못해 빠진 예상 성과(안) 문서 세기 (ADR 0124) — 실제 파일 저장소의 지어낸 문서를 깨뜨린다.
깨진 파일은 문서 목록과 과제 응답에서 빠지므로 저장된 과제 파일의 연결과 견준다."""

from __future__ import annotations

import json
from datetime import date

import pytest

from rra.adapters.runs import FileRunStore
from rra.application.services.project_manager import ProjectManager
from rra.application.services.run_titles import StoredRuns
from rra.application.usecases.outcomes import OutcomeDesk
from rra.application.usecases.planned_outcomes import planned_for_project
from rra.domain.models.outcomes import OutcomesSettings
from rra.domain.models.project import ProjectSettings

OWNER = "u1"
CONTENT = {
    "candidates": [{"id": "patent-1", "branch": "patent", "title": "지어낸 배수 장치"}],
    "chosen": ["patent-1"],
}


@pytest.fixture
def env(tmp_path):
    store = FileRunStore(tmp_path / "runs")
    tokens = iter(f"{i:012d}" for i in range(1, 10_000))
    manager = ProjectManager(
        store,
        StoredRuns(store),
        settings=ProjectSettings(),
        clock=lambda: "2026-12-25T00:00:00+00:00",
        today=lambda: date(2026, 12, 25),
        new_token=lambda _size: next(tokens),
    )
    desk = OutcomeDesk.__new__(OutcomeDesk)  # 목록과 설정만 쓴다
    desk.projects, desk.settings = manager, OutcomesSettings()
    pid = manager.create_project(OWNER, "지어낸 과제").id

    def add(kind="expected_outcomes"):
        doc = manager.create_doc(
            OWNER, kind=kind, title="지어낸 문서", project_id=pid, content=CONTENT
        )
        return doc, tmp_path / "runs" / OWNER / "_docs" / doc.id / "doc.json"

    def see(project_id=pid):
        view = planned_for_project(desk, manager, OWNER, project_id)
        return [i.title for g in view.groups for i in g.items], view.unreadable

    return manager, add, see


def test_a_torn_file_is_counted_and_the_rest_still_shows(env):
    _, add, see = env
    add()
    _, torn = add()
    assert see() == (["지어낸 배수 장치"], 0)
    torn.write_text("{", encoding="utf-8")
    assert see() == (["지어낸 배수 장치"], 1)


def test_locked_deleted_and_other_kinds_are_not_counted(env):
    manager, add, see = env
    _, other = add("prior_art")
    other.write_text("{", encoding="utf-8")  # 예상 성과(안)이 아닌 깨진 문서
    gone, _ = add()
    manager.delete_doc(OWNER, gone.id)
    _, path = add()
    data = json.loads(path.read_text(encoding="utf-8"))
    data["meta"] = {"needs": ["outcomes.future_rule"]}  # 더 새 버전이 쓴 문서 — 잠긴다
    path.write_text(json.dumps(data), encoding="utf-8")
    assert see() == ([], 0)  # 잠긴 문서는 화면이 과제 응답에서 센다


def test_a_project_that_just_went_away_counts_nothing(env):
    *_, see = env
    assert see("p-999999999999") == ([], 0)
