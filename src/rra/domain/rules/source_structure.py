"""중간 모양 → 본문 조각 (ADR 0135). 네 형식이 이 규칙 하나를 함께 쓴다.

순서: ① 상자(1×1 표)와 그림 배치용 표를 편다 ② 목차를 가려낸다 ③ 제목·목록·표와 그림 제목을 가린다
④ 번호와 제목 길을 붙인다 ⑤ 표·그림과 그 제목을 잇는다 ⑥ 못 옮긴 것을 적는다.

제목 판정은 파일이 말하는 것(스타일·개요 수준·책갈피)이 먼저고, 없으면 번호 꼴·글자 크기·인쇄된
목차를 본다. 짐작은 틀릴 수 있어 까닭(`basis`)을 함께 남긴다. 순수 함수 — 파일을 모른다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from rra.domain.models.source_doc import (
    Aside,
    HeadingBasis,
    LostObject,
    ObjectKind,
    ReadIssue,
    SourceBlock,
    SourceDoc,
    SourceFigure,
    SourceFormat,
    SourceImage,
    SourceTable,
    TableCell,
)
from rra.domain.models.source_raw import (
    RawCell,
    RawFigure,
    RawItem,
    RawPara,
    RawSource,
    RawTable,
    StructureSettings,
)
from rra.domain.rules import source_messages
from rra.domain.rules import source_text as text_rules

READER_VERSION = 1
MAX_NEST = 6


# ── ① 상자 펴기 ────────────────────────────────────────────
def _content(items: Sequence[RawItem]) -> list[RawItem]:
    return [i for i in items if not isinstance(i, RawPara) or text_rules.clean(i.text) or i.marker]


def _is_box(table: RawTable, captioned: bool) -> bool:
    """1×1 표 — 글을 두른 테두리일 뿐이다. 표 제목이 붙어 있으면 표로 둔다."""
    return len(table.cells) == 1 and not captioned


def _is_picture_grid(table: RawTable) -> bool:
    """그림을 늘어놓으려고 쓴 표 — 칸에 그림과 그림 제목뿐이다."""
    figures = 0
    for cell in table.cells:
        for item in _content(cell.items):
            if isinstance(item, RawFigure):
                figures += 1
            elif isinstance(item, RawTable):
                return False
            else:
                label = text_rules.caption(text_rules.one_line(item.text))
                if label is None or label.kind != "figure":
                    return False
    return figures > 0


def _captioned(items: Sequence[RawItem], at: int) -> bool:
    """바로 앞이나 뒤에 표 제목이 있거나, 파일이 이 표의 제목이라고 말한 글이 있다."""
    table = items[at]
    assert isinstance(table, RawTable)  # noqa: S101 — 부르는 쪽이 가린다
    for step in (-1, 1):
        near = at + step
        while 0 <= near < len(items):
            item = items[near]
            if not isinstance(item, RawPara):
                break
            if item.caption_of is not None:
                if item.caption_of == table.key:
                    return True
                break
            line = text_rules.one_line(item.text)
            if line and not text_rules.is_table_note(line):
                label = text_rules.caption(line)
                if label is not None and label.kind == "table":
                    return True
                break
            near += step
    return False


def unbox(items: Sequence[RawItem], depth: int = 0) -> list[RawItem]:
    """상자·그림 배치 표를 풀어 한 줄로. 겹친 상자도 푼다."""
    out: list[RawItem] = []
    for n, item in enumerate(items):
        if not isinstance(item, RawTable) or depth >= MAX_NEST:
            out.append(item)
        elif _is_box(item, _captioned(items, n)):
            out.extend(unbox(item.cells[0].items, depth + 1))
        elif _is_picture_grid(item):  # 세로로 읽는다 — 그림 아래 칸이 그 그림의 제목이다
            for cell in sorted(item.cells, key=lambda c: (c.col, c.row)):
                out.extend(_content(cell.items))
        else:
            out.append(item)
    return out


# ── ② 목차 ─────────────────────────────────────────────────
def split_toc(
    items: Sequence[RawItem], cfg: StructureSettings
) -> tuple[list[RawItem], list[RawPara]]:
    """(본문, 목차 줄). 목차 제목 뒤로 목차 줄이 이어지는 동안, 또는 점선 달린 줄이 셋 넘게
    이어지는 곳."""
    titles = {text_rules.squeeze(t) for t in cfg.toc_titles}
    lines = [text_rules.one_line(i.text) if isinstance(i, RawPara) else None for i in items]
    listed = _listed(lines)

    def strict(n: int) -> bool:
        item = items[n]
        if not isinstance(item, RawPara):
            return False
        return item.toc or n in listed or text_rules.toc_entry(lines[n] or "") is not None

    def title(n: int) -> bool:
        return text_rules.is_toc_title(lines[n] or "", titles)

    toc: set[int] = set()
    n = 0
    while n < len(items):
        if not (title(n) or strict(n)):
            n += 1
            continue
        titled, end = title(n), n + 1
        while end < len(items) and lines[end] is not None:
            entry = strict(end) or title(end) or not lines[end]
            if not entry and titled:
                entry = text_rules.toc_entry(lines[end] or "", loose=True) is not None
            if not entry:  # 두 줄로 나뉜 목차 줄 — 다음 줄이 점선 달린 줄이면 앞부분이다
                entry = end + 1 < len(items) and strict(end + 1) and strict(end - 1)
            if not entry:
                break
            end += 1
        entries = sum(1 for k in range(n, end) if strict(k) or (titled and k > n and lines[k]))
        stated = any(isinstance(i, RawPara) and i.toc for i in items[n:end])
        if stated or entries >= (1 if titled else 3):
            toc.update(range(n, end))
        n = end
    kept = [item for k, item in enumerate(items) if k not in toc]
    return kept, [item for k in sorted(toc) if isinstance(item := items[k], RawPara) and lines[k]]


def _listed(lines: Sequence[str | None]) -> set[int]:
    """점선도 "목차"라는 제목도 없는 목차 — 쪽번호로 끝나는 줄이 셋 넘게 이어지고 그 글이 뒤에 다시
    나온다. 표·그림 제목만 넷 넘게 이어지는 곳은 표 목차다(본문이면 사이에 표가 있다)."""
    later: dict[str, int] = {}
    for n, line in enumerate(lines):
        if line:
            later[text_rules.squeeze(line)] = n
    out: set[int] = set()
    for fits, least in (
        (lambda n, end: later.get(_loose_key(lines[n]), -1) >= end, 3),
        (lambda n, end: _is_caption(lines[n]), 4),
    ):
        n = 0
        while n < len(lines):
            end = n
            while end < len(lines) and (
                _loose_key(lines[end]) if least == 3 else _is_caption(lines[end])
            ):
                end += 1
            run = [k for k in range(n, end) if fits(k, end)]
            if len(run) >= least and len(run) >= 0.6 * (end - n):
                out.update(range(n, end))
            n = max(end, n + 1)
    return out


def _loose_key(line: str | None) -> str:
    return text_rules.squeeze(text_rules.toc_entry(line or "", loose=True) or "")


def _is_caption(line: str | None) -> bool:
    return bool(line) and text_rules.caption(line or "") is not None


def toc_keys(entries: Sequence[RawPara]) -> set[str]:
    out = set()
    for para in entries:
        line = text_rules.one_line(para.text)
        found = text_rules.toc_entry(line, loose=True) or line
        out.add(text_rules.squeeze(f"{para.marker} {found}"))
    out.discard("")
    return out


# ── ③ 제목 가리기 ──────────────────────────────────────────
@dataclass(slots=True)
class _Head:
    level: int | None
    basis: list[HeadingBasis]
    numbering: text_rules.Numbering | None
    size: float | None


def body_size(items: Sequence[RawItem]) -> float | None:
    """본문 글자 크기 — 글자 수가 가장 많은 크기."""
    weight: Counter[float] = Counter()
    for item in items:
        if isinstance(item, RawPara) and item.size:
            weight[round(item.size * 2) / 2] += len(item.text)
    return weight.most_common(1)[0][0] if weight else None


class _Sequence:
    """번호가 차례대로 이어지는지 — "3.1" 다음은 "3.2"·"3.1.1"·"4.1" 이다. "2.5 배 증가"를
    거른다."""

    def __init__(self) -> None:
        self.last: tuple[int, ...] = ()
        self.chapter: int | None = None

    def follows(self, parts: tuple[int, ...]) -> bool:
        if len(parts) >= 2 and self.chapter is not None and parts[0] != self.chapter:
            return False
        if parts[-1] == 1:  # 새로 시작 — 윗번호가 지금 자리여야 한다
            above = parts[:-1]
            return not self.last or self.last[: len(above)] == above or self.chapter == above[0]
        before = (*parts[:-1], parts[-1] - 1)
        return self.last[: len(before)] == before

    def take(self, found: text_rules.Numbering) -> None:
        if found.family in ("part", "chapter"):
            self.chapter = found.parts[0] if found.family == "chapter" else None
            self.last = ()
        elif found.family == "dotted":
            self.last = found.parts


def find_headings(
    items: Sequence[RawItem], in_toc: set[str], cfg: StructureSettings
) -> dict[int, _Head]:
    """자리 → 제목. 단계는 뒤에서(`_levels`) 문서 전체의 번호 꼴을 보고 정한다."""
    body = body_size(items)
    names = {text_rules.squeeze(n) for n in cfg.heading_names}
    stated_many = sum(1 for i in items if isinstance(i, RawPara) and i.level is not None) >= 3
    seq, found = _Sequence(), {}
    for n, item in enumerate(items):
        if not isinstance(item, RawPara) or item.caption_of is not None:
            continue
        line = text_rules.one_line(f"{item.marker} {item.text}")
        if not line or not item.text.strip():
            continue
        head = _judge(item, line, body, names, in_toc, stated_many, seq, cfg)
        if head is not None:
            found[n] = head
            if head.numbering is not None:
                seq.take(head.numbering)
    # 번호도 이름도 없이 글자만 큰 줄은 첫 진짜 제목 뒤에서만 — 표지의 큰 글을 제목으로 보지 않는다
    real = [n for n, h in found.items() if h.basis != ["font"]]
    return {n: h for n, h in found.items() if h.basis != ["font"] or (real and n > real[0])}


def _judge(
    item: RawPara,
    line: str,
    body: float | None,
    names: set[str],
    in_toc: set[str],
    stated_many: bool,
    seq: _Sequence,
    cfg: StructureSettings,
) -> _Head | None:
    key = text_rules.squeeze(line)
    if len(line) > cfg.max_heading_chars:
        return None
    if text_rules.is_sentence(line) and (
        line[-1] in ".。" or (item.basis is None and key not in in_toc)
    ):  # 문장이다 — "해마다"처럼 우연히 "다"로 끝나는 제목은 파일이 제목이라고 말할 때만
        return None
    if text_rules.caption(line) is not None:
        return None
    number = text_rules.numbering(line)
    basis: list[HeadingBasis] = []
    if item.level is not None and item.basis is not None:
        if item.level > cfg.max_stated_level:
            return None  # 깊은 개요 수준은 본문 목록에 쓰는 일이 많다
        basis.append(item.basis)
    if key in in_toc:
        basis.append("toc")
    named = key in names or (
        "부록" in names and key.startswith("부록") and key[2:3].isdigit() and len(line) <= 60
    )
    if named:
        basis.append("name")
    big = bool(item.size and body and item.size >= body + cfg.font_gap)
    if number is not None:
        family = number.family
        if family in ("part", "chapter", "section", "clause"):
            basis.append("numbering")
        elif family == "roman":
            if basis or big or item.bold:
                basis.append("numbering")
        elif family == "dotted":
            if basis or big or item.bold or (not stated_many and seq.follows(number.parts)):
                basis.append("numbering")
        elif basis or big or (item.bold and len(line) <= 40):  # "1."·"가."·"1)" 은 목록이 많다
            basis.append("numbering")
    if big and (basis or text_rules.list_marker(line) is None):
        basis.append("font")
    if not basis:
        return None
    return _Head(item.level if item.basis else None, basis, number, item.size)


_ORDER = ("part", "chapter", "roman", "section", "clause", "number", "hangul", "paren")


def _levels(heads: Mapping[int, _Head]) -> None:
    """파일이 말하지 않은 단계를 번호 꼴로 — 문서에 있는 번호 꼴의 위아래 순서를 쓴다."""
    present = {h.numbering.family for h in heads.values() if h.numbering is not None}
    rank = {family: n for n, family in enumerate([f for f in _ORDER if f in present], 1)}
    by_size: dict[float, int] = {}
    depth = max(
        (len(h.numbering.parts) for h in heads.values() if h.numbering is not None), default=1
    )  # "1.1.1" 이 있으면 "가." 는 그보다 아래다
    for head in heads.values():
        number = head.numbering
        if head.level is None and number is not None:
            if number.family == "dotted":
                # "1.1" 의 1 은 장 번호이거나 "1." 번호다
                root = rank.get("number") or max(
                    (rank[f] for f in ("part", "chapter", "section", "roman") if f in rank),
                    default=1,
                )
                head.level = root + len(number.parts) - 1
            else:
                head.level = rank[number.family]
                if number.family in ("hangul", "paren"):
                    head.level += depth - 1
        if head.level is not None and head.size:
            by_size.setdefault(round(head.size * 2) / 2, head.level)
    for head in heads.values():
        if head.level is None:
            head.level = 1 if "name" in head.basis else _level_by_size(head.size, by_size)


def _level_by_size(size: float | None, by_size: Mapping[float, int]) -> int:
    if not size:
        return 2
    size = round(size * 2) / 2
    if size in by_size:
        return by_size[size]
    bigger = [level for s, level in by_size.items() if s > size]
    return max(bigger) + 1 if bigger else 1


def join_split_chapters(items: Sequence[RawItem], cfg: StructureSettings) -> list[RawItem]:
    """ "제 1 장" 과 "서론" 이 두 줄로 나뉜 것을 잇는다 (같은 쪽·비슷한 크기)."""
    out: list[RawItem] = []
    for item in items:
        prev = out[-1] if out else None
        if isinstance(item, RawPara) and isinstance(prev, RawPara) and not item.marker:
            head = text_rules.numbering(text_rules.one_line(prev.text))
            line = text_rules.one_line(item.text)
            if (
                head is not None
                and head.family in ("part", "chapter")
                and not head.rest
                and line
                and len(line) <= cfg.max_heading_chars
                and prev.page == item.page
                and abs((prev.size or 0) - (item.size or 0)) <= 0.15 * (prev.size or 0) + 0.01
                and not text_rules.is_sentence(line)
                and text_rules.numbering(line) is None
            ):
                prev.text = f"{prev.text} {item.text}"
                prev.page_end = item.page_end
                if prev.level is None:
                    prev.level, prev.basis = item.level, item.basis
                continue
        out.append(item)
    return out


# ── 표 ─────────────────────────────────────────────────────
def _cell_text(items: Sequence[RawItem], nested: list[int], depth: int = 0) -> str:
    lines: list[str] = []
    for item in items:
        if isinstance(item, RawPara):
            text = text_rules.clean(item.text)
            if item.marker and text:
                text = f"{item.marker} {text}"
            if text:
                lines.append(text)
        elif isinstance(item, RawTable) and depth < MAX_NEST:
            if len(item.cells) > 1:
                nested.append(item.key)
            rows: dict[int, list[str]] = {}
            for cell in sorted(item.cells, key=lambda c: (c.row, c.col)):
                inner = _cell_text(cell.items, nested, depth + 1).replace("\n", " ")
                rows.setdefault(cell.row, []).append(inner)
            lines.extend(" | ".join(r) for _, r in sorted(rows.items()) if any(r))
    return "\n".join(lines)


def _figures_in(cells: Sequence[RawCell]) -> list[RawFigure]:
    out: list[RawFigure] = []
    for cell in cells:
        for item in cell.items:
            if isinstance(item, RawFigure):
                out.append(item)
            elif isinstance(item, RawTable):
                out.extend(_figures_in(item.cells))
    return out


MAX_GRID = 200_000


def tidy_cells(raw: RawTable) -> bool:
    """칸의 자리를 바로잡는다 — 표 밖으로 뻗은 병합은 자르고, 같은 자리에 놓인 칸은 그 줄의 빈자리로
    옮긴다. 고친 것이 있으면 True (글은 하나도 버리지 않는다)."""
    if not raw.cells:
        return False
    rows = max(raw.rows, max(c.row for c in raw.cells) + 1)
    if not raw.rows:  # 행 수를 모르는 표 — 마지막 줄의 병합이 조금 더 내려갈 수 있다
        rows = max(rows, min(rows + 50, max(c.row + c.row_span for c in raw.cells)))
    cols = max(c.col for c in raw.cells) + 1
    cols = max(cols, min(cols + 200, max(c.col + c.col_span for c in raw.cells)))
    wrong = False
    for cell in raw.cells:
        fit = min(cell.row_span, rows - cell.row), min(cell.col_span, cols - cell.col)
        if fit != (cell.row_span, cell.col_span):
            cell.row_span, cell.col_span = max(1, fit[0]), max(1, fit[1])
            wrong = True
    if rows * cols > MAX_GRID:
        return wrong
    used: set[tuple[int, int]] = set()
    for cell in raw.cells:
        mine = _spots(cell)
        if used.intersection(mine):
            wrong = True
            cell.row_span = cell.col_span = 1
            while (cell.row, cell.col) in used:
                cell.col += 1
            mine = {(cell.row, cell.col)}
        used |= mine
    return wrong


def _spots(cell: RawCell) -> set[tuple[int, int]]:
    return {
        (r, c)
        for r in range(cell.row, cell.row + cell.row_span)
        for c in range(cell.col, cell.col + cell.col_span)
    }


def table_of(raw: RawTable, nested: list[int]) -> SourceTable:
    cells = [
        TableCell(
            row=c.row,
            col=c.col,
            row_span=max(1, c.row_span),
            col_span=max(1, c.col_span),
            text=_cell_text(c.items, nested),
        )
        for c in sorted(raw.cells, key=lambda c: (c.row, c.col))
    ]
    return SourceTable(
        rows=max((c.row + c.row_span for c in cells), default=0),
        cols=max((c.col + c.col_span for c in cells), default=0),
        cells=cells,
    )


# ── ④~⑥ 모으기 ────────────────────────────────────────────
def assemble(raw: RawSource, fmt: SourceFormat, cfg: StructureSettings) -> SourceDoc:
    """중간 모양 → SourceDoc. 그림은 아직 이름만 있다 — `attach_images` 가 채운다."""
    items = unbox(raw.items)
    title = _cover_title(items, cfg)
    items, toc = split_toc(items, cfg)
    items = join_split_chapters(items, cfg)
    heads = find_headings(items, toc_keys(toc), cfg)
    _levels(heads)

    blocks: list[SourceBlock] = []
    stack: list[tuple[int, str]] = []
    by_key: dict[int, str] = {}  # 표·그림의 key → 조각 번호
    stated: list[tuple[SourceBlock, int]] = []  # 파일이 이어 준 제목
    place: dict[int, str] = {}  # 원래 자리 → 조각 번호 (각주가 달린 곳)
    where = {id(item): n for n, item in enumerate(raw.items)}
    nested: list[int] = []
    leans: dict[str, int] = {}  # 제목 조각 → 더 가까이 붙은 쪽

    def add(kind: str, item: RawItem, **more: object) -> SourceBlock:
        page = item.page
        end = page if isinstance(item, RawFigure) else (item.page_end or page)
        block = SourceBlock(
            id=f"b{len(blocks) + 1:04d}",
            kind=kind,  # type: ignore[arg-type]
            page=page,
            page_end=end,
            path=[t for _, t in stack],
            **more,  # type: ignore[arg-type]
        )
        blocks.append(block)
        if id(item) in where:
            place[where[id(item)]] = block.id
        return block

    def figure(item: RawFigure) -> None:
        shape = SourceFigure(image=item.image, drawn=item.drawn)
        by_key[item.key] = add("figure", item, figure=shape).id

    lost: dict[str, str] = {}  # 그림 조각 번호 → 까닭
    for n, item in enumerate(items):
        if isinstance(item, RawFigure):
            figure(item)
            if item.image is None:
                lost[blocks[-1].id] = item.lost or "damaged"
            continue
        if isinstance(item, RawTable):
            if tidy_cells(item):
                raw.note("table_shape", item.page)
            shape = table_of(item, nested)
            inner = _figures_in(item.cells)
            if any(c.text for c in shape.cells) or not inner:
                by_key[item.key] = add("table", item, table=shape).id
            for fig in inner:
                figure(fig)
                if fig.image is None:
                    lost[blocks[-1].id] = fig.lost or "damaged"
            continue
        line = text_rules.one_line(item.text)
        if not line:
            continue
        head = heads.get(n)
        if head is not None and head.level is not None:
            level = head.level
            while stack and stack[-1][0] >= level:
                stack.pop()
            text = text_rules.one_line(f"{item.marker} {item.text}")
            add("heading", item, text=text, level=level, basis=head.basis)
            stack.append((level, text))
            continue
        label = text_rules.caption(line, cfg.max_caption_chars)
        if label is not None or item.caption_of is not None:
            block = add("caption", item, text=line, label=label)
            if item.caption_of is not None:
                stated.append((block, item.caption_of))
            leans[block.id] = item.leans
            continue
        if item.marker:
            add("list_item", item, text=line, marker=item.marker)
        elif (found := text_rules.list_marker(line)) is not None:
            add("list_item", item, text=found[1], marker=found[0])
        else:
            add("paragraph", item, text=line)

    for block, key in stated:
        if key in by_key:
            _link(block, next(b for b in blocks if b.id == by_key[key]))
    link_captions(blocks, leans)
    texts = [b.text for b in blocks]
    texts += [c.text for b in blocks if b.table is not None for c in b.table.cells]
    if unknown := sum(map(text_rules.unknown_symbols, texts)):
        raw.note("unknown_symbol", count=unknown)
    return SourceDoc(
        format=fmt,
        reader_version=READER_VERSION,
        title=title,
        page_count=raw.page_count,
        blocks=blocks,
        asides=_asides(raw, toc, place),
        lost=_lost(blocks, lost, raw.loose_tables),
        issues=_issues(raw, nested),
    )


def _cover_title(items: Sequence[RawItem], cfg: StructureSettings) -> str:
    """표지에서 가장 큰 글 — 첫 목차·첫 번호 제목 앞에서만 찾는다."""
    body = body_size(items)
    if not body:
        return ""
    titles = {text_rules.squeeze(t) for t in (*cfg.toc_titles, *cfg.heading_names)}
    cover: list[tuple[float, str]] = []
    for item in items[:40]:
        if not isinstance(item, RawPara):
            continue
        line = text_rules.one_line(item.text)
        number = text_rules.numbering(line)
        chapter = number is not None and number.family in ("part", "chapter")
        if text_rules.squeeze(line) in titles or chapter:
            break
        if item.size and item.size >= body + cfg.font_gap and any(c.isalpha() for c in line):
            cover.append((item.size, line))
    if not cover:
        return ""
    top = max(size for size, _ in cover)
    first = next(n for n, (size, _) in enumerate(cover) if size == top)
    lines = []
    for size, line in cover[first:]:  # 두 줄로 나뉜 제목
        if size != top:
            break
        lines.append(line)
    return " ".join(lines)[:200]


def _asides(raw: RawSource, toc: Sequence[RawPara], place: Mapping[int, str]) -> list[Aside]:
    out = [
        Aside(kind="toc", text=text_rules.one_line(f"{p.marker} {p.text}"), page=p.page)
        for p in toc
    ]
    for item in raw.asides:
        if text := text_rules.one_line(item.text):
            near = place.get(item.near) if item.near is not None else None
            out.append(Aside(kind=item.kind, text=text, page=item.page, near=near))  # type: ignore[arg-type]
    return out


def _issues(raw: RawSource, nested: Sequence[int]) -> list[ReadIssue]:
    out = []
    if raw.truncated:
        out.append(ReadIssue(code="truncated", message=source_messages.issue("truncated")))
    if raw.tables_skipped:
        pages = raw.tables_skipped
        text = source_messages.issue("tables_skipped", pages=pages)
        out.append(ReadIssue(code="tables_skipped", message=text, pages=pages, count=len(pages)))
    for code, count in (("nested_table", len(nested)), ("equation", raw.equations)):
        if count:
            text = source_messages.issue(code, count=count)
            out.append(ReadIssue(code=code, message=text, count=count))  # type: ignore[arg-type]
    for code in source_messages.TOLD:
        if found := raw.notes.get(code):
            pages = sorted(set(found) - {0})
            text = source_messages.issue(code, pages=pages, count=len(found))
            out.append(ReadIssue(code=code, message=text, pages=pages, count=len(found)))  # type: ignore[arg-type]
    return out


# ── ⑤ 표·그림과 제목 잇기 ──────────────────────────────────
def _link(caption: SourceBlock, target: SourceBlock) -> None:
    if target.caption is None and target.id not in caption.targets:
        target.caption = caption.id
        caption.targets.append(target.id)


def _reach(
    blocks: Sequence[SourceBlock],
    at: int,
    step: int,
    fits: Callable[[SourceBlock], bool],
    many: bool,
) -> list[int]:
    """제목 자리에서 step 쪽으로 가장 가까운 짝 — 단위·자료 줄은 건너뛴다. many 면 이어진 그림
    모두."""
    n = at + step
    while 0 <= n < len(blocks) and blocks[n].kind in ("paragraph", "list_item"):
        full = f"{blocks[n].marker} {blocks[n].text}".strip()
        if not text_rules.is_table_note(full):
            return []
        n += step
    out = []
    while 0 <= n < len(blocks) and fits(blocks[n]) and blocks[n].caption is None:
        out.append(n)
        if not many:
            break
        n += step
    return out


def link_captions(blocks: list[SourceBlock], leans: Mapping[str, int] | None = None) -> None:
    """남은 제목을 바로 옆의 표·그림에 잇는다. 표 제목은 위, 그림 제목은 아래가 보통이지만 문서마다
    다르다 — 두 쪽을 다 재 보고 더 많이 맞는 쪽을 그 문서의 버릇으로 본다. 어느 쪽에 더 가까이
    붙었는지 알면(PDF) 그것도 센다."""
    near = leans or {}
    kinds: tuple[tuple[ObjectKind, int], ...] = (("table", 1), ("figure", -1))
    for kind, usual in kinds:
        waiting = [
            n
            for n, b in enumerate(blocks)
            if b.kind == "caption" and not b.targets and (b.label and b.label.kind == kind)
        ]

        def fits(block: SourceBlock, kind: ObjectKind = kind) -> bool:
            return block.kind == kind

        def hits(step: int, waiting: list[int] = waiting, fits: Callable = fits) -> int:
            return sum(
                bool(_reach(blocks, n, step, fits, False)) + (near.get(blocks[n].id) == step)
                for n in waiting
            )

        first = usual if hits(usual) >= hits(-usual) else -usual
        for step in (first, -first):
            for n in waiting:
                if not blocks[n].targets:
                    for at in _reach(blocks, n, step, fits, kind == "figure"):
                        _link(blocks[n], blocks[at])
    # 그림으로 붙인 표, 표로 그린 그림 — 종류가 달라도 바로 옆에 하나만 남았으면 그것이다
    for n, block in enumerate(blocks):
        if block.kind == "caption" and not block.targets and block.label is not None:
            usual = 1 if block.label.kind == "table" else -1
            for step in (usual, -usual):
                side = _reach(blocks, n, step, lambda b: b.kind in ("table", "figure"), False)
                if side:
                    _link(block, blocks[side[0]])
                    break
    for block in blocks:
        block.targets.sort()


def _lost(
    blocks: Sequence[SourceBlock], reasons: Mapping[str, str], loose: Sequence[int]
) -> list[LostObject]:
    names = {b.id: b.text for b in blocks if b.kind == "caption"}
    out = []
    for block in blocks:
        if block.id in reasons:
            out.append(_lost_one(block, reasons[block.id], names))
        elif block.kind == "caption" and not block.targets and block.label is not None:
            out.append(
                LostObject(
                    kind=block.label.kind,
                    reason="not_found",
                    name=block.text,
                    block=block.id,
                    page=block.page,
                    path=block.path,
                )
            )
    told = {x.page for x in out if x.kind == "table"}
    out.extend(
        LostObject(kind="table", reason="not_found", page=page)
        for page in sorted(set(loose) - told)
    )
    return out


def _lost_one(block: SourceBlock, reason: str, names: Mapping[str, str]) -> LostObject:
    return LostObject(
        kind="figure",
        reason=reason,  # type: ignore[arg-type]
        name=names.get(block.caption or "", ""),
        block=block.id,
        page=block.page,
        path=block.path,
    )


def attach_images(
    doc: SourceDoc, load: Callable[[str], tuple[str, SourceImage | None, str]]
) -> dict[str, SourceImage]:
    """그림 조각마다 그림을 꺼내 단다. `load(이름)` → (그림 번호, 다시 담은 그림 또는 None, 못 옮긴
    까닭). 문서 순서로 부르므로 시간·크기 상한에 걸리면 뒤의 그림부터 빠진다."""
    images: dict[str, SourceImage] = {}
    names = {b.id: b.text for b in doc.blocks if b.kind == "caption"}
    for block in doc.blocks:
        figure = block.figure
        if figure is None or figure.image is None:
            continue
        number, image, reason = load(figure.image)
        if image is None:
            figure.image = None
            doc.lost.append(_lost_one(block, reason or "damaged", names))
            continue
        images[number] = image
        figure.image = number
        figure.media_type = image.media_type
        figure.width, figure.height = image.width, image.height
    order = {b.id: n for n, b in enumerate(doc.blocks)}
    doc.lost.sort(key=lambda x: order.get(x.block or "", len(order)))
    return images


def bulk(doc: SourceDoc) -> tuple[str, int]:
    """(본문 글 전체, 파일에 든 그림 수) — 쪽을 모르는 형식의 스캔본 판정에 쓴다."""
    texts: list[str] = []
    for block in doc.blocks:
        texts.append(block.text)
        if block.table is not None:
            texts.extend(cell.text for cell in block.table.cells)
    pictures = [b for b in doc.blocks if b.figure is not None and b.figure.image is not None]
    return " ".join(texts), len(pictures)


def consistent(doc: SourceDoc, images: Mapping[str, SourceImage]) -> bool:
    """읽은 결과의 번호가 서로 맞는가 — 격리 자식이 돌려준 것을 믿지 않고 다시 본다."""
    ids = [b.id for b in doc.blocks]
    known = set(ids)
    if len(known) != len(ids):
        return False
    for block in doc.blocks:
        if (block.kind == "table") != (block.table is not None):
            return False
        if (block.kind == "figure") != (block.figure is not None):
            return False
        if block.kind == "heading" and block.level is None:
            return False
        if block.figure is not None and block.figure.image not in (None, *images):
            return False
        if block.caption is not None and block.caption not in known:
            return False
        if not known.issuperset(block.targets):
            return False
    return known.issuperset(x.block for x in doc.lost if x.block is not None)
