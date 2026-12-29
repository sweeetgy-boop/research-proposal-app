"""연구보고서의 구성과 번호 (ADR 0137) — 순수 함수.

번호는 저장하지 않는다. 화면·한글 파일·글 속의 "표 3.1" 이 모두 `number` 의 결과를 쓴다.

    n = number(report, settings.layout)
    n.numbers["c3"]        # "제 3 장"        n.headings["c3"]   # "제 3 장 분석"
    n.numbers["t4"]        # "3.1"            n.captions["t4"]   # "< 표 3.1 >  연도별 건수"
    n.text("{{표:t4}} 과 같다")               # "표 3.1 과 같다"
    n.toc / n.tables / n.figures              # 목차·표목차·그림목차의 줄(쪽 번호 없음)
    n.broken                                  # 가리킨 표·그림이 없어진 자리

본문은 저장된 글 그대로 두고 내보낼 때 `n.text` 를 거친다.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from rra.domain.models.final_report import (
    Block,
    FigureBlock,
    FinalReport,
    Paragraph,
    Reference,
    TableBlock,
)
from rra.domain.models.final_report_settings import (
    CaptionSettings,
    HeadingStyle,
    ReportLayout,
)

POINTER = re.compile(r"\{\{\s*(표|그림)\s*:\s*([a-z][a-z0-9_-]{0,39})\s*\}\}")
_HANGUL = "가나다라마바사아자차카타파하거너더러머버서어저처커터퍼허고노도로모보소오조초코토포호"
_ROMAN = ((10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))
_ROMAN_BIG = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
              (50, "l"), (40, "xl"), *_ROMAN)  # fmt: skip


@dataclass(frozen=True)
class TocLine:
    id: str  # 장·절·부록의 id, 구성이면 그 key
    text: str
    depth: int  # 0 장·구성 · 1 이상 절의 단계


@dataclass(frozen=True)
class ObjectLine:
    id: str
    text: str


@dataclass(frozen=True)
class BrokenPointer:
    paragraph: str  # 글이 든 문단(표·그림의 주석이면 그 블록) id
    target: str
    word: str  # 표 · 그림


@dataclass(frozen=True)
class Numbered:
    numbers: dict[str, str] = field(default_factory=dict)  # 장·절·표·그림·부록 id → 번호
    headings: dict[str, str] = field(default_factory=dict)  # 장·절·부록 id → 번호와 제목
    captions: dict[str, str] = field(default_factory=dict)  # 표·그림 id → "< 표 3.1 >  제목"
    inline: dict[str, str] = field(default_factory=dict)  # 표·그림 id → "표 3.1"
    toc: tuple[TocLine, ...] = ()
    tables: tuple[ObjectLine, ...] = ()
    figures: tuple[ObjectLine, ...] = ()
    broken: tuple[BrokenPointer, ...] = ()
    kinds: dict[str, str] = field(default_factory=dict)  # 표·그림 id → 표 | 그림

    def text(self, value: str) -> str:
        """글 속의 `{{표:t4}}` 를 "표 3.1" 로. 없어진 것은 "(없어진 표)"."""
        return POINTER.sub(self._shown, value)

    def _shown(self, m: re.Match[str]) -> str:
        found = self.inline.get(m[2]) if self.kinds.get(m[2]) == m[1] else None
        return found or f"(없어진 {m[1]})"


def sequence(n: int, kind: str) -> str:
    if kind == "hangul":
        return _HANGUL[n - 1] if 1 <= n <= len(_HANGUL) else str(n)
    if kind == "circled":
        if 1 <= n <= 20:
            return chr(0x2460 + n - 1)
        if 21 <= n <= 35:
            return chr(0x3251 + n - 21)
        if 36 <= n <= 50:
            return chr(0x32B1 + n - 36)
    return str(n)


def roman(n: int) -> str:
    out = ""
    for value, mark in _ROMAN_BIG:
        while n >= value:
            out, n = out + mark, n - value
    return out


def page_label(page: int, numbers: str, layout: ReportLayout) -> str:
    """쪽 번호의 글 — "- i -"·"- 1 -". 번호를 적지 않는 구성이면 빈칸."""
    if numbers == "none":
        return ""
    return layout.page_number.format(page=roman(page) if numbers == "roman" else page)


def _heading(style: HeadingStyle, title: str, **values: int) -> tuple[str, str]:
    n = values.pop("n")
    number = style.number.format(n=sequence(n, style.sequence), **values)
    return number, f"{number} {title}".strip()


def reading_blocks(report: FinalReport) -> Iterator[Block]:
    """본문과 부록의 블록을 읽는 차례로."""
    for chapter in report.chapters:
        for section in chapter.sections:
            yield from section.blocks
    for appendix in report.appendices:
        yield from appendix.blocks


def paragraphs(report: FinalReport) -> Iterator[tuple[str, Paragraph]]:
    """문서의 모든 문단 — (든 자리의 id, 문단). 요약문은 "summary.<key>"."""
    for key in type(report.summary).model_fields:
        for p in getattr(report.summary, key):
            yield f"summary.{key}", p
    for chapter in report.chapters:
        for section in chapter.sections:
            for b in section.blocks:
                if isinstance(b, Paragraph):
                    yield section.id, b
    for p in report.practical:
        yield "practical", p
    for appendix in report.appendices:
        for b in appendix.blocks:
            if isinstance(b, Paragraph):
                yield appendix.id, b


def _notes(report: FinalReport) -> Iterator[tuple[str, str]]:
    """(블록 id, 글) — 가리키는 표식이 있을 수 있는 모든 글."""
    for _, p in paragraphs(report):
        yield p.id, p.text
    for b in reading_blocks(report):
        if isinstance(b, TableBlock):
            yield from ((b.id, t) for t in [b.title, *b.notes])
            yield from ((b.id, c.text) for row in b.rows for c in row)
        elif isinstance(b, FigureBlock):
            yield from ((b.id, t) for t in [b.title, *b.notes])


class _Objects:
    """장 하나(부록 하나) 안의 표·그림 차례."""

    def __init__(self, captions: CaptionSettings, chapter: int, pattern: str):
        self.captions, self.chapter, self.pattern = captions, chapter, pattern
        self.counts = {"table": 0, "figure": 0}

    def next(self, block: TableBlock | FigureBlock) -> tuple[str, str, str, str]:
        self.counts[block.kind] += 1
        c = self.captions
        word = c.table_word if block.kind == "table" else c.figure_word
        number = self.pattern.format(chapter=self.chapter, n=self.counts[block.kind])
        values = {"word": word, "number": number, "title": block.title}
        lines = (c.inline, c.caption, c.list_line)
        inline, caption, line = (p.format(**values).rstrip() for p in lines)
        return number, inline, caption, line


def number(report: FinalReport, layout: ReportLayout) -> Numbered:
    numbers: dict[str, str] = {}
    headings: dict[str, str] = {}
    captions: dict[str, str] = {}
    inline: dict[str, str] = {}
    lists: dict[str, list[ObjectLine]] = {"table": [], "figure": []}
    body: list[TocLine] = []
    back: list[TocLine] = []

    def objects(blocks: list[Block], counter: _Objects) -> None:
        for block in blocks:
            if isinstance(block, Paragraph):
                continue
            no, inline[block.id], captions[block.id], line = counter.next(block)
            numbers[block.id] = no
            lists[block.kind].append(ObjectLine(block.id, line))

    for c, chapter in enumerate(report.chapters, 1):
        no, shown = _heading(layout.chapter, chapter.title, chapter=c, n=c)
        numbers[chapter.id], headings[chapter.id] = no, shown
        body.append(TocLine(chapter.id, shown, 0))
        counter = _Objects(layout.captions, c, layout.captions.number)
        counts = [0] * len(layout.sections)
        levels: list[int] = []  # 지금 자리 위로 열린 단계들
        for section in chapter.sections:
            # 단계를 건너뛰면 바로 아래 단계로 본다 — "1.0.1" 같은 번호를 만들지 않는다
            while levels and levels[-1] >= section.level:
                levels.pop()
            levels.append(section.level)
            depth = min(len(levels), len(layout.sections))
            counts[depth - 1] += 1
            counts[depth:] = [0] * (len(counts) - depth)
            above = {f"n{i}": v for i, v in enumerate(counts, 1)}
            style = layout.sections[depth - 1]
            no, shown = _heading(style, section.title, chapter=c, n=counts[depth - 1], **above)
            numbers[section.id], headings[section.id] = no, shown
            body.append(TocLine(section.id, shown, depth))
            objects(section.blocks, counter)
    for a, appendix in enumerate(report.appendices, 1):
        no, shown = _heading(layout.appendix, appendix.title, chapter=a, n=a)
        numbers[appendix.id], headings[appendix.id] = no, shown
        back.append(TocLine(appendix.id, shown, 0))
        objects(appendix.blocks, _Objects(layout.captions, a, layout.captions.appendix_number))

    toc: list[TocLine] = []
    for part in layout.components:
        if not part.in_toc:
            continue
        if part.body == "chapters":
            toc.extend(body)
        elif part.body == "appendices":
            toc.extend(back)
        else:
            toc.append(TocLine(part.key, part.title, 0))
    kinds = {x.id: "표" for x in lists["table"]} | {x.id: "그림" for x in lists["figure"]}
    broken = [
        BrokenPointer(where, m[2], m[1])
        for where, text in _notes(report)
        for m in POINTER.finditer(text)
        if kinds.get(m[2]) != m[1]
    ]
    return Numbered(
        numbers=numbers,
        headings=headings,
        captions=captions,
        inline=inline,
        toc=tuple(toc),
        tables=tuple(lists["table"]),
        figures=tuple(lists["figure"]),
        broken=tuple(broken),
        kinds=kinds,
    )


def ordered_references(references: list[Reference]) -> list[Reference]:
    """국문(가나다) 먼저, 영문(ABC). 글이 빈 줄은 뺀다."""
    kept = [r for r in references if r.text.strip()]
    return sorted(kept, key=lambda r: (r.lang == "en", r.text.strip().casefold(), r.id))


def field_value(report: FinalReport, source: str) -> str:
    """설정의 `source`(front.<key>·summary.<key>) → 글. 모르는 자리는 빈칸."""
    where, _, key = source.partition(".")
    if where == "summary":
        found = getattr(report.summary, key, None)
        return "\n".join(p.text for p in found if p.text) if isinstance(found, list) else ""
    if where != "front":
        return ""
    if key == "researchers":
        people = report.front.researchers
        return ", ".join(
            f"{p.name}({p.affiliation})" if p.affiliation else p.name for p in people if p.name
        )
    found = getattr(report.front, key, "")
    return found if isinstance(found, str) else ""


def bibliographic(report: FinalReport, layout: ReportLayout) -> list[tuple[str, str, str]]:
    """서지자료 (key, 이름, 값) — 적은 값이 먼저, 없으면 `source` 의 값, 그것도 없으면 빈칸."""
    typed = report.front.bibliographic
    return [
        (f.key, f.label, typed.get(f.key) or field_value(report, f.source))
        for f in layout.bibliographic
    ]


def duplicate_ids(report: FinalReport) -> list[str]:
    """두 번 쓴 id — 번호와 가리키기가 어긋난다."""
    ids = [p.id for _, p in paragraphs(report)]
    ids += [b.id for b in reading_blocks(report) if not isinstance(b, Paragraph)]
    for chapter in report.chapters:
        ids += [chapter.id, *(s.id for s in chapter.sections)]
    ids += [a.id for a in report.appendices]
    seen: set[str] = set()
    return sorted({i for i in ids if i in seen or seen.add(i)})  # type: ignore[func-returns-value]
