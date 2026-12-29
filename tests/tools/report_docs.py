"""연구보고서 규칙 시험의 지어낸 자료 — 읽은 결과(`SourceDoc`)를 짧게 만든다.

    doc("1. 배수로", "막힘 건수는 52건이다.", table("건수", [["해", "건수"], ["첫째 해", "7"]]))

"1. 배수로"·"1.1 해마다의 건수" 처럼 번호로 시작하는 글은 제목, 나머지는 문단이다."""

from __future__ import annotations

import re

from rra.domain.models.source_doc import (
    CaptionLabel,
    LostObject,
    SourceBlock,
    SourceDoc,
    SourceFigure,
    SourceTable,
    TableCell,
)

SHA = "a" * 64


def table(title: str, rows: list[list[str]], number: str = "") -> tuple:
    return ("table", title, rows, number)


def figure(title: str, number: str = "", image: str | None = SHA) -> tuple:
    return ("figure", title, image, number)


def doc(*items, title: str = "", lost: tuple[LostObject, ...] = ()) -> SourceDoc:
    blocks: list[SourceBlock] = []
    way: list[str] = []

    def add(kind: str, **kw) -> SourceBlock:
        block = SourceBlock(id=f"b{len(blocks) + 1:04d}", kind=kind, page=len(blocks) + 1, **kw)
        blocks.append(block)
        return block

    for item in items:
        if isinstance(item, tuple):
            kind, name, body, number = item
            target = f"b{len(blocks) + 2:04d}"
            label = CaptionLabel(kind=kind, number=number, title=name)
            cap = add("caption", text=name, label=label, targets=[target], path=list(way))
            if kind == "table":
                cells = [
                    TableCell(row=r, col=c, text=t)
                    for r, row in enumerate(body)
                    for c, t in enumerate(row)
                ]
                grid = SourceTable(rows=len(body), cols=len(body[0]), cells=cells)
                add("table", table=grid, caption=cap.id, path=list(way))
            else:
                shown = SourceFigure(image=body, media_type="image/png", width=600, height=300)
                add("figure", figure=shown, caption=cap.id, path=list(way))
        elif m := re.match(r"(\d+(?:\.\d+)*)\.? \S|(참고문헌|부록|목차)", item):
            level = m[1].count(".") + 1 if m[1] else 1
            del way[level - 1 :]
            add("heading", text=item, level=level, path=list(way))
            way.append(item)
        else:
            add("paragraph", text=item, path=list(way))
    return SourceDoc(format="hwpx", title=title, blocks=blocks, lost=list(lost))
