"""서식 등록 시험 도우미 (ADR 0090) — 시험 안에서 만드는 가짜 양식(HWPX)과 결과 읽기.

실제 양식·규정 문구는 쓰지 않는다. 가짜 양식은 python-hwpx 로 만들고, 결과는 이 모듈의 읽기 함수
(defusedxml — 어댑터의 스캐너와 다른 길)로 다시 파싱해 확인한다.
"""

from __future__ import annotations

import io
import zipfile
from typing import Any

import defusedxml.ElementTree as DET

from rra.domain.models.form import FormSpec

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
SECTION = "Contents/section0.xml"


def spec_of(**over: Any) -> FormSpec:
    """시험용 등록 정보 — 가짜 양식(`fake_form`)의 칸 이름과 맞춘 것."""
    base: dict[str, Any] = {
        "id": "test_form",
        "number": "시험 별지 제99호서식",
        "name": "시험 검토서",
        "regulation": "시험 규정",
        "basis": "제1조",
        "revised": "2026.01.01.",
        "original": "test_form_original.hwpx",
        "doc_kind": "feasibility_review",
        "sections": [
            {
                "key": "title",
                "title": "과제명",
                "kind": "text",
                "required": True,
                "anchor": {"label": "과제명:", "fill": "same", "sample": True},
            },
            {
                "key": "project",
                "title": "연구과제명",
                "kind": "text",
                "anchor": {"label": "연구과제명", "fill": "right"},
            },
            {
                "key": "field",
                "title": "분야",
                "kind": "choice",
                "anchor": {"label": "분야", "fill": "right"},
                "options": [
                    {"key": "management", "label": "경영"},
                    {"key": "technology", "label": "기술"},
                ],
            },
            {
                "key": "task_type",
                "title": "과제유형",
                "kind": "choice",
                "mark": "paren",
                "anchor": {"label": "과제유형", "fill": "right"},
                "options": [
                    {"key": "basic", "label": "기초연구"},
                    {"key": "applied", "label": "응용연구"},
                ],
            },
            {
                "key": "background",
                "title": "연구배경",
                "kind": "paragraphs",
                "required": True,
                "bullet": "- ",
                "anchor": {"label": "1. 연구배경", "fill": "below"},
            },
            {
                "key": "review",
                "title": "검토배경",
                "kind": "paragraphs",
                "bullet": "- ",
                "anchor": {"label": "○ 검토배경", "fill": "after", "take": 1, "sample": True},
            },
            {
                "key": "objective",
                "title": "연구목적",
                "kind": "paragraphs",
                "anchor": {"label": "○ 연구목적", "fill": "after"},
            },
            {"key": "grade", "title": "검토결과", "kind": "blank"},
            {
                "key": "prior",
                "title": "선행연구",
                "kind": "table",
                "anchor": {"label": "연구수행기관", "footer_rows": 1},
                "columns": [
                    {"key": "org", "title": "연구수행기관"},
                    {"key": "content", "title": "연구개발 내용"},
                    {"key": "use", "title": "활용현황"},
                ],
            },
            {"key": "sign", "title": "성명", "kind": "blank"},
        ],
        "inherits": [{"from": "proposal", "map": {"title": "title", "objective": "objective"}}],
    }
    base.update(over)
    return FormSpec.model_validate(base)


def fake_form() -> bytes:
    """표가 있는 작은 가짜 양식. 칸 이름은 지어낸 것이다."""
    from hwpx.document import HwpxDocument

    doc = HwpxDocument.new()
    doc.add_paragraph("[별지 제99호서식]")
    doc.add_paragraph("시험 검토서")
    doc.add_paragraph("과제명: 예시 과제 000")
    a = doc.add_table(4, 4)
    a.merge_cells(0, 1, 0, 3)
    a.set_cell_text(0, 0, "연구과제명")
    a.set_cell_text(1, 0, "분 야")
    a.set_cell_text(1, 1, "□경영  □기술")
    a.set_cell_text(1, 2, "과제유형")
    a.set_cell_text(1, 3, "기초연구(    ), 응용연구(    )")
    a.merge_cells(2, 0, 2, 3)
    a.set_cell_text(2, 0, "1. 연구배경")
    a.merge_cells(3, 0, 3, 3)
    doc.add_paragraph("○ 검토배경")
    doc.add_paragraph("- 00")
    doc.add_paragraph("○ 연구목적")
    doc.add_paragraph("□ 검토결과 : ( A / B / C )")
    b = doc.add_table(4, 3)
    for c, head in enumerate(("연구수행기관", "연구개발 내용", "활용현황")):
        b.set_cell_text(0, c, head)
    b.merge_cells(3, 0, 3, 1)
    b.set_cell_text(3, 0, "합계")
    c = doc.add_table(1, 2)
    c.set_cell_text(0, 0, "성 명")
    c.set_cell_text(0, 1, "(인)")
    doc.add_paragraph("맺음 단락")
    return doc.to_bytes()


def section_xml(data: bytes, name: str = SECTION) -> str:
    return zipfile.ZipFile(io.BytesIO(data)).read(name).decode("utf-8")


def with_section(data: bytes, xml: str, name: str = SECTION) -> bytes:
    """zip 의 섹션 XML 만 바꾼 사본 (손으로 만든 XML 을 양식으로 쓸 때)."""
    src = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for info in src.infolist():
            body = xml.encode("utf-8") if info.filename == name else src.read(info.filename)
            out.writestr(info, body)
    return buf.getvalue()


def _para_text(p: Any) -> str:
    out = []
    for run in p.findall(f"{HP}run"):
        for t in run.findall(f"{HP}t"):
            out.append(t.text or "")
            for child in t:  # 글 안의 줄바꿈·탭 요소
                out.append({"lineBreak": "\n", "tab": "\t"}.get(child.tag.split("}")[-1], ""))
                out.append(child.tail or "")
    return "".join(out)


def body_paragraphs(data: bytes) -> list[str]:
    """본문(표 밖) 단락의 글 — 문서 순서."""
    root = DET.fromstring(section_xml(data))
    return [_para_text(p) for p in root.findall(f"{HP}p")]


def tables(data: bytes) -> list[list[list[str]]]:
    """표 → 행 → 칸의 글(칸 안 단락은 줄바꿈으로 잇는다) — 문서 순서, 표 안의 표도 든다."""
    root = DET.fromstring(section_xml(data))
    out = []
    for tbl in root.iter(f"{HP}tbl"):
        rows = []
        for tr in tbl.findall(f"{HP}tr"):
            cells = []
            for tc in tr.findall(f"{HP}tc"):
                sub = tc.find(f"{HP}subList")
                paras = sub.findall(f"{HP}p") if sub is not None else []
                cells.append("\n".join(_para_text(p) for p in paras))
            rows.append(cells)
        out.append(rows)
    return out


def table_attrs(data: bytes) -> list[dict[str, Any]]:
    """표마다 rowCnt 와 칸 주소 [(rowAddr, colAddr, rowSpan)]."""
    root = DET.fromstring(section_xml(data))
    out = []
    for tbl in root.iter(f"{HP}tbl"):
        cells = []
        for tc in tbl.findall(f"{HP}tr/{HP}tc"):
            addr, span = tc.find(f"{HP}cellAddr"), tc.find(f"{HP}cellSpan")
            cells.append(
                (int(addr.get("rowAddr")), int(addr.get("colAddr")), int(span.get("rowSpan")))
            )
        out.append({"rowCnt": int(tbl.get("rowCnt")), "cells": cells})
    return out
