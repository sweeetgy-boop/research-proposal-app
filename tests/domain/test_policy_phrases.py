"""정책 문구 고르기·policy_basis 반영 (순수). 자동 삽입 없음 — apply 는 제안자가 고른 뒤에만."""

from rra.domain.models import PolicySuggestion, ProposalRequest
from rra.domain.rules.keywords import KeywordRule
from rra.domain.rules.policy_phrases import (
    apply_policy_suggestion,
    clean_quote,
    match_text,
    pick_quote,
    policy_basis_text,
    rank,
)

TEXT = (
    "경영목표는 다섯 가지다. "
    "데이터기반 유지보수 첨단화로 차량·철도시설 상태기반의 유지보수체계를 확립한다. "
    "국민공감 소통·홍보를 강화한다."
)


def test_pick_quote_prefers_sentence_with_most_query_keywords():
    quote, hits = pick_quote(TEXT, "궤도 상태기반 유지보수 체계 자동 감지", KeywordRule(min_hits=1))
    assert quote.startswith("데이터기반 유지보수 첨단화")
    assert "유지보수" in hits
    quote2, hits2 = pick_quote(TEXT, "전혀 다른 질의", KeywordRule())
    assert quote2 == "경영목표는 다섯 가지다." and hits2 == []


def test_pick_quote_never_cuts_a_sentence():
    """300자를 넘는 문장은 자르지 않고 빼고, 맞는 문장이 없으면 빈 인용 (2026-10-28 레인 B)."""
    long = "가" * 400 + "."
    assert pick_quote(long, "질의") == ("", [])
    quote, _ = pick_quote(long + " 짧은 정책 문장으로 유지보수를 강화함.", "유지보수")
    assert quote == "짧은 정책 문장으로 유지보수를 강화함."


def test_pick_quote_strips_urls_and_leading_bullets():
    text = (
        "O 이에 상태기반 유지보수 체계를 확대함 "
        "(https://www.molit.go.kr/USR/NEWS/m_71/dtl.jsp?id=1) "
        "○ 둘째 과제는 데이터 기반 유지보수 첨단화 추진임. ? 셋째 과제는 홍보 강화"
    )
    quote, hits = pick_quote(text, "상태기반 유지보수")
    assert quote == "상태기반 유지보수 체계를 확대함" and "http" not in quote
    for raw, want in [
        ("□ (1) 국가철도망 구축계획 반영함", "국가철도망 구축계획 반영함"),
        ("- 2. 철도안전 종합계획 이행", "철도안전 종합계획 이행"),
        ("? 노후 시설 개량을 추진함", "노후 시설 개량을 추진함"),
    ]:
        assert clean_quote(raw) == want
    # 청크 끝에서 잘린 조각은 고르지 않는다
    q2, _ = pick_quote(
        "첫 문장은 유지보수 확대 계획임. 둘째 문장은 유지보수 데이터 체계를 구", "유지보수 데이터"
    )
    assert q2 == "첫 문장은 유지보수 확대 계획임."


def test_match_text_ignores_urls_for_source_check():
    assert match_text("상태 (https://a.b/c?x=1) 확인") == match_text("상태 확인")


def _s(doc_id, hits, sim=None, **kw):
    return PolicySuggestion(
        doc_id=doc_id,
        title=kw.get("title", "중장기 경영목표"),
        quote="q",
        keywords=hits,
        similarity=sim,
        **{k: v for k, v in kw.items() if k != "title"},
    )


def test_rank_by_keywords_then_similarity_one_per_document_max_five():
    items = [
        _s("a", ["x"], 0.9),
        _s("a", ["x", "y"], 0.5),
        _s("b", [], 0.95),
        _s("c", ["x"], 0.8),
        _s("d", ["x"], 0.7),
        _s("e", ["x"], 0.6),
        _s("f", ["x"], 0.5),
        _s("g", ["x"], 0.4),
    ]
    ranked = rank(items)
    assert [s.doc_id for s in ranked] == ["a", "c", "d", "e", "f"]
    assert ranked[0].keywords == ["x", "y"]


def test_policy_basis_text_and_apply_keeps_existing_input():
    s = PolicySuggestion(
        doc_id="korail_web:1",
        title="중장기 경영목표",
        year=2026,
        page="표 ‘전략목표 및 과제종합’",
        quote="데이터기반 유지보수 첨단화",
        url="https://info.korail.com/info/contents.do?key=1900",
    )
    line = policy_basis_text(s)
    assert line == (
        "“데이터기반 유지보수 첨단화” (중장기 경영목표, 2026, 표 ‘전략목표 및 과제종합’)"
    )  # 긴 URL 은 칸에 넣지 않는다 (원문 링크는 화면)
    req = ProposalRequest(
        current_state="a", root_cause="b", limitation="c", goal="d", policy_basis="기존 근거"
    )
    out = apply_policy_suggestion(req, s)
    assert out.policy_basis == "기존 근거\n" + line and req.policy_basis == "기존 근거"
    assert (
        apply_policy_suggestion(req.model_copy(update={"policy_basis": ""}), s).policy_basis == line
    )


