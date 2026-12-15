from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from pydantic_core import PydanticCustomError

from .photo import MAX_PHOTOS_TOTAL, PhotoGroup, check_groups
from .policy import PolicyChoice
from .problem_card import ProblemCard

SLOT_MAX = 2000
SHORT_MAX = 200

# 필수 입력. 비면 ProposalRequest 가 거부한다 — 진입점(CLI·UI·MCP·API)은 ValidationError 를
# 사용자 메시지로 바꾸기만 한다 (validation_message). 규칙은 여기 한 곳에만 둔다.
REQUIRED_SLOTS = ("current_state", "root_cause", "limitation", "goal")
MISSING_SLOTS_ERROR = "missing_slots"
MISSING_SLOTS_MESSAGE = "필수 슬롯이 비었습니다"


def missing_required_slots(values: Mapping[str, object]) -> list[str]:
    """비어 있거나 공백뿐인 필수 슬롯 이름 (REQUIRED_SLOTS 순서)."""
    return [k for k in REQUIRED_SLOTS if not str(values.get(k) or "").strip()]


def validation_message(
    exc: ValidationError | Iterable[Mapping[str, Any]], labels: Mapping[str, str] | None = None
) -> str:
    """ValidationError(또는 .errors() 형태의 dict 목록) → 한 줄 사용자 메시지.

    labels 로 슬롯 이름을 표시명으로 바꿀 수 있다. 필수 슬롯 누락은 어느 진입점에서든 같은
    문구("필수 슬롯이 비었습니다: a, b")로 나온다. loc 앞의 "body"(웹 프레임워크 접두)는 뗀다.
    """
    labels = labels or {}
    parts: list[str] = []
    errors = exc.errors() if hasattr(exc, "errors") else list(exc)
    for err in errors:
        if err["type"] == MISSING_SLOTS_ERROR:
            fields = [labels.get(f, f) for f in err.get("ctx", {}).get("fields", [])]
            parts.append(f"{MISSING_SLOTS_MESSAGE}: {', '.join(fields)}")
            continue
        loc_parts = [str(p) for p in err.get("loc", ())]
        if loc_parts and loc_parts[0] == "body":
            loc_parts = loc_parts[1:]
        loc = ".".join(labels.get(p, p) for p in loc_parts)
        msg = err["msg"].removeprefix("Value error, ")
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts)


# LLM 에 보내지 않는 입력 — 양식 칸에 그대로 옮기는 값과 ② 유사과제 선택 기록. policy_choice 는
# 앱이 2-가-(1) 에 그대로 옮기는 제안자 확정값이라 프롬프트에는 policy_basis(요지)로만 들어간다.
# reference_ids(② 관련 연구에서 고른 참고 논문, ADR 0053)는 판정·차단에 쓰지 않고
# 차별화·과제안 구획으로만 간다. problem_card(문제 정의 카드, ADR 0065)는 유추 검색·새 과제안
# 구획·보완 질문이 직접 꺼내 쓰고, 그 밖의 프롬프트·판정·차단·캐시 키에는 들어가지 않는다.
# photos(현황 사진 묶음, ADR 0086)는 사진 파일을 가리키는 식별자와 설명 글이다 — 판정·차단·캐시
# 키·검색 글에 들어가지 않고, 설명 글만 `rules/photos.prompt_block` 구획으로 프롬프트에 간다.
FORM_ONLY_FIELDS = frozenset(
    {
        "budget",
        "department",
        "similar_choices",
        "policy_choice",
        "reference_ids",
        "problem_card",
        "search_terms",
        "photos",
    }
)
MAX_SEARCH_TERMS = 5  # 언어별 검색어 수 상한 — 자동으로 뽑는 검색어 상한과 같다 (ADR 0082)
SEARCH_TERM_MAX_CHARS = 40
MAX_SIMILAR_CHOICES = 30
MAX_REFERENCE_IDS = 5
DOC_ID_MAX = 200


