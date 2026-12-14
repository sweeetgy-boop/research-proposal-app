"""② 표시 범위 (ADR 0081) — 관련 낮은 행 접기·왜 나왔는지 한 줄·겹친 문장.

차단 판정은 바뀌지 않는다."""

from __future__ import annotations

from rra.domain.models import Document, OverlapAlert
from rra.domain.rules.keywords import KeywordRule
from rra.domain.rules.overlap import RerankRule, judge, match_sentence
from rra.domain.rules.precheck_levels import WHY_NO_KEYWORDS, WHY_THIN, folded, level_view, why_line

RULE = KeywordRule()
RERANK = RerankRule()
CORE = ["비둘기 유입", "조류 퇴치"]
LONG = " 현장 조사와 분석을 수행하고 결과를 정리하였다." * 8


def doc(doc_id: str, title: str, abstract: str = "", **raw) -> Document:
    return Document(
        doc_id=doc_id,
        source=doc_id.split(":")[0],
        doc_type="rnd_project",
        title=title,
        abstract=abstract or None,
        text_basis="abstract",
        raw=raw,
    )


def judged(docs, scores) -> list[OverlapAlert]:
    hits = [(d, 0.86) for d in docs]
    return judge(
        hits,
        query="역사 비둘기 유입 관리",
        keywords=RULE,
        scores=scores,
        rerank=RERANK,
        core_keywords=CORE,
    )


def test_rows_with_low_score_and_few_shared_keywords_are_weak():
    docs = [
        doc("ntis:1", "전차선 검측 장치 개발", "전차선을 검측한다." + LONG),  # 0.05, 겹친 0 → 접음
        doc(
            "ntis:2", "비둘기 서식 조사", "비둘기 개체 수를 조사한다." + LONG
        ),  # 0.05, 겹친 1 → 접음
        doc("ntis:3", "비둘기 유입 조류 퇴치 장치", "비둘기 유입을 막는다." + LONG),  # 0.05, 겹친 3
        doc("ntis:4", "역사 환경 관리 기술", "역사 환경을 관리한다." + LONG),  # 0.2, 겹친 0 → 보임
    ]
    scores = {"ntis:1": 0.05, "ntis:2": 0.05, "ntis:3": 0.05, "ntis:4": 0.2}
    rows = {a.doc_id: a for a in judged(docs, scores)}
    assert [rows[i].weak for i in ("ntis:1", "ntis:2", "ntis:3", "ntis:4")] == [
        True,
        True,
        False,
        False,
    ]
    assert [folded(rows[i]) for i in ("ntis:1", "ntis:2", "ntis:3", "ntis:4")] == [
        True,
        True,
        False,
        False,
    ]
    # 차단 판정은 종전 그대로 — 점수 0.5 미만은 어느 것도 차단이 아니다
    assert not any(a.blocking for a in rows.values())


def test_display_thresholds_come_from_the_rerank_rule_and_never_touch_blocking():
    d = doc("ntis:1", "비둘기 유입 조류 퇴치 장치", "비둘기 유입을 막는 조류 퇴치 장치." + LONG)
    strict = RerankRule(show_min_score=0.9, show_min_keywords=9)
    for rule in (RERANK, strict):
        (row,) = judge(
            [(d, 0.86)],
            query="q",
            keywords=RULE,
            scores={"ntis:1": 0.7},
            rerank=rule,
            core_keywords=CORE,
        )
        assert row.blocking is True and row.rule_blocking is True  # 0.7 ≥ 0.5 + 핵심어
        assert folded(row) is False  # 차단 행은 표시 하한과 무관하게 접지 않는다
    assert row.weak is True  # 표시 하한을 높이면 weak 이지만 차단이라 보인다


def test_without_a_reranker_nothing_is_folded():
    d = doc("ntis:1", "전차선 검측 장치 개발", "전차선을 검측한다.")
    (row,) = judge([(d, 0.86)], query="비둘기", keywords=RULE, core_keywords=CORE)
    assert row.rerank_score is None and row.weak is False and folded(row) is False


def test_weak_rows_stay_visible_when_ai_or_the_proposer_says_they_matter():
    weak = OverlapAlert(doc_id="a:1", title="t", tier="external", similarity=0.8, blocking=False)
    weak = weak.model_copy(update={"weak": True, "rerank_score": 0.03})
    assert folded(weak) is True
    assert folded(weak.model_copy(update={"judgment": "same"})) is False
    assert folded(weak.model_copy(update={"judgment": "partial"})) is False
    assert folded(weak.model_copy(update={"judgment": "different"})) is True
    assert folded(weak.model_copy(update={"choice": "similar"})) is False
    assert folded(weak.model_copy(update={"choice": "unrelated"})) is True
    assert folded(weak.model_copy(update={"blocking": True})) is False
    assert folded(weak.model_copy(update={"rule_blocking": True})) is False


