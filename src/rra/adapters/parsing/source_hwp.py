"""HWP 5.0(OLE) → 중간 모양 (ADR 0135). 격리 자식 안에서만 돈다(`_source_worker`). olefile 만 쓴다.

`DocInfo` 에서 글자·문단 모양, 스타일, 번호 모양, 그림 목록을, `BodyText/Section*` 에서 문단·표·
그림을 읽는다. 레코드는 단계(level)로 겹친다 — 문단 머리(66) 아래에 글(67)·줄 배치(69)·컨트롤
머리(71)가 한 단계 깊게 오고, 표·그림·각주의 속 문단은 그 컨트롤 아래에 온다. 쪽 수는 문서 요약
정보에 적힌 값과 **맞을 때만** 믿는다.
"""

from __future__ import annotations

import io
import re
import struct
import zlib
from dataclasses import dataclass, field
from typing import Any

from rra.adapters.parsing._source_common import (
    MAX_DEPTH,
    Context,
    Lost,
    Opened,
    Rejected,
    Weights,
    style_is_toc,
    style_level,
)
from rra.adapters.parsing._source_han import MOVED, HanObject, HanPara, Line, emit, lay_out
from rra.adapters.parsing._source_numbering import Level, Numbering, bullet
from rra.adapters.sources.alio.extract import hwp as base
from rra.domain.models.source_raw import (
    RawAside,
    RawCell,
    RawFigure,
    RawItem,
    RawPara,
    RawSource,
    RawTable,
)
from rra.domain.rules import source_lines, source_script
from rra.domain.rules.source_text import EQUATION_MARK

BIN_DATA, CHAR_SHAPE, NUMBERING, BULLET, PARA_SHAPE, STYLE = 18, 21, 23, 24, 25, 26
PARA, TEXT, CHARS, LINES, CTRL, LIST, PAGE_DEF = 66, 67, 68, 69, 71, 72, 73
SHAPE, TABLE, PICTURE = 76, 77, 85
TRACK_CHANGE = 96  # DocInfo 에 있으면 변경 추적이 남아 있다
SPECK = 142  # 0.5 mm — 이보다 작은 것은 점·선이다
MIN_PICTURE = 1417  # 5 mm (HWPUNIT)
_FORMATS = {
    0: "digit",
    1: "circled",
    2: "roman",
    3: "roman_small",
    4: "latin",
    5: "latin_small",
    8: "syllable",
    10: "jamo",
    12: "korean",
    13: "hanja",
}
_EXTENDED = frozenset({1, 2, 3, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23})  # 컨트롤 머리가 따로 있다
_NOTES = {"fn  ": "footnote", "en  ": "endnote", "head": "header", "foot": "footer"}


def _u16(data: bytes, at: int, default: int = 0) -> int:
    return struct.unpack_from("<H", data, at)[0] if len(data) >= at + 2 else default


def _u32(data: bytes, at: int, default: int = 0) -> int:
    return struct.unpack_from("<I", data, at)[0] if len(data) >= at + 4 else default


def _i32(data: bytes, at: int, default: int = 0) -> int:
    return struct.unpack_from("<i", data, at)[0] if len(data) >= at + 4 else default


def _wide(data: bytes, at: int) -> tuple[str, int]:
    """(길이 u16 + UTF-16 글, 다음 자리)."""
    end = at + 2 + _u16(data, at) * 2
    return data[at + 2 : end].decode("utf-16-le", "replace"), end


@dataclass(slots=True)
class Node:
    tag: int
    data: bytes
    children: list[Node] = field(default_factory=list)


def tree(body: bytes) -> list[Node]:
    """레코드 열 → 단계로 겹친 나무."""
    roots: list[Node] = []
    stack: list[tuple[int, Node]] = []
    for tag, level, payload in base.records(body):
        node = Node(tag, payload)
        while stack and stack[-1][0] >= level:
            stack.pop()
        (stack[-1][1].children if stack else roots).append(node)
        stack.append((level, node))
    return roots


