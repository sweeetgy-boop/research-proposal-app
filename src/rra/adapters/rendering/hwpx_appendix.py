"""제안서 HWPX 끝에 별첨(테두리 표·머리글·주석)을 새 쪽으로 붙인다 (ADR 0116).

`HwpxAppendix.attach(data, appendices)` — 렌더가 **끝난** 제안서 바이트(양식 채움 모드·생성 모드
어느 쪽이든, 그림·사진 별첨이 이미 붙어 있어도)를 받아 마지막 섹션의 끝에 별첨을 더한 새 바이트를
돌려준다. 이 모듈은 별첨이 무엇에 관한 것인지 모른다(`domain/models/appendix.Appendix` 만 안다).

만드는 것:
- 별첨마다 새 쪽에서 시작하는 제목 단락(`pageBreak="1"`) — 하나면 "별첨  <제목>", 여럿이면
  "별첨 n  <제목>".
- 머리글·주석 단락, 표 설명 줄(표 바로 위 오른쪽 작은 글), 테두리 표. 표는 본문 폭
  (쪽 폭 − 좌우 여백)에 꼭 맞고, 머리 행은 가운데·옅은 음영·쪽을 넘으면 되풀이(`repeatHeader`),
  칸 단위로 쪽을 나눈다(`pageBreak="CELL"` — 흐르는 표 `treatAsChar="0"` 일 때만 듣는다).
  열 폭은 `rules/appendix.column_widths`.

지키는 것:
- **제안서 본문은 한 글자도 바뀌지 않는다.** 섹션 XML 은 끝 태그 앞에 조각을 끼워 넣기만 하고
  (문자열 — 다시 직렬화하지 않는다), header.xml 에는 단락·글자·테두리 모양을 **더하기만** 한다.
  그 밖의 zip 항목은 바이트 그대로이고 항목 목록·순서도 그대로다. 그림·사진 번호, 쪽 채우기 계산,
  서식 점검, 굵은 글씨는 이미 끝난 결과라 영향을 받지 않는다.
- 단락·글자 모양은 앞 단락에서 물려받지 않는다. 문서의 바탕 단락 모양·본문 글자 모양을 바탕으로
  정렬·여백(0)·줄 간격·제목 번호 없음·쪽 나눔 없음·크기·보통/굵게·검정을 **명시한 새 모양**을
  header 에 더해 쓴다(글꼴만 양식 본문의 것을 따른다).
- 보안 F: 글은 모델의 정리(`rules/appendix.clean_text`)를 다시 거치고(`model_validate`), 넣는
  자리 한 곳(`_t`)에서 `sanitize` → 굵은 글씨 표식 제거 → `xml.sax.saxutils.escape` 를 지난다.
  붙인 뒤 `verify_hwpx`(defusedxml 재파싱)와 "붙인 조각을 다시 읽으면 넣은 글과 같다"를 확인한다.
  어긋나면 `AppendixRejected` — 부르는 쪽(RunManager)이 별첨 없이 내보낸다.

python-hwpx 를 쓰지 않는다 — 표 XML 은 한/글이 저장한 표·python-hwpx 가 만드는 표와 같은 짜임을
문자열로 만든다. 라이브러리 버전에 따라 결과가 달라지지 않고, 본문을 다시 직렬화할 일이 없다.
한/글로 직접 열어 확인한 것이 아니다(이 환경에 한/글이 없다) — 구조는 시험이 읽는다.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from xml.sax.saxutils import escape  # nosec B406 — 만들기만 한다(파싱은 defusedxml)

from rra.adapters.rendering import hwpx_bold
from rra.adapters.rendering.hwpx import sanitize, verify_hwpx
from rra.adapters.rendering.hwpx_format import (
    HEADER_PATH,
    Header,
    _append,
    _read,
    _visible_runs,
    _write,
    classify,
    para_text,
    scan,
)
from rra.adapters.rendering.hwpx_geometry import page_geometry
from rra.application.ports.renderer import RenderRejected
from rra.domain.models.appendix import MAX_APPENDICES, Appendix, Heading, Note, Table
from rra.domain.rules import appendix as rules

TITLE_WORD = "별첨"
# 이 모듈이 만든 표·단락의 id (그림·사진 표의 id 범위 1_886_086_000~ 와 겹치지 않는다)
APPENDIX_TABLE_ID_BASE = 1_886_116_000
APPENDIX_TABLE_ID_SPAN = 1000
APPENDIX_PARA_ID_BASE = 1_896_116_000
FALLBACK_BODY_WIDTH = 42520  # 쪽 정의를 못 읽을 때 — A4 폭 59528 − 좌우 30mm

TITLE_HEIGHT = 1200  # 12pt
HEADING_HEIGHTS = {1: 1100, 2: 1000}
CELL_HEIGHT = 1000  # 표 10pt
NOTE_HEIGHT = 900
TEXT_SPACING = 160  # 줄 간격(%) — 제목·머리글
CELL_SPACING = 130  # 표 칸·주석
HOLDER_SPACING = 100  # 표를 품은 단락
CELL_MARGIN_X, CELL_MARGIN_Y = 510, 141
HEAD_FILL = "#F2F2F2"  # 머리 행 음영
BORDER = 'type="SOLID" width="0.12 mm" color="#000000"'
_ALIGN = {"left": "LEFT", "center": "CENTER", "right": "RIGHT"}

_SECTION = re.compile(r"Contents/section(\d+)\.xml")
_SEC_CLOSE = "</hs:sec>"
_BORDER_FILL = re.compile(r'<hh:borderFill id="(\d+)"[^>]*>.*?</hh:borderFill>', re.S)
_Z_ORDER = re.compile(r'\bzOrder="(\d+)"')
_HEADER_SHAPE = re.compile(
    r"<hh:(paraPr|charPr|borderFill|style|font)\b[^>]*?(?:/>|>.*?</hh:\1>)", re.S
)


def is_appendix_table_id(value: str | int) -> bool:
    """이 모듈이 붙인 표의 id 인가 (`APPENDIX_TABLE_ID_BASE + 문서 안 차례`)."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return False
    return APPENDIX_TABLE_ID_BASE < n <= APPENDIX_TABLE_ID_BASE + APPENDIX_TABLE_ID_SPAN


