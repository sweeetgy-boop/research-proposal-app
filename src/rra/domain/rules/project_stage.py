"""과제의 현재 단계 (ADR 0092) — 문서 종류와 착수일·완료예정일로 정한다. 순수 함수.

제안 → 검토 → 계획 → 수행 → 완료. 뒤 단계의 조건이 맞으면 그 단계다(위에서부터 먼저 맞는 것):

| 단계 | 조건 |
|---|---|
| 완료 | 완료예정일이 있고 오늘이 그 날을 지났다 |
| 수행 | 착수일이 있고 오늘이 그 날이거나 지났다, 또는 보고서(report)가 달려 있다 |
| 계획 | 연구계획서·평가 기준 자가 점검이 달려 있다 |
| 검토 | 타당성 검토서가 달려 있다 |
| 제안 | 그 밖 (제안서만 있거나 문서가 없다) |

모르는 문서 종류는 단계에 영향을 주지 않는다. 날짜가 없으면 날짜 조건은 맞지 않는 것으로 본다.
"""

from __future__ import annotations

from datetime import date

from rra.domain.models.project import STAGE_LABEL, STAGE_ORDER, DocKind, Project, ProjectStage

REVIEW_KINDS: frozenset[str] = frozenset({DocKind.FEASIBILITY_REVIEW})
PLAN_KINDS: frozenset[str] = frozenset({DocKind.RESEARCH_PLAN, DocKind.PLAN_SELF_EVAL})
RUNNING_KINDS: frozenset[str] = frozenset({DocKind.REPORT})


def stage_of(project: Project, today: date) -> ProjectStage:
    kinds = project.kinds()
    if project.due_on is not None and today > project.due_on:
        return ProjectStage.DONE
    if (project.started_on is not None and today >= project.started_on) or kinds & RUNNING_KINDS:
        return ProjectStage.RUNNING
    if kinds & PLAN_KINDS:
        return ProjectStage.PLAN
    if kinds & REVIEW_KINDS:
        return ProjectStage.REVIEW
    return ProjectStage.PROPOSAL


def stage_label(stage: str) -> str:
    return STAGE_LABEL.get(stage, "")


def stage_steps(current: ProjectStage) -> list[dict[str, str]]:
    """진행 표시용 — 단계마다 {key, label, state: past|current|todo}. `past` 는 "지나온 단계"일 뿐
    그 단계의 일이 끝났다는 뜻이 아니다(착수일만 넣어도 검토·계획을 지나 수행이 된다) — 화면은
    지나온 단계에 완료 표시를 붙이지 않는다."""
    at = STAGE_ORDER.index(current)
    return [
        {
            "key": str(s.value),
            "label": STAGE_LABEL[s],
            "state": "past" if i < at else "current" if i == at else "todo",
        }
        for i, s in enumerate(STAGE_ORDER)
    ]
