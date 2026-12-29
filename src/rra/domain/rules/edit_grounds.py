"""작업 문서의 문단에 이어진 근거 (ADR 0136) — 고른 문단을 AI 로 고칠 때 함께 보여 줄 자료.
순수 함수. **저장된 내용에 적혀 있는 것만** 쓴다 — 찾거나 짐작하지 않는다.

- 연구동향보고서: 문장이 단 출처의 제목·기관·연도(보고서에 자료의 본문은 남아 있지 않다).
- 발표자료: 글머리가 가리키는 문서 항목의 글.
- 다듬는 제안서: 올린 원문의 같은 항목.
- 그 밖의 문서는 문단마다의 근거가 적혀 있지 않다 → None. 고른 글만으로 고친다.

두 번째 값은 사내 자료인가. 어디서 온 글인지 적혀 있지 않으면 사내로 본다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from rra.domain.models.edit_doc import EditCell, EditParagraph
from rra.domain.models.project import DocKind, WorkDoc
from rra.domain.rules import edit_map
from rra.domain.rules import slides as slide_rules
from rra.domain.rules import trend_report as trend

Grounds = dict[str, list[tuple[str, bool]]]


def _paragraphs(cell: EditCell) -> list[EditParagraph]:
    return [b for b in cell.blocks if isinstance(b, EditParagraph) and not b.locked]


def _each(doc: WorkDoc, cell: EditCell, items: Sequence[Any]) -> list[tuple[str, Any]]:
    """(문단 번호, 그 문단이 온 저장된 항목)."""
    found = [(b.id, edit_map.parse_id(b.id, doc.version, cell.key)) for b in _paragraphs(cell)]
    return [(id_, items[i]) for id_, i in found if i is not None and i < len(items)]


def _trend(doc: WorkDoc, cells: Sequence[EditCell]) -> Grounds:
    content = trend.verified(trend.read_content(doc.content), trend.read_catalog(doc.meta))
    known = {
        s.n: ("\n".join(str(x) for x in (s.title, s.by, s.year) if x), s.category == "own")
        for s in content.sources
    }
    parts: dict[str, Any] = {s.key: s.sentences for s in content.sections}
    return {
        id_: [known[n] for n in sentence.sources if n in known]
        for cell in cells
        if cell.editable
        for id_, sentence in _each(doc, cell, parts.get(cell.key, []))
    }


def _slides(doc: WorkDoc, cells: Sequence[EditCell]) -> Grounds:
    slides = {s.key: s for s in slide_rules.read_content(doc.content).slides}
    out: Grounds = {}
    for cell in cells:
        slide = slides.get(cell.key)
        if slide is None:
            continue
        basis = {b.ref: b.text for b in slide.basis}
        for id_, bullet in _each(doc, cell, slide.bullets):
            out[id_] = [(basis[r], True) for r in bullet.basis if basis.get(r)]
    return out


def _refined(doc: WorkDoc, cells: Sequence[EditCell]) -> Grounds:
    original = doc.content.get("original")
    original = original if isinstance(original, Mapping) else {}
    out: Grounds = {}
    for cell in cells:
        value = original.get(cell.key)
        lines = [value] if isinstance(value, str) else value if isinstance(value, list) else []
        text = "\n".join(x for x in lines if isinstance(x, str) and x.strip())
        if text and cell.editable and cell.shape in ("line", "lines"):
            out |= {b.id: [(text, True)] for b in _paragraphs(cell)}
    return out


OF_KIND: Mapping[str, Callable[[WorkDoc, Sequence[EditCell]], Grounds]] = {
    DocKind.TREND_REPORT: _trend,
    DocKind.SLIDES: _slides,
    DocKind.REFINED_PROPOSAL: _refined,
}


def grounds_of(doc: Any, cells: Sequence[EditCell]) -> Grounds | None:
    """{문단 번호: [(글, 사내 자료인가)]}. 문단의 근거를 적어 두지 않는 종류는 None."""
    found = OF_KIND.get(doc.kind)
    return found(doc, cells) if found is not None else None
