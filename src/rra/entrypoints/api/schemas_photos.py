"""현황 사진 REST 요청·응답 모양 (ADR 0086, 계약 docs/contracts/site-photos.md 5절).

1단계 뼈대다 — 모양만 확정한다. 웹은 이 모양으로 타입을 만들고(web/src/api/types-photos.ts),
백엔드 2단계가 `photo_routes.register` 의 경로를 채운다. 로직 없음.

- 요청 모델은 모르는 칸을 거부한다. 사진의 픽셀 크기는 받지 않는다 — 서버가 저장소 기록으로 채운다.
- 응답의 글(설명·이름표)은 제안자 입력이다. 화면은 HTML 로 넣지 않는다(다른 글과 같은 규칙).
- 응답에 파일 경로는 없다. 사진은 `url`(같은 출처, 로그인·소유자 확인을 거치는 경로)로만 받는다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models.photo import (
    MAX_CAPTION,
    MAX_LABEL,
    MAX_NOTE,
    MAX_PER_KIND,
    MAX_PHOTOS_TOTAL,
    Photo,
    PhotoGroup,
    PhotoGroupKind,
)

MAX_LIST_IDS = 16  # GET /v1/photos?ids= 한 번에 묻는 사진 수


# ── 요청 ──────────────────────────────────────────────────
class PhotoIn(BaseModel):
    """묶음 안의 사진 한 장 — 올리기 응답의 id + 이름표·자르기 위치."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=32, max_length=32)
    label: str = Field(default="", max_length=MAX_LABEL * 2)  # 정리 뒤 길이는 도메인이 본다
    note: str = Field(default="", max_length=MAX_NOTE * 2)
    focus_x: float = Field(default=0.5, ge=0.0, le=1.0)
    focus_y: float = Field(default=0.5, ge=0.0, le=1.0)


