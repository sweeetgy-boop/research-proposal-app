"""과제 폴더·작업 문서 (ADR 0092) — 한 과제 아래에 제안서·검토서·계획서·보고서 같은 문서를 묶는다.

- `Project`: 과제 하나. 문서는 `documents`(DocLink)로 달린다. `origin="auto"` 는 기존 제안서를
  과제로 옮길 때 앱이 만든 과제(`rra projects migrate`·목록을 볼 때의 자동 편입), `edited` 는
  사용자가 제목·날짜를 고쳤는지 — 되돌리기(`--revert`)가 "손대지 않은 과제"만 지우는 기준이다.
- `DocLink`: 과제에 달린 문서 하나. `source="run"` 이면 `doc_id` 가 제안서(run) 번호이고 제목·상태·
  수정 시각은 읽을 때 제안서에서 채운다. `source="doc"` 이면 작업 문서(WorkDoc) id.
- `WorkDoc`: 제안서가 아닌 문서(타당성 검토서·연구계획서·보고서 …). `content` 모양은 그 문서를
  만드는 기능이 정한다(기능 쪽 모델로 검증) — 서식이 있는 문서는 `content["values"]` 가
  `domain/rules/forms.normalize` 의 모양이다. 저장할 때마다 버전이 하나 오른다(같은 내용이면
  그대로).
- `ProjectStage`: 제안 → 검토 → 계획 → 수행 → 완료 (`domain/rules/project_stage.stage_of`).
- `Deadline`: 과제의 기한 한 줄(`domain/rules/project_deadlines`).

날짜의 범위·순서(착수일 ≤ 완료예정일)는 만들 때·고칠 때 규칙(`project_docs.check_dates`)이 본다 —
모델은 따지지 않는다(이미 저장된 값이 규칙 밖이어도 과제가 열린다).

문서 종류(`kind`)는 읽을 때는 꼴만 본다(나중 버전이 더한 종류가 들어 있어도 과제가 열리게) —
만들 때만 `DocKind` 목록에 있는지 본다(`domain/rules/project_docs.check_new_doc`). 목록에 없는
종류의 문서·모르는 규칙이 걸린 문서(`meta.needs`)는 **잠긴 문서**로 과제 폴더에 줄만 보인다
(`domain/rules/doc_lock`, ADR 0108) — `DocLink.locked` 는 읽을 때만 채우고 저장하지 않는다.

`WorkDoc` 에 최상위 칸을 더하지 않는다 — 옛 코드는 모르는 최상위 칸을 버리고(`extra="ignore"`)
다시 저장하면 그 칸이 사라진다. 새 정보는 `meta` 안에(옛 코드도 그대로 간직한다).
"""

from __future__ import annotations

import re
from datetime import date
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_TITLE = 200
MAX_DOCS_PER_PROJECT = 200

_KIND = re.compile(r"[a-z][a-z0-9_]{0,39}")
_FORM_ID = re.compile(r"[a-z][a-z0-9_]{1,39}")


class DocKind(StrEnum):
    """과제 폴더에 달 수 있는 문서 종류."""

    PROPOSAL = "proposal"
    FEASIBILITY_REVIEW = "feasibility_review"
    SELF_CHECK = "self_check"
    RESEARCH_PLAN = "research_plan"
    PLAN_SELF_EVAL = "plan_self_eval"
    EXPECTED_OUTCOMES = "expected_outcomes"
    REFINED_PROPOSAL = "refined_proposal"
    TREND_REPORT = "trend_report"
    PRIOR_ART = "prior_art"
    INVENTION_DISCLOSURE = "invention_disclosure"
    PATENT_SPEC = "patent_spec"
    SLIDES = "slides"
    PROMO = "promo"
    REPORT = "report"
    BUDGET_ESTIMATE = "budget_estimate"
    FINAL_REPORT = "final_report"


DOC_KIND_LABEL: dict[str, str] = {
    DocKind.PROPOSAL: "제안서",
    DocKind.FEASIBILITY_REVIEW: "타당성 검토서",
    DocKind.SELF_CHECK: "자가 점검",
    DocKind.RESEARCH_PLAN: "연구계획서",
    DocKind.PLAN_SELF_EVAL: "평가 기준 자가 점검",
    DocKind.EXPECTED_OUTCOMES: "예상 성과(안)",
    DocKind.REFINED_PROPOSAL: "다듬은 제안서",
    DocKind.TREND_REPORT: "연구동향보고서",
    DocKind.PRIOR_ART: "선행기술 조사서",
    DocKind.INVENTION_DISCLOSURE: "직무발명 신고서 초안",
    DocKind.PATENT_SPEC: "특허 명세서·청구항 초안",
    DocKind.SLIDES: "보고회 발표자료",
    DocKind.PROMO: "연구과제 홍보문",
    DocKind.REPORT: "보고서",
    DocKind.BUDGET_ESTIMATE: "연구개발비 산출내역(안)",
    DocKind.FINAL_REPORT: "연구보고서(최종보고서)",
}
UNKNOWN_KIND_LABEL = "문서"


def is_known_kind(kind: object) -> bool:
    return isinstance(kind, str) and kind in DOC_KIND_LABEL


def kind_label(kind: str) -> str:
    """문서 종류의 화면 이름 — 모르는 종류는 "문서"."""
    return DOC_KIND_LABEL.get(kind, UNKNOWN_KIND_LABEL)


class ProjectStage(StrEnum):
    PROPOSAL = "proposal"
    REVIEW = "review"
    PLAN = "plan"
    RUNNING = "running"
    DONE = "done"


