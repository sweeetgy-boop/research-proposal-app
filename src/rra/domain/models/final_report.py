"""연구보고서(최종보고서) 문서의 모양 — `WorkDoc.content` (ADR 0137).

별지 제6호 연구완료(중간) 보고서(`report`)와 다른 문서다. 수행기준 별지 제8호의 구성을 따른다.

- **번호는 저장하지 않는다.** 장·절·표·그림·부록의 번호는 `rules/report_layout.number` 가
  읽을 때마다 센다. 글 안에서 표·그림을 가리킬 때는 `{{표:<블록 id>}}`·`{{그림:<블록 id>}}` 를 둔다.
- `Ref` 는 올린 파일의 조각을 가리킨다. 표식이 없는 문단은 "출처 없음"이고, 앱이 지어 붙이지 않는다.
- 모르는 값은 빈칸·빈 목록이다. 부가 상태(올린 파일 목록·목차 제안·확인할 숫자·못 옮긴 것)는 여기에
  두지 않는다(`WorkDoc.meta["final_report"]`, `domain/models/final_report_work`).
- 글은 모두 올린 파일·AI·사람에게서 온 비신뢰 텍스트다.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ReportKind = Literal["final", "interim"]
ReportField = Literal["management", "technology"]
Origin = Literal["ai", "source", "user"]
ChapterStatus = Literal["planned", "writing", "written", "failed"]
Align = Literal["left", "center", "right", "justify"]

_ID = re.compile(r"[a-z][a-z0-9_-]{0,39}")
_IMAGE = re.compile(r"[0-9a-f]{64}")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _checked_id(value: str) -> str:
    if not _ID.fullmatch(value):
        raise ValueError("번호의 모양이 올바르지 않습니다.")
    return value


class Ref(_Model):
    """올린 파일의 조각 하나. 쪽을 모르면 제목(heading)으로 자리를 말한다."""

    source: str
    block: str
    page: int | None = Field(default=None, ge=1)
    heading: str | None = None


class CheckNote(_Model):
    """사람이 원문과 견주어 볼 문장."""

    text: str
    reason: str  # 화면 문구


class Paragraph(_Model):
    kind: Literal["paragraph"] = "paragraph"
    id: str
    text: str = ""  # 빈칸이고 needs 가 있으면 "확인 필요" 자리 — 숫자를 고르면 채운다
    bold: list[str] = Field(default_factory=list)
    refs: list[Ref] = Field(default_factory=list)
    quote: bool = False  # 원문을 그대로 옮긴 구절이 있다 — 그 구절은 글 안에서 “ ” 로 묶여 있다
    origin: Origin = "ai"
    needs: list[str] = Field(default_factory=list)  # "number:<확인할 숫자 id>"
    checks: list[CheckNote] = Field(default_factory=list)  # 고치거나 확인하면 없어진다

    _id = field_validator("id")(_checked_id)


class ReportCell(_Model):
    text: str = ""  # 칸 안의 줄은 "\n"
    rowspan: int = Field(default=1, ge=1, le=1000)
    colspan: int = Field(default=1, ge=1, le=200)
    header: bool = False
    align: Align = "center"


class TableBlock(_Model):
    kind: Literal["table"] = "table"
    id: str
    title: str = ""
    # 줄마다 칸 — 합쳐진 칸은 왼쪽 위 자리에 한 번만 (HTML 표와 같다)
    rows: list[list[ReportCell]] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    refs: list[Ref] = Field(default_factory=list)
    origin: Origin = "source"  # 사람이 고치거나 만들었으면 "user"(원본으로 되돌리지 않는다)

    _id = field_validator("id")(_checked_id)


class FigureBlock(_Model):
    kind: Literal["figure"] = "figure"
    id: str
    title: str = ""
    image: str = ""  # 그림 파일의 sha256. 바이트는 문서의 그림 보관함에 있다
    width_mm: float = Field(default=0, ge=0, le=1000)
    height_mm: float = Field(default=0, ge=0, le=1000)
    notes: list[str] = Field(default_factory=list)
    refs: list[Ref] = Field(default_factory=list)
    origin: Origin = "source"

    _id = field_validator("id")(_checked_id)

    @field_validator("image")
    @classmethod
    def _sha(cls, value: str) -> str:
        if value and not _IMAGE.fullmatch(value):
            raise ValueError("그림 번호의 모양이 올바르지 않습니다.")
        return value


Block = Annotated[Paragraph | TableBlock | FigureBlock, Field(discriminator="kind")]


class Section(_Model):
    """장 아래의 항목. level 1 = "1.1" · 2 = "1.1.1" · 3 = "가." · 4 = "1)" · 5 = "①".
    중첩하지 않고 읽는 차례로 늘어놓는다."""

    id: str
    title: str = ""  # 번호를 뺀 글
    level: int = Field(default=1, ge=1, le=5)
    blocks: list[Block] = Field(default_factory=list)

    _id = field_validator("id")(_checked_id)


class Chapter(_Model):
    id: str
    title: str = ""  # 번호를 뺀 글 ("서론")
    sections: list[Section] = Field(default_factory=list)
    status: ChapterStatus = "planned"

    _id = field_validator("id")(_checked_id)


class Appendix(_Model):
    id: str
    title: str = ""
    blocks: list[Block] = Field(default_factory=list)

    _id = field_validator("id")(_checked_id)


class Researcher(_Model):
    role: str = ""  # 연구과제책임자·실무책임자·참여연구원 …
    rank: str = ""
    affiliation: str = ""
    name: str = ""


class Advisor(_Model):
    organization: str = ""
    name: str = ""


class Participation(_Model):
    name: str = ""
    part: str = ""
    note: str = ""


class Front(_Model):
    """앞·뒤 붙이의 값. 모르면 빈칸이다 — 자료에서 찾은 값도 사용자가 확인해야 들어온다."""

    title: str = ""
    title_en: str = ""
    period: str = ""
    year: str = ""  # 생산년도 ("2026. 12.")
    department: str = ""
    publisher: str = ""
    publish_date: str = ""
    printer: str = ""
    registration_no: str = ""
    classification_no: str = ""
    submit_date: str = ""
    organization: str = ""
    researchers: list[Researcher] = Field(default_factory=list)
    advisors: list[Advisor] = Field(default_factory=list)
    participation: list[Participation] = Field(default_factory=list)
    # 서지자료 칸 key(설정 `layout.bibliographic`) → 사용자가 적은 글
    bibliographic: dict[str, str] = Field(default_factory=dict)


class ReportSummary(_Model):
    title: list[Paragraph] = Field(default_factory=list)
    period: list[Paragraph] = Field(default_factory=list)
    purpose: list[Paragraph] = Field(default_factory=list)
    content: list[Paragraph] = Field(default_factory=list)
    result: list[Paragraph] = Field(default_factory=list)


class Reference(_Model):
    """참고문헌 한 줄 — 번호 없이. 차례는 `report_layout.ordered_references`."""

    id: str
    text: str = ""
    source_id: str | None = None  # 올린 파일이면 그 id
    lang: Literal["ko", "en"] = "ko"

    _id = field_validator("id")(_checked_id)


class FinalReport(_Model):
    report_kind: ReportKind = "final"
    field: ReportField = "technology"
    front: Front = Field(default_factory=Front)
    front_refs: dict[str, list[Ref]] = Field(default_factory=dict)  # front 의 key → 찾은 자리
    summary: ReportSummary = Field(default_factory=ReportSummary)
    chapters: list[Chapter] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)
    practical: list[Paragraph] = Field(default_factory=list)  # 실용화 추진제안서
    appendices: list[Appendix] = Field(default_factory=list)
