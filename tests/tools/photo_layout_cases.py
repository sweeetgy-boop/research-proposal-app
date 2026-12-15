"""현황 사진 배치 규칙의 공용 시험 표 만들기 (ADR 0086).

화면 미리보기(web/src/features/photos/model.ts)와 HWPX 가 같은 격자·이름표·자르기를 쓰는지
양쪽 시험이 같은 표(tests/fixtures/photos/layout_cases.json)로 확인한다. 표는
`domain/rules/photos` 의 출력이다 — 규칙을 바꾸면 이 도구로 다시 만든다.

    .venv/bin/python -m tests.tools.photo_layout_cases        # 표 다시 쓰기

`tests/domain/test_photos_layout_fixture.py` 가 표와 규칙이 같은지 본다. 사진은 없다(숫자뿐).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from rra.domain.models.photo import MAX_PER_KIND, Photo, PhotoGroup
from rra.domain.rules import photos as rules

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "photos" / "layout_cases.json"
BODY_WIDTH = 43606  # 양식 본문 폭 153.8mm (HWPUNIT) — 크기 계산 예시용
_SIZES = [(2000, 1500), (1500, 2000), (2000, 1125), (2000, 2000), (2000, 500), (600, 2000)]
_LABELS = ["현재 상태", "", "점검 뒤", "작업 전", "작업 중", "작업 후"]
_NOTES = ["", "2명", "", "30분", "", ""]


def _r(value: float) -> float:
    return round(value, 6)


def _photo(i: int, *, sized: bool = True, focus: tuple[float, float] = (0.5, 0.5)) -> Photo:
    w, h = _SIZES[i % len(_SIZES)] if sized else (0, 0)
    return Photo(
        id=f"{i:032x}",
        label=_LABELS[i % len(_LABELS)],
        note=_NOTES[i % len(_NOTES)],
        focus_x=focus[0],
        focus_y=focus[1],
        width=w,
        height=h,
    )


def _grid(kind: str, count: int) -> dict[str, Any]:
    grid = rules.layout(kind, count)
    group = PhotoGroup(id="pgcase01", kind=kind, photos=[_photo(i) for i in range(count)])
    aspect = rules.cell_aspect(group.photos)
    size = rules.measure(grid, aspect, BODY_WIDTH)
    return {
        "kind": kind,
        "count": count,
        "rows": [list(row) for row in grid.rows],
        "per_row": grid.per_row,
        "columns": [[name, _r(share)] for name, share in grid.columns],
        "block_share": _r(grid.block_share),
        "photo_share": _r(grid.photo_share),
        "cells": [[[name, index] for name, index in row] for row in grid.cells],
        "labels": [rules.label_text(group, i) for i in range(count)],
        "aspect": _r(aspect),
        "size": {
            "body_width": BODY_WIDTH,
            "width": size.width,
            "height": size.height,
            "photo_width": size.photo_width,
            "photo_height": size.photo_height,
            "column_widths": list(size.column_widths),
        },
    }


def _aspects() -> list[dict[str, Any]]:
    sets = [[0], [1], [4], [5], [0, 1], [0, 2], [1, 1], [0, 1, 2], [0, 3], [2, 2, 4]]
    out = []
    for picks in sets:
        photos = [_photo(i) for i in picks]
        out.append(
            {
                "sizes": [[p.width, p.height] for p in photos],
                "aspect": _r(rules.cell_aspect(photos)),
            }
        )
    out.append(
        {"sizes": [[0, 0], [0, 0]], "aspect": _r(rules.cell_aspect([_photo(0, sized=False)] * 2))}
    )
    return out


def _crops() -> list[dict[str, Any]]:
    cases = [
        (2000, 1500, 16 / 9, 0.5, 0.5),
        (2000, 1500, 4 / 3, 0.5, 0.5),
        (1500, 2000, 4 / 3, 0.5, 0.0),
        (1500, 2000, 4 / 3, 0.5, 1.0),
        (1500, 2000, 4 / 3, 0.5, 0.25),
        (2000, 500, 16 / 9, 0.0, 0.5),
        (2000, 500, 16 / 9, 1.0, 0.5),
        (2000, 1125, 1.0, 0.3, 0.5),
    ]
    return [
        {
            "width": w,
            "height": h,
            "aspect": _r(a),
            "focus_x": fx,
            "focus_y": fy,
            "box": list(rules.crop_box(w, h, a, fx, fy)),
        }
        for w, h, a, fx, fy in cases
    ]


def _numbering() -> dict[str, Any]:
    order = ["title", "tech_importance", "objective", "method"]
    groups = [
        PhotoGroup(id="pgaaaa01", section="method", photos=[_photo(0)]),
        PhotoGroup(id="pgaaaa02", section="tech_importance", after=None, photos=[_photo(1)]),
        PhotoGroup(id="pgaaaa03", section="tech_importance", after=1, photos=[_photo(2)]),
        PhotoGroup(id="pgaaaa04", section=None, photos=[_photo(3)]),
        PhotoGroup(id="pgaaaa05", section="tech_importance", after=0, photos=[_photo(4)]),
    ]
    resolved = rules.resolve(groups)
    return {
        "section_order": order,
        "default_section": rules.DEFAULT_SECTION,
        "groups": [{"id": g.id, "section": g.section, "after": g.after} for g in groups],
        "numbers": rules.numbering(resolved, order),
    }


def build() -> dict[str, Any]:
    return {
        "note": "domain/rules/photos 의 출력 — tests/tools/photo_layout_cases.py 로 다시 만든다",
        "shares": {
            "single": rules.SINGLE_SHARE,
            "gap": rules.GAP_SHARE,
            "arrow": rules.ARROW_SHARE,
            "arrow_text": rules.ARROW,
        },
        "grids": [
            _grid(kind, count)
            for kind, limit in MAX_PER_KIND.items()
            for count in range(1, limit + 1)
        ],
        "aspects": _aspects(),
        "crops": _crops(),
        "numbering": _numbering(),
    }


def main() -> None:
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(json.dumps(build(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{FIXTURE.name}: grids {len(build()['grids'])}")


if __name__ == "__main__":
    main()