def test_match_sentence_is_the_sentence_sharing_most_core_terms():
    d = doc(
        "ntis:1",
        "조류 퇴치 장치",
        "본 과제는 과수원을 대상으로 한다. 비둘기 유입을 막는 조류 퇴치 장치를 개발한다. 끝.",
    )
    assert match_sentence(d, ["비둘기", "유입", "조류", "퇴치"]) == (
        "비둘기 유입을 막는 조류 퇴치 장치를 개발한다."
    )
    assert match_sentence(d, []) == ""  # 겹친 핵심어가 없으면 문장도 없다
    assert match_sentence(doc("ntis:2", "제목만 있는 기록"), ["제목"]) == ""  # 요약·본문 없음
    long = doc("ntis:3", "t", "비둘기 " + "가" * 300 + ".")
    got = match_sentence(long, ["비둘기"])
    assert len(got) == 110 and got.endswith("…")


def test_title_only_records_stay_with_a_single_shared_keyword():
    """제목과 몇 줄뿐인 기록은 글이 짧아 점수가 낮다 — 핵심어 하나만 겹쳐도 접지 않는다."""
    thin_hit = doc("own:1", "비둘기 서식 조사", "과제명: 비둘기 서식 조사")
    thin_miss = doc("own:2", "전차선 검측 장치", "과제명: 전차선 검측 장치")
    rows = {a.doc_id: a for a in judged([thin_hit, thin_miss], {"own:1": 0.02, "own:2": 0.02})}
    assert (rows["own:1"].thin, rows["own:1"].weak) == (True, False)
    assert (rows["own:2"].thin, rows["own:2"].weak) == (True, True)


def test_judge_marks_thin_and_widened_records_and_carries_the_match():
    thin = doc("own:1", "비둘기 유입 방지 연구", "과제명만 있는 기록.")
    wide = doc(
        "ntis:2", "조류 퇴치 장치", "비둘기 유입을 막는다." + LONG, live=True, live_widened=True
    )
    rows = {a.doc_id: a for a in judged([thin, wide], {"own:1": 0.3, "ntis:2": 0.3})}
    assert (rows["own:1"].thin, rows["own:1"].widened) == (True, False)
    assert (rows["ntis:2"].thin, rows["ntis:2"].widened) == (False, True)
    assert rows["ntis:2"].match == "비둘기 유입을 막는다."


def test_why_line_says_what_was_shared_or_that_nothing_was():
    base = OverlapAlert(doc_id="a:1", title="t", tier="external", similarity=0.8, blocking=False)
    assert why_line(base.model_copy(update={"keywords": ["비둘기", "퇴치"]})) == (
        "겹친 핵심어: 비둘기, 퇴치"
    )
    assert why_line(base) == WHY_NO_KEYWORDS
    assert why_line(base.model_copy(update={"thin": True})) == f"{WHY_NO_KEYWORDS} · {WHY_THIN}"
    view = level_view(base.model_copy(update={"weak": True, "match": "문장.", "widened": True}))
    assert (view["fold"], view["why"], view["match"], view["widened"]) == (
        True,
        WHY_NO_KEYWORDS,
        "문장.",
        True,
    )


def test_rows_with_nothing_shared_that_ai_calls_different_are_folded_too():
    """점수는 표시 하한을 넘지만 겹친 핵심어가 없고 AI 도 "다르다" 로 본 행 — 관련도 '낮음' 이면
    접는다."""
    row = OverlapAlert(doc_id="a:1", title="t", tier="external", similarity=0.8, blocking=False)
    row = row.model_copy(update={"rerank_score": 0.4, "judgment": "different"})
    assert folded(row) is True
    assert folded(row.model_copy(update={"keywords": ["전력"]})) is False  # 겹친 핵심어가 있다
    assert folded(row.model_copy(update={"judgment": None})) is False  # AI 판정 전
    assert folded(row.model_copy(update={"judgment": "partial"})) is False
    assert folded(row.model_copy(update={"rerank_score": 0.6})) is False  # 관련도 '보통' 이상
    assert folded(row.model_copy(update={"rerank_score": None})) is False  # 재순위 모델 없음
    assert folded(row.model_copy(update={"choice": "similar"})) is False
    assert folded(row.model_copy(update={"blocking": True})) is False
