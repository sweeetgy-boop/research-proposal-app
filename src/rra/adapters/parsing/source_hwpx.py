"""HWPX → 중간 모양 (ADR 0135). 격리 자식 안에서만 돈다(`_source_worker`).

`Contents/header.xml` 의 글자·문단 모양과 스타일로 단계·크기·자동 번호를,
`Contents/section*.xml` 에서 글·표·그림을 읽는다. 머리말·꼬리말·각주·숨은 설명은 본문에 섞지 않는다.
파일 안의 그림은 이름만 적어 두고 나중에 꺼낸다.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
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
from rra.adapters.parsing._source_han import HanObject, HanPara, Line, emit, lay_out
from rra.adapters.parsing._source_numbering import Level, Numbering, bullet
from rra.adapters.sources.alio.extract.hwpx import MIMETYPE
from rra.domain.models.source_raw import (
    RawAside,
    RawCell,
    RawFigure,
    RawItem,
    RawPara,
    RawSource,
    RawTable,
)
from rra.domain.rules import source_script
from rra.domain.rules.source_text import EQUATION_MARK

_SECTION = re.compile(r"^Contents/section(\d+)\.xml$")
MIN_PICTURE = 1417  # 5 mm (HWPUNIT) — 이보다 작은 그림은 기호·장식이다
_STYLES = {
    "DIGIT": "digit",
    "CIRCLED_DIGIT": "circled",
    "ROMAN_CAPITAL": "roman",
    "ROMAN_SMALL": "roman_small",
    "LATIN_CAPITAL": "latin",
    "LATIN_SMALL": "latin_small",
    "HANGUL_SYLLABLE": "syllable",
    "HANGUL_JAMO": "jamo",
    "HANGUL_PHONETIC": "korean",
    "IDEOGRAPH": "hanja",
}
_SHAPES = frozenset(
    {"rect", "ellipse", "polygon", "line", "curve", "arc", "connectLine", "textart"}
)
_NOTES = {"footNote": "footnote", "endNote": "endnote", "header": "header", "footer": "footer"}
_CAPTION_NUMBERS = frozenset({"TABLE", "PICTURE", "EQUATION"})
# 누름틀·입력 상자 — 적힌 글을 본문으로
_FORMS = frozenset({"edit", "comboBox", "listBox", "btn", "radioBtn", "checkBtn"})


@dataclass
class _Shape:
    """문단 모양 — 자동 번호의 종류와 단계."""

    kind: str = "NONE"  # NONE · OUTLINE · NUMBER · BULLET
    ref: str = ""
    level: int = 0


@dataclass
class _Head:
    # (크기, 굵게, 첨자)
    chars: dict[str, tuple[float | None, bool, str]] = field(default_factory=dict)
    paras: dict[str, _Shape] = field(default_factory=dict)
    styles: dict[str, tuple[str, str]] = field(default_factory=dict)
    numberings: dict[str, Numbering] = field(default_factory=dict)
    bullets: dict[str, str] = field(default_factory=dict)


def _head(root: Any) -> _Head:
    head = _Head()
    if root is None:
        return head
    for node in root.iter():
        tag = local(node.tag)
        if tag == "charPr":
            height = integer(attr(node, "height"))
            has = {local(c.tag) for c in node}
            script = "super" if "supscript" in has else "sub" if "subscript" in has else ""
            size = height / 100 if height else None
            head.chars[attr(node, "id")] = (size, "bold" in has, script)
        elif tag == "paraPr":
            for child in node:
                if local(child.tag) == "heading":
                    head.paras[attr(node, "id")] = _Shape(
                        attr(child, "type", "NONE"),
                        attr(child, "idRef"),
                        integer(attr(child, "level")),
                    )
        elif tag == "style":
            head.styles[attr(node, "id")] = (attr(node, "name"), attr(node, "engName"))
        elif tag == "numbering":
            levels = {}
            for child in node:
                if local(child.tag) == "paraHead":
                    levels[integer(attr(child, "level"), 1) - 1] = Level(
                        han_template("".join(child.itertext()), integer(attr(child, "level"), 1)),
                        _STYLES.get(attr(child, "numFormat"), "digit"),
                        integer(attr(child, "start"), 1),
                    )
            head.numberings[attr(node, "id")] = Numbering(levels)
        elif tag == "bullet":
            head.bullets[attr(node, "id")] = bullet(attr(node, "char"))
    return head


def han_template(text: str, level: int) -> str:
    """한/글의 번호 틀("제 ^1 장", "^n") → 공용 틀("제 %1 장", "%1.%2")."""
    path = ".".join(f"%{n}" for n in range(1, level + 1))
    text = text.replace("%", "").replace("^n", path).replace("^N", f"{path}.")
    return re.sub(r"\^(\d)", r"%\1", text)


class _Reader:
    def __init__(self, package: Package, ctx: Context):
        self.package, self.ctx = package, ctx
        self.head = _head(package.xml("Contents/header.xml"))
        self.files = self._binaries()
        self.raw = RawSource()
        self.notes: list[tuple[int, RawAside]] = []  # (최상위 문단 자리, 각주)
        self.at = 0
        self.outline = ""  # 구역의 개요 번호 모양
        self.ends: set[str] = set()  # 이 구역에 끝 표시가 있는 지운 글
        self.deleting: str | None = None  # 지금 지운 글 안이면 그 번호

    def _binaries(self) -> dict[str, str]:
        """그림 이름 → 파일 안의 경로."""
        out = {}
        root = self.package.xml("Contents/content.hpf")
        for node in root.iter() if root is not None else ():
            if local(node.tag) == "item":
                href = attr(node, "href")
                if href not in self.package.names and f"Contents/{href}" in self.package.names:
                    href = f"Contents/{href}"
                out[attr(node, "id")] = href
        for name in self.package.names:
            if name.startswith("BinData/"):
                out.setdefault(name[8:].rsplit(".", 1)[0], name)
        return out

    # ── 문서 ───────────────────────────────────────────────
    def read(self) -> RawSource:
        names = self.package.names
        sections = sorted((int(m.group(1)), n) for n in names if (m := _SECTION.match(n)))
        if not sections:
            raise Rejected("damaged")
        paras: list[HanPara] = []
        for _, name in sections:
            body_height, columns, first = 0, 1, True
            root = self.package.xml(name)
            self.ends = {_change(n) for n in root.iter() if local(n.tag) == "deleteEnd"}
            self.deleting = None
            for node in root:
                if local(node.tag) != "p":
                    continue
                if self.ctx.truncated:
                    break
                setup = self._setup(node)
                if setup is not None:
                    body_height, columns = setup
                self.at = len(paras)
                para = self.para(node, 0)
                para.starts_section, para.body_height, para.columns = first, body_height, columns
                first = False
                paras.append(para)
        self.raw.items, self.raw.page_count, starts = lay_out(paras)
        for at, note in self.notes:
            note.near = starts[at]
            self.raw.asides.append(note)
        self.raw.truncated = self.ctx.truncated
        if self.raw.truncated:
            self.raw.page_count = None
        return self.raw

    def _setup(self, node: Any) -> tuple[int, int] | None:
        """구역 정의가 든 문단이면 (본문 높이, 단 수)."""
        found = None
        columns = 1
        for part in node.iter():
            tag = local(part.tag)
            if tag == "secPr":
                self.outline = attr(part, "outlineShapeIDRef")
                found = 0
            elif tag == "pagePr":
                high, wide = integer(attr(part, "height")), integer(attr(part, "width"))
                if attr(part, "landscape") == "NARROWLY":
                    high = min(high, wide)
                margin = next((c for c in part if local(c.tag) == "margin"), None)
                sides = ("top", "bottom", "header", "footer")
                found = high - sum(integer(attr(margin, side)) for side in sides)
            elif tag == "colPr":
                columns = max(columns, integer(attr(part, "colCount"), 1))
            elif tag == "startNum" and attr(part, "pageStartsOn", "BOTH") != "BOTH":
                return 0, columns  # 홀수·짝수 쪽에서 시작 — 빈 쪽이 끼어 쪽을 셀 수 없다
        if found is None:
            return (0, columns) if columns > 1 else None
        return found, columns

    # ── 문단 ───────────────────────────────────────────────
    def para(self, node: Any, depth: int) -> HanPara:
        out = HanPara(breaks_page=attr(node, "pageBreak") == "1")
        weights, texts = Weights(), []
        for run in node:
            if local(run.tag) == "linesegarray":
                out.lines = [
                    Line(
                        integer(attr(s, "textpos")),
                        integer(attr(s, "vertpos"), -1),
                        integer(attr(s, "vertsize")),
                        integer(attr(s, "horzsize")),
                    )
                    for s in run
                ]
            if local(run.tag) != "run":
                continue
            size, bold, script = self.head.chars.get(attr(run, "charPrIDRef"), (None, False, ""))
            for child in _unswitch(run):
                tag = local(child.tag)
                if tag == "t":
                    text = self._text(child)
                    before = any(t.strip() for t in texts)
                    text = source_script.write(text, script, before)  # type: ignore[arg-type]
                elif self.deleting is not None and tag != "secPr":
                    continue  # 지운 글과 함께 지운 표·그림
                elif tag == "dutmal":  # 덧말 — 본디 글만
                    text = "".join(_child(child, "mainText").itertext()) if len(child) else ""
                elif tag == "compose":  # 글자 겹침 (동그라미 안의 수)
                    text = attr(child, "composeText")
                elif tag in _FORMS:
                    text = " ".join("".join(child.itertext()).split()) or attr(child, "caption")
                elif tag == "ctrl":
                    text = self._control(child, depth)
                elif tag == "equation":
                    self.raw.equations += 1
                    text = EQUATION_MARK
                else:
                    made = self._object(child, tag, depth)
                    out.units += 8
                    if made is not None and made.items:
                        if not out.objects:
                            out.text_first = bool("".join(texts).strip())
                        out.objects.append(made)
                    continue
                weights.add(text, size, bold)
                texts.append(text)
                out.units += len(text) + (8 if tag == "ctrl" else 0)
        if self.deleting is not None and self.deleting not in self.ends:
            self.deleting = None  # 끝 표시가 없다 — 이 문단까지만
        out.text = self.ctx.take("".join(texts))
        out.size, out.bold = weights.size, weights.all_bold
        self._shape(node, out)
        return out

    def _text(self, node: Any) -> str:
        """`<hp:t>` 의 글. 변경 추적으로 지운 글은 뺀다 — 지운 자리는 여러 run·문단에 걸친다."""
        out = [node.text or ""] if self.deleting is None else []
        for child in node:
            tag = local(child.tag)
            if tag == "deleteBegin":
                self.deleting = _change(child)
            elif tag == "deleteEnd":
                self.deleting = None
            elif self.deleting is None:
                out.append(_MARKS.get(tag, ""))
            if self.deleting is None:
                out.append(child.tail or "")
        return "".join(out)

    def _shape(self, node: Any, out: HanPara) -> None:
        names = self.head.styles.get(attr(node, "styleIDRef"), ("", ""))
        shape = self.head.paras.get(attr(node, "paraPrIDRef"), _Shape())
        out.toc = style_is_toc(*names)
        if shape.kind == "OUTLINE":
            out.level, out.basis = shape.level + 1, "outline"
            out.marker = self._number(self.outline, shape.level)
        elif shape.kind == "NUMBER":
            out.marker = self._number(shape.ref, shape.level)
        elif shape.kind == "BULLET":
            out.marker = self.head.bullets.get(shape.ref, "•")
        if out.level is None and (level := style_level(*names)) is not None:
            out.level, out.basis = level, "style"

    def _number(self, ref: str, level: int) -> str:
        found = self.head.numberings.get(ref)
        return found.next(level) if found is not None else ""

    def _control(self, node: Any, depth: int) -> str:
        """컨트롤 — 자동 번호는 글로, 각주·머리말은 따로."""
        out = ""
        for child in node:
            tag = local(child.tag)
            if tag == "autoNum" and attr(child, "numType") in _CAPTION_NUMBERS:
                out += attr(child, "num")
            elif tag in _NOTES and depth < MAX_DEPTH:
                text = " ".join(p.text for p in self._paras(child, depth + 1) if p.text.strip())
                if text.strip():
                    self.notes.append((self.at, RawAside(kind=_NOTES[tag], text=text)))
        return out

    def _paras(self, node: Any, depth: int) -> Iterator[HanPara]:
        """`subList` 안의 문단들."""
        for sub in node:
            if local(sub.tag) == "subList":
                for p in sub:
                    if local(p.tag) == "p" and not self.ctx.truncated:
                        yield self.para(p, depth)

    def _items(self, node: Any, depth: int) -> list[RawItem]:
        return [item for para in self._paras(node, depth) for item in emit(para)]

    # ── 표·그림·글상자 ─────────────────────────────────────
    def _object(self, node: Any, tag: str, depth: int) -> HanObject | None:
        if depth >= MAX_DEPTH:
            self.ctx.truncated = True
            return None
        if tag == "tbl":
            table = RawTable(key=self.ctx.key(), cells=self._cells(node, depth))
            table.rows = sum(local(tr.tag) == "tr" for tr in node)
            return self._placed(node, [table], table.key, depth)
        if tag == "pic":
            size = _child(node, "sz") if _child(node, "sz") is not None else _child(node, "curSz")
            wide, high = integer(attr(size, "width")), integer(attr(size, "height"))
            if size is not None and 0 < min(wide, high) < MIN_PICTURE:
                return None
            return self._placed(node, [self._picture(node)], None, depth)
        if tag == "container":
            return self._placed(node, self._group(node, depth), None, depth)
        if tag in ("ole", "chart", "video"):
            lost = "chart" if tag == "chart" else "embedded_object"
            return self._placed(node, [RawFigure(key=self.ctx.key(), lost=lost)], None, depth)
        if tag in _SHAPES:
            text = next((n for n in node.iter() if local(n.tag) == "drawText"), None)
            filled = next((n for n in node.iter() if local(n.tag) == "img"), None)
            if text is None and filled is not None:  # 그림으로 채운 도형
                return self._placed(node, [self._picture(node)], None, depth)
            if text is None:
                return None  # 선·장식
            return self._placed(node, self._items(text, depth + 1), None, depth)
        return None

    def _group(self, node: Any, depth: int) -> list[RawItem]:
        """묶음 개체 — 글상자의 글, 그림, 그리고 옮기지 못하는 도형. 글이 먼저 온다(그림 바로 뒤에
        그 제목이 오게)."""
        texts: list[RawItem] = []
        pictures: list[RawItem] = []
        stack, drawn = list(reversed(node)), False
        while stack:
            part = stack.pop()
            tag = local(part.tag)
            if tag == "container":
                stack.extend(reversed(part))
            elif tag == "pic":
                pictures.append(self._picture(part))
            elif tag == "tbl":
                made = self._object(part, tag, depth + 1)
                texts.extend(made.items if made is not None else ())
            elif tag in ("ole", "chart"):
                lost = "chart" if tag == "chart" else "embedded_object"
                pictures.append(RawFigure(key=self.ctx.key(), lost=lost))
            elif tag in _SHAPES:
                text = next((n for n in part.iter() if local(n.tag) == "drawText"), None)
                if text is not None:
                    texts.extend(self._items(text, depth + 1))
                drawn = True
        if drawn and not pictures:
            pictures.append(RawFigure(key=self.ctx.key(), lost="drawing"))
        return texts + pictures

    def _picture(self, node: Any) -> RawFigure:
        img = next((n for n in node.iter() if local(n.tag) == "img"), None)
        ref = attr(img, "binaryItemIDRef")
        found = self.files.get(ref)
        if found is None:
            return RawFigure(key=self.ctx.key(), lost="linked")
        return RawFigure(key=self.ctx.key(), image=_view(node).name(found))

    def _placed(self, node: Any, items: list[RawItem], key: int | None, depth: int) -> HanObject:
        """개체에 제목(캡션)을 붙이고 크기·놓인 방식을 적는다."""
        found = _child(node, "caption")
        if found is not None:
            figures = [i.key for i in items if isinstance(i, RawFigure)]
            target = key if key is not None else next(iter(figures), None)
            caption = self._items(found, depth + 1)
            for item in caption:
                if isinstance(item, RawPara):
                    item.caption_of = target
            items = caption + items if attr(found, "side") == "TOP" else items + caption
        inline = attr(_child(node, "pos"), "treatAsChar") == "1"
        return HanObject(items, integer(attr(_child(node, "sz"), "height")), inline)

    def _cells(self, node: Any, depth: int) -> list[RawCell]:
        out = []
        rows = [tr for tr in node if local(tr.tag) == "tr"]
        for r, tr in enumerate(rows):
            for c, tc in enumerate(x for x in tr if local(x.tag) == "tc"):
                if not self.ctx.cell() or self.ctx.truncated:
                    return out
                at, span = _child(tc, "cellAddr"), _child(tc, "cellSpan")
                out.append(
                    RawCell(
                        row=max(0, integer(attr(at, "rowAddr"), r)),
                        col=max(0, integer(attr(at, "colAddr"), c)),
                        row_span=max(1, integer(attr(span, "rowSpan"), 1)),
                        col_span=max(1, integer(attr(span, "colSpan"), 1)),
                        items=self._items(tc, depth + 1),
                    )
                )
        return out


def _child(node: Any, name: str) -> Any:
    return next((c for c in node if local(c.tag) == name), None)


def _unswitch(run: Any) -> Iterator[Any]:
    """`switch` 는 같은 것을 두 가지로 적은 것이다 — 첫 갈래만 읽는다."""
    for child in run:
        if local(child.tag) == "switch":
            branch = next(iter(child), None)
            yield from branch if branch is not None else ()
        else:
            yield child


# `<hp:t>` 안의 표시 → 글자. 붙임표를 잃으면 음수가 양수가 된다
_MARKS = {"lineBreak": "\n", "tab": " ", "fwSpace": " ", "nbSpace": " ", "hyphen": "-"}


def _change(node: Any) -> str:
    return attr(node, "TcId") or attr(node, "Id")


def _view(node: Any) -> View:
    """그림을 자른 자리와 돌린 각도. 자른 자리는 원본 크기(`imgDim`)에 견준 값이다."""
    clip, whole = _child(node, "imgClip"), _child(node, "imgDim")
    turn = integer(attr(_child(node, "rotationInfo"), "angle"))
    wide, high = integer(attr(whole, "dimwidth")), integer(attr(whole, "dimheight"))
    if clip is None or wide <= 0 or high <= 0:
        return View(turn=turn)
    sides = [integer(attr(clip, side)) for side in ("left", "top", "right", "bottom")]
    if sides[2] <= 0 or sides[3] <= 0:
        return View(turn=turn)
    ends = min(1.0, sides[2] / wide), min(1.0, sides[3] / high)
    return View(sides[0] / wide, sides[1] / high, *ends, turn)


def read(data: bytes, ctx: Context) -> Opened:
    package = Package(data, ctx)
    if package.read("mimetype", 64).strip() != MIMETYPE:
        raise Rejected("damaged")
    manifest = package.xml("META-INF/manifest.xml")
    if manifest is not None and any(local(n.tag) == "encryption-data" for n in manifest.iter()):
        raise Rejected("encrypted")
    return Opened(_Reader(package, ctx).read(), package.image)
