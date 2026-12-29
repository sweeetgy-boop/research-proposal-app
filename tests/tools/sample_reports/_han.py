"""한글 문서(HWPX·HWP) 쓰기가 함께 쓰는 것 — 문단 목록과 한/글처럼 적은 줄 배치."""

from __future__ import annotations

from dataclasses import dataclass, field

from tests.tools.sample_reports.content import Break, F, H, L, P, Report, T

WIDE, HIGH = 59528, 84188  # A4 (HWPUNIT)
MARGIN = {"left": 8504, "right": 8504, "top": 5668, "bottom": 4252, "header": 4252, "footer": 4252}
BODY_WIDTH = WIDE - MARGIN["left"] - MARGIN["right"]
BODY_HEIGHT = HIGH - sum(MARGIN[k] for k in ("top", "bottom", "header", "footer"))
SIZES = {0: 11.0, 1: 20.0, 2: 15.0, 3: 13.0, 9: 24.0}  # 0 본문 · 9 표지 제목
ROW = 1700


@dataclass
class HanP:
    text: str
    look: int = 0  # SIZES 의 열쇠
    level: int = 0  # 개요 수준 (0 = 없음)
    note: str = ""
    item: T | F | None = None
    toc: str = ""  # 목차 줄의 쪽번호
    new_page: bool = False
    lines: list[tuple[int, int, int]] = field(default_factory=list)  # (글자 자리, 세로 자리, 높이)
    page: int = 0

    @property
    def height(self) -> int:
        if isinstance(self.item, T):
            return ROW * len(self.item.rows) + 2000
        if isinstance(self.item, F):
            return self.item.size[1] * 60 + 2000
        return 0


def paragraphs(report: Report) -> list[HanP]:
    out = [HanP(report.title, look=9)]
    if report.toc:
        out.append(HanP("목   차", look=1, new_page=True))
        heads = [i for i in report.items if isinstance(i, H)]
        out += [HanP(h.text, toc=str(n // 4 + 1)) for n, h in enumerate(heads)]
    fresh = True
    for item in report.items:
        if isinstance(item, Break):
            fresh = True
            continue
        if isinstance(item, H):
            made = HanP(item.text, look=item.level, level=item.level if report.styled else 0)
        elif isinstance(item, P):
            made = HanP(item.text, note=item.note)
        elif isinstance(item, L):
            made = HanP(f"{item.marker} {item.text}")
        else:
            made = HanP("", item=item)
        made.new_page, fresh = fresh, False
        out.append(made)
    return _lay_out(out)


def _lay_out(paras: list[HanP]) -> list[HanP]:
    """줄마다 쪽 안의 세로 자리 — 쪽이 차면 0 부터 다시."""
    top, page = 0, 1
    for n, para in enumerate(paras):
        size = int(SIZES[para.look] * 100)
        high = para.height or size
        fit = max(1, BODY_WIDTH // size)
        starts = list(range(0, max(len(para.text), 1), fit)) if not para.item else [0]
        if para.new_page and n:
            top, page = 0, page + 1
        for at, start in enumerate(starts):
            if top + high > BODY_HEIGHT:
                top, page = 0, page + 1
            if at == 0:
                para.page = page
            para.lines.append((start, top, high))
            top += high + int(size * 0.6)
    return paras
