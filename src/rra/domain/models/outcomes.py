"""예상 성과 추천 (ADR 0097) — 설정·근거 항목·검색 자료·후보·작업 문서 내용의 모양.

과제 글(앱 제안서·연구계획서·② 입력)에서 나올 수 있는 **특허명·논문명 후보(안)** 를 갈래마다
0~5개 추천한다. 추천마다 제목(안)·과제의 어느 항목에서 나왔는지(근거 항목 key)·비슷한 기존
특허·논문 1~3건과의 차이점. 비슷한 기존 건은 **요청한 시점**에 기존 검색 포트(실시간 검색 +
저장 자료 검색)로 찾은 것만 쓴다. 같은 내용이 이미 있으면 그 후보는 빼고, 비교할 기존 건이 없으면
"확인된
유사 건 없음". 화면 표기는 늘 **"예상 성과(안)"** 이고 점수·확률 같은 수치는 없다.
규칙은 `domain/rules/outcomes.py`, 흐름은 `application/usecases/outcomes.py`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DOC_KIND = "expected_outcomes"
FEATURE = "outcomes"
PLAN_KIND = "research_plan"

# 갈래 — 특허 / 논문. 화면 순서도 이것
Branch = Literal["patent", "paper"]
BRANCHES: tuple[Branch, ...] = ("patent", "paper")
BRANCH_LABELS: dict[str, str] = {"patent": "특허", "paper": "논문"}

# 화면 문구 (정해진 것 — 진입점은 그대로 쓴다)
SHOWN_NAME = "예상 성과(안)"
NO_SIMILAR = "확인된 유사 건 없음"
NONE_FOUND = "추천할 예상 성과가 없습니다(근거 부족)"

# 추천의 출처 — 앱 제안서(run) / 연구계획서 문서 / ② 의 지금 입력
Origin = Literal["run", "plan", "idea"]

MAX_PER_BRANCH = 5  # 소유자 요구 "각 0~5개" — 설정은 이보다 크게 둘 수 없다
MAX_SIMILAR = 3  # 비슷한 기존 건 1~3건
MAX_TITLE_CHARS = 120
MAX_DIFFERENCE_CHARS = 400


class SameContentRule(BaseModel):
    """같은 내용 판정 — 후보 제목과 기존 건 제목(또는 다른 후보 제목)을 정규화해 견준다.

    - 정규화한 글(공백·문장부호를 지우고 소문자)이 같으면 같은 내용.
    - 아니면 낱말 겹침 비율 = 2 × 겹친 낱말 수 ÷ (두 제목의 낱말 수 합) (조사를 뗀 어간으로 센다)이
      `word_overlap` 이상이면 같은 내용. 낱말이 `min_words` 보다 적은 제목은 겹침 비율을 보지 않는다
      (짧은 제목 둘이 우연히 같은 낱말 하나로 같아지지 않게)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    word_overlap: float = Field(default=0.85, gt=0.0, le=1.0)
    min_words: int = Field(default=2, ge=1, le=10)


class SearchLimits(BaseModel):
    """검색에서 갈래별로 AI 에게 주는 기존 건 상한(검색 순위대로)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    patent: int = Field(default=8, ge=0, le=30)
    paper: int = Field(default=8, ge=0, le=30)

    def of(self, branch: str) -> int:
        return int(getattr(self, branch, 0))


class OutcomesSettings(BaseModel):
    """`config/outcomes.yaml` — 스위치·상한·같은 내용 기준. 모르는 키는 시작할 때 오류."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    max_per_branch: int = Field(default=MAX_PER_BRANCH, ge=0, le=MAX_PER_BRANCH)
    same_content: SameContentRule = Field(default_factory=SameContentRule)
    search: SearchLimits = Field(default_factory=SearchLimits)
    # 저장 자료 검색에서 넓게 받는 수(relevance.search_multiplier 를 곱한다)
    search_k: int = Field(default=20, ge=1, le=100)
    # AI 에게 주는 기존 건 하나의 글 길이(제목 + 발췌)
    material_chars: int = Field(default=400, ge=100, le=2000)
    # AI 에게 주는 근거 항목 하나의 글 길이
    basis_chars: int = Field(default=800, ge=100, le=4000)
    # AI 응답에서 갈래마다 살펴보는 후보 수 상한(그 뒤는 보지 않고 버린다)
    inspect_per_branch: int = Field(default=12, ge=1, le=40)


