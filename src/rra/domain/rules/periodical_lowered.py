"""쪽에 맞추느라 앱이 내린 글 (ADR 0147) — 어디에서 내렸는지 적고, 고르면 제자리에 돌려놓는다.

순수 함수. 사람이 쓴 글은 내리지 않으므로(`periodical_month_fit`) 여기에 드는 것은 AI 의 글뿐이다.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from typing import Any

from rra.domain.models.periodical_content import Lowered, MonthlyContent, NoteBlock, Sentence
from rra.domain.rules import periodical_field_fit as field_fit
from rra.domain.rules.periodical_fields import slot as field_slot
from rra.domain.rules.periodical_month_fit import same
from rra.domain.rules.periodical_month_parts import FLOW, GLANCE, HALVES, IDEAS, NEWS, STAGES

ROWS = {"news": "row", "deep.notes": "note", "deep.diagrams": "diagram", "proposals": "proposal"}


def _missing[T](before: Sequence[T], after: Sequence[T]) -> Iterator[tuple[int, T]]:
    """`before` 에서 빠진 것과 그 차례 — `after` 는 몇 개를 뺀 나머지다."""
    at = 0
    for n, x in enumerate(before):
        if at < len(after) and after[at] == x:
            at += 1
        else:
            yield n, x


def pieces(before: MonthlyContent, after: MonthlyContent) -> list[Lowered]:
    """쪽 맞추기에서 내린 글 모두. 자리 이름은 `after` 의 것이다."""
    out: list[Lowered] = []

    def add(slot: str, key: str, gone: Iterable[tuple[int, Any]]) -> None:
        for at, x in gone:
            out.append(Lowered(id=f"l{len(out) + 1}", slot=slot, at=at, **{key: x}))

    def body(slot: str, old: Sequence[Sentence], new: Sequence[Sentence]) -> None:
        add(slot, "sentence", _missing(old, new))

    for a, b in zip(before.highlights, after.highlights, strict=True):
        body(f"highlights.{b.id}", a.body, b.body)
    body("flow", before.flow.lead, after.flow.lead)
    for a, b in zip(before.flow.weeks, after.flow.weeks, strict=True):
        add(f"flow.{b.start.isoformat()}", "line", _missing(a.lines, b.lines))
    body("deep.body", before.deep.body, after.deep.body)
    for a, b in zip(before.deep.stages, after.deep.stages, strict=True):
        add(f"deep.stages.{b.id}", "case", _missing(a.cases, b.cases))
    body("deep.dark", before.deep.dark.body, after.deep.dark.body)
    add("deep.diagrams", "diagram", _missing(before.deep.diagrams, after.deep.diagrams))
    _rows(before.deep.notes, after.deep.notes, lambda a, b: a.id == b.id, "deep.notes", add, body)
    _rows(before.news, after.news, same, "news", add, body)
    for a, b in zip(before.field_pages, after.field_pages, strict=True):
        body(field_slot(b, "main"), a.body, b.body)
        _rows(a.others, b.others, field_fit.same, field_slot(b, "others"), add, body)
    body("insights", before.insights, after.insights)
    left = {p.id: p for p in after.proposals}
    gone = [(n, p) for n, p in enumerate(before.proposals) if p.id not in left]
    add("proposals", "proposal", gone)
    for p in before.proposals:
        if p.id in left:
            body(f"proposals.{p.id}", p.basis, left[p.id].basis)
    return out


_PART = {"highlights": GLANCE, "flow": FLOW, "deep": STAGES, "news": NEWS}


def carried(
    old: Sequence[Lowered],
    new: Sequence[Lowered],
    stayed: Collection[str],
    pages: Mapping[str, str] = {},
) -> list[Lowered]:
    """다시 쓰지 않은 묶음(`stayed`)에서 전에 내린 글과, 이번에 내린 글. `pages` 는 분야 → 그 쪽의
    묶음 이름."""

    def stays(x: Lowered) -> bool:
        head, _, rest = x.slot.partition(".")
        if head == "fields":
            return pages.get(rest.partition(".")[0], "") in stayed
        return _PART.get(head, IDEAS) in stayed or HALVES.get(head) in stayed

    return renumbered([*(x for x in old if stays(x)), *new])


def renumbered(rows: Iterable[Lowered]) -> list[Lowered]:
    return [x.model_copy(update={"id": f"l{n}"}) for n, x in enumerate(rows, 1)][:200]


def _rows(
    before: Sequence[Any],
    after: Sequence[Any],
    alike: Callable[[Any, Any], bool],
    slot: str,
    add: Callable[..., None],
    body: Callable[..., None],
) -> None:
    """통째로 내린 칸과, 남은 칸에서 내린 문장."""
    for n, a in enumerate(before):
        b = next((x for x in after if alike(a, x)), None)
        if b is None:
            add(slot, ROWS.get(slot, "row"), [(n, a)])
        else:
            body(f"{slot}.{b.id}", a.body, b.body)


def text_of(piece: Lowered) -> str:
    """화면에 보일 글."""
    if piece.sentence:
        return piece.sentence.text
    if piece.line:
        return piece.line.text.text
    if piece.case:
        return f"{piece.case.name}: {piece.case.text.text}"
    if piece.diagram:
        return f"도해: {piece.diagram.title}"
    if piece.proposal:
        return piece.proposal.title
    row = piece.row or piece.note or NoteBlock(id="none")
    return " — ".join(t for t in (row.title.text, " ".join(s.text for s in row.body)) if t)


def put_back(content: MonthlyContent, piece: Lowered) -> MonthlyContent | None:
    """그 글을 제자리에 넣은 내용. 그 칸이 이제 없으면 None."""

    def into(rows: Sequence[Any], x: Any) -> list[Any]:
        return [*rows[: piece.at], x, *rows[piece.at :]]

    def swapped(rows: Sequence[Any], key: str, name: str, x: Any) -> list[Any] | None:
        """`key` 칸의 목록 `name` 에 넣는다."""
        if all(r.id != key for r in rows):
            return None
        return [
            r.model_copy(update={name: into(getattr(r, name), x)}) if r.id == key else r
            for r in rows
        ]

    def fresh(rows: Sequence[Any], x: Any, mark: str) -> list[Any]:
        """새 번호로 — 그사이 같은 번호를 쓰는 칸이 생겼을 수 있다."""
        used = {r.id for r in rows}
        name = next(i for n in range(1, len(rows) + 2) if (i := f"{mark}{n}") not in used)
        return into(rows, x.model_copy(update={"id": x.id if x.id not in used else name}))

    deep, flow, slot = content.deep, content.flow, piece.slot
    head, _, key = slot.rpartition(".")
    update: dict[str, Any] = {}
    if slot.startswith("fields."):
        field, _, part = slot.removeprefix("fields.").partition(".")
        page = next((p for p in content.field_pages if p.field == field), None)
        if page is None:
            return None
        if piece.row:
            done = page.model_copy(update={"others": fresh(page.others, piece.row, "r")})
        elif part == "main":
            done = page.model_copy(update={"body": into(page.body, piece.sentence)})
        else:
            rows = swapped(page.others, key, "body", piece.sentence)
            if rows is None:
                return None
            done = page.model_copy(update={"others": rows})
        update["field_pages"] = [done if p is page else p for p in content.field_pages]
    elif piece.row:
        update["news"] = fresh(content.news, piece.row, "r")
    elif piece.proposal:
        update["proposals"] = fresh(content.proposals, piece.proposal, "p")
    elif piece.note:
        update["deep"] = deep.model_copy(update={"notes": fresh(deep.notes, piece.note, "b")})
    elif piece.diagram:
        update["deep"] = deep.model_copy(update={"diagrams": into(deep.diagrams, piece.diagram)})
    elif piece.line:
        weeks = [
            w.model_copy(update={"lines": into(w.lines, piece.line)})
            if w.start.isoformat() == key
            else w
            for w in flow.weeks
        ]
        update["flow"] = flow.model_copy(update={"weeks": weeks}) if weeks != flow.weeks else None
    elif piece.case:
        rows = swapped(deep.stages, key, "cases", piece.case)
        update["deep"] = deep.model_copy(update={"stages": rows}) if rows else None
    elif slot == "flow":
        update["flow"] = flow.model_copy(update={"lead": into(flow.lead, piece.sentence)})
    elif slot == "insights":
        update["insights"] = into(content.insights, piece.sentence)
        update["insights_checked"] = False
    elif slot == "deep.body":
        update["deep"] = deep.model_copy(update={"body": into(deep.body, piece.sentence)})
    elif slot == "deep.dark":
        dark = deep.dark.model_copy(update={"body": into(deep.dark.body, piece.sentence)})
        update["deep"] = deep.model_copy(update={"dark": dark})
    elif head == "deep.notes":
        rows = swapped(deep.notes, key, "body", piece.sentence)
        update["deep"] = deep.model_copy(update={"notes": rows}) if rows else None
    elif head == "proposals":
        rows = swapped(content.proposals, key, "basis", piece.sentence)
        update["proposals"] = rows and [
            p.model_copy(update={"checked": False}) if p.id == key else p for p in rows
        ]
    else:  # highlights · news
        update[head] = swapped(getattr(content, head), key, "body", piece.sentence)
    if None in update.values():
        return None
    return content.model_copy(update=update)