def whole(body: bytes) -> bool:
    """레코드가 끝까지 맞아떨어지는가. 길이가 틀렸거나 잘렸으면 뒤를 읽지 못한 것이다."""
    at = 0
    while at + 4 <= len(body):
        size = _u32(body, at) >> 20
        at += 4
        if size == 0xFFF:
            if at + 4 > len(body):
                return False
            size = _u32(body, at)
            at += 4
        at += size
    return at == len(body) or (at < len(body) and not any(body[at:]))


def finished(raw: bytes) -> bool:
    """압축이 끝까지 풀리는가."""
    d = zlib.decompressobj(-15)
    d.decompress(raw)
    return d.eof


@dataclass(slots=True)
class _Shape:
    kind: int = 0  # 0 없음 · 1 개요 · 2 번호 · 3 글머리표
    level: int = 0
    ref: int = 0


@dataclass
class _Info:
    # 크기·굵게·첨자·글자를 올리거나 내려 적었는가
    chars: list[tuple[float | None, bool, str, bool]] = field(default_factory=list)
    tracked: bool = False
    paras: list[_Shape] = field(default_factory=list)
    styles: list[tuple[str, str]] = field(default_factory=list)
    numberings: list[Numbering] = field(default_factory=list)
    bullets: list[str] = field(default_factory=list)
    binaries: list[tuple[str, bool]] = field(default_factory=list)  # (스트림 이름, 압축)


def _info(body: bytes, compressed: bool) -> _Info:
    out = _Info()
    for tag, _level, data in base.records(body):
        if tag == CHAR_SHAPE:
            size = _i32(data, 42)
            flags = _u32(data, 46)
            script = "super" if flags >> 15 & 1 else "sub" if flags >> 16 & 1 else ""
            up = struct.unpack_from("<b", data, 36)[0] if len(data) > 36 else 0  # 영문·수의 자리
            moved = not script and abs(up) >= MOVED
            out.chars.append((size / 100 if size > 0 else None, bool(flags & 2), script, moved))
        elif tag == TRACK_CHANGE:
            out.tracked = True
        elif tag == PARA_SHAPE:
            flags = _u32(data, 0)
            out.paras.append(_Shape((flags >> 23) & 3, (flags >> 25) & 7, _u16(data, 30)))
        elif tag == STYLE:
            name, at = _wide(data, 0)
            out.styles.append((name, _wide(data, at)[0]))
        elif tag == NUMBERING:
            out.numberings.append(_numbering(data))
        elif tag == BULLET:
            out.bullets.append(bullet(chr(_u16(data, 12, 0x2022) or 0x2022)))
        elif tag == BIN_DATA:
            flags = _u16(data, 0)
            name = ""
            if flags & 0xF == 1:  # 파일 안에 든 그림
                name = f"BIN{_u16(data, 2):04X}.{_wide(data, 4)[0]}"
            packed = {1: True, 2: False}.get((flags >> 4) & 3, compressed)
            out.binaries.append((name, packed))
    return out


def _numbering(data: bytes) -> Numbering:
    """번호 모양 — 일곱 단계의 (속성 12바이트, 틀), 그 뒤에 시작 번호."""
    levels, at = {}, 0
    for n in range(7):
        if at + 14 > len(data):
            break
        style = _FORMATS.get((_u32(data, at) >> 5) & 0xF, "digit")
        text, at = _wide(data, at + 12)
        path = ".".join(f"%{k}" for k in range(1, n + 2))
        text = text.replace("%", "").replace("^n", path).replace("^N", f"{path}.")
        levels[n] = Level(re.sub(r"\^(\d)", r"%\1", text), style, 1)
    at += 2
    for n in range(7):  # 단계마다의 시작 번호 (5.0.2.5 부터)
        if at + 4 <= len(data) and n in levels:
            levels[n].start = max(1, _u32(data, at))
        at += 4
    return Numbering(levels)


@dataclass(slots=True)
class _Token:
    text: str = ""
    control: bool = False  # 컨트롤 머리가 따로 있는 글자
    at: int = 0


