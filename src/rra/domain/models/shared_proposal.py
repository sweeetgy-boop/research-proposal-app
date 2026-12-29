"""제안서 공유의 자료 모양 (ADR 0128).

- `StoredProposal`: 저장소에서 읽은 것 그대로(허용 목록을 지나기 전 — 응답에 싣지 않는다).
- `SharedProposal`: `domain/rules/shared_proposal` 의 허용 목록을 지난, 공유받은 사람이 보는 제안서.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from rra.domain.models.figure_job import FigureJob
from rra.domain.models.marks import VersionMarks
from rra.domain.models.project import DocKind
from rra.domain.models.review import DraftVersion
from rra.domain.models.selection import Confirmation


@dataclass(frozen=True)
class StoredProposal:
    status: str
    draft_version: int
    template: str
    section_keys: tuple[str, ...]
    version: DraftVersion | None = None  # 지금 버전. 볼 수 없는 상태면 읽지 않아도 된다
    marks: VersionMarks | None = None  # 그 버전의 상태 표시(확인함 …)
    figure_job: FigureJob | None = None  # 아직 버전에 채우지 않은 그림
    confirmation: Confirmation | None = None


@dataclass(frozen=True)
class ProposalForm:
    """지금 양식 — 다른 양식으로 만든 제안서는 공유하지 않는다."""

    template: str
    section_keys: tuple[str, ...]
    labels: Mapping[str, Mapping[str, str]] = field(default_factory=dict)  # 선택지 key → 이름


@dataclass(frozen=True)
class SharedImage:
    """본문에 든 그림·사진 한 장 — 서버가 파일을 찾는 데만 쓰고 응답에 싣지 않는다."""

    kind: Literal["figure", "photo"]
    ref: str  # 그림 파일 해시 또는 사진 번호
    aspect: float = 0.0  # 사진 칸의 비율 — 칸 밖으로 잘린 부분은 보내지 않는다
    focus_x: float = 0.5
    focus_y: float = 0.5


@dataclass(frozen=True)
class SharedProposal:
    """공유 보기의 제안서. `blocked` 가 있으면 본문 없이 그 안내만."""

    id: str
    user: str
    title: str = ""
    updated_at: str = ""
    items: tuple[dict[str, Any], ...] = ()
    images: Mapping[str, SharedImage] = field(default_factory=dict)
    blocked: str = ""
    kind: str = str(DocKind.PROPOSAL)
