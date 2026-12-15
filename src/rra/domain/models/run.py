"""생성 실행(run) 상태. 재개 단위는 step: retrieve → section:<key> × N → finalize."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from .document import Chunk
from .gap import OverlapAlert
from .table_fact import TableFact

# running(생성) → v1 → draft_reviewing(Argon 1차) → drafted(v2) → editing → final_reviewing
# → final_reviewed → finalized (domain/rules/review_flow.py, ADR 0011).
# 옛 이름 done·reviewing·reviewed 는 읽을 때 변환한다.
RunStatus = Literal[
    "queued",
    "running",
    "interrupted",
    "failed",
    "invalid",
    "draft_reviewing",
    "drafted",
    "editing",
    "final_reviewing",
    "final_reviewed",
    "finalized",
    # 옛 run 파일에만 남아 있는 이름 (normalize 로 변환)
    "done",
    "reviewing",
    "reviewed",
]
StepStatus = Literal["pending", "done", "error", "skipped"]

ACTIVE: frozenset[str] = frozenset(
    {"queued", "running", "draft_reviewing", "final_reviewing", "reviewing"}
)
RESUMABLE: frozenset[str] = frozenset({"interrupted"})
# 생성이 끝난 상태 (확정·검토·편집 가능). 검토 중은 생성은 끝났지만 쓰기 작업 중이다
FINISHED: frozenset[str] = frozenset(
    {
        "invalid",
        "failed",
        "draft_reviewing",
        "drafted",
        "editing",
        "final_reviewing",
        "final_reviewed",
        "finalized",
        "done",
        "reviewing",
        "reviewed",
    }
)

RETRIEVE = "retrieve"
OUTLINE = "outline"  # 섹션 설계도 (pipeline.outline — [Q] Q2)
FINALIZE = "finalize"  # 규칙 검사·자동 정리 → v1 저장
DRAFT_REVIEW = "draft_review"  # Argon 1차 검토 → 검증 통과분 자동 반영 → v2
FIGURES = "figures"  # [G] 그림 명세·밑그림·Nano Banana Pro → v1 에 그림 목록 (검토 전)
SECTION_PREFIX = "section:"

_RUN_ID = re.compile(r"^\d{14}-[0-9a-f]{8}$")


def is_valid_run_id(value: object) -> bool:
    """경로에 쓰이므로 형식이 정확할 때만 True (MCP·CLI 입력의 경로 조작 차단)."""
    return isinstance(value, str) and bool(_RUN_ID.match(value))


def section_step(key: str) -> str:
    return f"{SECTION_PREFIX}{key}"


def plan_steps(
    section_keys: list[str],
    *,
    outline: bool = False,
    draft_review: bool = True,
    figures: bool = False,
) -> list[str]:
    """③ 파이프라인 단계 — 켜고 끄는 단계(pipeline.yaml)만 계획에 들어간다."""
    steps = [RETRIEVE]
    if outline:
        steps.append(OUTLINE)
    steps.extend(section_step(k) for k in section_keys)
    steps.append(FINALIZE)
    if figures:
        steps.append(FIGURES)
    if draft_review:
        steps.append(DRAFT_REVIEW)
    return steps


class StepRecord(BaseModel):
    name: str
    status: StepStatus = "pending"
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None  # 예외 클래스명만 (메시지·경로 금지)
    sentences: int = 0
    dropped: int = 0
    evidence: list[str] = Field(default_factory=list)
    prompt_hash: str | None = None
    parse: str | None = None  # section 만: ok | fence | json | schema (rules/llm_output.py)
    raw_chars: int | None = None  # section 만: LLM 원본 응답 길이 (원문은 저장하지 않음)
    retries: int = 0  # section 만: 형식 교정 재요청 횟수
    fallback: str | None = None  # section 만: 대체 작성이면 "provider/model" (ADR 0027)


class FailedSection(BaseModel):
    """로컬 작성이 실패해 빈칸으로 남긴 섹션 (rules/draft_failures.py). 원문 없음."""

    key: str
    reason: str  # fence | json | schema | choices_only | empty | dropped


class RunState(BaseModel):
    run_id: str
    user: str
    status: RunStatus = "queued"
    steps: list[StepRecord]
    # LintProblem.model_dump() — sentence 는 int | None
    problems: list[dict[str, Any]] = Field(default_factory=list)
    model: str | None = None
    template: str | None = None  # 생성 때의 양식 id. None 이면 양식 개정 전 run (재개 불가)
    created_at: str
    updated_at: str
    # [5] 검토·버전. draft_version 0 = 아직 버전 파일이 없는 예전 run (조회 때 v1 로 본다)
    draft_version: int = 0
    review_rounds: int = 0  # 완료(done)된 검토 차수. 건너뜀은 세지 않는다
    review_skipped: bool = False  # 검토 LLM 을 쓸 수 없어 건너뛴 적이 있다
    review_error: str | None = None  # 마지막 검토 실패 클래스명 (메시지 금지)
    review_model: str | None = None  # 검토에 쓴 provider/model (manifest 용)
    review_from: str | None = None  # 검토 시작 전 상태 (실패하면 여기로 돌아간다)
    finalized_at: str | None = None
    # ③ 1차 검토(draft_review)를 건너뛴 이유 (no_review_llm | failed). None 이면 돌았거나 아직
    draft_review_skipped: str | None = None
    # ⑤ 최종 검토 — 완료 횟수(다시 받기 포함), 마지막으로 검토한 버전, 그 뒤 바뀐 문장 수(stale)
    final_reviews: int = 0
    final_reviewed_version: int | None = None
    stale_edits: int = 0
    # 기능 2 차별화 제안의 외부 전송 기록 — DifferentiationProposal.transfer() (본문 없음)
    differentiation: dict[str, Any] | None = None
    # 차별화 과제 추천 전송 기록(RecommendationResult.transfer()) + 고른 추천 index. manifest 에만
    recommendations: dict[str, Any] | None = None
    # 자료 범위 — public 이면 검색·근거에서 visibility=internal 을 뺀다 (공용 계정, 레인 A)
    scope: Literal["all", "public"] = "all"
    # 빈 초안 금지(ADR 0027): 로컬 작성이 실패해 빈칸으로 둔 섹션·사유. 다시 생성·수정으로
    # 채우면 뺀다
    failed_sections: list[FailedSection] = Field(default_factory=list)
    # 대체 작성(ADR 0027) 전송 기록 — [{key, reason, provider, model, public_doc_ids,
    # internal_doc_ids, calls}]. 본문 없음. manifest 에 그대로 간다
    fallback_sections: list[dict[str, Any]] = Field(default_factory=list)
    # [G] 그림 요약(manifest·목록용, 본문 없음): id·kind·section·renderer·model·calls·included·
    # confirmed·placement·error. 현재 버전의 그림 목록에서 갱신한다
    figures: list[dict[str, Any]] = Field(default_factory=list)
    # [11] 마지막 분석 기법 추천 결과 (TechniqueOutcome.model_dump(): status·reason·picks·dropped·
    # model·at). 빈 추천도 사유를 남긴다. None 이면 돌지 않았다·예전 run
    figure_techniques: dict[str, Any] | None = None
    # [3] Argon 먼저 작성(ADR 0032) — 이 run 의 섹션 작성자(compose.writer). 예전 run 은 local
    writer: Literal["gemini", "local"] = "local"
    # 섹션별 작성 기록 {key: {provider, model, local_fallback, reason, public_doc_ids,
    # internal_doc_ids, calls}} (domain/rules/writer.py). 본문 없음
    writers: dict[str, dict[str, Any]] = Field(default_factory=dict)
    # 로컬 근거 대조(compose.local_check) 결과 {enabled, mismatches, sentences, checked_sections,
    # skipped_sections, mismatch_hashes}. None 이면 돌지 않았다
    local_check: dict[str, Any] | None = None
    # [4] 실시간 자료 검색 요약(ADR 0031) — LiveSearchSummary.payload() (상태·키워드·자료원별 건수,
    # 본문 없음). None 이면 꺼짐·예전 run. live_doc_ids 는 이 run 의 실시간 결과 doc_id (배지용)
    live_search: dict[str, Any] | None = None
    live_doc_ids: list[str] = Field(default_factory=list)
    # 항목 12 HWPX 서식 점검 — 마지막 마무리 때 고친 단락 수(종류별)·남은 불일치·단계별 단락 수.
    # 건수만 (본문 없음). manifest 에 그대로 간다
    hwpx_format: dict[str, Any] | None = None
    # 현황 사진(ADR 0086) — 요약만: {"groups", "photos"} 건수, 본문 표시 정리 건수,
    # HWPX 배치(PhotoPlacement.model_dump — 번호·유형·장수·mm·배율). 설명·사진 id 없음
    photos: dict[str, int] | None = None
    photo_refs: dict[str, int] | None = None
    photo_placements: list[dict[str, Any]] = Field(default_factory=list)
    # 그림 백그라운드 작업(ADR 0045) — 읽을 때 작업 파일(figures_job.json)에서 채운다
    # (저장값은 참고).
    # None = 그림 단계 없음·예전 run. figure_slots 는 카드 자리(FigureSlot.model_dump, 본문 없음)
    figures_status: Literal["pending", "drawing", "done", "failed"] | None = None
    figure_slots: list[dict[str, Any]] = Field(default_factory=list)
    # 제출 → 초안 글 보임(drafted), 제출 → 그림 모두 끝남 (초). 측정·manifest 용
    draft_visible_seconds: float | None = None
    figures_done_seconds: float | None = None

    def step(self, name: str) -> StepRecord:
        found = next((s for s in self.steps if s.name == name), None)
        if found is None:
            raise KeyError(name)
        return found

    @property
    def section_keys(self) -> list[str]:
        """이 run 이 계획한 섹션 순서. 양식이 바뀐 뒤에도 예전 run 은 자기 순서로 보인다."""
        n = len(SECTION_PREFIX)
        return [s.name[n:] for s in self.steps if s.name.startswith(SECTION_PREFIX)]

    @property
    def progress(self) -> tuple[int, int]:
        return sum(1 for s in self.steps if s.status in ("done", "skipped")), len(self.steps)

    @property
    def stale(self) -> bool:
        """최종 검토 이후 저장된 수정이 있다 (다시 받기는 선택)."""
        return self.final_reviewed_version is not None and self.stale_edits > 0


class RetrievalSnapshot(BaseModel):
    """retrieve 단계 결과. 재개 시 다시 검색하지 않고 이 집합으로만 근거를 검증한다.

    overlap: 같은 단계에서 계산한 유사과제 판정 (5. 특이사항). 그 doc_id 도 근거로 인용할 수 있다.
    """

    query_hash: str
    chunks: list[Chunk]
    overlap: list[OverlapAlert] = Field(default_factory=list)
    overlap_checked: bool = False  # False 면 유사과제 판정을 하지 않은 것 ("없음"과 구분)
    # Q3 섹션별 맞춤 검색 결과 — 섹션 키 → 그 섹션이 쓸 chunk_id (chunks 안). 비면 기본 집합
    section_chunks: dict[str, list[str]] = Field(default_factory=dict)
    # 섹션별 검색이 더한 chunk_id — 섹션 검색이 없는 섹션(제목·선택형)은 이것을 빼고 기본 집합만
    # (전부 주면 프롬프트가 3배로 커져 7B 가 JSON 을 못 지킨다, 2026-10-27 측정 3단계)
    section_added: list[str] = Field(default_factory=list)
    # Q4 채택 과제 본보기 — 구성·문체 참고용(인용 금지). {doc_id, status, sections: {key: [문장]}}
    exemplars: list[dict[str, Any]] = Field(default_factory=list)
    # 근거 구성 규칙(retrieval_mix)용 doc_id → doc_type. 비면 규칙을 적용하지 않는다(옛 스냅샷)
    doc_types: dict[str, str] = Field(default_factory=dict)
    # retrieve 시점에 한 건도 적재되지 않았던 자료원. None = 확인하지 않음 (이전 스냅샷)
    uncollected: list[str] | None = None
    # 관련도 하한(domain/rules/relevance.py)에 걸려 근거에서 뺀 청크 id → 이유. 이전 스냅샷은 빈 값
    dropped_chunks: dict[str, str] = Field(default_factory=dict)
    # U5 제안자가 브리핑에서 고른 우선 근거(doc_id·chunk_id, 검색 집합 안의 것만). 섹션 검색이
    # 있으면 이 id 의 청크를 앞세운다. 이전 스냅샷은 빈 값
    priority_ids: list[str] = Field(default_factory=list)
    # P2-8 표 사실 — 검색 집합 문서의 (항목·연도·단위·값). 수치 lint 가 인용 문서의 표 칸을 근거로
    # 인정하는 데 쓴다. 저장소가 사실을 모르면(옛 스냅샷·fake) 빈 값 = 종전 동작
    facts: dict[str, list[TableFact]] = Field(default_factory=dict)
    # 2-가-(1) 정책적 중요도 — 제안자가 고른 작성안의 인용 구간 중 저장소 원문 대조를 통과한
    # chunk_id
    # (domain/rules/policy_cards.verify_sources). 그 섹션의 근거로만 쓴다. 이전 스냅샷은 빈 값
    policy_ids: list[str] = Field(default_factory=list)

    @classmethod
    def of(
        cls, query: str, chunks: list[Chunk], overlap: list[OverlapAlert] | None = None
    ) -> RetrievalSnapshot:
        return cls(
            query_hash=hashlib.sha256(query.encode()).hexdigest(),
            chunks=chunks,
            overlap=list(overlap or []),
            overlap_checked=overlap is not None,
        )

    @property
    def scope(self) -> dict[str, int]:
        """검토 범위 — 스냅샷에 들어간 자료원별 문서 수 (검색 청크 + 유사과제 판정 문서)."""
        doc_ids = {c.doc_id for c in self.chunks} | {a.doc_id for a in self.overlap}
        out: dict[str, int] = {}
        for doc_id in doc_ids:
            source = doc_id.split(":", 1)[0]
            out[source] = out.get(source, 0) + 1
        return out

    @property
    def retrieved_ids(self) -> set[str]:
        return (
            {c.chunk_id for c in self.chunks}
            | {c.doc_id for c in self.chunks}
            | {a.doc_id for a in self.overlap}
        )

    def chunks_for(self, key: str) -> list[Chunk]:
        """섹션이 쓸 근거 — 섹션별 검색 결과가 있으면 그것(+ 유사과제 보탬 청크), 없으면 전체."""
        ids = self.section_chunks.get(key)
        if not ids:
            added = set(self.section_added)
            return [c for c in self.chunks if c.chunk_id not in added]
        wanted = set(ids)
        return [c for c in self.chunks if c.chunk_id in wanted or c.chunk_id.endswith("#overlap")]
