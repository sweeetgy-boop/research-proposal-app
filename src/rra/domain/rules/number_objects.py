"""표·그림·제목에 남은 고르지 않은 숫자의 안내 (ADR 0137) — 순수 함수.

자료에서 옮긴 표는 고치지 않는다. 고른 숫자와 다르다는 것만 표 아래에 적는다. 저장하지 않고 볼 때와
한글 파일을 만들 때 셈하므로, 숫자를 다시 고르면 저절로 달라진다.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence

from rra.domain.models.final_report import FigureBlock, FinalReport, TableBlock
from rra.domain.models.final_report_work import NumberConflict, ReportWork
from rra.domain.rules import number_conflicts, number_words, report_edit, report_layout
from rra.domain.rules.report_notices import RenderNotice, notice
from rra.domain.rules.source_refs import one_line

LINE = "이 {word}의 값은 고른 숫자와 다릅니다({source}{lost}, 고른 숫자 {chosen})."
_NAME = 40
COVER = "front"  # 표지 제목


def _grid(table: TableBlock) -> Iterator[tuple[str, str]]:
    """(칸의 글, 그 줄과 칸의 이름)."""
    head = [one_line(c.text) for c in table.rows[0]] if table.rows else []
    plain = all(c.colspan == 1 and c.rowspan == 1 for row in table.rows for c in row)
    for r, row in enumerate(table.rows):
        for n, c in enumerate(row):
            text = one_line(c.text)
            if not text:
                continue
            col = head[n] if plain and r and n < len(head) else ""
            name = one_line(row[0].text) if n else ""
            yield text, f"{name} {col}".strip()


def _in(
    texts: Sequence[tuple[str, str]],
    title: str,
    blocks: set[tuple[str, str]],
    conflicts: Sequence[NumberConflict],
) -> Iterator[tuple[NumberConflict, str]]:
    """그 글들에 있는 (항목, 고르지 않은 값)."""
    for c in number_conflicts.mentioned(" \n ".join(t for t, _ in texts), conflicts):
        for side in c.sides:
            if side.value == c.chosen or number_conflicts.has(c.chosen or "", side.value):
                continue
            found = [(t, name) for t, name in texts if number_conflicts.has(t, side.value)]
            if not found:
                continue
            cited = any((r.source, r.block) in blocks for r in side.refs)
            told = any(
                number_conflicts.concerns(f"{name} {t}", title, c) is True and _unit(t, name, title)
                for t, name in found
            )
            if cited or told:
                yield c, side.value


def _unit(text: str, name: str, title: str) -> bool:
    """단위 없는 수는 이름에라도 단위가 있어야 같은 수로 본다."""
    found = number_words.measures(text)
    return any(m.unit for m in found) or "(" in name + title


def _chosen(work: ReportWork) -> list[NumberConflict]:
    return [c for c in work.number_conflicts if c.chosen is not None]


def lines(report: FinalReport, work: ReportWork) -> dict[str, list[str]]:
    """표·그림의 id → 그 아래에 적을 안내."""
    conflicts = _chosen(work)
    if not conflicts:
        return {}
    names = {s.id: one_line(s.title or s.name)[:_NAME] for s in work.sources}
    out: dict[str, list[str]] = {}
    for b in report_layout.reading_blocks(report):
        if not isinstance(b, TableBlock | FigureBlock):
            continue
        texts = [(t, "") for t in (b.title, *b.notes) if t]
        if isinstance(b, TableBlock):
            texts += _grid(b)
        blocks = {(r.source, r.block) for r in b.refs}
        of = next((names[r.source] for r in b.refs if r.source in names), "")
        for c, lost in _in(texts, b.title, blocks, conflicts):
            line = LINE.format(
                word="표" if isinstance(b, TableBlock) else "그림",
                source=f"{of}: " if of else "",
                lost=lost,
                chosen=c.chosen,
            )
            have = out.setdefault(b.id, [])
            if line not in have:
                have.append(line)
    return out


def _in_title(
    title: str, conflicts: Sequence[NumberConflict]
) -> Iterator[tuple[NumberConflict, str]]:
    """제목은 줄여 적는다("막힘 52건") — 항목의 말이 하나만 있어도 그 항목으로 본다. 알리기만 하고
    고치지 않으므로 넓게 잡는다."""
    for c in number_conflicts.mentioned(title, conflicts):
        if number_conflicts.tells(title, "", c):
            for value in number_conflicts.left_values(title, "", (), c):
                yield c, value


def titles(report: FinalReport, work: ReportWork) -> list[tuple[str, str, str]]:
    """제목에 남은 것 — (장·절·부록의 id 나 표지면 `COVER`, 고르지 않은 값, 고른 값)."""
    conflicts = _chosen(work)
    rows = [(COVER, report.front.title), *((c.id, c.title) for c in report.chapters)]
    rows += [(s.id, s.title) for c in report.chapters for s in c.sections]
    rows += [(a.id, a.title) for a in report.appendices]
    return [
        (i, lost, c.chosen or "")
        for i, title in rows
        if title and conflicts and number_words.measures(title)
        for c, lost in _in_title(title, conflicts)
    ]


def noted(report: FinalReport, found: Mapping[str, Sequence[str]]) -> FinalReport:
    """안내를 표·그림의 주석으로 붙인 사본 — 한글 파일을 만들 때만 쓴다."""
    if not found:
        return report
    new = {
        b.id: b.model_copy(update={"notes": [*b.notes, *found[b.id]]})
        for b in report_layout.reading_blocks(report)
        if b.id in found and isinstance(b, TableBlock | FigureBlock)
    }
    return report_edit.replace_paragraphs(report, new)


def notices(report: FinalReport, work: ReportWork) -> tuple[RenderNotice, ...]:
    below, heads = lines(report, work), titles(report, work)
    out = [notice("number_objects", len(below))] if below else []
    if heads:
        out.append(notice("number_titles", len({i for i, _, _ in heads})))
    return tuple(out)
