"""PromoRendererPort 구현 — 연구과제 홍보문 정리본 HWPX (ADR 0106 덧붙임).

양식 원본이 없는 문서를 python-hwpx 로 새로 만든다:

    첫 줄   홍보 단계: 시작|중간|종료           (lines[0] — 도메인이 정한 줄)
    둘째 줄 초안 — 홍보 담당 확인 전 배포하지 마십시오
    안내    뺀 수·근거 출처·(특허 출원 전 주의) 한 줄씩
    제목    연구과제 홍보문 초안
    갈래    보도자료·사내 소식(칸 이름 + 글, 문장마다 한 단락) / 영상 대본(표)

문의처는 이름만 두고 빈 단락(담당자가 적는다). 보안 F: 값은 sanitize(XML 금지 문자 제거)·굵은 글씨
표식 제거를 거쳐 python-hwpx 가 글 노드로 넣고, 결과의 모든 섹션 XML 을 defusedxml 로 다시 파싱한다
(`verify_hwpx`). 파일을 쓰지 않는다(bytes 반환). 아무것도 지어내지 않는다 — 받은 글만 그린다.
"""

from __future__ import annotations

import re
from typing import Any

from rra.adapters.rendering import hwpx_bold
from rra.adapters.rendering.hwpx import sanitize, verify_hwpx
from rra.domain.models.promo import PromoFile, PromoFileBlock

_LINE_BREAKS = re.compile("\r\n?|[\u0085\u2028\u2029]")
MAX_VALUE_CHARS = 20_000


def _clean(value: object) -> str:
    text = hwpx_bold.strip_marks(sanitize(value, limit=MAX_VALUE_CHARS))
    return _LINE_BREAKS.sub("\n", text).replace("\t", " ")


def _lines(value: object) -> list[str]:
    return [ln.strip() for ln in _clean(value).split("\n") if ln.strip()]


def _one(value: object) -> str:
    return " ".join(_lines(value))


class PromoHwpxRenderer:
    """연구과제 홍보문 정리본 렌더러 (상태 없음)."""

    def __repr__(self) -> str:
        return "PromoHwpxRenderer()"

    def render(self, doc: PromoFile) -> bytes:
        from hwpx.document import HwpxDocument

        out = HwpxDocument.new()
        for line in doc.lines:
            text = _one(line)
            if text:
                out.add_paragraph(text)
        out.add_heading(_one(doc.title), level=1)
        out.add_paragraph("")
        for block in doc.blocks:
            _block(out, block)
        data = out.to_bytes()
        verify_hwpx(data)  # 보안 F: 모든 섹션 XML 재파싱
        return data


def _block(out: Any, block: PromoFileBlock) -> None:
    out.add_heading(_one(block.title), level=2)
    for label, texts in block.fields:
        out.add_paragraph(f"【{_one(label)}】")
        lines = [ln for t in texts for ln in _lines(t)]
        for ln in lines or [""]:
            out.add_paragraph(ln)
    if block.columns:
        count = max(1, len(block.rows))
        table = out.add_table(count + 1, len(block.columns))
        for c, title in enumerate(block.columns):
            table.set_cell_text(0, c, _one(title))
        for r in range(count):
            row = block.rows[r] if r < len(block.rows) else []
            for c in range(len(block.columns)):
                table.set_cell_text(r + 1, c, _one(row[c]) if c < len(row) else "")
    out.add_paragraph("")
