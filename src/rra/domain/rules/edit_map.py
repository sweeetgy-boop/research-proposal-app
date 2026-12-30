"""저장된 글 ↔ 중립 문서 (ADR 0132) — 순수 함수.

- 제안서: 초안 문장(`Section.sentences`) ↔ 문단. 문장 하나 = 문단 하나(자르지 않는다). 근거·출처의
  이어받기는 `rules/versions.section_from_pieces` 한 곳, 굵게는 `rules/emphasis.shown_all` 한 곳 —
  여기서 새로 정하지 않는다.
- 작업 문서: 서식 항목 값(text·paragraphs·table·choice) ↔ 블록. 값의 모양은 `rules/forms`.
- **손대지 않은 칸은 결과에 없다** — 저장하는 쪽은 받은 칸만 바꾼다.
- 문단 번호는 `s<버전>:<칸>:<순서>`. 새 버전이 생기면 옛 번호는 저절로 낡은 것이 된다.
- 허용하지 않은 꾸밈은 깎고 `EditNotice` 로 알린다. 글을 자르지는 않는다(너무 길면 거절).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import groupby
from typing import Any

from rra.domain.models.draft import Section
from rra.domain.models.edit_doc import (
    EditBlock,
    EditCell,
    EditChoice,
    EditColumn,
    EditFigure,
    EditHeading,
    EditList,
    EditNotice,
    EditOption,
    EditParagraph,
    EditRow,
    EditRun,
    EditTable,
)
from rra.domain.models.form import FormSection
from rra.domain.rules import emphasis
from rra.domain.rules import forms as form_rules
from rra.domain.rules.llm_output import clean_sentence
from rra.domain.rules.versions import Piece, dropped_evidence, section_from_pieces

_ID = re.compile(r"s(\d{1,6}):([a-z][a-z0-9_.\-]*):(\d{1,4})")
BLOCK_CHANGED = "block_changed"
BLOCK_MESSAGES = {
    "heading": "이 칸에는 제목을 둘 수 없어 문단으로 바꿨습니다.",
    "list": "이 칸에는 목록을 둘 수 없어 문단으로 바꿨습니다.",
    "table": "이 칸에는 표를 둘 수 없어 문단으로 바꿨습니다.",
}
# 줄바꿈으로 치는 글자 — 저장 규칙(`str.splitlines`)과 같아야 문단 수가 어긋나지 않는다
_BREAKS = re.compile("\r\n|[\r\x0b\x0c\x1c-\x1e\x85\u2028\u2029]")
TEXT_CLEANED = "text_cleaned"
CLEANED_MESSAGE = "글 안의 강조 기호(**)나 자료 출처 표시를 지우고 저장했습니다."
EVIDENCE_DROPPED = "evidence_dropped"
EVIDENCE_MESSAGE = (
    "짧은 문장을 다른 문단에 합치면서 그 문장의 근거 연결이 빠졌습니다. "
    "근거가 필요하면 확인해 주십시오."
)
CHECK_DROPPED = "check_dropped"
EVIDENCE_MIXED = "evidence_mixed"
# 그 일이 생긴 저장에만 알리는 것 — 칸을 고치는 동안 자동 저장할 때마다 되풀이하지 않는다
TOLD_ONCE = frozenset({EVIDENCE_DROPPED, CHECK_DROPPED, EVIDENCE_MIXED})
_BLANK_LINES = re.compile(r"\n{2,}")
# 정리하면(강조 기호·출처 표시) 줄어드는 글이 있어, 정리하기 전에는 상한의 두 배까지 받는다
_ROUGH = 2
_SETTLE_ROUNDS = 3


class CellRejected(ValueError):
    """칸의 꼴이 맞지 않는다 — 메시지는 화면에 그대로 보인다."""


class CellNotEditable(ValueError):
    """고칠 수 없는 칸을 바꿔 보냈다 — 메시지는 화면에 그대로 보인다."""


# ── 문단 번호 ─────────────────────────────────────────────
def block_id(version: int, key: str, index: int) -> str:
    return f"s{version}:{key}:{index}"


def parse_id(value: str | None, version: int, key: str) -> int | None:
    """이 버전·이 칸의 문단 번호면 그 순서. 낡은 번호·다른 칸·화면이 만든 번호는 None."""
    m = _ID.fullmatch(value or "")
    if m is None or int(m[1]) != version or m[2] != key:
        return None
    return int(m[3])


def renumber(cells: Mapping[str, Sequence[EditBlock]], ids: Mapping[str, str]) -> dict[str, list]:
    """칸들의 블록 번호(와 나눔이 가리키는 번호)를 표대로 바꾼다."""
    out: dict[str, list] = {}
    for key, blocks in cells.items():
        out[key] = []
        for b in blocks:
            update: dict[str, Any] = {"id": ids.get(b.id, b.id)}
            if isinstance(b, EditParagraph) and b.split_from:
                update["split_from"] = ids.get(b.split_from, b.split_from)
            out[key].append(b.model_copy(update=update))
    return out


def id_map(old: Iterable[EditCell], new: Iterable[EditCell]) -> dict[str, str]:
    """같은 글의 두 문서(저장 전 화면의 것 → 저장 뒤 다시 읽은 것) 사이의 번호 표. 문단 수가 같은
    칸만 자리로 잇는다."""
    after = {c.key: _own_blocks(c.blocks) for c in new}
    out: dict[str, str] = {}
    for cell in old:
        a, b = _own_blocks(cell.blocks), after.get(cell.key) or []
        if len(a) != len(b):
            continue
        out.update({x.id: y.id for x, y in zip(a, b, strict=True) if x.id != y.id})
    return out


def _own_blocks(blocks: Iterable[EditBlock]) -> list[EditBlock]:
    """글 블록만 — 그림과 앱이 덧붙인 글은 뺀다."""
    return [
        b
        for b in blocks
        if not isinstance(b, EditFigure) and not (isinstance(b, EditParagraph) and b.locked)
    ]


def own_only(cell: EditCell, blocks: Iterable[EditBlock]) -> list[EditBlock]:
    """화면이 보낸 블록에서 앱이 덧붙인 글을 뺀 것. 잠긴 글인지는 **서버가 준 번호로만** 본다 —
    다른 문단에 `locked` 가 붙어 오면 보통 글이다(말없이 버리지 않는다)."""
    app = {b.id for b in cell.blocks if isinstance(b, EditParagraph) and b.locked}
    return [
        b.model_copy(update={"locked": False}) if isinstance(b, EditParagraph) and b.locked else b
        for b in blocks
        if b.id not in app
    ]


# ── 글 조각 ───────────────────────────────────────────────
def letters(text: str) -> str:
    """띄어쓰기를 뺀 글 — 정리로 글자가 없어졌는지 볼 때."""
    return "".join(text.split())


def runs_of(text: str, phrases: Iterable[str] = ()) -> list[EditRun]:
    return [EditRun(text=t, bold=b) for t, b in emphasis.segments(text, phrases) if t]


def plain(runs: Iterable[EditRun]) -> str:
    return "".join(r.text for r in runs)


def merged_runs(runs: Iterable[EditRun]) -> list[tuple[str, bool]]:
    """이웃한 같은 꾸밈의 조각을 합친 것 — 편집기가 조각을 어떻게 나눠 보내도 같은 값."""
    groups = groupby((r for r in runs if r.text), key=lambda r: r.bold)
    return [("".join(r.text for r in same), bold) for bold, same in groups]


def fingerprint(blocks: Iterable[EditBlock]) -> list[Any]:
    """번호를 뺀 내용 — 두 칸의 글이 같은지 견줄 때."""
    out: list[Any] = []
    for b in _own_blocks(blocks):
        if isinstance(b, EditTable):
            rows = [(r.key if b.fixed_rows else "", _row_values(r)) for r in b.rows]
            out.append(("table", [r for r in rows if r[1]]))
        elif isinstance(b, EditChoice):
            out.append(("choice", sorted(b.selected)))
        elif isinstance(b, EditList):
            out.append(("list", b.ordered, [merged_runs(i) for i in b.items]))
        elif isinstance(b, EditHeading):
            out.append(("heading", b.level, merged_runs(b.runs)))
        elif plain(b.runs).strip():  # 비어 있는 문단은 글이 아니다
            out.append(("paragraph", merged_runs(b.runs)))
    return out


def text_of(blocks: Iterable[EditBlock]) -> str:
    """칸의 글만 (문단·표 줄마다 한 줄) — 남은 글을 보여 주거나 견줄 때."""
    lines: list[str] = []
    for b in _own_blocks(blocks):
        if isinstance(b, EditTable):
            lines += [
                " · ".join(v for v in _row_values(r).values()) for r in b.rows if any(r.cells)
            ]
        elif isinstance(b, EditChoice):
            names = {o.key: o.label for o in b.options}
            lines += [names.get(k, k) for k in b.selected]
        elif isinstance(b, EditList):
            lines += [plain(i) for i in b.items]
        else:
            lines.append(plain(b.runs))
    return "\n".join(ln for ln in lines if ln.strip())


def _row_values(row: EditRow) -> dict[str, str]:
    return {k: v.strip() for k, v in row.cells.items() if v and v.strip()}


# ── 꾸밈 깎기 ─────────────────────────────────────────────
@dataclass
class Flat:
    """칸 하나를 문단 목록으로 편 것."""

    paragraphs: list[EditParagraph] = field(default_factory=list)
    notices: list[EditNotice] = field(default_factory=list)


def _notice(code: str, key: str, block: str, text: str = "", message: str = "") -> EditNotice:
    return EditNotice(
        code=code,
        cell=key,
        block=block,
        text=text[:200],
        message=message or emphasis.DROP_MESSAGES.get(code, ""),
    )


def flatten(cell: EditCell, blocks: Iterable[EditBlock]) -> Flat:
    """글 칸(line·lines)의 블록(`own_only` 를 지난 것) → 문단들. 그림은 버리고(보기만), 허용하지
    않은 제목·목록·표는 문단으로 바꿔 알린다. 문단 안 줄바꿈은 문단 나눔이다.

    정리·변환은 글이 길수록 오래 걸리므로 **여기서 먼저** 줄 수·글자 수를 본다(`_Rough`)."""
    out = Flat()
    taken: set[str] = set()
    steps: dict[str, int] = {}  # 번호 앞부분마다 다음에 줄 순번
    rough = _Rough(cell)

    def add(block: str, runs: Iterable[EditRun], origin: str | None = None) -> None:
        for n, piece in enumerate(_split_lines(runs)):
            text = plain(piece)
            if text.strip():
                rough.add(text)
            elif n:
                continue  # 빈 줄 — 저장되지 않는다
            new = block
            source = origin
            if n or block in taken:
                source = origin or block
                head = f"n:{block[:60]}"
                step = steps.get(head, 1)
                while (new := f"{head}:{step}") in taken:
                    step += 1
                steps[head] = step + 1
            taken.add(new)
            out.paragraphs.append(EditParagraph(id=new, runs=piece, split_from=source))

    for b in blocks:
        if isinstance(b, EditFigure):
            continue
        if isinstance(b, EditParagraph):
            add(b.id, b.runs, b.split_from)
            continue
        if isinstance(b, EditChoice):
            raise CellRejected(f"{cell.title}: 선택 칸이 아닙니다.")
        out.notices.append(_notice(BLOCK_CHANGED, cell.key, b.id, message=BLOCK_MESSAGES[b.kind]))
        if isinstance(b, EditHeading):
            add(b.id, b.runs)
        elif isinstance(b, EditList):
            for i, item in enumerate(b.items):
                add(f"n:{b.id[:60]}:i{i}", item)
        else:
            for i, row in enumerate(b.rows):
                add(f"n:{b.id[:60]}:r{i}", [EditRun(text=" ".join(_row_values(row).values()))])
    return out


def _split_lines(runs: Iterable[EditRun]) -> Iterator[list[EditRun]]:
    line: list[EditRun] = []
    for r in runs:
        text = _BREAKS.sub("\n", r.text).replace("\t", " ")
        for i, part in enumerate(_BLANK_LINES.sub("\n", text).split("\n")):
            if i:
                yield line
                line = []
            if part:
                line.append(EditRun(text=part, bold=r.bold))
    yield line


class _Rough:
    """정리하기 전에 보는 크기. 정확한 상한은 정리한 글로 다시 본다(`_check_size`)."""

    def __init__(self, cell: EditCell):
        self.cell = cell
        self.now = [
            plain(b.runs) for b in cell.blocks if isinstance(b, EditParagraph) and not b.locked
        ]
        self.lines = self.chars = 0

    def add(self, text: str) -> None:
        cell, allow = self.cell, self.cell.allow
        self.lines += 1
        size = len(" ".join(text.split()))
        if cell.shape == "line":  # 줄을 띄어쓰기로 이어 문단 하나가 된다
            self.chars += size + bool(self.chars)
            size, where = self.chars, 1
        else:
            where = self.lines
            if self.lines > _ROUGH * max(allow.max_blocks, len(self.now)):
                raise _too_many(cell)
        if size > _ROUGH * allow.max_chars and text not in self.now:
            raise _too_long(cell, where, size)


def _too_many(cell: EditCell) -> CellRejected:
    return CellRejected(f"{cell.title}: 문단은 {cell.allow.max_blocks}개까지입니다.")


def _too_long(cell: EditCell, number: int, size: int) -> CellRejected:
    return CellRejected(
        f"{cell.title}: {number}번째 문단이 너무 깁니다 ({size}자 > {cell.allow.max_chars}자)."
    )


def _check_size(cell: EditCell, texts: Sequence[str]) -> None:
    """상한은 고친 글에만 — 전부터 넘던 문단이 있어도 그 칸의 다른 문단은 고칠 수 있다."""
    now = [plain(b.runs) for b in cell.blocks if isinstance(b, EditParagraph) and not b.locked]
    if len(texts) > max(cell.allow.max_blocks, len(now)):
        raise _too_many(cell)
    for i, text in enumerate(texts):
        if len(text) > cell.allow.max_chars and text not in now:
            raise _too_long(cell, i + 1, len(text))


def _bold_phrases(
    key: str, block: str, runs: Sequence[EditRun], text: str
) -> tuple[list[str], list[EditNotice]]:
    """굵게 표시한 조각 → 구절 목록(글 안의 자리 순서). 저장은 구절 글자로 하므로 같은 말의 첫
    자리가 아니면 다른 자리가 굵어진다 — 그런 표시는 빼고 알린다."""
    phrases: list[str] = []
    notices: list[EditNotice] = []
    before = ""
    for part, bold in merged_runs(runs):
        phrase = clean_sentence(part)
        if bold and phrase:
            if phrase in before or phrase not in text:
                notices.append(_notice("bold_not_first", key, block, phrase))
            elif phrase not in phrases:
                phrases.append(phrase)
        before += part
    return phrases, notices


# ── 제안서 문장 ↔ 문단 ─────────────────────────────────────
def section_blocks(
    section: Section | None, version: int, shown: Sequence[Sequence[str]], *, line: bool = False
) -> list[EditBlock]:
    """저장된 문장 → 문단. 굵게는 실제로 나가는 것(`emphasis.shown_all`)만. 한 줄 칸(line)은 문장이
    여럿이어도 문단 하나다(한글 파일처럼 띄어쓰기로 잇는다)."""
    if section is None:
        return []
    if line:
        text = " ".join(t for s in section.sentences if (t := clean_sentence(s.text)))
        return [EditParagraph(id=block_id(version, section.key, 0), runs=runs_of(text))][
            : bool(text)
        ]
    return [
        EditParagraph(
            id=block_id(version, section.key, i),
            runs=runs_of(clean_sentence(s.text), shown[i] if i < len(shown) else ()),
        )
        for i, s in enumerate(section.sentences)
        if clean_sentence(s.text)
    ]


def blocks_from_texts(cell: EditCell, texts: Iterable[str]) -> list[EditBlock]:
    """기존 화면의 임시 저장(글 목록) → 문단. 지금 문단과 글이 같으면 그 번호를 이어 쓴다."""
    rest = [(b.id, plain(b.runs), b.runs) for b in cell.blocks if isinstance(b, EditParagraph)]
    out: list[EditBlock] = []
    for i, raw in enumerate(texts):
        text = clean_sentence(str(raw))
        if not text:
            continue
        same = next((r for r in rest if r[1] == text), None)
        if same is not None:
            rest.remove(same)
            out.append(EditParagraph(id=same[0], runs=same[2]))
        else:
            out.append(EditParagraph(id=f"n:w{i}", runs=runs_of(text)))
    return out


@dataclass(frozen=True)
class SectionsEdit:
    """제안서 편집을 적용한 결과. `cells` 는 실제로 바뀐 칸의 다듬은 문단(다음에 그대로 다시 넣어도
    같은 결과가 나온다)."""

    sections: list[Section]
    cells: dict[str, list[EditBlock]]
    notices: list[EditNotice]


def apply_to_sections(
    sections: Sequence[Section],
    version: int,
    cells: Mapping[str, EditCell],
    patches: Mapping[str, Sequence[EditBlock]],
) -> SectionsEdit:
    """바뀐 칸만 문장으로 되돌린다. cells = 지금 버전의 칸(판정·허용 꾸밈·지금 문단)."""
    by_key = {s.key: s for s in sections}
    shown_before = emphasis.shown_all(list(sections))
    notices: list[EditNotice] = []
    paragraphs: dict[str, list[EditParagraph]] = {}
    changed: dict[str, Section] = {}
    wanted: dict[tuple[str, int], list[str]] = {}  # 이번에 정한 굵게 (칸, 문장 순서)
    for key, blocks in patches.items():
        cell = cells[key]
        blocks = own_only(cell, blocks)
        if fingerprint(blocks) == fingerprint(cell.blocks):
            continue  # 손대지 않은 칸
        base = by_key.get(key) or Section(key=key, sentences=[])
        flat = flatten(cell, blocks)
        own = flat.paragraphs
        if cell.shape == "line" and len(own) > 1:  # 한 줄 칸 — 띄어쓰기로 잇는다
            runs = [r for i, p in enumerate(own) for r in ([EditRun(text=" ")] * bool(i) + p.runs)]
            own = [own[0].model_copy(update={"runs": runs})]
        stored = {b.id: merged_runs(b.runs) for b in _own_blocks(cell.blocks)}
        pieces: list[Piece] = []
        kept: list[EditParagraph] = []
        found: list[EditNotice] = []
        for p in own:
            raw = plain(p.runs)
            text = clean_sentence(raw)
            if letters(text) != letters(raw):
                found.append(_notice(TEXT_CLEANED, key, p.id, text, CLEANED_MESSAGE))
            if not text:
                continue
            ref = parse_id(p.id, version, key)
            split = ref is None and p.split_from is not None
            if split:
                ref = parse_id(p.split_from, version, key)
            bold: tuple[str, ...] | None = None
            if split or stored.get(p.id) != merged_runs(p.runs):
                if cell.allow.bold:
                    phrases, extra = _bold_phrases(key, p.id, p.runs, text)
                else:
                    phrases = []
                    extra = [
                        _notice("bold_not_allowed", key, p.id, t)
                        for t, b in merged_runs(p.runs)
                        if b and t.strip()
                    ]
                bold = tuple(phrases)
                found += extra
            pieces.append(Piece(text=text, ref=ref, split=split, bold=bold))
            kept.append(p)
        _check_size(cell, [p.text for p in pieces])
        notices += flat.notices + found  # 저장할 것이 없어도 빠진 꾸밈은 알린다
        section = section_from_pieces(base, pieces)
        if section is base:
            continue
        notices += [
            _notice(EVIDENCE_DROPPED, key, kept[n].id, clean_sentence(text), EVIDENCE_MESSAGE)
            for n, text in dropped_evidence(base, pieces)
        ]
        changed[key] = section
        paragraphs[key] = kept
        for i, piece in enumerate(pieces):
            if piece.bold is not None:
                wanted[(key, i)] = list(piece.bold)
    result = [changed.get(s.key, s) for s in sections]
    known = {s.key for s in sections}
    result += [changed[k] for k in cells if k in changed and k not in known]
    result = _settle_bold(result, wanted)
    shown = emphasis.shown_all(result)
    before = {
        id(s): shown_before[sec.key][i] for sec in sections for i, s in enumerate(sec.sentences)
    }
    notices += _dropped_bold(result, shown, wanted, before, paragraphs, version)
    out: dict[str, list[EditBlock]] = {}
    for n, sec in enumerate(result):
        if sec.key not in changed:
            continue
        if sec == by_key.get(sec.key):  # 굵게가 모두 빠져 저장된 것과 같아졌다
            result[n] = by_key[sec.key]
            continue
        out[sec.key] = [
            p.model_copy(update={"runs": runs_of(clean_sentence(s.text), b)})
            for p, s, b in zip(paragraphs[sec.key], sec.sentences, shown[sec.key], strict=True)
        ]
    return SectionsEdit(sections=result, cells=out, notices=notices)


def _settle_bold(sections: list[Section], wanted: Mapping[tuple[str, int], Any]) -> list[Section]:
    """이번에 고친 문장의 `bold` 를 실제로 나가는 구절로 맞춘다. 손대지 않은 문장의 저장값은
    건드리지 않는다(나가는 쪽이 규칙을 한 번 더 건다)."""
    for _ in range(_SETTLE_ROUNDS):
        shown = emphasis.shown_all(sections)
        off = {
            (key, i)
            for key, i in wanted
            for sec in sections
            if sec.key == key and list(sec.sentences[i].bold) != shown[key][i]
        }
        if not off:
            break
        sections = [
            sec.model_copy(
                update={
                    "sentences": [
                        s.model_copy(update={"bold": shown[sec.key][i]})
                        if (sec.key, i) in off
                        else s
                        for i, s in enumerate(sec.sentences)
                    ]
                }
            )
            if any(key == sec.key for key, _ in off)
            else sec
            for sec in sections
        ]
    return sections


def _dropped_bold(
    sections: Sequence[Section],
    shown: Mapping[str, list[list[str]]],
    wanted: Mapping[tuple[str, int], list[str]],
    shown_before: Mapping[int, list[str]],
    paragraphs: Mapping[str, list[EditParagraph]],
    version: int,
) -> list[EditNotice]:
    """굵게였거나 굵게 하려 했는데 나가지 않는 구절과 까닭 — 고친 문단과, 그 때문에 굵게가 풀린
    다른 문단 모두."""
    out: list[EditNotice] = []
    everywhere = [(k, i, p) for k, per in shown.items() for i, ps in enumerate(per) for p in ps]
    for sec in sections:
        for i, sentence in enumerate(sec.sentences):
            asked = wanted.get((sec.key, i))
            if asked is None:  # 손대지 않은 문장 — 전에 실제로 굵게 나가던 구절
                asked = shown_before.get(id(sentence), [])
            gone = [p for p in asked if p not in shown[sec.key][i]]
            if not gone:
                continue
            block = (
                paragraphs[sec.key][i].id
                if sec.key in paragraphs
                else block_id(version, sec.key, i)
            )
            elsewhere = [p for k, n, p in everywhere if (k, n) != (sec.key, i)]
            out += [
                _notice(
                    emphasis.drop_reason(sec.key, sentence, p, asked, elsewhere), sec.key, block, p
                )
                for p in gone
            ]
    return out


# ── 서식 값 ↔ 블록 ────────────────────────────────────────
def value_blocks(section: FormSection, value: Any, version: int, key: str = "") -> list[EditBlock]:
    """서식 항목 값(`forms.normalize_value` 의 모양) → 블록. 빈 글 칸은 블록이 없고, 표·선택 칸은
    비어 있어도 칸의 틀(열·행·선택지)을 준다. key 는 칸의 이름이 항목의 것과 다를 때만."""
    key = key or section.key
    first = block_id(version, key, 0)
    if section.kind == "text":
        text = str(value or "")
        return [EditParagraph(id=first, runs=runs_of(text))] if text else []
    if section.kind == "paragraphs":
        return [
            EditParagraph(id=block_id(version, key, i), runs=runs_of(str(line)))
            for i, line in enumerate(value or [])
        ]
    if section.kind == "choice":
        return [
            EditChoice(
                id=first,
                options=[EditOption(key=o.key, label=o.label) for o in section.options],
                multiple=section.multiple,
                selected=list(value or []),
            )
        ]
    if section.kind != "table":
        return []
    rows = [dict(r or {}) for r in value or []]
    if section.rows:
        rows += [{}] * (len(section.rows) - len(rows))
        made = [
            EditRow(key=r.key, title=r.title, cells=rows[i]) for i, r in enumerate(section.rows)
        ]
    else:
        made = [EditRow(key=f"r{i}", cells=r) for i, r in enumerate(rows)]
    return [
        EditTable(
            id=first,
            columns=[EditColumn(key=c.key, title=c.title) for c in section.columns],
            rows=made,
            fixed_rows=bool(section.rows),
            max_rows=len(section.rows) if section.rows else form_rules.MAX_TABLE_ROWS,
        )
    ]


@dataclass(frozen=True)
class ValuesEdit:
    values: dict[str, Any]  # 바뀐 칸의 새 값만
    cells: dict[str, list[EditBlock]]
    notices: list[EditNotice]


def apply_to_values(
    sections: Mapping[str, FormSection],
    version: int,
    cells: Mapping[str, EditCell],
    patches: Mapping[str, Sequence[EditBlock]],
) -> ValuesEdit:
    """바뀐 칸만 서식 값으로 되돌린다. 값의 모양·행 수·선택지 검사는 `forms.normalize_value`."""
    values: dict[str, Any] = {}
    out: dict[str, list[EditBlock]] = {}
    notices: list[EditNotice] = []
    for key, blocks in patches.items():
        cell, section = cells[key], sections[key]
        blocks = own_only(cell, blocks)
        if fingerprint(blocks) == fingerprint(cell.blocks):
            continue
        if section.kind == "table":
            raw, made, extra = _table_value(cell, section, blocks)
        elif section.kind == "choice":
            raw, made, extra = _choice_value(cell, blocks)
        else:
            raw, made, extra = _text_value(cell, section, blocks)
        try:
            value = form_rules.normalize_value(section, raw)
            now = form_rules.normalize_value(section, _value_now(cell, section))
        except form_rules.FormValueError:
            raise CellRejected(f"{cell.title}: 칸의 내용을 확인해 주십시오.") from None
        notices += extra
        if value == now:
            continue
        values[key] = value
        out[key] = made
    return ValuesEdit(values=values, cells=out, notices=notices)


def _value_now(cell: EditCell, section: FormSection) -> Any:
    """칸이 보여 주는 지금 값 — 저장된 값과 견주려고 블록에서 되읽는다."""
    own = _own_blocks(cell.blocks)
    if section.kind == "table":
        return [r.cells for b in own if isinstance(b, EditTable) for r in b.rows]
    if section.kind == "choice":
        return [k for b in own if isinstance(b, EditChoice) for k in b.selected]
    return [plain(b.runs) for b in own if isinstance(b, EditParagraph)]


def _text_value(
    cell: EditCell, section: FormSection, blocks: Sequence[EditBlock]
) -> tuple[Any, list[EditBlock], list[EditNotice]]:
    flat = flatten(cell, blocks)
    kept: list[EditParagraph] = []
    for p in flat.paragraphs:
        text = plain(p.runs).strip()
        if not text:
            continue
        flat.notices += [
            _notice("bold_not_allowed", cell.key, p.id, t)
            for t, b in merged_runs(p.runs)
            if b and t.strip()
        ]
        kept.append(p.model_copy(update={"runs": runs_of(text)}))
    if section.kind == "text" and len(kept) > 1:
        joined = " ".join(plain(p.runs) for p in kept)
        kept = [kept[0].model_copy(update={"runs": runs_of(joined)})]
    texts = [plain(p.runs) for p in kept]
    _check_size(cell, texts)
    return texts, list(kept), flat.notices


def _table_value(
    cell: EditCell, section: FormSection, blocks: Sequence[EditBlock]
) -> tuple[Any, list[EditBlock], list[EditNotice]]:
    own = _own_blocks(blocks)
    if len(own) > 1 or any(not isinstance(b, EditTable) for b in own):
        raise CellRejected(f"{cell.title}: 표 칸에는 표 하나만 둘 수 있습니다.")
    table = next((b for b in own if isinstance(b, EditTable)), None)
    known = {c.key for c in section.columns}
    rows = table.rows if table is not None else []
    now = next(b for b in cell.blocks if isinstance(b, EditTable))
    old = {v for r in now.rows for v in _row_values(r).values()}  # 전부터 긴 칸은 그대로 둘 수 있다
    for n, row in enumerate(rows):
        if any(k not in known for k in row.cells):
            raise CellRejected(f"{cell.title}: 표의 열이 서식과 다릅니다.")
        for text in row.cells.values():
            if len(text) > cell.allow.max_chars and text.strip() not in old:
                raise CellRejected(
                    f"{cell.title}: {n + 1}번째 줄의 칸 하나가 너무 깁니다 "
                    f"({len(text)}자 > {cell.allow.max_chars}자)."
                )
    if section.rows:
        order = [r.key for r in section.rows]
        by_key = {r.key: _row_values(r) for r in rows}
        if any(k not in order for k in by_key) or len(by_key) != len(rows):
            raise CellRejected(f"{cell.title}: 행이 정해진 표라 줄을 더하거나 바꿀 수 없습니다.")
        value = [by_key.get(k, {}) for k in order]
    else:
        value = [v for r in rows if (v := _row_values(r))]
        if len(value) > max(cell.allow.max_blocks, len(now.rows)):
            raise CellRejected(f"{cell.title}: 줄은 {cell.allow.max_blocks}개까지입니다.")
    made = [
        EditRow(key=r.key, title=r.title, cells=value[i]) for i, r in enumerate(section.rows)
    ] or [EditRow(key=f"r{i}", cells=v) for i, v in enumerate(value)]
    return value, [now.model_copy(update={"rows": made})], []


def _choice_value(
    cell: EditCell, blocks: Sequence[EditBlock]
) -> tuple[Any, list[EditBlock], list[EditNotice]]:
    own = _own_blocks(blocks)
    if len(own) > 1 or any(not isinstance(b, EditChoice) for b in own):
        raise CellRejected(f"{cell.title}: 선택 칸에는 선택만 둘 수 있습니다.")
    selected = [k for b in own if isinstance(b, EditChoice) for k in b.selected]
    now = next(b for b in cell.blocks if isinstance(b, EditChoice))
    if not now.multiple and len(set(selected)) > 1:
        raise CellRejected(f"{cell.title}: 하나만 고를 수 있습니다.")
    known = [o.key for o in now.options]
    if any(k not in known for k in selected):
        raise CellRejected(f"{cell.title}: 서식에 없는 선택지입니다.")
    picked = sorted(set(selected), key=known.index)
    return picked, [now.model_copy(update={"selected": picked})], []


# ── 고칠 수 있는 칸인가 ────────────────────────────────────
def check_patches(
    cells: Mapping[str, EditCell], patches: Mapping[str, Sequence[EditBlock]]
) -> dict[str, list[EditBlock]]:
    """화면이 보낸 칸 가운데 고칠 수 있는 것만. 고칠 수 없는 칸은 글이 지금과 같으면 조용히 빼고,
    다르면 `CellNotEditable`(칸 이름과 까닭). 모르는 칸은 `CellRejected`."""
    out: dict[str, list[EditBlock]] = {}
    for key, blocks in patches.items():
        cell = cells.get(key)
        if cell is None:
            raise CellRejected("이 문서에 없는 칸입니다. 새로 불러온 뒤 다시 저장해 주십시오.")
        blocks = own_only(cell, blocks)
        if cell.editable:
            out[key] = blocks
        elif fingerprint(blocks) != fingerprint(cell.blocks):
            raise CellNotEditable(f"{cell.title}: {cell.reason}")
    return out


def same_text(a: Iterable[EditCell], b: Iterable[EditCell]) -> bool:
    """고칠 수 있는 칸의 글이 모두 같은가 (그림·계산 칸·앱 칸의 차이는 보지 않는다)."""
    return not changed_cells(a, b)


def changed_cells(a: Iterable[EditCell], b: Iterable[EditCell]) -> list[str]:
    """글이 달라진 고칠 수 있는 칸의 key (b 의 순서)."""
    before = {c.key: fingerprint(c.blocks) for c in a if c.editable}
    return [c.key for c in b if c.editable and fingerprint(c.blocks) != before.get(c.key, [])]


__all__ = [
    "CellNotEditable",
    "CellRejected",
    "SectionsEdit",
    "ValuesEdit",
    "apply_to_sections",
    "apply_to_values",
    "block_id",
    "changed_cells",
    "check_patches",
    "fingerprint",
    "id_map",
    "own_only",
    "parse_id",
    "renumber",
    "same_text",
    "section_blocks",
    "text_of",
    "value_blocks",
]
