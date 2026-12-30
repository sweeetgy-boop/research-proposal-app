"""보고회 발표자료 초안 (ADR 0105) — 설정·슬라이드·작업 문서 내용의 모양.

과제 폴더의 문서(앱 제안서·연구계획서·연구완료(중간) 보고서)에서만 슬라이드 목록을 만든다.
- 착수보고회: **세칙 제27조 제1항의 항목을 그 순서대로** 슬라이드 하나씩(`KICKOFF_ITEMS`).
  저장소에는 항목 이름·순서만 둔다(조문 문장을 옮기지 않는다).
- 중간·최종보고회: 규정(세칙 제29조·제30조)에 항목 순서가 없다 — 앱의 일반 구성(목적·추진 경과·
  결과·향후 계획)이고 화면·파일에 "규정에 정한 순서 없음 — 앱의 구성" 을 적는다.

슬라이드마다 근거 항목(어느 문서의 어느 칸)을 함께 둔다. 글머리는 AI 요약이든 사람이 고친 것이든
그 근거에 없는 수치·결과를 담지 않는다(`domain/rules/slides`). 근거가 없는 슬라이드는 자리 표시
("직접 채워 주십시오"). 발표자 이름·부서 칸은 늘 빈칸이다(저장하지 않는다).
규칙은 `domain/rules/slides.py`, 흐름은 `application/usecases/slides.py`, 파일은
`adapters/rendering/slides_pptx.py`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

FEATURE = "slides"
DOC_KIND = "slides"

# 보고회 종류 — 화면 순서도 이것
MeetingKind = Literal["kickoff", "interim", "final"]
MEETING_KINDS: tuple[MeetingKind, ...] = ("kickoff", "interim", "final")
MEETING_LABELS: dict[str, str] = {
    "kickoff": "착수보고회",
    "interim": "중간보고회",
    "final": "최종보고회",
}
# 보고회의 근거 조항(번호만). 항목 순서를 정한 것은 착수보고회(제27조 제1항)뿐이다
MEETING_BASIS: dict[str, str] = {
    "kickoff": "세칙 제27조",
    "interim": "세칙 제29조",
    "final": "세칙 제30조",
}

# 근거 문서 종류 — 과제 폴더의 문서
SourceKind = Literal["proposal", "research_plan", "report"]
SOURCE_LABELS: dict[str, str] = {
    "proposal": "제안서",
    "research_plan": "연구계획서",
    "report": "연구완료(중간) 보고서",
}
# 문서 종류 → 서식 id (값의 항목 key 는 이 서식의 것)
SOURCE_FORMS: dict[str, str] = {
    "proposal": "bylaw_annex02",
    "research_plan": "bylaw_annex03",
    "report": "bylaw_annex06",
}

# 화면·파일 문구 (정해진 것 — 진입점은 그대로 쓴다)
SHOWN_NAME = "보고회 발표자료 초안"
DRAFT_NOTICE = "초안 — 내용을 확인한 뒤 쓰십시오"
APP_ORDER_NOTICE = "규정에 정한 순서 없음 — 앱의 구성"
KICKOFF_ORDER_NOTICE = "세칙 제27조 제1항의 항목 순서"
NO_RESULTS = "문서에 아직 결과가 없습니다 — 직접 채워 주십시오"
NO_CONTENT = "문서에 아직 이 내용이 없습니다 — 직접 채워 주십시오"
LONG_DOC = "문서 글이 길어 옮기지 않았습니다 — 직접 채워 주십시오"
PRESENTER_FIELDS: tuple[str, ...] = ("발표자", "부서")  # 늘 빈칸 — 내려받은 파일에서 직접 적는다

MAX_BULLETS = 8  # 슬라이드 하나의 글머리 상한(사람이 고칠 때)
MAX_BULLET_CHARS = 200  # 글머리 하나의 글자 수 상한(사람이 고칠 때)

# 착수보고회 슬라이드 = 세칙 제27조 제1항 각 호(항목 이름·순서만)
KICKOFF_ITEMS: tuple[tuple[str, str], ...] = (
    ("period_scope", "연구기간 및 연구범위"),
    ("method", "연구과제 수행 방법"),
    ("practical_use", "연구성과에 대한 실용화 방안"),
    ("cooperation", "관계부서의 협조가 필요한 사항"),
)


class SlidesSettings(BaseModel):
    """`config/slides.yaml` — 스위치·상한. 모르는 키는 시작할 때 오류."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    # AI 글머리 — 슬라이드 하나에 남기는 수, 글머리 하나의 글자 수(넘으면 자르지 않고 버린다)
    max_bullets: int = Field(default=5, ge=1, le=MAX_BULLETS)
    max_bullet_chars: int = Field(default=120, ge=20, le=MAX_BULLET_CHARS)
    # AI 응답에서 슬라이드마다 살펴보는 글머리 수(그 뒤는 보지 않고 버린다)
    inspect_per_slide: int = Field(default=10, ge=1, le=30)
    # AI 에게 주는 근거 항목 하나의 글 길이
    basis_chars: int = Field(default=800, ge=100, le=4000)
    # 표 하나에 옮기는 행 수(문서의 앞쪽 행부터 — 값은 그대로, 계산하지 않는다)
    max_table_rows: int = Field(default=10, ge=1, le=30)
    max_tokens: int = Field(default=3000, ge=200, le=16000)