# ── 관련도 등급 (2026-12-11) ────────────────────────────────
def _q(doc_id, quote, hits=(), complete=True):
    return PolicySuggestion(
        doc_id=doc_id,
        title=doc_id,
        quote=quote,
        keywords=list(hits),
        similarity=0.85,
        complete=complete,
    )


def test_grade_splits_strong_related_weak_and_drops_the_rest():
    """점수 0.30 이상 strong, 0.05 이상 related, 그 아래는 키워드 2개 이상만 weak, 나머지는 버린다.
    순서는 등급 → 점수. 2026-12-11 표본 실측값을 그대로 쓴다(작업자 안전·비둘기)."""
    from rra.domain.rules.policy_phrases import RelevanceRule, grade

    items = [
        _q(
            "k:1",
            "우천 시 작업 중지 경보, 안전조끼 등으로 현장 안전 수준을 강화하고 있습니다.",
            ["작업", "경보"],
        ),
        _q(
            "k:2",
            "‘열차접근경보앱’을 활용하여 열차 접근 시 경보알림으로 작업자 안전을 확보하고 있다.",
            ["작업자"],
        ),
        _q(
            "k:3",
            "내부는 물론 외부 작업자까지 사용으로 작업관리 사각지대 해소",
            ["작업자", "작업"],
            False,
        ),
        _q("k:4", "사람, 더 나은 삶을 이루어갑니다", ["사람"]),
        _q("k:5", "계획시안 작성 : 관계기관 실무자를 대상으로 작업반 운영", ["작업"]),
    ]
    out = grade(items, [0.126, 0.783, 0.036, 0.003, 0.001], RelevanceRule())
    assert [(s.doc_id, s.strength) for s in out] == [
        ("k:2", "strong"),
        ("k:1", "related"),
        ("k:3", "weak"),
    ]
    assert out[0].preselect and out[0].relevance == 0.783
    assert not out[1].preselect and not out[2].preselect


def test_grade_preselects_nothing_when_no_passage_is_clearly_relevant():
    """맞는 정책이 없는 주제(비둘기): 낱말 하나가 겹쳐 0.22 가 나와도 strong 이 아니다."""
    from rra.domain.rules.policy_phrases import grade

    items = [
        _q("k:1", "오염원 배출량이 허용기준을 초과하지 않게 노력하고 있습니다.", ["오염"]),
        _q("k:2", "작업허가제 운영에 있어서 각자의 특성을 반영해 관리하고 있다.", []),
    ]
    out = grade(items, [0.223, 0.018])
    assert [(s.doc_id, s.strength, s.preselect) for s in out] == [("k:1", "related", False)]


def test_grade_orders_by_score_but_preselects_only_a_whole_sentence():
    """개조식 계획 문구(마침표 없음)는 점수가 가장 높으면 맨 위에 온다. 미리 체크는 온전한 문장이고
    20자 이상인 strong 1순위 — 짧거나 끊긴 문구는 점수가 높아도 미리 체크하지 않는다."""
    from rra.domain.rules.policy_phrases import grade

    items = [
        _q(
            "k:1",
            "철도차량 점검과 더불어 선로, 전차선 같은 시설물 유지관리에도 만전을 기하고 있습니다.",
            ["선로"],
        ),
        _q(
            "k:2",
            "(상시 점검) 운행열차를 활용한 ‘영업열차 검측시스템’ 도입",
            ["선로", "점검"],
            False,
        ),
        _q("k:3", "전력을 생산하고 있습니다.", ["전력"]),
    ]
    out = grade(items, [0.528, 0.965, 0.6])
    assert [s.doc_id for s in out] == ["k:2", "k:1", "k:3"]  # 아주 짧은 문장(k:3)은 등급의 맨 뒤
    assert all(s.strength == "strong" for s in out)
    assert [s.preselect for s in out] == [False, True, False]


def test_grade_dedupes_documents_and_identical_quotes_and_caps_weak():
    from rra.domain.rules.policy_phrases import RelevanceRule, grade

    same = "(상시 점검) 운행열차를 활용한 영업열차 검측시스템 도입"
    items = [
        _q("k:1", same, ["점검"]),
        _q("k:2", same, ["점검"]),  # 다른 문서의 같은 문구
        _q("k:1", "선로 점검 로봇을 개발하였고, 시범운영 후 실용화 준비 중입니다.", ["점검"]),
        *[_q(f"w:{i}", f"참고 문구 {i} 선로 상시 점검", ["선로", "상시"]) for i in range(5)],
    ]
    out = grade(items, [0.9, 0.9, 0.4, 0.01, 0.01, 0.01, 0.01, 0.01], RelevanceRule(max_weak=2))
    assert [s.doc_id for s in out if s.strength != "weak"] == ["k:1"]
    assert len([s for s in out if s.strength == "weak"]) == 2


