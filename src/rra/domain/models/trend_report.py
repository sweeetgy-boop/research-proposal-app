"""연구동향보고서 (ADR 0100) — 설정·자료·문장·구획의 모양.

보고서는 **요청한 시점**에 기존 검색 포트(실시간 검색 + 저장 자료 검색)로 찾은 자료만으로 만든다.
미리 쌓거나 자동으로 수집하지 않는다. 구성은 여섯 구획 —

    요약 · 국내외 연구 동향(국내 연구·국외 연구) · 주요 특허 · 사내 관련 과제 · 시사점 · 출처 목록

본문 문장은 모두 출처 번호(`[1]`…)를 단다. 출처 없는 문장은 쓰지 않는다(AI 글도 사람이 고친 글도).
화면·한글 파일에는 내부 문서 번호를 내보내지 않는다 — 출처는 번호·제목·기관·연도·자료원·링크로만.
규칙은 `domain/rules/trend_report.py`, 흐름은 `application/usecases/trend_report.py`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# 자료 갈래 — 국내 연구(국내 논문·국가 과제·보고서) / 국외 연구(해외 논문) / 특허 /
# 사내 과제(own 티어)
Category = Literal["domestic", "foreign", "patents", "own"]
CATEGORIES: tuple[Category, ...] = ("domestic", "foreign", "patents", "own")
# 구획 — 화면·한글 파일의 순서. 국내·국외 연구는 "국내외 연구 동향" 한 구획의 두 갈래다
SectionKey = Literal["summary", "domestic", "foreign", "patents", "own", "implications"]
SECTION_KEYS: tuple[SectionKey, ...] = (
    "summary",
    "domestic",
    "foreign",
    "patents",
    "own",
    "implications",
)
BODY_SECTIONS: tuple[SectionKey, ...] = ("domestic", "foreign", "patents", "own")
SUMMARY_SECTIONS: tuple[SectionKey, ...] = ("summary", "implications")

# 화면 머리글 — 구획 6개(번호) + 갈래 이름
PART_TITLES: dict[str, str] = {
    "summary": "1. 요약",
    "research": "2. 국내외 연구 동향",
    "patents": "3. 주요 특허",
    "own": "4. 사내 관련 과제",
    "implications": "5. 시사점",
    "sources": "6. 출처 목록",
}
SECTION_TITLES: dict[str, str] = {
    "summary": "요약",
    "domestic": "국내 연구",
    "foreign": "국외 연구",
    "patents": "주요 특허",
    "own": "사내 관련 과제",
    "implications": "시사점",
}
SECTION_PART: dict[str, str] = {
    "summary": "summary",
    "domestic": "research",
    "foreign": "research",
    "patents": "patents",
    "own": "own",
    "implications": "implications",
}
CATEGORY_LABELS: dict[str, str] = {
    "domestic": "국내 연구",
    "foreign": "국외 연구",
    "patents": "특허",
    "own": "사내 과제",
}

# 구획 상태 — 화면 문구는 규칙(`status_label`)이 정한다
SectionStatus = Literal["ok", "no_material", "no_grounded", "ai_failed"]

MAX_SENTENCE_CHARS = 600  # 문장 하나 (사람이 고친 글도)
MAX_SENTENCES_PER_SECTION = 30  # 사람이 고친 구획 하나의 문장 수 상한
MAX_SOURCES_PER_SENTENCE = 8


class CategoryLimits(BaseModel):
    """갈래별 자료 상한 — 검색에서 살아남은 자료 가운데 순위대로 이만큼만 AI 에게 준다."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    domestic: int = Field(default=8, ge=0, le=30)
    foreign: int = Field(default=8, ge=0, le=30)
    patents: int = Field(default=6, ge=0, le=30)
    own: int = Field(default=6, ge=0, le=30)

    def of(self, category: str) -> int:
        return int(getattr(self, category, 0))


