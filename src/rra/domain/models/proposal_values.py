"""제안서를 서식 항목으로 읽은 결과 (ADR 0094).

제안서(세칙 별지 제2호서식 「연구과제 제안서」)의 값은 `config/forms/bylaw_annex02.yaml` 의 항목
key 를 쓴다 — `domain/rules/forms.normalize` 모양(text → str, paragraphs → list[str],
choice → list[선택지 key], blank → "").

두 갈래가 같은 모양을 낸다:
- 앱에서 만든 제안서(run 의 지금 버전) → `application/usecases/proposal_values.ProposalValues`
- 올린 HWPX 파일 → `application/usecases/read_proposal_hwpx.ReadProposalHwpx`

B1(타당성 검토서)·B2(연구계획서)·B6(문서 다듬기)이 함께 쓴다.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ProposalOrigin = Literal["run", "upload"]


class ParsedProposal(BaseModel):
    """제안서 → 별지 제2호서식 항목 값.

    - `values`: {모든 항목 key: 맞춘 값}. 못 찾은 항목·모르는 값은 빈칸(지어내지 않는다).
    - `not_found`: 올린 파일에서 **항목 제목을 찾지 못한** 항목 key(등록 순서). 제목은 찾았는데
      내용이 빈 항목은 여기에 들지 않는다(빈칸일 뿐). 앱 제안서에서는 늘 빈 목록.
    - 올린 파일의 글은 비신뢰 텍스트다 — 화면·AI 에 넘길 때 그렇게 다룬다.
    """

    model_config = ConfigDict(frozen=True)

    origin: ProposalOrigin
    values: dict[str, Any] = Field(default_factory=dict)
    not_found: list[str] = Field(default_factory=list)
    # 확인 필요 — 제목은 찾았는데 값 꼴이 맞지 않아 **그 칸만 비운** 항목 {key: 사유 코드}.
    # multiple_marks(하나만 고르는 칸에 표시가 둘 이상) | bad_value(그 밖). 화면 문구는
    # `domain/rules/proposal_values.UNCLEAR_LABELS`. not_found 와 겹치지 않는다.
    unclear: dict[str, str] = Field(default_factory=dict)
    title: str = ""  # 연구과제명 (values["title"] 과 같다 — 목록·문서 제목용)
    run_id: str | None = None  # origin=run 일 때 그 제안서 번호 (화면에 보이지 않는다)
    version: int | None = None  # origin=run 일 때 읽은 초안 버전
    line_count: int = 0  # origin=upload 일 때 파일에서 읽은 글줄 수
    truncated: bool = False  # 파일 글이 길어 뒤를 잘랐다