class AppendixRejected(RenderRejected):
    """별첨을 붙일 수 없다 — 제안서는 별첨 없이 나간다 (메시지에 본문·칸 글을 넣지 않는다)."""


def _t(text: str) -> str:
    """별첨의 글이 XML 에 들어가는 **유일한 길** — 금지 문자·굵은 글씨 표식 제거 뒤 escape."""
    return escape(hwpx_bold.strip_marks(sanitize(text)))


def title_text(appendix: Appendix, number: int | None) -> str:
    """제목 단락의 글 — 별첨이 하나면 번호 없이."""
    head = TITLE_WORD if number is None else f"{TITLE_WORD} {number}"
    return f"{head}  {appendix.title}"


def expected_lines(appendices: Sequence[Appendix]) -> list[str]:
    """붙인 조각을 다시 읽었을 때 나와야 하는 글줄(단락 순서). 빈 단락은 뺀다."""
    out: list[str] = []
    for n, appendix in enumerate(appendices, start=1):
        out.append(title_text(appendix, n if len(appendices) > 1 else None))
        for block in appendix.blocks:
            if isinstance(block, Table):
                if block.caption:
                    out.append(block.caption)
                anchor_of, covered = rules.spans(block.merges)
                del anchor_of
                for r, row in enumerate(block.grid):
                    for c, cell in enumerate(row):
                        if (r, c) not in covered:
                            out.extend(cell.split("\n") if cell else [])
            else:
                out.append(block.text)
    return [hwpx_bold.strip_marks(sanitize(x)) for x in out]


