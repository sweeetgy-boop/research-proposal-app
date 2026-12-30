"""값이 같은 수가 그 항목의 수인지 묻는 글과 답 (ADR 0137) — 순수 함수.

"조사한 역 9곳" 과 "손잡이가 없는 곳 9곳" 은 글자로는 같은 수다. 규칙이 가리지 못한 문장만 AI 에
묻는다. **다른 대상이라고 뚜렷이 답한 것만** 표시를 떼고, 답이 없거나 모르겠다고 한 것은 남긴다 —
잘못 떼면 고르지 않은 숫자가 말없이 남는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from rra.domain.models.source_doc import SourceDoc
from rra.domain.rules import trust
from rra.domain.rules.number_conflicts import SENTENCE_GAP, has
from rra.domain.rules.number_marks import Unclear
from rra.domain.rules.source_refs import one_line

SHOWN = 240  # 보이는 문장 하나의 길이
MAX_SPOTS = 3  # 항목 하나에 보이는 자료의 자리 — 값마다


def _safe(text: str) -> str:
    return trust.escape_untrusted(text[:SHOWN]).replace("<", "‹")


def _said(docs: Mapping[str, SourceDoc], source: str, block: str, value: str) -> str:
    """그 조각에서 그 값을 말한 문장 — 표면 그 줄."""
    doc = docs.get(source)
    found = doc.block(block) if doc is not None else None
    if found is None:
        return ""
    if found.table is not None:
        rows: dict[int, list[str]] = {}
        for c in sorted(found.table.cells, key=lambda c: (c.row, c.col)):
            rows.setdefault(c.row, []).append(one_line(c.text))
        head = " | ".join(rows.get(0, []))
        line = next((" | ".join(r) for r in rows.values() if any(has(t, value) for t in r)), "")
        return f"{head} / {line}" if line else ""
    return next((s for s in SENTENCE_GAP.split(one_line(found.text)) if has(s, value)), "")


def prompt(items: Sequence[Unclear], docs: Mapping[str, SourceDoc]) -> str:
    codes: dict[str, str] = {}
    names, asked = [], []
    for n, u in enumerate(items, 1):
        c = u.conflict
        if c.id not in codes:
            codes[c.id] = f"n{len(codes) + 1}"
            lines = [
                f"- {_safe(s.value)}: {_safe(said)}"
                for s in c.sides
                for r in s.refs[:MAX_SPOTS]
                if (said := _said(docs, r.source, r.block, s.value))
            ]
            body = "\n".join(dict.fromkeys(lines))
            names.append(f'<n id="{codes[c.id]}">{_safe(one_line(c.item))}\n{body}</n>')
        value = next(
            (s.value for s in c.sides if s.value != c.chosen and has(u.sentence, s.value)), ""
        )
        before = f"<b>{_safe(u.before)}</b> " if u.before else ""
        asked.append(
            f'<s id="s{n}" n="{codes[c.id]}" value="{_safe(value)}">{before}{_safe(u.sentence)}</s>'
        )
    return "[항목]\n" + "\n".join(names) + "\n\n[볼 문장]\n" + "\n".join(asked)


def read(data: Any, count: int) -> dict[int, bool] | None:
    """문장의 차례 → 그 항목의 수인가. 모르겠다고 했거나 답하지 않은 문장은 넣지 않는다. 답의 꼴이
    아니면 None."""
    if not isinstance(data, Mapping) or not isinstance(data.get("answers"), list):
        return None
    index = {f"s{n}": n - 1 for n in range(1, count + 1)}
    out: dict[int, bool] = {}
    for row in data["answers"]:
        if not isinstance(row, Mapping) or row.get("s") not in index:
            continue
        if row.get("same") in ("yes", "no"):
            at = index[row["s"]]
            out[at] = out.get(at, False) or row["same"] == "yes"
    return out
