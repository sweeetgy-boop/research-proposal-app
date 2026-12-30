"""연구보고서 한글 파일의 모양과 조각 (ADR 0138) — 글자·단락·테두리 모양을 모으고 단락·표·그림·차례
필드의 XML 문자열을 만든다.

글이 XML 에 들어가는 길은 `Writer.text` 하나다(보안 F: `sanitize` → `escape`). 넣은 글을 적어 두어
완성한 파일을 다시 읽은 것과 견준다. 크기·글꼴·줄 간격은 부르는 쪽이 설정에서 읽어 넘긴다.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr  # nosec B406 — 만들기만 한다(파싱은 defusedxml)

from rra.adapters.rendering.hwpx import sanitize
from rra.domain.models.final_report_settings import PageSettings
from rra.domain.rules.appendix import text_units

_BREAKS = re.compile("\r\n?|[\u0085\u2028\u2029\v\f]")
CELL_MARGIN = (510, 141)  # 한/글의 기본 칸 여백 (좌우, 위아래)
CAPTION_GAP = 850  # 한/글의 기본 캡션 간격 (3 mm)
LINE = 'type="SOLID" width="0.12 mm" color="#000000"'
NO_LINE = 'type="NONE" width="0.1 mm" color="#000000"'
ALIGN = {"left": "LEFT", "center": "CENTER", "right": "RIGHT", "justify": "JUSTIFY"}
_LANGS = ("HANGUL", "LATIN", "HANJA", "JAPANESE", "OTHER", "SYMBOL", "USER")
_UNIT_CASE = "http://www.hancom.co.kr/hwpml/2016/HwpUnitChar"
NONE_RUN = '<hp:run charPrIDRef="{char}"/>'


def hu(mm: float) -> int:
    """mm → HWPUNIT(1/7200 인치)."""
    return round(mm * 7200 / 25.4)


def clean(value: object) -> str:
    """줄바꿈을 하나로 맞추고 XML 금지 문자를 지운다. 탭은 차례의 점끌기와 섞이지 않게 빈칸으로.
    세로 탭·쪽 나눔은 XML 에 쓸 수 없는 글자라 지우기 전에 줄바꿈으로 바꾼다. 글은 자르지 않는다."""
    text = _BREAKS.sub("\n", str(value)).replace("\t", " ")
    return sanitize(text, limit=len(text))


def broken_up(text: str, every: int) -> str:
    """아주 긴 줄을 `every` 글자쯤마다 나눈다 — 쪽을 어림하는 파일에만 쓴다. 어림하는 도구가 한 줄의
    길이의 제곱으로 느려진다."""
    out: list[str] = []
    for line in text.split("\n"):
        while len(line) > 2 * every:
            at = line.rfind(" ", 1, every) + 1 or every
            out.append(line[:at])
            line = line[at:]
        out.append(line)
    return "\n".join(out)


# ── 모양 ──────────────────────────────────────────────────
@dataclass(frozen=True)
class Para:
    align: str = "left"
    spacing: int = 160  # 줄 간격 %
    left: int = 0
    intent: int = 0  # 첫 줄 들여쓰기(음수면 내어쓰기)
    before: int = 0
    after: int = 0
    keep_next: bool = False
    outline: int = 0  # 개요 수준 1~ (0 이면 개요가 아니다)
    right_tab: bool = False  # 오른쪽 끝 탭 — 차례의 쪽 번호


@dataclass(frozen=True)
class Look:
    """단락 하나의 모양 — header.xml 의 번호들."""

    para: str
    char: str
    style: str = "1"  # 본문. 바탕글(0)은 한/글이 차례를 다시 만들 때 함께 모은다
    bold: str = ""  # 굵은 구절의 글자 모양


class Shapes:
    """header.xml 에 더할 모양들. 같은 모양은 한 번만 적는다."""

    def __init__(self, header: str, fonts: Sequence[str]):
        self.fonts = list(dict.fromkeys(f for f in fonts if f))
        self.header = self._fonts(header)
        self._ids: dict[str, dict[str, str]] = {"charPr": {}, "paraPr": {}, "borderFill": {}}
        self._new: dict[str, list[str]] = {"charPr": [], "paraPr": [], "borderFill": []}
        self._next = {tag: self._first_free(tag) for tag in self._ids}
        self.sizes: dict[str, int] = {}  # 글자 모양 → 글자 크기(HWPUNIT)
        self._styles: dict[str, tuple[str, str]] = {}  # 영문 이름 → (단락, 글자)

    def _first_free(self, tag: str) -> int:
        return max(map(int, re.findall(rf'<hh:{tag} id="(\d+)"', self.header)), default=-1) + 1

    def _fonts(self, header: str) -> str:
        info = (
            '<hh:typeInfo familyType="FCAT_GOTHIC" weight="5" proportion="4" contrast="0" '
            'strokeVariation="1" armStyle="1" letterform="1" midline="1" xHeight="1"/>'
        )
        faces = "".join(
            f'<hh:font id="{i}" face={quoteattr(clean(name))} type="TTF" isEmbedded="0">'
            f"{info}</hh:font>"
            for i, name in enumerate(self.fonts)
        )
        groups = "".join(
            f'<hh:fontface lang="{lang}" fontCnt="{len(self.fonts)}">{faces}</hh:fontface>'
            for lang in _LANGS
        )
        new = f'<hh:fontfaces itemCnt="{len(_LANGS)}">{groups}</hh:fontfaces>'
        header = _swap(r"<hh:fontfaces\b.*?</hh:fontfaces>", new, header)
        return re.sub(r"<hh:fontRef [^>]*/>", _font_ref(0), header)

    def _id(self, tag: str, xml: str) -> str:
        """`xml` 은 `{id}` 자리가 있는 모양."""
        found = self._ids[tag].get(xml)
        if found is None:
            found = str(self._next[tag])
            self._next[tag] += 1
            self._ids[tag][xml] = found
            self._new[tag].append(xml.replace("{id}", found, 1))
        return found

    def char(self, size_pt: float, *, bold: bool = False, color: str = "#000000",
             font: str = "") -> str:  # fmt: skip
        face = self.fonts.index(font) if font in self.fonts else 0

        def same(tag: str, value: int) -> str:
            langs = ("hangul", "latin", "hanja", "japanese", "other", "symbol", "user")
            return f"<hh:{tag} " + " ".join(f'{x}="{value}"' for x in langs) + "/>"

        number = self._id(
            "charPr",
            f'<hh:charPr id="{{id}}" height="{round(size_pt * 100)}" textColor="{color}" '
            'shadeColor="none" useFontSpace="0" useKerning="0" symMark="NONE" borderFillIDRef="2">'
            f"{_font_ref(face)}{same('ratio', 100)}{same('spacing', 0)}{same('relSz', 100)}"
            f"{same('offset', 0)}{'<hh:bold/>' if bold else ''}"
            '<hh:underline type="NONE" shape="SOLID" color="#000000"/>'
            '<hh:strikeout shape="NONE" color="#000000"/><hh:outline type="NONE"/>'
            '<hh:shadow type="NONE" color="#C0C0C0" offsetX="10" offsetY="10"/></hh:charPr>',
        )
        self.sizes[number] = round(size_pt * 100)
        return number

    def para(self, p: Para) -> str:
        def block(times: int) -> str:
            # HwpUnitChar 를 모르는 판은 단락 여백을 두 배로 적은 값으로 읽는다
            sides = (("intent", p.intent), ("left", p.left), ("right", 0),
                     ("prev", p.before), ("next", p.after))  # fmt: skip
            inner = "".join(f'<hc:{k} value="{v * times}" unit="HWPUNIT"/>' for k, v in sides)
            return (
                f"<hh:margin>{inner}</hh:margin>"
                f'<hh:lineSpacing type="PERCENT" value="{p.spacing}" unit="HWPUNIT"/>'
            )

        kind, level = ("OUTLINE", p.outline - 1) if p.outline else ("NONE", 0)
        return self._id(
            "paraPr",
            f'<hh:paraPr id="{{id}}" tabPrIDRef="{2 if p.right_tab else 0}" condense="0" '
            'fontLineHeight="0" snapToGrid="1" suppressLineNumbers="0" checked="0" textDir="LTR">'
            f'<hh:align horizontal="{ALIGN[p.align]}" vertical="BASELINE"/>'
            f'<hh:heading type="{kind}" idRef="0" level="{level}"/>'
            '<hh:breakSetting breakLatinWord="KEEP_WORD" breakNonLatinWord="KEEP_WORD" '
            f'widowOrphan="0" keepWithNext="{int(p.keep_next)}" keepLines="0" pageBreakBefore="0" '
            'lineWrap="BREAK"/><hh:autoSpacing eAsianEng="0" eAsianNum="0"/>'
            f'<hp:switch><hp:case hp:required-namespace="{_UNIT_CASE}">{block(1)}</hp:case>'
            f"<hp:default>{block(2)}</hp:default></hp:switch>"
            '<hh:border borderFillIDRef="2" offsetLeft="0" offsetRight="0" offsetTop="0" '
            'offsetBottom="0" connect="0" ignoreMargin="0"/></hh:paraPr>',
        )

    def border(self, *, line: bool = True, fill: str = "") -> str:
        edge = LINE if line else NO_LINE
        sides = "".join(f"<hh:{s}Border {edge}/>" for s in ("left", "right", "top", "bottom"))
        brush = (
            f'<hc:fillBrush><hc:winBrush faceColor="{fill}" hatchColor="#FF000000" alpha="0"/>'
            "</hc:fillBrush>"
        )
        return self._id(
            "borderFill",
            '<hh:borderFill id="{id}" threeD="0" shadow="0" centerLine="NONE" '
            'breakCellSeparateLine="0"><hh:slash type="NONE" Crooked="0" isCounter="0"/>'
            f'<hh:backSlash type="NONE" Crooked="0" isCounter="0"/>{sides}'
            '<hh:diagonal type="SOLID" width="0.1 mm" color="#000000"/>'
            f"{brush if fill else ''}</hh:borderFill>",
        )

    def style(self, eng_name: str, name: str, look: Look) -> str:
        """이름 있는 스타일의 모양을 정하고 번호를 돌려준다. 없으면 더한다 — 한/글이 차례를 다시
        만들 때 이 스타일을 쓴다."""
        found = re.search(
            rf'<hh:style id="(\d+)" type="PARA" name="[^"]*" engName="{re.escape(eng_name)}"',
            self.header,
        )
        if found is None:
            new = max(map(int, re.findall(r'<hh:style id="(\d+)"', self.header))) + 1
            xml = (
                f'<hh:style id="{new}" type="PARA" name="{name}" engName="{eng_name}" '
                f'paraPrIDRef="0" charPrIDRef="0" nextStyleIDRef="{new}" langID="1042" '
                'lockForm="0"/>'
            )
            self.header = self.header.replace("</hh:styles>", xml + "</hh:styles>", 1)
            number = str(new)
        else:
            number = found.group(1)
        self._styles[number] = (look.para, look.char)
        return number

    def render(self, sections: int) -> str:
        out = self.header
        for number, (para, char) in self._styles.items():
            out = re.sub(
                rf'(<hh:style id="{number}" [^>]*?paraPrIDRef=")\d+(" charPrIDRef=")\d+"',
                rf'\g<1>{para}\g<2>{char}"',
                out,
                count=1,
            )
        for tag, group in (("borderFill", "borderFills"), ("charPr", "charProperties"),
                           ("paraPr", "paraProperties")):  # fmt: skip
            out = out.replace(f"</hh:{group}>", "".join(self._new[tag]) + f"</hh:{group}>", 1)
        # 번호는 제목의 글에 들어 있다 — 개요 번호 모양은 비워 두 번 나오지 않게
        heads = "".join(
            f'<hh:paraHead start="1" level="{n}" align="LEFT" useInstWidth="1" autoIndent="1" '
            'widthAdjust="0" textOffsetType="PERCENT" textOffset="50" numFormat="DIGIT" '
            'charPrIDRef="4294967295" checkable="0"/>'
            for n in range(1, 11)
        )
        numbering = (
            f'<hh:numberings itemCnt="1"><hh:numbering id="1" start="0">{heads}'
            "</hh:numbering></hh:numberings>"
        )
        out = _swap(r"<hh:numberings\b.*?</hh:numberings>", numbering, out)
        for group, tag in (("borderFills", "borderFill"), ("charProperties", "charPr"),
                           ("paraProperties", "paraPr"), ("styles", "style")):  # fmt: skip
            count = len(re.findall(rf"<hh:{tag} id=", out))
            out = re.sub(rf'(<hh:{group} itemCnt=")\d+"', rf'\g<1>{count}"', out, count=1)
        return re.sub(r'\bsecCnt="\d+"', f'secCnt="{sections}"', out, count=1)


def _swap(pattern: str, new: str, text: str) -> str:
    out, n = re.subn(pattern, lambda _m: new, text, count=1, flags=re.S)
    if n != 1:
        raise RuntimeError("빈 문서의 모양 목록이 예상과 다릅니다.")
    return out


def _font_ref(face: int) -> str:
    langs = ("hangul", "latin", "hanja", "japanese", "other", "symbol", "user")
    return "<hh:fontRef " + " ".join(f'{x}="{face}"' for x in langs) + "/>"


# ── 조각 ──────────────────────────────────────────────────
@dataclass(frozen=True)
class Cell:
    row: int
    col: int
    row_span: int
    col_span: int
    lines: tuple[str, ...]
    look: Look
    fill: bool = False
    head: bool = False  # 쪽이 넘어가면 되풀이하는 머리 행
    line: bool = True
    pieces: tuple[tuple[str, bool], ...] = ()  # (글, 굵게) — 한 단락 칸. 이으면 lines 와 같다


@dataclass
class Writer:
    """단락 번호를 매기고 넣은 글을 적어 두는 자리."""

    shapes: Shapes
    texts: list[str] = field(default_factory=list)
    head_fill: str = ""  # 머리 칸의 바탕
    line_limit: int = 0  # 쪽을 어림하는 파일이면 긴 줄을 나누는 길이
    _id: int = 1000
    _z: int = 0

    def new_id(self) -> int:
        self._id += 1
        return self._id

    def text(self, value: str) -> str:
        """글 하나 → `<hp:t>` 안의 XML. 줄바꿈은 강제 줄바꿈으로."""
        value = clean(value)
        if self.line_limit:
            value = broken_up(value, self.line_limit)
        self.texts.append(value)
        return escape(value).replace("\n", "<hp:lineBreak/>")

    def run(self, value: str, char: str) -> str:
        if not value:
            return NONE_RUN.format(char=char)
        return f'<hp:run charPrIDRef="{char}"><hp:t>{self.text(value)}</hp:t></hp:run>'

    def runs(self, pieces: Sequence[tuple[str, bool]], look: Look) -> str:
        """(글, 굵게) 조각들. 굵은 글자 모양이 없으면 보통 글자로."""
        made = [self.run(text, look.bold if bold and look.bold else look.char)
                for text, bold in pieces if text]  # fmt: skip
        return "".join(made) or NONE_RUN.format(char=look.char)

    def raw(self, runs: str, look: Look, *, new_page: bool = False, pid: int | None = None) -> str:
        return (
            f'<hp:p id="{pid or self.new_id()}" paraPrIDRef="{look.para}" '
            f'styleIDRef="{look.style}" pageBreak="{int(new_page)}" columnBreak="0" merged="0">'
            f"{runs}</hp:p>"
        )

    def paragraph(self, value: str, look: Look, *, new_page: bool = False,
                  pid: int | None = None) -> str:  # fmt: skip
        return self.raw(self.run(value, look.char), look, new_page=new_page, pid=pid)

    def _sub_list(self, paragraphs: str, *, align: str = "CENTER", down: bool = False) -> str:
        return (
            f'<hp:subList id="" textDirection="{"VERTICAL" if down else "HORIZONTAL"}" '
            f'lineWrap="BREAK" vertAlign="{align}" linkListIDRef="0" linkListNextIDRef="0" '
            f'textWidth="0" textHeight="0" hasTextRef="0" hasNumRef="0">{paragraphs}</hp:subList>'
        )

    def caption(self, value: str, look: Look, *, above: bool, width: int, full: bool) -> str:
        if not value:
            return ""
        side = "TOP" if above else "BOTTOM"
        inner = self._sub_list(self.paragraph(value, look), align="TOP")
        return (
            f'<hp:caption side="{side}" fullSz="{int(full)}" width="8504" gap="{CAPTION_GAP}" '
            f'lastWidth="{width}">{inner}</hp:caption>'
        )

    # ── 표 ────────────────────────────────────────────────
    def table(self, cells: Sequence[Cell], rows: int, widths: Sequence[int], holder: Look, *,
              caption: str = "", caption_look: Look | None = None, above: bool = True,
              spacing: int, margin: tuple[int, int] = CELL_MARGIN) -> str:  # fmt: skip
        """흐르는 표(글자처럼 취급하지 않는다) — 쪽을 넘으면 나뉘고 머리 행이 되풀이된다.
        `spacing` 은 줄 간격 % — 칸의 처음 높이를 어림한다."""
        mx, my = margin
        heights = [2 * my] * rows
        for cell in cells:
            if cell.row_span == 1:
                inner = max(sum(widths[cell.col : cell.col + cell.col_span]) - 2 * mx, 1)
                em = self.shapes.sizes[cell.look.char]
                high = line_count(cell.lines, inner, em) * round(em * spacing / 100)
                heights[cell.row] = max(heights[cell.row], high + 2 * my)
        made: list[list[str]] = [[] for _ in range(rows)]
        cap = self.caption(
            caption, caption_look or holder, above=above, width=sum(widths), full=False
        )
        for cell in sorted(cells, key=lambda c: (c.row, c.col)):
            made[cell.row].append(self._cell(cell, widths, heights, margin))
        body = "".join(f"<hp:tr>{''.join(tr)}</hp:tr>" for tr in made)
        self._z += 1
        repeat = any(c.head for c in cells)
        tbl = (
            f'<hp:tbl id="{self.new_id()}" zOrder="{self._z}" numberingType="TABLE" '
            'textWrap="TOP_AND_BOTTOM" textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" '
            f'pageBreak="CELL" repeatHeader="{int(repeat)}" rowCnt="{rows}" '
            f'colCnt="{len(widths)}" cellSpacing="0" borderFillIDRef="{self.shapes.border()}" '
            f'noAdjust="0"><hp:sz width="{sum(widths)}" widthRelTo="ABSOLUTE" '
            f'height="{sum(heights)}" heightRelTo="ABSOLUTE" protect="0"/>'
            '<hp:pos treatAsChar="0" affectLSpacing="0" flowWithText="1" allowOverlap="0" '
            'holdAnchorAndSO="0" vertRelTo="PARA" horzRelTo="COLUMN" vertAlign="TOP" '
            'horzAlign="LEFT" vertOffset="0" horzOffset="0"/>'
            f'<hp:outMargin left="0" right="0" top="0" bottom="0"/>{cap}'
            f'<hp:inMargin left="{mx}" right="{mx}" top="{my}" bottom="{my}"/>{body}</hp:tbl>'
        )
        return self.raw(f'<hp:run charPrIDRef="{holder.char}">{tbl}</hp:run>', holder)

    def _cell(self, cell: Cell, widths: Sequence[int], heights: Sequence[int],
              margin: tuple[int, int]) -> str:  # fmt: skip
        mx, my = margin
        if cell.pieces:
            paragraphs = self.raw(self.runs(cell.pieces, cell.look), cell.look)
        else:
            paragraphs = "".join(self.paragraph(x, cell.look) for x in cell.lines or ("",))
        border = self.shapes.border(line=cell.line, fill=self.head_fill if cell.fill else "")
        return (
            f'<hp:tc name="" header="{int(cell.head)}" hasMargin="0" protect="0" editable="0" '
            f'dirty="0" borderFillIDRef="{border}">{self._sub_list(paragraphs)}'
            f'<hp:cellAddr colAddr="{cell.col}" rowAddr="{cell.row}"/>'
            f'<hp:cellSpan colSpan="{cell.col_span}" rowSpan="{cell.row_span}"/>'
            f'<hp:cellSz width="{sum(widths[cell.col : cell.col + cell.col_span])}" '
            f'height="{sum(heights[cell.row : cell.row + cell.row_span])}"/>'
            f'<hp:cellMargin left="{mx}" right="{mx}" top="{my}" bottom="{my}"/></hp:tc>'
        )

    # ── 그림·도형 ─────────────────────────────────────────
    def picture(self, item: str, width: int, height: int, holder: Look, *, caption: str,
                caption_look: Look, above: bool, room: int) -> str:  # fmt: skip
        """글자처럼 놓은 그림. 제목은 그림의 캡션이라 그림과 다른 쪽으로 떨어지지 않는다."""
        # 캡션은 그림 폭에서 줄이 바뀐다 — 좁은 그림은 바깥 여백을 넓혀 제목 폭을 준다
        wanted = text_units(caption) * self.shapes.sizes[caption_look.char] // 2 + 1000
        side = max(0, min(wanted, room) - width) // 2
        cap = self.caption(
            caption, caption_look, above=above, width=width + 2 * side, full=side > 0
        )
        self._z += 1
        number = self.new_id()
        pic = (
            f'<hp:pic id="{number}" zOrder="{self._z}" numberingType="PICTURE" textWrap="SQUARE" '
            'textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" href="" groupLevel="0" '
            f'instid="{number}" reverse="0">{_frame(width, height)}'
            f'<hp:imgRect><hc:pt0 x="0" y="0"/><hc:pt1 x="{width}" y="0"/>'
            f'<hc:pt2 x="{width}" y="{height}"/><hc:pt3 x="0" y="{height}"/></hp:imgRect>'
            f'<hp:imgClip left="0" right="{width}" top="0" bottom="{height}"/>'
            '<hp:inMargin left="0" right="0" top="0" bottom="0"/>'
            f'<hp:imgDim dimwidth="{width}" dimheight="{height}"/>'
            f'<hc:img binaryItemIDRef="{item}" bright="0" contrast="0" effect="REAL_PIC" '
            f'alpha="0"/><hp:effects/>{_size(width, height)}'
            '<hp:pos treatAsChar="1" affectLSpacing="0" flowWithText="1" allowOverlap="0" '
            'holdAnchorAndSO="0" vertRelTo="PARA" horzRelTo="COLUMN" vertAlign="TOP" '
            'horzAlign="LEFT" vertOffset="0" horzOffset="0"/>'
            f'<hp:outMargin left="{side}" right="{side}" top="0" bottom="0"/>{cap}'
            "<hp:shapeComment/></hp:pic>"
        )
        return self.raw(f'<hp:run charPrIDRef="{holder.char}">{pic}</hp:run>', holder)

    def shape(self, kind: str, box: tuple[int, int, int, int], *, fill: str = "", line: str = "",
              dotted: bool = False, lines: Sequence[str] = (), look: Look | None = None,
              down: bool = False, behind: bool = False, pad: int = 0) -> str:  # fmt: skip
        """종이의 (왼쪽, 위) 에 놓는 도형 — kind 는 rect | ellipse. `lines` 가 있으면 글상자이고
        `pad` 는 상자의 왼쪽에서 글까지."""
        x, y, width, height = box
        self._z += 1
        number = self.new_id()
        style = ("DOT" if dotted else "SOLID") if line else "NONE"
        brush = (
            f'<hc:fillBrush><hc:winBrush faceColor="{fill}" hatchColor="#FF000000" alpha="0"/>'
            "</hc:fillBrush>"
            if fill
            else ""
        )
        words = ""
        if look is not None and lines:
            inner = self._sub_list("".join(self.paragraph(v, look) for v in lines), down=down)
            words = (
                f'<hp:drawText lastWidth="{width}" name="" editable="0">{inner}'
                f'<hp:textMargin left="{pad}" right="0" top="0" bottom="0"/></hp:drawText>'
            )
        if kind == "ellipse":
            own = ' intervalDirty="0" hasArcPr="0" arcType="NORMAL"'
            cx, cy = width // 2, height // 2
            points = (
                f'<hc:center x="{cx}" y="{cy}"/><hc:ax1 x="{width}" y="{cy}"/>'
                f'<hc:ax2 x="{cx}" y="{height}"/>'
            ) + "".join(
                f'<hc:{p} x="{width}" y="{cy}"/>' for p in ("start1", "end1", "start2", "end2")
            )
        else:
            own = ' ratio="0"'
            points = (
                f'<hc:pt0 x="0" y="0"/><hc:pt1 x="{width}" y="0"/>'
                f'<hc:pt2 x="{width}" y="{height}"/><hc:pt3 x="0" y="{height}"/>'
            )
        return (
            f'<hp:{kind} id="{number}" zOrder="{self._z}" numberingType="NONE" '
            f'textWrap="{"BEHIND_TEXT" if behind else "IN_FRONT_OF_TEXT"}" textFlow="BOTH_SIDES" '
            f'lock="0" dropcapstyle="None" href="" groupLevel="0" instid="{number}"{own}>'
            f'{_frame(width, height)}<hp:lineShape color="{line or "#000000"}" width="33" '
            f'style="{style}" endCap="FLAT" headStyle="NORMAL" tailStyle="NORMAL" headfill="1" '
            'tailfill="1" headSz="SMALL_SMALL" tailSz="SMALL_SMALL" outlineStyle="NORMAL" '
            f'alpha="0"/>{brush}<hp:shadow type="NONE" color="#B2B2B2" offsetX="0" offsetY="0" '
            f'alpha="0"/>{words}{points}{_size(width, height)}'
            '<hp:pos treatAsChar="0" affectLSpacing="0" flowWithText="0" allowOverlap="1" '
            'holdAnchorAndSO="0" vertRelTo="PAPER" horzRelTo="PAPER" vertAlign="TOP" '
            f'horzAlign="LEFT" vertOffset="{y}" horzOffset="{x}"/>'
            f'<hp:outMargin left="0" right="0" top="0" bottom="0"/></hp:{kind}>'
        )

    # ── 차례 ──────────────────────────────────────────────
    def toc(self, entries: Sequence[TocEntry], base: Look, *, make: int, levels: int, links: bool,
            refresh: bool) -> list[str]:  # fmt: skip
        """한/글의 차례 필드. 항목은 지금의 글과 쪽이고, 한/글에서 다시 만들 수 있다."""
        number = self.new_id()
        begin = _field(
            "TABLEOFCONTENTS", number, dirty=refresh, editable=True, params=(
                ("integerParam", "Prop", "8"),
                ("stringParam", "Command", toc_command(make, levels, links)),
            ),
        )  # fmt: skip
        out = [self.raw(f'<hp:run charPrIDRef="{base.char}">{begin}</hp:run>', base)]
        for e in entries:
            head = tail = ""
            if links and e.target:
                link = self.new_id()
                head = _field("HYPERLINK", link, dirty=False, editable=False, params=(
                    ("integerParam", "Prop", "0"),
                    ("stringParam", "Command", f"?#{e.target};0;1;0;"),
                    ("stringParam", "Category", "HWPHYPERLINK_TYPE_HWP"),
                    ("stringParam", "TargetType", "HWPHYPERLINK_TARGET_OUTLINE"),
                    ("stringParam", "DocOpenType", "HWPHYPERLINK_JUMP_CURRENTTAB"),
                ))  # fmt: skip
                head = f'<hp:run charPrIDRef="{e.look.char}">{head}</hp:run>'
                end = _field_end("HYPERLINK", link)
                tail = f'<hp:run charPrIDRef="{e.look.char}">{end}</hp:run>'
            words = self.text(e.text.replace("\n", " "))
            page = self.text(e.page) if e.page else ""
            if page:  # 한 글 마디다
                self.texts[-2:] = ["".join(self.texts[-2:])]
            tab = f'<hp:tab width="{max(e.tab, 1000)}" leader="3" type="2"/>'
            run = f'<hp:run charPrIDRef="{e.look.char}"><hp:t>{words}{tab}{page}</hp:t></hp:run>'
            out.append(self.raw(head + run + tail, e.look))
        end = _field_end("TABLEOFCONTENTS", number)
        out.append(self.raw(f'<hp:run charPrIDRef="{base.char}">{end}</hp:run>', base))
        return out


@dataclass(frozen=True)
class TocEntry:
    text: str
    page: str
    look: Look
    tab: int = 0  # 글 끝에서 쪽 번호까지의 폭 어림 — 한/글이 다시 계산한다
    target: int = 0  # 제목 단락의 번호


_FIELD_IDS = {"TABLEOFCONTENTS": 628387683, "HYPERLINK": 627600491}  # "%toc" · "%hlk"
_KEEP = ' xml:space="preserve"'
MAKE_HEADINGS, MAKE_TABLES, MAKE_FIGURES = 17, 2, 4


def toc_command(make: int, levels: int, links: bool) -> str:
    """한/글이 [차례 만들기] 뒤에 적는 명령. `levels` 는 모을 개요 수준의 수."""
    items = (
        f"ContentsMake:uint:{make} ContentsStyles:wstring:0: ContentsLevel:int:{levels - 1} "
        f"ContentsAutoTabRight:int:0 ContentsLeader:int:3 ContentsHyperlink:bool:{int(links)}  "
    )
    return f"TableOfContents:set:{len(items) - 1}:{items}"


def _field(kind: str, number: int, *, dirty: bool, editable: bool,
           params: Sequence[tuple[str, str, str]]) -> str:  # fmt: skip
    inner = "".join(
        f'<hp:{tag} name="{name}"{_KEEP if tag == "stringParam" else ""}>{escape(value)}</hp:{tag}>'
        for tag, name, value in params
    )
    return (
        f'<hp:ctrl><hp:fieldBegin id="{number}" type="{kind}" name="" editable="{int(editable)}" '
        f'dirty="{int(dirty)}" zorder="-1" fieldid="{_FIELD_IDS[kind]}" metaTag="">'
        f'<hp:parameters cnt="{len(params)}" name="">{inner}</hp:parameters></hp:fieldBegin>'
        "</hp:ctrl>"
    )


def _field_end(kind: str, number: int) -> str:
    return f'<hp:ctrl><hp:fieldEnd beginIDRef="{number}" fieldid="{_FIELD_IDS[kind]}"/></hp:ctrl>'


def _frame(width: int, height: int) -> str:
    one = 'e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"'
    return (
        f'<hp:offset x="0" y="0"/><hp:orgSz width="{width}" height="{height}"/>'
        f'<hp:curSz width="{width}" height="{height}"/><hp:flip horizontal="0" vertical="0"/>'
        f'<hp:rotationInfo angle="0" centerX="{width // 2}" centerY="{height // 2}" '
        f'rotateimage="1"/><hp:renderingInfo><hc:transMatrix {one}/><hc:scaMatrix {one}/>'
        f"<hc:rotMatrix {one}/></hp:renderingInfo>"
    )


def _size(width: int, height: int) -> str:
    return (
        f'<hp:sz width="{width}" widthRelTo="ABSOLUTE" height="{height}" '
        'heightRelTo="ABSOLUTE" protect="0"/>'
    )


def line_count(lines: Sequence[str], width: int, em: int) -> int:
    """칸 글의 줄 수 어림 — 처음 높이만 정한다. 한/글이 열 때 다시 배치한다."""
    per_line = max(int(width / (em / 2)), 1)
    return sum(max(1, math.ceil(text_units(x) / per_line)) for x in lines or ("",))


# ── 구역 ──────────────────────────────────────────────────
def section_setup(page: PageSettings, *, restart: bool, numbers: str, side: str) -> str:
    """구역의 첫 단락에 드는 용지·쪽 번호. numbers = none | roman | arabic."""
    note = (
        '<hp:{tag}><hp:autoNumFormat type="DIGIT" userChar="" prefixChar="" suffixChar=")" '
        'supscript="0"/><hp:noteLine length="{length}" type="SOLID" width="0.12 mm" '
        'color="#000000"/><hp:noteSpacing betweenNotes="{gap}" belowLine="567" aboveLine="850"/>'
        '<hp:numbering type="CONTINUOUS" newNum="1"/><hp:placement place="{place}" '
        'beneathText="0"/></hp:{tag}>'
    )
    borders = "".join(
        f'<hp:pageBorderFill type="{t}" borderFillIDRef="1" textBorder="PAPER" headerInside="0" '
        'footerInside="0" fillArea="PAPER"><hp:offset left="1417" right="1417" top="1417" '
        'bottom="1417"/></hp:pageBorderFill>'
        for t in ("BOTH", "EVEN", "ODD")
    )
    if numbers == "none":  # 앞 구역의 쪽 번호가 이어지지 않게
        number = (
            '<hp:ctrl><hp:pageNum pos="NONE" formatType="DIGIT" sideChar=""/></hp:ctrl>'
            '<hp:ctrl><hp:pageHiding hideHeader="0" hideFooter="0" hideMasterPage="0" '
            'hideBorder="0" hideFill="0" hidePageNum="1"/></hp:ctrl>'
        )
    else:
        shape = "ROMAN_SMALL" if numbers == "roman" else "DIGIT"
        number = (
            f'<hp:ctrl><hp:pageNum pos="BOTTOM_CENTER" formatType="{shape}" '
            f"sideChar={quoteattr(side)}/></hp:ctrl>"
        )
    return (
        '<hp:secPr id="" textDirection="HORIZONTAL" spaceColumns="1134" tabStop="8000" '
        'tabStopVal="4000" tabStopUnit="HWPUNIT" outlineShapeIDRef="1" memoShapeIDRef="0" '
        'textVerticalWidthHead="0" masterPageCnt="0">'
        '<hp:grid lineGrid="0" charGrid="0" wonggojiFormat="0"/>'
        f'<hp:startNum pageStartsOn="BOTH" page="{int(restart)}" pic="0" tbl="0" equation="0"/>'
        '<hp:visibility hideFirstHeader="0" hideFirstFooter="0" hideFirstMasterPage="0" '
        'border="SHOW_ALL" fill="SHOW_ALL" hideFirstPageNum="0" hideFirstEmptyLine="0" '
        'showLineNumber="0"/><hp:lineNumberShape restartType="0" countBy="0" distance="0" '
        'startNumber="0"/>'
        f'<hp:pagePr landscape="WIDELY" width="{hu(page.width_mm)}" height="{hu(page.height_mm)}" '
        f'gutterType="LEFT_ONLY"><hp:margin header="{hu(page.header_mm)}" '
        f'footer="{hu(page.footer_mm)}" gutter="{hu(page.gutter_mm)}" left="{hu(page.left_mm)}" '
        f'right="{hu(page.right_mm)}" top="{hu(page.top_mm)}" bottom="{hu(page.bottom_mm)}"/>'
        "</hp:pagePr>"
        + note.format(tag="footNotePr", length="-1", gap=283, place="EACH_COLUMN")
        + note.format(tag="endNotePr", length="14692344", gap=0, place="END_OF_DOCUMENT")
        + borders
        + '</hp:secPr><hp:ctrl><hp:colPr id="" type="NEWSPAPER" layout="LEFT" colCount="1" '
        f'sameSz="1" sameGap="0"/></hp:ctrl>{number}'
    )