# ── header.xml 에 더하는 모양 ──────────────────────────────
def _para_shape(header: Header, base_id: str, *, align: str, spacing: int, keep_next: bool) -> str:
    """바탕 단락 모양에서 정렬·여백 0·줄 간격·제목 번호 없음·쪽 나눔 없음을 명시한 모양의 id."""
    xml = header.paras.get(base_id)
    if xml is None:
        raise AppendixRejected("단락 모양을 만들 수 없습니다.")
    xml = re.sub(r'(<hh:align horizontal=")[A-Z_]+"', rf'\g<1>{align}"', xml, count=1)
    xml = re.sub(r'(<hc:(?:intent|left|right|prev|next) value=")-?\d+"', r'\g<1>0"', xml)
    xml = re.sub(
        r'(<hh:lineSpacing type=")[A-Z_]+(" value=")\d+"', rf'\g<1>PERCENT\g<2>{spacing}"', xml
    )
    xml = re.sub(r"<hh:heading\b[^>]*/>", '<hh:heading type="NONE" idRef="0" level="0"/>', xml)
    for name, value in (
        ("widowOrphan", "0"),
        ("keepWithNext", "1" if keep_next else "0"),
        ("keepLines", "0"),
        ("pageBreakBefore", "0"),
    ):
        xml = re.sub(rf'(\b{name}=")[^"]*"', rf'\g<1>{value}"', xml)
    return header._find_or_add(xml, header.paras, header._para_index, header._new_paras)  # noqa: SLF001


def _char_shape(header: Header, base_id: str, *, height: int, bold: bool) -> str:
    """본문 글자 모양(글꼴)에서 크기·보통/굵게·검정·꾸밈 없음을 명시한 모양의 id."""
    xml = header.chars.get(base_id)
    if xml is None:
        raise AppendixRejected("글자 모양을 만들 수 없습니다.")
    xml = re.sub(r'(<hh:charPr id="\d+"[^>]*?\bheight=")\d+"', rf'\g<1>{height}"', xml, count=1)
    for tag in ("bold", "italic", "supscript", "subscript", "emboss", "engrave"):
        xml = xml.replace(f"<hh:{tag}/>", "")
    xml = re.sub(r'(<hh:charPr\b[^>]*?\btextColor=")[^"]*"', r'\g<1>#000000"', xml, count=1)
    xml = re.sub(r'(<hh:charPr\b[^>]*?\bshadeColor=")[^"]*"', r'\g<1>none"', xml, count=1)
    xml = re.sub(r'(<hh:underline type=")[A-Z_]+"', r'\g<1>NONE"', xml)
    xml = re.sub(r'(<hh:strikeout shape=")[A-Z_]+"', r'\g<1>NONE"', xml)
    xml = re.sub(r'(<hh:outline type=")[A-Z_]+"', r'\g<1>NONE"', xml)
    xml = re.sub(r'(<hh:shadow type=")[A-Z_]+"', r'\g<1>NONE"', xml)
    if bold:  # OWPML 순서: … italic, bold, underline … — underline 앞에 넣는다
        at = xml.find("<hh:underline")
        at = at if at >= 0 else xml.rfind("</hh:charPr>")
        if at < 0:
            raise AppendixRejected("글자 모양을 만들 수 없습니다.")
        xml = xml[:at] + "<hh:bold/>" + xml[at:]
    return header._find_or_add(xml, header.chars, header._char_index, header._new_chars)  # noqa: SLF001


def _border_fill_xml(fill: str | None) -> str:
    brush = (
        f'<hc:fillBrush><hc:winBrush faceColor="{fill}" hatchColor="#FF000000" alpha="0"/>'
        "</hc:fillBrush>"
        if fill
        else ""
    )
    return (
        '<hh:borderFill id="0" threeD="0" shadow="0" centerLine="NONE" breakCellSeparateLine="0">'
        '<hh:slash type="NONE" Crooked="0" isCounter="0"/>'
        '<hh:backSlash type="NONE" Crooked="0" isCounter="0"/>'
        f"<hh:leftBorder {BORDER}/><hh:rightBorder {BORDER}/>"
        f"<hh:topBorder {BORDER}/><hh:bottomBorder {BORDER}/>"
        f'<hh:diagonal type="SOLID" width="0.1 mm" color="#000000"/>{brush}</hh:borderFill>'
    )


def _with_id(xml: str, new_id: int | str) -> str:
    return re.sub(r'id="\d+"', f'id="{new_id}"', xml, count=1)


