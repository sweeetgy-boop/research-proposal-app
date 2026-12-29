"""지어낸 용역보고서를 네 형식(HWPX·HWP·PDF·DOCX)으로 만든다 (ADR 0135).

    from tests.tools import sample_reports as samples
    report = samples.small()              # 시험용 — 네 형식이 같은 조각이 되어야 하는 내용
    data = samples.write("hwp", report)   # 파일 바이트

    .venv/bin/python tools/make_sample_reports.py <폴더>   # 30쪽 넘는 두 보고서를 네 형식으로

내용은 모두 지어낸 것이다. 저장소에는 만든 파일을 두지 않는다 — 시험이 그때 만든다.
한글·워드로 만든 파일이 아니라 공개된 형식 설명대로 직접 쓴 최소한의 파일이다.
"""

from __future__ import annotations

from tests.tools.sample_reports import docx, hwp, hwpx, pdf
from tests.tools.sample_reports.content import Report, big, long, small

FORMATS = ("hwpx", "hwp", "pdf", "docx")
_WRITERS = {"hwpx": hwpx.write, "hwp": hwp.write, "pdf": pdf.write, "docx": docx.write}

__all__ = ["FORMATS", "Report", "big", "long", "small", "write"]


def write(fmt: str, report: Report, **options) -> bytes:
    return _WRITERS[fmt](report, **options)
