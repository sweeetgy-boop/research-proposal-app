"""연구보고서를 사람이 고칠 때의 규칙 (ADR 0137) — 순수 함수.

`guard(지금 내용, 보낸 내용)` 하나를 전용 주소와 공용 문서 주소가 함께 쓴다.
- 출처는 앱이 단다. 있던 문단·표·그림은 지금의 출처를 그대로 잇고, 새로 만든 것은 출처가 없다 —
  보낸 글로 출처를 지어 붙일 수 없다. 문단을 나누거나 합치면 출처와 견줄 표시가 글을 따라간다
  (`rules/report_moves` — 문장이 그대로 옮겨 간 것만).
- 다른 절에 놓인 문단은 글을 고치지 않았어도 사람이 한 일이다 — 그 장을 다시 써도 지우지 않는다.
- 자료에서 온 표는 칸의 글만, 그림은 제목과 주석만 바꾼다. 지우고 옮기는 것은 된다.
- 번호는 저장하지 않으므로 볼 것이 없다(`report_layout.number`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import cached_property
from typing import Any

from pydantic import ValidationError

from rra.domain.models.final_report import (
    Block,
    Chapter,
    FigureBlock,
    FinalReport,
    Origin,
    Paragraph,
    Ref,
    Reference,
    ReportSummary,
    Section,
    TableBlock,
)
from rra.domain.models.final_report_settings import FinalReportSettings
from rra.domain.models.final_report_work import PlanChapter, PlanSection, ReportPlan
from rra.domain.rules import report_layout
from rra.domain.rules.report_moves import MIN_MOVED, Came, Moves, check_in, same_check
from rra.domain.rules.source_outline import tight

MAX_TEXT = 5000  # 문단·칸 하나
MAX_BLOCKS = 5000


class EditRejected(ValueError):
    """받지 않은 고침 — 글은 화면에 그대로 보인다."""


TWICE = "같은 번호의 문단이나 표가 두 번 들어 있습니다. 새로 불러와 주십시오."
BAD_SHAPE = "보고서의 모양이 올바르지 않습니다. 새로 불러온 뒤 다시 고쳐 주십시오."


def read(content: Mapping[str, Any]) -> FinalReport:
    return FinalReport.model_validate(content)


def guard(
    current: FinalReport,
    submitted: Mapping[str, Any],
    cfg: FinalReportSettings,
    earlier: Iterable[FinalReport] = (),
) -> FinalReport:
    """earlier: 저장된 앞 판(새것부터) — 지웠다가 실행 취소로 되돌린 것의 출처를 찾는다."""
    try:
        new = FinalReport.model_validate(submitted)
    except ValidationError:
        raise EditRejected(BAD_SHAPE) from None
    if report_layout.duplicate_ids(new):
        raise EditRejected(TWICE)
    old = _Old(current, new, earlier if strangers(current, submitted) else ())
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


def _known(report: FinalReport) -> dict[str, Block]:
    out: dict[str, Block] = {b.id: b for b in report_layout.reading_blocks(report)}
    return out | {p.id: p for _, p in report_layout.paragraphs(report)}


def _homes(report: FinalReport) -> dict[str, str]:
    """문단의 번호 → 든 자리(절·부록·요약문의 칸)."""
    return {p.id: home for home, p in report_layout.paragraphs(report)}


def strangers(current: FinalReport, submitted: Mapping[str, Any]) -> bool:
    """지금 판에 없는 번호의 문단·표·그림이 있는가 — 새로 만들었거나 실행 취소로 되돌아온 것."""
    try:
        new = FinalReport.model_validate(submitted)
    except ValidationError:
        return False  # 까닭은 `guard` 가 말한다
    return bool(_known(new).keys() - _known(current).keys())


def kept(new: Paragraph, was: Paragraph | None, came: Came, *, moved: bool = False) -> Paragraph:
    """사람이 고친 문단 — 출처·견줄 표시는 보낸 것이 아니라 지금 판(`was`)과 옮겨 온 글의 것.
    moved: 있던 절이 아닌 곳에 놓였다."""
    if new == was and not moved:
        return new
    bold = [b for b in new.bold if b and b in new.text]
    quoted = any(p.quote for p in came.owners)
    if was is None:
        quote = quoted and "“" in new.text
        fixed = {"refs": _joined([], came.owners), "quote": quote, "origin": "user", "needs": []}
        return new.model_copy(update={**fixed, "bold": bold, "checks": came.checks})
    same = was.text == new.text
    # 확인한 줄은 빼고 보낸다. 그 문장을 고쳤으면 견줄 것이 없다
    sent = {same_check(c) for c in new.checks}
    stay = [n for c in was.checks if same_check(c) in sent and (n := check_in(c, new.text))]
    have = {same_check(c) for c in stay}
    return new.model_copy(
        update={
            "refs": _joined(was.refs, came.owners),
            "bold": bold,
            "quote": (was.quote or quoted) and (same or "“" in new.text),
            "origin": was.origin if same and not moved else "user",
            # 숫자를 고르지 않고 직접 적었으면 확인할 것이 없다
            "needs": [] if new.text.strip() and not same else was.needs,
            "checks": [*stay, *(c for c in came.checks if same_check(c) not in have)],
        }
    )


def follow(before: FinalReport, after: FinalReport) -> tuple[FinalReport, Moves]:
    """글만 고친 판에 출처와 표시를 이은 것 — 저장하기 전에 편집 화면이 보인다."""
    old = _Old(before, after)
    made = {p.id: [old.paragraph(p)] for _, p in report_layout.paragraphs(after)}
    return replace_paragraphs(after, made), old.moves


def _joined(refs: Iterable[Ref], came: Iterable[Paragraph]) -> list[Ref]:
    out = list(refs)
    for r in (r for p in came for r in p.refs):
        if r not in out:
            out.append(r)
    return out


class _Old:
    """지금 내용의 문단·표·그림을 번호로 찾는다."""

    def __init__(self, report: FinalReport, new: FinalReport, earlier: Iterable[FinalReport] = ()):
        self.known = _known(report)
        self.homes, self.places = _homes(report), _homes(new)
        self.moves = Moves(*((p for _, p in report_layout.paragraphs(r)) for r in (report, new)))
        self.earlier = [(_known(old), _homes(old)) for old in earlier]
        self.refs = {r.id: r for r in report.references}
        self.status = {c.id: c.status for c in report.chapters}
        self.images = {b.image: b for b in self.known.values() if isinstance(b, FigureBlock)}

    def _was(self, new: Block) -> tuple[Block | None, str | None]:
        """지금 판의 그것, 없으면 앞 판의 것. 문단의 번호는 장을 다시 쓰면 되쓰이므로 앞 판의 문단은
        글까지 같아야 그것이다(표·그림의 번호는 자료에서 온다). 편집 화면은 되돌아온 문단에 새
        번호를 주므로 글이 같으면 번호가 달라도 그것이다. 문단이면 있던 자리(절)도 함께."""
        if (found := self.known.get(new.id)) is not None:
            return found, self.homes.get(new.id)
        for old, homes in self.earlier:
            found = old.get(new.id)
            if found is None:
                continue
            if not isinstance(new, Paragraph):
                return found, None
            if _words(found) == _words(new):
                return found, homes.get(new.id)
        if isinstance(new, Paragraph) and len(tight(_words(new))) >= MIN_MOVED:
            return self._said_before.get(_words(new), (None, None))
        return None, None

    @cached_property
    def _said_before(self) -> dict[str, tuple[Paragraph, str | None]]:
        """앞 판의 글 → 그 문단과 있던 자리. 같은 글이 여럿이면 지금 문서에서 없어진 것이 먼저다."""
        out: dict[str, tuple[Paragraph, str | None]] = {}
        for old, homes in self.earlier:
            for p in old.values():
                if not isinstance(p, Paragraph):
                    continue
                have = out.get(said := _words(p))
                if have is None or (have[0].id in self.places and p.id not in self.places):
                    out[said] = (p, homes.get(p.id))
        return out

    def paragraphs(self, items: Iterable[Paragraph]) -> list[Paragraph]:
        return [self.paragraph(p) for p in items]

    def blocks(self, items: Iterable[Block]) -> list[Block]:
        out: list[Block] = []
        for b in items:
            if isinstance(b, Paragraph):
                out.append(self.paragraph(b))
            elif isinstance(b, TableBlock):
                out.append(self._table(b))
            else:
                out.append(self._figure(b))
        return out

    def paragraph(self, new: Paragraph) -> Paragraph:
        was, home = self._was(new)
        if not isinstance(was, Paragraph):
            _long(new.text)
            return kept(new, None, self.moves.to(new.id))
        if was.text != new.text:
            _long(new.text)
        moved = home != self.places.get(new.id)
        if new.id in self.known:
            return kept(new, was, self.moves.to(new.id), moved=moved)
        if was.id != new.id:  # 글로 찾은 앞 판의 것
            new = new.model_copy(update={"checks": was.checks})
            moved = moved or was.id in self.places  # 있던 것이 그대로 있으면 사람이 베낀 것이다
        return kept(new, was, Came(), moved=moved)

    def _table(self, new: TableBlock) -> TableBlock:
        was, _ = self._was(new)
        _long(*(_said(new) - (_said(was) if isinstance(was, TableBlock) else set())))
        if not isinstance(was, TableBlock):
            return new.model_copy(update={"refs": [], "origin": "user"})
        if _form(new) != _form(was):
            raise EditRejected(
                "자료에서 온 표는 칸의 글만 고칠 수 있습니다. 줄과 칸은 그대로 두십시오."
            )
        return new.model_copy(update={"refs": was.refs, "origin": _origin(was, new)})

    def _figure(self, new: FigureBlock) -> FigureBlock:
        was, _ = self._was(new)
        if not isinstance(was, FigureBlock):
            raise EditRejected("그림은 올린 자료에서만 가져옵니다.")
        _long(*({new.title, *new.notes} - {was.title, *was.notes}))
        keep = {k: getattr(was, k) for k in ("image", "width_mm", "height_mm", "refs")}
        return new.model_copy(update={**keep, "origin": _origin(was, new)})

    def reference(self, new: Reference) -> Reference:
        was = self.refs.get(new.id)
        if was is None or was.text != new.text:
            _long(new.text)
        return new.model_copy(update={"source_id": was.source_id if was else None})


def _said(table: TableBlock) -> set[str]:
    return {table.title, *table.notes, *(c.text for row in table.rows for c in row)}


def _origin(was: TableBlock | FigureBlock, new: TableBlock | FigureBlock) -> Origin:
    def said(b: TableBlock | FigureBlock) -> tuple[Any, ...]:
        rows = b.rows if isinstance(b, TableBlock) else []
        return b.title, b.notes, [[c.text for c in row] for row in rows]

    return "user" if said(new) != said(was) else was.origin


def _form(table: TableBlock) -> list[list[tuple[int, int]]]:
    return [[(c.rowspan, c.colspan) for c in row] for row in table.rows]


def _long(*texts: str) -> None:
    if any(len(t) > MAX_TEXT for t in texts):
        raise EditRejected(f"한 문단이나 칸은 {MAX_TEXT:,}자까지입니다. 나누어 적어 주십시오.")


# ── 앱이 바꿀 때 ───────────────────────────────────────────
def by_hand(blocks: Iterable[Block]) -> bool:
    """사람이 쓰거나 고친 문단·표·그림이 있는가."""
    return any(b.origin == "user" for b in blocks)


def edited(chapter: Chapter) -> bool:
    return any(by_hand(s.blocks) for s in chapter.sections)


def all_ids(report: FinalReport) -> set[str]:
    ids = {p.id for _, p in report_layout.paragraphs(report)}
    ids |= {b.id for b in report_layout.reading_blocks(report)} | {a.id for a in report.appendices}
    return ids | {i for c in report.chapters for i in (c.id, *(s.id for s in c.sections))}


def fit(blocks: Iterable[Block], taken: set[str]) -> list[Any]:
    """앱이 새로 쓴 것을 문서에 넣을 수 있게 — 이미 다른 자리에 있는 표·그림은 빼고(그 자리를
    지킨다), 겹치는 문단에는 새 번호를 준다. taken 에 쓴 번호를 더한다."""
    out: list[Any] = []
    for b in blocks:
        if b.id in taken:
            if not isinstance(b, Paragraph):
                continue
            head, n = b.id.rpartition("-")[0] or b.id, 1
            while (name := f"{head}-{n}") in taken:
                n += 1
            b = b.model_copy(update={"id": name})
        taken.add(b.id)
        out.append(b)
    return out


def replace_chapter(
    report: FinalReport, chapter: Chapter, homes: Mapping[str, str] | None = None
) -> FinalReport:
    """앱이 쓴 장을 넣는다. homes: 표·그림의 id → 목차에서 정한 절(부록) id.

    - 편집에서 고친 제목·표와 편집에서 더한 절은 남긴다.
    - 사람이 다른 장으로 옮긴 표·그림은 옮긴 자리를 지킨다. 다만 곧 다시 쓸 장에 남은 것은 옛 목차의
      자리이므로 새 자리로 온다."""
    old = next(c for c in report.chapters if c.id == chapter.id)
    names = {s.id: s for s in old.sections}
    fixed = {
        b.id: b
        for b in report_layout.reading_blocks(report)
        if not isinstance(b, Paragraph) and b.origin == "user"
    }
    objects = {b.id for s in chapter.sections for b in s.blocks if not isinstance(b, Paragraph)}
    others = [
        c if c.id == old.id or c.status == "written" or edited(c) else _without(c, objects)
        for c in report.chapters
    ]
    added = _added(old, {s.id for s in chapter.sections})
    rest = report.model_copy(
        update={
            "chapters": [
                c if c.id != old.id else c.model_copy(update={"sections": [s for _, s in added]})
                for c in others
            ]
        }
    )
    taken = all_ids(rest) | {s.id for s in chapter.sections}
    sections = [
        s.model_copy(
            update={
                "title": names[s.id].title if s.id in names else s.title,
                "blocks": fit((fixed.get(b.id, b) for b in s.blocks), taken),
            }
        )
        for s in chapter.sections
    ]
    for after, section in added:
        spot = next((n for n, s in enumerate(sections) if s.id == after), -1)
        sections.insert(spot + 1, section)
    made = chapter.model_copy(update={"title": old.title, "sections": sections})
    new = rest.model_copy(
        update={"chapters": [made if c.id == old.id else c for c in rest.chapters]}
    )
    return sent_home(report, new, homes or {})


def _added(chapter: Chapter, planned: set[str]) -> list[tuple[str, Section]]:
    """(바로 앞 절의 id, 편집에서 더한 절)."""
    befores = ["", *(s.id for s in chapter.sections)]
    return [(b, s) for b, s in zip(befores, chapter.sections, strict=False) if s.id not in planned]


def _without(chapter: Chapter, ids: set[str]) -> Chapter:
    return chapter.model_copy(
        update={
            "sections": [
                s.model_copy(update={"blocks": [b for b in s.blocks if b.id not in ids]})
                for s in chapter.sections
            ]
        }
    )


def sent_home(before: FinalReport, new: FinalReport, homes: Mapping[str, str]) -> FinalReport:
    """바꾸면서 문서 어디에도 없게 된 자료의 표·그림을 목차에서 정한 자리로 돌려보낸다. 그 자리의
    장을 다시 쓸 참이면 그때 들어간다."""
    have = all_ids(new)
    lost: dict[str, list[Block]] = {}
    for b in report_layout.reading_blocks(before):
        if b.id not in have and not isinstance(b, Paragraph) and (home := homes.get(b.id)):
            lost.setdefault(home, []).append(b)
    if not lost:
        return new
    return new.model_copy(
        update={
            "chapters": [
                c.model_copy(
                    update={
                        "sections": [
                            s.model_copy(update={"blocks": [*s.blocks, *lost.get(s.id, ())]})
                            for s in c.sections
                        ]
                    }
                )
                if c.status == "written" or edited(c)
                else c
                for c in new.chapters
            ],
            "appendices": [
                a.model_copy(update={"blocks": [*a.blocks, *lost.get(a.id, ())]})
                for a in new.appendices
            ],
        }
    )


def replace_paragraphs(
    report: FinalReport, new: Mapping[str, Block | list[Paragraph]]
) -> FinalReport:
    """번호가 같은 문단·표·그림을 바꾼다. 문단 하나를 여럿으로 나눌 수도 있다."""

    def swap(items: Iterable[Any]) -> list[Any]:
        out: list[Any] = []
        for b in items:
            made = new.get(b.id, b)
            out += made if isinstance(made, list) else [made]
        return out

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
            "appendices": [
                a.model_copy(update={"blocks": swap(a.blocks)}) for a in report.appendices
            ],
            "summary": ReportSummary(
                **{k: swap(getattr(report.summary, k)) for k in ReportSummary.model_fields}
            ),
        }
    )


def follow_plan(
    report: FinalReport,
    plan: ReportPlan,
    before: ReportPlan | None,
    homes: Mapping[str, str] | None = None,
) -> FinalReport:
    """확정한 목차에 맞춘 내용. 이어지는 절(번호가 같은 절 — 앱은 번호를 되쓰지 않는다)의 글은
    남긴다. 절이나 쓸 자료가 바뀐 장은 다시 쓸 장(`planned`)이 된다. 빠진 사람 글은 `displaced`."""
    was = {c.id: c for c in report.chapters}
    blocks = {s.id: s.blocks for c in report.chapters for s in c.sections}
    same = {c.id: _stuff(c) for c in before.chapters} if before else {}
    shown = {c.id: c.title for c in report.chapters}
    shown |= {s.id: s.title for c in report.chapters for s in c.sections}
    listed = {c.id: c.title for c in before.chapters} if before else {}
    listed |= {s.id: s.title for c in before.chapters for s in c.sections} if before else {}

    def title(line: PlanChapter | PlanSection) -> str:
        """목차에서 바꾸지 않은 제목이면 편집 화면에서 고친 제목을 그대로 둔다."""
        return shown.get(line.id, line.title) if listed.get(line.id) == line.title else line.title

    chapters = [
        Chapter(
            id=c.id,
            title=title(c),
            sections=[
                Section(id=s.id, title=title(s), level=s.level, blocks=blocks.get(s.id, []))
                for s in c.sections
            ],
            status=was[c.id].status if c.id in was and same.get(c.id) == _stuff(c) else "planned",
        )
        for c in plan.chapters
    ]
    new = report.model_copy(update={"chapters": chapters})
    return sent_home(report, new, homes or {})


def displaced(
    before: FinalReport,
    new: FinalReport,
    planned: Iterable[str],
    sources: Mapping[str, str] | None = None,
    titles: Mapping[str, str] | None = None,
) -> list[tuple[str, str]]:
    """바꾸면서 본문에서 빠진 사람 글 — (있던 자리의 제목, 글). planned: 옛 목차에 있던 절.
    편집에서 더한 절이 통째로 빠지면 그 절의 글 모두. sources: 자료 id → 이름(그림이 어느 자료의
    것인지 적는다). titles: 장·절 id → 옛 목차의 제목 — 이와 다르면 사람이 고친 제목이다."""
    kept = {x.id: x.title for c in new.chapters for x in (c, *c.sections)}

    def renamed(x: Chapter | Section) -> bool:
        listed = (titles or {}).get(x.id)
        return listed is not None and x.title not in (listed, kept.get(x.id))

    now = {b.id: b for b in report_layout.reading_blocks(new)}
    stays = {s.id for c in new.chapters for s in c.sections} | set(planned)
    out = []
    for c in before.chapters:
        if renamed(c):
            out.append((f"고친 장 제목 — {(titles or {})[c.id]}", c.title))
        for s in c.sections:
            if renamed(s):
                out.append((f"고친 절 제목 — {c.title}", s.title))
            gone = [
                b
                for b in s.blocks
                if (b.origin == "user" or s.id not in stays) and _words(now.get(b.id)) != _words(b)
            ]
            if text := "\n".join(t for b in gone if (t := _copy(b, sources or {}))):
                out.append((" — ".join(t for t in (c.title, s.title) if t), text))
    return out


def _copy(b: Block, sources: Mapping[str, str]) -> str:
    """옮겨 적을 수 있는 글 — 표는 줄마다 한 줄, 칸은 " | " 로."""
    if not isinstance(b, FigureBlock):
        return _words(b)
    where = next((sources.get(r.source, "") for r in b.refs), "")
    return f"[그림] {b.title or '제목 없음'}" + (f" — {where}" if where else "")


def _words(b: Block | None) -> str:
    """블록의 글."""
    if b is None:
        return ""
    if isinstance(b, Paragraph):
        return b.text.strip()
    rows = b.rows if isinstance(b, TableBlock) else []
    cells = (" | ".join(" ".join(c.text.split()) for c in row) for row in rows)
    lines = [b.title, *cells, *b.notes]
    return "\n".join(t for t in lines if t.strip())


def _stuff(chapter: PlanChapter) -> list[tuple[str, tuple[str, ...], tuple[str, ...]]]:
    return [(s.id, tuple(s.units), tuple(s.objects)) for s in chapter.sections]