def _ensure_border_fills(header_xml: str, wanted: Sequence[str]) -> tuple[str, list[str]]:
    """테두리 모양들의 id — 같은 모양이 있으면 그것, 없으면 끝에 더한다. (header XML, id 목록)."""
    if "</hh:borderFills>" not in header_xml:
        raise AppendixRejected("테두리 모양 목록이 없는 문서입니다.")
    existing = {m.group(1): _with_id(m.group(0), 0) for m in _BORDER_FILL.finditer(header_xml)}
    index = {xml: i for i, xml in existing.items()}
    next_id = max((int(i) for i in existing), default=0) + 1
    ids: list[str] = []
    added: list[str] = []
    for xml in wanted:
        if xml not in index:
            index[xml] = str(next_id)
            added.append(_with_id(xml, next_id))
            next_id += 1
        ids.append(index[xml])
    return _append(header_xml, "hh:borderFills", added), ids


@dataclass(frozen=True)
class _Shapes:
    title: tuple[str, str]  # (단락 모양, 글자 모양)
    headings: dict[int, tuple[str, str]]
    note: tuple[str, str]
    caption: tuple[str, str]
    holder: tuple[str, str]
    cell: dict[str, str]  # 정렬 → 단락 모양
    cell_char: str
    border: str
    border_head: str


def _base_para(header: Header) -> str:
    """바탕 단락 모양 — id 0(바탕글), 없으면 가장 작은 id."""
    if "0" in header.paras:
        return "0"
    if not header.paras:
        raise AppendixRejected("단락 모양이 없는 문서입니다.")
    return min(header.paras, key=int)


def _body_char(section_xml: str, header: Header) -> str:
    """양식 본문의 글자 모양 — 첫 항목("가. …") 단락의 글자, 없으면 표 밖 첫 글자, 없으면 id 0."""
    first: str | None = None
    for p in scan(section_xml):
        if p.depth != 0 or p.cell is not None or p.container:
            continue
        para = section_xml[p.start : p.end]
        runs = [r for r in _visible_runs(para) if r in header.chars]
        if not runs:
            continue
        if classify(para_text(para)) == "item":
            return runs[0]
        first = first or runs[0]
    if first is not None:
        return first
    if "0" in header.chars:
        return "0"
    if not header.chars:
        raise AppendixRejected("글자 모양이 없는 문서입니다.")
    return min(header.chars, key=int)


def _shapes(header: Header, section_xml: str, border: str, border_head: str) -> _Shapes:
    base = _base_para(header)
    char = _body_char(section_xml, header)

    def para(align: str, spacing: int, keep_next: bool = False) -> str:
        return _para_shape(header, base, align=align, spacing=spacing, keep_next=keep_next)

    cell_char = _char_shape(header, char, height=CELL_HEIGHT, bold=False)
    return _Shapes(
        title=(
            para("CENTER", TEXT_SPACING, True),
            _char_shape(header, char, height=TITLE_HEIGHT, bold=True),
        ),
        headings={
            level: (
                para("LEFT", TEXT_SPACING, True),
                _char_shape(header, char, height=height, bold=True),
            )
            for level, height in HEADING_HEIGHTS.items()
        },
        note=(
            para("JUSTIFY", CELL_SPACING),
            _char_shape(header, char, height=NOTE_HEIGHT, bold=False),
        ),
        caption=(
            para("RIGHT", CELL_SPACING, True),
            _char_shape(header, char, height=NOTE_HEIGHT, bold=False),
        ),
        holder=(para("LEFT", HOLDER_SPACING), cell_char),
        cell={name: para(value, CELL_SPACING) for name, value in _ALIGN.items()},
        cell_char=cell_char,
        border=border,
        border_head=border_head,
    )


