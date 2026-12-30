"""칸 표로 읽고 되돌리기 (ADR 0136) — 순수 함수. 작업 문서 내용의 어느 자리(`Slot.path`)가 어떤
모양의 칸인지는 `rules/edit_tables` 가 적고, 여기는 그 표대로 칸을 만들고 고친 칸만 제자리에 놓는다.

- 값의 모양과 문단 번호는 `rules/edit_map`(서식 값 ↔ 블록) 그대로다.
- 문단마다 딸린 것(출처 번호·청구항의 인용·행의 주인)은 `Codec` 이 잇는다. 모르는 문단에 새로 지어
  붙이지 않는다 — 받을지는 그 문서의 저장 규칙이 정한다.
- 손대지 않은 자리는 받은 값 그대로다.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from rra.domain.models.draft import Section, Sentence
from rra.domain.models.edit_doc import (
    CellState,
    EditAllow,
    EditBlock,
    EditCell,
    EditFigure,
    EditNotice,
    EditParagraph,
    EditSpan,
    EditTable,
    Shape,
)
from rra.domain.models.form import FormSection
from rra.domain.rules import edit_cells, edit_map
from rra.domain.rules import forms as form_rules
from rra.domain.rules.versions import Piece, dropped_evidence, section_from_pieces

# 내용 안의 자리 — 글자는 그 이름의 값, (이름, 값) 은 목록에서 그 이름이 그 값인 항목
Path = tuple[str | tuple[str, str], ...]
# (열 key — 글 칸이면 빈 글, 글) → 그 문서의 저장 규칙이 남기는 글
Clean = Callable[[str, str], str]


class SlotMissing(KeyError):
    """칸 표가 가리키는 자리가 내용에 없다."""


@dataclass(frozen=True)
class Origin:
    """문단 하나가 어느 원래 항목에서 왔는가 (모르면 None)."""

    ref: int | None = None
    split: bool = False


@dataclass(frozen=True)
class Note:
    """되돌리면서 알릴 것 — `index` 번째 문단."""

    index: int
    code: str
    message: str
    text: str = ""


@dataclass(frozen=True)
class Written:
    raw: Any
    notes: list[Note] = field(default_factory=list)


@dataclass(frozen=True)
class Codec:
    """저장된 꼴 ↔ 칸의 값. `marks` = 문단 뒤에 보일 표시(출처 번호) — 보기만."""

    read: Callable[[Any], Any]
    write: Callable[[Any, Any, Sequence[Origin]], Written]
    marks: Callable[[Any], list[str]] = lambda raw: []


Settle = Callable[
    [dict[str, Any], Mapping[str, tuple[str, str]], Any], tuple[Any, Mapping[str, list[Note]]]
]
PLAIN = Codec(read=lambda raw: raw, write=lambda raw, value, origins: Written(value))


@dataclass(frozen=True)
class Slot:
    """칸 하나. `path` 가 비면 보기만 하는 칸이고 `value` 를 보인다."""

    section: FormSection
    path: Path = ()
    name: str = ""  # 칸의 이름이 항목의 key 와 다를 때 (문서 안 요소의 번호)
    value: Any = None
    state: CellState = CellState.EDITABLE
    reason: str = ""
    codec: Codec = PLAIN
    clean: Clean | None = None
    bullet: str | None = None  # None 이면 서식의 머리표
    empty: str = ""  # 비어 있으면 파일에 대신 나가는 글
    max_blocks: int = 0  # 설정보다 좁은 상한 (0 이면 설정대로)
    max_chars: int = 0
    ai: bool = True  # 문단을 AI 로 고칠 수 있는가
    cleaned: str = edit_map.CLEANED_MESSAGE  # `clean` 이 글을 지웠을 때의 알림
    hint: str = ""  # 저장 규칙이 글을 바꿔 버려 저장하지 않을 때의 안내
    refused: str = ""  # 저장 규칙이 이 칸의 글을 거절했을 때 덧붙일 말 — 이 화면에서 할 수 있는 일
    # 비어 있는 문단이 뜻을 갖는 칸(채워야 할 자리) — `codec` 이 "" 로 읽고, 보내지 않아도 남는다
    gaps: bool = False
    figures: tuple[EditFigure, ...] = ()  # 칸 끝에 보이는 그림 — 보기만
    spans: tuple[EditSpan, ...] = ()  # 표의 합쳐진 칸
    names: tuple[str, ...] = ()  # 문단마다 문서 안의 번호 (바로 가기)

    @property
    def key(self) -> str:
        return self.name or self.section.key


@dataclass(frozen=True)
class Layout:
    """문서 하나의 칸 표. `content` = 읽고 쓰는 바탕(그 기능의 화면·파일이 보는 꼴)."""

    content: Mapping[str, Any]
    slots: tuple[Slot, ...]
    readable: bool = True
    notices: tuple[str, ...] = ()  # 문서를 열 때 위에 보일 안내
    # 되돌리기: 이전 버전에서 가져오는 내용의 이름들(None 이면 전부 — 저장 규칙이 고른다)
    carry: tuple[str, ...] | None = None
    own_ground: bool = False  # 되돌릴 글의 근거가 그 버전 안에 있다(출처 번호·원래 글)
    # 고친 칸을 모두 놓은 뒤 칸 사이의 일을 맞춘다.
    # (내용, 칸마다 (전, 뒤) 글, 앞 판 찾기) → (내용, 칸마다 알림)
    settle: Settle | None = None
    same: tuple[str, ...] = ()  # 이 값이 다른 버전으로는 되돌리지 않는다


def advice(layout: Layout, keys: Collection[str], message: str) -> str:
    """거절 문구가 가리키는 고친 칸의 덧붙일 말 — 문구에 칸 이름이 없으면 덧붙이지 않는다."""
    for slot in layout.slots:
        if slot.refused and slot.key in keys and f"'{slot.section.title}'" in message:
            return slot.refused
    return ""


# ── 자리 ──────────────────────────────────────────────────
def _find(value: Any, step: str | tuple[str, str]) -> Any:
    if isinstance(step, str):
        if isinstance(value, Mapping) and step in value:
            return value[step]
    elif isinstance(value, list | tuple):
        for item in value:
            if isinstance(item, Mapping) and item.get(step[0]) == step[1]:
                return item
    raise SlotMissing(str(step))


def get(content: Any, path: Path) -> Any:
    for step in path:
        content = _find(content, step)
    return content


def put(content: Any, path: Path, value: Any) -> Any:
    """그 자리만 바꾼 새 내용 — 받은 내용은 그대로. 없는 이름은 만들고 없는 항목은 못 찾는다."""
    if not path:
        return value
    step, rest = path[0], path[1:]
    if isinstance(step, str):
        now = dict(content) if isinstance(content, Mapping) else {}
        now[step] = put(now.get(step), rest, value)
        return now
    chosen = _find(content, step)
    return [put(item, rest, value) if item is chosen else item for item in content]


def filled(layout: Layout) -> dict[str, Any]:
    """고칠 수 있는 칸의 자리가 모두 있는 내용 — 저장 규칙은 없는 이름을 '바꾸지 않음'으로 읽으므로,
    비어 있던 칸으로 되돌릴 때는 빈 값을 적어야 한다."""
    content: Any = layout.content
    for slot in layout.slots:
        if not slot.path or slot.state is not CellState.EDITABLE:
            continue
        try:
            get(content, slot.path)
        except SlotMissing:
            content = put(content, slot.path, form_rules.empty_value(slot.section))
    return dict(content)


# ── 읽기 ──────────────────────────────────────────────────
def cells(layout: Layout, version: int, allow: Callable[[Shape], EditAllow]) -> list[EditCell]:
    return [_cell(layout, slot, version, allow) for slot in layout.slots]


def _raw(content: Any, slot: Slot) -> Any:
    try:
        return get(content, slot.path)
    except SlotMissing:
        return None


def _cell(
    layout: Layout, slot: Slot, version: int, allow: Callable[[Shape], EditAllow]
) -> EditCell:
    section, state, reason = slot.section, slot.state, slot.reason
    raw = _raw(layout.content, slot) if slot.path else slot.value
    marks: list[str] = []
    try:
        value = slot.codec.read(raw) if slot.path else raw
        if not slot.gaps:
            value = form_rules.normalize_value(section, value)
        if slot.path and raw:
            marks = slot.codec.marks(raw)
        if marks and len(marks) != len(value):
            raise ValueError("문단 수가 다르다")
    except (ValueError, TypeError, KeyError, AttributeError):
        value, marks = form_rules.empty_value(section), []  # 덮어쓰지 않게 잠근다
        state, reason = CellState.FIXED, edit_cells.UNREADABLE
    shape = edit_cells.shape_of(section)
    limits = allow(shape)
    narrow: dict[str, Any] = {
        name: min(getattr(limits, name), cap)
        for name, cap in (("max_blocks", slot.max_blocks), ("max_chars", slot.max_chars))
        if cap
    }
    if section.personal or not slot.ai:
        narrow["ai"] = False
    bullet = section.bullet.strip() if slot.bullet is None else slot.bullet
    blocks = _marked(edit_map.value_blocks(section, value, version, slot.key), marks)
    return EditCell(
        key=slot.key,
        title=section.title,
        group=section.group,
        state=state,
        reason=reason,
        shape=shape,
        bullet=bullet if shape == "lines" else "",
        required=section.required,
        empty=slot.empty,
        allow=limits.model_copy(update=narrow) if narrow else limits,
        blocks=[*blocks, *slot.figures],
        spans=list(slot.spans),
        places={name: b.id for name, b in zip(slot.names, blocks, strict=False)},
    )


def _marked(blocks: Sequence[EditBlock], marks: Sequence[str]) -> list[EditBlock]:
    return [
        b.model_copy(update={"mark": marks[i]}) if i < len(marks) else b
        for i, b in enumerate(blocks)
    ]


# ── 되돌리기 ──────────────────────────────────────────────
@dataclass(frozen=True)
class SlotsEdit:
    content: dict[str, Any]
    cells: dict[str, list[EditBlock]]  # 실제로 바뀐 칸의 다듬은 블록
    notices: list[EditNotice]


def apply(
    layout: Layout,
    version: int,
    now: Mapping[str, EditCell],
    patches: Mapping[str, Sequence[EditBlock]],
    earlier: Any = None,
) -> SlotsEdit:
    """고친 칸만 제자리에 놓은 내용. 고칠 수 없는 칸·표에 없는 칸은 지금 값 그대로다."""
    slots = {s.key: s for s in layout.slots if s.path and s.key in now and now[s.key].editable}
    done = edit_map.apply_to_values(
        {k: s.section for k, s in slots.items()},
        version,
        now,
        {k: v for k, v in patches.items() if k in slots},
    )
    content: Any = layout.content
    out: dict[str, list[EditBlock]] = {}
    notices = list(done.notices)
    for key, value in done.values.items():
        slot = slots[key]
        raw = _raw(content, slot)  # 같은 목록을 나눠 맡은 칸이 있어 앞의 고침 위에 놓는다
        value, blocks, cleaned = _cleaned(slot, value, done.cells[key])
        if slot.gaps:
            blocks = _with_gaps(now[key].blocks, blocks)
            value = [edit_map.plain(b.runs) for b in blocks if isinstance(b, EditParagraph)]
        notices += cleaned
        written = slot.codec.write(raw, value, _origins(blocks, version, key))
        if written.raw == raw:
            continue
        content = put(content, slot.path, written.raw)
        out[key] = _marked(blocks, slot.codec.marks(written.raw))
        notices += _told(key, blocks, written.notes)
    if out and layout.settle is not None:
        texts = {k: (edit_map.text_of(now[k].blocks), edit_map.text_of(b)) for k, b in out.items()}
        content, notes = layout.settle(dict(content), texts, earlier)
        for key, blocks in out.items():
            out[key] = _marked(blocks, slots[key].codec.marks(_raw(content, slots[key])))
            notices += _told(key, blocks, notes.get(key, ()))
    return SlotsEdit(content=dict(content), cells=out, notices=notices)


def _told(key: str, blocks: Sequence[EditBlock], notes: Sequence[Note]) -> list[EditNotice]:
    return [
        EditNotice(
            code=n.code,
            cell=key,
            block=blocks[n.index].id if blocks else "",
            text=n.text[:200],
            message=n.message,
        )
        for n in notes
    ]


def _with_gaps(now: Sequence[EditBlock], sent: Sequence[EditBlock]) -> list[EditBlock]:
    """채우지 않은 빈 문단을 있던 자리에 — 화면은 빈 문단을 보내지 않는다."""
    out = list(sent)
    before: list[str] = []
    for b in now:
        if not isinstance(b, EditParagraph):
            continue
        if edit_map.plain(b.runs).strip() or any(x.id == b.id for x in out):
            before.append(b.id)
            continue
        spots = [
            n
            for n, x in enumerate(out, start=1)
            if x.id in before or (isinstance(x, EditParagraph) and x.split_from in before)
        ]
        out.insert(max(spots, default=0), b)
        before.append(b.id)
    return out


def _origins(blocks: Sequence[EditBlock], version: int, key: str) -> list[Origin]:
    out: list[Origin] = []
    for b in blocks:
        if not isinstance(b, EditParagraph):
            continue
        ref = edit_map.parse_id(b.id, version, key)
        split = ref is None and b.split_from is not None
        out.append(Origin(edit_map.parse_id(b.split_from, version, key) if split else ref, split))
    return out


def _one_line(_: str, text: str) -> str:
    """한 줄 항목의 값(`forms.normalize_value`)과 같은 띄어쓰기."""
    return " ".join(text.split())


def _cleaned(
    slot: Slot, value: Any, blocks: Sequence[EditBlock]
) -> tuple[Any, list[EditBlock], list[EditNotice]]:
    """저장 규칙이 지울 것을 먼저 지운다 — 화면에 약속한 글과 저장된 글이 같도록."""
    rule = slot.clean or (_one_line if slot.section.kind == "text" else None)
    if rule is None or slot.section.kind in ("choice", "blank"):
        return value, list(blocks), []
    notices: list[EditNotice] = []

    def clean(column: str, text: str, block: str) -> str:
        made = rule(column, text)
        if len(edit_map.letters(made)) < len(edit_map.letters(text)):
            notices.append(
                EditNotice(
                    code=edit_map.TEXT_CLEANED,
                    cell=slot.key,
                    block=block,
                    text=made[:200],  # 저장된 글 — 화면이 이 글에 맞춘다
                    message=slot.cleaned,
                )
            )
        return made

    if slot.section.kind == "table":
        table = next(b for b in blocks if isinstance(b, EditTable))
        rows = [
            r.model_copy(
                update={"cells": {k: t for k, v in r.cells.items() if (t := clean(k, v, table.id))}}
            )
            for r in table.rows
        ]
        if not table.fixed_rows:
            rows = [r for r in rows if r.cells]
        return [r.cells for r in rows], [table.model_copy(update={"rows": rows})], notices
    kept: list[EditBlock] = []
    for b in blocks:
        if isinstance(b, EditParagraph) and (text := clean("", edit_map.plain(b.runs), b.id)):
            kept.append(b.model_copy(update={"runs": edit_map.runs_of(text)}))
    texts = [edit_map.plain(b.runs) for b in kept if isinstance(b, EditParagraph)]
    return (texts if slot.section.kind == "paragraphs" else " ".join(texts)), kept, notices


# ── 달라지는 글 ────────────────────────────────────────────
_NEAR = 12  # 달라지는 자리 앞뒤로 보일 글자 수
MAX_TOLD = 3


def altered(cells: Sequence[tuple[EditCell, EditCell]]) -> str:
    """저장하면 글이 달라지는 칸과 **무엇이 달라지는지** — (쓴 칸, 저장될 칸) 들."""
    told = [f"{a.title}: {_difference(a, b)}" for a, b in cells[:MAX_TOLD]]
    if len(cells) > MAX_TOLD:
        told.append(f"그 밖에 {len(cells) - MAX_TOLD}칸")
    return " / ".join(told)


def _difference(wanted: EditCell, made: EditCell) -> str:
    was, now = (edit_map.text_of(c.blocks).splitlines() for c in (wanted, made))
    if len(now) < len(was) and (gone := [line for line in was if line not in now]):
        return f"“{_near(gone[0], 0, 0)}”이(가) 빠집니다."
    for a, b in zip(was, now, strict=False):
        if a == b:
            continue
        start = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), None)
        start = min(len(a), len(b)) if start is None else start
        if edit_map.letters(a) == edit_map.letters(b):
            return f"“{_near(a, start, start)}” 부근의 띄어쓰기가 바뀝니다."
        tail = 0
        while tail < min(len(a), len(b)) - start and a[-1 - tail] == b[-1 - tail]:
            tail += 1
        return (
            f"“{_near(a, start, len(a) - tail)}”이(가) “{_near(b, start, len(b) - tail)}”(으)로 "
            "바뀝니다."
        )
    return "줄이나 꾸밈이 바뀝니다."


def _near(text: str, start: int, end: int) -> str:
    """달라지는 자리와 그 앞뒤 — 잘린 쪽에 말줄임표."""
    left, right = max(0, start - _NEAR), min(len(text), min(end, start + 2 * _NEAR) + _NEAR)
    return "…" * (left > 0) + text[left:right].strip() + "…" * (right < len(text))


# ── 딸린 값이 있는 꼴 ──────────────────────────────────────
def sourced(marks: Callable[[Any], list[str]]) -> Codec:
    """`[{text, sources: [번호]}]` — 출처 번호를 문장 근거처럼 잇는다(규칙은 `rules/versions`)."""

    def write(raw: Any, value: Any, origins: Sequence[Origin]) -> Written:
        old = list(raw or [])
        base = Section(
            key="cell",
            sentences=[
                Sentence(text=s["text"], evidence=[str(n) for n in s["sources"]]) for s in old
            ],
        )
        pieces = [
            Piece(text=t, ref=o.ref, split=o.split, bold=())
            for t, o in zip(value, origins, strict=True)
        ]
        made = section_from_pieces(base, pieces).sentences
        notes = [
            Note(n, edit_map.EVIDENCE_DROPPED, edit_map.EVIDENCE_MESSAGE, text)
            for n, text in dropped_evidence(base, pieces)
        ]
        return Written(
            [{"text": s.text, "sources": sorted(int(n) for n in s.evidence)} for s in made], notes
        )

    return Codec(read=lambda raw: [s["text"] for s in raw or []], write=write, marks=marks)


def _write_texts(raw: Any, value: Any, origins: Sequence[Origin]) -> Written:  # noqa: ARG001
    """같은 글은 저장된 항목 그대로(출처를 잇는 것은 그 문서의 저장 규칙)."""
    left = list(raw or [])
    out: list[Any] = []
    for text in value:
        same = next((b for b in left if b["text"] == text), None)
        if same is not None:
            left.remove(same)
        out.append(same if same is not None else {"text": text})
    return Written(out)


# `[{text, …}]` — 글만 고친다
TEXTS = Codec(read=lambda raw: [b["text"] for b in raw or []], write=_write_texts)


def owned_rows(name: str, owners: Sequence[str]) -> Codec:
    """행이 정해진 표 — 저장된 꼴은 `[{name: 주인, 열…}]`, 행 순서는 `owners`."""

    def read(raw: Any) -> list[dict[str, Any]]:
        by_owner = {row[name]: row for row in reversed(raw or [])}
        return [{k: v for k, v in by_owner.get(o, {}).items() if k != name} for o in owners]

    def write(raw: Any, value: Any, origins: Sequence[Origin]) -> Written:  # noqa: ARG001
        return Written(
            [{name: owner, **row} for owner, row in zip(owners, value, strict=False) if row]
        )

    return Codec(read=read, write=write)


__all__ = [
    "PLAIN",
    "TEXTS",
    "Codec",
    "Layout",
    "Note",
    "Origin",
    "Slot",
    "SlotMissing",
    "SlotsEdit",
    "Written",
    "altered",
    "apply",
    "cells",
    "filled",
    "get",
    "owned_rows",
    "put",
    "sourced",
]
