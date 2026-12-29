"""연구보고서를 사람이 고칠 때의 규칙 (ADR 0137) — 순수 함수.

`guard(지금 내용, 보낸 내용)` 하나를 전용 주소와 공용 문서 주소가 함께 쓴다.
- 출처는 앱이 단다. 있던 문단·표·그림은 지금의 출처를 그대로 잇고, 새로 만든 것은 출처가 없다 —
  보낸 글로 출처를 지어 붙일 수 없다.
- 자료에서 온 표는 칸의 글만, 그림은 제목과 주석만 바꾼다. 지우고 옮기는 것은 된다.
- 번호는 저장하지 않으므로 볼 것이 없다(`report_layout.number`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from pydantic import ValidationError

from rra.domain.models.final_report import (
    Block,
    Chapter,
    FigureBlock,
    FinalReport,
    Paragraph,
    Reference,
    ReportSummary,
    Section,
    TableBlock,
)
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import PlanChapter, ReportPlan
from rra.domain.rules import report_layout
from rra.domain.rules.source_outline import tight

MAX_TEXT = 5000  # 문단·칸 하나
MAX_BLOCKS = 5000


class EditRejected(ValueError):
    """받지 않은 고침 — 글은 화면에 그대로 보인다."""


BAD_SHAPE = "보고서의 모양이 올바르지 않습니다. 새로 불러온 뒤 다시 고쳐 주십시오."


def read(content: Mapping[str, Any]) -> FinalReport:
    return FinalReport.model_validate(content)


def guard(
    current: FinalReport, submitted: Mapping[str, Any], cfg: FinalReportSettings
) -> FinalReport:
    try:
        new = FinalReport.model_validate(submitted)
    except ValidationError:
        raise EditRejected(BAD_SHAPE) from None
    if report_layout.duplicate_ids(new):
        raise EditRejected("같은 번호의 문단이나 표가 두 번 들어 있습니다. 새로 불러와 주십시오.")
    old = _Old(current)
    _shape(current, new, cfg)
    chapters = [
        c.model_copy(
            update={
                "status": old.status.get(c.id, "written" if c.sections else "planned"),
                "sections": [
                    s.model_copy(update={"blocks": old.blocks(s.blocks)}) for s in c.sections
                ],
            }
        )
        for c in new.chapters
    ]
    return new.model_copy(
        update={
            "front_refs": _front_refs(current, new),
            "summary": ReportSummary(
                **{k: old.paragraphs(getattr(new.summary, k)) for k in ReportSummary.model_fields}
            ),
            "chapters": chapters,
            "references": [old.reference(r) for r in new.references],
            "practical": old.paragraphs(new.practical),
            "appendices": [
                a.model_copy(update={"blocks": old.blocks(a.blocks)}) for a in new.appendices
            ],
        }
    )


def _shape(current: FinalReport, new: FinalReport, cfg: FinalReportSettings) -> None:
    """장의 짜임 — 서론이 처음, 결론이 끝. 아직 목차가 없으면 보지 않는다."""
    limits = cfg.outline
    if len(new.chapters) > limits.max_chapters:
        raise EditRejected(f"장은 {limits.max_chapters}개까지 둘 수 있습니다.")
    if any(len(c.sections) > limits.max_sections for c in new.chapters):
        raise EditRejected(f"한 장에 절은 {limits.max_sections}개까지 둘 수 있습니다.")
    if sum(1 for _ in report_layout.reading_blocks(new)) > MAX_BLOCKS:
        raise EditRejected("문단과 표가 너무 많습니다.")
    if not current.chapters:
        if new.chapters:
            raise EditRejected("목차를 먼저 정해 주십시오.")
        return
    titles = [tight(c.title) for c in new.chapters]
    if not titles or titles[0] != tight(limits.intro_title):
        raise EditRejected(f"첫 장은 '{limits.intro_title}'이어야 합니다.")
    if titles[-1] != tight(limits.conclusion_title):
        raise EditRejected(f"마지막 장은 '{limits.conclusion_title}'이어야 합니다.")


def _front_refs(current: FinalReport, new: FinalReport) -> dict[str, list]:
    """값이 그대로인 칸의 찾은 자리만 잇는다."""
    was, now = current.front, new.front
    return {
        k: refs
        for k, refs in current.front_refs.items()
        if getattr(was, k, None) == getattr(now, k, None)
    }


class _Old:
    """지금 내용의 문단·표·그림을 번호로 찾는다."""

    def __init__(self, report: FinalReport):
        self.known: dict[str, Block] = {b.id: b for b in report_layout.reading_blocks(report)}
        self.known.update((p.id, p) for _, p in report_layout.paragraphs(report))
        self.refs = {r.id: r for r in report.references}
        self.status = {c.id: c.status for c in report.chapters}
        self.images = {b.image: b for b in self.known.values() if isinstance(b, FigureBlock)}

    def paragraphs(self, items: Iterable[Paragraph]) -> list[Paragraph]:
        return [self._paragraph(p) for p in items]

    def blocks(self, items: Iterable[Block]) -> list[Block]:
        out: list[Block] = []
        for b in items:
            if isinstance(b, Paragraph):
                out.append(self._paragraph(b))
            elif isinstance(b, TableBlock):
                out.append(self._table(b))
            else:
                out.append(self._figure(b))
        return out

    def _paragraph(self, new: Paragraph) -> Paragraph:
        _long(new.text)
        was = self.known.get(new.id)
        bold = [b for b in new.bold if b and b in new.text]
        if not isinstance(was, Paragraph):
            fixed = {"refs": [], "quote": False, "origin": "user", "needs": [], "bold": bold}
            return new.model_copy(update=fixed)
        same = was.text == new.text
        return new.model_copy(
            update={
                "refs": was.refs,
                "bold": bold,
                "quote": was.quote and (same or "“" in new.text),
                "origin": was.origin if same else "user",
                # 숫자를 고르지 않고 직접 적었으면 확인할 것이 없다
                "needs": [] if new.text.strip() else was.needs,
            }
        )

    def _table(self, new: TableBlock) -> TableBlock:
        _long(new.title, *new.notes, *(c.text for row in new.rows for c in row))
        was = self.known.get(new.id)
        if not isinstance(was, TableBlock):
            return new.model_copy(update={"refs": []})
        if _form(new) != _form(was):
            raise EditRejected(
                "자료에서 온 표는 칸의 글만 고칠 수 있습니다. 줄과 칸은 그대로 두십시오."
            )
        return new.model_copy(update={"refs": was.refs})

    def _figure(self, new: FigureBlock) -> FigureBlock:
        _long(new.title, *new.notes)
        was = self.known.get(new.id)
        if not isinstance(was, FigureBlock):
            raise EditRejected("그림은 올린 자료에서만 가져옵니다.")
        keep = {k: getattr(was, k) for k in ("image", "width_mm", "height_mm", "refs")}
        return new.model_copy(update=keep)

    def reference(self, new: Reference) -> Reference:
        _long(new.text)
        was = self.refs.get(new.id)
        return new.model_copy(update={"source_id": was.source_id if was else None})


def _form(table: TableBlock) -> list[list[tuple[int, int]]]:
    return [[(c.rowspan, c.colspan) for c in row] for row in table.rows]


def _long(*texts: str) -> None:
    if any(len(t) > MAX_TEXT for t in texts):
        raise EditRejected(f"한 문단이나 칸은 {MAX_TEXT:,}자까지입니다. 나누어 적어 주십시오.")


# ── 앱이 바꿀 때 ───────────────────────────────────────────
def replace_chapter(report: FinalReport, chapter: Chapter) -> FinalReport:
    return report.model_copy(
        update={"chapters": [chapter if c.id == chapter.id else c for c in report.chapters]}
    )


def replace_paragraphs(report: FinalReport, new: Mapping[str, Paragraph]) -> FinalReport:
    """번호가 같은 본문 문단을 바꾼다."""

    def swap(items: Iterable[Any]) -> list[Any]:
        return [new.get(b.id, b) for b in items]

    return report.model_copy(
        update={
            "chapters": [
                c.model_copy(
                    update={
                        "sections": [
                            s.model_copy(update={"blocks": swap(s.blocks)}) for s in c.sections
                        ]
                    }
                )
                for c in report.chapters
            ],
            "practical": swap(report.practical),
            "summary": ReportSummary(
                **{k: swap(getattr(report.summary, k)) for k in ReportSummary.model_fields}
            ),
        }
    )


def follow_plan(report: FinalReport, plan: ReportPlan, before: ReportPlan | None) -> FinalReport:
    """확정한 목차에 맞춘 내용. 이미 있는 절의 글은 남긴다. 절이나 쓸 자료가 바뀐 장은 다시 쓸 장
    (`planned`)이 된다."""
    was = {c.id: c for c in report.chapters}
    blocks = {s.id: s.blocks for c in report.chapters for s in c.sections}
    same = {c.id: _stuff(c) for c in before.chapters} if before else {}
    chapters = [
        Chapter(
            id=c.id,
            title=c.title,
            sections=[
                Section(id=s.id, title=s.title, level=s.level, blocks=blocks.get(s.id, []))
                for s in c.sections
            ],
            status=was[c.id].status if c.id in was and same.get(c.id) == _stuff(c) else "planned",
        )
        for c in plan.chapters
    ]
    return report.model_copy(update={"chapters": chapters})


def _stuff(chapter: PlanChapter) -> list[tuple[str, tuple[str, ...], tuple[str, ...]]]:
    return [(s.id, tuple(s.units), tuple(s.objects)) for s in chapter.sections]
