"""PatentRendererPort 구현 — 특허 문서 정리본 HWPX (ADR 0104).

양식 원본이 없는 문서(선행기술 조사서·직무발명 신고서 초안·명세서 초안)를 python-hwpx 로 새로
만든다:

    첫 줄   변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오   (banner)
    제목    선행기술 조사서 / 직무발명 신고서 초안 / 특허 명세서·청구항 초안
    안내    notices 한 줄씩
    항목    묶음(group)마다 머리글 + 항목 이름 + 글(문장마다 한 단락) / 표

비워 두는 칸(blank — 발명자·기여도)은 이름만 두고 빈 단락. 출원번호·서명·제출 칸은 없다.
보안 F: 값은 sanitize(XML 금지 문자 제거)·굵은 글씨 표식 제거를 거쳐 python-hwpx 가 글 노드로 넣고,
결과의 모든 섹션 XML 을 defusedxml 로 다시 파싱한다(`verify_hwpx`). 파일을 쓰지 않는다(bytes 반환).
아무것도 지어내지 않는다 — 받은 값만 그린다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from rra.adapters.rendering import hwpx_bold
from rra.adapters.rendering.hwpx import sanitize, verify_hwpx
from rra.domain.models.form import FormSection, FormSpec
from rra.domain.rules import forms as form_rules

_LINE_BREAKS = re.compile("\r\n?|[\u0085\u2028\u2029]")
MAX_VALUE_CHARS = 20_000


def _clean(value: object) -> str:
    text = hwpx_bold.strip_marks(sanitize(value, limit=MAX_VALUE_CHARS))
    return _LINE_BREAKS.sub("\n", text).replace("\t", " ")


def _lines(value: object) -> list[str]:
    return [ln.strip() for ln in _clean(value).split("\n") if ln.strip()]


class PatentDraftRenderer:
    """특허 문서 정리본 렌더러 (상태 없음)."""

    def __repr__(self) -> str:
        return "PatentDraftRenderer()"

    def render(
        self,
        spec: FormSpec,
        values: Mapping[str, Any],
        *,
        banner: str,
        notices: Sequence[str] = (),
    ) -> bytes:
        from hwpx.document import HwpxDocument

        shaped = form_rules.normalize(spec, values)
        doc = HwpxDocument.new()
        doc.add_paragraph(" ".join(_lines(banner)))
        doc.add_heading(" ".join(_lines(spec.name)), level=1)
        for line in notices:
            for ln in _lines(line):
                doc.add_paragraph(ln)
        doc.add_paragraph("")
        group = None
        for section in spec.sections:
            if section.group and section.group != group:
                group = section.group
                doc.add_heading(" ".join(_lines(group)), level=2)
            _section(doc, section, shaped[section.key])
        data = doc.to_bytes()
        verify_hwpx(data)  # 보안 F: 모든 섹션 XML 재파싱
        return data


def _section(doc: Any, section: FormSection, value: Any) -> None:
    title = " ".join(_lines(section.title))
    if section.kind == "table":
        _table(doc, section, value)
        return
    doc.add_paragraph(f"【{title}】")
    if section.kind == "blank":
        doc.add_paragraph("")
    elif section.kind == "paragraphs":
        lines = [ln for v in value for ln in _lines(v)]
        for ln in lines or [""]:
            doc.add_paragraph(f"{section.bullet}{ln}" if ln else "")
    elif section.kind == "choice":
        labels = [o.label for o in section.options if o.key in value]
        doc.add_paragraph(", ".join(labels))
    else:
        doc.add_paragraph(" ".join(_lines(value)))
    doc.add_paragraph("")


def _table(doc: Any, section: FormSection, rows: Sequence[Mapping[str, str]]) -> None:
    doc.add_paragraph(f"【{' '.join(_lines(section.title))}】")
    count = max(1, len(rows))
    table = doc.add_table(count + 1, len(section.columns))
    for c, column in enumerate(section.columns):
        table.set_cell_text(0, c, column.title)
    for r in range(count):
        row = rows[r] if r < len(rows) else {}
        for c, column in enumerate(section.columns):
            table.set_cell_text(r + 1, c, " ".join(_lines(row.get(column.key, ""))))
    doc.add_paragraph("")
