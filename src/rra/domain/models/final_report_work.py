"""연구보고서를 만드는 데 쓰는 것 — `WorkDoc.meta["final_report"]` 와 작업 기록 (ADR 0137).

`content`(내용)와 달리 공유로 나가지 않는다. 자료의 글 조각은 문서에 넣지 않고 번호로만 가리킨다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.final_report import Ref

UnitRole = Literal["body", "reference", "appendix", "skip"]
ChapterRole = Literal["intro", "body", "conclusion"]
JobStatus = Literal["queued", "running", "stopping", "done", "stopped", "interrupted", "failed"]
JobKind = Literal["write", "numbers"]
ACTIVE_JOB: tuple[str, ...] = ("queued", "running", "stopping")


class _Model(BaseModel):
    # 뒤 버전이 더한 칸이 있어도 읽는다 — 버리지 않도록 저장은 그 칸을 바꿀 때만 한다
    model_config = ConfigDict(extra="ignore")


class SourceEntry(_Model):
    """올린 파일 하나."""

    id: str
    name: str  # 사용자가 올린 파일 이름 (화면·출처에만)
    title: str = ""  # 표지의 제목
    format: str = ""
    pages: int | None = None
    sha: str = ""
    size: int = 0
    blocks: int = 0
    tables: int = 0
    figures: int = 0
    issues: list[str] = Field(default_factory=list)  # 화면 문구


class SourceUnit(_Model):
    """목차를 짤 때 옮기는 단위 — 제목 하나와 그 바로 아래의 글. id 는 "<파일>:<첫 조각>"."""

    id: str
    source: str
    title: str  # 번호를 뺀 제목
    level: int = 1
    path: list[str] = Field(default_factory=list)  # 위 제목들 (번호를 뺀 글)
    blocks: list[str] = Field(default_factory=list)
    chars: int = 0
    role: UnitRole = "body"
    page: int | None = None


class PlanSection(_Model):
    id: str
    title: str
    level: int = Field(default=1, ge=1, le=5)
    units: list[str] = Field(default_factory=list)
    objects: list[str] = Field(default_factory=list)  # 여기에 둘 표·그림 "<파일>:<조각>"


class PlanChapter(_Model):
    id: str
    title: str
    role: ChapterRole = "body"
    sections: list[PlanSection] = Field(default_factory=list)


class PlanAppendix(_Model):
    id: str
    title: str
    units: list[str] = Field(default_factory=list)


class ReportPlan(_Model):
    """새 보고서의 목차 — 자리마다 어느 자료를 쓰는가."""

    chapters: list[PlanChapter] = Field(default_factory=list)
    appendices: list[PlanAppendix] = Field(default_factory=list)
    practical: list[str] = Field(default_factory=list)  # 실용화 추진제안서에 쓸 자료 단위
    by: Literal["ai", "rule", "user"] = "rule"
    note: str = ""  # AI 가 답하지 못한 까닭 (화면 문구)


class NumberSide(_Model):
    """다른 숫자의 한쪽."""

    value: str  # 적힌 그대로 ("1,234건")
    refs: list[Ref] = Field(default_factory=list)


class NumberConflict(_Model):
    """같은 항목인데 자료마다 숫자가 다르다. 앱은 고르지 않는다."""

    id: str
    item: str  # "셋째 해 막힘 건수"
    unit: str = ""
    sides: list[NumberSide] = Field(default_factory=list)
    sure: bool = True  # False 면 같은 항목인지 확실하지 않다 — 알리기만 하고 문장을 막지 않는다
    hidden: bool = False  # 목록에 보이지 못한 것 — 그 숫자를 쓴 문장에 표시만 한다
    chosen: str | None = None  # sides 가운데 사용자가 고른 value
    cleared: bool = False  # 골랐다가 "고르지 않음"으로 — 본문에 넣은 숫자를 도로 비워야 한다


class Missing(_Model):
    """새 보고서에 들어가지 못한 것."""

    kind: Literal["table", "figure", "sentence", "text", "chapter"]
    reason: str  # 화면 문구
    name: str = ""
    where: str = ""  # 장·절 id
    source: str | None = None
    block: str | None = None


class FoundValue(_Model):
    """자료에서 찾은 앞붙이 값 — 사용자가 확인해야 내용에 들어간다."""

    id: str
    key: str  # Front 의 칸. 사람이면 researchers | advisors
    label: str
    value: str
    role: str = ""
    ref: Ref


class Displaced(_Model):
    """목차를 바꾸거나 장을 골라 다시 써서 본문에서 빠진, 사람이 쓴 글."""

    id: str
    title: str  # 있던 장·절의 제목
    text: str


SavedBy = Literal[
    "edit", "make", "source", "drop_source", "propose", "outline", "number", "front", "write",
    "numbers", "displaced", "restore",
]  # fmt: skip


class Saved(_Model):
    """이 버전이 왜 생겼는가. 버전 번호가 다르면 그 뒤에 사람이 저장한 것이다."""

    version: int
    by: SavedBy
    job: str = ""  # 뒤에서 쓴 것이면 그 작업의 번호


class GoneSource(_Model):
    """뺀 자료 — 같은 파일을 다시 올리면 옛 번호를 이어 남은 출처가 살아난다."""

    id: str
    sha: str
    reader: int  # 읽는 규칙의 판. 다르면 조각 번호가 달라 잇지 않는다


class ReportWork(_Model):
    sources: list[SourceEntry] = Field(default_factory=list)
    outline_draft: ReportPlan | None = None
    outline: ReportPlan | None = None  # 사용자가 확정한 목차
    number_conflicts: list[NumberConflict] = Field(default_factory=list)
    missing: list[Missing] = Field(default_factory=list)
    found: list[FoundValue] = Field(default_factory=list)
    gone: list[GoneSource] = Field(default_factory=list)
    next_source: int = 1  # 뺀 파일의 번호를 다시 쓰지 않는다
    # 목차 번호의 갈래(c·s·a) → 마지막으로 쓴 수. 없어진 장·절의 번호를 다시 쓰지 않는다
    last_parts: dict[str, int] = Field(default_factory=dict)
    displaced: list[Displaced] = Field(default_factory=list)
    # 자리 → 앱이 마지막으로 쓴 내용의 지문(`rules/report_marks`). 지금과 다르면 사람이 고친 것이다
    wrote: dict[str, str] = Field(default_factory=dict)
    saved: Saved | None = None
    # 문단 id → 문장의 지문(`rules/number_marks`). 글은 적지 않는다
    dismissed: dict[str, list[str]] = Field(default_factory=dict)  # 사람이 지운 숫자 표시
    others: dict[str, list[str]] = Field(default_factory=dict)  # 다른 대상의 수라고 가린 문장
    # 옮겨 온 문장이 말하는 숫자 항목 — 출처나 항목의 말이 없어도 있던 자리에서 알던 것이다.
    # 번호가 빈 줄은 지운 문장이다(나중에 다시 붙일 수 있다)
    moved: dict[str, list[str]] = Field(default_factory=dict)


class ReportJob(_Model):
    """뒤에서 도는 쓰기 — 문서 폴더의 따로 둔 파일. 버전을 올리지 않는다."""

    id: str
    kind: JobKind = "write"
    status: JobStatus = "queued"
    chapters: list[str] = Field(default_factory=list)  # 쓸 장 (차례대로)
    done: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)  # 쓰는 사이 사용자가 고쳐 덮지 않은 장
    failed: list[str] = Field(default_factory=list)
    current: str = ""
    step: int = 0  # 지금 장에서 끝낸 묶음
    steps: int = 0
    calls: int = 0
    message: str = ""  # 화면 문구
    started_at: str = ""
    updated_at: str = ""


META_KEY = "final_report"
