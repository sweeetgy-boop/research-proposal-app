"""과제의 분야 — 경영 / 기술 (ADR 0122, 세칙 별지 제6·7호서식의 "분야" 칸).

값(key)은 서식 등록 정보(`config/forms/bylaw_annex06.yaml`·`07.yaml` 의 `field`)의 선택지 그대로다.
앱이 과제 글로 짐작한 값(`FieldGuess`)은 화면에 **제안으로만** 보이고, 사용자가 확인한 값
(`FieldMark`)만 과제에 저장돼 예상 성과(안)의 보여 주는 순서와 보고서의 분야 칸에 쓰인다. 판정은
`domain/rules/research_field.py`, 저장은 `OutcomeFieldStorePort`(과제 파일이 아닌 새 파일 —
`Project` 에 칸을 더하면 직전 코드가 저장할 때 버린다, ADR 0108).
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

ResearchField = Literal["management", "technology"]
FIELDS: tuple[ResearchField, ...] = ("management", "technology")
FIELD_LABELS: dict[str, str] = {"management": "경영", "technology": "기술"}
FIELD_DIR = "fields"  # 기능 데이터 폴더(`data/outcomes`) 아래 하위 폴더 — 백업 묶음 줄도 이 이름


class FieldGuess(BaseModel):
    """앱의 짐작 — 화면에 제안으로만 보인다. `why` 는 무엇을 보고 짐작했나(화면 문구)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    field: ResearchField
    why: str = ""


class FieldMark(BaseModel):
    """사용자가 확인한 분야 — 과제마다 한 건, 지우면 파일도 없다."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    project_id: str
    # 확인할 때의 과제 만든 시각 — 지운 뒤 같은 id 로 새로 생긴 과제에 옛 값이 붙지 않게
    project_created_at: str = ""
    field: ResearchField
    confirmed_on: date
