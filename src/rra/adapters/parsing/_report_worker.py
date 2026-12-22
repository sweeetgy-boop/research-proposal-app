"""HWPX → 단락·표 짜임 (ADR 0110). 샌드박스 자식 프로세스에서만 import 된다.

    python -I -m rra.adapters.sources._worker report_hwpx <limits-json>  < 파일

별지 제2호 읽기가 쓰는 글줄 파서(`alio.extract.hwpx`)는 표의 칸 주소를 버린다 — 별지 제6호는 칸이
"머리글 칸의 오른쪽·아래 칸"이라 글줄만으로는 빈 칸과 값 칸을 가를 수 없다. 여기서는 **짜임만**
돌려준다(칸 찾기는 `domain/rules/report_upload` — 순수 함수):

    {"paras": [P…], "truncated": bool}
    P    = {"t": 글, "b": [TBL…]}          # 단락 자신의 글 + 그 단락에 든 표 ("b" 는 있을 때만)
    TBL  = {"c": [CELL…]}
    CELL = {"r": 행, "c": 열, "rs": 행 병합, "cs": 열 병합, "p": [P…]}

압축 검사(항목 수·경로·크기·압축비)와 항목 읽기는 글줄 파서의 함수를 그대로 쓴다. XML 은 defusedxml
(DTD 금지 → XXE·billion laughs 차단). 글자 수·칸 수·표 겹침 깊이에 상한이 있다 — 넘으면 뒤를 버리고
`truncated`. 머리말·꼬리말·글상자 안의 글은 읽지 않는다(서식의 칸이 아니다).
"""

from __future__ import annotations

import io
import zipfile
from typing import Any

from rra.adapters.sources.alio.extract.hwpx import (
    _SECTION,
    MIMETYPE,
    NotHwpx,
    _local,
    _read,
    check_archive,
)

MAX_CELLS = 20_000
MAX_PARAS = 60_000
MAX_DEPTH = 6  # 표 안의 표 — 이보다 깊으면 읽지 않는다


class _Budget:
    def __init__(self, chars: int):
        self.chars = chars
        self.cells = MAX_CELLS
        self.paras = MAX_PARAS
        self.truncated = False

    def take(self, text: str) -> str:
        if len(text) > self.chars:
            self.truncated = True
            text = text[: max(self.chars, 0)]
        self.chars -= len(text)
        return text


def extract(data: bytes, limits: dict[str, Any]) -> dict[str, Any]:
    from defusedxml.ElementTree import fromstring

    cap = int(float(limits["max_input_mb"]) * 1024 * 1024)
    budget = _Budget(int(limits["max_text_chars"]))
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        check_archive(
            zf,
            cap=cap,
            ratio=int(limits["max_zip_ratio"]),
            max_entries=int(limits["max_zip_entries"]),
        )
        if _read(zf, "mimetype", 64).strip() != MIMETYPE:
            raise NotHwpx("mimetype")
        sections = sorted((int(m.group(1)), n) for n in zf.namelist() if (m := _SECTION.match(n)))
        if not sections:
            raise NotHwpx("no sections")
        paras: list[dict[str, Any]] = []
        for _, name in sections:
            root = fromstring(_read(zf, name, cap), forbid_dtd=True)
            for child in root:
                if _local(child.tag) == "p" and not budget.truncated:
                    paras.append(_para(child, budget, 0))
    return {"paras": paras, "truncated": budget.truncated}


def _text(t: Any) -> str:
    """<hp:t> 하나의 글 — 줄 나눔 요소는 줄바꿈, 그 밖의 요소(탭·고정폭 빈칸)는 빈칸."""
    out = [t.text or ""]
    for child in t:
        out.append("\n" if _local(child.tag) == "lineBreak" else " ")
        out.append(child.tail or "")
    return "".join(out)


def _para(p: Any, budget: _Budget, depth: int) -> dict[str, Any]:
    budget.paras -= 1
    if budget.paras < 0:
        budget.truncated = True
        return {"t": ""}
    texts: list[str] = []
    tables: list[dict[str, Any]] = []
    for run in p:
        if _local(run.tag) != "run":
            continue
        for child in run:
            tag = _local(child.tag)
            if tag == "t":
                texts.append(_text(child))
            elif tag == "tbl" and depth < MAX_DEPTH and not budget.truncated:
                tables.append(_table(child, budget, depth + 1))
    out: dict[str, Any] = {"t": budget.take("".join(texts))}
    if tables:
        out["b"] = tables
    return out


def _int(node: Any, name: str, default: int) -> int:
    try:
        return max(0, int(node.get(name, default))) if node is not None else default
    except (TypeError, ValueError):
        return default


def _table(tbl: Any, budget: _Budget, depth: int) -> dict[str, Any]:
    cells: list[dict[str, Any]] = []
    rows = [tr for tr in tbl if _local(tr.tag) == "tr"]
    for r, tr in enumerate(rows):
        for c, tc in enumerate(x for x in tr if _local(x.tag) == "tc"):
            budget.cells -= 1
            if budget.cells < 0 or budget.truncated:
                budget.truncated = True
                return {"c": cells}
            addr = span = sub = None
            for part in tc:
                tag = _local(part.tag)
                if tag == "cellAddr":
                    addr = part
                elif tag == "cellSpan":
                    span = part
                elif tag == "subList" and sub is None:
                    sub = part
            paras = [
                _para(q, budget, depth)
                for q in (sub if sub is not None else ())
                if _local(q.tag) == "p"
            ]
            cells.append(
                {
                    "r": _int(addr, "rowAddr", r),
                    "c": _int(addr, "colAddr", c),
                    "rs": max(1, _int(span, "rowSpan", 1)),
                    "cs": max(1, _int(span, "colSpan", 1)),
                    "p": paras,
                }
            )
    return {"c": cells}
