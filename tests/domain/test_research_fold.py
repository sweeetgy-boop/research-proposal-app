"""② 관련 연구 접기·행별 이유 (ADR 0083) — 유사과제 표(ADR 0081)와 같은 규칙.

관련 연구는 판정이 아니다 — 순서·건수는 그대로이고 표시 범위와 이유만 붙는다."""

from __future__ import annotations

from rra.domain.models import Document
from rra.domain.models.gap import RelatedResearch
from rra.domain.rules.keywords import KeywordRule
from rra.domain.rules.overlap import RerankRule, is_weak, mark_research
from rra.domain.rules.precheck_levels import WHY_NO_KEYWORDS, research_view
from rra.entrypoints.views import related_research_payload

RULE = KeywordRule()
RERANK = RerankRule()
CORE = ["비둘기 유입", "조류 퇴치"]
LONG = " 현장 조사와 분석을 수행하고 결과를 정리하였다." * 8


def doc(doc_id: str, title: str, abstract: str = "", **raw) -> Document:
    return Document(
        doc_id=doc_id,
        source=doc_id.split(":")[0],
        doc_type="paper",
        title=title,
        abstract=abstract or None,
        text_basis="abstract",
        raw=raw,
    )


def rows_of(docs: list[Document]) -> list[RelatedResearch]:
    return [
        RelatedResearch(
            doc_id=d.doc_id,
            title=d.title,
            source=d.source,
            doc_type=d.doc_type,
            similarity=0.9 - i * 0.01,
        )
        for i, d in enumerate(docs)
    ]


def marked(docs, scores, core=CORE):
    return mark_research(
        rows_of(docs),
        {d.doc_id: d for d in docs},
        query="역사 비둘기 유입 관리",
        keywords=RULE,
        core_keywords=core,
        scores=scores,
        rerank=RERANK if scores is not None else None,
    )


def test_research_rows_fold_by_the_same_rule_as_the_project_table():
    docs = [
        # 점수 0.01·겹친 0 → 접음 / 0.01·겹친 1 → 접음 / 0.01·겹친 여럿 → 보임 / 0.2·겹친 0 → 보임
        doc("scienceon:1", "빌딩 수요관리 연구", "수요관리를 다룬다." + LONG),
        doc("scienceon:2", "비둘기 서식 조사", "비둘기 개체 수를 센다." + LONG),
        doc("kipris_kr:3", "비둘기 유입 조류 퇴치 장치", "비둘기 유입을 막는다." + LONG),
        doc("scienceon:4", "역사 환경 관리 기술", "역사 환경을 관리한다." + LONG),
    ]
    scores = {"scienceon:1": 0.01, "scienceon:2": 0.01, "kipris_kr:3": 0.01, "scienceon:4": 0.2}
    got = marked(docs, scores)
    assert [r.doc_id for r in got] == [d.doc_id for d in docs]  # 순서·건수는 그대로
    assert [r.weak for r in got] == [True, True, False, False]
    assert (got[0].keywords, got[1].keywords) == ([], ["비둘기"])
    assert set(got[2].keywords) >= {"비둘기", "퇴치"}
    assert got[2].match.startswith("비둘기 유입을 막는다")
    assert got[0].rerank_score == 0.01 and got[3].rerank_score == 0.2
    # 표의 규칙과 같은 함수다
    assert is_weak(0.01, 1, False, RERANK) and not is_weak(0.01, 2, False, RERANK)
    assert not is_weak(0.2, 0, False, RERANK)


def test_title_only_records_stay_with_a_single_shared_keyword():
    docs = [doc("ntis:1", "비둘기 서식 조사"), doc("ntis:2", "전차선 검측")]
    got = marked(docs, {"ntis:1": 0.01, "ntis:2": 0.01})
    assert [(r.thin, r.weak) for r in got] == [(True, False), (True, True)]


def test_nothing_folds_without_a_reranker_score():
    docs = [doc("scienceon:1", "빌딩 수요관리 연구", "수요관리를 다룬다." + LONG)]
    (row,) = marked(docs, None)
    assert row.weak is False and row.rerank_score is None
    assert research_view(row)["fold"] is False and research_view(row)["relevance"] is None


def test_widened_documents_are_marked_and_missing_documents_are_left_alone():
    docs = [doc("ntis:1", "조류 퇴치 장치", "조류 퇴치를 다룬다." + LONG, live_widened=True)]
    rows = [*rows_of(docs), rows_of([doc("ntis:9", "사라진 자료")])[0]]
    got = mark_research(
        rows, {"ntis:1": docs[0]}, query="비둘기", keywords=RULE, core_keywords=CORE
    )
    assert got[0].widened is True and got[1] == rows[1]


def test_view_gives_reason_and_keeps_picked_rows_unfolded():
    docs = [
        doc("scienceon:1", "빌딩 수요관리 연구", "수요관리를 다룬다." + LONG),
        doc("kipris_kr:2", "비둘기 유입 조류 퇴치 장치", "비둘기 유입을 막는다." + LONG),
    ]
    low, good = marked(docs, {"scienceon:1": 0.01, "kipris_kr:2": 0.7})
    assert research_view(low)["fold"] is True
    assert research_view(low, picked=True)["fold"] is False  # [차별화에 참고] 로 고른 행
    assert research_view(low)["why"] == WHY_NO_KEYWORDS
    assert research_view(good)["why"].startswith("겹친 핵심어: 비둘기")
    assert (research_view(low)["relevance_label"], research_view(good)["relevance_label"]) == (
        "낮음",
        "보통",
    )


def test_payload_carries_the_marks_and_cleans_document_text():
    docs = [
        doc("scienceon:1", "빌딩 수요관리 연구", "수요관리를 다룬다." + LONG),
        doc("kipris_kr:2", "비둘기 유입 조류 퇴치 장치", "비둘기 유입을 막는다." + LONG),
    ]
    rows = marked(docs, {"scienceon:1": 0.01, "kipris_kr:2": 0.7})
    out = related_research_payload(rows, clean=lambda s: s.replace("막는다", "막음"))
    assert [r["doc_id"] for r in out] == ["scienceon:1", "kipris_kr:2"]
    assert [r["fold"] for r in out] == [True, False]
    assert out[1]["match"].startswith("비둘기 유입을 막음")  # 문서 글은 정리 함수를 거친다
    assert out[0]["similarity"] == 0.9 and out[0]["source_label"]  # 종전 칸은 그대로
    picked = related_research_payload(rows, picked=["scienceon:1"])
    assert picked[0]["fold"] is False


def test_old_rows_without_marks_are_shown_as_before():
    (row,) = related_research_payload(rows_of([doc("openalex:1", "Track geometry")]))
    assert (row["fold"], row["match"], row["widened"]) == (False, "", False)
