"""AI 가 지은 장·절 제목을 자료에 비춰 본다 (ADR 0137) — 순수 함수.

제목에도 자료에 없는 수·기관·사람·계획의 이름을 적지 않는다. 걸린 제목은 그 자리에 넣은 자료의
제목으로 바꾼다. 서론의 절 이름은 `source_outline.arrange` 가 설정의 이름으로 맞춘다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from rra.domain.models.final_report_settings import OutlineSettings
from rra.domain.models.final_report_work import PlanSection, ReportPlan, SourceUnit
from rra.domain.models.source_doc import SourceDoc
from rra.domain.rules import report_writing
from rra.domain.rules.source_outline import tight


def _texts(unit: SourceUnit, docs: Mapping[str, SourceDoc]) -> list[str]:
    """그 단위의 제목과 글 — 견줄 원문."""
    out = [*unit.path, unit.title]
    doc = docs.get(unit.source)
    for bid in unit.blocks:
        block = doc.block(bid) if doc is not None else None
        if block is not None:
            out.append(block.text)
            out += [c.text for c in block.table.cells] if block.table is not None else []
    return [t for t in out if t.strip()]


def _sound(title: str, units: Sequence[SourceUnit], allowed: Sequence[str]) -> bool:
    names = {tight(t) for u in units for t in (*u.path, u.title)}
    return tight(title) in names or report_writing.unfounded(title, allowed) is None


def grounded(
    plan: ReportPlan,
    units: Iterable[SourceUnit],
    docs: Mapping[str, SourceDoc],
    cfg: OutlineSettings,
) -> ReportPlan:
    """자료로 확인되지 않는 제목을 자료의 제목으로 바꾼 목차. 바꿀 자료가 없는 절은 뺀다."""
    by_id = {u.id: u for u in units}

    def of(ids: Iterable[str]) -> list[SourceUnit]:
        return [by_id[i] for i in ids if i in by_id]

    chapters = []
    for chapter in plan.chapters:
        mine = of(i for s in chapter.sections for i in s.units)
        allowed = [t for u in mine for t in _texts(u, docs)]
        sections: list[PlanSection] = []
        for s in chapter.sections:
            here = of(s.units)
            if _sound(s.title, here or mine, [t for u in here for t in _texts(u, docs)] or allowed):
                sections.append(s)
            elif here:
                sections.append(s.model_copy(update={"title": here[0].title}))
        title = chapter.title
        if chapter.role == "body" and mine and not _sound(title, mine, allowed):
            title = mine[0].path[0] if mine[0].path else mine[0].title
        chapters.append(chapter.model_copy(update={"title": title, "sections": sections}))
    appendices = []
    for a in plan.appendices:
        here = of(a.units)
        fine = _sound(a.title, here, [t for u in here for t in _texts(u, docs)])
        name = here[0].title if here else cfg.appendix_title
        appendices.append(a if fine else a.model_copy(update={"title": name}))
    return plan.model_copy(update={"chapters": chapters, "appendices": appendices})