class BasisItem(BaseModel):
    """근거 항목 하나 — 어느 문서(종류)의 어느 칸. `ref` 는 문서 안에서만 쓰는 표식(slide-n)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    ref: str
    source: SourceKind
    key: str
    title: str
    text: str = ""


class SlideTable(BaseModel):
    """문서의 표 값 그대로(열·행을 고르기만 하고 계산하지 않는다)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    title: str
    source: SourceKind
    key: str
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    truncated: bool = False  # 행이 상한보다 많아 앞쪽만 옮겼다


BulletOrigin = Literal["ai", "doc", "user"]


class Bullet(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    text: str
    origin: BulletOrigin = "ai"
    basis: list[str] = Field(default_factory=list)  # 근거 항목 ref


class Slide(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    key: str
    title: str
    basis: list[BasisItem] = Field(default_factory=list)
    bullets: list[Bullet] = Field(default_factory=list)
    table: SlideTable | None = None
    placeholder: str = ""  # 근거가 없을 때의 자리 표시 문구 (있으면 글머리 대신)
    needs_results: bool = False  # 결과 문서(연구완료(중간) 보고서)가 근거여야 하는 슬라이드
    extra: bool = False  # 보고회 항목 밖의 참고 슬라이드(연구개발비 표)


class SourceDoc(BaseModel):
    """초안을 만들 때 읽은 문서 — 화면 안내용(내부 번호는 화면에 내보내지 않는다)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    source: SourceKind
    doc_id: str = ""  # 작업 문서 id 또는 제안서 번호 — 응답에 내보내지 않는다
    version: int | None = None
    title: str = ""


class AiOutcome(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    called: bool = True
    ok: bool = True
    reason: str | None = None
    # 답을 낸 모델(이름표·대신했는지) — 내용에는 저장하지 않고 meta 로 옮긴다 (rules/ai_record)
    made_by: dict[str, Any] | None = Field(default=None, exclude=True, repr=False)


class SlidesContent(BaseModel):
    """작업 문서 `slides` 의 content."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    meeting: MeetingKind = "kickoff"
    title: str = ""  # 과제명 (표지)
    slides: list[Slide] = Field(default_factory=list)
    sources: list[SourceDoc] = Field(default_factory=list)
    dropped: dict[str, int] = Field(default_factory=dict)  # {버린 이유: 수}
    ai: AiOutcome = Field(default_factory=AiOutcome)
    made_at: str = ""


class DeckText(BaseModel):
    """파일 만들기에 넘기는 모양 — 저장 내용에서 화면 문구까지 정한 것(어댑터는 그리기만)."""

    model_config = ConfigDict(frozen=True)

    title: str
    subtitle: str
    notice: str
    order_note: str
    presenter_fields: tuple[str, ...] = PRESENTER_FIELDS
    slides: tuple[DeckSlide, ...] = ()


class DeckSlide(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    bullets: tuple[str, ...] = ()
    placeholder: str = ""
    table: SlideTable | None = None
    notes: str = ""  # 발표자 노트 — 근거 항목 이름


DeckText.model_rebuild()
