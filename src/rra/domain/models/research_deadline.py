"""연구과제 기한 (ADR 0096) — 착수일·완료예정일에서 셈한 규정 기한 한 줄과 계산 규칙 표의 한 줄.

과제 폴더의 `Deadline`(`domain/models/project.py`)은 key·이름·날짜·근거뿐이다. 규정 기한에는
"생략 가능" 표시와 덧붙임이 더 필요해 이 모델을 따로 두고, 과제 응답의 기한 목록에 합칠 때만
`to_project_deadline()` 으로 바꾼다(과제 폴더 모델은 고치지 않는다).

- `ResearchDeadline`: 기한 한 줄. `basis` 는 근거 조항(조항 번호만 — 규정 문장을 옮겨 적지 않는다),
  `optional` 은 규정이 생략을 허용한 경우, `note` 는 덧붙임(앱의 해석·주의).
- `DeadlineRule`: 화면 "기한 계산 방법" 표의 한 줄 — 이름·산식·근거 조항·앱의 해석.
- `DeadlineSettings`: `config/deadlines.yaml`.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from rra.domain.models.project import Deadline

DeadlineKind = Literal["kickoff", "progress", "midterm", "final_briefing", "completion_report"]

OPTIONAL_MARK = "생략 가능"
MAX_NOTE = 400
MAX_NOTICE_DAYS = 8  # 알림 시점은 많아야 8개 (하루 일 한 번에 보내는 알림 수를 묶는다)
MAX_DAYS_BEFORE = 90


class ResearchDeadline(BaseModel):
    """규정 기한 한 줄. `key` 는 과제 안에서 하나뿐이다(분기 진도보고는 분기마다 다른 key)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    kind: DeadlineKind
    label: str
    date: date
    basis: str
    optional: bool = False
    note: str = Field(default="", max_length=MAX_NOTE)
    # 기한을 셈한 기준일(중간보고회의 50% 경과 시점 등) — 날짜 글자는 화면이 만든다
    reference_label: str = ""
    reference_date: date | None = None

    @property
    def shown_label(self) -> str:
        """이름 + 생략 가능 표시 — 과제 폴더 기한 줄·알림 제목이 같은 꼴을 쓴다
        ("중간보고회 (생략 가능)")."""
        return f"{self.label} ({OPTIONAL_MARK})" if self.optional else self.label

    def to_project_deadline(self) -> Deadline:
        """과제 응답의 기한 목록에 합칠 모양. 생략할 수 있는 기한은 이름 끝에 표시를 붙인다
        (과제 폴더의 기한 줄에는 "생략 가능" 칸이 따로 없다)."""
        return Deadline(key=self.key, label=self.shown_label, date=self.date, basis=self.basis)


class DeadlineRule(BaseModel):
    """계산 규칙 표의 한 줄 — `app_reading` 은 규정에 없어 앱이 정한 것(없으면 빈칸)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: DeadlineKind
    label: str
    formula: str
    basis: str
    needs: tuple[Literal["started_on", "due_on"], ...]
    app_reading: str = ""


class DeadlineSettings(BaseModel):
    """config/deadlines.yaml — 스위치와 알림 시점(기한 며칠 전에 알릴지, 0 = 당일)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    notice_days_before: tuple[int, ...] = (14, 7, 1, 0)

    @field_validator("notice_days_before")
    @classmethod
    def _check_days(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        if len(value) > MAX_NOTICE_DAYS:
            raise ValueError(f"알림 시점은 {MAX_NOTICE_DAYS}개까지 둘 수 있습니다.")
        if any(isinstance(n, bool) or n < 0 or n > MAX_DAYS_BEFORE for n in value):
            raise ValueError(f"알림 시점은 0~{MAX_DAYS_BEFORE}일 전이어야 합니다.")
        return tuple(sorted(set(value), reverse=True))
