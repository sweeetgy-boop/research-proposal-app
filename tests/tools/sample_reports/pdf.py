"""지어낸 보고서 → PDF (PyMuPDF). 글자·선·그림의 자리만 있는 파일 — 문단·표라는 표시는 없다."""

from __future__ import annotations

from pathlib import Path

from tests.tools.sample_reports.content import Break, F, H, L, P, Report, T, picture

WIDE, HIGH = 595.0, 842.0
LEFT, RIGHT, TOP, BOTTOM = 71.0, 524.0, 90.0, 752.0
FONT = "body"
FONT_FILE = (  # 저장소에 든 글꼴 (OFL) — 쓴 글자만 파일에 담는다
    Path(__file__).resolve().parents[3] / "config/templates/figures/fonts/Pretendard-Regular.otf"
)
SIZES = {1: 20.0, 2: 15.0, 3: 13.0}
BODY = 11.0


class _Writer:
    def __init__(self, report: Report):
        import pymupdf

        self.mu, self.report = pymupdf, report
        self.doc = pymupdf.open()
        self.font = pymupdf.Font(fontfile=str(FONT_FILE))
        self.page = None
        self.y = TOP
        self.notes: list[str] = []
        self.heads: list[tuple[int, str, int]] = []

    def width(self, text: str, size: float) -> float:
        return self.font.text_length(text, size)

    def put(self, x: float, y: float, text: str, size: float) -> None:
        self.page.insert_text((x, y), text, fontname=FONT, fontsize=size)

    def new_page(self) -> None:
        if self.page is not None:
            self.finish_page()
        self.page = self.doc.new_page(width=WIDE, height=HIGH)
        self.page.insert_font(fontname=FONT, fontfile=str(FONT_FILE))
        self.y = TOP

    def finish_page(self) -> None:
        for n, note in enumerate(self.notes):
            y = BOTTOM - 13 * (len(self.notes) - n)
            self.put(LEFT, y, note, 8.5)
        if self.notes:
            y = BOTTOM - 13 * (len(self.notes) + 1)
            self.page.draw_line((LEFT, y), (LEFT + 120, y), width=0.5)
        self.notes = []
        number = self.page.number + 1
        self.put(LEFT, 45, self.report.header, 9)
        text = f"- {number} -"
        self.put((WIDE - self.width(text, 9)) / 2, HIGH - 40, text, 9)

    @property
    def bottom(self) -> float:
        return BOTTOM - (13 * (len(self.notes) + 1) + 8 if self.notes else 0)

    def room(self, height: float) -> None:
        if self.page is None or self.y + height > self.bottom:
            self.new_page()

    def wrap(self, text: str, size: float, first: float, rest: float) -> list[tuple[float, str]]:
        """낱말 단위로 줄을 나눈다. 줄 끝의 빈칸은 그대로 둔다(한글에서 만든 PDF 처럼)."""
        lines, x, line = [], first, ""
        for word in text.split(" "):
            piece = f"{word} "
            if line and x + self.width(line + word, size) > RIGHT:
                lines.append((x, line))
                x, line = rest, ""
            line += piece
        lines.append((x, line.rstrip()))
        return lines

    def text(self, text: str, size: float, first: float, rest: float, after: float) -> None:
        for x, line in self.wrap(text, size, first, rest):
            self.room(size * 1.8)
            self.y += size * 1.8
            self.put(x, self.y, line, size)
        self.y += after

    def center(self, text: str, size: float) -> None:
        self.room(size * 1.8)
        self.y += size * 1.8
        self.put((WIDE - self.width(text, size)) / 2, self.y, text, size)

    # ── 조각 ───────────────────────────────────────────────
    def item(self, item) -> None:
        if isinstance(item, Break):
            self.new_page()
        elif isinstance(item, H):
            size = SIZES[item.level]
            self.room(size * 1.8 + 60)
            self.y += 10
            self.text(item.text, size, LEFT, LEFT, 6)
            self.heads.append((item.level, item.text, self.page.number + 1))
        elif isinstance(item, P):
            if item.note:
                self.room(BODY * 1.8 * 4 + 40)
                self.notes.append(f"{len(self.notes) + 1}) {item.note}")
            self.text(item.text, BODY, LEFT + BODY, LEFT, 0)
        elif isinstance(item, L):
            head = f"{item.marker} "
            inset = LEFT + BODY
            self.text(head + item.text, BODY, inset, inset + self.width(head, BODY), 0)
        elif isinstance(item, T):
            self.table(item)
        elif isinstance(item, F):
            self.figure(item)

    def table(self, item: T) -> None:
        rows, cols = len(item.rows), len(item.rows[0])
        high, wide = 22.0, (RIGHT - LEFT) / cols
        self.room(high * rows + 50)
        self.y += 6
        self.center(item.caption, BODY)
        if item.unit:
            self.center(item.unit, BODY)
        self.y += 8
        top = self.y
        for r, c, rs, cs, text in item.cells():
            x, y = LEFT + c * wide, top + r * high
            self.page.draw_rect(self.mu.Rect(x, y, x + cs * wide, y + rs * high), width=0.6)
            if text:
                self.put(x + 5, y + rs * high / 2 + 4, text, 10)
        self.y = top + rows * high + 10

    def figure(self, item: F) -> None:
        wide = min(RIGHT - LEFT, item.size[0] * 0.6)
        high = wide * item.size[1] / item.size[0]
        self.room(high + 50)
        self.y += 10
        x = (WIDE - wide) / 2
        self.page.insert_image(
            self.mu.Rect(x, self.y, x + wide, self.y + high), stream=picture(item)
        )
        self.y += high + 2
        self.center(item.caption, BODY)
        self.y += 8

    def front(self) -> None:
        """표지와 목차."""
        self.new_page()
        self.y = 250
        self.center(self.report.title, 24)
        if self.report.toc:
            self.new_page()
            self.center("목   차", 20)
            self.y += 12
            for item in self.report.items:
                if isinstance(item, H):
                    self.room(24)
                    self.y += 20
                    x = LEFT + 12 * (item.level - 1)
                    self.put(x, self.y, item.text, BODY)
                    end = f"{item.level + 2}"
                    used = x + self.width(item.text, BODY) + 6
                    dots = "." * int((RIGHT - 20 - used) / self.width(".", BODY))
                    self.put(used, self.y, dots, BODY)
                    self.put(RIGHT - self.width(end, BODY), self.y, end, BODY)
        self.new_page()


def write(report: Report, *, bookmarks: bool | None = None) -> bytes:
    writer = _Writer(report)
    writer.front()
    for item in report.items:
        writer.item(item)
    writer.finish_page()
    if report.styled if bookmarks is None else bookmarks:
        writer.doc.set_toc([list(h) for h in writer.heads])
    writer.doc.subset_fonts()
    data = writer.doc.tobytes(deflate=True, garbage=3)
    writer.doc.close()
    return data
