"""현황 사진 — 제안자가 직접 찍어 올린 사진 묶음 (ADR 0086, 계약 docs/contracts/site-photos.md).

사진은 "묶음" 단위로 제안서에 들어간다. 묶음 하나가 "사진 n" 하나다(번호는 저장하지 않는다 —
문서에 나오는 순서로 `domain/rules/photos.numbering` 이 매긴다). AI 그림("그림 n", models/figure)
과는 모델·번호·저장 위치가 모두 따로다.

- 유형: 나란히(side, 1~4장, 이름표 (가)(나)…) · 순서(sequence, 1~6장, 이름표 ①②… + 단계 이름).
  유형을 바꿔도 사진·이름표 글(label)·덧붙임(note)은 그대로 남는다 — 머리 기호만 유형에 따라 붙는다.
- 사진 파일은 여기 없다. `Photo.id` 는 서버가 새로 만든 파일 이름(32자리 16진수)이고, 파일은 사진
  저장소(data/ 아래)가 소유자·제안서별로 갖는다. 이 모델은 글자와 숫자뿐이라 외부 모델에 사진이
  나갈 길이 없다 — 프롬프트에는 설명 글(caption)·이름표만 `rules/photos.prompt_block` 으로 간다.
- 자르기: 원본(저장본)은 자르지 않는다. 묶음 안의 사진은 같은 비율 칸에 맞춰 보이고, 칸보다 넘치는
  쪽을 어디서 자를지는 `focus_x`·`focus_y`(0~1, CSS `object-position` 과 같은 뜻 — 0.5 가 가운데)로
  정한다. 화면 미리보기와 HWPX 가 같은 값을 쓴다 (`rules/photos.crop_box`).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

PhotoGroupKind = Literal["side", "sequence"]
KIND_LABEL: dict[str, str] = {"side": "나란히", "sequence": "순서"}  # 화면 이름
MAX_PER_KIND: dict[str, int] = {"side": 4, "sequence": 6}  # 묶음 하나의 사진 수 상한
MAX_PHOTOS_TOTAL = 8  # 제안서 전체 사진 수 상한
MAX_ROW = 3  # 한 줄에 놓는 사진 수 상한 (순서형은 넘으면 다음 줄)
MAX_CAPTION = 120  # 묶음 설명 ("사진 n. …" 뒤의 글)
MAX_LABEL = 20  # 이름표 글 (나란히: 이름, 순서: 단계 이름)
MAX_NOTE = 15  # 순서형의 짧은 덧붙임 (시간·인원)
MAX_SIDE_PX = 20_000  # 저장본 한 변 픽셀 수의 안전 상한 (실제 저장은 설정의 긴 변 2,000px)

_PHOTO_ID = re.compile(r"^[0-9a-f]{32}$")
_GROUP_ID = re.compile(r"^pg[0-9a-z]{4,16}$")
_SECTION = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f​-‏ - -]")


def is_photo_id(value: object) -> bool:
    """사진 파일 이름 꼴인가 — 서버가 만든 32자리 16진수만 (경로 조각이 될 수 없다)."""
    return isinstance(value, str) and _PHOTO_ID.match(value) is not None


def is_group_id(value: object) -> bool:
    return isinstance(value, str) and _GROUP_ID.match(value) is not None


def _one_line(value: str, limit: int, what: str) -> str:
    """한 줄 글 정리 — 줄바꿈·제어 문자·영폭 문자·사용자 영역 문자(HWPX 표식에 쓴다)는 공백으로."""
    text = re.sub(r"\s+", " ", _CONTROL.sub(" ", value or "")).strip()
    if len(text) > limit:
        raise ValueError(f"{what}은(는) {limit}자까지입니다.")
    return text


class Photo(BaseModel):
    """사진 한 장. 파일은 저장소에 있고 여기는 식별자·이름표·자르기 위치뿐이다."""

    id: str = Field(description="서버가 만든 사진 식별자 (올리기 응답의 photo_id)")
    label: str = Field(default="", description="이름표 글 — 나란히: 이름, 순서: 단계 이름")
    note: str = Field(default="", description="순서형의 짧은 덧붙임 (시간·인원 등)")
    focus_x: float = Field(default=0.5, ge=0.0, le=1.0, description="자르기 가로 위치 (0 왼쪽~1)")
    focus_y: float = Field(default=0.5, ge=0.0, le=1.0, description="자르기 세로 위치 (0 위~1)")
    # 저장본(회전 반영·크기 줄임 뒤) 픽셀. 클라이언트 값은 믿지 않는다 — 서버가 저장소 기록으로
    # 덮는다
    width: int = Field(default=0, ge=0, le=MAX_SIDE_PX)
    height: int = Field(default=0, ge=0, le=MAX_SIDE_PX)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not is_photo_id(v):
            raise ValueError("사진 식별자 형식이 올바르지 않습니다.")
        return v

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        return _one_line(v, MAX_LABEL, "이름표")

    @field_validator("note")
    @classmethod
    def _note(cls, v: str) -> str:
        return _one_line(v, MAX_NOTE, "덧붙임")

    @property
    def aspect(self) -> float | None:
        """가로 ÷ 세로. 크기를 아직 모르면 None."""
        return self.width / self.height if self.width > 0 and self.height > 0 else None


class PhotoGroup(BaseModel):
    """사진 묶음 = 제안서의 "사진 n" 하나. 설명은 묶음에 하나."""

    id: str = Field(description="묶음 식별자 (제안서 안에서 유일, pg + 영소문자·숫자)")
    kind: PhotoGroupKind = "side"
    caption: str = Field(default="", description='묶음 설명 — "사진 n. " 뒤에 붙는 글')
    # 넣을 항목(rules.yaml 의 섹션 키). None 이면 앱이 정한다 (기본 항목 — rules/photos.resolve)
    section: str | None = None
    # 항목 안 위치: 이 수만큼의 문단(= 문장) 뒤. 0 = 항목 맨 앞, None = 항목 끝(문단이 늘어도 끝)
    after: int | None = Field(default=None, ge=0, le=200)
    photos: list[Photo] = Field(min_length=1, max_length=MAX_PER_KIND["sequence"])

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not is_group_id(v):
            raise ValueError("묶음 식별자 형식이 올바르지 않습니다.")
        return v

    @field_validator("caption")
    @classmethod
    def _caption(cls, v: str) -> str:
        return _one_line(v, MAX_CAPTION, "사진 설명")

    @field_validator("section")
    @classmethod
    def _section(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not _SECTION.match(v):
            raise ValueError("항목 이름 형식이 올바르지 않습니다.")
        return v

    @model_validator(mode="after")
    def _limits(self) -> PhotoGroup:
        limit = MAX_PER_KIND[self.kind]
        if len(self.photos) > limit:
            raise ValueError(
                f"'{KIND_LABEL[self.kind]}' 묶음은 사진 {limit}장까지입니다 "
                f"(지금 {len(self.photos)}장)."
            )
        ids = [p.id for p in self.photos]
        if len(set(ids)) != len(ids):
            raise ValueError("한 묶음에 같은 사진이 두 번 들어 있습니다.")
        return self


def check_groups(groups: list[PhotoGroup]) -> list[PhotoGroup]:
    """제안서 하나의 묶음 목록 검사 — 전체 사진 수 상한, 묶음·사진 식별자 중복.
    `ProposalRequest.photos`·`DraftVersion.photos` 가 같은 검사를 쓴다."""
    total = sum(len(g.photos) for g in groups)
    if total > MAX_PHOTOS_TOTAL:
        raise ValueError(f"사진은 제안서 전체에서 {MAX_PHOTOS_TOTAL}장까지입니다 (지금 {total}장).")
    group_ids = [g.id for g in groups]
    if len(set(group_ids)) != len(group_ids):
        raise ValueError("묶음 식별자가 겹칩니다.")
    photo_ids = [p.id for g in groups for p in g.photos]
    if len(set(photo_ids)) != len(photo_ids):
        raise ValueError("같은 사진이 두 묶음에 들어 있습니다.")
    return groups


class PhotoPlacement(BaseModel):
    """HWPX 에 넣은 결과 — run 기록용 (설명 글·식별자 없음, 숫자와 열거값만)."""

    number: int = Field(ge=1)  # "사진 n"
    kind: PhotoGroupKind = "side"
    photos: int = Field(ge=1)  # 묶음의 사진 수
    placement: Literal["inline", "appendix"] = "inline"
    width_mm: float = Field(default=0, ge=0)  # 묶음(표) 폭
    height_mm: float = Field(default=0, ge=0)  # 묶음 높이 (설명 줄 제외)
    scale: float = Field(default=1.0, gt=0, le=1.0)  # 쪽에 맞춰 줄인 배율 (1 = 줄이지 않음)
    moved: bool = False  # 그 쪽에 들어가지 않아 다음 쪽으로 넘긴다
