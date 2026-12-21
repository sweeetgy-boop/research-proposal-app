"""[특허 출원 완료] 표시 (ADR 0104 덧붙임 — E1).

과제 하나에 붙는 켬/끔 표시. 켠 날짜만 둔다 — 출원번호·출원인·출원일 같은 값은 받지
않는다(사람이 적지 않은 값을 앱이 지어낼 자리를 두지 않는다). 특허 문서가 없는 과제에도 켤 수
있다(특허를 앱 밖에서 낸 경우).

표시는 과제 id 와 그 과제를 만든 시각(`Project.created_at`)을 함께 적는다 — 과제를 지운 뒤
같은 id 로 새로 만든 과제에 옛 표시가 붙지 않는다(`domain/rules/patent_filing.mark_applies`). 단
기존 제안서에서 옮긴 과제는 id·만든 시각이 모두 제안서에서 정해지므로, 되돌린 뒤 같은 제안서로 다시
옮겨지면 표시가 다시 붙는다(같은 제안서·같은 주인이 켠 표시라 해롭지 않다).

홍보문(연구과제 홍보문 — 시작·중간 단계)의 "출원 전 기술 세부 내용 공개 주의" 는 이 표시와
과제의 특허 문서로 정한다. 다른 기능은
`ctx.services["patents"].patent_filing(owner, project_id)` 로만 읽는다.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict

FILING_DIR = "filing"  # 기능 데이터 폴더(`data/patents`) 아래 하위 폴더 — 백업 묶음 줄도 이 이름

# 화면 문구 (정해진 것 — 진입점은 그대로 쓴다)
FILING_LABEL = "특허 출원 완료"
FILING_CONFIRM = "출원 완료로 표시하면 홍보문에서 출원 전 주의가 사라집니다."
FILING_UNREADABLE = "특허 출원 완료 표시를 읽지 못했습니다. 관리자에게 알려 주십시오."


class FilingMark(BaseModel):
    """저장되는 표시 한 건 — 켜져 있을 때만 있다(끄면 지운다)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    project_id: str
    # 표시를 켤 때의 과제 만든 시각 — 같은 id 로 새로 만든 과제와 가른다
    project_created_at: str = ""
    filed_on: date  # 켠 날짜


class FilingStatus(BaseModel):
    """과제 하나의 지금 상태 — REST `GET …/filing` 의 모양."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    has_patent_docs: bool = False
    filed: bool = False
    filed_on: date | None = None
