"""② 관련 연구에 재순위 점수·겹친 핵심어를 붙인다 (ADR 0083). 판정 후보·순서는 그대로."""

from __future__ import annotations

from rra.application.usecases.precheck_overlap import PrecheckOverlap
from rra.domain.models import Document, ProposalRequest
from rra.domain.rules.keywords import KeywordRule
from rra.domain.rules.overlap import RerankRule
from rra.domain.rules.overlap_candidates import OverlapCandidateRule, SourceMember
from tests.fakes import InMemoryRepository

LONG = " 현장 조사와 분석을 수행하고 결과를 정리하였다." * 8
CORE = ["비둘기 유입", "조류 퇴치"]


def req() -> ProposalRequest:
    return ProposalRequest(
        title_hint="역사 내 비둘기 유입 관리",
        current_state="승강장에 비둘기가 들어와 위생 민원이 반복됨",
        root_cause="유입 경로를 알지 못함",
        limitation="임시 그물은 효과가 오래가지 않음",
        goal="비둘기 유입 경로를 감지하고 조류 퇴치 설비 기준을 마련함",
    )


def doc(doc_id: str, doc_type: str, title: str, abstract: str) -> Document:
    return Document(
        doc_id=doc_id,
        source=doc_id.split(":")[0],
        doc_type=doc_type,
        title=title,
        abstract=abstract + LONG,
        text_basis="abstract",
    )


def rule() -> OverlapCandidateRule:
    return OverlapCandidateRule(
        project=(SourceMember(source="ntis", doc_types=("rnd_project",)),),
        research=(SourceMember(source="scienceon"), SourceMember(source="kipris_kr")),
        research_k=5,
    )


class Scorer:
    """제목에 든 낱말로 점수를 준다 — 재순위 모델 대역. 부른 묶음을 적어 둔다."""

    def __init__(self, scores: dict[str, float], *, fail_research: bool = False):
        self.scores, self.fail_research = scores, fail_research
        self.batches: list[list[str]] = []

    async def score_documents(self, query, docs):
        ids = [d.doc_id for d, _ in docs]
        self.batches.append(ids)
        if self.fail_research and all(not i.startswith("ntis:") for i in ids):
            raise RuntimeError("model")
        return [self.scores.get(i, 0.0) for i in ids]


def repo_with_docs() -> InMemoryRepository:
    repo = InMemoryRepository()
    repo.similar = [
        (doc("scienceon:1", "paper", "빌딩 수요관리 연구", "수요관리를 다룬다."), 0.90),
        (doc("kipris_kr:2", "patent", "비둘기 유입 조류 퇴치 장치", "비둘기 유입을 막는다."), 0.89),
        (doc("ntis:p1", "rnd_project", "비둘기 유입 감지 과제", "비둘기 유입을 감지한다."), 0.88),
    ]
    return repo


def pre(scorer, **kw) -> PrecheckOverlap:
    return PrecheckOverlap(
        repo_with_docs(),
        keywords=KeywordRule(),
        reranker=scorer,
        candidates=rule(),
        rerank=RerankRule(),
        **kw,
    )


async def test_research_rows_get_scores_keywords_and_fold_marks():
    scorer = Scorer({"scienceon:1": 0.01, "kipris_kr:2": 0.6, "ntis:p1": 0.7})
    result = await pre(scorer).rule_stage(req(), core_keywords=CORE)
    rows = {r.doc_id: r for r in result.related_research}
    assert list(rows) == ["scienceon:1", "kipris_kr:2"]  # 유사도 순 그대로
    assert (rows["scienceon:1"].weak, rows["kipris_kr:2"].weak) == (True, False)
    assert rows["scienceon:1"].rerank_score == 0.01 and rows["scienceon:1"].keywords == []
    assert "비둘기" in rows["kipris_kr:2"].keywords and rows["kipris_kr:2"].match
    # 판정 후보 묶음에는 관련 연구가 섞이지 않는다 — 따로 한 번 더 부른다
    assert sorted(scorer.batches) == [["ntis:p1"], ["scienceon:1", "kipris_kr:2"]]
    assert [a.doc_id for a in result.alerts] == ["ntis:p1"]


async def test_the_project_table_is_the_same_with_or_without_research_marks():
    scores = {"scienceon:1": 0.01, "kipris_kr:2": 0.6, "ntis:p1": 0.7}
    with_marks = await pre(Scorer(scores)).rule_stage(req(), core_keywords=CORE)
    without = await pre(Scorer(scores)).rule_stage(req(), core_keywords=CORE, research=False)
    assert [a.model_dump() for a in with_marks.alerts] == [a.model_dump() for a in without.alerts]
    assert without.related_research == []


async def test_a_failed_research_scoring_leaves_the_rows_unfolded():
    scorer = Scorer({"ntis:p1": 0.7}, fail_research=True)
    result = await pre(scorer).rule_stage(req(), core_keywords=CORE)
    assert [r.weak for r in result.related_research] == [False, False]
    assert [r.rerank_score for r in result.related_research] == [None, None]
    assert [a.doc_id for a in result.alerts] == ["ntis:p1"]


async def test_the_reference_rank_search_does_not_score_again():
    scorer = Scorer({})
    rows = await pre(scorer).search_research(req())
    assert [r.doc_id for r in rows] == ["scienceon:1", "kipris_kr:2"] and scorer.batches == []
