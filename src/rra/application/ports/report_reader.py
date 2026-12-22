"""올린 보고서 파일 읽기 포트 (ADR 0110).

`ReportReaderPort.read(data)` — HWPX 바이트 → 세칙 별지 제6호서식 「연구완료 (중간) 보고서」 항목 값
(`ReportRead`). 구현은 격리 자식 프로세스에서 파일을 연다(보안 B: subprocess 격리·zip 상한·
defusedxml). 실패는 `ReportUnreadable(code)` 하나로만 올라온다 — 메시지에 파일 내용·경로를 넣지
않는다.

code: `empty`(빈 파일) | `not_hwpx`(HWPX 가 아님·깨진 zip) | `too_large`(크기·압축비·항목 수 상한) |
`unsafe`(zip 안의 경로가 위험함) | `unreadable`(그 밖 — 시간·메모리 상한, XML 외부 엔티티 등) |
`wrong_form`(이 서식의 칸 머리글이 없다 — 다른 서식·다른 문서) | `blank_form`(서식은 맞는데 읽은
칸이 하나도 없다) | `busy`(동시에 읽는 파일이 많아 차례가 오지 않았다 — 잠시 뒤 다시). `wrong_form`·
`blank_form` 은 유스케이스(`ReadReportHwpx`)가 정한다.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.report_upload import ReportRead

READ_CODES: tuple[str, ...] = (
    "empty",
    "not_hwpx",
    "too_large",
    "unsafe",
    "unreadable",
    "wrong_form",
    "blank_form",
    "busy",
)


class ReportUnreadable(Exception):
    """올린 파일을 읽지 못함. code 는 READ_CODES 가운데 하나."""

    def __init__(self, code: str):
        code = code if code in READ_CODES else "unreadable"
        super().__init__(code)
        self.code = code


@runtime_checkable
class ReportReaderPort(Protocol):
    async def read(self, data: bytes) -> ReportRead:
        """HWPX 바이트 → 항목 값. 못 읽으면 ReportUnreadable."""
        ...
