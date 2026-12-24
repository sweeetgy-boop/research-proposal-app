"""산출근거 작성 도움말 (ADR 0119) — `config/budget.yaml` 의 `help` 묶음.

**문구·출처·시행일은 모두 설정에만 있다.** 고시·매뉴얼 파일이 들어오면 설정만 고친다(코드·시험·
화면 코드에는 문구가 없다). 도움말은 화면에 보일 뿐 계산·표·별첨·AI 프롬프트에 쓰지 않는다.

- 시행일(`effective_on`)은 확인한 날짜만 적는다. 빈칸이면 화면에 "시행일 확인 필요"(추측 금지).
  날짜는 `YYYY-MM-DD` — 다른 꼴이면 앱이 뜨지 않는다.
- `article`(조문 번호)은 조문을 실제로 읽고 확인했을 때만 적는다. 비면 화면에 나오지 않는다.
- 시행일은 확인한 날(`checked_on`)보다 뒤일 수 없다 — 아직 시행 전인 기준은 싣지 않는다.
- 도움말의 key 는 인건비를 뺀 세목(`categories`)·연구활동비 구분(`activity_rows`)뿐이다 — 별표 5 에
  없는 비목의 도움말은 읽을 때 실패한다.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_URL = re.compile(r"https?://[^\s<>\"']+")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class HelpSource(_Model):
    """참고 기준 하나 — 이름·고시 번호·시행일·확인한 날·링크."""

    title: str = Field(min_length=1, max_length=120)
    notice_no: str = Field(default="", max_length=120)
    effective_on: str = ""  # YYYY-MM-DD, 모르면 빈칸
    checked_on: str = ""  # YYYY-MM-DD, 위 내용을 확인한 날
    url: str = Field(default="", max_length=500)

    @field_validator("effective_on", "checked_on", mode="before")
    @classmethod
    def _date(cls, value: Any) -> str:
        if value is None or value == "":
            return ""
        if type(value) is date:  # 따옴표 없이 적은 YAML 날짜
            return value.isoformat()
        text = str(value)
        if _DATE.fullmatch(text):
            try:
                return date.fromisoformat(text).isoformat()
            except ValueError:
                pass
        raise ValueError(
            f"config/budget.yaml help: 날짜 {text!r} 는 YYYY-MM-DD 꼴로 적습니다 — "
            "모르면 빈칸으로 둡니다."
        )

    @field_validator("url")
    @classmethod
    def _http(cls, value: str) -> str:
        if value and not _URL.fullmatch(value):
            raise ValueError("config/budget.yaml help: 링크는 http·https 주소만 적습니다.")
        return value

    @model_validator(mode="after")
    def _effective_is_checked(self) -> HelpSource:
        """시행일은 확인한 날에 이미 시행 중이어야 한다 — 아직 시행되지 않은 기준을 지금의 기준처럼
        보이지 않게. 확인한 날 없이 시행일만 적지도 않는다."""
        if self.effective_on and not self.checked_on:
            raise ValueError("config/budget.yaml help: 시행일을 적으면 확인한 날도 적습니다.")
        if self.effective_on > self.checked_on:
            raise ValueError(
                f"config/budget.yaml help: 시행일 {self.effective_on} 이 확인한 날 "
                f"{self.checked_on} 보다 뒤입니다 — 시행된 뒤에 확인해 적습니다."
            )
        return self


class HelpLine(_Model):
    text: str = Field(min_length=1, max_length=300)
    article: str = Field(default="", max_length=60)  # 조문 번호 — 확인한 것만, 비면 안 보인다


class HelpTip(_Model):
    key: str = Field(min_length=1, max_length=40)
    lines: list[HelpLine] = Field(min_length=1, max_length=10)


class BudgetHelp(_Model):
    national_standard: HelpSource
    manuals: list[HelpSource] = Field(default_factory=list, max_length=4)  # 함께 볼 매뉴얼(선택)
    note: str = Field(default="", max_length=400)  # 요령 위에 보일 안내
    tips: list[HelpTip] = Field(default_factory=list, max_length=10)

    @property
    def sources(self) -> list[HelpSource]:
        return [self.national_standard, *self.manuals]
