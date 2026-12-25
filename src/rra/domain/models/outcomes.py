"""예상 성과 추천 (ADR 0097·0122) — 설정·근거 항목·검색 자료·후보·작업 문서 내용의 모양.

특허·논문 밖의 종류(매뉴얼·규정·시제품 …)와 종류의 설정 모양은 `models/outcome_kinds.py`.

과제 글(앱 제안서·연구계획서·② 입력)에서 나올 수 있는 **특허명·논문명 후보(안)** 를 갈래마다
0~5개 추천한다. 추천마다 제목(안)·과제의 어느 항목에서 나왔는지(근거 항목 key)·비슷한 기존
특허·논문 1~3건과의 차이점. 비슷한 기존 건은 **요청한 시점**에 기존 검색 포트(실시간 검색 +
저장 자료 검색)로 찾은 것만 쓴다. 같은 내용이 이미 있으면 그 후보는 빼고, 비교할 기존 건이 없으면
"확인된
유사 건 없음". 화면 표기는 늘 **"예상 성과(안)"** 이고 점수·확률 같은 수치는 없다.
규칙은 `domain/rules/outcomes.py`, 흐름은 `application/usecases/outcomes.py`.
"""

from __future__ import annotations

import contextlib
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from rra.domain.models.outcome_kinds import (
    DEFAULT_KINDS,
    MAX_KINDS,
    MAX_SEARCHED,
    SEARCHED_KINDS,
    AskedKind,
    KindCandidate,
    OutcomeKind,
)
from rra.domain.models.research_field import FieldGuess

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

MAX_PER_BRANCH = MAX_SEARCHED  # 소유자 요구 "각 0~5개" — 설정은 이보다 크게 둘 수 없다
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


class AcrossKindsRule(BaseModel):
    """다른 종류끼리 같은 성과 판정(`rules/outcome_overlap`) — 특허·논문은 보지 않는다."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # 끝말이 같고 한쪽에만 다른 말이 있을 때, 낱말 겹침 비율이 이 값 이상이면 같은 성과
    word_overlap: float = Field(default=0.9, gt=0.0, le=1.0)
    # 있어도 없어도 같은 것으로 보는 앞말("철도역사" = "역사")
    loose_prefixes: tuple[str, ...] = Field(default=("철도", "한국철도"), max_length=20)

    @field_validator("loose_prefixes")
    @classmethod
    def _plain_prefixes(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        for word in v:
            if not (2 <= len(word) <= 10 and word.isalnum()):
                raise ValueError(f"앞말은 2~10자의 한 낱말입니다: {word!r}")
        return v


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
    across_kinds: AcrossKindsRule = Field(default_factory=AcrossKindsRule)
    search: SearchLimits = Field(default_factory=SearchLimits)
    # 저장 자료 검색에서 넓게 받는 수(relevance.search_multiplier 를 곱한다)
    search_k: int = Field(default=20, ge=1, le=100)
    # AI 에게 주는 기존 건 하나의 글 길이(제목 + 발췌)
    material_chars: int = Field(default=400, ge=100, le=2000)
    # AI 에게 주는 근거 항목 하나의 글 길이
    basis_chars: int = Field(default=800, ge=100, le=4000)
    # AI 응답에서 갈래마다 살펴보는 후보 수 상한(그 뒤는 보지 않고 버린다)
    inspect_per_branch: int = Field(default=12, ge=1, le=40)
    # 성과 종류 (ADR 0122) — 적은 순서가 기본 순서. 특허·논문은 늘 있어야 한다
    kinds: tuple[OutcomeKind, ...] = Field(default=DEFAULT_KINDS, max_length=MAX_KINDS)
    # 특허·논문 밖의 종류를 AI 에게 한 번에 몇 개씩 묻나 — 응답이 길이 상한에 걸리지 않게 나눈다
    kinds_per_call: int = Field(default=4, ge=1, le=MAX_KINDS)
    # 규정·지침류를 가리키는 낱말로 더 볼 것 — 기본 목록은 `rules/outcome_kinds.RULE_WORDS`
    rule_words: tuple[str, ...] = Field(default=(), max_length=60)
    # 규정·지침 이름에 과제 글에 없어도 되는 짧은 일반어("작업"·"등급"). 이것만으로는 이름이 못 된다
    generic_words: tuple[str, ...] = Field(default=(), max_length=60)

    @field_validator("rule_words", "generic_words")
    @classmethod
    def _plain_words(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        for word in v:
            if not (2 <= len(word) <= 10 and word.isalnum()):
                raise ValueError(f"낱말은 2~10자의 한 낱말입니다: {word!r}")
        return v

    @model_validator(mode="after")
    def _kinds(self) -> OutcomesSettings:
        keys = [k.key for k in self.kinds]
        labels = [k.label for k in self.kinds]
        if len(set(keys)) != len(keys) or len(set(labels)) != len(labels):
            raise ValueError("성과 종류의 key 나 이름이 겹칩니다")
        missing = [k for k in SEARCHED_KINDS if k not in keys]
        if missing:
            raise ValueError(f"성과 종류에 특허·논문이 있어야 합니다: {', '.join(missing)}")
        return self

    def kind(self, key: str) -> OutcomeKind | None:
        return next((k for k in self.kinds if k.key == key), None)

    def limit(self, key: str) -> int:
        """그 종류에서 남기는 추천 수 상한."""
        found = self.kind(key)
        most = found.max if found is not None else 0
        return min(most, self.max_per_branch) if key in SEARCHED_KINDS else most

    def other_kinds(self) -> list[OutcomeKind]:
        """특허·논문 밖에서 물을 종류."""
        return [k for k in self.kinds if k.key not in SEARCHED_KINDS]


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
    # 아래 셋은 ADR 0122 — 옛 문서에는 없다(빈칸). 확인되지 않은 값은 비운다
    quote: str = ""  # 과제의 그 구절(그대로)
    department: str = ""  # 쓸 부서 — 입력에 있을 때만
    target: str = ""  # 적용 대상 — 과제 글에 있는 말만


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


class CheckRecord(BaseModel):
    """[체크하기] 기록 (ADR 0123) — 어느 문서에 어느 실용화 계획 항목을 새로 체크했나."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    target: Literal["proposal", "plan"]
    id: str  # 제안서·연구계획서의 내부 번호 — 화면에 내보내지 않는다
    keys: list[str] = Field(default_factory=list)  # 이때 새로 체크한 것만
    at: str = ""