class PhotoGroupIn(BaseModel):
    """묶음 전체 — 추가·바꾸기 모두 묶음을 통째로 보낸다(유형·순서·이름표·자르기·설명·위치).

    id 를 비우면(추가할 때) 서버가 만든다. photos 의 순서가 이름표 순서다."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = Field(default=None, max_length=20)
    kind: PhotoGroupKind = "side"
    caption: str = Field(default="", max_length=MAX_CAPTION * 2)
    section: str | None = Field(default=None, max_length=40)
    after: int | None = Field(default=None, ge=0, le=200)
    photos: list[PhotoIn] = Field(min_length=1, max_length=MAX_PER_KIND["sequence"])

    def group(self, group_id: str | None = None) -> PhotoGroup:
        """도메인 묶음으로 (검증은 도메인 모델이 한다). 크기는 0 — 서버가 저장소 기록으로 채운다."""
        return PhotoGroup(
            id=self.id or group_id or "",
            kind=self.kind,
            caption=self.caption,
            section=self.section,
            after=self.after,
            photos=[Photo(**p.model_dump()) for p in self.photos],
        )


class PhotoGroupAddIn(BaseModel):
    """POST /v1/runs/{id}/photos — 초안 뒤에 묶음 추가.

    insert_ref: 본문에 "(사진 n)" 표시를 넣을지 — 화면이 제안자에게 물은 답(필수).
    ref_sentence_id: 표시를 붙일 문장(없으면 묶음 바로 앞 문장)."""

    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    group: PhotoGroupIn
    insert_ref: bool
    ref_sentence_id: str | None = Field(default=None, max_length=80)


class PhotoGroupPutIn(BaseModel):
    """PUT /v1/runs/{id}/photos/{group_id} — 묶음 바꾸기(사진 교체·추가·삭제, 유형, 순서, 위치,
    설명, 이름표, 자르기). 바뀐 것이 없으면 새 버전을 만들지 않는다."""

    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    group: PhotoGroupIn


class PhotoOrderIn(BaseModel):
    """POST /v1/runs/{id}/photos/order — 같은 자리에 놓인 묶음들의 앞뒤(묶음 id 전체 목록)."""

    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    order: list[str] = Field(min_length=1, max_length=MAX_PHOTOS_TOTAL)


class PhotoRefIn(BaseModel):
    """POST /v1/runs/{id}/photos/{group_id}/ref — 본문의 "(사진 n)" 표시 넣기·빼기."""

    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(ge=1)
    action: Literal["insert", "remove"]
    sentence_id: str | None = Field(default=None, max_length=80)  # insert: 붙일 문장


# ── 응답 ──────────────────────────────────────────────────
class PhotoMetaOut(BaseModel):
    """저장된 사진 한 장의 기록 (파일 경로·원래 파일 이름·촬영 정보 없음)."""

    id: str
    width: int
    height: int
    bytes: int
    format: Literal["jpeg", "png"]  # 저장 형식
    source_format: Literal["jpeg", "png", "heic"]  # 올린 파일의 형식 (HEIC 는 JPG 로 저장)
    url: str  # 사진을 받는 경로 (로그인·소유자 확인)
    expires_at: str | None = None  # 보관함 사진만 — 이때까지 제안서에 넣지 않으면 지운다


class PhotoUploadOut(BaseModel):
    """POST /v1/photos 응답 (201)."""

    photo: PhotoMetaOut


class PhotoListOut(BaseModel):
    """GET /v1/photos?ids= 응답 — 보관함에 남아 있는 것과 없어진 것."""

    photos: list[PhotoMetaOut]
    missing: list[str]


class SectionRefOut(BaseModel):
    key: str
    title: str  # 화면에 보이는 항목 이름 ("2-가-(2) 기술적 중요도")


class PhotoLimitsOut(BaseModel):
    """GET /v1/photos/config 응답 — 화면이 안내·검사에 쓰는 값."""

    enabled: bool
    formats: list[str]  # 화면 표기 ["JPG", "PNG", "HEIC"]
    accept: str  # <input accept> 값
    max_upload_mb: float
    max_side_px: int
    max_total: int = MAX_PHOTOS_TOTAL
    max_side: int = MAX_PER_KIND["side"]
    max_sequence: int = MAX_PER_KIND["sequence"]
    max_caption: int = MAX_CAPTION
    max_label: int = MAX_LABEL
    max_note: int = MAX_NOTE
    staging_hours: int
    sections: list[SectionRefOut]
    default_section: str
    privacy_notice: str


class GridOut(BaseModel):
    """묶음의 격자 (domain/rules/photos.GroupLayout) — 폭은 본문 폭 대비 비율."""

    rows: list[list[int]]
    per_row: int
    columns: list[tuple[Literal["photo", "gap", "arrow"], float]]
    cells: list[list[tuple[Literal["photo", "gap", "arrow", "empty"], int | None]]]
    block_share: float
    photo_share: float
    aspect: float  # 사진 칸의 가로÷세로


class PhotoOut(BaseModel):
    id: str
    label: str
    note: str
    label_text: str  # 머리 기호를 붙인 이름표 줄 ("(가) 이름" · "① 단계 · 덧붙임"), 없으면 빈 글
    focus_x: float
    focus_y: float
    width: int
    height: int
    url: str


class PhotoGroupOut(BaseModel):
    id: str
    number: int  # "사진 n" 의 n
    kind: PhotoGroupKind
    kind_label: str  # "나란히" | "순서"
    caption: str
    caption_line: str  # "사진 1. 설명"
    section: str
    section_title: str
    after: int | None
    referenced: bool  # 제 항목의 본문이 "(사진 n)" 으로 가리키는가
    grid: GridOut
    photos: list[PhotoOut]


class RunPhotosOut(BaseModel):
    """GET /v1/runs/{id}/photos 응답 — 그 버전의 묶음(문서 순서)."""

    run_id: str
    version: int
    editable: bool  # 지금 사진을 고칠 수 있는가 (편집 가능한 상태이고 저장하지 않은 편집이 없다)
    total: int  # 사진 수 (상한 8)
    groups: list[PhotoGroupOut]


class PhotoRefOut(BaseModel):
    number: int
    inserted: bool  # 표시를 붙였는가 (붙일 문장이 없으면 False)
    sentence_id: str | None = None
    removed: int = 0  # 뗀 표시 수


class PhotoChangeOut(BaseModel):
    """사진을 바꾸는 요청(추가·바꾸기·삭제·순서·표시)의 응답.

    created 가 False 면 바뀐 것이 없어 새 버전을 만들지 않았다. 본문·버전 목록은 화면이 다시
    읽는다."""

    run_id: str
    status: str
    version: int
    created: bool
    photos: RunPhotosOut
    ref: PhotoRefOut | None = None