def _tokens(data: bytes) -> tuple[list[_Token], int]:
    """글 레코드 → 글 토막과 컨트롤 자리, 글자 수(컨트롤은 8)."""
    count = len(data) // 2
    units = struct.unpack(f"<{count}H", data[: count * 2])
    out: list[_Token] = []
    i = start = 0

    def flush(end: int) -> None:
        if end > start:
            raw = data[start * 2 : end * 2].decode("utf-16-le", "replace")
            out.append(_Token(raw.replace("\ufffd", ""), at=start))

    while i < count:
        c = units[i]
        if c >= 32:
            i += 1
            continue
        flush(i)
        if c == 10:
            out.append(_Token("\n", at=i))
            i += 1
        elif c in (13, 0) or 24 <= c <= 31:
            if c >= 30:
                out.append(_Token(" ", at=i))
            elif c == 24:
                out.append(_Token("-", at=i))
            i += 1
        else:
            if c in _EXTENDED:
                out.append(_Token(control=True, at=i))
            elif c == 9:
                out.append(_Token(" ", at=i))
            i += 8
        start = i
    flush(count)
    return out, count


class _Reader:
    def __init__(self, ole: Any, ctx: Context, compressed: bool):
        self.ole, self.ctx, self.compressed = ole, ctx, compressed
        self.info = _info(self._stream(["DocInfo"], ctx.max_xml, compressed), compressed)
        self.raw = RawSource()
        self.notes: list[tuple[int, RawAside]] = []
        self.at = 0
        self.outline = 0
        self.setup = (0, 1)  # (본문 높이, 단 수)

    def _stream(self, entry: list[str], cap: int, packed: bool) -> bytes:
        with self.ole.openstream(entry) as stream:
            raw = stream.read(cap + 1)
        if len(raw) > cap:
            raise Rejected("too_large")
        return base.inflate(raw, cap) if packed else raw

    def image(self, name: str) -> bytes:
        number = int(name)
        if not 1 <= number <= len(self.info.binaries):
            raise Lost("linked")
        stream, packed = self.info.binaries[number - 1]
        # 확장자의 대소문자가 목록과 다를 수 있다
        found = next(
            (
                e
                for e in self.ole.listdir(streams=True, storages=False)
                if len(e) == 2 and e[0] == "BinData" and stream and e[1].lower() == stream.lower()
            ),
            None,
        )
        if found is None:
            raise Lost("linked")
        try:
            return self._stream(found, self.ctx.max_image, packed)
        except (Rejected, base.SectionTooLarge):
            raise Lost("too_large") from None
        except (OSError, zlib.error):
            raise Lost("damaged") from None

    def read(self) -> RawSource:
        paras: list[HanPara] = []
        if self.info.tracked:
            self.raw.note("tracked_changes")
        for entry in base._section_entries(self.ole)[: base.MAX_SECTIONS]:
            first = True
            self.setup = (0, 1)
            body = self._stream(entry, self.ctx.max_xml, self.compressed)
            if not whole(body) or not self._finished(entry):
                self.raw.note("damaged_part")
            for node in tree(body):
                if node.tag != PARA or self.ctx.truncated:
                    continue
                self.at = len(paras)
                para = self.para(node, 0)
                para.starts_section = first
                para.body_height, para.columns = self.setup
                first = False
                paras.append(para)
        self.raw.items, total, starts = lay_out(paras)
        if total is None or total != self._stated_pages() or self.ctx.truncated:
            total = None
            for item in self.raw.items:
                _forget(item)
        self.raw.page_count = total
        for at, note in self.notes:
            note.near = starts[at]
            self.raw.asides.append(note)
        self.raw.truncated = self.ctx.truncated
        return self.raw

    def _finished(self, entry: list[str]) -> bool:
        if not self.compressed:
            return True
        with self.ole.openstream(entry) as stream:
            return finished(stream.read())

    def _stated_pages(self) -> int | None:
        """문서 요약 정보에 적힌 쪽 수 (한/글이 저장할 때 적는다)."""
        name = "\x05HwpSummaryInformation"
        if not self.ole.exists(name):
            return None
        try:
            found = self.ole.getproperties(name).get(14)
        except Exception:  # noqa: BLE001 — 요약 정보가 깨져도 본문은 읽는다
            return None
        return found if isinstance(found, int) and found > 0 else None

    # ── 문단 ───────────────────────────────────────────────
    def para(self, node: Node, depth: int) -> HanPara:
        out = HanPara(breaks_page=bool(node.data[11] & 4) if len(node.data) > 11 else False)
        text = next((c.data for c in node.children if c.tag == TEXT), b"")
        shapes = next((c.data for c in node.children if c.tag == CHARS), b"")
        lines = next((c.data for c in node.children if c.tag == LINES), b"")
        controls = iter([c for c in node.children if c.tag == CTRL])
        tokens, out.units = _tokens(text)
        if text and out.units < _u32(node.data, 0) & 0x7FFFFFFF:
            self.raw.note("damaged_part")  # 적힌 글자 수보다 글이 짧다
        spans = [(_u32(shapes, k), _u32(shapes, k + 4)) for k in range(0, len(shapes) - 7, 8)]
        weights, texts = Weights(), []
        for token in tokens:
            if token.control:
                control = next(controls, None)
                added = self._control(control, out, texts, depth) if control else ""
            else:
                added = token.text
            if added:
                texts.append(self._weigh(added, token.at, spans, weights, texts))
        for control in controls:  # 글 레코드 없이 온 컨트롤
            self._control(control, out, texts, depth)
        joined, doubts = source_lines.settle("".join(texts))
        if doubts:
            self.raw.note("split_number", count=doubts)
        out.text = self.ctx.take(joined)
        out.size, out.bold = weights.size, weights.all_bold
        for k in range(0, len(lines) - 35, 36):
            out.lines.append(
                Line(_u32(lines, k), _i32(lines, k + 4), _i32(lines, k + 8), _i32(lines, k + 28))
            )
        self._shape(node, out)
        return out

    def _weigh(
        self,
        text: str,
        at: int,
        spans: list[tuple[int, int]],
        weights: Weights,
        texts: list[str],
    ) -> str:
        """글 토막을 글자 모양이 바뀌는 자리에서 나눠 세고, 첨자를 글로 바꿔 돌려준다."""
        bounds = [*spans, (1 << 31, 0)]
        out, before = [], any(t.strip() for t in texts)
        out.append(text[: max(0, spans[0][0] - at)] if spans else text)
        for (start, shape), (end, _) in zip(bounds, bounds[1:], strict=False):
            part = text[max(0, start - at) : max(0, end - at)]
            if part:
                known = shape < len(self.info.chars)
                look = self.info.chars[shape] if known else (None, False, "", False)
                size, bold, script, moved = look
                weights.add(part, size, bold)
                part = source_script.write(part, script, before)  # type: ignore[arg-type]
                out.append(source_lines.GONE + part + source_lines.GONE if moved else part)
                before = before or bool(part.strip())
        return "".join(out)

    def _shape(self, node: Node, out: HanPara) -> None:
        ref, style = _u16(node.data, 8), node.data[10] if len(node.data) > 10 else 0
        shape = self.info.paras[ref] if ref < len(self.info.paras) else _Shape()
        names = self.info.styles[style] if style < len(self.info.styles) else ("", "")
        out.toc = style_is_toc(*names)
        if shape.kind == 1:
            out.level, out.basis = shape.level + 1, "outline"
            out.marker = self._number(self.outline, shape.level)
        elif shape.kind == 2:
            out.marker = self._number(shape.ref, shape.level)
        elif shape.kind == 3:
            known = 1 <= shape.ref <= len(self.info.bullets)
            out.marker = self.info.bullets[shape.ref - 1] if known else "•"
        if out.level is None and (level := style_level(*names)) is not None:
            out.level, out.basis = level, "style"

    def _number(self, ref: int, level: int) -> str:
        known = 1 <= ref <= len(self.info.numberings)
        return self.info.numberings[ref - 1].next(level) if known else ""

    # ── 컨트롤 ─────────────────────────────────────────────
    def _control(self, node: Node, out: HanPara, texts: list[str], depth: int) -> str:
        """컨트롤 하나 — 글로 바뀌는 것은 돌려주고, 표·그림은 문단에 단다."""
        kind = node.data[:4][::-1].decode("latin-1")
        if kind == "secd":
            self._section(node)
        elif kind == "cold":
            self.setup = (self.setup[0], max(self.setup[1], (_u16(node.data, 4) >> 2) & 0xFF))
        elif kind == "atno" and _u32(node.data, 4) & 0xF in (3, 4, 5):  # 그림·표·수식 번호
            return str(_u16(node.data, 8))
        elif kind == "eqed":
            self.raw.equations += 1
            return EQUATION_MARK
        elif kind in _NOTES and depth < MAX_DEPTH:
            paras = [self.para(p, depth + 1) for p in _inside(node.children)]
            text = " ".join(f"{p.marker} {p.text}".strip() for p in paras if p.text.strip())
            if kind in ("fn  ", "en  "):  # 각주에 든 그림은 본문의 그림으로
                found = [i for p in paras for o in p.objects for i in o.items]
                out.objects.extend([HanObject(found)] if found else [])
            if text.strip():
                self.notes.append((self.at, RawAside(kind=_NOTES[kind], text=text)))
            return source_lines.GONE
        elif kind in ("tbl ", "gso "):
            if depth >= MAX_DEPTH:
                self.ctx.truncated = True
                return ""
            made = self._table(node, depth) if kind == "tbl " else self._drawing(node, depth)
            if made is not None and made.items:
                if not out.objects:
                    out.text_first = bool("".join(texts).strip())
                out.objects.append(made)
            return source_lines.SEEN
        return ""

    def _section(self, node: Node) -> None:
        self.outline = _u16(node.data, 18)
        page = next((c.data for c in node.children if c.tag == PAGE_DEF), b"")
        if len(page) >= 40:
            wide, high = _u32(page, 0), _u32(page, 4)
            if _u32(page, 36) & 1:
                high = min(wide, high)
            body = high - sum(_u32(page, at) for at in (16, 20, 24, 28))
            self.setup = (max(0, body), self.setup[1])

    def _placed(
        self, node: Node, items: list[RawItem], key: int | None, caption: list[Node], depth: int
    ) -> HanObject:
        flags, height = _u32(node.data, 4), _u32(node.data, 20)
        if caption:
            side = _u32(caption[0].data, 8) & 3  # 0 왼쪽 · 1 오른쪽 · 2 위 · 3 아래
            figures = [i.key for i in items if isinstance(i, RawFigure)]
            target = key if key is not None else next(iter(figures), None)
            found = self._emit(_inside(caption), depth)
            for item in found:
                if isinstance(item, RawPara):
                    item.caption_of = target
            items = found + items if side == 2 else items + found
        return HanObject(items, height, bool(flags & 1))

    def _emit(self, paras: list[Node], depth: int) -> list[RawItem]:
        return [item for p in paras for item in emit(self.para(p, depth + 1))]

    def _table(self, node: Node, depth: int) -> HanObject:
        parts = node.children
        split = next((n for n, c in enumerate(parts) if c.tag == TABLE), len(parts))
        table = RawTable(key=self.ctx.key())
        if split < len(parts):
            table.rows = _u16(parts[split].data, 4)
        for head, *paras in _lists(parts[split + 1 :]):
            if not self.ctx.cell() or self.ctx.truncated:
                break
            table.cells.append(
                RawCell(
                    row=_u16(head.data, 10),
                    col=_u16(head.data, 8),
                    row_span=max(1, _u16(head.data, 14, 1)),
                    col_span=max(1, _u16(head.data, 12, 1)),
                    items=self._emit(_inside([head, *paras]), depth),
                )
            )
        return self._placed(node, [table], table.key, parts[:split], depth)

    def _drawing(self, node: Node, depth: int) -> HanObject | None:
        parts = node.children
        split = next((n for n, c in enumerate(parts) if c.tag == SHAPE), len(parts))
        shapes = parts[split:]
        wide, high = _u32(node.data, 16), _u32(node.data, 20)
        inner = _parts(shapes)
        pictures = [n for n in inner if n.tag == PICTURE]
        kinds = {n.data[:4][::-1].decode("latin-1") for n in inner if n.tag == SHAPE}
        # 묶음 안의 글상자도 — 글이 먼저, 그림이 뒤(그림 바로 뒤에 그 제목이 오게)
        items = self._emit([p for n in inner if n.tag == SHAPE for p in _inside(n.children)], depth)
        if pictures and not 0 < min(wide, high) < MIN_PICTURE:
            items += [self._picture(p) for p in pictures]
        elif pictures and min(wide, high) >= SPECK:
            self.raw.note("small_pictures")
        elif "$ole" in kinds:
            items.append(RawFigure(key=self.ctx.key(), lost="embedded_object"))
        elif "$con" in kinds and not pictures:
            items.append(RawFigure(key=self.ctx.key(), lost="drawing"))
        bare = [
            n
            for n in inner
            if n.tag == SHAPE
            and n.data[:4][::-1] not in (b"$con", b"$pic")
            and not any(c.tag == LIST for c in n.children)
        ]
        if "$con" in kinds and pictures and bare:
            self.raw.note("loose_shapes")
        if not items:
            return None  # 선·장식
        return self._placed(node, items, None, parts[:split], depth)

    def _picture(self, node: Node) -> RawFigure:
        if _i32(node.data, 44) > 0 or _i32(node.data, 48) > 0:  # 왼쪽·위를 잘라 넣었다
            self.raw.note("cropped_picture")
        return RawFigure(key=self.ctx.key(), image=str(_u16(node.data, 71)))


