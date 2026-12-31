"""연구 칸의 후보와 시사점 후보 (ADR 0152) — 호의 옆에 따로 두는 작업 자리.

호(`Issue`)에는 담당자가 고른 것만 들어간다. 직원 화면과 인쇄물은 이 자료를 보지 않는다.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import Field

from rra.domain.models.periodical import FailReason, Key, NewsItem, SourceDate, Study, _Model
from rra.domain.models.periodical_content import Implication

CandidateId = Annotated[str, Field(pattern=r"^c[1-9]\d{0,5}$")]
Words = Annotated[str, Field(min_length=1, max_length=60)]


class StudyQuery(_Model):
    """자리 하나의 주제어와 검색어 — 담당자가 고칠 수 있다."""

    topic: str = Field(default="", max_length=30)
    ko: list[Words] = Field(default_factory=list, max_length=4)
    en: list[Words] = Field(default_factory=list, max_length=4)


class FoundStudy(_Model):
    """자료원이 돌려준 연구 한 건. `text` 는 초록·과제 요약·특허 요약."""

    source: Key
    title: str = Field(min_length=1, max_length=1000)
    outlet: str = Field(default="", max_length=300)
    published: SourceDate = Field(default_factory=SourceDate)
    url: str = Field(default="", max_length=2000)
    text: str = Field(default="", max_length=8000, repr=False)
    study: Study


class StudyFind(_Model):
    """한 자료원에서 찾은 결과 — 0건과 연결 실패를 나눈다."""

    rows: list[FoundStudy] = Field(default_factory=list)
    failed: FailReason | None = None


class Candidate(_Model):
    """담당자에게 보이는 후보 하나. 관련성 판정은 `item.study.fit` 에 있다."""

    id: CandidateId
    item: NewsItem  # 번호는 고를 때 새로 받는다
    text: str = Field(default="", max_length=8000, repr=False)  # 고른 뒤 글을 쓸 때 읽는 초록


class SeatFailure(_Model):
    source: Key
    label: str = Field(default="", max_length=60)
    reason: FailReason


class Seat(_Model):
    """연구 칸 하나의 후보 — 자리 이름은 `lead.research`·`fields.<분야>.research`."""

    slot: str = Field(pattern=r"^(?:lead|fields\.[a-z0-9_]{1,40})\.research$")
    about: list[str] = Field(default_factory=list, max_length=10)  # 그때의 대표 소식
    query: StudyQuery = Field(default_factory=StudyQuery)
    candidates: list[Candidate] = Field(default_factory=list, max_length=20)
    found: int = 0  # 자료원이 돌려준 건수
    left_out: int = 0  # 기간이 지났거나 요약이 없거나 이미 실어 판정하지 않은 것
    failed: list[SeatFailure] = Field(default_factory=list, max_length=8)
    at: str = ""
    picks: list[CandidateId] = Field(default_factory=list, max_length=4)
    chosen: bool = False  # 담당자가 골랐다 — 빈 `picks` 는 "이 칸을 뺀다" 이다
    written: list[CandidateId] = Field(default_factory=list, max_length=4)  # 글까지 쓴 것


class ImpliedChoice(_Model):
    """시사점 후보 하나."""

    row: Implication
    reason: str = Field(default="", max_length=200)


class Implied(_Model):
    """시사점 후보 — 첫 문장(`lead`·`point`)과 고를 것들."""

    lead: str = Field(default="", max_length=300)
    point: str = Field(default="", max_length=300)
    rows: list[ImpliedChoice] = Field(default_factory=list, max_length=8)
    at: str = ""


class StudyWork(_Model):
    """호 하나의 작업 자리."""

    format: int = Field(default=1, ge=1)
    next_candidate: int = Field(default=1, ge=1)
    seats: list[Seat] = Field(default_factory=list, max_length=20)
    implied: Implied | None = None

    def seat(self, slot: str) -> Seat | None:
        return next((s for s in self.seats if s.slot == slot), None)


class Span(_Model):
    """찾을 기간 — 나라 안팎마다 앞의 끝이 다르다."""

    world: date
    home: date
    until: date
    projects: bool = True  # 국가 과제도 찾는가
