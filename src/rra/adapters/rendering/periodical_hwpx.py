"""PeriodicalHwpxPort 구현 — 고쳐 쓰기용 한글 파일 (ADR 0147).

PDF 와 똑같이 만들지 않는다. 표지는 글까지 그려 넣은 그림 한 장, 안쪽은 제목·글·표·도해 그림뿐이라
한/글에서 쉽게 고친다. 색은 PDF 와 같은 색 묶음이다. 보안 F: 글은 `Writer.text` 로만 들어가고, 만든
파일을 다시 읽어 넣은 글과 견준다.
"""

from __future__ import annotations

import base64
import io
from collections.abc import Sequence

from PIL import Image

from rra.adapters.rendering import _periodical_info as info
from rra.adapters.rendering import _periodical_text as T
from rra.adapters.rendering import _report_package as package
from rra.adapters.rendering._periodical_fonts import PeriodicalFonts
from rra.adapters.rendering._periodical_look import inks, shade
from rra.adapters.rendering._report_xml import Cell, Look, Para, Shapes, Writer, hu, section_setup
from rra.adapters.rendering.periodical_svg import rasterize, to_png, words
from rra.application.ports.periodical_print import PrintFailed
from rra.application.ports.renderer import RenderRejected
from rra.domain.models.final_report_settings import PageSettings
from rra.domain.models.periodical_content import (
    FieldPage,
    Implications,
    Infographic,
    LeadArticle,
    MonthlyContent,
    NewsRow,
    NoteBlock,
    Research,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Diagram
from rra.domain.models.periodical_sheet import PeriodicalSheet, SheetField
from rra.domain.rules import periodical_research as research
from rra.domain.rules.periodical_drawing import Words, draw
from rra.domain.rules.periodical_fields import ideas_page
from rra.domain.rules.periodical_layout import INSIGHTS

FONT = "함초롬돋움"  # 한/글에 든 글꼴 — 글꼴 파일은 넣지 않는다
_WIDE, _HIGH = 1240, 1754
MAX_PIXELS = 40_000_000
_SPACING = 160
Pieces = tuple[tuple[str, bool], ...]  # (글, 굵게)
_COVER = PageSettings(top_mm=0, bottom_mm=0, left_mm=0, right_mm=0, header_mm=0, footer_mm=0,
                      gutter_mm=0)  # fmt: skip
_INNER = PageSettings(top_mm=20, bottom_mm=15, left_mm=20, right_mm=20, header_mm=10, footer_mm=10,
                      gutter_mm=0)  # fmt: skip


class PeriodicalHwpx:
    def __init__(self, fonts: PeriodicalFonts, font: str = FONT):
        self._fonts, self._font = fonts, font

    def render(self, sheet: PeriodicalSheet, cover: bytes) -> bytes:
        content = sheet.content
        page = _Body(sheet, self._fonts, self._font)
        page.cover(cover)
        page.glance()
        page.feet(2)
        if isinstance(content, WeeklyContent):
            page.lead(content.lead)
            page.feet(3)
            page.fields() if sheet.fields else page.news(content.news)
        else:
            page.month(content)
        page.ending()
        try:
            return page.file()
        except RenderRejected as exc:
            raise PrintFailed(str(exc)) from None


def cover_picture(sheet: PeriodicalSheet, cover: bytes, fonts: PeriodicalFonts) -> bytes:
    """표지 한 장 — 그림 위에 어두운 그러데이션과 글. PDF 표지와 같은 자리."""
    try:
        with Image.open(io.BytesIO(cover), formats=("JPEG", "PNG")) as opened:
            if opened.width * opened.height > MAX_PIXELS:
                raise ValueError("too large")
            wide, high = opened.size
            scale = max(_WIDE / wide, _HIGH / high)
            size = (round(wide * scale), round(high * scale))
            art = opened.convert("RGB").resize(size, Image.Resampling.LANCZOS)
    except Exception:  # noqa: BLE001 — 까닭은 하나로 알린다
        raise PrintFailed("표지 그림을 읽지 못했습니다. 다른 그림을 골라 주십시오.") from None
    left, top = (art.width - _WIDE) // 2, (art.height - _HIGH) // 2
    art = art.crop((left, top, left + _WIDE, top + _HIGH))

    def line(x: float, y: float, text: str, size: float, weight: int, *, end: bool = False,
             serif: bool = False, tight: float = 0) -> str:  # fmt: skip
        side = "end" if end else "start"
        return words(Words(x, y, text, size, weight, "ground", side, serif, tight), "#FFFFFF")

    if sheet.kind == "weekly":
        head, under = (84, 341, sheet.cover_title, 148), (92, 412, sheet.cover_subtitle, 31)
        stops = ((0, 0.5), (0.34, 0), (0.78, 0), (1, 0.86))
    else:
        head, under = (85, 314, sheet.cover_title, 124), (92, 383, sheet.cover_subtitle, 30)
        stops = ((0, 0.72), (0.24, 0.25), (0.34, 0), (0.82, 0), (1, 0.88))
    lines = [
        line(90, 135, sheet.masthead, 46, 700, tight=-1),
        line(1150, 135, T.cover_right(sheet), 25, 400, end=True),
        line(*head, 900, serif=True, tight=-7),
        line(*under, 500),
        line(90, 1672, sheet.department, 26, 700),
        line(1150, 1672, sheet.range_label, 26, 400, end=True),
    ]
    color = f"rgb{shade(sheet.palette)}"
    fade = "".join(
        f'<stop offset="{at}" stop-color="{color}" stop-opacity="{alpha}"/>' for at, alpha in stops
    )
    raw = io.BytesIO()
    art.save(raw, "PNG")
    inside = base64.b64encode(raw.getvalue()).decode("ascii")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_WIDE} {_HIGH}" width="{_WIDE}" '
        f'height="{_HIGH}"><defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">{fade}'
        f'</linearGradient></defs><image width="{_WIDE}" height="{_HIGH}" '
        f'href="data:image/png;base64,{inside}"/><rect width="100%" height="100%" fill="url(#g)"/>'
        f'<rect x="90" y="158" width="1060" height="1" fill="#FFFFFF" opacity="0.45"/>'
        f"{''.join(lines)}</svg>"
    )
    chars = "".join((sheet.masthead, T.cover_right(sheet), sheet.cover_title, sheet.cover_subtitle,
                     sheet.department, sheet.range_label))  # fmt: skip
    made = rasterize(svg, chars, fonts, zoom=4 / 3, max_bytes=20_000_000)
    out = io.BytesIO()
    with Image.open(io.BytesIO(made)) as opened:
        opened.convert("RGB").save(out, "JPEG", quality=88)
    return out.getvalue()


