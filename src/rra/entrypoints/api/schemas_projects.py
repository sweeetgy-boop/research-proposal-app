"""과제 폴더 요청 모양 (ADR 0092). 모르는 칸은 거절한다."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.project import MAX_TITLE


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectIn(_In):
    """새 과제."""

    title: str = Field(min_length=1, max_length=MAX_TITLE)
    started_on: date | None = None
    due_on: date | None = None


class ProjectPatchIn(_In):
    """과제 고치기 — 보낸 칸만 바꾼다. 날짜에 null 을 보내면 지운다."""

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    started_on: date | None = None
    due_on: date | None = None


class DocCreateIn(_In):
    """과제에 새 작업 문서."""

    kind: str = Field(min_length=1, max_length=40)
    title: str = Field(default="", max_length=MAX_TITLE)
    form_id: str | None = Field(default=None, max_length=40)
    content: dict[str, Any] | None = None


class DocSaveIn(_In):
    """작업 문서 저장 — 보낸 칸만 바꾼다. base_version(화면이 보고 있던 버전)은 꼭 보낸다 —
    그 사이 다른 창에서 저장했으면 409 (충돌 검사 없이 덮어쓰는 길은 없다)."""

    base_version: int = Field(ge=1, le=10_000)
    title: str | None = Field(default=None, max_length=MAX_TITLE)
    status: Literal["draft", "done"] | None = None
    content: dict[str, Any] | None = None