def _lists(nodes: list[Node]) -> list[list[Node]]:
    """[칸 머리, 문단…] 묶음. 칸의 문단은 칸 머리와 같은 단계로 뒤따르거나 그 아래에 온다."""
    out: list[list[Node]] = []
    for node in nodes:
        if node.tag == LIST:
            out.append([node])
        elif out:
            out[-1].append(node)
    return out


def _inside(nodes: list[Node]) -> list[Node]:
    """목록 머리(LIST_HEADER)와 나란하거나 그 아래에 있는 문단들."""
    out = []
    for node in nodes:
        if node.tag == PARA:
            out.append(node)
        elif node.tag == LIST:
            out.extend(c for c in node.children if c.tag == PARA)
    return out


def _parts(nodes: list[Node]) -> list[Node]:
    """그림 개체의 부품들 — 글상자의 문단 안으로는 들어가지 않는다(그 문단이 스스로 읽는다)."""
    out, stack = [], list(reversed(nodes))
    while stack:
        node = stack.pop()
        out.append(node)
        if node.tag not in (PARA, LIST):
            stack.extend(reversed(node.children))
    return out


def _forget(item: RawItem) -> None:
    item.page = None
    if isinstance(item, (RawPara, RawTable)):
        item.page_end = None
    if isinstance(item, RawTable):
        for cell in item.cells:
            for inner in cell.items:
                _forget(inner)


def read(data: bytes, ctx: Context) -> Opened:
    import olefile

    ole = olefile.OleFileIO(io.BytesIO(data))
    try:
        compressed = base._check_header(ole)
    except base.EncryptedDocument:
        raise Rejected("encrypted") from None
    except base.DistributionDocument:
        raise Rejected("distribution") from None
    if not ole.exists("DocInfo") or not base._section_entries(ole):
        raise Rejected("damaged")
    reader = _Reader(ole, ctx, compressed)
    return Opened(reader.read(), reader.image)
