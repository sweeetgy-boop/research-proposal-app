"""올린 보고서 한글 파일 → 세칙 별지 제6호서식 항목 값 (ADR 0110) — 순수 함수.

서식 렌더러(`adapters/rendering/form_fill`)가 값을 넣는 자리를 **같은 등록 정보(anchor)로 거꾸로**
읽는다 — 앱이 내려 준 파일을 한/글에서 고쳐 다시 올리는 길이 이 기능의 핵심이다.

    layout = layout_from(자식 파서가 돌려준 짜임)        # 단락·표·칸 주소
    raw = raw_read(spec, layout)                          # 칸에서 읽은 그대로
    read = finish(spec, raw, baseline)                    # 빈칸·안내 글을 거르고 값 모양으로

두 가지 짜임을 읽는다:
- **양식 원본을 채운 파일**(`form`): 머리글 칸의 오른쪽(`right`)·아래(`below`) 칸, 머리글과 같은
  단락(`same`), 머리글 단락 뒤(`after` — 다음 머리글 앞까지), 표 주소(`row`·`col`), 머리행 아래
  자료 행.
- **앱의 항목 정리본**(`outline` — 양식 원본이 없는 서버가 내려 준 파일): 왼쪽 칸 = 항목 이름,
  오른쪽 칸 = 값.

지키는 것:
- 머리글은 **같음 > 앞머리 > 들어 있음** 순으로 맞춘다 — 값 안에 머리글 낱말이 들어 있어도 칸을
  잘못 잡지 않게(렌더러는 빈 양식만 보므로 '들어 있음'으로 충분하지만 읽는 쪽은 채워진 파일을 본다).
- 양식에 인쇄된 안내 글은 값이 아니다. 안내 글 문장을 저장소에 옮겨 적지 않으려고 **빈 양식을 같은
  규칙으로 읽은 것**(`baseline`)과 견줘 거른다 — 서버에 양식 원본이 있을 때만 된다(없으면 정리본만
  내려 주므로 안내 글이 든 파일이 생기지 않는다).
- 모르는 값은 빈칸. 선택 표시를 알아볼 수 없으면 그 칸만 비우고 `unclear`, 칸을 못 찾으면
  `not_found`, 칸 하나가 5,000자를 넘으면 자르지 않고 비우고 `too_long`. 비워 두는 칸(blank)은 읽지
  않는다.
- 중간·완료는 사용자가 고른다. 파일의 서식 이름 줄이 "완료 보고서"·"중간 보고서" 한쪽으로만 고쳐져
  있을 때만 `file_phase` 로 알린다(값은 바꾸지 않는다).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.domain.models.form import FormAnchor, FormSection, FormSpec
from rra.domain.models.report_upload import (
    Cell,
    Layout,
    Para,
    RawRead,
    ReportRead,
    Table,
)
from rra.domain.rules import forms as form_rules
from rra.domain.rules import proposal_values as pv
from rra.domain.rules import report_phase as phase_rules

REPORT_FORM = "bylaw_annex06"
ORIGINAL_FILE = "original.hwpx"
META_KEY = "report_upload"  # 작업 문서 meta 의 칸 — 올린 파일을 읽은 결과(항목 key 만, 글 없음)

MAX_DEPTH = 8  # 표 안의 표
MAX_NODES = 80_000  # 단락 + 칸
OUTLINE_MARK = "항목정리본"  # 앱이 만든 정리본 첫 줄의 표식 (공백 없이)
OUTLINE_SHARE = 0.6  # 글·선택 항목 가운데 이만큼이 '이름 | 값' 칸이면 정리본으로 본다
RECOGNIZED_SHARE = 0.6  # 필수 항목 가운데 이만큼의 칸을 찾아야 이 서식으로 본다

NOT_FOUND_REASON = "칸을 찾지 못했습니다"
TOO_LONG_REASON = "5,000자를 넘어 비웠습니다. 줄여서 붙여 넣어 주십시오"
UNCLEAR_LABELS = pv.UNCLEAR_LABELS

_SPACE = re.compile(r"\s+")
_DOTS = str.maketrans({c: "·" for c in "・ㆍ⋅∙•‧"})
_BULLET = re.compile(r"^\s*[\-–—·•○●◦▪▶□■*]+\s*")
# 기호뿐인 글 — 빈칸. 숫자 0·"없음" 은 값이다(금액 0, 장애요인 없음)
_BLANK = re.compile(r"^[\s\-–—·•○●◦□■※*_.,:;()（）\[\]∼~]*$")
_COLON = ":："
_OPEN, _CLOSE = "(（", ")）"
CHECKED_BOX = "■☑☒▣◼◾●✔✓√Vv"
EMPTY_BOX = "□☐◻"
_MARKED = re.compile(r"[○●◎◯✓✔√☑■VvOoXx]")
_HANGUL = re.compile(r"[가-힣]+")


def squeeze(text: str) -> str:
    """공백을 모두 빼고 가운뎃점 변종을 하나로 — 렌더러의 머리글 견주기와 같다."""
    return _SPACE.sub("", text or "").translate(_DOTS)


def is_blank(text: object) -> bool:
    return text is None or bool(_BLANK.match(str(text)))


# ── 짜임 옮기기 ────────────────────────────────────────────
def _printable(text: str) -> str:
    """제어 문자를 뺀 글(줄바꿈·탭은 둔다) — 올린 글이 저장·응답에 그대로 실리지 않게."""
    return "".join(ch for ch in text if ch >= " " or ch in "\n\t")


def layout_from(raw: object) -> Layout:
    """자식 파서의 JSON → Layout. 꼴이 다른 조각은 버린다(예외 없음), 깊이·개수에 상한."""
    if not isinstance(raw, Mapping):
        return Layout()
    left = [MAX_NODES]

    def paras(items: object, depth: int) -> tuple[Para, ...]:
        out: list[Para] = []
        for item in items if isinstance(items, list) else ():
            if not isinstance(item, Mapping) or left[0] <= 0:
                continue
            left[0] -= 1
            text = item.get("t")
            tables = item.get("b")
            out.append(
                Para(
                    text=_printable(text) if isinstance(text, str) else "",
                    tables=tuple(
                        table(t, depth + 1)
                        for t in (tables if isinstance(tables, list) else ())
                        if isinstance(t, Mapping) and depth < MAX_DEPTH
                    ),
                )
            )
        return tuple(out)

    def number(value: object, default: int) -> int:
        return value if isinstance(value, int) and 0 <= value < 10_000 else default

    def table(item: Mapping[str, Any], depth: int) -> Table:
        cells: list[Cell] = []
        found = item.get("c")
        for cell in found if isinstance(found, list) else ():
            if not isinstance(cell, Mapping) or left[0] <= 0:
                continue
            left[0] -= 1
            cells.append(
                Cell(
                    row=number(cell.get("r"), 0),
                    col=number(cell.get("c"), 0),
                    row_span=max(1, number(cell.get("rs"), 1)),
                    col_span=max(1, number(cell.get("cs"), 1)),
                    paras=paras(cell.get("p"), depth),
                )
            )
        return Table(cells=tuple(cells))

    return Layout(paras=paras(raw.get("paras"), 0), truncated=bool(raw.get("truncated")))


# ── 짜임 찾아보기 ──────────────────────────────────────────
@dataclass(frozen=True)
class _Ref:
    """단락 하나의 자리 — 문서 순서(pos), 같은 자리의 단락들(siblings), 든 칸·표."""

    pos: int
    para: Para
    siblings: tuple[Para, ...]
    index: int
    cell: Cell | None
    table: Table | None


def _refs(layout: Layout) -> tuple[list[_Ref], list[Table]]:
    refs: list[_Ref] = []
    tables: list[Table] = []

    def walk(paras: tuple[Para, ...], cell: Cell | None, table: Table | None) -> None:
        for i, para in enumerate(paras):
            refs.append(_Ref(len(refs), para, paras, i, cell, table))
            for inner in para.tables:
                tables.append(inner)
                for c in inner.cells:
                    walk(c.paras, c, inner)

    walk(layout.paras, None, None)
    return refs, tables


def _cell_at(table: Table, row: int, col: int) -> Cell | None:
    for c in table.cells:
        if c.row <= row < c.row + c.row_span and c.col <= col < c.col + c.col_span:
            return c
    return None


def _width(table: Table) -> int:
    return max((c.col + c.col_span for c in table.cells), default=0)


def _para_lines(para: Para) -> list[str]:
    return para.text.split("\n")


def _cell_lines(cell: Cell, depth: int = 0) -> list[str]:
    """칸의 글줄 — 칸 안에 든 표는 행마다 한 줄(칸은 ' | ' 로 잇는다)."""
    out: list[str] = []
    for para in cell.paras:
        out.extend(_para_lines(para))
        for inner in para.tables if depth < MAX_DEPTH else ():
            rows: dict[int, list[Cell]] = {}
            for c in inner.cells:
                rows.setdefault(c.row, []).append(c)
            for row in sorted(rows):
                cells = sorted(rows[row], key=lambda c: c.col)
                parts = [" ".join(" ".join(_cell_lines(c, depth + 1)).split()) for c in cells]
                out.append(" | ".join(p for p in parts if p))
    return out


def _span(text: str, label: str, start: int = 0) -> tuple[int, int] | None:
    """text 에서 label(공백 무시)의 [i, j) — start 번째 글자부터."""
    want = squeeze(label)
    if not want or want not in squeeze(text):  # 없는 줄은 글자마다 보지 않고 넘어간다
        return None
    index = [k for k in range(start, len(text)) if not text[k].isspace()]
    have = "".join(text[k] for k in index).translate(_DOTS)
    pos = have.find(want)
    if pos < 0:
        return None
    return index[pos], index[pos + len(want) - 1] + 1


def _tier_of(have: str, bare: str, want: str) -> int:
    if not have or not want:
        return 0
    if want in (have, bare):
        return 3
    if have.startswith(want) or bare.startswith(want):
        return 2
    return 1 if want in have else 0


def _tier(text: str, want: str) -> int:
    """머리글 맞춤 정도 — 3 같음 · 2 앞머리 · 1 들어 있음 · 0 없음 (글머리표는 떼고도 본다)."""
    return _tier_of(squeeze(text), squeeze(_BULLET.sub("", text)), want)


class _Finder:
    """등록 순서대로 머리글을 찾는다 — 같은 정도면 앞에서 찾은 머리글 뒤의 첫 것, 뒤에 없으면 바로
    앞의 것(값 안에 머리글과 같은 줄이 있어도 서식의 차례에 가까운 쪽을 잡는다)."""

    def __init__(self, refs: list[_Ref]):
        self.refs = refs
        self.cursor = -1
        # 단락마다 견줄 글(공백 뺀 것, 글머리표까지 뗀 것)을 한 번만 만든다
        self.keys = [(squeeze(r.para.text), squeeze(_BULLET.sub("", r.para.text))) for r in refs]

    def find(self, anchor: FormAnchor, *, in_cell: bool) -> _Ref | None:
        want = squeeze(anchor.label)
        best = 0
        hits: list[_Ref] = []
        for ref, (have, bare) in zip(self.refs, self.keys, strict=True):
            if in_cell and (ref.cell is None or ref.table is None):
                continue
            tier = _tier_of(have, bare, want)
            if tier > best:
                best, hits = tier, [ref]
            elif tier and tier == best:
                hits.append(ref)
        if not hits:
            return None
        if anchor.occurrence > 1:
            return hits[anchor.occurrence - 1] if anchor.occurrence <= len(hits) else None
        # 뒤에 없으면 바로 앞의 것 — 등록 순서와 문서 순서가 어긋난 머리글(표를 품은 단락)
        found = next((h for h in hits if h.pos >= self.cursor), hits[-1])
        self.cursor = max(self.cursor, found.pos)
        return found


# ── 선택 표시 ──────────────────────────────────────────────
def _option_state(text: str, label: str) -> str | None:
    """글 한 줄에서 선택지의 표시 — "on"·"off"·"unknown"(글자는 있는데 표시를 모름)·None(없음).
    선택지 글자 바로 뒤의 괄호(안에 ○·✓ 같은 표시)를 먼저 보고, 없으면 옆의 □·■ 를 본다."""
    state: str | None = None
    start = 0
    while (span := _span(text, label, start)) is not None:
        i, j = span
        start = j
        k = j
        while k < len(text) and text[k].isspace():
            k += 1
        if k < len(text) and text[k] in _OPEN:
            close = next((n for n in range(k + 1, min(len(text), k + 26)) if text[n] in _CLOSE), -1)
            if close > 0:
                inner = text[k + 1 : close]
                if _MARKED.search(inner):
                    return "on"
                state = "off" if not inner.strip() else (state or "unknown")
                if state == "off":
                    return state
                continue
        b = i - 1
        while b >= 0 and text[b].isspace():
            b -= 1
        side = text[b] if b >= 0 and text[b] in CHECKED_BOX + EMPTY_BOX else ""
        if not side and k < len(text) and text[k] in CHECKED_BOX + EMPTY_BOX:
            side = text[k]
        if side:
            return "on" if side in CHECKED_BOX else "off"
        state = state or "unknown"
    return state


def _read_choice(section: FormSection, lines: Sequence[str]) -> tuple[list[str], str | None, bool]:
    """선택 칸 글줄 → (표시된 선택지 key, 확인 필요 사유 코드, 선택지 글자를 하나라도 봤나)."""
    states: dict[str, str] = {}
    for option in section.options:
        for line in lines:
            state = _option_state(line, option.label)
            if state in ("on", "off"):
                states[option.key] = state
                break
            if state == "unknown":
                states.setdefault(option.key, state)
    picked = [o.key for o in section.options if states.get(o.key) == "on"]
    if not picked:
        whole = squeeze(" ".join(lines))
        bare = [o.key for o in section.options if whole and whole == squeeze(o.label)]
        picked = bare[:1]
    if len(picked) > 1 and not section.multiple:
        return [], pv.UNCLEAR_MULTIPLE, True
    if picked:
        return picked, None, True
    if any(s == "unknown" for s in states.values()):
        return [], pv.UNCLEAR_NO_MARK, True
    if not states and any(not is_blank(line) for line in lines):
        return [], pv.UNCLEAR_NO_MARK, False
    return [], None, bool(states)


# ── 칸에서 읽은 그대로 ─────────────────────────────────────
def _stops(spec: FormSpec) -> list[str]:
    """단락으로 된 머리글(같은 칸 안에서 앞 항목의 글이 끝나는 곳)."""
    return [
        squeeze(s.anchor.label)
        for s in spec.sections
        if s.anchor is not None and s.anchor.label and s.anchor.fill in ("after", "same")
    ]


def _inline(text: str, anchor: FormAnchor, *, need_colon: bool) -> str:
    """머리글과 같은 단락에서 머리글 뒤의 글 — `need_colon` 이면 '머리글 : 값' 꼴일 때만."""
    span = _span(text, anchor.label)
    if span is None:
        return ""
    rest = text[span[1] :]
    if anchor.until and (until := _span(rest, anchor.until)) is not None:
        rest = rest[: until[0]]
    colon = rest.lstrip()[:1] in tuple(_COLON) or squeeze(anchor.label)[-1:] in tuple(_COLON)
    if need_colon and not colon:
        return ""
    return pv.scrub_guidance(rest.lstrip().lstrip(_COLON).strip())


def _following(ref: _Ref, stops: Sequence[str]) -> list[Para]:
    out: list[Para] = []
    for para in ref.siblings[ref.index + 1 :]:
        if any(_tier(para.text, stop) >= 2 for stop in stops):
            break
        out.append(para)
    return out


def _walk_lines(paras: Iterable[Para], depth: int = 0) -> list[str]:
    """단락과 그 안의 표까지 — 선택 표시를 찾을 글줄."""
    out: list[str] = []
    for para in paras:
        out.extend(_para_lines(para))
        for inner in para.tables if depth < MAX_DEPTH else ():
            for cell in inner.cells:
                out.extend(_walk_lines(cell.paras, depth + 1))
    return out


def _value_cell(
    finder: _Finder, anchor: FormAnchor, tables: list[Table], labels: frozenset[str]
) -> Cell | None:
    """칸을 가리키는 anchor(오른쪽·아래·주소) → 값 칸."""
    if anchor.by_address:
        if anchor.table is not None:
            table = tables[anchor.table] if anchor.table < len(tables) else None
        else:
            ref = finder.find(anchor, in_cell=True)
            table = ref.table if ref is not None else None
        if table is None or anchor.col is None:
            return None
        return _cell_at(table, anchor.row or 0, anchor.col)
    ref = finder.find(anchor, in_cell=True)
    if ref is None or ref.cell is None or ref.table is None:
        return None
    here = ref.cell
    if anchor.fill == "right":
        cell = _cell_at(ref.table, here.row, here.col + here.col_span)
    else:
        cell = _cell_at(ref.table, here.row + here.row_span, here.col)
    if cell is None or cell is here:
        return None
    if squeeze("\n".join(_cell_lines(cell))) in labels:
        return None  # 값 자리에 다른 항목의 머리글이 있다 — 짜임이 다른 파일
    return cell


def _table_rows(
    section: FormSection, finder: _Finder, tables: list[Table]
) -> list[dict[str, str]] | None:
    """표 항목 → 자료 행(머리행 아래). 머리행을 못 찾으면 None. 정해진 행이 있는 표는 읽지
    않는다."""
    anchor = section.anchor
    if anchor is None or section.rows:
        return None
    if anchor.by_address:
        if anchor.table is not None:
            table = tables[anchor.table] if anchor.table < len(tables) else None
        else:
            ref = finder.find(anchor, in_cell=True)
            table = ref.table if ref is not None else None
        first = anchor.row or 0
    else:
        ref = finder.find(anchor, in_cell=True)
        if ref is None or ref.cell is None or ref.table is None:
            return None
        if _tier(ref.para.text, squeeze(anchor.label)) < 2:
            return None  # 머리행 칸이 아니라 글 속의 낱말
        table = ref.table
        head = ref.cell.row
        first = max(
            [head + 1] + [c.row + c.row_span for c in table.cells if c.row == head],
        )
    if table is None:
        return None
    by_row: dict[int, list[Cell]] = {}
    for cell in table.cells:
        by_row.setdefault(cell.row, []).append(cell)
    order = sorted(r for r in by_row if r >= first)
    if anchor.footer_rows:
        order = order[: -anchor.footer_rows]
    rows: list[dict[str, str]] = []
    for r in order:  # 행이 너무 많으면 값 맞추기에서 그 표만 비우고 알린다(자르지 않는다)
        cells = sorted(by_row[r], key=lambda c: c.col)
        row: dict[str, str] = {}
        for k, column in enumerate(section.columns):
            if column.col is None:
                cell = cells[k] if k < len(cells) else None
            else:
                cell = next((c for c in cells if c.col <= column.col < c.col + c.col_span), None)
            if cell is not None:
                row[column.key] = "\n".join(
                    t for t in (" ".join(ln.split()) for ln in _cell_lines(cell)) if t
                )
        rows.append(row)
    return rows


def _is_outline(spec: FormSpec, layout: Layout, cells: Mapping[str, Cell]) -> bool:
    if any(OUTLINE_MARK in squeeze(p.text) for p in layout.paras[:5]):
        return True
    plain = [s for s in spec.sections if s.kind in ("text", "paragraphs", "choice")]
    return bool(plain) and len(cells) >= OUTLINE_SHARE * len(plain)


def _outline_cells(spec: FormSpec, refs: list[_Ref]) -> dict[str, Cell]:
    """정리본의 '이름 | 값' 행 — {항목 key: 값 칸}. 두 칸짜리 표의 왼쪽 칸이 항목 이름과 같을 때."""
    by_title = {
        squeeze(s.title): s.key for s in spec.sections if s.kind in ("text", "paragraphs", "choice")
    }
    out: dict[str, Cell] = {}
    seen: dict[
        int, dict[int, Cell] | None
    ] = {}  # 표 → {행: 오른쪽(1열) 칸}, 두 칸짜리가 아니면 None
    for ref in refs:
        cell, table = ref.cell, ref.table
        if cell is None or table is None or ref.index or cell.col or cell.col_span != 1:
            continue
        if id(table) not in seen:
            two = _width(table) == 2
            seen[id(table)] = {c.row: c for c in table.cells if c.col == 1} if two else None
        right = seen[id(table)]
        value = right.get(cell.row) if right is not None else None
        if value is None:
            continue
        key = by_title.get(squeeze("\n".join(_cell_lines(cell))))
        if key is not None and key not in out:
            out[key] = value
    return out


def _title_line(layout: Layout) -> str:
    for para in layout.paras[:12]:
        if "보고서" in squeeze(para.text) and len(squeeze(para.text)) <= 40:
            return para.text
    return ""


def raw_read(spec: FormSpec, layout: Layout) -> RawRead:
    """짜임 → 칸에서 읽은 그대로. 예외 없음 — 못 찾은 항목은 `found` 에 없다."""
    refs, tables = _refs(layout)
    finder = _Finder(refs)
    outline_cells = _outline_cells(spec, refs)
    outline = _is_outline(spec, layout, outline_cells)
    stops = _stops(spec)
    labels = frozenset(
        {squeeze(s.anchor.label) for s in spec.sections if s.anchor and s.anchor.label}
        | {squeeze(s.title) for s in spec.sections}
    )
    found: set[str] = set()
    texts: dict[str, list[str]] = {}
    rows: dict[str, list[dict[str, str]]] = {}
    choices: dict[str, list[str]] = {}
    unclear: dict[str, str] = {}

    def choice(section: FormSection, lines: Sequence[str], located: bool) -> None:
        picked, code, seen = _read_choice(section, lines)
        if not (located or seen):
            return
        found.add(section.key)
        choices[section.key] = picked
        if code is not None:
            unclear[section.key] = code

    for section in spec.sections:
        key, anchor = section.key, section.anchor
        if section.kind == "blank":
            continue  # 서명·확정 칸은 읽지 않는다
        if section.kind == "table":
            got = _table_rows(section, finder, tables)
            if got is not None:
                found.add(key)
                rows[key] = got
            continue
        if outline:
            cell = outline_cells.get(key)
            if cell is None:
                continue
            if section.kind == "choice":
                choice(section, _cell_lines(cell), True)
            else:
                found.add(key)
                texts[key] = _cell_lines(cell)
            continue
        if section.kind == "choice":
            if anchor is None:
                choice(section, _walk_lines(layout.paras), False)
            elif anchor.by_address or anchor.fill in ("right", "below"):
                cell = _value_cell(finder, anchor, tables, labels)
                if cell is not None:
                    choice(section, _walk_lines(cell.paras), True)
            elif (ref := finder.find(anchor, in_cell=False)) is not None:
                if anchor.fill in ("same", "before"):
                    choice(section, _para_lines(ref.para), True)
                else:
                    choice(section, _walk_lines(_following(ref, stops)), True)
            continue
        if anchor is None:
            continue
        if anchor.by_address or anchor.fill in ("right", "below"):
            cell = _value_cell(finder, anchor, tables, labels)
            if cell is not None:
                found.add(key)
                texts[key] = _cell_lines(cell)
            continue
        ref = finder.find(anchor, in_cell=False)
        if ref is None or anchor.fill == "before":
            continue
        found.add(key)
        if anchor.fill == "same":
            texts[key] = [_inline(ref.para.text, anchor, need_colon=False)]
            continue
        lines = [_inline(ref.para.text, anchor, need_colon=True)]
        for para in _following(ref, stops):
            lines.extend(_para_lines(para))
        texts[key] = lines
    return RawRead(
        layout="outline" if outline else "form",
        found=frozenset(found),
        texts=texts,
        tables=rows,
        choices=choices,
        unclear=unclear,
        title_line=_title_line(layout),
        truncated=layout.truncated,
    )


# ── 값으로 ─────────────────────────────────────────────────
def _unbullet(section: FormSection, text: str) -> str:
    mark = section.bullet.strip()
    if mark and text.startswith(mark):
        return text[len(mark) :].lstrip()
    return text


def _guide_tail(base: str) -> str:
    """빈 양식 칸 글의 끝에 붙은 한글 낱말들(둘 이상) — 칸에 값을 적고도 남는 안내 글."""
    tail: list[str] = []
    for token in reversed(base.split()):
        if not _HANGUL.fullmatch(token):
            break
        tail.append(token)
    return " ".join(reversed(tail)) if len(tail) >= 2 else ""


def _lines(section: FormSection, lines: Sequence[str], base: Sequence[str]) -> list[str]:
    known = {squeeze(b) for b in base if not is_blank(b)}
    out: list[str] = []
    for raw in lines:
        text = _unbullet(section, " ".join(str(raw).split()))
        if is_blank(text) or squeeze(str(raw)) in known or squeeze(text) in known:
            continue
        out.append(text)
    if section.kind == "text" and out:
        tail = _guide_tail(" ".join(" ".join(b.split()) for b in base))
        joined = " ".join(out)
        if tail and joined.endswith(" " + tail):
            joined = joined[: -len(tail)].rstrip()
        out = [joined] if not is_blank(joined) else []
    return out


def _rows(
    rows: Sequence[Mapping[str, str]], base: Sequence[Mapping[str, str]]
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for n, row in enumerate(rows):
        printed = base[n] if n < len(base) else {}
        kept = {
            k: v
            for k, v in row.items()
            if not is_blank(v) and squeeze(v) != squeeze(printed.get(k, ""))
        }
        out.append(kept)
    return [row for row in out if row]


def file_phase(title_line: str) -> str | None:
    """서식 이름 줄이 한쪽으로만 고쳐져 있으면 그 값 — "…완료 보고서" → final, "…중간 보고서" →
    interim. 인쇄된 그대로(둘 다 있음)거나 다른 글이면 None(추측하지 않는다)."""
    flat = squeeze(title_line)
    for mark in _OPEN + _CLOSE:
        flat = flat.replace(mark, "")
    if "서식" in flat:
        flat = flat.rsplit("서식", 1)[1]
    if flat in ("연구완료보고서", "완료보고서"):
        return "final"
    if flat in ("연구중간보고서", "중간보고서"):
        return "interim"
    return None


def _recognized(spec: FormSpec, found: frozenset[str]) -> bool:
    need = [s.key for s in spec.sections if s.required] or [
        s.key for s in spec.sections if s.kind != "blank"
    ]
    return bool(need) and sum(k in found for k in need) >= RECOGNIZED_SHARE * len(need)


def finish(spec: FormSpec, raw: RawRead, baseline: RawRead | None = None) -> ReportRead:
    """읽은 그대로 → 서식 값. `baseline` 은 빈 양식을 같은 규칙으로 읽은 것(없으면 거르지
    않는다)."""
    base = baseline if baseline is not None and baseline.layout == raw.layout else RawRead()
    picked: dict[str, Any] = {}
    too_long: list[str] = []
    for section in spec.sections:
        key = section.key
        if section.kind == "blank" or key not in raw.found:
            continue
        if section.kind == "table":
            picked[key] = _rows(raw.tables.get(key, []), base.tables.get(key, []))
        elif section.kind == "choice":
            picked[key] = [] if key in raw.unclear else list(raw.choices.get(key, []))
        else:
            lines = _lines(section, raw.texts.get(key, []), base.texts.get(key, []))
            value: Any = " ".join(lines) if section.kind == "text" else lines
            if phase_rules.field_chars(value) > phase_rules.MAX_FIELD_CHARS:
                too_long.append(key)  # 자르지 않는다 — 사용자가 줄여 붙여 넣는다
                continue
            picked[key] = value
    values, bad = pv.normalize_lenient(spec, picked)
    unclear = {**raw.unclear, **bad}
    for key in unclear:
        section = spec.section(key)
        if section is not None:
            values[key] = form_rules.empty_value(section)
    read = [
        s.key
        for s in spec.sections
        if s.kind != "blank" and not form_rules.is_empty(s, values[s.key])
    ]
    title = values.get("project_title")
    return ReportRead(
        values=values,
        read=read,
        not_found=[s.key for s in spec.sections if s.kind != "blank" and s.key not in raw.found],
        unclear=unclear,
        too_long=too_long,
        layout=raw.layout,
        recognized=_recognized(spec, raw.found),
        file_phase=file_phase(raw.title_line),  # type: ignore[arg-type]
        truncated=raw.truncated,
        title=title if isinstance(title, str) else "",
    )


# ── 결과 알림 ──────────────────────────────────────────────
def summary(read: ReportRead) -> dict[str, Any]:
    """작업 문서 meta 에 남길 읽은 결과 — 항목 key 와 사유 코드만(글 없음)."""
    return {
        "file": ORIGINAL_FILE,
        "layout": read.layout,
        "read": list(read.read),
        "not_found": list(read.not_found),
        "unclear": dict(read.unclear),
        "too_long": list(read.too_long),
        "file_phase": read.file_phase,
        "truncated": read.truncated,
    }


def phase_notice(chosen: str, in_file: str | None) -> str | None:
    """고른 값과 파일의 표시가 다를 때의 알림 한 줄 (값은 고른 대로 둔다)."""
    if in_file is None or in_file == chosen or in_file not in phase_rules.LABELS:
        return None
    return (
        f"파일에는 {phase_rules.LABELS[in_file]}로 표시돼 있습니다. "
        f"고른 대로 {phase_rules.LABELS.get(chosen, '')}로 두었습니다."
    )


def upload_view(spec: FormSpec, found: Mapping[str, Any], chosen: str = "") -> dict[str, Any]:
    """화면에 보일 읽은 결과 — 읽은 칸·못 읽은 칸(사유)·길어서 비운 칸. `found` 는 `summary` 모양
    (meta 에서 읽은 것도 받는다 — 모르는 key·꼴은 버린다)."""

    def items(keys: object) -> list[dict[str, str]]:
        out = []
        for key in keys if isinstance(keys, list | tuple) else ():
            section = spec.section(key) if isinstance(key, str) else None
            if section is not None and section.kind != "blank":
                out.append({"key": section.key, "title": section.title})
        return out

    unclear = found.get("unclear")
    unclear = unclear if isinstance(unclear, Mapping) else {}
    not_read = [
        {**it, "reason": UNCLEAR_LABELS.get(str(unclear[it["key"]]), UNCLEAR_LABELS["bad_value"])}
        for it in items(list(unclear))
    ] + [{**it, "reason": NOT_FOUND_REASON} for it in items(found.get("not_found"))]
    order = spec.keys()
    not_read.sort(key=lambda it: order.index(it["key"]))
    read, too_long = items(found.get("read")), items(found.get("too_long"))
    in_file = found.get("file_phase")
    return {
        "read": read,
        "not_read": not_read,
        "too_long": [{**it, "reason": TOO_LONG_REASON} for it in too_long],
        "counts": {"read": len(read), "not_read": len(not_read), "too_long": len(too_long)},
        "phase_notice": phase_notice(chosen, in_file if isinstance(in_file, str) else None),
        "truncated": bool(found.get("truncated")),
    }
