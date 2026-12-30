"""연구과제 홍보문 초안 (ADR 0106 — 덧붙임: 시작·중간·종료 세 단계) — 설정·근거·세 갈래 초안의 모양.

홍보 단계(`PromoStage`)마다 자료가 다르다:
- 시작(`start`): 과제 폴더의 연구계획서(없으면 앱 제안서)의 추진 배경·목표·기간·기대효과.
- 중간(`interim`): 과제 폴더의 중간보고서·중간보고회 발표자료.
- 종료(`final`): 완료 과제의 **공시 요약문**(공시완료 폴더에서 적재한 공시용 요약문 —
  `raw.origin == "own_docs"`, `visibility == "public"`) 또는 그 과제 폴더의 연구완료보고서.
글은 모두 그 자료에 있는 내용만 쓴다 — 자료에 없는 성과·수치·기관·출처·인용(누구의 말)은 쓰지
않는다.
사람 이름도 쓰지 않는다(대외용 글이다). 보도자료의 문의처 칸은 늘 빈칸이다.

기능 id·경로·문서 종류는 처음 이름(`promo`) 그대로다 — 이름표만 "연구과제 홍보문". 단계가 없는
기존 문서(`stage` 칸 없음)는 읽을 때 종료로 본다(파일은 고쳐 쓰지 않는다).

규칙은 `domain/rules/promo.py`·`domain/rules/promo_stages.py`, 흐름은
`application/usecases/promo.py`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PromoKind = Literal["press", "news", "video"]
PromoStage = Literal["start", "interim", "final"]
PROMO_STAGES: tuple[PromoStage, ...] = ("start", "interim", "final")
STAGE_LABELS: dict[str, str] = {"start": "시작", "interim": "중간", "final": "종료"}
# 근거가 무엇인가 — 공시 요약문(이미 공개된 글) 또는 과제 폴더의 문서(사번 주인의 글)
PromoBasis = Literal["summary", "project"]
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
    # 특허 출원 전 주의일 때 "기술 세부로 보이는 낱말"(방법 칸에만 나오는 낱말)을 몇 개까지
    # 기억하는가
    method_terms_max: int = Field(default=60, ge=0, le=300)
    # 관리자 화면 "원문공개 여부를 알 수 없는 공시 요약문" 목록에서 살펴보는 요약문 수 상한
    admin_list_limit: int = Field(default=5000, ge=1, le=20000)


class PromoSource(BaseModel):
    """근거 요약문 — 만들 때 문서 meta 에 둔다(공용 저장 경로가 바꿀 수 없다). 다시 고를 때 필요한
    최소 값(요약문 번호·제목·연도·부서)만 — 허용 글·찾은 이름은 저장하지 않고 쓸 때마다 요약문에서
    다시 계산한다. 화면에는 제목·연도·부서만 보인다(내부 문서 번호 `doc_id` 는 내보내지 않는다)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    doc_id: str = ""
    title: str = ""
    year: int | None = None
    department: str = ""


class StageSource(BaseModel):
    """과제 폴더 문서 근거 하나 — 문서 meta 에 둔다(공용 저장 경로가 바꿀 수 없다). 다시 만들 때
    같은 문서를 다시 읽는다. 화면에는 종류 이름·제목만(내부 문서 번호는 내보내지 않는다)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    kind: Literal["research_plan", "proposal", "report", "slides"]
    doc_id: str
    version: int | None = None
    title: str = ""


class StageMeta(BaseModel):
    """단계 근거(문서 meta `promo_stage`) — 앱만 쓴다. `method_terms` 는 만들 때 근거 문서의 방법
    칸에만 나온 낱말(특허 출원 전 주의일 때 사람 편집에 경고를 띄우는 데 쓴다)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    stage: PromoStage = "final"
    basis: PromoBasis = "summary"
    project_id: str | None = None
    sources: list[StageSource] = Field(default_factory=list)
    caution: bool = False  # 만들 때 특허 출원 전 주의였는가 (화면 경고는 지금 상태로 다시 본다)
    method_terms: list[str] = Field(default_factory=list)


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
    # 답을 낸 모델(이름표·대신했는지) — 내용에는 저장하지 않고 meta 로 옮긴다 (rules/ai_record)
    made_by: dict[str, Any] | None = Field(default=None, exclude=True, repr=False)


class DropCounts(BaseModel):
    """검증이 버린 문장·칸 수 — 갈래별(이유 이름 → 수)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    by_reason: dict[str, int] = Field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.by_reason.values())


class PromoContent(BaseModel):
    """작업 문서(kind=promo)의 content. `stage` 가 없는 기존 문서는 종료(`final`)로 읽는다."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    stage: PromoStage = "final"
    kinds: list[PromoKind] = Field(default_factory=list)
    press: PressDraft | None = None
    news: NewsDraft | None = None
    video: VideoDraft | None = None
    ai: AiOutcome = Field(default_factory=AiOutcome)
    dropped: DropCounts = Field(default_factory=DropCounts)
    edited: bool = False


class PromoFileBlock(BaseModel):
    """한글 파일의 갈래 하나 — 칸 목록(이름 → 단락들) 또는 표(열 이름·행)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str
    fields: list[tuple[str, list[str]]] = Field(default_factory=list)
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)


class PromoFile(BaseModel):
    """한글 파일(정리본)에 넣는 글 — `lines` 의 첫 줄이 파일 첫 줄("홍보 단계: …")이다. 어댑터는 이
    순서대로 그리기만 한다(글을 더하거나 고치지 않는다)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str
    lines: list[str] = Field(default_factory=list)
    blocks: list[PromoFileBlock] = Field(default_factory=list)
