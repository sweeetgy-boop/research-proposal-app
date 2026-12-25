"""예상 성과 추천 규칙 (ADR 0097) — 순수 함수. 갈래별 0~5 자르기, 같은 내용 제외(경계값), 유사 건
표식 검증, 근거 항목 검증, 지어낸 수치·이름 버림, "확인된 유사 건 없음", 고르기·저장 규칙·연구계획서
줄 넣기. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.composition import build_forms
from rra.domain.models import Document, ProposalRequest
from rra.domain.models.outcomes import (
    NO_SIMILAR,
    NONE_FOUND,
    BasisItem,
    Material,
    OutcomesSettings,
    SameContentRule,
    SearchLimits,
)
from rra.domain.rules import outcomes as rules
from rra.domain.rules.outcome_checks import chosen_lines
from rra.domain.rules.project_docs import GuardRejected

FORMS = build_forms()
PROPOSAL = FORMS[rules.PROPOSAL_FORM]
PLAN = FORMS[rules.PLAN_FORM]
CFG = OutcomesSettings()

BASIS = [
    BasisItem(key="title", title="연구과제명", text="선로 배수 막힘 영상 감지 기술 개발"),
    BasisItem(
        key="method", title="연구 방법 및 주요내용", text="배수로 영상을 학습해 막힘을 감지한다."
    ),
    BasisItem(key="objective", title="연구목적", text="배수 막힘을 조기에 찾아 침수를 줄인다."),
]


def mat(marker: str, branch: str, title: str, excerpt: str = "") -> Material:
    return Material(
        marker=marker,
        doc_id=f"scienceon:{marker}",
        branch=branch,
        title=title,
        excerpt=excerpt,
        source="scienceon",
        source_label="ScienceON",
    )


MATS = [
    mat("D1", "patent", "배수 상태 감지 장치", "센서로 배수 상태를 감지한다."),
    mat("D2", "patent", "선로 침수 경보 시스템"),
    mat("D3", "paper", "배수로 영상 분석 연구", "영상으로 배수로를 분석한다."),
]


def cand(title: str, *, basis=("method",), similar=(), difference="") -> dict:
    return {
        "title": title,
        "basis": list(basis),
        "similar": list(similar),
        "difference": difference,
    }


def check(data: dict, *, materials=MATS, cfg=CFG):
    return rules.check_candidates(data, BASIS, materials, cfg)


# 서로 다른 내용의 제목 여섯 (낱말 겹침이 기준 아래)
SIX = [
    "배수 막힘 영상 감지 장치",
    "배수로 수위 경보 방법",
    "낙엽 퇴적 판별 시스템",
    "침수 위험 예측 모형",
    "배수 점검 순서 결정 방법",
    "영상 학습 자료 구성 방법",
]


# ── 0~5 자르기 ───────────────────────────────────────────
def test_six_valid_candidates_are_cut_to_five_and_the_rest_counted():
    data = {"patent": [cand(t) for t in SIX]}
    kept, drops = check(data, materials=[])
    assert [c.id for c in kept] == [f"patent-{i}" for i in range(1, 6)]
    assert drops == {"over_limit": 1}
    assert all(c.difference == NO_SIMILAR and c.similar == [] for c in kept)


def test_zero_candidates_means_no_recommendation_notice():
    kept, drops = check({"patent": [], "paper": []})
    assert kept == [] and drops == {}
    assert rules.branch_notice(kept, "patent") == NONE_FOUND
    assert rules.branch_notice(kept, "paper") == NONE_FOUND


def test_setting_cannot_exceed_five():
    with pytest.raises(ValueError):
        OutcomesSettings(max_per_branch=6)
    kept, drops = check(
        {"paper": [cand(f"배수 영상 {w} 연구") for w in ("감지", "분석", "학습")]},
        materials=[],
        cfg=OutcomesSettings(max_per_branch=2),
    )
    assert len(kept) == 2 and drops == {"over_limit": 1}


def test_invalid_candidates_do_not_take_the_five_slots():
    """검증을 지난 것 가운데 앞에서부터 다섯 — 앞의 버린 후보가 자리를 차지하지 않는다."""
    bad = [cand("배수 막힘 42% 개선 장치")] * 2
    good = [cand(t) for t in SIX[:5]]
    kept, drops = check({"patent": bad + good}, materials=[])
    assert len(kept) == 5 and drops == {"invented": 2}


# ── 같은 내용 제외 (경계값) ──────────────────────────────
def test_same_title_as_existing_after_normalization_is_dropped():
    kept, drops = check(
        {"patent": [cand("배수 상태-감지 장치!", similar=["D1"], difference="영상으로 감지한다.")]}
    )
    assert kept == [] and drops == {"same_existing": 1}


def test_word_overlap_boundary_uses_at_least():
    rule = SameContentRule(word_overlap=0.8, min_words=2)
    # 낱말 5 vs 5, 겹침 4 → 2×4/10 = 0.8 → 같은 내용(기준 이상)
    assert rules.word_overlap("배수 막힘 영상 감지 장치", "배수 막힘 영상 감지 방법") == 0.8
    assert rules.same_content("배수 막힘 영상 감지 장치", "배수 막힘 영상 감지 방법", rule)
    # 낱말 4 vs 4, 겹침 3 → 0.75 → 다른 내용
    assert rules.word_overlap("배수 막힘 감지 장치", "배수 막힘 감지 방법") == 0.75
    assert not rules.same_content("배수 막힘 감지 장치", "배수 막힘 감지 방법", rule)
    # 기준을 높이면 0.8 도 다른 내용
    strict = SameContentRule(word_overlap=0.81)
    assert not rules.same_content("배수 막힘 영상 감지 장치", "배수 막힘 영상 감지 방법", strict)


def test_particles_do_not_hide_the_same_words():
    assert rules.title_words("배수 막힘을 영상으로 감지") == rules.title_words(
        "배수 막힘 영상 감지"
    )


def test_short_titles_are_same_only_when_equal():
    rule = SameContentRule(word_overlap=0.5, min_words=2)
    assert not rules.same_content(
        "배수", "배수 장치", rule
    )  # 한 낱말 제목은 겹침 비율을 보지 않는다
    assert rules.same_content("배수", " 배수 ", rule)


def test_near_existing_title_is_dropped():
    m = [mat("D1", "patent", "배수 막힘 영상 감지 장치")]
    kept, drops = check({"patent": [cand("배수 막힘 영상 감지 장치 및 그 방법")]}, materials=m)
    assert kept == [] and drops == {"same_existing": 1}


# 검토자 표 — 기본 기준(0.85, 이어 주는 말 제외)으로 엇갈리던 쌍
SAME_TABLE = [
    ("딥러닝 기반 궤도 균열 검출", "딥러닝 기반 교량 균열 검출", False),  # 대상어가 다르다
    ("배수 막힘 영상 감지 장치", "배수 막힘 영상 감지 장치 및 그 방법", True),
    ("배수 막힘 감지 장치", "배수 막힘 감지 장치 및 그 방법", True),
    ("궤도 균열 검출에 대한 연구", "궤도 균열 검출 연구", True),
    ("궤도 균열 검출 관련 연구", "궤도 균열 검출 연구", True),
    ("배수 막힘 영상 감지 장치", "배수 막힘 영상 감지 방법", False),  # 0.8 — 기준 아래
    ("배수 막힘 감지 장치", "배수 막힘 감지 방법", False),
    (
        "선로 배수 막힘 영상 학습 감지 장치",
        "선로 배수 막힘 영상 학습 감지 방법",
        False,
    ),  # 7 낱말 중 하나만 다름(0.857) — 아래 시험
]


@pytest.mark.parametrize(("a", "b", "same"), SAME_TABLE[:-1])
def test_same_content_table_with_default_rule(a, b, same):
    assert rules.same_content(a, b, CFG.same_content) is same
    assert rules.same_content(b, a, CFG.same_content) is same


def test_default_threshold_is_085_and_long_titles_differing_in_one_word_are_same():
    """한계(ADR 0097): 낱말이 많으면 대상어·끝말 하나가 달라도 같은 내용으로 볼 수 있다."""
    assert CFG.same_content.word_overlap == 0.85
    a, b = SAME_TABLE[-1][:2]
    assert rules.word_overlap(a, b) == pytest.approx(12 / 14)
    assert rules.same_content(a, b, CFG.same_content)  # 7 낱말 중 하나만 다름 → 0.857


def test_stopwords_are_not_counted():
    assert rules.title_words("배수 감지 장치 및 그 방법") == rules.title_words(
        "배수 감지 장치 방법"
    )
    assert rules.title_words("배수 감지에 대한 연구") == rules.title_words("배수 감지 연구")


def test_duplicate_between_candidates_across_branches():
    data = {
        "patent": [cand("배수 막힘 영상 학습 감지 장치")],
        "paper": [cand("배수 막힘 영상 학습 감지 장치."), cand("배수로 막힘 사례 분석 연구")],
    }
    kept, drops = check(data, materials=[])
    assert [c.title for c in kept] == [
        "배수 막힘 영상 학습 감지 장치",
        "배수로 막힘 사례 분석 연구",
    ]
    assert [c.id for c in kept] == ["patent-1", "paper-1"]
    assert drops == {"duplicate": 1}


# ── 유사 건 표식 ─────────────────────────────────────────
@pytest.mark.parametrize(
    ("similar", "reason"),
    [
        (["D9"], "similar_outside"),  # 검색 집합 밖
        (["D3"], "similar_branch"),  # 특허 후보가 논문을 가리킴
        (["D1", "D2", "D1x"], "similar_outside"),
    ],
)
def test_similar_markers_must_be_in_the_set_and_branch(similar, reason):
    kept, drops = check(
        {
            "patent": [
                cand("배수 막힘 영상 학습 장치", similar=similar, difference="영상으로 감지한다.")
            ]
        }
    )
    assert kept == [] and drops == {reason: 1}


def test_four_similar_is_too_many_and_three_is_fine():
    four = [mat(f"D{i}", "paper", f"배수 연구 자료 {chr(0xAC00 + i)}") for i in range(1, 5)]
    diff = "영상 학습으로 배수 막힘을 감지한다."
    kept, drops = check(
        {
            "paper": [
                cand(
                    "배수로 영상 학습 감지 연구", similar=["D1", "D2", "D3", "D4"], difference=diff
                )
            ]
        },
        materials=four,
    )
    assert kept == [] and drops == {"similar_many": 1}
    kept, drops = check(
        {
            "paper": [
                cand("배수로 영상 학습 감지 연구", similar=["D1", "D2", "D3"], difference=diff)
            ]
        },
        materials=four,
    )
    assert len(kept) == 1 and len(kept[0].similar) == 3 and drops == {}
    # 표시 정보에는 내부 문서 번호가 없다(지문·제목·자료원만)
    row = kept[0].similar[0].model_dump()
    assert "doc_id" not in row and row["ref"] and row["source_label"] == "ScienceON"


def test_zero_similar_keeps_the_candidate_with_no_similar_label():
    kept, drops = check({"paper": [cand("배수로 영상 학습 감지 연구", difference="아무 글")]})
    assert len(kept) == 1 and kept[0].difference == NO_SIMILAR and drops == {}


def test_similar_without_difference_is_dropped():
    kept, drops = check(
        {"patent": [cand("배수 막힘 영상 학습 장치", similar=["D1"], difference=" ")]}
    )
    assert kept == [] and drops == {"no_difference": 1}


# ── 근거 항목 ────────────────────────────────────────────
def test_basis_must_be_a_filled_item():
    data = {
        "patent": [
            cand("배수 막힘 영상 학습 장치", basis=["budget_amount"]),  # 근거 항목 밖
            cand("배수 막힘 영상 판별 장치", basis=[]),  # 근거 없음
            cand("배수 막힘 영상 경보 장치", basis=["method", "nope"]),  # 아는 것만 남긴다
        ]
    }
    kept, drops = check(data, materials=[])
    assert [c.title for c in kept] == ["배수 막힘 영상 경보 장치"]
    assert kept[0].basis == ["method"] and kept[0].basis_titles == ["연구 방법 및 주요내용"]
    assert drops == {"basis": 2}


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "문장",
        {"title": "", "basis": ["method"]},
        {"title": "배수 장치", "basis": "method", "similar": 5},
    ],
)
def test_bad_shapes_are_dropped(bad):
    kept, drops = check({"patent": [bad]}, materials=[])
    assert kept == [] and drops == {"bad_shape": 1}


# ── 지어낸 수치·이름·출처 ────────────────────────────────
@pytest.mark.parametrize(
    "item",
    [
        cand("배수 막힘 37% 감소 장치"),  # 지어낸 수치(제목)
        cand("가상기술연구원 배수 감지 장치"),  # 지어낸 기관 이름(제목)
        cand("세계 최초 배수 감지 장치"),  # 실적형 표현
        # 조사가 붙은 한글 수사 (공용 규칙 #235)
        cand(
            "배수 막힘 영상 학습 장치",
            similar=["D1"],
            difference="기존 특허 두 건을 합친 구성이다.",
        ),
        cand("배수 막힘 영상 학습 장치", similar=["D1"], difference="감지 속도가 3배 빠르다."),
        cand(
            "배수 막힘 영상 학습 장치",
            similar=["D1"],
            difference="국토교통부에 따르면 효과가 크다.",
        ),
    ],
)
def test_invented_claims_in_title_or_difference_are_dropped(item):
    kept, drops = check({"patent": [item]})
    assert kept == [] and drops == {"invented": 1}


def test_names_and_text_in_the_cited_material_are_allowed():
    m = [mat("D1", "patent", "배수 상태 감지 장치", "가상기술연구원이 낸 센서 방식 특허.")]
    item = cand(
        "배수 막힘 영상 학습 장치",
        similar=["D1"],
        difference="가상기술연구원의 센서 방식과 달리 영상을 학습한다.",
    )
    kept, drops = check({"patent": [item]}, materials=m)
    assert len(kept) == 1 and drops == {}


def test_html_in_title_and_difference_is_removed():
    kept, drops = check(
        {
            "patent": [
                cand(
                    "<b>배수 막힘</b> 영상 학습 장치",
                    similar=["D1"],
                    difference=(
                        "<script>alert(1)</script>센서 방식과 달리 "
                        "<i>영상</i>을 학습한다.&lt;br&gt;"
                    ),
                )
            ]
        }
    )
    assert kept[0].title == "배수 막힘 영상 학습 장치"
    assert kept[0].difference == "센서 방식과 달리 영상을 학습한다."
    assert drops == {}


@pytest.mark.parametrize(
    "item",
    [
        cand("홍길동 교수 방식 배수 감지 장치"),  # 지어낸 사람 이름
        cand("한국과학기술원 배수 감지 장치"),  # 지어낸 기관(○○기술원)
        cand("Siemens 연계 배수 감지 장치"),  # 지어낸 영문 고유명사
        cand(
            "배수 막힘 영상 학습 장치",
            similar=["D1"],
            difference="김철수 박사 팀의 센서 방식과 다르다.",
        ),
        cand(
            "배수 막힘 영상 학습 장치",
            similar=["D1"],
            difference="상용화에 성공한 기술과 달리 영상을 쓴다.",
        ),
        cand(
            "배수 막힘 영상 학습 장치",
            similar=["D1"],
            difference="https://example.org 의 방식과 다르다.",
        ),
    ],
)
def test_invented_names_urls_and_claims_are_dropped(item):
    kept, drops = check({"patent": [item]})
    assert kept == [] and drops == {"invented": 1}


def test_internal_ids_and_markers_are_cleaned_or_dropped():
    kept, drops = check(
        {
            "patent": [
                cand(
                    "배수 막힘 영상 학습 장치 [D1]",
                    similar=["D1"],
                    difference="D1 과 달리 영상을 학습한다.",
                )
            ]
        }
    )
    assert kept[0].title == "배수 막힘 영상 학습 장치"
    assert "D1" not in kept[0].difference
    kept, drops = check({"patent": [cand("scienceon:ABC-1 장치")]}, materials=[])
    assert kept == [] and drops == {"bad_shape": 1}


def test_dropped_notice_lists_reasons():
    note = rules.dropped_notice({"same_existing": 2, "invented": 1})
    assert note is not None and note.startswith(
        "근거를 확인하지 못했거나 이미 있는 내용이라 뺀 후보 3개"
    )
    assert "같은 내용의 기존 건이 이미 있음 2개" in note
    assert rules.dropped_notice({}) is None


# ── 근거 항목 읽기 ───────────────────────────────────────
def test_basis_from_proposal_skips_empty_app_written_and_personal_items():
    values = {
        "title": "선로 배수 감지",
        "objective": ["배수 막힘을 조기에 찾는다."],
        "method": [],
        "overlap_review": ["유사과제 판정 문구"],  # 앱이 쓴 칸 — 근거 아님
        "proposer_name": "가상 이름",  # 개인정보 — 근거 아님
    }
    basis = rules.basis_from_values(PROPOSAL, values, rules.PROPOSAL_BASIS_KEYS, chars=800)
    assert [(b.key, b.title) for b in basis] == [("title", "연구과제명"), ("objective", "연구목적")]


def test_basis_from_plan_skips_own_lines_and_app_tables():
    values = {
        "project_title": "선로 배수 감지",
        "effect_technical": ["감지 기술을 확보한다.", "예상 성과(안): 특허 「배수 감지 장치」"],
        "prior_research": [{"org": "가상기관", "content": "선행", "usage": ""}],
        "dissemination": ["예상 성과(안): 특허 「배수 감지 장치」 출원 검토"],
    }
    basis = rules.basis_from_values(PLAN, values, rules.PLAN_BASIS_KEYS, chars=800)
    assert [b.key for b in basis] == ["project_title", "effect_technical"]
    assert basis[1].text == "감지 기술을 확보한다."


def test_basis_from_idea():
    req = ProposalRequest(
        current_state="배수로가 막힌다",
        root_cause="낙엽",
        limitation="순회 점검뿐",
        goal="조기 감지",
        title_hint="",
    )
    basis = rules.basis_from_idea(req, chars=800)
    assert [b.key for b in basis] == ["current_state", "root_cause", "limitation", "goal"]
    assert rules.project_title(basis, "idea") == "배수로가 막힌다"
    assert "조기 감지" in rules.search_query(basis, "idea")


def test_pick_materials_takes_patents_and_papers_only():
    docs = [
        (
            Document(
                doc_id="kipris_kr:1", source="kipris_kr", doc_type="patent", title="특허 하나"
            ),
            "",
        ),
        (
            Document(doc_id="scienceon:2", source="scienceon", doc_type="paper", title="논문 하나"),
            "발췌",
        ),
        (Document(doc_id="ntis:3", source="ntis", doc_type="rnd_project", title="과제"), ""),
        (
            Document(
                doc_id="alio:4",
                source="alio",
                doc_type="paper",
                title="사내 논문",
                visibility="internal",
            ),
            "",
        ),
    ]
    got = rules.pick_materials(docs, limits=SearchLimits(), chars=400, internal_ok=False)
    assert [(m.marker, m.branch, m.title) for m in got] == [
        ("D1", "patent", "특허 하나"),
        ("D2", "paper", "논문 하나"),
    ]
    got = rules.pick_materials(docs, limits=SearchLimits(patent=0), chars=400, internal_ok=True)
    assert [m.title for m in got] == ["논문 하나", "사내 논문"]


# ── 고르기·저장 규칙 ─────────────────────────────────────
def _content(**extra):
    kept, _ = check(
        {
            "patent": [
                cand("배수 막힘 영상 학습 장치", similar=["D1"], difference="영상을 학습한다.")
            ],
            "paper": [cand("배수로 영상 학습 감지 연구"), cand("배수로 막힘 사례 분석 연구")],
        }
    )
    return {"candidates": [c.model_dump(mode="json") for c in kept], "chosen": [], **extra}


def test_checked_choice_keeps_order_and_rejects_unknown():
    content = rules.read_content(_content())
    assert rules.checked_choice(content, ["paper-2", "patent-1", "paper-2"]) == [
        "patent-1",
        "paper-2",
    ]
    with pytest.raises(rules.OutcomesInputError):
        rules.checked_choice(content, ["paper-9"])
    with pytest.raises(rules.OutcomesInputError):
        rules.checked_choice(content, "patent-1")


def test_guard_refuses_create_and_keeps_everything_but_the_choice():
    current = _content()
    with pytest.raises(GuardRejected):
        rules.guard_content(None, current)
    forged = {
        **current,
        "candidates": [],
        "chosen": ["paper-1"],
        "search": {"found": {"patent": 99}},
    }
    saved = rules.guard_content(current, forged)
    assert saved["candidates"] == current["candidates"]
    assert saved["chosen"] == ["paper-1"]
    assert "search" not in saved or saved.get("search") == current.get("search")
    with pytest.raises(GuardRejected):
        rules.guard_content(current, {"chosen": ["made-up"]})


def test_plan_lines_only_for_chosen_and_merge_is_idempotent():
    content = rules.read_content(_content())
    content = content.model_copy(update={"chosen": ["patent-1", "paper-2"]})
    effect, use = chosen_lines(OutcomesSettings(), content)
    lines = {rules.EFFECT_KEY: effect, rules.USE_KEY: use}
    assert lines[rules.EFFECT_KEY] == [
        "예상 성과(안): 특허 「배수 막힘 영상 학습 장치」",
        "예상 성과(안): 논문 「배수로 막힘 사례 분석 연구」",
    ]
    assert lines[rules.USE_KEY][0].endswith("출원 검토") and lines[rules.USE_KEY][1].endswith(
        "게재 검토"
    )
    assert not any("배수로 영상 학습 감지 연구" in ln for ln in lines[rules.EFFECT_KEY])
    values = {"effect_technical": ["기존 문장"], "final_goal": ["목표"]}
    merged, added = rules.merge_plan_values(values, lines)
    assert merged["effect_technical"][0] == "기존 문장" and len(merged["effect_technical"]) == 3
    assert merged["final_goal"] == ["목표"] and added == 4
    again, added = rules.merge_plan_values(merged, lines)
    assert again == merged and added == 0
