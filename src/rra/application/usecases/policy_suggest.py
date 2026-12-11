"""정책 근거 추천 (`rra policy-suggest`, POST /v1/ideas/policy-suggestions).

① 입력(5슬롯 + 있으면 policy_basis)으로 저장소를 정책 자료원만 검색(hybrid_search sources 필터)하고,
정책 문서의 청크에서 문구를 고른다. 자료원·자료 종류·관련도는 정책적 중요도 작성안(policy_cards)과
같은 규칙(domain/rules/policy_cards.policy_passage, doc_category.is_policy_basis — 2026-10-28 레인
B,
ADR 0040): 국토부 계획·공사 경영목표·전략·감사 지적·정부 R&D 공고만, 사전정보공표 연구용역(사내
발주)·
행정 공시·사업 현황은 빠진다. LLM 을 쓰지 않는다. 결과는 제안서에 자동으로 들어가지 않는다
— 제안자가 고른 것만 apply_policy_suggestion 으로 policy_basis 에 붙는다.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence

from rra.application.ports import DocumentRepository
from rra.application.ports.reranker import TextScorerPort
from rra.domain.models import MAX_SUGGESTIONS, Chunk, Document, PolicySuggestion, ProposalRequest
from rra.domain.rules.keywords import KeywordRule
from rra.domain.rules.policy_cards import CARD_SOURCES, SOURCE_DIRECTION, policy_passage
from rra.domain.rules.policy_phrases import (
    Passage,
    RelevanceRule,
    grade,
    publication_year,
    score_query,
)

logger = logging.getLogger("rra.policy_suggest")

POLICY_SOURCES = list(CARD_SOURCES)  # 작성안과 같은 자료원 (rnd_notice: 공고문도 후보, P2-7)
# 갈래 → 자료원 (정부 계획: 국토부·정부 R&D 공고 / 공사 전략: 공사 홈페이지 / 감사: 감사원·기재부)
DIRECTION_SOURCES: dict[str, list[str]] = {}
for _source in POLICY_SOURCES:
    DIRECTION_SOURCES.setdefault(SOURCE_DIRECTION.get(_source, "company"), []).append(_source)


def direction_of(s: PolicySuggestion) -> str:
    """문구가 속한 갈래 — doc_id 앞의 자료원 이름으로."""
    return SOURCE_DIRECTION.get(s.doc_id.split(":", 1)[0], "company")


class PolicySuggest:
    def __init__(
        self,
        repo: DocumentRepository,
        *,
        k: int = MAX_SUGGESTIONS,
        search_multiplier: int = 6,
        keywords: KeywordRule | None = None,
        scorer: TextScorerPort | None = None,
        relevance: RelevanceRule | None = None,
        min_per_direction: Mapping[str, int] | None = None,
    ):
        self.repo = repo
        self.k = k
        self.search_multiplier = search_multiplier
        self.keywords = keywords or KeywordRule()
        # 문구 관련도 점수(재순위 모델). 없으면 등급 없이 종전 순위 — 화면은 미리 체크하지 않는다
        self.scorer = scorer
        self.relevance = relevance or RelevanceRule()
        # 갈래(정부 계획·공사 전략·감사)별 최소 보장 건수 (config/policy_suggest.yaml)
        self.min_per_direction = dict(min_per_direction or {})

    async def __call__(
        self, req: ProposalRequest, *, exclude_docs: Sequence[str] = ()
    ) -> list[PolicySuggestion]:
        """exclude_docs: 팝업 [다시 받기] 때 이미 본 문서 — 그 문서는 다시 내지 않는다.

        돌려주는 목록: 관련 있는 문구(strong·related, 최대 k) 뒤에 참고 문구(weak). 맞는 문구가
        없으면 strong·related 가 하나도 없다 — 화면은 "맞는 정책 근거를 찾지 못했습니다"."""
        skip = set(exclude_docs)
        query = " ".join(p for p in (req.search_text(), req.policy_basis) if p)
        docs: dict[str, Document | None] = {}
        found: list[PolicySuggestion] = []
        # 갈래마다 따로 찾는다 — 한 번에 찾으면 조각이 많은 자료원이 후보를 다 차지한다
        for sources in DIRECTION_SOURCES.values():
            chunks = await self.repo.hybrid_search(
                [query], k=self.k * self.search_multiplier, sources=sources
            )
            for chunk in chunks:
                if chunk.doc_id in skip:
                    continue
                if chunk.doc_id not in docs:
                    docs[chunk.doc_id] = await self.repo.get_document(chunk.doc_id)
                doc = docs[chunk.doc_id]
                passage = policy_passage(doc, chunk.text, chunk.similarity, query, self.keywords)
                if passage is None or doc is None:
                    continue
                found.append(self._suggestion(doc, chunk, passage))
        return grade(
            found,
            await self._scores(req, found),
            self.relevance,
            k=self.k,
            direction=direction_of,
            minimum=self.min_per_direction,
        )

    async def _scores(
        self, req: ProposalRequest, found: list[PolicySuggestion]
    ) -> list[float] | None:
        """문구마다 관련도 점수. 모델이 없거나 실패하면 None(종전 순위로 돌아간다)."""
        if self.scorer is None or not found:
            return None
        try:
            scores = await self.scorer.score_texts(score_query(req), [s.quote for s in found])
        except Exception as exc:  # 모델 적재·추론 실패가 추천 전체를 막지 않는다
            logger.warning("policy_suggest.score_failed err=%s", type(exc).__name__)
            return None
        return list(scores) if len(scores) == len(found) else None

    def _suggestion(self, doc: Document, chunk: Chunk, passage: Passage) -> PolicySuggestion:
        page = chunk.heading or (
            f"{doc.raw['pages']}쪽 문서" if isinstance(doc.raw.get("pages"), int) else None
        )
        return PolicySuggestion(
            doc_id=doc.doc_id,
            title=doc.title,
            year=publication_year(doc),
            page=page[:120] if page else None,
            quote=passage.quote,
            url=doc.url,
            menu_path=str(doc.raw.get("menu_path") or "")[:200] or None,
            keywords=passage.hits,
            similarity=chunk.similarity,
            complete=passage.complete,
        )