class TrendsSettings(BaseModel):
    """`config/trends.yaml` — 스위치·상한. 모르는 키는 시작할 때 오류(feature_config)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    topic_max_chars: int = Field(default=80, ge=10, le=200)
    keywords_max: int = Field(default=5, ge=0, le=10)
    keyword_max_chars: int = Field(default=40, ge=2, le=80)
    limits: CategoryLimits = Field(default_factory=CategoryLimits)
    # 저장 자료 검색 — 넓게 받는 수(relevance.search_multiplier 를 곱한다)
    search_k: int = Field(default=20, ge=1, le=100)
    # AI 에게 주는 자료 하나의 글 길이(제목 + 발췌)
    material_chars: int = Field(default=500, ge=100, le=2000)
    # AI 가 쓴 구획 하나에서 남기는 문장 수 상한(검증을 지난 것 가운데 앞에서부터)
    sentences_per_section: int = Field(default=6, ge=1, le=MAX_SENTENCES_PER_SECTION)
    # 사람이 고친 문장에도 출처가 있어야 저장된다 — 끄지 않는다("출처 없는 문장은 쓰지 말 것")
    allow_unsourced_edits: bool = False


class Material(BaseModel):
    """AI 에게 주는 자료 하나 — 검색에서 찾은 문서의 표시 정보와 발췌. 글은 비신뢰."""

    model_config = ConfigDict(frozen=True)

    marker: str  # 프롬프트 안의 표식 D1, D2 … (내부 문서 번호 대신)
    doc_id: str  # 서버 안에서만 — 저장·화면·한글 파일에 내보내지 않는다
    category: Category
    title: str
    excerpt: str = ""
    source: str = ""
    source_label: str = ""
    year: int | None = None
    by: str = ""  # 기관·부서 (사람 이름은 저장 규칙대로 없다)
    url: str | None = None
    internal: bool = False
    trust: Literal["untrusted"] = "untrusted"


class CatalogEntry(BaseModel):
    """만들 때 찾은 자료 한 건의 표시 정보 — 원본 출처 목록. 작업 문서의 `meta`(공용 문서 저장
    경로가 바꿀 수 없는 칸)에 둔다. 출처·자료 목록에 보이는 제목·기관·연도·자료원·링크는 늘 여기서
    가져온다 — 저장 내용(content)의 글을 그대로 쓰지 않는다. 내부 문서 번호는 없다."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    ref: str  # 지문 — 자료원·제목·연도의 해시 (domain/rules/trend_report.fingerprint)
    title: str
    by: str = ""
    year: int | None = None
    source_label: str = ""
    url: str | None = None
    category: Category | None = None


class SourceEntry(BaseModel):
    """출처 목록의 한 줄 — 본문에서 실제로 인용된 자료만, 번호는 본문 순서. `ref` 는 원본 출처
    목록(CatalogEntry)의 지문 — 보일 때 그 항목과 대조한다."""

    model_config = ConfigDict(extra="ignore")

    n: int = Field(ge=1)
    ref: str = ""
    title: str
    by: str = ""
    year: int | None = None
    source_label: str = ""
    url: str | None = None
    category: Category | None = None


class TrendSentence(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str
    sources: list[int] = Field(default_factory=list)


class TrendSection(BaseModel):
    model_config = ConfigDict(extra="ignore")

    key: SectionKey
    status: SectionStatus = "ok"
    found: int = 0  # 그 갈래에서 찾은 자료 수 (요약·시사점은 0)
    sentences: list[TrendSentence] = Field(default_factory=list)
    # AI 가 실패했을 때만 — 찾은 자료의 제목·자료원(서술 없음)
    materials: list[SourceEntry] = Field(default_factory=list)


class DropCounts(BaseModel):
    """검증에서 버린 문장 수 — 이유별."""

    model_config = ConfigDict(extra="ignore")

    no_source: int = 0  # 출처가 비었다
    unknown_source: int = 0  # 검색 집합(그 구획에 준 자료) 밖의 표식
    number: int = 0  # 근거 자료에 없는 수치
    grounding: int = 0  # 근거 자료에 없는 이름·연도·차수
    empty: int = 0  # 글이 비었다(정리 뒤)

    @property
    def total(self) -> int:
        return self.no_source + self.unknown_source + self.number + self.grounding + self.empty


class SourceCount(BaseModel):
    """검색 요약의 한 줄 — 자료원 이름(한국어)과 건수."""

    model_config = ConfigDict(extra="ignore")

    label: str
    count: int = 0
    status: str = ""  # 실시간 검색 줄만: ok·timeout·error·off …(화면 문구는 진입점이 바꾼다)


class SearchSummary(BaseModel):
    """요청한 시점의 검색 요약 — 검색 시각·쓴 검색어·자료원별 건수."""

    model_config = ConfigDict(extra="ignore")

    searched_at: str = ""  # UTC ISO
    queries: list[str] = Field(default_factory=list)  # 쓴 검색어(주제·키워드·실시간 검색어)
    live_status: str = "off"  # 실시간 검색 전체 상태(done·partial·off·pending)
    live: list[SourceCount] = Field(default_factory=list)  # 실시간 검색 자료원별 받은 건수
    found: list[SourceCount] = Field(default_factory=list)  # 관련도 하한을 지나 갈래에 든 자료


class AiOutcome(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ok: bool = True
    reason: str | None = None  # 값이 없을 때 사유 코드(argon_first.REASON_LABELS)
    called: bool = True  # 자료가 하나도 없으면 AI 를 부르지 않는다


class ReportContent(BaseModel):
    """작업 문서(`kind=trend_report`)의 content — 저장·화면·한글 파일이 같은 모양을 읽는다."""

    model_config = ConfigDict(extra="ignore")

    schema_version: int = 1
    topic: str = ""
    keywords: list[str] = Field(default_factory=list)
    search: SearchSummary = Field(default_factory=SearchSummary)
    sections: list[TrendSection] = Field(default_factory=list)
    sources: list[SourceEntry] = Field(default_factory=list)
    dropped: DropCounts = Field(default_factory=DropCounts)
    ai: AiOutcome = Field(default_factory=AiOutcome)
    edited: bool = False  # 사람이 문장을 고친 적이 있다
