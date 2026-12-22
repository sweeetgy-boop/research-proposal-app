"""올린 보고서 HWPX → 세칙 별지 제6호서식 항목 값 (ADR 0110) — 별지 제2호 입구
(`read_proposal_hwpx.ReadProposalHwpx`)와 같은 층 구조.

    # 조립 확장(compose_ext/reports.py)에서 — 어댑터는 조립만 안다
    port = SandboxReportReader(spec, default_limits(n), baseline=원본)
    reader = ReadReportHwpx(port, max_bytes=n)
    read = await reader(data)   # ReportRead(values, read, not_found, unclear, too_long, …)
    # 실패: ReportUnreadable(code)

- 크기·빈 파일·zip 머리를 먼저 본다(자식 프로세스를 띄우기 전에). 나머지 검사(zip 상한·경로·XML)는
  포트 구현이 격리 자식에서 한다.
- 서식이 아니면(`recognized` 가 아님 — 칸 머리글이 모자람) `wrong_form`, 서식은 맞는데 읽은 칸이
  하나도 없으면 `blank_form`. 문서를 만들지 않는다.
- 올린 글은 **비신뢰 텍스트**다. 화면·저장에는 `ctx.clean_data` 를 거친다. 이 길에는 AI 가 없다.
"""

from __future__ import annotations

from rra.application.ports.report_reader import ReportReaderPort, ReportUnreadable
from rra.domain.models.report_upload import ReportRead

ZIP_MAGIC = b"PK\x03\x04"
DEFAULT_MAX_BYTES = 20 * 1024 * 1024


class ReadReportHwpx:
    def __init__(self, reader: ReportReaderPort, *, max_bytes: int = DEFAULT_MAX_BYTES):
        self.reader = reader
        self.max_bytes = max_bytes

    async def __call__(self, data: bytes) -> ReportRead:
        if not data:
            raise ReportUnreadable("empty")
        if len(data) > self.max_bytes:
            raise ReportUnreadable("too_large")
        if not data.startswith(ZIP_MAGIC):
            raise ReportUnreadable("not_hwpx")
        read = await self.reader.read(data)
        if not read.recognized:
            raise ReportUnreadable("wrong_form")
        if not read.read:
            raise ReportUnreadable("blank_form")
        return read