class SearchTerms(BaseModel):
    """② 에서 제안자가 고친 검색어 (ADR 0082) — 국문은 ScienceON·NTIS·KIPRIS, 영문은 OpenAlex 로
    보내고, 국문은 겹친 핵심어를 셀 때도 쓴다. 없으면(None) 앱이 입력에서 뽑은 검색어를 쓴다.

    제안자 입력값이다: 개수·길이만 여기서 막고, 특수문자·검색 연산자·개인정보 정리는 쓰는 곳
    (`domain/rules/live_search.user_keywords`)이 자동 검색어와 같은 함수로 한다. 중복 차단은 이
    값과 무관하게 제안 내용으로 판정한다."""

    ko: list[str] = Field(default_factory=list, max_length=MAX_SEARCH_TERMS)
    en: list[str] = Field(default_factory=list, max_length=MAX_SEARCH_TERMS)

    @field_validator("ko", "en")
    @classmethod
    def _short(cls, value: list[str]) -> list[str]:
        for term in value:
            if not isinstance(term, str) or len(term) > SEARCH_TERM_MAX_CHARS:
                raise PydanticCustomError(
                    "search_term", "검색어는 {limit}자까지입니다.", {"limit": SEARCH_TERM_MAX_CHARS}
                )
        return value


class SimilarChoice(BaseModel):
    """② 유사과제 행 하나에 대한 제안자 선택 — [유사함] similar / [관련 없음] unrelated.

    doc_id 와 선택만 (개인정보 없음). [유사함] 행만 비교표·활용 제안·차별화 과제안·본문 차별성
    문장(5. 특이사항)에 쓰인다. 차단 행을 모두 [관련 없음] 으로 고르면 차단이 풀린다
    (domain/rules/similar_choice)."""

    doc_id: str = Field(min_length=1, max_length=DOC_ID_MAX)
    choice: Literal["similar", "unrelated"]
    # ADR 0056 — 선택 기록(similar_choices.jsonl)의 출처. 판정·차단·건수에는 쓰지 않는다.
    source: Literal["user", "ai_prefill"] = Field(
        default="user",
        description=(
            "선택의 출처 — user: 제안자가 직접 바꾼 값(AI 기본 선택과 다른 값을 눌렀거나, "
            "기본 선택이 없는 행에서 골랐다), ai_prefill: AI 판정의 기본 선택이 그대로 남은 값"
            "(지웠다가 기본 선택으로 돌아간 행 포함). 보내지 않으면 user — 옛 웹 캐시·CLI·MCP 가 "
            "넘긴 선택은 명시적 선택이다. 선택 기록에만 남고 판정·차단·건수에는 쓰지 않는다 "
            "(ADR 0056)"
        ),
    )

    @field_validator("doc_id")
    @classmethod
    def _strip_id(cls, v: str) -> str:
        v = v.strip()
        if not v or any(c in v for c in '<>"\n\r'):
            raise ValueError("doc_id 형식이 올바르지 않습니다")
        return v


