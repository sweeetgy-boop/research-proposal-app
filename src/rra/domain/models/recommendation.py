"""차별화 과제 추천 — 유사과제 확인 직후, 기존 과제와 차별성을 갖는 과제 0~5건 (ADR 0012).

LLM 출력을 검증한 뒤의 값만 이 모델에 들어온다. 본문은 비신뢰 텍스트(외부 LLM 출력)이고,
run 에는 `RecommendationResult.transfer()`(doc_id·개수만)가 manifest 에, 전체는
runs/<user>/<run_id>/recommendations.json 에 남는다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .gap import OverlapAlert
from .novel import (
    Analogy,
    AnalogyReport,
    NovelRecommendation,
    NoveltyCoverage,
    RecommendMode,
)

MAX_RECOMMENDATIONS = 5  # 한 번에 받는 과제안 상한
# [차별화 과제안 더 만들기] 로 쌓이는 전체 상한 (2026-10-28 밤 레인 A, ADR 0039)
MAX_TOTAL_RECOMMENDATIONS = 15
MAX_REASONS = 3
MAX_REC_CHARS = 600
MAX_TITLE_CHARS = 200


class RecommendationRef(BaseModel):
    """카드의 "근거 과제·자료" 한 건 — 화면은 제목 + 자료원 이름만 보인다(내부 번호 없음)."""

    doc_id: str
    title: str  # 수집 문서 제목 (비신뢰)
    source: str = ""


class ProjectRecommendation(BaseModel):
    """추천 과제 하나 (검증 통과분)."""

    title: str = Field(min_length=1, max_length=MAX_TITLE_CHARS)  # 가제
    summary: str = Field(min_length=1, max_length=MAX_REC_CHARS)  # 한두 문장
    # 기존 과제 대비 핵심 차별점
    differentiation: str = Field(min_length=1, max_length=MAX_REC_CHARS)
    # 어떤 과제와 무엇이 다른지. 근거 검사에 걸린 이유만 빠질 수 있어 0개도 허용 (2026-10-28)
    reasons: list[str] = Field(default_factory=list, max_length=MAX_REASONS)
    # ② 차별화 과제안 카드 (2026-10-28 레인 A): 연구목표·연구방법·적용범위. 옛 추천(없음)은 빈 값
    goal: str = Field(default="", max_length=MAX_REC_CHARS)
    method: str = Field(default="", max_length=MAX_REC_CHARS)
    scope: str = Field(default="", max_length=MAX_REC_CHARS)
    build_on: str = Field(default="", max_length=MAX_REC_CHARS)  # 이어받을 기존 성과
    risks: str = Field(default="", max_length=MAX_REC_CHARS)  # 예상 위험·확인할 점
    compared_with: list[str] = Field(default_factory=list)  # 비교한 기존 과제 doc_id (precheck 안)
    evidence: list[str] = Field(default_factory=list)  # 근거 doc_id (검색·precheck 안)
    # 자기 중복 검사(추천 글로 precheck)에서 원래 아이디어보다 가깝게 차단된 기존 과제 doc_id.
    # recommend.self_overlap=warn 이면 카드에 경고로 보이고(사람이 판단), exclude 면 추천에서 뺀다
    overlap_warning: list[str] = Field(default_factory=list)
    # ── 카드 겹침 재판정 (2026-10-28 밤 레인 A, ADR 0039) — ② 판정과 같은 기준
    # (reranker ≥ 0.5 + 핵심 키워드 + Argon 같음 판정).
    # overlap_warning 은 "같다" 로 판정된 가까운 과제 1~2건 ──
    overlap_titles: list[str] = Field(default_factory=list)  # 그 과제 제목 (비신뢰)
    overlap_reason: str = Field(default="", max_length=MAX_REC_CHARS)  # 판정의 한 줄 겹치는 점
    overlap_by: str | None = (
        None  # argon | local | rule(AI 확인 실패 — 규칙 기준) | None(확인 안 함)
    )
    regenerated: bool = False  # 겹쳐서 겹치는 부분을 피하라는 지시로 한 번 다시 받은 안
    # 이 안을 고른 입력으로 생성 요청을 하면 확인이 필요한 기존 과제(생성 게이트와 같은 판정,
    # ADR 0076) 제목 1~2건 (비신뢰). 비어 있으면 그런 과제가 없다 — 화면은 "기존 ○○ 과제와 일부
    # 겹침" 으로 보인다
    gate_titles: list[str] = Field(default_factory=list)
    closeness: float | None = None  # 가장 가까운 기존 과제와의 가까움(정렬용, 낮을수록 다름)
    difference: str | None = None  # 차별성 판단: high | mid | low (판단 — 화면에 "판단" 표시)
    refs: list[RecommendationRef] = Field(default_factory=list)  # 근거 과제·자료 (제목·자료원)
    added: bool = False  # [더 만들기] 로 보탠 안

    def self_check_text(self) -> str:
        """자기 중복 검사(precheck)에 넣는 글 — 가제·요약·차별점."""
        return " ".join(t for t in (self.title, self.summary, self.differentiation) if t)


class RecommendationResult(BaseModel):
    """추천 결과 + 외부 전송 범위. recommendations 가 비면 no_recommendation_reason 이 있다."""

    recommendations: list[ProjectRecommendation] = Field(
        default_factory=list, max_length=MAX_TOTAL_RECOMMENDATIONS
    )
    no_recommendation_reason: str | None = Field(default=None, max_length=MAX_REC_CHARS)
    discarded: list[dict[str, str]] = Field(default_factory=list)  # {title, reason}
    provider: str | None = None
    model: str | None = None
    fallback_local: bool = False  # recommend 단계 키가 없어 로컬(compose) 모델로 돌림
    public_doc_ids: list[str] = Field(default_factory=list)
    internal_doc_ids: list[str] = Field(default_factory=list)
    excluded_doc_ids: list[str] = Field(default_factory=list)  # include_internal=false 로 뺀 것
    calls: int = 0  # 외부 LLM 호출 수 (자기 중복 검사는 로컬이라 세지 않는다)
    skipped_reason: str | None = None  # no_alerts_or_evidence | no_documents | parse_failed
    regenerated: bool = False  # 검증 뒤 2건 미만이라 제외 사유를 주고 한 번 다시 받았다
    similar_doc_ids: list[str] = Field(default_factory=list)  # [유사함] 으로 고른 과제 (입력 범위)
    overlap_checked: bool = False  # 카드 겹침 재판정을 했다 (ADR 0039)
    overlap_regenerated: int = 0  # 겹쳐서 다시 받은 카드 수
    overlap_found: int = 0  # 처음 확인에서 "같다" 로 겹친 카드 수 (측정용)
    # ADR 0053 — 유사함 0건 + 추천 0건이면 '새 영역' 지시로 1회 다시 받았다
    retry_used: bool = False
    # 추천 0건일 때 화면 안내: "reference" = ② 관련 연구에서 참고 논문을 고르면 다시 만들 수 있음
    hint: Literal["reference"] | None = None
    reference_doc_ids: list[str] = Field(default_factory=list)  # 입력으로 쓴 참고 논문 doc_id
    # ── 새 과제 추천 갈래 (ADR 0057, docs/contracts/novel-recommend.md) ──
    # differentiate = 종전 차별화 과제안(recommendations), novel = 새 과제안(novel)
    mode: RecommendMode = "differentiate"
    coverage: NoveltyCoverage | None = None  # novel 일 때 새로움 확인 범위
    analogies: list[Analogy] = Field(default_factory=list)  # novel 일 때 다른 분야 사례 (최대 5)
    novel: list[NovelRecommendation] = Field(default_factory=list)  # novel 일 때 새 과제안 (최대 3)
    # 유추 검색 보고(문제 정의 카드 경로에서만, ADR 0065) — 검색 범위·자른 수·'관련 선행 자료' 여부
    analogy_report: AnalogyReport | None = None
    # 새로움 확인에서 유사 과제가 새로 걸려 novel 을 취소하고 differentiate 로 되돌렸다
    novelty_reverted: bool = False
    # 그때 새로 걸린 행 — ② 표에 더한다 (진입점이 알림 목록에 합친다)
    novelty_alerts: list[OverlapAlert] = Field(default_factory=list)

    def transfer(self) -> dict[str, object]:
        """manifest 에 남기는 전송 기록 (본문 없음). differentiate 는 종전 칸 그대로,
        novel·되돌림이면 갈래 칸을 더한다 (ADR 0057)."""
        out: dict[str, object] = {
            "provider": self.provider,
            "model": self.model,
            "fallback_local": self.fallback_local,
            "public_doc_ids": list(self.public_doc_ids),
            "internal_doc_ids": list(self.internal_doc_ids),
            "excluded_doc_ids": list(self.excluded_doc_ids),
            "calls": self.calls,
            "recommendations": len(self.recommendations),
            "discarded": len(self.discarded),
            "skipped_reason": self.skipped_reason,
            "regenerated": self.regenerated,
        }
        if self.mode == "novel" or self.novelty_reverted:
            out.update(
                {
                    "mode": self.mode,
                    "analogies": len(self.analogies),
                    "novel": len(self.novel),
                    "novelty_reverted": self.novelty_reverted,
                }
            )
        return out


class RecommendationPreview(BaseModel):
    """추천 하나를 제안자 입력에 반영한 '수정 전 미리보기'.

    사용자가 고쳐 확정한 입력으로 초안을 만든다.
    """

    index: int
    title_hint: str
    goal: str
    differentiation: str
    changed: list[str]  # 바뀐 입력 칸 이름