STAGE_ORDER: tuple[ProjectStage, ...] = (
    ProjectStage.PROPOSAL,
    ProjectStage.REVIEW,
    ProjectStage.PLAN,
    ProjectStage.RUNNING,
    ProjectStage.DONE,
)
STAGE_LABEL: dict[str, str] = {
    ProjectStage.PROPOSAL: "제안",
    ProjectStage.REVIEW: "검토",
    ProjectStage.PLAN: "계획",
    ProjectStage.RUNNING: "수행",
    ProjectStage.DONE: "완료",
}

DocSource = Literal["run", "doc"]
DocStatus = Literal["draft", "done"]
DOC_STATUS_LABEL: dict[str, str] = {"draft": "작성 중", "done": "완료"}
ProjectOrigin = Literal["user", "auto"]


def _one_line(value: str, limit: int = MAX_TITLE) -> str:
    """제목 한 줄 — 제어 문자·줄바꿈을 공백으로, 공백은 하나로, 길이 제한."""
    text = "".join(ch if ch >= " " else " " for ch in (value or ""))
    return " ".join(text.split())[:limit]


def _kind(value: str) -> str:
    if not isinstance(value, str) or not _KIND.fullmatch(value):
        raise ValueError("문서 종류 형식이 올바르지 않습니다.")
    return value


class DocLink(BaseModel):
    """과제에 달린 문서 한 건."""

    model_config = ConfigDict(extra="ignore")

    doc_id: str
    kind: str
    title: str = ""
    status: str = ""
    source: DocSource = "doc"
    updated_at: str = ""
    # 잠긴 문서(ADR 0108) — 읽을 때 `resolve_links` 가 채운다. 과제 파일에는 저장하지 않는다
    # (파일의 꼴을 바꾸지 않는다 — 옛 코드가 읽는 파일 그대로).
    locked: bool = Field(default=False, exclude=True)
    lock_reason: str = Field(default="", exclude=True)  # 잠긴 까닭(열거값) — 화면 문구를 고른다

    @field_validator("kind")
    @classmethod
    def _check_kind(cls, value: str) -> str:
        return _kind(value)

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _one_line(value)


class Project(BaseModel):
    """과제 하나 — `runs/<user>/_projects/<id>.json`."""

    model_config = ConfigDict(extra="ignore")

    id: str
    user: str
    title: str = ""
    started_on: date | None = None
    due_on: date | None = None
    created_at: str = ""
    updated_at: str = ""
    documents: list[DocLink] = Field(default_factory=list)
    archived: bool = False
    origin: ProjectOrigin = "user"
    edited: bool = False  # 사용자가 제목·날짜를 고쳤다 (자동으로 만든 과제의 되돌리기 기준)
    title_edited: bool = False  # 사용자가 제목을 고쳤다 (그 전에는 제목이 제안서 제목을 따라간다)

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _one_line(value)

    def link(self, doc_id: str) -> DocLink | None:
        return next((d for d in self.documents if d.doc_id == doc_id), None)

    def kinds(self) -> set[str]:
        return {d.kind for d in self.documents}


class WorkDoc(BaseModel):
    """작업 문서 — `runs/<user>/_docs/<id>/doc.json` (+ `versions/vN.json`, `files/<이름>`)."""

    model_config = ConfigDict(extra="ignore")

    id: str
    user: str
    project_id: str | None = None
    kind: str
    form_id: str | None = None
    title: str = ""
    status: DocStatus = "draft"
    content: dict[str, Any] = Field(default_factory=dict)
    version: int = 1
    created_at: str = ""
    updated_at: str = ""
    meta: dict[str, Any] = Field(default_factory=dict)

    @field_validator("kind")
    @classmethod
    def _check_kind(cls, value: str) -> str:
        return _kind(value)

    @field_validator("form_id")
    @classmethod
    def _check_form(cls, value: str | None) -> str | None:
        if value in (None, ""):
            return None
        if not _FORM_ID.fullmatch(value):
            raise ValueError("서식 id 형식이 올바르지 않습니다.")
        return value

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _one_line(value)

    @field_validator("version")
    @classmethod
    def _check_version(cls, value: int) -> int:
        if value < 1 or value > 10_000:
            raise ValueError("문서 버전 번호가 올바르지 않습니다.")
        return value


class Deadline(BaseModel):
    """과제 기한 한 줄. `basis` 는 근거(조항 번호 등) — 모르면 빈칸."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    label: str
    date: date
    basis: str = ""

    @field_validator("key")
    @classmethod
    def _check_key(cls, value: str) -> str:
        if not _KIND.fullmatch(value or ""):
            raise ValueError("기한 key 는 소문자로 시작하는 소문자·숫자·밑줄입니다.")
        return value

    @field_validator("label", "basis")
    @classmethod
    def _check_text(cls, value: str) -> str:
        return _one_line(value, 120)


class ProjectSettings(BaseModel):
    """config/projects.yaml — 과제 폴더 스위치와 상한."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    max_projects: int = Field(default=500, ge=1, le=10_000)  # 한 사람의 과제 수
    max_docs_per_project: int = Field(default=MAX_DOCS_PER_PROJECT, ge=1, le=1000)
    max_doc_bytes: int = Field(default=1_048_576, ge=1024, le=16 * 1_048_576)  # 문서 내용(JSON)
    # 종류마다 따로 두는 상한 — 연구보고서는 책 한 권이라 1 MB 에 들지 않는다 (ADR 0137)
    max_doc_bytes_by_kind: dict[str, Annotated[int, Field(ge=1024, le=16 * 1_048_576)]] = Field(
        default_factory=dict
    )
    max_file_bytes: int = Field(default=20 * 1_048_576, ge=1024, le=200 * 1_048_576)  # 첨부 한 개
    max_files_per_doc: int = Field(default=20, ge=1, le=200)

    def doc_bytes(self, kind: str) -> int:
        return self.max_doc_bytes_by_kind.get(kind, self.max_doc_bytes)
