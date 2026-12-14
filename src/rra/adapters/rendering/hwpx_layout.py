"""HWPX 쪽 배치 어림 — 단락·표가 쪽의 어느 높이에 놓이는지 계산한다 (ADR 0079).

서버에는 한/글이 없어 실제 배치를 볼 수 없다. 대신 양식의 용지·여백(secPr)과 단락·글자 모양
(header.xml)으로 줄 수와 줄 높이를 계산해 위에서부터 쌓는다. 그림을 넣기 전에 "그림 앞까지 쪽에
남는 높이" 를 알아 그림 크기를 정하는 데 쓴다 (`plan_figures`).

모형 (한/글이 저장한 파일의 줄 배치 기록 `<hp:lineseg>` 로 맞추고 확인했다 —
tools/hwpx_layout_check.py):
- 줄 높이 = 그 단락에서 가장 큰 글자 크기 × 줄 간격(%). 한/글 기록과 같다(vertsize + spacing).
- 줄 폭: 첫 줄 = 본문 폭 − 왼쪽 − 오른쪽 − 들여쓰기(양수), 둘째 줄부터 = 본문 폭 − 왼쪽 − 오른쪽 −
  내어쓰기(음수 들여쓰기의 크기).
- 글자 폭: 한글·한자·전각 = 글자 크기, 영문·숫자·반각 기호 = 0.5 배, 공백 = 0.4 배.
- 줄바꿈: 단락 모양의 `breakNonLatinWord` 가 KEEP_WORD 면 어절 단위, 아니면 글자 단위.
- 표: 줄마다 높이 = max(칸에 적힌 높이, 칸 안 단락 높이 합 + 칸 위아래 여백).
- 쪽: 본문 높이 = 용지 높이 − 위·아래 여백 − 머리말·꼬리말. 줄이 넘치면 다음 쪽 맨 위부터.

어림이다 — 글꼴마다 영문·숫자 폭이 다르고, 한/글의 양쪽 정렬은 공백을 조금 줄이기도 한다. 그래서
그림 크기를 정할 때 허용 오차만큼 여유를 둔다. 글자는 읽되(폭 계산) 밖으로 내보내지 않는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from xml.sax.saxutils import unescape

from rra.adapters.rendering.hwpx_format import _margin_part

LATIN_WIDTH = 0.5  # 영문·숫자·반각 기호의 폭 (글자 크기 배수)
SPACE_WIDTH = 0.4  # 공백의 폭
DEFAULT_HEIGHT = 1000  # 글자 모양을 못 읽을 때 (10pt)
DEFAULT_SPACING = 160

_PAGE = re.compile(r"<hp:pagePr\b[^>]*>")
_MARGIN = re.compile(r"<hp:margin\b[^>]*>")
_CHAR_PR = re.compile(r'<hh:charPr id="(\d+)"[^>]*?\bheight="(\d+)"[^>]*>(.*?)</hh:charPr>', re.S)
_PARA_PR = re.compile(r'<hh:paraPr id="(\d+)"[^>]*>.*?</hh:paraPr>', re.S)
_TAG = re.compile(
    r"<hp:p\s[^>]*>|</hp:p>|<hp:tbl\b[^>]*>|</hp:tbl>|<hp:tr\b[^>]*>|</hp:tr>|<hp:tc\b[^>]*>|</hp:tc>"
)
_RUN = re.compile(r'<hp:run charPrIDRef="(\d+)"(?:/>|[^>]*>(.*?)</hp:run>)', re.S)
_T = re.compile(r"<hp:t>([^<]*)</hp:t>")
_PIC_SZ = re.compile(r'<hp:curSz width="(\d+)" height="(\d+)"')
_CELL_SZ = re.compile(r'<hp:cellSz width="(\d+)" height="(\d+)"')
_CELL_MARGIN = re.compile(r'<hp:cellMargin left="(\d+)" right="(\d+)" top="(\d+)" bottom="(\d+)"')
_CELL_SPAN = re.compile(r'<hp:cellSpan colSpan="(\d+)" rowSpan="(\d+)"')


def _attr(tag: str, name: str, default: int = 0) -> int:
    m = re.search(rf'\b{name}="(-?\d+)"', tag)
    return int(m.group(1)) if m else default


@dataclass(frozen=True)
class PageBox:
    """쪽의 본문 영역 (HWPUNIT)."""

    text_width: int
    body_height: int


def page_box(section_xml: str) -> PageBox | None:
    page = _PAGE.search(section_xml)
    if page is None:
        return None
    margin = _MARGIN.search(section_xml, page.end())
    m = margin.group(0) if margin else ""
    width = (
        _attr(page.group(0), "width") - _attr(m, "left") - _attr(m, "right") - _attr(m, "gutter")
    )
    height = (
        _attr(page.group(0), "height")
        - _attr(m, "top")
        - _attr(m, "bottom")
        - _attr(m, "header")
        - _attr(m, "footer")
    )
    if width <= 0 or height <= 0:
        return None
    return PageBox(width, height)


@dataclass(frozen=True)
class ParaStyle:
    left: int = 0
    right: int = 0
    intent: int = 0
    prev: int = 0
    next: int = 0
    spacing_type: str = "PERCENT"
    spacing: int = DEFAULT_SPACING
    keep_word: bool = True
    page_break_before: bool = False

    def pitch(self, height: int) -> int:
        """글자 크기 height 인 줄 하나의 높이(줄 간격 포함)."""
        if self.spacing_type == "PERCENT":
            return round(height * self.spacing / 100)
        if self.spacing_type == "FIXED":
            return self.spacing
        return height + self.spacing  # BETWEEN_LINES·AT_LEAST — 글자 높이 + 값으로 어림

    def gap(self, height: int) -> int:
        """줄 높이에서 글자 높이를 뺀 것 — 그림 줄 아래에 붙는 줄 간격."""
        return max(0, self.pitch(height) - height)


class Styles:
    """header.xml 의 글자 크기·단락 모양."""

    def __init__(self, header_xml: str):
        self.heights: dict[str, int] = {}
        self.widths: dict[str, float] = {}  # 글자 폭 배수 = 장평(%) × (1 + 자간(%))
        for m in _CHAR_PR.finditer(header_xml):
            self.heights[m.group(1)] = int(m.group(2))
            ratio = re.search(r'<hh:ratio hangul="(-?\d+)"', m.group(3))
            gap = re.search(r'<hh:spacing hangul="(-?\d+)"', m.group(3))
            factor = (int(ratio.group(1)) if ratio else 100) / 100
            self.widths[m.group(1)] = factor * (1 + (int(gap.group(1)) if gap else 0) / 100)
        self.paras: dict[str, ParaStyle] = {}
        for m in _PARA_PR.finditer(header_xml):
            xml = m.group(0)
            part = _margin_part(xml)

            def get(tag: str, part: str = part) -> int:
                found = re.search(rf'<hc:{tag} value="(-?\d+)"', part)
                return int(found.group(1)) if found else 0

            spacing = re.search(
                r'<hh:lineSpacing type="([A-Z_]+)" value="(\d+)"', part
            ) or re.search(r'<hh:lineSpacing type="([A-Z_]+)" value="(\d+)"', xml)
            self.paras[m.group(1)] = ParaStyle(
                left=get("left"),
                right=get("right"),
                intent=get("intent"),
                prev=get("prev"),
                next=get("next"),
                spacing_type=spacing.group(1) if spacing else "PERCENT",
                spacing=int(spacing.group(2)) if spacing else DEFAULT_SPACING,
                keep_word='breakNonLatinWord="KEEP_WORD"' in xml,
                page_break_before='pageBreakBefore="1"' in xml,
            )

    def height(self, char_id: str) -> int:
        return self.heights.get(char_id, DEFAULT_HEIGHT)

    def advance(self, char_id: str) -> float:
        """글자 하나의 폭 = 글자 크기 × 장평 × (1 + 자간)."""
        return self.heights.get(char_id, DEFAULT_HEIGHT) * self.widths.get(char_id, 1.0)

    def para(self, para_id: str) -> ParaStyle:
        return self.paras.get(para_id, ParaStyle())


def read_parts(data: bytes) -> tuple[str, str]:
    """HWPX bytes → (section0.xml, header.xml)."""
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return (
            zf.read("Contents/section0.xml").decode("utf-8"),
            zf.read("Contents/header.xml").decode("utf-8"),
        )


def char_width(ch: str) -> float:
    """글자 폭 (글자 크기 배수)."""
    if ch == " ":
        return SPACE_WIDTH
    code = ord(ch)
    if code < 0x250:  # 영문·숫자·반각 기호·라틴 확장
        return LATIN_WIDTH
    if code in (0x2018, 0x2019, 0x201C, 0x201D, 0x00B7, 0x2022):  # 따옴표·가운뎃점
        return LATIN_WIDTH
    return 1.0


def wrap(
    text: str, heights: list[float], first: float, rest: float, *, keep_word: bool
) -> list[int]:
    """줄 시작 위치(글자 번호) 목록. heights = 글자마다의 전각 폭(HWPUNIT), first·rest = 첫 줄·둘째
    줄부터의 폭."""
    starts = [0]
    used = 0.0
    avail = max(first, 1.0)

    def width_of(a: int, b: int) -> float:
        return sum(char_width(text[i]) * heights[i] for i in range(a, b))

    if keep_word:
        for m in re.finditer(r"\S+\s*", text):
            word_end = m.start() + len(m.group(0).rstrip(" "))
            w = width_of(m.start(), word_end)
            if used > 0 and used + w > avail:
                starts.append(m.start())
                used, avail = 0.0, max(rest, 1.0)
            if w > avail:  # 어절 하나가 줄보다 길다 — 글자 단위로 넘긴다
                run = 0.0
                for i in range(m.start(), word_end):
                    cw = char_width(text[i]) * heights[i]
                    if run > 0 and run + cw > avail:
                        starts.append(i)
                        run, avail = 0.0, max(rest, 1.0)
                    run += cw
                used = run + width_of(word_end, m.end())
            else:
                used += w + width_of(word_end, m.end())
        return starts
    for i, ch in enumerate(text):
        cw = char_width(ch) * heights[i]
        if used > 0 and ch != " " and used + cw > avail:
            starts.append(i)
            used, avail = 0.0, max(rest, 1.0)
        used += cw
    return starts


@dataclass
class Block:
    """쪽에 쌓이는 한 덩어리 — 글 단락(줄들), 표(줄 = 표의 가로줄), 그림 단락(줄 하나)."""

    kind: str  # text | table | pic | marker
    lines: list[int]  # 줄마다의 높이(줄 간격 포함)
    prev: int = 0
    next: int = 0
    text: str = ""  # marker 식별용(그림 표식 글) — 그 밖에는 비운다
    para_id: str = ""
    char_height: int = DEFAULT_HEIGHT
    start: int = 0  # section XML 안의 위치 (검증 도구가 한/글 기록과 맞춰 본다)
    end: int = 0
    table_height: int = 0  # 표 덩어리일 때 표만의 높이 (검증용)
    page_break: bool = (
        False  # 이 단락 앞에서 쪽을 넘긴다 (단락의 pageBreak·단락 모양의 pageBreakBefore)
    )


def _paragraph(para_xml: str, styles: Styles, width: int) -> tuple[list[int], ParaStyle, str, int]:
    """글 단락 → (줄 높이들, 단락 모양, 글, 가장 큰 글자 크기)."""
    head = para_xml[: para_xml.find(">") + 1]
    style = styles.para(str(_attr(head, "paraPrIDRef")))
    text = ""
    advances: list[float] = []
    biggest = 0  # 줄 높이는 글자가 없는 조각(run)의 글자 크기도 따른다 (한/글 기록과 같다)
    for m in _RUN.finditer(para_xml):
        biggest = max(biggest, styles.height(m.group(1)))
        piece = unescape("".join(_T.findall(m.group(2) or "")))
        text += piece
        advances += [styles.advance(m.group(1))] * len(piece)
    if not biggest:
        biggest = DEFAULT_HEIGHT
    inner = width - style.left - style.right
    first = inner - max(style.intent, 0)
    rest = inner - max(-style.intent, 0)
    count = len(wrap(text, advances, first, rest, keep_word=style.keep_word)) if text else 1
    return [style.pitch(biggest)] * count, style, text, biggest


def _table_rows(tbl_xml: str, styles: Styles) -> list[int]:
    """표의 가로줄 높이들 — 칸에 적힌 높이와 칸 안 글 높이 중 큰 쪽. 칸 안 글 높이 = 줄 높이 합 −
    마지막 줄의 줄 간격 + 칸 위아래 여백 (원본 양식의 표 높이 기록과 맞는다)."""
    rows: list[int] = []
    for row in re.finditer(r"<hp:tr\b[^>]*>(.*?)</hp:tr>", tbl_xml, re.S):
        tallest = 0
        for cell in re.finditer(r"<hp:tc\b[^>]*>(.*?)</hp:tc>", row.group(1), re.S):
            body = cell.group(1)
            size = _CELL_SZ.search(body)
            margin = _CELL_MARGIN.search(body)
            span = _CELL_SPAN.search(body)
            if span and int(span.group(2)) > 1:
                continue  # 세로로 합친 칸은 한 줄의 높이를 정하지 않는다
            declared = int(size.group(2)) if size else 0
            inner_w = (int(size.group(1)) if size else 0) - (
                int(margin.group(1)) + int(margin.group(2)) if margin else 0
            )
            content = 0
            last_gap = 0
            for para in re.finditer(r"<hp:p\s[^>]*>(?:(?!<hp:p\s).)*?</hp:p>", body, re.S):
                lines, style, _text, glyph = _paragraph(para.group(0), styles, max(inner_w, 1))
                content += style.prev + sum(lines) + style.next
                last_gap = style.gap(glyph)
            content -= last_gap
            content += (int(margin.group(3)) + int(margin.group(4))) if margin else 0
            tallest = max(tallest, declared, content)
        rows.append(tallest)
    return rows


def blocks(
    section_xml: str, styles: Styles, box: PageBox, *, marker_prefix: str = ""
) -> list[Block]:
    """섹션의 맨 위 단락들을 쌓는 순서대로. 표를 품은 단락은 표 한 덩어리(가로줄 단위)."""
    out: list[Block] = []
    depth = 0
    start = 0
    for m in _TAG.finditer(section_xml):
        tag = m.group(0)
        if tag.startswith("<hp:p"):
            if depth == 0:
                start = m.start()
            depth += 1
        elif tag == "</hp:p>":
            depth -= 1
            if depth != 0:
                continue
            para_xml = section_xml[start : m.end()]
            head = para_xml[: para_xml.find(">") + 1]
            para_id = str(_attr(head, "paraPrIDRef"))
            style = styles.para(para_id)
            common = {
                "para_id": para_id,
                "start": start,
                "end": m.end(),
                "page_break": 'pageBreak="1"' in head or style.page_break_before,
            }
            if "<hp:tbl" in para_xml:
                rows = _table_rows(para_xml, styles)
                table_height = sum(rows)
                # 표는 그 단락의 한 줄이다(줄 높이 = 표 높이 + 줄 간격). 표 앞뒤에 글자(공백 포함)가
                # 있으면 그 글이 따로 한 줄씩 놓인다 — 원본 양식의 줄 배치 기록과 같다
                at = para_xml.find("<hp:tbl")
                end = para_xml.rfind("</hp:tbl>")
                before = "".join(_T.findall(para_xml[:at]))
                after = "".join(_T.findall(para_xml[end:]))
                own = para_xml[:at] + para_xml[end + len("</hp:tbl>") :]
                _lines, _style, _text, glyph = _paragraph(own, styles, box.text_width)
                text_line = style.pitch(glyph)
                rows[-1] += style.gap(glyph)
                rows = [*([text_line] if before else []), *rows, *([text_line] if after else [])]
                out.append(
                    Block(
                        "table",
                        rows,
                        style.prev,
                        style.next,
                        table_height=table_height,
                        **common,
                    )
                )
                continue
            pic = _PIC_SZ.search(para_xml) if "<hp:pic" in para_xml else None
            lines, style, text, height = _paragraph(para_xml, styles, box.text_width)
            if pic is not None:
                out.append(
                    Block(
                        "pic",
                        [int(pic.group(2)) + style.gap(height)],
                        style.prev,
                        style.next,
                        char_height=height,
                        **common,
                    )
                )
                continue
            kind = "marker" if marker_prefix and marker_prefix in text else "text"
            out.append(
                Block(
                    kind,
                    lines,
                    style.prev,
                    style.next,
                    text=text if kind == "marker" else "",
                    char_height=height,
                    **common,
                )
            )
    return out


@dataclass
class Flow:
    """쪽에 쌓아 가는 상태."""

    height: int  # 쪽 본문 높이
    page: int = 1
    y: int = 0
    blanks: list[int] = field(default_factory=list)  # 끝난 쪽마다 아래에 남은 높이

    @property
    def remaining(self) -> int:
        return self.height - self.y

    def new_page(self) -> None:
        self.blanks.append(max(0, self.height - self.y))
        self.page += 1
        self.y = 0

    def place(self, block: Block) -> tuple[int, int]:
        """덩어리를 놓고 (시작 쪽, 시작 높이)를 돌려준다."""
        if block.page_break and self.y > 0:
            self.new_page()
        if self.y > 0:
            self.y += block.prev
        first: tuple[int, int] | None = None
        for pitch in block.lines:
            glyph = min(pitch, block.char_height) if block.kind == "text" else pitch
            if self.y > 0 and self.y + glyph > self.height:
                self.new_page()
            if first is None:
                first = (self.page, self.y)
            self.y += pitch
        self.y += block.next
        return first or (self.page, self.y)

    def finish(self) -> list[int]:
        return [*self.blanks, max(0, self.height - self.y)]


@dataclass(frozen=True)
class FillRules:
    """그림 크기 규칙 (config/figures.yaml `page_fill`)."""

    min_width_share: float = 0.78  # 본문 폭 대비 — 이보다 줄여야 하면 다음 쪽으로 넘긴다
    max_height_share: float = 0.45  # 쪽 본문 높이 대비 그림 최대 높이
    tolerance_share: float = 0.03  # 쪽 본문 높이 대비 — 계산 오차 여유(남은 높이에서 뺀다)


@dataclass(frozen=True)
class FigureRequest:
    marker: str  # 그림 표식 글 (단락 글 전체)
    ratio: float  # 세로 / 가로
    caption_lines: int = 1  # 그림 아래 줄 수 (캡션 + 출처·안내 줄)
    max_width: int | None = None  # 이 그림 자리의 폭 한도 (없으면 본문 폭)
    min_width_share: float | None = None  # 이 그림만의 최소 폭 비율 (그림 안 글씨 크기에서 계산)


@dataclass(frozen=True)
class FigurePlan:
    marker: str
    width: int
    height: int
    page_break: bool  # 그림 단락 앞에서 쪽을 넘긴다
    reason: str  # full(본문 폭 한도) | shrunk(남은 공간에 맞춰 줄임) | next_page(다음 쪽으로 넘김)
    page: int  # 그림이 놓이는 쪽
    remaining_before: int  # 그림 앞까지 그 쪽에 남은 높이
    default_width: int  # 조정 전 크기(본문 폭 기준)
    default_height: int


@dataclass(frozen=True)
class LayoutReport:
    pages: int
    blanks: list[int]  # 쪽마다 아래에 남는 높이 (마지막 쪽 포함)
    plans: list[FigurePlan]
    body_height: int


def plan_figures(
    section_xml: str,
    header_xml: str,
    figures: list[FigureRequest],
    rules: FillRules,
    *,
    marker_prefix: str,
    default_height_cap: int | None = None,
) -> LayoutReport | None:
    """그림 표식 단락마다 그 앞까지 쪽에 남는 높이를 계산해 그림 크기를 정한다.

    - 남은 높이에 본문 폭 한도 크기(높이 상한 안)가 들어가면 그 크기로.
    - 조금 모자라면 남은 높이에 맞춰 줄인다(가로세로 비율 유지) — 최소 폭 아래로는 줄이지 않는다.
    - 최소 폭으로도 안 들어가면 다음 쪽으로 넘기고 거기서 한도 크기로.
    남은 높이에서는 허용 오차를 빼고 본다(계산이 한두 줄 틀려도 그림이 밀려 빈 공간이 생기지 않게).
    """
    box = page_box(section_xml)
    if box is None:
        return None
    styles = Styles(header_xml)
    flow = Flow(box.body_height)
    tolerance = round(box.body_height * rules.tolerance_share)
    max_height = round(box.body_height * rules.max_height_share)
    plans: list[FigurePlan] = []
    for block in blocks(section_xml, styles, box, marker_prefix=marker_prefix):
        fig = None
        if block.kind == "marker":  # 표식 단락의 글은 "○ " 머리표 + 표식일 수 있다
            fig = next((f for f in figures if f.marker in block.text), None)
        if fig is None:
            flow.place(block)
            continue
        style = styles.para(block.para_id)
        line = style.pitch(block.char_height)  # 캡션 한 줄 (표식 단락과 같은 글자·줄 간격)
        extra = style.gap(block.char_height) + line * max(fig.caption_lines, 0)
        limit = min(fig.max_width or box.text_width, box.text_width)
        full_w = limit
        full_h = round(full_w * fig.ratio)
        if full_h > max_height:
            full_h = max_height
            full_w = round(full_h / fig.ratio)
        default_h = round(limit * fig.ratio)
        default_w = limit
        if default_height_cap and default_h > default_height_cap:
            default_h = default_height_cap
            default_w = round(default_h / fig.ratio)
        min_w = round(limit * (fig.min_width_share or rules.min_width_share))
        remaining = flow.remaining
        room = remaining - tolerance - extra
        page_break = False
        if flow.y == 0 or full_h <= room:
            width, height, reason = full_w, full_h, "full"
        elif room / fig.ratio >= min_w:
            height = room
            width = round(height / fig.ratio)
            reason = "shrunk"
        else:
            flow.new_page()
            page_break = True
            width, height, reason = full_w, full_h, "next_page"
        plans.append(
            FigurePlan(
                marker=fig.marker,
                width=max(1, width),
                height=max(1, height),
                page_break=page_break,
                reason=reason,
                page=flow.page,
                remaining_before=remaining,
                default_width=default_w,
                default_height=default_h,
            )
        )
        flow.y += height + extra
    return LayoutReport(
        pages=flow.page, blanks=flow.finish(), plans=plans, body_height=box.body_height
    )


def paginate(
    section_xml: str, header_xml: str
) -> tuple[list[tuple[Block, int, int]], list[int]] | None:
    """덩어리마다 (덩어리, 시작 쪽, 시작 높이)와 쪽별 남는 높이 — 검증·보고용."""
    box = page_box(section_xml)
    if box is None:
        return None
    styles = Styles(header_xml)
    flow = Flow(box.body_height)
    placed = []
    for block in blocks(section_xml, styles, box):
        page, y = flow.place(block)
        placed.append((block, page, y))
    return placed, flow.finish()