def test_grade_without_scores_keeps_old_rank_and_never_preselects():
    """재순위 모델이 없으면 종전 순위 그대로 — 모두 related 라 화면은 미리 체크하지 않는다."""
    from rra.domain.rules.policy_phrases import grade

    items = [_q("k:1", "가 문구입니다.", ["a"]), _q("k:2", "나 문구입니다.", ["a", "b"])]
    out = grade(items, None)
    assert [s.doc_id for s in out] == ["k:2", "k:1"]
    assert all(s.strength == "related" and not s.preselect and s.relevance is None for s in out)


def test_score_query_uses_current_state_and_goal_only():
    from rra.domain.rules.policy_phrases import score_query

    req = ProposalRequest(
        current_state="철도 안전사고가 반복된다",
        root_cause="통제가 수동이다",
        limitation="오경보가 많다",
        goal="지능형 접근 경보 체계를 만든다",
    )
    assert score_query(req) == "철도 안전사고가 반복된다 지능형 접근 경보 체계를 만든다"


# ── 갈래별 최소 보장 (2026-12-11) ───────────────────────────
def _where(s):
    return "government" if s.doc_id.startswith("molit") else "company"


def test_guaranteed_direction_below_the_bar_goes_to_references_or_stays_out():
    """정부 계획 문구가 추천 기준에 못 미치면 참고 문구로 — 겹친 키워드가 있고 점수가 바닥
    (guarantee_min)을 넘을 때만. 그만한 문구가 없으면 그 갈래는 비워 둔다(억지로 채우지 않는다).
    2026-12-11 표본 실측값: 철도안전종합계획 0.027(키워드 1), 출처 각주 0.022(키워드 0)."""
    from rra.domain.rules.policy_phrases import grade

    items = [
        _q(
            "korail_web:1",
            "영업열차 검측시스템을 확대하여 선로 상시 점검을 추진한다.",
            ["선로", "점검"],
        ),
        _q("molit:1", "철도안전시설의 확충ㆍ개량 및 점검 등에 관한 사항", ["점검"], False),
        _q("molit:2", "자료 : 2019년 KTDB, 전국 여객 O/D 보완 갱신, 68쪽", [], False),
        _q("molit:3", "선로 직선화 및 시설개량 등을 통하여 기존선 고속화", ["선로"], False),
    ]
    scores = [0.9, 0.027, 0.022, 0.004]
    out = grade(items, scores, direction=_where, minimum={"government": 2})
    assert [(s.doc_id, s.strength) for s in out] == [
        ("korail_web:1", "strong"),
        ("molit:1", "weak"),
    ]
    plain = grade(items, scores)  # 보장이 없으면 키워드 1개짜리는 참고에도 없다
    assert [s.doc_id for s in plain] == ["korail_web:1"]


def test_guaranteed_references_do_not_count_against_the_weak_cap():
    from rra.domain.rules.policy_phrases import RelevanceRule, grade

    items = [
        _q("molit:1", "철도안전시설의 확충 및 점검 등에 관한 사항", ["점검"]),
        *[
            _q(f"korail_web:{i}", f"참고 문구 {i} 선로 상시 점검", ["선로", "상시"])
            for i in range(4)
        ],
    ]
    out = grade(
        items,
        [0.03, 0.04, 0.04, 0.04, 0.04],
        RelevanceRule(max_weak=2),
        direction=_where,
        minimum={"government": 1},
    )
    assert sorted(s.doc_id.split(":")[0] for s in out) == ["korail_web", "korail_web", "molit"]
    assert all(s.strength == "weak" and not s.preselect for s in out)


def test_short_fragments_yield_to_a_whole_sentence_from_the_same_document():
    """짧게 끊긴 제목 조각은 점수가 더 높아도 같은 등급의 뒤로 간다 — 같은 문서에 온전한 문장이
    있으면 그것이 나온다. 긴 개조식 계획 문구는 그대로 맨 위(2026-12-11 에너지·궤도 사례)."""
    from rra.domain.rules.policy_phrases import grade

    whole = "국가 탄소중립 정책에 부응하여 ‘2050 탄소중립 로드맵’을 수립하고 이행하고 있습니다."
    items = [
        _q("k:2025", "철도의 친환경적 역할로 내실있는 탄소중립", ["탄소중립"], False),  # 22자 조각
        _q("k:2025", whole, ["탄소중립"]),
        _q("k:2015", "전력을 생산하고 있습니다.", ["전력"]),  # 온전하지만 아주 짧다
        _q(
            "k:plan",
            "(점검 자동화) 선로․신호 등을 자동 검측하는 영업열차 검측시스템을 확대",
            ["선로"],
            False,
        ),
    ]
    out = grade(items, [0.879, 0.738, 0.531, 0.895])
    assert [(s.doc_id, s.quote[:6]) for s in out] == [
        ("k:plan", "(점검 자동"),  # 긴 개조식 문구는 점수대로 맨 위
        ("k:2025", "국가 탄소중"),  # 같은 문서의 조각(0.879) 대신 온전한 문장(0.738)
        ("k:2015", "전력을 생산"),  # 아주 짧은 문장은 등급의 맨 뒤
    ]
    assert [s.preselect for s in out] == [False, True, False]
