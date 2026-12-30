"""연구보고서의 칸 표 (ADR 0136·0137) — 편집 화면이 다루는 자리와 모양. 순수 함수.

칸의 이름은 문서 안 요소의 번호다: 장·절·부록의 제목 `<id>`, 표 `<id>`, 그림 `<id>`, 표·그림의
제목과 주석 `<id>.title`·`<id>.notes`, 참고문헌 `<id>`. 절의 글은 표·그림 사이마다 한 칸
`<절 id>.<순서>` 이다 — 문단을 나누고 합칠 수 있게. 문단의 번호는 `EditCell.places` 로 찾는다.

- 화면의 글은 한글 파일의 글이다. 저장된 `{{표:<id>}}` 는 "표 3.1" 로 보이고, 고쳐 쓴 글에서 그
  자리를 찾아 표식으로 되돌린다(`_Said`).
- 출처·표시를 잇는 규칙은 `rules/report_edit`(저장 규칙) 한 곳이다. 여기서는 그 결과를 먼저 보여
  주고, 고치면서 없어지는 표시를 알린다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from rra.domain.models.edit_doc import (
    MAX_ROWS,
    CellState,
    EditFigure,
    EditSpan,
)
from rra.domain.models.final_report import (
    Advisor,
    Block,
    FigureBlock,
    FinalReport,
    Paragraph,
    Participation,
    Researcher,
    TableBlock,
)
from rra.domain.models.final_report_settings import OutlineSettings, ReportLayout
from rra.domain.models.final_report_work import META_KEY, ReportWork
from rra.domain.models.form import FormColumn, FormRow, FormSection
from rra.domain.models.project import WorkDoc
from rra.domain.rules import (
    edit_cells,
    edit_map,
    report_edit,
    report_layout,
    report_moves,
    report_share,
)
from rra.domain.rules.edit_slots import Codec, Layout, Note, Origin, Path, Settle, Slot, Written

FIXED_TITLE = "첫 장과 마지막 장의 제목은 정해져 있어 볼 수만 있습니다."
TOO_BIG = "표가 커서 이 화면에서는 고칠 수 없습니다."
FIGURE_ONLY = "그림은 올린 자료에서 가져와 볼 수만 있습니다."
MERGED = "합쳐진 칸이 있는 표입니다. 화면을 새로 불러온 뒤 다시 고쳐 주십시오."
CHECK_GONE = (
    "고친 문장에 있던 '견주어 볼 곳' 표시가 없어졌습니다. 고친 글이 원문과 맞는지 확인해 주십시오."
)
SOURCE_GONE = (
    "원래 있던 문장을 옮긴 것인지 새로 쓴 글인지 가릴 수 없어 출처를 잇지 않았습니다. 출처가 "
    "필요하면 문단을 고치지 않은 채 통째로 옮겨 먼저 저장한 뒤 고쳐 주십시오."
)
SOURCE_MIXED = (
    "옮겨 온 글의 출처를 이 문단에 이었습니다. 함께 새로 쓴 글은 그 출처에서 온 것이 아니니, "
    "구별이 필요하면 문단을 나누어 주십시오."
)
SAID = {
    "check": (edit_map.CHECK_DROPPED, CHECK_GONE),
    "source": (edit_map.EVIDENCE_DROPPED, SOURCE_GONE),
    "mixed": (edit_map.EVIDENCE_MIXED, SOURCE_MIXED),
}
NOT_BODY = (
    "본문 문단이 아닌 칸으로 옮긴 글에는 출처와 '견주어 볼 곳' 표시가 이어지지 않습니다. 원문과 "
    "맞는지 확인해 주십시오."
)
WAITS = {True: "확인 필요 — 직접 고쳐 주십시오.", False: "확인 필요 — 자료마다 숫자가 다릅니다."}
MAX_MARK = 400
MAX_COLUMNS = 64
MAX_ID = 40
_COLUMNS = {
    "researchers": (Researcher, {"role": "역할", "rank": "직급", "affiliation": "소속",
                                 "name": "성명"}),
    "advisors": (Advisor, {"organization": "소속", "name": "성명"}),
    "participation": (Participation, {"name": "성명", "part": "담당", "note": "비고"}),
}  # fmt: skip


def _name(text: str) -> str:
    flat = " ".join(text.split())
    most = edit_cells.MAX_NAME
    return flat if len(flat) <= most else flat[: most - 1] + "…"


def _flat(text: str) -> str:
    return " ".join(text.splitlines()).strip()


class _Said:
    """저장된 글 ↔ 보이는 글 — 표·그림을 가리키는 표식만 다르다."""

    def __init__(self, numbered: report_layout.Numbered, texts: Iterable[str] = ()):
        self.shown = numbered.text
        # 표식이 든 문장 — 다른 칸으로 옮겨도 가리키던 표·그림을 가리킨다
        said = {s for t in texts if "{{" in t for s in report_moves.sentences(t) if "{{" in s}
        self.pointed = {
            shown: s
            for s in sorted(said)
            if len(shown := _flat(self.shown(s))) >= report_moves.PIECE
        }

    def back(self, text: str, *was: str) -> str:
        """고친 글에서 `was`(있던 글)의 표식을 되돌린다. 사람이 새로 적은 번호는 글 그대로다."""
        for shown, stored in self.pointed.items():
            text = text.replace(shown, stored)
        marks: dict[str, list[str]] = {}
        for old in was:
            for m in report_layout.POINTER.finditer(old):
                marks.setdefault(self.shown(m[0]), []).append(m[0])
        if not marks:
            return text
        words = sorted(marks, key=len, reverse=True)
        # "표 3.1" 이 "표 3.12"·"표 3.1.2" 의 앞부분에 걸리지 않게
        wanted = re.compile(rf"(?:{'|'.join(map(re.escape, words))})(?!\d|\.\d)")

        def one(m: re.Match[str]) -> str:
            left = marks[m[0]]
            return left.pop(0) if len(left) > 1 else left[0]

        return wanted.sub(one, text)


def _line(said: _Said) -> Codec:
    def write(raw: Any, value: Any, origins: Sequence[Origin]) -> Written:  # noqa: ARG001
        old = str(raw or "")
        same = " ".join(said.shown(old).split()) == value
        return Written(old if same else said.back(value, old))

    return Codec(read=lambda raw: said.shown(str(raw or "")), write=write)


def _lines(said: _Said, *, joined: bool = False) -> Codec:
    """글 목록, 또는 줄로 나뉜 글 하나(joined)."""

    def items(raw: Any) -> list[str]:
        rows = str(raw or "").splitlines() if joined else (raw or [])
        return [t for t in rows if t.strip()]

    def write(raw: Any, value: Any, origins: Sequence[Origin]) -> Written:
        old = items(raw)
        out = []
        for text, o in zip(value, origins, strict=True):
            was = old[o.ref] if o.ref is not None and o.ref < len(old) else None
            keep = was is not None and _flat(said.shown(was)) == text
            out.append(was if keep else said.back(text, *([was] if was else old)))
        if out == old:
            return Written(raw)
        return Written("\n".join(out) if joined else out)

    return Codec(read=lambda raw: [_flat(said.shown(t)) for t in items(raw)], write=write)


class _Table:
    """HTML 표처럼 적힌 줄 ↔ 칸의 격자. 합쳐진 칸은 왼쪽 위 자리에 글이 있다."""

    def __init__(self, block: TableBlock):
        taken: set[tuple[int, int]] = set()
        self.at: list[list[tuple[int, int]]] = []
        self.spans: list[EditSpan] = []
        self.rows = len(block.rows)
        for r, row in enumerate(block.rows):
            col, spots = 0, []
            for cell in row:
                while (r, col) in taken:
                    col += 1
                high = min(cell.rowspan, self.rows - r)
                taken |= {(r + i, col + j) for i in range(high) for j in range(cell.colspan)}
                if high > 1 or cell.colspan > 1:
                    self.spans.append(EditSpan(row=r, col=col, rows=high, cols=cell.colspan))
                spots.append((r, col))
            self.at.append(spots)
        self.columns = max((c + 1 for _, c in taken), default=0)

    @property
    def fits(self) -> bool:
        return 0 < self.rows <= MAX_ROWS and 0 < self.columns <= MAX_COLUMNS

    def codec(self, said: _Said) -> Codec:
        def read(raw: Any) -> list[dict[str, str]]:
            return [
                {f"c{c}": said.shown(cell["text"]) for cell, (_, c) in zip(row, at, strict=True)}
                for row, at in zip(raw, self.at, strict=True)
            ]

        def write(raw: Any, value: Any, origins: Sequence[Origin]) -> Written:  # noqa: ARG001
            left = {(r, k): t for r, row in enumerate(value) for k, t in row.items()}
            made = []
            for row, at in zip(raw, self.at, strict=True):
                cells = []
                for cell, (r, c) in zip(row, at, strict=True):
                    text = left.pop((r, f"c{c}"), "")
                    same = said.shown(cell["text"]).strip() == text
                    cells.append(cell if same else {**cell, "text": said.back(text, cell["text"])})
                made.append(cells)
            if left:  # 합쳐져 없는 자리에 적은 글 — 말없이 버리지 않는다
                raise edit_map.CellRejected(MERGED)
            return Written(made)

        return Codec(read=read, write=write)


class _Run:
    """표·그림 사이에 이어지는 문단들. 같은 목록(`blocks`)을 여러 칸이 나눠 맡는다."""

    def __init__(self, said: _Said, notes: Mapping[str, str], order: int, head: str, taken: set):
        self.said, self.notes, self.order = said, notes, order
        self.head, self.taken = head, taken

    def _split(self, raw: Any) -> tuple[list[Any], list[Any], list[Any]]:
        """(앞의 것, 이 칸의 문단, 뒤의 것)."""
        blocks = list(raw or [])
        cuts = [i for i, b in enumerate(blocks) if b["kind"] != "paragraph"]
        start = cuts[self.order - 1] + 1 if self.order else 0
        end = cuts[self.order] if self.order < len(cuts) else len(blocks)
        return blocks[:start], blocks[start:end], blocks[end:]

    def read(self, raw: Any) -> list[str]:
        return [_flat(self.said.shown(p["text"])) for p in self._split(raw)[1]]

    def marks(self, raw: Any) -> list[str]:
        return [self._mark(Paragraph.model_validate(p)) for p in self._split(raw)[1]]

    def _mark(self, p: Paragraph) -> str:
        said = [self.notes.get(p.id, "")]
        if p.needs:
            said.append(WAITS["hand" in p.needs])
        said += [f"⚠ {why}" for why in dict.fromkeys(c.reason for c in p.checks)]
        return " ".join(t for t in said if t)[:MAX_MARK]

    def write(self, raw: Any, value: Any, origins: Sequence[Origin]) -> Written:
        before, own, after = self._split(raw)
        old = [Paragraph.model_validate(p) for p in own]
        texts = [p.text for p in old]
        taken = set(self.taken)
        new: list[Paragraph] = []
        for text, o in zip(value, origins, strict=True):
            was = old[o.ref] if o.ref is not None and o.ref < len(old) else None
            if was is not None and not o.split:
                same = _flat(self.said.shown(was.text)) == text
                stored = was.text if same else self.said.back(text, was.text, *texts)
                new.append(was if same else was.model_copy(update={"text": stored}))
                continue
            stored = self.said.back(text, *([was.text] if was else []), *texts)
            new.append(Paragraph(id=self._id(was, taken), text=stored, origin="user"))
        known = {p.id: p for p in old}
        dumped = [
            own[old.index(p)] if known.get(p.id) is p else p.model_dump(mode="json") for p in new
        ]
        return Written([*before, *dumped, *after])  # 출처와 표시는 칸을 모두 놓은 뒤에(`_settled`)

    def _id(self, was: Paragraph | None, taken: set[str]) -> str:
        """나눈 조각은 원래 번호에, 새 문단은 이 칸의 이름에 순번을 붙인다."""
        head, n = was.id if was and len(was.id) <= MAX_ID - 4 else self.head, 1
        while (name := f"{head}-{n}") in taken:
            n += 1
        taken.add(name)
        return name

    def codec(self) -> Codec:
        return Codec(read=self.read, write=self.write, marks=self.marks)


class _Cells:
    """보고서 하나의 칸들 — 읽는 차례는 한글 파일과 같다."""

    def __init__(
        self,
        report: FinalReport,
        work: ReportWork,
        layout: ReportLayout,
        outline: OutlineSettings,
    ):
        self.report, self.layout, self.outline = report, layout, outline
        self.numbered = report_layout.number(report, layout)
        self.said = _Said(self.numbered, (p.text for _, p in report_layout.paragraphs(report)))
        self.notes = report_share.notes(report, work.sources)
        self.labels = report_share.labels(layout)
        self.taken = report_edit.all_ids(report)
        self.slots: list[Slot] = []

    def all(self) -> tuple[Slot, ...]:
        self._front()
        for key, title in self.labels["summary"].items():
            self._texts(f"summary.{key}", ("summary", key), title, report_share.SUMMARY,
                        getattr(self.report.summary, key))  # fmt: skip
        self._chapters()
        self._references()
        self._texts("practical.0", ("practical",), "본문", report_share.PRACTICAL,
                    self.report.practical)  # fmt: skip
        for a in self.report.appendices:
            group = self._heading(a.id)
            at: Path = ("appendices", ("id", a.id))
            self._title(a.id, (*at, "title"), "제목", group)
            self._blocks(a.id, (*at, "blocks"), a.blocks, "본문", group)
        self._bibliographic()
        return tuple(self.slots)

    # ── 도우미 ────────────────────────────────────────────
    def _heading(self, id_: str) -> str:
        return _name(self.said.shown(self.numbered.headings[id_]))

    def _add(self, name: str, path: Path, title: str, group: str, codec: Codec,
             kind: str = "text", **more: Any) -> None:  # fmt: skip
        section = {k: more.pop(k) for k in ("columns", "rows", "personal") if k in more}
        self.slots.append(
            Slot(
                FormSection(key="cell", title=_name(title), kind=kind, group=group, **section),
                path=path,
                name=name,
                codec=codec,
                ai=False,  # 원문과 견주는 규칙이 다른 글이다 — 이 화면의 AI 고치기로 보내지 않는다
                **more,
            )
        )

    def _title(self, name: str, path: Path, title: str, group: str, **more: Any) -> None:
        self._add(name, path, title, group, _line(self.said), **more)

    # ── 구성 ──────────────────────────────────────────────
    def _front(self) -> None:
        for key, title in self.labels["front"].items():
            at = ("front", key)
            if key not in _COLUMNS:
                self._title(f"front.{key}", at, title, "표지와 앞붙이")
                continue
            columns = tuple(FormColumn(key=k, title=t) for k, t in _COLUMNS[key][1].items())
            codec = Codec(read=lambda raw: raw or [], write=self._people(_COLUMNS[key][0]))
            self._add(f"front.{key}", at, title, "표지와 앞붙이", codec, "table",
                      columns=columns, personal=True)  # fmt: skip

    @staticmethod
    def _people(model: type) -> Callable[..., Written]:
        def write(raw: Any, value: Any, origins: Sequence[Origin]) -> Written:  # noqa: ARG001
            return Written([model.model_validate(row).model_dump() for row in value])

        return write

    def _bibliographic(self) -> None:
        group = next(
            (c.title for c in self.layout.components if c.body == "bibliographic"), "서지자료"
        )
        blank = self.report.model_copy(
            update={"front": self.report.front.model_copy(update={"bibliographic": {}})}
        )
        for key, label, value in report_layout.bibliographic(blank, self.layout):
            self._add(f"front.bibliographic.{key}", ("front", "bibliographic", key), label, group,
                      _lines(self.said, joined=True), "paragraphs",
                      empty=_flat(self.said.shown(value)))  # fmt: skip

    def _chapters(self) -> None:
        last = len(self.report.chapters) - 1
        for n, c in enumerate(self.report.chapters):
            group = self._heading(c.id)
            at: Path = ("chapters", ("id", c.id))
            fixed = {"state": CellState.FIXED, "reason": FIXED_TITLE} if n in (0, last) else {}
            self._title(c.id, (*at, "title"), "장 제목", group, **fixed)
            for s in c.sections:
                here: Path = (*at, "sections", ("id", s.id))
                number = self.numbered.numbers[s.id]
                self._title(s.id, (*here, "title"), f"{number} 절 제목", group)
                self._blocks(s.id, (*here, "blocks"), s.blocks, self._heading(s.id), group)

    def _references(self) -> None:
        found = report_layout.ordered_references(self.report.references)
        listed = {r.id for r in found}
        found += [r for r in self.report.references if r.id not in listed]
        group = next((c.title for c in self.layout.components if c.body == "references"),
                     "참고문헌")  # fmt: skip
        for n, r in enumerate(found, 1):
            self._title(r.id, ("references", ("id", r.id), "text"), f"참고문헌 {n}", group)

    def _texts(self, name: str, path: Path, title: str, group: str,
               items: Sequence[Paragraph], order: int = 0) -> None:  # fmt: skip
        run = _Run(self.said, self.notes, order, f"u{len(self.slots)}", self.taken)
        self._add(name, path, title, group, run.codec(), "paragraphs", gaps=True,
                  names=tuple(p.id for p in items))  # fmt: skip

    def _blocks(
        self, home: str, path: Path, blocks: Sequence[Block], title: str, group: str
    ) -> None:
        run: list[Paragraph] = []
        order, after = 0, ""
        for b in blocks:
            if isinstance(b, Paragraph):
                run.append(b)
                continue
            self._texts(f"{home}.{order}", path, title + after, group, run, order)
            self._object(b, (*path, ("id", b.id)), group)
            run, order = [], order + 1
            after = f" ({self.numbered.inline[b.id]} 다음)"
        self._texts(f"{home}.{order}", path, title + after, group, run, order)

    def _object(self, b: TableBlock | FigureBlock, path: Path, group: str) -> None:
        name = self.numbered.inline[b.id]
        self._title(f"{b.id}.title", (*path, "title"), f"{name} 제목", group)
        if isinstance(b, FigureBlock):
            section = FormSection(key="cell", title=_name(name), kind="blank", group=group)
            shown = EditFigure(id=f"g:{b.id}", caption=self.said.shown(b.title), figure_id=b.image)
            self.slots.append(
                Slot(section, name=b.id, state=CellState.FIXED, reason=FIGURE_ONLY,
                     figures=(shown,))
            )  # fmt: skip
        else:
            self._table(b, path, name, group)
        self._add(f"{b.id}.notes", (*path, "notes"), f"{name} 주석", group, _lines(self.said),
                  "paragraphs")  # fmt: skip

    def _table(self, b: TableBlock, path: Path, name: str, group: str) -> None:
        grid = _Table(b)
        if not grid.fits:
            section = FormSection(key="cell", title=_name(name), kind="blank", group=group)
            self.slots.append(Slot(section, name=b.id, state=CellState.FIXED, reason=TOO_BIG))
            return
        self._add(
            b.id, (*path, "rows"), name, group, grid.codec(self.said), "table",
            columns=tuple(FormColumn(key=f"c{c}", title=f"{c + 1}열") for c in range(grid.columns)),
            rows=tuple(FormRow(key=f"r{r}", title=f"{r + 1}줄") for r in range(grid.rows)),
            spans=tuple(grid.spans),
        )  # fmt: skip


def final_report_layout(
    layout: ReportLayout, outline: OutlineSettings
) -> Callable[[WorkDoc], Layout]:
    def made(doc: WorkDoc) -> Layout:
        try:
            report = report_edit.read(doc.content)
            work = ReportWork.model_validate(doc.meta.get(META_KEY) or {})
        except ValidationError:
            return Layout(content={}, slots=(), readable=False)
        slots = _Cells(report, work, layout, outline).all()
        if len({s.key for s in slots}) != len(slots):  # 번호가 겹친 문서는 저장할 수도 없다
            return Layout(content={}, slots=(), readable=False)
        return Layout(content=report.model_dump(mode="json"), slots=slots, settle=_settled(report))

    return made


# ── 칸을 모두 놓은 뒤 ───────────────────────────────────────
def _settled(before: FinalReport) -> Settle:
    """출처와 표시를 문서 전체에서 잇는다(다른 칸으로 옮긴 글도). 잇지 못한 것은 그 자리에
    알린다."""

    def settle(
        content: dict[str, Any], texts: Mapping[str, tuple[str, str]], earlier: Any = None
    ) -> tuple[dict[str, Any], dict[str, list[Note]]]:
        try:
            after = report_edit.read(content)
        except ValidationError:
            return content, {}  # 저장 규칙이 까닭을 말한다
        after = _numbered(before, after, earlier)
        spots = _spots(after)
        runs = {key for key, _ in spots.values()}
        other = {key: t for key, t in texts.items() if key not in runs}
        made, lost = report_edit.follow(before, after, other, earlier)
        lost += _rewritten(before, [p for _, p in report_layout.paragraphs(made)], lost)
        notes: dict[str, list[Note]] = {}
        told: set[tuple[str, bool]] = set()
        for x in lost:
            key, index = spots.get(x.at, (x.at, 0))
            if x.at not in spots and (key, True) in told:
                continue  # 문단이 아닌 칸에는 한 번만
            told.add((key, x.at not in spots))
            code, said = SAID[x.kind]
            said = said if x.at in spots else NOT_BODY
            notes.setdefault(key, []).append(Note(index, code, said, x.text))
        return made.model_dump(mode="json"), notes

    return settle


def _numbered(
    before: FinalReport, after: FinalReport, earlier: report_edit.Earlier | None
) -> FinalReport:
    """앞 판에서 쓰던 번호를 새 문단에 다시 주지 않는다 — 번호가 같으면 되돌아온 것으로 본다."""
    if earlier is None:
        return after
    here, taken = report_edit.all_ids(before), report_edit.all_ids(after)
    new: dict[str, Block | list[Paragraph]] = {}
    for _, p in report_layout.paragraphs(after):
        if p.id in here or p.id not in earlier.past.ids:
            continue
        head, _, n = p.id.rpartition("-")
        count = int(n)
        while (name := f"{head}-{count}") in taken or name in earlier.past.ids:
            count += 1
        taken.add(name)
        new[p.id] = p.model_copy(update={"id": name})
    return report_edit.replace_paragraphs(after, new) if new else after


def _rewritten(
    before: FinalReport, made: Sequence[Paragraph], told: Sequence[report_moves.Lost]
) -> list[report_moves.Lost]:
    """나눈 조각을 아주 다른 글로 바꾼 것 — 번호가 원래 문단에서 왔다(`_Run._id`)."""
    was = {p.id: p for _, p in report_layout.paragraphs(before)}
    done = {x.at for x in told if x.kind == "source"}
    out = []
    for p in made:
        old = was.get(p.id.rpartition("-")[0])
        if p.id not in was and p.id not in done and old is not None and old.refs and not p.refs:
            out.append(report_moves.Lost(p.id, old.text, "source"))
    return out


def _spots(report: FinalReport) -> dict[str, tuple[str, int]]:
    """문단의 번호 → (칸의 이름, 그 칸의 몇째 문단). `_Cells` 가 붙인 이름과 같다."""
    parts: list[tuple[str, Sequence[Block]]] = [
        (f"summary.{key}", getattr(report.summary, key))
        for key in type(report.summary).model_fields
    ]
    bodies = [(s.id, s.blocks) for c in report.chapters for s in c.sections]
    bodies += [("practical", report.practical), *((a.id, a.blocks) for a in report.appendices)]
    for home, blocks in bodies:
        run: list[Block] = []
        order = 0
        for b in blocks:
            if isinstance(b, Paragraph):
                run.append(b)
            else:
                parts.append((f"{home}.{order}", run))
                run, order = [], order + 1
        parts.append((f"{home}.{order}", run))
    return {p.id: (key, n) for key, items in parts for n, p in enumerate(items)}
