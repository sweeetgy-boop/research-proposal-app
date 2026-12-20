"""성과 홍보문 초안 (ADR 0106) — 설정·근거 요약문·세 갈래 초안의 모양.

완료 과제의 **공시 요약문**(공시완료 폴더에서 적재한 공시용 요약문 — `raw.origin == "own_docs"`,
`visibility == "public"`) 하나를 골라 보도자료·사내 소식·영상 대본 초안을 만든다. 글은 모두 그
요약문에 있는 내용만 쓴다 — 요약문에 없는 성과·수치·기관·출처·인용(누구의 말)은 쓰지 않는다.
사람 이름도 쓰지 않는다(대외용 글이다). 보도자료의 문의처 칸은 늘 빈칸이다.

규칙은 `domain/rules/promo.py`, 흐름은 `application/usecases/promo.py`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PromoKind = Literal["press", "news", "video"]
PROMO_KINDS: tuple[PromoKind, ...] = ("press", "news", "video")
KIND_LABELS: dict[str, str] = {"press": "보도자료", "news": "사내 소식", "video": "영상 대본"}

MAX_SENTENCE_CHARS = 300  # AI 문장·사람이 고친 문장 하나
MAX_TITLE_CHARS = 120  # 보도자료·사내 소식 제목, 부제
MAX_SCENE_CHARS = 200  # 영상 대본 장면 설명·자막·내레이션 칸 하나
MAX_BODY_SENTENCES = 30  # 사람이 고친 본문 하나의 문장 수 상한
MAX_SCENES = 20  # 사람이 고친 영상 대본 장면 수 상한


class PromoSettings(BaseModel):
    """`config/promo.yaml` — 모르는 키는 거절."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    query_max_chars: int = Field(default=60, ge=1, le=200)
    list_limit: int = Field(default=10, ge=1, le=50)
    search_k: int = Field(default=60, ge=1, le=200)
    material_chars: int = Field(default=4000, ge=200, le=20000)
    press_sentences: int = Field(default=8, ge=1, le=30)
    news_sentences: int = Field(default=4, ge=1, le=30)
    video_scenes: int = Field(default=6, ge=1, le=20)
    max_tokens: int = Field(default=4000, ge=256, le=32000)


class PromoSource(BaseModel):
    """근거 요약문 — 만들 때 저장소에서 읽어 문서 meta 에 둔다(공용 저장 경로가 바꿀 수 없다).

    `text` 는 허용 글(사람 이름·연락처를 뺀 요약문 글)이다 — AI 문장과 사람이 고친 문장의 수치를
    이 글과 견준다. 화면에는 제목·연도·부서만 보인다(내부 문서 번호 `doc_id` 는 내보내지 않는다)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    doc_id: str = ""
    title: str = ""
    year: int | None = None
    department: str = ""
    text: str = ""


class VideoScene(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    scene: str = ""  # 화면(장면 설명)
    caption: str = ""  # 자막
    narration: str = ""  # 내레이션


class PressDraft(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    title: str = ""
    subtitle: str = ""
    body: list[str] = Field(default_factory=list)
    contact: Literal[""] = ""  # 문의처 — 늘 빈칸(담당자가 적는다)


class NewsDraft(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    title: str = ""
    body: list[str] = Field(default_factory=list)


class VideoDraft(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    scenes: list[VideoScene] = Field(default_factory=list)


class AiOutcome(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    called: bool = True
    ok: bool = True
    reason: str | None = None


class DropCounts(BaseModel):
    """검증이 버린 문장·칸 수 — 갈래별(이유 이름 → 수)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    by_reason: dict[str, int] = Field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.by_reason.values())


class PromoContent(BaseModel):
    """작업 문서(kind=promo)의 content."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    kinds: list[PromoKind] = Field(default_factory=list)
    press: PressDraft | None = None
    news: NewsDraft | None = None
    video: VideoDraft | None = None
    ai: AiOutcome = Field(default_factory=AiOutcome)
    dropped: DropCounts = Field(default_factory=DropCounts)
    edited: bool = False
