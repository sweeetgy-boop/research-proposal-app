"""올린 보고서 파일(HWPX·HWP·PDF·DOCX) 읽기 포트 (ADR 0135).

`SourceReaderPort.read(name, data)` — 파일 바이트 → `SourceRead`(형식과 무관한 조각 + 다시 담은
그림). 형식은 내용으로 가리고, 이름의 확장자와 다르면 읽지 않는다. 구현은 격리 자식 프로세스에서
파일을 연다(보안 B). 실패는 `SourceUnreadable(code)` 하나로만 올라온다 — 파일 내용·경로를 넣지
않는다. 화면 문구는 `SourceUnreadable.message`.

일부만 못 읽은 것(글자를 읽을 수 없는 쪽·못 옮긴 그림)은 실패가 아니다 — `SourceDoc.issues`·`lost`.

code (`READ_CODES`): `empty` 빈 파일 | `unsupported` 다루지 않는 형식 | `old_format` 옛 형식(DOC·한글 97)
| `mismatch` 확장자와 내용이 다름 | `encrypted` 암호 | `distribution` 배포용 한글 문서 | `damaged` 깨짐 |
`unsafe` zip 안의 경로·XML 선언이 위험함 | `too_large` 크기 상한 | `too_many_pages` 쪽 수 상한 | `timeout` 시간
상한 | `scanned` 모든 쪽의 글자를 읽을 수 없음 | `no_text` 글이 없음 | `busy` 차례가 오지 않음 | `unreadable` 그 밖.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.source_doc import SourceRead
from rra.domain.rules import source_messages

READ_CODES = source_messages.CODES


class SourceUnreadable(Exception):
    """파일을 읽지 못함. code 는 READ_CODES 가운데 하나."""

    def __init__(self, code: str, *, actual: str = ""):
        code = code if code in READ_CODES else "unreadable"
        super().__init__(code)
        self.code = code
        self.message = source_messages.unreadable(code, actual=actual)


@runtime_checkable
class SourceReaderPort(Protocol):
    async def read(self, name: str, data: bytes) -> SourceRead:
        """파일 → 조각과 그림. 못 읽으면 SourceUnreadable."""
        ...
