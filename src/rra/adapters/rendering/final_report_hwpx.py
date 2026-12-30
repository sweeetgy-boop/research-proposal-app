"""FinalReportRendererPort 구현 — 연구보고서 HWPX (ADR 0138).

    구성(설정 `layout.components` 의 차례) → 단락(`_report_parts`) → 구역 → 파일(`_report_package`)

쪽 번호의 종류가 바뀌거나 1 부터 다시 시작하는 자리, 표지의 앞뒤에서 구역을 나눈다. 두 번 만든다 —
첫 번째로 쪽을 어림해 목차에 적는다. AI·네트워크·저장소를 쓰지 않고 파일을 쓰지 않는다(바이트만).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from rra.adapters.rendering import _report_package as package
from rra.adapters.rendering._report_parts import Findings, Parts, Pictures
from rra.adapters.rendering._report_xml import section_setup
from rra.application.ports.final_report_renderer import RenderedReport
from rra.application.ports.renderer import RenderRejected
from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_settings import ReportLayout
from rra.domain.rules.report_layout import Numbered, duplicate_ids, roman
from rra.domain.rules.report_notices import RenderNotice, content_notices, notice

_COVERS = ("cover", "inner_cover")


@dataclass
class _Area:
    """구역 하나."""

    numbers: str
    restart: bool
    cover: bool
    paragraphs: list[str] = field(default_factory=list)
    marks: list[tuple[object, int]] = field(default_factory=list)


@dataclass
class _Made:
    parts: Parts
    areas: list[_Area]
    header: str

    def file(self, *, covers: bool) -> bytes:
        areas = [a for a in self.areas if covers or not a.cover]
        images = {p.name: (p.ext, p.data) for p in self.parts.pictures.used}
        header = self.header.replace(
            f'secCnt="{len(self.areas)}"', f'secCnt="{len(areas)}"', 1
        )  # fmt: skip
        return package.build(header, ["".join(a.paragraphs) for a in areas], images)


def _side_char(layout: ReportLayout) -> str:
    """설정의 쪽 번호 꼴 → 한/글의 줄표. 한/글은 번호 양쪽의 글자 하나만 받는다."""
    before, _, after = layout.page_number.partition("{page}")
    before, after = before.strip(), after.strip()
    if before != after or len(before) > 1:
        raise RenderRejected("쪽 번호의 꼴은 양쪽에 같은 글자 하나만 쓸 수 있습니다.")
    return before


def _assemble(report: FinalReport, layout: ReportLayout, numbered: Numbered,
              pictures: Pictures, labels: Mapping[object, str] | None) -> _Made:  # fmt: skip
    side = _side_char(layout)
    parts = Parts(report, layout, numbered, pictures, labels)
    areas: list[_Area] = []
    for part in layout.components:
        made = parts.build(part)
        cover = part.body in _COVERS
        now = areas[-1] if areas else None
        if (now is None or cover or now.cover or part.restart_numbers
                or now.numbers != part.page_numbers):  # fmt: skip
            now = _Area("none" if cover else part.page_numbers, part.restart_numbers, cover)
            areas.append(now)
            setup = section_setup(layout.page, restart=now.restart, numbers=now.numbers, side=side)
            head, rest = made[0].split(">", 1)
            run = f'<hp:run charPrIDRef="{parts.body.char}">{setup}</hp:run>'
            made[0] = f"{head}>{run}{rest}"
        else:
            made[0] = made[0].replace('pageBreak="0"', 'pageBreak="1"', 1)
        at = len(now.paragraphs)
        now.marks += [(mark, at + i) for mark, i in parts.marks]
        now.paragraphs += made
    if not areas:
        raise RenderRejected("보고서의 구성이 비어 있습니다.")
    if not parts.finished():
        raise RenderRejected("번호 결과가 이 보고서의 것이 아닙니다.")
    return _Made(parts, areas, parts.shapes.render(len(areas)))


def _page_labels(made: _Made) -> dict[object, str] | None:
    """목차의 줄마다 쪽 번호의 글. 어림하지 못하면 None."""
    shown = [a for a in made.areas if not a.cover]
    where = package.pages(made.file(covers=False))
    if where is None or len(where) != sum(len(a.paragraphs) for a in shown):
        return None
    out: dict[object, str] = {}
    at, base = 0, 1
    for area in shown:
        if area.restart:
            base = where[at]
        for mark, i in area.marks:
            page = where[at + i] - base + 1
            if area.numbers != "none":
                out.setdefault(mark, roman(page) if area.numbers == "roman" else str(page))
        at += len(area.paragraphs)
    return out


class FinalReportHwpxRenderer:
    """연구보고서 렌더러 (상태 없음)."""

    def __repr__(self) -> str:
        return "FinalReportHwpxRenderer()"

    def render(
        self,
        report: FinalReport,
        layout: ReportLayout,
        numbered: Numbered,
        images: Mapping[str, bytes],
    ) -> RenderedReport:
        if duplicate_ids(report):
            raise RenderRejected("보고서 안에 번호(id)가 같은 자리가 둘 이상 있습니다.")
        pictures = Pictures(images)
        labels = _page_labels(_assemble(report, layout, numbered, pictures, None))
        made = _assemble(report, layout, numbered, pictures, labels or {})
        data = made.file(covers=True)
        package.verify(data, made.parts.w.texts)
        content = content_notices(report, layout, numbered)
        return RenderedReport(data, (*content, *_notices(made.parts.found, labels is not None)))


def _notices(found: Findings, paged: bool) -> tuple[RenderNotice, ...]:
    """파일로 만들며 생긴 알림. 내용의 알림은 규칙(`content_notices`)이 낸다."""
    out = [
        notice("figure_missing", len(found.missing), found.missing),
        notice("table_shape", len(found.fixed_tables), found.fixed_tables),
        notice("table_too_wide", len(found.wide_tables), found.wide_tables),
        notice("blank_fields", 0, found.blanks),
        notice("fixed_text", 0, found.fixed_text),
        notice("figure_shrunk", found.shrunk),
        notice("cover_overflow", len(set(found.tight)), found.tight),
    ]
    out = [n for n in out if n.count]
    if found.small_title:
        out.append(notice("cover_title_small"))
    if found.spine:
        out.append(notice("spine"))
    return (*out, notice("logo"), notice("pages_estimated" if paged else "pages_unknown"),
            notice("font_name", 0, found.fonts))  # fmt: skip