class Budget(BaseModel):
    """1-나 소요예산(추정액). 사용자 입력 전용 — LLM 이 만들지 않고 프롬프트에도 넣지 않는다."""

    account: str = Field(default="", max_length=SHORT_MAX, description="예산과목")
    amount_thousand_krw: int | None = Field(default=None, ge=0, description="금액(천원)")

    @field_validator("account")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class ProposalRequest(BaseModel):
    """제안자 입력. G: 길이 상한은 도메인에서 강제.

    개인정보(제안자·부서장 성명·직급·연락처)는 여기 두지 않는다 — run 폴더(request.json)에
    저장되기 때문이다. 그 값은 렌더 시점에만 ProposerInfo 로 받는다 (models/proposer.py).
    """

    current_state: str = Field(description="현재 상황·문제")
    root_cause: str = Field(description="발생 원인")
    limitation: str = Field(description="현행 대응의 한계")
    goal: str = Field(description="해결 목표")
    constraints: str = Field(default="", description="예산·기간·현장 제약")
    title_hint: str = Field(default="", description="가제 (있으면 과제명을 이것으로 다듬는다)")
    policy_basis: str = Field(
        default="", description="정책적 중요도의 유일한 근거 — 제안자가 아는 정책·계획명과 요지"
    )
    beneficiaries: str = Field(default="", description="활용 주체 부서 (차량처·시설처 등)")
    remarks: str = Field(default="", description="특이사항에 덧붙일 내용")
    differentiation: str = Field(
        default="",
        description="제안자가 정한 차별화 방향 (기능 2 제안에서 고르거나 직접 적은 것)",
    )
    # Q1 입력 보강 질문의 답 ("질문: 답" 줄). 제안자 입력 근거로 취급 — 설계도·작성 프롬프트에
    supplement: str = Field(default="", description="보충 정보 (보강 질문의 답)")
    # ② 차별화 과제안에서 고르거나 직접 고친 연구방법·적용범위 (제안자 입력과 같은 신뢰 수준)
    method: str = Field(default="", description="연구방법 (② 차별화 과제안에서 정한 것)")
    scope: str = Field(default="", description="적용범위 — 대상 노선·시설·차량 (② 과제안)")
    similar_choices: list[SimilarChoice] = Field(
        default_factory=list,
        max_length=MAX_SIMILAR_CHOICES,
        description="② 유사과제 행별 선택 [유사함]/[관련 없음] (doc_id·선택만)",
    )
    # ADR 0053 — ② 관련 연구(논문·보고서·특허)에서 [차별화에 참고] 로 고른 doc_id.
    # 유사과제 판정·차단에는 쓰지 않는다(ADR 0028 유지). 비교표 '선행연구' 행·활용 제안·
    # 과제안 [참고 논문] 구획에만 들어간다.
    reference_ids: list[str] = Field(
        default_factory=list,
        max_length=MAX_REFERENCE_IDS,
        description="② 관련 연구에서 차별화에 참고로 고른 doc_id (최대 5, 판정·차단에 쓰지 않음)",
    )
    # ADR 0065 — 문제 정의 카드. 없으면(None) 모든 단계가 종전 방식으로 돈다. search_text·
    # prompt_view 에 들어가지 않으므로 기존 캐시 키(실시간 검색 키워드 24시간 캐시 등)는 그대로다.
    problem_card: ProblemCard | None = Field(
        default=None,
        description="문제 정의 카드 (① 진단 결과 + 제안자 수정, 판정·차단에 쓰지 않음)",
    )
    # ADR 0082 — ② 에서 제안자가 고친 검색어. search_text·prompt_view 에 들어가지 않는다 —
    # 유사과제 판정 메모·생성 게이트의 키는 그대로이고 차단은 이 값과 무관하다.
    search_terms: SearchTerms | None = Field(
        default=None,
        description="② 에서 고친 검색어 (국문·영문 각 5개까지, 차단 판정에 쓰지 않음)",
    )
    # ADR 0086 — 제안자가 직접 찍은 현황 사진 묶음(선택). 없으면 모든 단계가 종전과 같다.
    # search_text·prompt_view 에 들어가지 않는다 — ② 에서 과제안을 골라 입력이 바뀌어도 그대로 남고,
    # 판정 메모·생성 게이트·캐시 키는 사진과 무관하다. 사진 파일은 어떤 모델에도 보내지 않는다.
    photos: list[PhotoGroup] = Field(
        default_factory=list,
        max_length=MAX_PHOTOS_TOTAL,
        description="현황 사진 묶음 (전체 8장까지, 설명 글만 프롬프트에 쓰고 판정·차단에 안 씀)",
    )
    department: str = Field(default="", description="제안부서 (양식 칸에만 쓴다)")
    budget: Budget | None = None
    # 보강 질문 단계에서 제안자가 고른 정책적 중요도 작성안(또는 "정책 근거 없음") — 2026-10-28
    policy_choice: PolicyChoice | None = None

    @model_validator(mode="before")
    @classmethod
    def _require_slots(cls, data: Any) -> Any:
        if isinstance(data, Mapping):
            missing = missing_required_slots(data)
            if missing:
                raise PydanticCustomError(
                    MISSING_SLOTS_ERROR,
                    MISSING_SLOTS_MESSAGE + ": {slots}",
                    {"slots": ", ".join(missing), "fields": missing},
                )
        return data

    @field_validator(
        "current_state",
        "root_cause",
        "limitation",
        "goal",
        "constraints",
        "policy_basis",
        "beneficiaries",
        "remarks",
        "differentiation",
        "method",
        "scope",
    )
    @classmethod
    def _limit(cls, v: str) -> str:
        v = v.strip()
        if len(v) > SLOT_MAX:
            raise ValueError(f"슬롯 길이 {len(v)} > {SLOT_MAX}")
        return v

    @field_validator("title_hint", "department")
    @classmethod
    def _limit_short(cls, v: str) -> str:
        v = v.strip()
        if len(v) > SHORT_MAX:
            raise ValueError(f"길이 {len(v)} > {SHORT_MAX}")
        return v

    @field_validator("similar_choices")
    @classmethod
    def _unique_choices(cls, v: list[SimilarChoice]) -> list[SimilarChoice]:
        """같은 doc_id 가 여러 번이면 마지막 선택만 남긴다 (순서는 처음 나온 자리)."""
        last: dict[str, SimilarChoice] = {}
        for c in v:
            last[c.doc_id] = c
        return list(last.values())

    @field_validator("reference_ids")
    @classmethod
    def _clean_references(cls, v: list[str]) -> list[str]:
        """공백 제거·빈 값 제외·중복 제거(처음 순서). doc_id 길이는 DOC_ID_MAX 까지."""
        out: list[str] = []
        for raw in v:
            doc_id = raw.strip()
            if not doc_id:
                continue
            if len(doc_id) > DOC_ID_MAX:
                raise ValueError(f"doc_id 길이 {len(doc_id)} > {DOC_ID_MAX}")
            if doc_id not in out:
                out.append(doc_id)
        return out

    @field_validator("photos")
    @classmethod
    def _check_photos(cls, v: list[PhotoGroup]) -> list[PhotoGroup]:
        return check_groups(v)

    def choice_map(self) -> dict[str, str]:
        """doc_id → similar | unrelated."""
        return {c.doc_id: c.choice for c in self.similar_choices}

    def choice_sources(self) -> dict[str, str]:
        """doc_id → user | ai_prefill — 선택 기록에만 쓴다 (ADR 0056)."""
        return {c.doc_id: c.source for c in self.similar_choices}

    def search_text(self) -> str:
        parts = [self.title_hint, self.current_state, self.root_cause, self.limitation, self.goal]
        return " ".join(p for p in parts if p)

    def retrieval_text(self) -> str:
        """자료 검색에 쓰는 글 — 검색 글 + 제안자가 고친 국문 검색어 (ADR 0082). 검색어를 고치지
        않았으면 `search_text()` 와 같다. 판정 메모·세션의 키에는 쓰지 않는다."""
        terms = self.search_terms.ko if self.search_terms is not None else []
        extra = " ".join(t.strip() for t in terms if t and t.strip())
        return f"{self.search_text()} {extra}".strip() if extra else self.search_text()

    def without_search_terms(self) -> ProposalRequest:
        """검색어를 고치기 전의 요청 — 차단 판정은 늘 이것으로 한다."""
        return self if self.search_terms is None else self.model_copy(update={"search_terms": None})

    def prompt_view(self) -> dict[str, Any]:
        """LLM 에 보내는 입력. 양식 전용 값(예산·부서)과 빈 칸은 뺀다."""
        return {
            k: v
            for k, v in self.model_dump(exclude=set(FORM_ONLY_FIELDS)).items()
            if v not in ("", None)
        }