class ProposalRecord(BaseModel):
    """[제안서에 넣기] 기록 (ADR 0123) — 어느 제안서 몇 버전에 어느 후보의 줄을 넣었나. 넣은 줄을
    사용자가 고치면 글만 보고는 이미 넣은 것인지 알 수 없어 남긴다."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    run_id: str  # 화면에 내보내지 않는다
    version: int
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
    # ── 특허·논문 밖의 종류 (ADR 0122) — 직전 코드가 무시하는 새 최상위 칸. 종전 두 칸에
    # 섞지 않는다(섞으면 직전 코드가 문서 전체를 빈 것으로 읽는다)
    more: list[KindCandidate] = Field(default_factory=list)
    more_chosen: list[str] = Field(default_factory=list)
    asked: list[AskedKind] = Field(default_factory=list)  # 비면 특허·논문만 받은 옛 문서
    field_guess: FieldGuess | None = None  # 받을 때 짐작한 분야 — 화면의 제안으로만
    # 여기서 체크한 실용화 계획 항목의 기록 (ADR 0123) — 직전 코드가 무시하는 새 최상위 칸
    checked: list[CheckRecord] = Field(default_factory=list)
    # 제안서에 넣은 기록 (ADR 0123) — `applied` 에 섞지 않는다(직전 코드가 그 칸의 꼴을 검사한다)
    applied_proposals: list[ProposalRecord] = Field(default_factory=list)

    @field_validator("more", "asked", "checked", "applied_proposals", mode="before")
    @classmethod
    def _skip_broken(cls, value: object, info: ValidationInfo) -> object:
        """새 칸의 깨진 줄은 그 줄만 버린다 — 하나 때문에 특허·논문까지 빈 문서로 읽히지 않게."""
        if not isinstance(value, list):
            return []
        rows: dict[str, type[BaseModel]] = {
            "more": KindCandidate,
            "asked": AskedKind,
            "applied_proposals": ProposalRecord,
        }
        row = rows.get(info.field_name or "", CheckRecord)
        kept = []
        for item in value:
            with contextlib.suppress(ValueError):
                kept.append(item if isinstance(item, row) else row.model_validate(item))
        return kept

    @field_validator("more_chosen", mode="before")
    @classmethod
    def _ids(cls, value: object) -> object:
        return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []

    @field_validator("field_guess", mode="before")
    @classmethod
    def _guess(cls, value: object) -> object:
        with contextlib.suppress(ValueError):
            return None if value is None else FieldGuess.model_validate(value)
        return None

    def all_chosen(self) -> list[str]:
        return [*self.chosen, *self.more_chosen]
