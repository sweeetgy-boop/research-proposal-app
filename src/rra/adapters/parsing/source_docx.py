"""DOCX → 중간 모양 (ADR 0135). 격리 자식 안에서만 돈다(`_source_worker`). XML 을 직접 읽는다.

제목은 스타일의 개요 수준, 번호는 `numbering.xml` 로 다시 센다. 지운 글(변경 추적)·필드 명령은 읽지
않는다.

쪽은 워드가 저장할 때 남긴 표시(`lastRenderedPageBreak`)를 세되, 그 수가 문서 정보의 쪽 수와
**정확히 맞을 때만** 적는다. 맞더라도 표시를 남기지 않는 프로그램의 파일로 보이거나(쪽 나눔이
표시보다 많다, 한 쪽이라는데 글이 많다) 표의 한 줄 안에서 쪽이 바뀌면 믿지 않는다 — 의심되면
모두 None.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from typing import Any

from rra.adapters.parsing._source_common import (
    MAX_DEPTH,
    Context,
    Opened,
    Package,
    Rejected,
    View,
    Weights,
    attr,
    integer,
    local,
    style_is_toc,
    style_level,
)
from rra.adapters.parsing._source_numbering import Level, Numbering, bullet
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
from rra.domain.rules.source_text import EQUATION_MARK, UNKNOWN_SYMBOL, symbol

_FORMATS = {
    "decimal": "digit",
    "decimalEnclosedCircle": "circled",
    "upperRoman": "roman",
    "lowerRoman": "roman_small",
    "upperLetter": "latin",
    "lowerLetter": "latin_small",
    "ganada": "syllable",
    "chosung": "jamo",
    "koreanDigital": "korean",
    "koreanCounting": "korean",
    "none": "none",
}
_OFF = ("0", "false", "off", "none")
MIN_PICTURE = 180_000  # 5 mm (EMU)
SPECK = 18_000  # 0.5 mm — 이보다 작은 것은 점·선이다
ONE_PAGE_CHARS = 2500  # 한 쪽짜리라는 말을 믿을 수 있는 글의 양
# 껍데기는 벗기고 안을 읽는다 — 처음 보는 껍데기도. 아래의 것만 읽지 않는다
_SKIP = frozenset(
    {"pPr", "rPr", "tblPr", "tblGrid", "trPr", "tcPr", "sdtPr", "sdtEndPr", "sectPr", "del",
     "moveFrom", "proofErr", "rt", "rubyPr"}
)  # fmt: skip
_DRAWN = frozenset({"wsp", "wgp", "wpc", "pic", "chart", "relIds", "blip"})
_SCRIPTS = {"superscript": "super", "subscript": "sub"}


@dataclass
class _Style:
    name: str = ""
    based: str = ""
    outline: int | None = None
    num: tuple[str, int] | None = None
    size: float | None = None
    bold: bool | None = None
    hidden: bool | None = None
    script: str | None = None
    font: str | None = None


@dataclass
class _Run:
    """문단을 훑는 동안 모으는 것."""

    texts: list[str] = field(default_factory=list)
    weights: Weights = field(default_factory=Weights)
    objects: list[RawItem] = field(default_factory=list)
    text_first: bool = True


def _child(node: Any, *path: str) -> Any:
    for name in path:
        if node is None:
            return None
        node = next((c for c in node if local(c.tag) == name), None)
    return node


def _val(node: Any, *path: str) -> str | None:
    found = _child(node, *path)
    return None if found is None else attr(found, "val")


def _on(node: Any, *path: str) -> bool | None:
    found = _child(node, *path)
    return None if found is None else attr(found, "val", "1") not in _OFF


class _Reader:
    def __init__(self, package: Package, ctx: Context, main: str):
        self.package, self.ctx, self.main = package, ctx, main
        self.folder = posixpath.dirname(main)
        self.links = self._relations()
        self.styles, self.default = self._styles()
        self.numberings, self.abstract = self._numberings()
        self.raw = RawSource()
        self.page = 1
        self.marks = self.breaks = 0  # 쪽이 바뀐 표시의 수, 파일이 시킨 쪽 나눔의 수
        self.doubtful = self.hidden = False
        self.chars = self.objects = 0
        self.restarted: set[tuple[str, int]] = set()
        self.fields: list[list[str]] = []  # 열린 필드의 명령
        self.at = self.offset = 0  # 지금 읽는 조각의 자리 — 각주가 어디에 달렸는지
        self.notes = {
            "footnote": self._notes("footnotes"),
            "endnote": self._notes("endnotes"),
        }
        self.noting = False  # 각주·머리말을 읽는 중

    def _part(self, name: str) -> Any:
        return self.package.xml(posixpath.join(self.folder, name))

    def _relations(self) -> dict[str, tuple[str, bool]]:
        """관계 id → (경로, 바깥을 가리키는가)."""
        name = f"_rels/{posixpath.basename(self.main)}.rels"
        root, out = self._part(name), {}
        for node in root if root is not None else ():
            target = attr(node, "Target")
            path = (
                target.lstrip("/")
                if target.startswith("/")
                else posixpath.normpath(posixpath.join(self.folder, target))
            )
            out[attr(node, "Id")] = (path, attr(node, "TargetMode") == "External")
        return out

    def _styles(self) -> tuple[dict[str, _Style], _Style]:
        root, out, default = self._part("styles.xml"), {}, _Style(size=10.0)
        for node in root if root is not None else ():
            if local(node.tag) == "docDefaults":
                size = _val(node, "rPrDefault", "rPr", "sz")
                default.size = integer(size, 20) / 2
            if local(node.tag) != "style":
                continue
            outline = _val(node, "pPr", "outlineLvl")
            size = _val(node, "rPr", "sz")
            num = _val(node, "pPr", "numPr", "numId")
            out[attr(node, "styleId")] = _Style(
                name=_val(node, "name") or "",
                based=_val(node, "basedOn") or "",
                outline=integer(outline) if outline is not None else None,
                num=(num, integer(_val(node, "pPr", "numPr", "ilvl"))) if num else None,
                size=integer(size) / 2 if size else None,
                bold=_on(node, "rPr", "b"),
                hidden=_on(node, "rPr", "vanish"),
                script=_val(node, "rPr", "vertAlign"),
                font=_font(_child(node, "rPr")),
            )
        return out, default

    def _inherit(self, style_id: str, name: str) -> Any:
        for _ in range(12):  # 돌아가는 사슬을 막는다
            style = self.styles.get(style_id)
            if style is None:
                return None
            if (found := getattr(style, name)) is not None:
                return found
            style_id = style.based
        return None

    def _numberings(self) -> tuple[dict[str, str], dict[str, Numbering]]:
        root = self._part("numbering.xml")
        nums, abstract = {}, {}
        self.starts: dict[tuple[str, int], int] = {}  # (번호, 단계) → 다시 시작하는 수
        for node in root if root is not None else ():
            if local(node.tag) == "abstractNum":
                shapes = Numbering()
                for level in node:
                    if local(level.tag) != "lvl":
                        continue
                    style, text = _val(level, "numFmt") or "decimal", _val(level, "lvlText") or ""
                    if style == "bullet":
                        shapes.levels[integer(attr(level, "ilvl"))] = Level(bullet(text), "bullet")
                    else:
                        shapes.levels[integer(attr(level, "ilvl"))] = Level(
                            text, _FORMATS.get(style, "digit"), integer(_val(level, "start"), 1)
                        )
                abstract[attr(node, "abstractNumId")] = shapes
            elif local(node.tag) == "num":
                nums[attr(node, "numId")] = _val(node, "abstractNumId") or ""
                for level in node:
                    start = _val(level, "startOverride")
                    if start is not None:
                        key = attr(node, "numId"), integer(attr(level, "ilvl"))
                        self.starts[key] = integer(start, 1)
        return nums, abstract

    def _notes(self, name: str) -> dict[str, Any]:
        root, out = self._part(f"{name}.xml"), {}
        for node in root if root is not None else ():
            if attr(node, "type") not in ("separator", "continuationSeparator"):
                out[attr(node, "id")] = node
        return out

    def _aside(self, node: Any, depth: int) -> tuple[str, list[RawItem]]:
        """각주·머리말의 글을 본문과 같은 읽기로 — (글, 그 안의 그림). 쪽과 필드는 본문의 것을
        그대로 둔다."""
        if depth >= MAX_DEPTH or self.noting:
            self.ctx.truncated = True
            return "", []
        kept = self.page, self.marks, self.breaks, self.doubtful, self.at, self.offset
        kept_text = self.hidden, self.fields, self.chars, self.objects
        self.fields, self.noting = [], True
        items = self.blocks(node, depth + 1, False)
        self.page, self.marks, self.breaks, self.doubtful, self.at, self.offset = kept
        self.hidden, self.fields, self.chars, self.objects = kept_text
        self.noting = False
        texts: list[str] = []
        figures: list[RawItem] = []
        _flatten(items, texts, figures)
        return " ".join(texts), figures

    # ── 문서 ───────────────────────────────────────────────
    def read(self) -> RawSource:
        root = self.package.xml(self.main)
        body = _child(root, "body")
        if body is None:
            raise Rejected("damaged")
        self.raw.items = self.blocks(body, 0, False)
        self._margins()
        self._pages()
        self.raw.truncated = self.ctx.truncated
        return self.raw

    def _pages(self) -> None:
        info = self.package.xml("docProps/app.xml")
        stated = _child(info, "Pages")
        count = integer(stated.text) if stated is not None else 0
        if count and count == self.page and not self.ctx.truncated and not self._doubted():
            self.raw.page_count = count
            return
        for item in self.raw.items:
            _forget(item)
        for note in self.raw.asides:
            note.page = None

    def _doubted(self) -> bool:
        """쪽 수가 맞아도 믿기 어려운가."""
        if self.doubtful or self.breaks > self.marks:
            return True
        return self.marks == 0 and (self.chars > ONE_PAGE_CHARS or self.objects > 3)

    def _margins(self) -> None:
        for path, outside in self.links.values():
            kind = re.match(r"(header|footer)\d*\.xml$", posixpath.basename(path))
            if outside or kind is None:
                continue
            root = self.package.xml(path)
            text = self._aside(root, 0)[0] if root is not None else ""
            if text.strip():
                self.raw.asides.append(RawAside(kind=kind.group(1), text=text))

    def blocks(self, node: Any, depth: int, toc: bool) -> list[RawItem]:
        out: list[RawItem] = []
        for child in node:
            if self.ctx.truncated:
                break
            tag = local(child.tag)
            if depth == 0:
                self.at = self.offset + len(out)
            if tag == "p":
                out.extend(self.para(child, depth, toc))
            elif tag == "tbl":
                out.append(self.table(child, depth))
            elif tag == "sdt":
                gallery = _val(child, "sdtPr", "docPartObj", "docPartGallery") or ""
                inner = _child(child, "sdtContent")
                if inner is not None:
                    inside = toc or "table of" in gallery.lower()
                    out.extend(self._inner(inner, depth, inside, len(out)))
            elif tag == "AlternateContent":
                out.extend(self._inner(_branch(child), depth, toc, len(out)))
            elif tag == "altChunk":
                self.raw.note("embedded_part")
            elif tag == "sectPr":
                self.breaks += _new_page(child) if depth == 0 and node[-1] is not child else 0
            elif tag not in _SKIP:
                out.extend(self._inner(child, depth, toc, len(out)))
        return out

    def _inner(self, node: Any, depth: int, toc: bool, before: int) -> list[RawItem]:
        """껍데기를 벗기고 그 안을 같은 높이로 읽는다."""
        self.offset += before
        out = self.blocks(node, depth, toc)
        self.offset -= before
        return out

    def table(self, node: Any, depth: int) -> RawTable:
        table = RawTable(key=self.ctx.key(), page=self._first_page(node, self.page))
        self.objects += 1
        if depth >= MAX_DEPTH:
            self.ctx.truncated = True
            return table
        open_cells: dict[int, RawCell] = {}  # 열 → 아래로 이어지는 칸
        rows = [tr for tr in _through(node) if local(tr.tag) == "tr"]
        table.rows = len(rows)
        for r, tr in enumerate(rows):
            if sum(local(n.tag) == "lastRenderedPageBreak" for n in tr.iter()) > 1:
                self.doubtful = True  # 칸마다 표시가 있다 — 한 번 바뀐 것을 여러 번 센다
            col = integer(_val(tr, "trPr", "gridBefore"))
            for tc in (x for x in _through(tr) if local(x.tag) == "tc"):
                if not self.ctx.cell():
                    return table
                span = max(1, integer(_val(tc, "tcPr", "gridSpan"), 1))
                merge = _child(tc, "tcPr", "vMerge")
                items = self.blocks(tc, depth + 1, False)
                above = open_cells.get(col)
                if merge is not None and attr(merge, "val", "continue") != "restart" and above:
                    above.row_span = r - above.row + 1
                    if any(not isinstance(i, RawPara) or i.text.strip() for i in items):
                        self.raw.note("hidden_text")  # 합친 칸에 가려진 글
                else:
                    cell = RawCell(r, col, 1, span, items)
                    table.cells.append(cell)
                    if merge is not None:
                        open_cells[col] = cell
                    else:
                        open_cells.pop(col, None)
                col += span
        table.page_end = self.page
        return table

    # ── 문단 ───────────────────────────────────────────────
    def para(self, node: Any, depth: int, toc: bool) -> list[RawItem]:
        props = _child(node, "pPr")
        style_id = _val(props, "pStyle") or ""
        start = self.page
        run = _Run()
        base = (
            self._inherit(style_id, "size") or self.default.size,
            bool(self._inherit(style_id, "bold")),
        )
        if _on(props, "pageBreakBefore"):
            self.breaks += 1
        if (section := _child(props, "sectPr")) is not None:
            self.breaks += _new_page(section)
        self.hidden = bool(self._inherit(style_id, "hidden"))
        in_toc = toc or any("TOC" in "".join(f) for f in self.fields)
        self._walk(node, run, base, depth)
        in_toc = in_toc or any("TOC" in "".join(f) for f in self.fields)
        text, doubts = source_lines.settle("".join(run.texts))
        if doubts:
            self.raw.note("split_number", count=doubts)
        text = self.ctx.take(text)
        self.chars += len(text)
        marker = self._marker(props, style_id)  # 빈 문단도 번호를 쓴다
        own: list[RawItem] = []
        if text.strip():
            name = self.styles.get(style_id, _Style()).name
            level, basis = self._level(props, style_id, name)
            own.append(
                RawPara(
                    text=text,
                    # 쪽 표시가 글보다 앞에 있으면 새 쪽에서 시작한 문단이다
                    page=self._first_page(node, start),
                    page_end=self.page,
                    level=level,
                    basis=basis,
                    size=run.weights.size,
                    bold=run.weights.all_bold,
                    marker=marker,
                    toc=in_toc or style_is_toc(name),
                )
            )
        return own + run.objects if run.text_first else run.objects + own

    def _first_page(self, node: Any, start: int) -> int:
        page = start
        for part in node.iter():
            tag = local(part.tag)
            if tag == "lastRenderedPageBreak":
                page += 1
            elif tag in ("drawing", "pict", "object") or (tag == "t" and (part.text or "").strip()):
                return page
        return page

    def _level(self, props: Any, style_id: str, name: str) -> tuple[int | None, Any]:
        outline = _val(props, "outlineLvl")
        if outline is not None and integer(outline, 9) < 9:
            return integer(outline) + 1, "outline"
        inherited = self._inherit(style_id, "outline")
        if inherited is not None and inherited < 9:
            return inherited + 1, "style"
        level = style_level(name, style_id)
        return level, "style" if level is not None else None

    def _marker(self, props: Any, style_id: str) -> str:
        num, level = _val(props, "numPr", "numId"), integer(_val(props, "numPr", "ilvl"))
        if num is None:
            inherited = self._inherit(style_id, "num")
            if inherited is None:
                return ""
            num, level = inherited
        shapes = self.abstract.get(self.numberings.get(num, ""))
        if shapes is None or num == "0":
            return ""
        shape = shapes.levels.get(level)
        key = num, level
        if key in self.starts and key not in self.restarted:
            self.restarted.add(key)
            shapes.counts[level] = self.starts[key] - 1
        return shape.text if shape is not None and shape.style == "bullet" else shapes.next(level)

    def _walk(self, node: Any, run: _Run, base: tuple[float | None, bool], depth: int) -> None:
        for child in node:
            tag = local(child.tag)
            if tag == "r":
                self._run(child, run, base, depth)
            elif tag in ("oMath", "oMathPara"):
                self.raw.equations += 1
                run.texts.append(EQUATION_MARK)
            elif tag == "AlternateContent":
                self._walk(_branch(child), run, base, depth)
            elif tag in ("del", "moveFrom"):
                run.texts.append(source_lines.GONE)
            elif tag not in _SKIP:
                self._walk(child, run, base, depth)

    def _run(self, node: Any, run: _Run, base: tuple[float | None, bool], depth: int) -> None:
        size = _val(node, "rPr", "sz")
        bold = _on(node, "rPr", "b")
        look = (integer(size) / 2 if size else base[0], base[1] if bold is None else bold)
        style = _val(node, "rPr", "rStyle") or ""
        hidden = _on(node, "rPr", "vanish")
        if hidden is None:
            hidden = self._inherit(style, "hidden")
        if self.hidden if hidden is None else hidden:
            if any((t.text or "").strip() for t in node if local(t.tag) == "t"):
                self.raw.note("hidden_text")
                run.texts.append(source_lines.GONE)
            return
        script = _SCRIPTS.get(
            _val(node, "rPr", "vertAlign") or self._inherit(style, "script") or "", ""
        )
        raised = integer(_val(node, "rPr", "position")) / 2
        if raised and not script:  # 첨자 대신 글자를 올리거나 내려 적은 것
            script, sure = _placed(look[0], raised, run.weights.size or base[0])
            if not sure:
                run.texts.append(source_lines.GONE)
        font = _font(_child(node, "rPr")) or self._inherit(style, "font") or ""
        for child in node:
            tag = local(child.tag)
            if tag == "fldChar":
                kind = attr(child, "fldCharType")
                if kind == "begin":
                    self.fields.append([])
                elif kind == "end" and self.fields:
                    self.fields.pop()
            elif tag == "instrText":
                if self.fields:
                    self.fields[-1].append(child.text or "")
            elif tag == "lastRenderedPageBreak":
                self.page += 1
                self.marks += 1
            elif tag == "ruby":  # 읽는 법을 위에 단 글 — 아래의 본디 글만
                inner = _child(child, "rubyBase")
                if inner is not None:
                    self._walk(inner, run, look, depth)
            elif tag in ("footnoteReference", "endnoteReference"):
                kind = tag[:-9]
                run.texts.append(source_lines.GONE)
                note = self.notes[kind].get(attr(child, "id"))
                if note is not None:
                    at = self.at
                    text, figures = self._aside(note, depth)
                    run.objects.extend(figures)
                    if text.strip():
                        self.raw.asides.append(
                            RawAside(kind=kind, text=text, page=self.page, near=at)
                        )
            else:
                if tag == "br" and attr(child, "type") == "page":
                    self.breaks += 1
                text = _plain(child, tag, font)
                if text:
                    before = any(t.strip() for t in run.texts)
                    text = source_script.write(text, script, before)  # type: ignore[arg-type]
                    run.texts.append(text)
                    run.weights.add(text, *look)
                elif tag in ("drawing", "pict", "object", "AlternateContent"):
                    found = self._objects(child, tag, depth)
                    for item in found:
                        if isinstance(item, RawFigure):
                            item.page = None if _floats(child) else self.page
                    self.objects += len(found)
                    if found and not run.objects:
                        run.text_first = bool("".join(run.texts).strip())
                    run.objects.extend(found)
                    run.texts.append(source_lines.SEEN)

    # ── 그림·글상자 ────────────────────────────────────────
    def _objects(self, node: Any, tag: str, depth: int) -> list[RawItem]:
        if depth >= MAX_DEPTH:
            self.ctx.truncated = True
            return []
        if tag == "AlternateContent":  # 같은 것을 두 가지로 적은 것 — 첫 갈래만
            out: list[RawItem] = []
            for child in _branch(node):
                out.extend(self._objects(child, local(child.tag), depth))
            return out
        texts = [n for n in _shapes(node) if local(n.tag) == "txbxContent"]
        inside = [item for t in texts for item in self.blocks(t, depth + 1, False)]
        extent = next((n for n in node.iter() if local(n.tag) == "extent"), None)
        if extent is not None:
            sides = integer(attr(extent, "cx")), integer(attr(extent, "cy"))
            if 0 < min(sides) < MIN_PICTURE:
                if min(sides) >= SPECK and any(local(n.tag) == "blip" for n in _shapes(node)):
                    self.raw.note("small_pictures")
                return inside
        pictures = [n for n in _shapes(node) if local(n.tag) in ("blipFill", "imagedata", "blip")]
        filled = {id(c) for n in pictures if local(n.tag) == "blipFill" for c in n}
        pictures = [n for n in pictures if id(n) not in filled]
        self.turns = {}
        for shape in _shapes(node):
            fill, frame = _child(shape, "blipFill"), _child(shape, "spPr", "xfrm")
            if fill is not None and frame is not None:
                self.turns[id(fill)] = round(integer(attr(frame, "rot")) / 60_000)
        if pictures and tag != "object":  # 글상자의 글이 먼저 — 그림 바로 뒤에 그 제목이 온다
            return [*inside, *(self._picture(n) for n in pictures)]
        tags = {local(n.tag) for n in _shapes(node)}
        if "chart" in tags:
            lost = "chart"
        elif tag == "object" or "OLEObject" in tags:
            lost = "embedded_object"
        elif tags & {"wgp", "wpc", "relIds", "group"}:
            lost = "drawing"
        else:
            return inside  # 선·도형 하나 — 장식
        return [*inside, RawFigure(key=self.ctx.key(), lost=lost)]

    def _picture(self, node: Any) -> RawFigure:
        view = View()
        if local(node.tag) == "blipFill":
            crop = _child(node, "srcRect")
            sides = [integer(attr(crop, side)) / 100_000 for side in ("l", "t", "r", "b")]
            view = View(sides[0], sides[1], 1 - sides[2], 1 - sides[3], self.turns.get(id(node), 0))
            node = _child(node, "blip")
        ref = attr(node, "embed") or attr(node, "id")
        path, outside = self.links.get(ref, ("", True))
        if outside:
            return RawFigure(key=self.ctx.key(), lost="linked")
        return RawFigure(key=self.ctx.key(), image=view.name(path))


def _shapes(node: Any) -> list[Any]:
    """그림 개체의 부품을 차례대로 — 글상자의 글 안으로는 들어가지 않는다(그 글과 함께 읽는다)."""
    out, stack = [], [node]
    while stack:
        part = stack.pop()
        out.append(part)
        if local(part.tag) != "txbxContent":
            stack.extend(reversed(part))
    return out


def _branch(node: Any) -> Any:
    """`AlternateContent` 는 같은 것을 두 가지로 적은 것이다 — 첫 갈래만, 비었으면 다음 갈래."""
    kinds = ("t", "drawing", "pict", "object", "tbl", "oMath", "sym", "tab", "br")
    for branch in node:
        if any(local(n.tag) in kinds or local(n.tag) in _DRAWN for n in branch.iter()):
            return branch
    return next(iter(node), ())


def _placed(size: float | None, raised: float, main: float | None) -> tuple[Any, bool]:
    """올리거나 내려 적은 글 → (첨자, 확실한가)."""
    if not size or not main:
        return "", False
    script = source_script.by_place(size, -raised, main, 0.0)
    if not script and abs(raised) >= 0.3 * main:
        script = "super" if raised > 0 else "sub"  # 크기는 그대로 두고 높이만 바꾼 것
    return script, bool(script) or abs(raised) < 0.1 * main


def _flatten(items: list[RawItem], texts: list[str], figures: list[RawItem]) -> None:
    for item in items:
        if isinstance(item, RawPara):
            texts.append(f"{item.marker} {item.text}".strip())
        elif isinstance(item, RawTable):
            for cell in item.cells:
                _flatten(cell.items, texts, figures)
        else:
            figures.append(item)


def _floats(node: Any) -> bool:
    """글과 따로 떠 있는 개체 — 글이 있는 쪽에 있다고 할 수 없다."""
    return any(local(n.tag) == "anchor" for n in _shapes(node))


def _new_page(section: Any) -> int:
    return int((_val(section, "type") or "nextPage") != "continuous")


def _font(props: Any) -> str | None:
    fonts = _child(props, "rFonts")
    return (attr(fonts, "ascii") or attr(fonts, "hAnsi") or None) if fonts is not None else None


def _through(node: Any) -> list[Any]:
    """표·줄의 자식 — 내용 컨트롤과 변경 추적 껍데기를 벗긴다. 지운 줄은 뺀다."""
    out = []
    for child in node:
        tag = local(child.tag)
        if tag == "sdt":
            inner = _child(child, "sdtContent")
            out.extend(_through(inner) if inner is not None else [])
        elif tag in ("tr", "tc"):
            if _child(child, "trPr", "del") is None:
                out.append(child)
        elif tag not in _SKIP:
            out.extend(_through(child))
        else:
            out.append(child)
    return out


def _plain(node: Any, tag: str, font: str) -> str:
    if tag == "t":
        text = node.text or ""
        if any("\uf000" <= ch <= "\uf0ff" for ch in text):  # 기호 글꼴로 적은 글자
            text = "".join(
                (symbol(ord(ch), font) or ch) if "\uf000" <= ch <= "\uf0ff" else ch for ch in text
            )
        return text
    if tag in ("tab", "ptab"):
        return " "
    if tag == "br":
        return "\n"  # 쪽·단 나눔도 — 앞뒤의 글이 붙지 않게
    if tag == "cr":
        return "\n"
    if tag == "noBreakHyphen":
        return "-"
    if tag == "sym":
        code = attr(node, "char")
        known = re.fullmatch(r"[0-9A-Fa-f]{1,6}", code)
        return (symbol(int(code, 16), attr(node, "font")) if known else None) or UNKNOWN_SYMBOL
    return ""


def _forget(item: RawItem) -> None:
    item.page = None
    if isinstance(item, (RawPara, RawTable)):
        item.page_end = None
    if isinstance(item, RawTable):
        for cell in item.cells:
            for inner in cell.items:
                _forget(inner)


def read(data: bytes, ctx: Context) -> Opened:
    package = Package(data, ctx)
    root = package.xml("_rels/.rels")
    main = next(
        (
            attr(n, "Target").lstrip("/")
            for n in (root if root is not None else ())
            if attr(n, "Type").endswith("/officeDocument")
        ),
        "word/document.xml",
    )
    if main not in package.names:
        raise Rejected("damaged")
    return Opened(_Reader(package, ctx, main).read(), package.image)
