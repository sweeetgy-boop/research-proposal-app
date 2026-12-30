"""정기 보고서의 설정 — `config/periodicals.yaml` (ADR 0147).

갈래·분야·자료원·도해 틀을 더하거나 끄는 것은 설정의 줄이다. 견본의 크기·색·글꼴은 여기 두지 않는다
(쪽 틀이 갖는다).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rra.domain.models.periodical import Key
from rra.domain.models.periodical_diagram import DiagramKind


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LaneSpec(_Config):
    id: Key
    label: str = Field(min_length=1, max_length=30)


class FieldSpec(_Config):
    id: Key
    label: str = Field(min_length=1, max_length=30)
    keywords: tuple[str, ...] = ()  # 검색어와 분야 가르기에 쓴다 (우리말·영문)


class SourceSpec(_Config):
    """자료원 하나. `adapter` 는 조립이 아는 이름, `options` 는 그 어댑터만 읽는다(키는 두지
    않는다)."""

    id: Key
    label: str = Field(min_length=1, max_length=60)
    lanes: tuple[Key, ...] = Field(min_length=1)
    adapter: str = Field(default="", max_length=40)
    enabled: bool = True
    note: str = ""  # 이용 조건·끈 까닭 (사람이 읽는 글)
    options: dict[str, Any] = Field(default_factory=dict)


class FindSettings(_Config):
    max_items_per_lane: int = Field(default=40, ge=1, le=300)
    seconds_per_source: float = Field(default=60, gt=0, le=600)
    same_title_days: int = Field(default=3, ge=0, le=31)  # 제목이 같으면 이 안의 것을 한 소식으로
    summary_batch: int = Field(default=8, ge=1, le=50)


class WeeklySettings(_Config):
    highlights: int = Field(default=3, ge=1, le=10)


class MonthlySettings(_Config):
    enabled: bool = False
    highlights: int = Field(default=5, ge=1, le=10)


class TextSettings(_Config):
    sentence_chars: int = Field(default=120, ge=20, le=400)
    word_chars: int = Field(default=6, ge=1, le=20)  # 큰 숫자 대신 쓰는 낱말
    cover_title_chars: int = Field(default=10, ge=3, le=40)
    cover_subtitle_chars: int = Field(default=30, ge=5, le=100)


class CoverSettings(_Config):
    topics: int = Field(default=3, ge=1, le=10)
    per_round: int = Field(default=2, ge=1, le=4)
    max_images: int = Field(default=6, ge=1, le=50)
    default_image: str = "periodicals/cover3d.jpg"  # 설정 폴더 기준


class DiagramSpec(_Config):
    label: str = Field(min_length=1, max_length=30)
    min_parts: int = Field(default=2, ge=1, le=20)  # 단계·줄·막대의 수
    max_parts: int = Field(default=5, ge=1, le=20)
    label_chars: int = Field(default=12, ge=1, le=100)
    note_chars: int = Field(default=30, ge=1, le=200)


class Wording(_Config):
    """종이와 화면에 찍히는 정해진 말. {period} 는 "이번 주"·"이달"."""

    nothing_found: str = "{period} 확인된 자료 없음"
    not_reached: str = "{period} 자료를 확인하지 못함"  # 물은 자료원이 모두 실패했다
    not_picked: str = "{period} 고른 소식 없음"
    meaning: str = "우리 연구원에 주는 의미"
    proposal_checked: str = "‘{heading}’은 AI 제안을 담당자가 확인한 것입니다."
    cover_note: str = "표지 그림은 내용을 표현한 삽화입니다."


class PeriodicalSettings(_Config):
    enabled: bool = False
    masthead: str = Field(default="철도 연구동향", max_length=40)
    department: str = Field(default="", max_length=60)
    lanes: tuple[LaneSpec, ...] = ()
    fields: tuple[FieldSpec, ...] = ()
    sources: tuple[SourceSpec, ...] = ()
    find: FindSettings = FindSettings()
    weekly: WeeklySettings = WeeklySettings()
    monthly: MonthlySettings = MonthlySettings()
    text: TextSettings = TextSettings()
    cover: CoverSettings = CoverSettings()
    diagrams: dict[DiagramKind, DiagramSpec] = Field(default_factory=dict)
    wording: Wording = Wording()

    @model_validator(mode="after")
    def _consistent(self) -> PeriodicalSettings:
        for name, rows in (("갈래", self.lanes), ("분야", self.fields), ("자료원", self.sources)):
            ids = [r.id for r in rows]
            if len(set(ids)) != len(ids):
                raise ValueError(f"{name}의 id 가 겹칩니다.")
        lanes = {lane.id for lane in self.lanes}
        if unknown := {x for s in self.sources for x in s.lanes} - lanes:
            raise ValueError(f"자료원에 모르는 갈래가 있습니다: {sorted(unknown)}")
        if self.enabled and not (self.lanes and self.fields and self.diagrams):
            raise ValueError("갈래·분야·도해 틀이 하나 이상 있어야 합니다.")
        return self
