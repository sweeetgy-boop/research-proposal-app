"""타당성 검토 시험 도우미 (ADR 0094) — 시험 안에서 만드는 가짜 제안서 HWPX.

실제 양식·규정 문구·과제명은 쓰지 않는다. 항목 제목은 서식 등록 정보
(`config/forms/bylaw_annex02.yaml`)에 있는 이름만, 내용은 지어낸 글이다.
"""

from __future__ import annotations

import io
import zipfile

PROPOSAL_LINES: list[str] = [
    "연구과제 제안서",
    "1. 연구개요",
    "가. 연구과제명 : 시험 배수 개선 연구",
    "나. 소요예산(추정액) : 예산과목 시험연구비 금액 : 12,000 천원",
    "다. 과제유형(해당사항에 체크) : 기초연구(   ), 응용연구( ○ ), 개발연구(   )",
    "2. 연구배경 및 목적(제안사유)",
    "(1) 정책적 중요도",
    "- 정책 문장.",
    "(2) 기술적 중요도",
    "- 배수로가 자주 막혀 노반이 젖는다.",
    "나. 연구목적",
    "- 배수 상태를 미리 알아낸다.",
    "다. 연구 방법 및 주요내용",
    "- 현장 조사 뒤 시험 구간에 센서를 둔다.",
    "3. 기대효과",
    "가. 경영혁신 측면",
    "- 점검 일을 줄인다.",
    "나. 기술혁신 측면",
    "- 감지 기술을 얻는다.",
    "다. 대외위상 측면",
    "- 안전 관리 사례가 된다.",
    "4. 연구결과 활용계획",
    "아. 매뉴얼 작성 및 배포 ( ○ )",
    "실용화 계획 : 시설 점검 계획에 넣는다.",
    "5. 특이사항 : 없음",
]


def proposal_hwpx(
    lines: list[str] | None = None, *, table_rows: list[tuple[str, str]] = ()
) -> bytes:
    """지어낸 제안서 HWPX — 줄마다 단락 하나, 끝에 제안자 표(선택)."""
    from hwpx.document import HwpxDocument

    doc = HwpxDocument.new()
    for line in PROPOSAL_LINES if lines is None else lines:
        doc.add_paragraph(line)
    if table_rows:
        table = doc.add_table(len(table_rows), 2)
        for i, (label, value) in enumerate(table_rows):
            table.set_cell_text(i, 0, label)
            table.set_cell_text(i, 1, value)
    return doc.to_bytes()


def raw_hwpx(section_xml: bytes, *, mimetype: bytes = b"application/hwp+zip") -> bytes:
    """손으로 짠 HWPX (악성 XML·이상한 구성 시험용)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(zipfile.ZipInfo("mimetype"), mimetype, compress_type=zipfile.ZIP_STORED)
        zf.writestr("Contents/section0.xml", section_xml)
    return buf.getvalue()


def zip_bomb(size: int = 30 * 1024 * 1024) -> bytes:
    """압축비가 아주 큰 항목 하나 — 펼치기 전에 상한에 걸려야 한다."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(zipfile.ZipInfo("mimetype"), b"application/hwp+zip")
        zf.writestr("Contents/section0.xml", b"\x00" * size, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


XXE_SECTION = (
    '<?xml version="1.0"?>\n'
    '<!DOCTYPE sec [<!ENTITY leak SYSTEM "file:///etc/hosts">]>\n'
    '<sec xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">'
    "<hp:p><hp:run><hp:t>가. 연구과제명 : &leak;</hp:t></hp:run></hp:p></sec>"
).encode()


def zip_slip() -> bytes:
    """zip 안 경로가 바깥을 가리키는 파일 — 펼치기 전에 거절해야 한다."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(zipfile.ZipInfo("mimetype"), b"application/hwp+zip")
        zf.writestr("../../outside.xml", b"<sec/>")
        zf.writestr("Contents/section0.xml", b"<sec/>")
    return buf.getvalue()
