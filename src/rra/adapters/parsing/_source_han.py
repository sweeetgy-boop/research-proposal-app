"""한글 문서(HWPX·HWP)가 함께 쓰는 것 — 문단 내보내기와 저장된 줄 배치로 쪽 세기 (ADR 0135).

한/글은 저장할 때 줄마다 쪽 안의 세로 자리를 적어 둔다(HWPX `lineseg`, HWP `PARA_LINE_SEG`). 새 쪽이
시작되면 그 값이 위로 돌아간다. 그것으로 쪽을 셀 수 있지만 틀릴 수 있는 경우가 많다 — 단이 여럿인
문서, 쪽에 걸쳐 나뉜 표, 다른 프로그램이 고치고 배치 기록을 남겨 둔 파일. 그래서 **앞에서부터
한 번도 의심스럽지 않은 동안만** 쪽을 적고, 의심스러운 곳을 만나면 그 뒤는 모두 None 이다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rra.domain.models.source_raw import RawItem, RawPara, RawTable, StatedBasis

MOVED = 15  # 글자를 크기의 이만큼(%) 올리거나 내려 적었으면 첨자처럼 쓴 것일 수 있다
FULL_PAGE = 0.85  # 앞쪽이 이만큼 차 있어야 저절로 넘어간 것으로 본다


@dataclass(slots=True)
class Line:
    start: int  # 문단 안 글자 자리
    top: int  # 쪽 안의 세로 자리 (HWPUNIT)
    height: int
    width: int = 0


@dataclass(slots=True)
class HanObject:
    """문단에 든 표·그림·글상자 하나."""

    items: list[RawItem]
    height: int = 0
    inline: bool = True  # 글자처럼 취급 — 줄 높이에 들어 있다


@dataclass(slots=True)
class HanPara:
    text: str = ""
    size: float | None = None
    bold: bool = False
    level: int | None = None
    basis: StatedBasis | None = None
    marker: str = ""
    toc: bool = False
    objects: list[HanObject] = field(default_factory=list)
    text_first: bool = True  # 첫 개체보다 앞에 글이 있다
    lines: list[Line] = field(default_factory=list)
    units: int = 0  # 줄 배치가 세는 글자 수 (컨트롤 포함)
    breaks_page: bool = False  # "문단 앞에서 쪽 나눔"
    starts_section: bool = False
    body_height: int = 0  # 이 문단이 든 구역의 본문 높이. 0 이면 모른다
    columns: int = 1


def emit(para: HanPara, page: int | None = None, page_end: int | None = None) -> list[RawItem]:
    """문단 하나 → 글과 개체. 글 앞에 개체가 있으면 개체가 먼저다."""
    own: list[RawItem] = []
    if para.text.strip():
        own.append(
            RawPara(
                text=para.text,
                page=page,
                page_end=page_end,
                level=para.level,
                basis=para.basis,
                size=para.size,
                bold=para.bold,
                marker=para.marker,
                toc=para.toc,
            )
        )
    inner = [item for obj in para.objects for item in obj.items]
    return own + inner if para.text_first else inner + own


def set_page(items: list[RawItem], page: int | None) -> None:
    """최상위 문단에 든 개체에 쪽을 적는다 — 표 칸 안까지. 상자(1×1 표)는 나중에 풀려 그 안의 글이
    본문이 된다."""
    for item in items:
        item.page = page
        if isinstance(item, (RawPara, RawTable)):
            item.page_end = page
        if isinstance(item, RawTable):
            for cell in item.cells:
                set_page(cell.items, page)


def _sane(para: HanPara) -> bool:
    """줄 배치 기록이 이 글의 것으로 보이는가 — 글을 고치고 기록을 그대로 둔 파일을 거른다."""
    lines = para.lines
    if not lines or lines[0].start != 0 or para.columns != 1 or para.body_height <= 0:
        return False
    if any(line.height <= 0 or line.top < 0 for line in lines):
        return False
    starts = [line.start for line in lines]
    if starts != sorted(set(starts)) or starts[-1] > max(para.units, 1):
        return False
    ends = [*starts[1:], len(para.text) if not para.objects else starts[-1]]
    size = (para.size or 0) * 100
    for line, end in zip(lines, ends, strict=True):
        # 글자 하나는 아무리 좁아도 크기의 4분의 1쯤이다
        if size and line.width and (end - line.start) * size * 0.25 > line.width * 1.3:
            return False
    return True


def count_pages(paras: list[HanPara]) -> tuple[list[tuple[int, int] | None], int | None]:
    """문단마다 (시작 쪽, 끝 쪽) 또는 None, 그리고 전체 쪽 수(끝까지 확실할 때만)."""
    out: list[tuple[int, int] | None] = []
    page, bottom, top = 0, 0, -1
    sure = bool(paras)
    for para in paras:
        if sure and not _sane(para):
            sure = False
        if not sure:
            out.append(None)
            continue
        first = page
        for n, line in enumerate(para.lines):
            forced = n == 0 and (para.starts_section or para.breaks_page or page == 0)
            if forced:
                if top >= 0 and line.top > top and not para.starts_section:
                    sure = False  # 쪽을 나눈다고 적혀 있는데 자리가 이어진다
                    break
                page += 1
            elif n and line.top == top:  # 그림 양옆으로 갈라진 한 줄 — 쪽이 바뀐 것이 아니다
                bottom = max(bottom, line.top + line.height)
                continue
            elif line.top <= top:
                if bottom + line.height < para.body_height * FULL_PAGE:
                    sure = False  # 앞쪽이 비어 있는데 넘어갔다 — 까닭을 알 수 없다
                    break
                page += 1
            if n == 0:
                first = page
            top, bottom = line.top, line.top + line.height
        if not sure:
            out.append(None)
            continue
        out.append((first, page))
        for obj in para.objects:
            if obj.height > para.body_height or (
                not obj.inline and para.lines[0].top + obj.height > para.body_height
            ):
                sure = False  # 다음 쪽으로 넘어가거나 나뉜다 — 몇 쪽인지 알 수 없다
                out[-1] = None
    return out, page if sure else None


def lay_out(paras: list[HanPara]) -> tuple[list[RawItem], int | None, list[int]]:
    """최상위 문단 → 조각(쪽 포함), 전체 쪽 수, 문단마다 첫 조각의 자리."""
    pages, total = count_pages(paras)
    items: list[RawItem] = []
    at = []
    for para, where in zip(paras, pages, strict=True):
        at.append(len(items))
        for obj in para.objects:
            set_page(obj.items, where[0] if where else None)
        items.extend(emit(para, *(where or (None, None))))
    return items, total, at
