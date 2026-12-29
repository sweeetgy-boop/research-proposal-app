"""DOCX → 중간 모양 (ADR 0135). 격리 자식 안에서만 돈다(`_source_worker`). XML 을 직접 읽는다.

제목은 스타일의 개요 수준, 번호는 `numbering.xml` 로 다시 센다. 지운 글(변경 추적)·필드 명령은 읽지
않는다. 쪽은 워드가 저장할 때 남긴 표시(`lastRenderedPageBreak`)를 세되, 그 수가 문서 정보의 쪽 수와
**정확히 맞을 때만** 적는다 — 하나라도 어긋나면 모두 None.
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
from rra.domain.rules.source_text import EQUATION_MARK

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


@dataclass
class _Style:
    name: str = ""
    based: str = ""
    outline: int | None = None
    num: tuple[str, int] | None = None
    size: float | None = None
    bold: bool | None = None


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
        self.fields: list[list[str]] = []  # 열린 필드의 명령
        self.at = self.offset = 0  # 지금 읽는 조각의 자리 — 각주가 어디에 달렸는지
        self.notes = {
            "footnote": self._notes("footnotes"),
            "endnote": self._notes("endnotes"),
        }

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
        return nums, abstract

    def _notes(self, name: str) -> dict[str, str]:
        root, out = self._part(f"{name}.xml"), {}
        for node in root if root is not None else ():
            if attr(node, "type") not in ("separator", "continuationSeparator"):
                out[attr(node, "id")] = " ".join(
                    "".join(t.text or "" for t in p.iter() if local(t.tag) == "t")
                    for p in node.iter()
                    if local(p.tag) == "p"
                )
        return out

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
        if count and count == self.page and not self.ctx.truncated:
            self.raw.page_count = count
            return
        for item in self.raw.items:
            _forget(item)
        for note in self.raw.asides:
            note.page = None

    def _margins(self) -> None:
        for path, outside in self.links.values():
            kind = re.match(r"(header|footer)\d*\.xml$", posixpath.basename(path))
            if outside or kind is None:
                continue
            root = self.package.xml(path)
            text = " ".join(
                t.text or ""
                for t in (root.iter() if root is not None else ())
                if local(t.tag) == "t"
            )
            if text.strip():
                self.raw.asides.append(RawAside(kind=kind.group(1), text=self.ctx.take(text)))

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
            elif tag in ("ins", "moveTo", "customXml", "smartTag"):
                out.extend(self._inner(child, depth, toc, len(out)))
        return out

    def _inner(self, node: Any, depth: int, toc: bool, before: int) -> list[RawItem]:
        """껍데기를 벗기고 그 안을 같은 높이로 읽는다."""
        self.offset += before
        out = self.blocks(node, depth, toc)
        self.offset -= before
        return out

    def table(self, node: Any, depth: int) -> RawTable:
        table = RawTable(key=self.ctx.key(), page=self.page)
        if depth >= MAX_DEPTH:
            self.ctx.truncated = True
            return table
        open_cells: dict[int, RawCell] = {}  # 열 → 아래로 이어지는 칸
        rows = [tr for tr in _through(node) if local(tr.tag) == "tr"]
        for r, tr in enumerate(rows):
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
        in_toc = toc or any("TOC" in "".join(f) for f in self.fields)
        self._walk(node, run, base, depth)
        in_toc = in_toc or any("TOC" in "".join(f) for f in self.fields)
        text = self.ctx.take("".join(run.texts))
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
        for item in run.objects:
            if isinstance(item, RawFigure):
                item.page = self.page
        return own + run.objects if run.text_first else run.objects + own

    def _first_page(self, node: Any, start: int) -> int:
        page = start
        for part in node.iter():
            tag = local(part.tag)
            if tag == "lastRenderedPageBreak":
                page += 1
            elif tag == "t" and (part.text or "").strip():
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
        return shape.text if shape is not None and shape.style == "bullet" else shapes.next(level)

    def _walk(self, node: Any, run: _Run, base: tuple[float | None, bool], depth: int) -> None:
        for child in node:
            tag = local(child.tag)
            if tag == "r":
                self._run(child, run, base, depth)
            elif tag in ("hyperlink", "ins", "smartTag", "moveTo", "fldSimple", "customXml"):
                self._walk(child, run, base, depth)
            elif tag == "sdt":
                inner = _child(child, "sdtContent")
                if inner is not None:
                    self._walk(inner, run, base, depth)
            elif tag in ("oMath", "oMathPara"):
                self.raw.equations += 1
                run.texts.append(EQUATION_MARK)

    def _run(self, node: Any, run: _Run, base: tuple[float | None, bool], depth: int) -> None:
        size = _val(node, "rPr", "sz")
        bold = _on(node, "rPr", "b")
        look = (integer(size) / 2 if size else base[0], base[1] if bold is None else bold)
        if _on(node, "rPr", "vanish"):
            return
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
            elif tag in ("footnoteReference", "endnoteReference"):
                kind = tag[:-9]
                if text := self.notes[kind].get(attr(child, "id"), "").strip():
                    self.raw.asides.append(
                        RawAside(kind=kind, text=text, page=self.page, near=self.at)
                    )
            else:
                text = _plain(child, tag)
                if text:
                    run.texts.append(text)
                    run.weights.add(text, *look)
                elif tag in ("drawing", "pict", "object", "AlternateContent"):
                    found = self._objects(child, tag, depth)
                    if found and not run.objects:
                        run.text_first = bool("".join(run.texts).strip())
                    run.objects.extend(found)

    # ── 그림·글상자 ────────────────────────────────────────
    def _objects(self, node: Any, tag: str, depth: int) -> list[RawItem]:
        if depth >= MAX_DEPTH:
            self.ctx.truncated = True
            return []
        if tag == "AlternateContent":  # 같은 것을 두 가지로 적은 것 — 첫 갈래만
            branch = next(iter(node), None)
            out: list[RawItem] = []
            for child in branch if branch is not None else ():
                out.extend(self._objects(child, local(child.tag), depth))
            return out
        texts = [n for n in node.iter() if local(n.tag) == "txbxContent"]
        if texts:  # 글상자 안의 그림은 그 글과 함께 읽는다
            return [item for t in texts for item in self.blocks(t, depth + 1, False)]
        extent = next((n for n in node.iter() if local(n.tag) == "extent"), None)
        if extent is not None:
            sides = integer(attr(extent, "cx")), integer(attr(extent, "cy"))
            if 0 < min(sides) < MIN_PICTURE:
                return []
        pictures = [n for n in node.iter() if local(n.tag) in ("blip", "imagedata")]
        if pictures and tag != "object":
            return [self._picture(n) for n in pictures]
        tags = {local(n.tag) for n in node.iter()}
        if "chart" in tags:
            lost = "chart"
        elif tag == "object" or "OLEObject" in tags:
            lost = "embedded_object"
        elif tags & {"wgp", "wpc", "relIds", "group"}:
            lost = "drawing"
        else:
            return []  # 선·도형 하나 — 장식
        return [RawFigure(key=self.ctx.key(), lost=lost)]

    def _picture(self, node: Any) -> RawFigure:
        ref = attr(node, "embed") or attr(node, "id")
        path, outside = self.links.get(ref, ("", True))
        if outside:
            return RawFigure(key=self.ctx.key(), lost="linked")
        return RawFigure(key=self.ctx.key(), image=path)


def _through(node: Any) -> list[Any]:
    """표·줄의 자식 — 내용 컨트롤과 변경 추적 껍데기를 벗긴다."""
    out = []
    for child in node:
        tag = local(child.tag)
        if tag == "sdt":
            inner = _child(child, "sdtContent")
            out.extend(_through(inner) if inner is not None else [])
        elif tag in ("ins", "customXml"):
            out.extend(_through(child))
        else:
            out.append(child)
    return out


def _plain(node: Any, tag: str) -> str:
    if tag == "t":
        return node.text or ""
    if tag in ("tab", "ptab"):
        return " "
    if tag == "br":
        return "" if attr(node, "type") in ("page", "column") else "\n"
    if tag == "cr":
        return "\n"
    if tag == "noBreakHyphen":
        return "-"
    if tag == "sym":  # 기호 글꼴 — 무슨 기호인지 모른다
        return "•"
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