class BasisItem(BaseModel):
    """근거 항목 하나 — 서식 항목 key(또는 ② 입력 칸 이름)·화면 이름·글."""

    model_config = ConfigDict(frozen=True)

    key: str
    title: str
    text: str


class Material(BaseModel):
    """검색에서 찾은 기존 특허·논문 하나 — AI 에게 주는 표식과 표시 정보. 글은 비신뢰."""

    model_config = ConfigDict(frozen=True)

    marker: str  # 프롬프트 안의 표식 D1, D2 … (내부 문서 번호 대신)
    doc_id: str  # 서버 안에서만 — 저장·화면에 내보내지 않는다
    branch: Branch
    title: str
    excerpt: str = ""
    source: str = ""
    source_label: str = ""
    year: int | None = None
    by: str = ""
    url: str | None = None
    internal: bool = False
    trust: Literal["untrusted"] = "untrusted"


class SimilarRef(BaseModel):
    """후보와 비슷한 기존 건의 표시 정보 — 내부 문서 번호 없이(DocRef 꼴: 제목·기관·연도·자료원·
    링크) + 지문(자료원·제목·연도의 해시)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    ref: str
    title: str
    by: str = ""
    year: int | None = None
    source_label: str = ""
    url: str | None = None
    branch: Branch = "paper"


class Candidate(BaseModel):
    """추천 하나 — 검증을 지난 것만 저장된다."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str  # "patent-1" · "paper-2" (문서 안에서만 쓰는 번호 — 고르기에 쓴다)
    branch: Branch
    title: str
    basis: list[str] = Field(default_factory=list)  # 근거 항목 key
    basis_titles: list[str] = Field(default_factory=list)  # 그 화면 이름
    similar: list[SimilarRef] = Field(default_factory=list)  # 0~3건
    difference: str = ""  # 비슷한 기존 건이 없으면 NO_SIMILAR


class SourceCount(BaseModel):
    model_config = ConfigDict(frozen=True)

    label: str
    count: int = 0
    status: str = "ok"


class SearchSummary(BaseModel):
    """언제·무엇으로 찾았나 — 갈래별 찾은 수, 실시간 검색 상태."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    searched_at: str = ""
    queries: list[str] = Field(default_factory=list)
    live_status: str = "off"
    live: list[SourceCount] = Field(default_factory=list)
    found: dict[str, int] = Field(default_factory=dict)  # {갈래: 찾은 기존 건 수}


class AiOutcome(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    called: bool = True
    ok: bool = True
    reason: str | None = None


class AppliedRecord(BaseModel):
    """[기대효과·활용방안에 넣기] 기록 — 어느 연구계획서 몇 버전에 어느 후보를 넣었나."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    plan_doc_id: str
    plan_version: int
    ids: list[str] = Field(default_factory=list)
    at: str = ""


class OutcomeSource(BaseModel):
    """추천의 출처 — 어떤 글에서 나왔나(화면 안내용). 내부 번호는 화면에 내보내지 않는다."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    origin: Origin = "idea"
    run_id: str | None = None
    plan_doc_id: str | None = None
    title: str = ""


class OutcomesContent(BaseModel):
    """작업 문서 `expected_outcomes` 의 content."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    source: OutcomeSource = Field(default_factory=OutcomeSource)
    basis: list[BasisItem] = Field(default_factory=list)
    candidates: list[Candidate] = Field(default_factory=list)
    chosen: list[str] = Field(default_factory=list)
    search: SearchSummary = Field(default_factory=SearchSummary)
    dropped: dict[str, int] = Field(default_factory=dict)  # {버린 이유: 수}
    ai: AiOutcome = Field(default_factory=AiOutcome)
    applied: list[AppliedRecord] = Field(default_factory=list)
