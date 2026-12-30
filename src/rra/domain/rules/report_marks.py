"""앱이 마지막으로 쓴 내용의 지문 (ADR 0137) — 사람이 고친 자리를 알아본다. 순수 함수.

문단·표에는 누가 썼는지(`origin`)가 붙지만, 고친 제목·지운 문단·지운 부록·지운 참고문헌에는 붙일
곳이 없다. 그래서 자리마다 앱이 쓴 내용의 지문을 남기고(`ReportWork.wrote`), 지금 내용과 다르면
사람이 고친 것으로 본다. 자리는 장·부록의 번호, "practical", "summary.<key>", "ref.<자료 id>" 다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Mapping
from typing import Any

from rra.domain.models.final_report import (
    Block,
    Chapter,
    FinalReport,
    Paragraph,
    Reference,
    ReportSummary,
    TableBlock,
)


def _said(b: Block) -> list[Any]:
    """사람이 바꿀 수 있는 글 — 출처·표시처럼 앱이 붙인 것은 보지 않는다."""
    if isinstance(b, Paragraph):
        return [b.id, b.text]
    rows = [[c.text for c in row] for row in b.rows] if isinstance(b, TableBlock) else []
    return [b.id, b.title, rows, b.notes]


def _sign(*said: Any) -> str:
    text = json.dumps(said, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _chapter(c: Chapter) -> str:
    return _sign(c.title, [[s.id, s.title, s.level, [_said(b) for b in s.blocks]]
                           for s in c.sections])  # fmt: skip


def ref_key(r: Reference) -> str:
    """올린 자료면 그 번호로, 자료의 참고문헌에서 옮긴 줄이면 글로 — 줄 번호는 다시 매겨진다."""
    return f"ref.{r.source_id or _sign(''.join(r.text.split()))}"


def places(report: FinalReport) -> dict[str, str]:
    """자리 → 지금 내용의 지문."""
    out = {c.id: _chapter(c) for c in report.chapters}
    out |= {a.id: _sign(a.title, [_said(b) for b in a.blocks]) for a in report.appendices}
    out["practical"] = _sign([_said(p) for p in report.practical])
    for key in ReportSummary.model_fields:
        out[f"summary.{key}"] = _sign([_said(p) for p in getattr(report.summary, key)])
    out |= {ref_key(r): _sign(r.text) for r in report.references}
    return out


def touched(report: FinalReport, wrote: Mapping[str, str]) -> set[str]:
    """앱이 쓴 뒤 사람이 고치거나 지운 자리."""
    now = places(report)
    return {k for k, sign in wrote.items() if now.get(k) != sign}


def carried(
    before: FinalReport, after: FinalReport, wrote: Mapping[str, str], fresh: Collection[str] = ()
) -> dict[str, str]:
    """앱이 before 를 after 로 바꾼 뒤의 지문 — 사람이 고친 자리는 고친 자리로 남는다.
    fresh: 앱이 통째로 새로 쓴 자리."""
    old, new = places(before), places(after)
    edited = touched(before, wrote)
    out = {k: s for k, s in wrote.items() if k in edited or k in new}
    for k, sign in new.items():
        if k in fresh or k not in old or (k in wrote and k not in edited):
            out[k] = sign
    return out