class _Body:
    def __init__(self, sheet: PeriodicalSheet, fonts: PeriodicalFonts, font: str):
        self.sheet, self.fonts, self.font = sheet, fonts, font
        p = sheet.palette
        self.shapes = Shapes(package.blank_header(), [font])
        self.w = Writer(self.shapes, head_fill=p.soft)
        self.images: dict[str, tuple[str, bytes]] = {}
        self.sections: list[tuple[PageSettings, list[str]]] = []
        self.width = hu(_INNER.text_width_mm)
        self.body = self._look(11, p.body, after=300)
        self.shapes.style("Body", "본문", self.body)
        heading = self._look(20, p.ink, bold=True, before=400, after=500, keep=True, outline=1)
        number = self.shapes.style("Outline 1", "개요 1", heading)
        self.h1 = Look(heading.para, heading.char, number)
        title = self._look(16, p.ink, bold=True, after=400, keep=True, outline=2)
        number = self.shapes.style("Outline 2", "개요 2", title)
        self.h2 = Look(title.para, title.char, number)
        self.h3 = self._look(13, p.ink, bold=True, before=500, after=200, keep=True)
        self.kicker = self._look(11, p.accent_text, bold=True, after=100, keep=True)
        self.small = self._look(9.5, p.muted, after=150)
        self.big = self._look(24, p.accent, bold=True, after=100, keep=True)
        self.source = self._look(9.5, p.body, after=100)
        self.object = self._look(11, p.ink, align="center", after=300)
        self.cell = self._look(10.5, p.body, spacing=150)
        self.cell_name = self._look(10.5, p.ink, bold=True, spacing=150)
        self.cell_mark = self._look(10.5, p.accent_text, bold=True, spacing=150)
        self.cell_head = self._look(10.5, p.ink, bold=True, align="center", spacing=150)

    def _look(self, size: float, color: str, *, bold: bool = False, align: str = "left",
              before: int = 0, after: int = 0, keep: bool = False, outline: int = 0,
              spacing: int = _SPACING) -> Look:  # fmt: skip
        para = Para(align, spacing, 0, 0, before, after, keep, outline)

        def char(heavy: bool) -> str:
            return self.shapes.char(size, bold=heavy, color=color, font=self.font)

        return Look(self.shapes.para(para), char(bold), bold=char(True))

    # ── 조각 ──────────────────────────────────────────────
    def put(self, text: str | Pieces, look: Look, *, new_page: bool = False) -> None:
        pieces = ((text, False),) if isinstance(text, str) else text
        if any(t.strip() for t, _ in pieces):
            runs = self.w.runs(pieces, look)
            self.sections[-1][1].append(self.w.raw(runs, look, new_page=new_page))

    def picture(self, ext: str, data: bytes, width: int, height: int, look: Look) -> None:
        name = f"BIN{len(self.images) + 1:04d}"
        self.images[name] = (ext, data)
        self.sections[-1][1].append(self.w.picture(
            name, width, height, look, caption="", caption_look=look, above=False, room=width
        ))  # fmt: skip

    def table(self, head: Sequence[str], rows: Sequence[Sequence[str | Pieces]],
              shares: Sequence[int], looks: Sequence[Look] = ()) -> None:  # fmt: skip
        if not rows:
            return
        widths = [self.width * s // sum(shares) for s in shares]
        looks = looks or (self.cell_mark, self.cell_name, self.cell)
        cells = [Cell(0, c, 1, 1, (t,), self.cell_head, fill=True, head=True)
                 for c, t in enumerate(head)]  # fmt: skip
        for r, row in enumerate(rows, 1):
            for c, t in enumerate(row):
                if isinstance(t, str):
                    cells.append(Cell(r, c, 1, 1, tuple(t.split("\n")), looks[c]))
                else:
                    whole = "".join(x for x, _ in t)
                    cells.append(Cell(r, c, 1, 1, (whole,), looks[c], pieces=t))
        self.sections[-1][1].append(
            self.w.table(cells, len(rows) + 1, widths, self.cell, spacing=150)
        )

    def said(self, sentences: Sequence[Sentence], above: Sequence[str] = (),
             more: str = "") -> Pieces:  # fmt: skip
        """글과 출처 번호. `above` 는 위의 제목·큰 숫자의 출처, `more` 는 끝에 붙는 말."""
        out: list[tuple[str, bool]] = []
        for m in T.marked(self.sheet, sentences):
            out += [*m.pieces, (f" {m.mark} " if m.mark else " ", False)]
        tail = " ".join(x for x in (T.rest(self.sheet, above, sentences), more) if x)
        if not tail and out:  # 끝의 빈칸
            out[-1] = (out[-1][0].rstrip(), False)
        return tuple(p for p in [*out, (tail, False)] if p[0])

    def feet(self, *pages: int) -> None:
        """그 쪽에서 쓴 출처 — PDF 의 쪽 아래와 같은 줄."""
        rows = {f.number: f.text for n in pages for f in self.sheet.feet.get(n, ())}
        for n in sorted(rows):
            self.put(f"[{n}] {rows[n]}", self.small)

    def studies(self, box: Research | None) -> None:
        rows = research.shown(box)
        if box is None or not rows:
            return
        self.put(research.heading(self.sheet.kind, box), self.h3)
        for side, name in research.SIDES.items():
            found = [e for e in rows if self.sheet.studies[e.item].side == side]
            self.put(name if found else "", self.kicker)
            for e in found:
                told = self.sheet.studies[e.item]
                self.put(self.named(told.label, ((e.title.text, True),)), self.body)
                self.put(self.said(e.body, e.title.sources), self.body)
                self.put(told.line, self.small)

    def infographic(self, box: Infographic | None) -> None:
        """카드마다 한 줄 — 막대는 이름과 값으로 적는다."""
        if box is None:
            return
        self.put(box.title, self.h3)
        self.put(box.subtitle, self.small)
        rows = [(tag, info.titled(self.sheet, c.title), "\n".join(info.lines(self.sheet, c)))
                for tag, c in zip(info.rules.tags(box.cards), box.cards, strict=True)]  # fmt: skip
        self.table(("갈래", "제목", "내용"), rows, (14, 32, 54))
        self.table(("견줌", "내용"), [
            (info.titled(self.sheet, x.title), info.body(self.sheet, x.title, x.body))
            for x in box.sides
        ], (40, 60), (self.cell_name, self.cell))  # fmt: skip
        self.put(box.caution, self.small)

    # ── 쪽 ────────────────────────────────────────────────
    def cover(self, art: bytes) -> None:
        self.sections.append((_COVER, []))
        look = self._look(1, self.sheet.palette.ink, spacing=100)
        # 종이보다 조금 작게 — 꼭 맞추면 한/글이 다음 쪽으로 넘긴다
        self.picture("jpg", cover_picture(self.sheet, art, self.fonts), hu(209.6), hu(296), look)

    def glance(self) -> None:
        self.sections.append((_INNER, []))
        self.put(T.glance(self.sheet), self.h1)
        rows = []
        for h in self.sheet.content.highlights:
            above = [*h.title.sources, h.figure.item]
            more = T.leads_to(self.sheet, h) if self.sheet.kind == "weekly" else ""
            text = self.said(h.body, above, more)
            rows.append(("".join(T.figure(h.figure)), h.title.text, text))
        self.table(("핵심", "소식", "내용"), rows, (20, 28, 52))

    def lead(self, lead: LeadArticle) -> None:
        field = T.field(self.sheet, lead.field)
        self.put(f"{T.LEAD} · {field}" if field else T.LEAD, self.kicker, new_page=True)
        self.put(" ".join(lead.title.text.split()), self.h2)
        self.put(self.said(lead.body, lead.title.sources), self.body)
        if lead.diagram is not None:
            self.diagram(lead.diagram)
        if value := "".join(T.figure(lead.figure)):
            self.put(f"{value} {T.mark(self.sheet, [lead.figure.item])}".rstrip(), self.big)
        self.put(self.said(lead.figure_note), self.body)
        self.studies(lead.research)
        if lead.meaning.sentences:
            tag = "" if lead.meaning.checked else f" ({T.AI_TAG})"
            self.put(T.meaning_heading(self.sheet, lead.meaning) + tag, self.h3)
            self.put(self.said(lead.meaning.sentences), self.body)

    def diagram(self, d: Diagram) -> None:
        self.put(f"{d.title} {T.mark(self.sheet, d.sources)}".strip(), self.h3)
        self.put(" ".join(x for x in (d.caption, d.condition) if x), self.small)
        drawing = draw(d, self.fonts.width)
        if not drawing.height:
            return
        data = to_png(drawing, inks(self.sheet.palette), self.fonts)
        width = self.width
        high = round(width * drawing.height / drawing.width)
        limit = hu(_INNER.text_height_mm * 0.8)
        if high > limit:
            width, high = round(width * limit / high), limit
        self.picture("png", data, width, high, self.object)

    def month(self, content: MonthlyContent) -> None:
        flow, deep = content.flow, content.deep
        self.put(T.FLOW, self.h1, new_page=True)
        self.put(self.said(flow.lead), self.body)
        self.table(("주", "날짜", "소식"), [
            (f"{T.week_name(w)}\n{T.week_range(w)}", day, text)
            for w in flow.weeks
            for day, text in (
                [(T.day_name(w, x), self.said([x.text])) for x in w.lines if x.text.text.strip()]
                or [("", self.sheet.empty_line(w.start))]
            )
        ], (22, 12, 66))  # fmt: skip
        self.feet(3)
        field = T.field(self.sheet, deep.field)
        self.put(f"{T.DEEP} · {field}" if field else T.DEEP, self.kicker, new_page=True)
        self.put(" ".join(deep.title.text.split()), self.h2)
        self.put(self.said(deep.body, deep.title.sources), self.body)
        for n, stage in enumerate(deep.stages, 1):
            self.put(f"{n}. {stage.name}", self.h3)
            self.put(stage.note, self.small)
            for case in stage.cases:
                self.put(self.named(case.name, self.said([case.text])), self.body)
        light, dark = T.split_dark(deep)
        for _, d in light:
            self.diagram(d)
        self.aside(deep.dark)
        if dark is not None:
            self.diagram(dark[1])
        for note in deep.notes:
            self.aside(note)
        self.feet(4, 5)
        self.fields() if self.sheet.fields else self.month_news(content)
        if content.implications:
            self.implications(content.implications)
            return
        self.put(T.PROPOSALS, self.h1, new_page=True)
        if content.insights and not content.insights_checked:
            self.put(f"{INSIGHTS} ({T.AI_TAG})", self.h3)
        self.put(self.said(content.insights), self.body)
        for n, p in enumerate(content.proposals, 1):
            self.put(f"{n}. {p.title}" + ("" if p.checked else f" ({T.AI_TAG})"), self.h3)
            self.put(self.named(T.BASIS, self.said(p.basis)), self.body)
            for name, text in ((T.WORK, p.work), (T.USE, p.use)):
                self.put(self.named(name, ((text, False),) if text else ()), self.body)
        self.put(self.sheet.proposal_note, self.small)

    def implications(self, own: Implications) -> None:
        self.put(research.IMPLICATIONS, self.h1, new_page=True)
        point = ((f" {own.point}", True),) if own.point else ()
        self.put(((own.lead, False), *point), self.body)
        for n, r in enumerate(own.rows, 1):
            self.put(f"{n}. {r.title}" + ("" if r.checked else f" ({T.AI_TAG})"), self.h3)
            for f in r.facts:
                self.put(self.named(f.label, self.said([f.text])), self.body)
            self.put(r.reading, self.body)
        self.put(self.sheet.proposal_note, self.small)
        self.feet(ideas_page(self.sheet.content))

    def month_news(self, content: MonthlyContent) -> None:
        groups = T.by_field(self.sheet, content.news)
        self.put(T.NEWS, self.h1, new_page=True)
        self.table(("분야", "소식", "내용"), [
            (name if not n else "", r.title.text, self.said(r.body, r.title.sources))
            for name, rows in groups for n, r in enumerate(rows)
        ], (18, 30, 52))  # fmt: skip

    def aside(self, note: NoteBlock) -> None:
        self.put(note.title.text, self.h3)
        self.put(self.said(note.body, note.title.sources), self.body)

    @staticmethod
    def named(name: str, text: Pieces) -> Pieces:
        """ "이름: 글" — 글이 없으면 이름만 남지 않게 비운다."""
        return ((f"{name}: ", False), *text) if name and text else text

    def fields(self) -> None:
        """분야마다 한 쪽 — PDF 와 같은 차례. 짧은 소식과 일정은 표로."""
        made = {p.field: p for p in self.sheet.content.field_pages}
        for head in self.sheet.fields:
            self.field_page(head, made.get(head.field) or FieldPage(field=head.field))

    def field_page(self, head: SheetField, p: FieldPage) -> None:
        self.put(f"{head.number}. {head.label}", self.h1, new_page=True)
        self.put(self.said([p.summary]), self.body)
        self.put(head.empty, self.h3)
        self.put(head.searched, self.body)
        self.put(" ".join(x for x in T.figure(p.figure, apart=True) if x), self.big)
        self.put(self.said(p.figure_note, [p.figure.item]), self.small)
        self.put(p.title.text, self.h2)
        self.put(T.related(self.sheet, p.title.sources), self.small)
        self.put(self.said(p.body, p.title.sources), self.body)
        if p.diagram is not None:
            self.diagram(p.diagram)
        rows: list[tuple[str | Pieces, ...]] = []
        for r in p.others:
            above = r.title.sources
            name = "\n".join(x for x in (r.title.text, T.related(self.sheet, above)) if x)
            rows.append((name, self.said(r.body, above)))
        rows += [(T.see(self.sheet, e), self.said([e.text])) for e in p.elsewhere]
        self.pairs("소식", rows)
        if p.ahead:
            self.put(T.AHEAD, self.h3)
            self.pairs("때", [(x.when, self.said([x.text])) for x in p.ahead])
        if p.past:
            self.put(f"{T.PAST} ({T.PAST_TAG})", self.h3)
        for x in p.past:
            lines = (x.title, T.past_source(x), x.url)
            self.put("\n".join(t for t in lines if t), self.source)
        if p.meaning is not None and p.meaning.sentences:
            tag = "" if p.meaning.checked else f" ({T.AI_TAG})"
            self.put(T.meaning_heading(self.sheet, p.meaning) + tag, self.h3)
            self.put(self.said(p.meaning.sentences), self.body)
        self.studies(p.research)
        self.infographic(p.infographic)
        self.feet(head.page)

    def pairs(self, name: str, rows: Sequence[Sequence[str | Pieces]]) -> None:
        """이름과 내용, 두 칸짜리 표."""
        self.table((name, "내용"), rows, (30, 70), (self.cell_name, self.cell))

    def news(self, news: Sequence[NewsRow]) -> None:
        self.put(T.NEWS, self.h1, new_page=True)
        rows = []
        for row in news:
            names = (T.field(self.sheet, row.field), T.lane(self.sheet, row))
            rows.append(
                (
                    "\n".join(x for x in names if x),
                    row.title.text,
                    self.said(row.body, row.title.sources),
                )
            )
        rows += [(g.label, g.text, "") for g in self.sheet.gaps]
        self.table(("분야", "소식", "내용"), rows, (18, 30, 52))

    def ending(self) -> None:
        """출처와 "읽기 전에"."""
        if self.sheet.sources:
            own = self.sheet.kind == "monthly" or bool(self.sheet.fields)  # 출처만의 쪽
            self.put(T.SOURCES, self.h1 if own else self.h3, new_page=own)
        for s in self.sheet.sources:
            self.put(f"[{s.number}] {s.text}" + (f"\n{s.url}" if s.url else ""), self.source)
        if self.sheet.notes:
            self.put(self.sheet.notes_heading, self.h3)
        gaps = self.sheet.gaps if self.sheet.fields else ()  # 옛 모양은 소식 표에 적는다
        for note in (*(f"{g.label}: {g.text}" for g in gaps), *self.sheet.notes):
            self.put(note, self.small)

    # ── 파일 ──────────────────────────────────────────────
    def file(self) -> bytes:
        made = []
        for n, (page, paragraphs) in enumerate(self.sections):
            numbers = "arabic" if n else "none"
            setup = section_setup(page, restart=False, numbers=numbers, side="")
            head, rest = paragraphs[0].split(">", 1)
            run = f'<hp:run charPrIDRef="{self.body.char}">{setup}</hp:run>'
            made.append(f"{head}>{run}{rest}" + "".join(paragraphs[1:]))
        preview = f"{T.running(self.sheet)} {self.sheet.period_label} {self.sheet.cover_title}"
        data = package.build(self.shapes.render(len(made)), made, self.images, preview)
        package.verify(data, self.w.texts)
        return data
