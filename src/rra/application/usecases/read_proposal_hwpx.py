"""올린 제안서 HWPX → 세칙 별지 제2호서식 항목 값 (ADR 0094) — B1·B2·B6 공용 입구.

    # 조립 확장(compose_ext/<기능>.py)에서 — 어댑터는 조립만 안다
    spec = parts.forms["bylaw_annex02"]
    reader = ReadProposalHwpx(
        SandboxProposalReader(spec, default_limits(n), max_parallel=2, queue_wait_sec=20.0),
        max_bytes=n,
    )
    parsed = await reader(data)   # ParsedProposal(origin="upload", values, not_found, …)
    # 실패: ProposalUnreadable(code) — code ∈ empty·not_hwpx·too_large·unsafe·unreadable·busy

- 크기·빈 파일·zip 머리를 먼저 본다(자식 프로세스를 띄우기 전에 — 차례도 기다리지 않는다). 나머지
  검사(zip 상한·경로·XML)는 포트 구현이 격리 자식에서 한다.
- 격리 자식은 읽기 객체 하나에 `max_parallel` 개까지만 함께 뜬다(ADR 0113). 차례가 `queue_wait_sec`
  안에 오지 않으면 `busy` — 파일 탓이 아니므로 진입점은 503 으로 답한다. **기능마다 이 객체를 하나만
  만들어 나눠 쓴다**(요청마다 새로 만들면 상한이 없는 것과 같다).
- 돌려주는 `values` 는 `domain/rules/forms.normalize` 모양 — 못 찾은 항목은 빈칸,
  `not_found` 에 key.
- 빈 양식(본문 항목 없음 — `domain/rules/proposal_values.has_body`)인지는 부르는 쪽이 본다.
- 올린 글은 **비신뢰 텍스트**다. 화면·저장에는 `ctx.clean_data` 를, AI 에는 비신뢰 구획을 거친다.
- 원문 파일 보관은 부르는 쪽 몫이다(작업 문서의 `files/` — `ProjectManager.save_file`).
"""

from __future__ import annotations

from rra.application.ports.proposal_reader import ProposalReaderPort, ProposalUnreadable
from rra.domain.models.proposal_values import ParsedProposal

ZIP_MAGIC = b"PK\x03\x04"
DEFAULT_MAX_BYTES = 20 * 1024 * 1024


class ReadProposalHwpx:
    def __init__(self, reader: ProposalReaderPort, *, max_bytes: int = DEFAULT_MAX_BYTES):
        self.reader = reader
        self.max_bytes = max_bytes

    async def __call__(self, data: bytes) -> ParsedProposal:
        if not data:
            raise ProposalUnreadable("empty")
        if len(data) > self.max_bytes:
            raise ProposalUnreadable("too_large")
        if not data.startswith(ZIP_MAGIC):
            raise ProposalUnreadable("not_hwpx")
        return await self.reader.read(data)