# ── 조각 만들기 ───────────────────────────────────────────
class _Builder:
    def __init__(self, shapes: _Shapes, width: int, z_order: int):
        self.s = shapes
        self.width = width
        self._para = 0
        self._table = 0
        self._z = z_order

    def _pid(self) -> int:
        self._para += 1
        return APPENDIX_PARA_ID_BASE + self._para

    def paragraph(self, text: str, shape: tuple[str, str], *, page_break: bool = False) -> str:
        para, char = shape
        run = (
            f'<hp:run charPrIDRef="{char}"><hp:t>{_t(text)}</hp:t></hp:run>'
            if text
            else f'<hp:run charPrIDRef="{char}"/>'
        )
        return (
            f'<hp:p id="{self._pid()}" paraPrIDRef="{para}" styleIDRef="0" '
            f'pageBreak="{1 if page_break else 0}" columnBreak="0" merged="0">{run}</hp:p>'
        )

    def appendix(self, appendix: Appendix, number: int | None) -> str:
        out = [self.paragraph(title_text(appendix, number), self.s.title, page_break=True)]
        out.append(self.paragraph("", self.s.note))
        for block in appendix.blocks:
            if isinstance(block, Heading):
                out.append(self.paragraph(block.text, self.s.headings[block.level]))
            elif isinstance(block, Note):
                out.append(self.paragraph(block.text, self.s.note))
            else:
                if block.caption:
                    out.append(self.paragraph(block.caption, self.s.caption))
                out.append(self.table(block))
                out.append(self.paragraph("", self.s.note))
        return "".join(out)

    def _cell_lines(self, text: str, width: int) -> int:
        """칸 글이 차지할 줄 수 어림 (한/글이 열 때 다시 배치한다 — 처음 높이만 정한다)."""
        inner = max(width - 2 * CELL_MARGIN_X, 1)
        per_line = max(inner // (CELL_HEIGHT // 2), 1)  # 반각 글자 수
        return sum(
            max(1, math.ceil(rules.text_units(line) / per_line)) for line in text.split("\n")
        )

    def table(self, table: Table) -> str:
        grid = table.grid
        n_rows, n_cols = len(grid), len(table.columns)
        try:
            widths = rules.column_widths(
                self.width, [(c.width_mm, c.weight) for c in table.columns]
            )
        except ValueError as exc:
            raise AppendixRejected("표의 열 폭을 정할 수 없습니다.") from exc
        anchors, covered = rules.spans(table.merges)
        line_height = round(CELL_HEIGHT * CELL_SPACING / 100)
        heights = [line_height + 2 * CELL_MARGIN_Y] * n_rows
        for r in range(n_rows):
            for c in range(n_cols):
                if (r, c) in covered:
                    continue
                row_span, col_span = anchors.get((r, c), (1, 1))
                if row_span != 1:
                    continue
                lines = self._cell_lines(grid[r][c], sum(widths[c : c + col_span]))
                heights[r] = max(heights[r], lines * line_height + 2 * CELL_MARGIN_Y)
        self._table += 1
        self._z += 1
        rows: list[str] = []
        for r in range(n_rows):
            cells: list[str] = []
            head = r < table.header_rows
            for c in range(n_cols):
                if (r, c) in covered:
                    continue
                row_span, col_span = anchors.get((r, c), (1, 1))
                align = "center" if head else table.columns[c].align
                shape = (self.s.cell[align], self.s.cell_char)
                paras = "".join(self.paragraph(line, shape) for line in grid[r][c].split("\n"))
                cells.append(
                    f'<hp:tc name="" header="{1 if head else 0}" hasMargin="0" protect="0" '
                    f'editable="0" dirty="0" '
                    f'borderFillIDRef="{self.s.border_head if head else self.s.border}">'
                    '<hp:subList id="" textDirection="HORIZONTAL" lineWrap="BREAK" '
                    'vertAlign="CENTER" linkListIDRef="0" linkListNextIDRef="0" textWidth="0" '
                    f'textHeight="0" hasTextRef="0" hasNumRef="0">{paras}</hp:subList>'
                    f'<hp:cellAddr colAddr="{c}" rowAddr="{r}"/>'
                    f'<hp:cellSpan colSpan="{col_span}" rowSpan="{row_span}"/>'
                    f'<hp:cellSz width="{sum(widths[c : c + col_span])}" '
                    f'height="{sum(heights[r : r + row_span])}"/>'
                    f'<hp:cellMargin left="{CELL_MARGIN_X}" right="{CELL_MARGIN_X}" '
                    f'top="{CELL_MARGIN_Y}" bottom="{CELL_MARGIN_Y}"/></hp:tc>'
                )
            rows.append(f"<hp:tr>{''.join(cells)}</hp:tr>")
        para, char = self.s.holder
        return (
            f'<hp:p id="{self._pid()}" paraPrIDRef="{para}" styleIDRef="0" pageBreak="0" '
            f'columnBreak="0" merged="0"><hp:run charPrIDRef="{char}">'
            f'<hp:tbl id="{APPENDIX_TABLE_ID_BASE + self._table}" zOrder="{self._z}" '
            'numberingType="TABLE" textWrap="TOP_AND_BOTTOM" textFlow="BOTH_SIDES" lock="0" '
            'dropcapstyle="None" pageBreak="CELL" repeatHeader="1" '
            f'rowCnt="{n_rows}" colCnt="{n_cols}" cellSpacing="0" '
            f'borderFillIDRef="{self.s.border}" noAdjust="0">'
            f'<hp:sz width="{sum(widths)}" widthRelTo="ABSOLUTE" height="{sum(heights)}" '
            'heightRelTo="ABSOLUTE" protect="0"/>'
            # 흐르는 표 — 글자처럼 취급한 표("1")는 한/글이 쪽에서 나누지 않아 긴 표가 잘린다
            '<hp:pos treatAsChar="0" affectLSpacing="0" flowWithText="1" allowOverlap="0" '
            'holdAnchorAndSO="0" vertRelTo="PARA" horzRelTo="PARA" vertAlign="TOP" '
            'horzAlign="LEFT" vertOffset="0" horzOffset="0"/>'
            '<hp:outMargin left="0" right="0" top="0" bottom="0"/>'
            f'<hp:inMargin left="{CELL_MARGIN_X}" right="{CELL_MARGIN_X}" '
            f'top="{CELL_MARGIN_Y}" bottom="{CELL_MARGIN_Y}"/>'
            f"{''.join(rows)}</hp:tbl></hp:run></hp:p>"
        )


def body_width(section_xmls: Sequence[str]) -> int:
    """별첨이 들어갈 본문 폭(HWPUNIT) — 마지막 섹션의 쪽 정의, 없으면 앞 섹션, 없으면 A4 어림."""
    for xml in reversed(section_xmls):
        page = page_geometry(xml)
        if page is not None and page.text_width > 0:
            return page.text_width
    return FALLBACK_BODY_WIDTH


def _fragment_lines(fragment: str) -> list[str]:
    """붙인 조각을 defusedxml 로 다시 읽은 글줄 (단락 순서, 빈 단락 제외)."""
    import defusedxml.ElementTree as DET

    ns = "http://www.hancom.co.kr/hwpml/2011/paragraph"
    root = DET.fromstring(f'<r xmlns:hp="{ns}">{fragment}</r>')
    out: list[str] = []
    for p in root.iter(f"{{{ns}}}p"):
        runs = [c for c in p if c.tag == f"{{{ns}}}run"]
        if any(g.tag == f"{{{ns}}}tbl" for r in runs for g in r):
            continue  # 표를 품은 단락 — 글은 칸 안의 단락이 낸다
        text = "".join(t.text or "" for r in runs for t in r if t.tag == f"{{{ns}}}t")
        if text:
            out.append(text)
    return out


class HwpxAppendix:
    """AppendixRendererPort 구현 — 제안서 HWPX 끝에 별첨을 붙인다."""

    def __init__(self, *, max_appendices: int = MAX_APPENDICES):
        self.max_appendices = max_appendices

    def __repr__(self) -> str:
        return "HwpxAppendix()"

    def attach(self, data: bytes, appendices: Sequence[Appendix]) -> bytes:
        if not appendices:
            return data
        if len(appendices) > self.max_appendices:
            raise AppendixRejected(f"별첨은 {self.max_appendices}개까지 붙일 수 있습니다.")
        try:  # 정리·상한 검사를 다시 지난다 — 검증을 건너뛰고 만든 값이 들어올 길을 막는다
            items = [Appendix.model_validate(a.model_dump(mode="python")) for a in appendices]
        except (ValueError, AttributeError) as exc:
            raise AppendixRejected("별첨의 꼴이 올바르지 않습니다.") from exc
        try:
            infos, parts = _read(data)
        except Exception as exc:  # noqa: BLE001 — zip 이 아니다
            raise AppendixRejected("제안서 파일을 열 수 없습니다.") from exc
        names = sorted(
            (n for n in parts if _SECTION.fullmatch(n)),
            key=lambda n: int(_SECTION.fullmatch(n).group(1)),  # type: ignore[union-attr]
        )
        if not names or HEADER_PATH not in parts:
            raise AppendixRejected("제안서 파일의 구조를 읽을 수 없습니다.")
        try:
            sections = [parts[n].decode("utf-8") for n in names]
            header_xml = parts[HEADER_PATH].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AppendixRejected("제안서 파일의 글자 꼴을 읽을 수 없습니다.") from exc
        last = sections[-1]
        at = last.rfind(_SEC_CLOSE)
        if at < 0 or last[at + len(_SEC_CLOSE) :].strip():
            raise AppendixRejected("제안서 파일의 끝을 찾을 수 없습니다.")

        header_xml, (border, border_head) = _ensure_border_fills(
            header_xml, [_border_fill_xml(None), _border_fill_xml(HEAD_FILL)]
        )
        header = Header(header_xml)
        shapes = _shapes(header, last, border, border_head)
        z_order = max((int(z) for x in sections for z in _Z_ORDER.findall(x)), default=0)
        builder = _Builder(shapes, body_width(sections), z_order)
        numbered = len(items) > 1
        fragment = "".join(
            builder.appendix(a, n if numbered else None) for n, a in enumerate(items, start=1)
        )
        if _fragment_lines(fragment) != expected_lines(items):
            raise AppendixRejected("별첨의 글이 넣은 그대로 들어가지 않았습니다.")

        out_parts = dict(parts)
        out_parts[names[-1]] = (last[:at] + fragment + last[at:]).encode("utf-8")
        out_parts[HEADER_PATH] = header.render().encode("utf-8")
        out = _write(infos, out_parts)
        verify_hwpx(out)
        check_only_appended(data, out)
        return out


def check_only_appended(before: bytes, after: bytes) -> None:
    """붙이기 전후를 견준다 — 항목 목록·순서가 같고, 섹션은 끝 태그 앞까지 글자 하나까지 같고,
    header 와 마지막 섹션 말고는 바이트가 같아야 한다. 어긋나면 `AppendixRejected`."""
    infos_a, a = _read(before)
    infos_b, b = _read(after)
    if [i.filename for i in infos_a] != [i.filename for i in infos_b]:
        raise AppendixRejected("제안서 파일의 항목 목록이 바뀌었습니다.")
    sections = sorted(
        (n for n in a if _SECTION.fullmatch(n)),
        key=lambda n: int(_SECTION.fullmatch(n).group(1)),  # type: ignore[union-attr]
    )
    for name in a:
        if name == HEADER_PATH or (sections and name == sections[-1]):
            continue
        if a[name] != b[name]:
            raise AppendixRejected("별첨과 무관한 항목이 바뀌었습니다.")
    if HEADER_PATH in a:  # header 에는 모양을 더하기만 한다 — 있던 모양은 그대로
        old_header = a[HEADER_PATH].decode("utf-8")
        new_header = b[HEADER_PATH].decode("utf-8")
        for m in _HEADER_SHAPE.finditer(old_header):
            if m.group(0) not in new_header:
                raise AppendixRejected("제안서의 기존 모양이 바뀌었습니다.")
    if sections:
        old = a[sections[-1]].decode("utf-8")
        new = b[sections[-1]].decode("utf-8")
        cut = old.rfind(_SEC_CLOSE)
        if cut < 0 or not new.startswith(old[:cut]) or not new.endswith(old[cut:]):
            raise AppendixRejected("제안서 본문이 바뀌었습니다.")
