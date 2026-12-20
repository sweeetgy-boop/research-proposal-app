"""특허 문서 규칙 (ADR 0104, `domain/rules/patents.py`) — 순수 함수.

선행 특허 표(검색 결과 그대로·발명자 이름 없음·특허만·internal), AI 글 검사(지어낸 수치·실험
결과·근거
없는 효과·구성요소 이름은 기관이 아님), 대비 분석·신고서·청구항 검증, 발명자·기여도 빈칸, 공용 저장
경로
규칙, "변리사 검토용 초안" 표시. 글은 모두 지어낸 것이다.
"""

from __future__ import annotations

import json

import pytest

from rra.domain.models import Document
from rra.domain.models.patents import (
    REVIEW_BANNER,
    DisclosureContent,
    PatentBasis,
    PatentsSettings,
    PriorArtComparison,
    PriorArtContent,
    PriorArtPatent,
    SpecContent,
)
from rra.domain.rules import patents as r
from rra.domain.rules.project_docs import GuardRejected

S = PatentsSettings()
BASIS = [
    PatentBasis(key="title", title="연구과제명", text="선로 배수 막힘 영상 감지"),
    PatentBasis(key="objective", title="연구목적", text="배수로 막힘을 영상으로 조기에 감지한다."),
    PatentBasis(key="method", title="연구방법", text="카메라 영상을 분석해 막힘 정도를 판단한다."),
    PatentBasis(
        key="expected_technology",
        title="기술적 측면",
        text="배수로 점검 시간을 줄이고 침수 피해를 예방한다.",
    ),
]
NO_EFFECT_BASIS = [b for b in BASIS if b.key in ("title", "method")]


def patent(n: int, **kw) -> PriorArtPatent:
    base = {
        "ref": f"ref{n}",
        "marker": f"D{n}",
        "number": "",
        "title": f"배수 감지 장치 {n}",
        "applicant": "가상기술 주식회사",
        "gist": "센서로 배수 상태를 감지한다.",
    }
    return PriorArtPatent(**{**base, **kw})


# ── 선행 특허 표 ──────────────────────────────────────────
def test_pick_patents_keeps_search_text_as_is_and_only_patents():
    docs = [
        (
            Document(
                doc_id="kipris_kr:1020990000001",
                source="kipris_kr",
                doc_type="patent",
                title="배수 상태  감지 장치",
                abstract="배수로의 수위를 센서로 감지하는 장치.",
                application_no="1020990000001",
                raw={"applicants": ["가상기술 주식회사"], "inventors": ["홍길동"]},
            ),
            "청크 글",
        ),
        (Document(doc_id="scienceon:p1", source="scienceon", doc_type="paper", title="논문"), ""),
        (
            Document(
                doc_id="kipris_kr:1020990000002",
                source="kipris_kr",
                doc_type="patent",
                title="사내 배수 특허",
                visibility="internal",
            ),
            "",
        ),
    ]
    rows = r.pick_patents(docs, limit=10, gist_chars=300, internal_ok=False)
    assert len(rows) == 1  # 논문 빠짐, 공용 계정 범위에서 internal 빠짐
    row = rows[0]
    assert row.title == "배수 상태 감지 장치"
    assert row.gist == "배수로의 수위를 센서로 감지하는 장치."  # 초록 그대로
    assert row.number == "10-2099-0000001"
    assert row.applicant == "가상기술 주식회사"
    assert "홍길동" not in json.dumps(row.model_dump(), ensure_ascii=False)  # 발명자 이름 없음
    assert row.source_label == "KIPRIS 국내 특허" and row.marker == "D1"
    assert len(r.pick_patents(docs, limit=10, gist_chars=300, internal_ok=True)) == 2


def test_pick_patents_limit_and_dedup():
    docs = [
        (
            Document(
                doc_id=f"kipris_kr:{i}", source="kipris_kr", doc_type="patent", title="같은 제목"
            ),
            "",
        )
        for i in range(3)
    ] + [
        (
            Document(
                doc_id=f"kipris_kr:x{i}", source="kipris_kr", doc_type="patent", title=f"제목 {i}"
            ),
            "",
        )
        for i in range(5)
    ]
    rows = r.pick_patents(docs, limit=3, gist_chars=10, internal_ok=True)
    assert [p.title for p in rows] == ["같은 제목", "제목 0", "제목 1"]


def test_patent_number_shapes():
    def doc(no):
        return Document(
            doc_id="kipris_kr:x",
            source="kipris_kr",
            doc_type="patent",
            title="t",
            application_no=no,
        )

    assert r.patent_number(doc("1020240012345")) == "10-2024-0012345"
    assert r.patent_number(doc("12345")) == "12345"
    assert r.patent_number(doc(None)) == ""


# ── AI 글 검사 ───────────────────────────────────────────
ALLOWED = [b.text for b in BASIS]


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("배수로 막힘을 영상으로 조기에 감지한다.", None),
        ("제어부와 판단부와 승강 기구를 둔다.", None),
        ("막힘 감지 정확도를 37% 높인다.", "invented"),  # 지어낸 수치
        ("현장 시험 결과 막힘을 모두 찾았다.", "result"),  # 지어낸 시험 결과
        ("실증을 통해 효과가 입증되었다.", "result"),
        ("국토교통부와 함께 영상을 분석한다.", "invented"),  # 정부 부처는 기관 이름
        ("세계 최초로 막힘을 감지한다.", "invented"),  # 실적형 표현
    ],
)
def test_unsupported(text, reason):
    assert r.unsupported(text, ALLOWED) == reason


def test_listed_sign_of_that_name_is_not_a_number_and_component_is_not_an_org():
    signs = {"110": "감지부"}
    assert r.unsupported("감지부(110)는 카메라 영상을 분석한다.", ALLOWED, signs=signs) is None
    # 부호표가 없는 글(신고서·조사서)에서는 괄호 숫자도 수치다
    assert r.unsupported("감지부(110)는 카메라 영상을 분석한다.", ALLOWED) == "invented"


# 리뷰 재현 — 괄호 숫자로 지어낸 수치를 숨기는 길 (부호의 설명: 100 감시 장치, 110 감지부, 120
# 제어부)
EVASIONS = [
    "제어부(120)는 레일 온도가 임계값(60) 이상이면 경보한다.",
    "임계값(60) 이상이면 경보하는 제어부(120)를 포함하는 감시 장치.",
    "본 장치는 속도(300)에서도 카메라 영상을 분석한다.",
]
SPEC_SIGNS = {"100": "감시 장치", "110": "감지부", "120": "제어부"}


@pytest.mark.parametrize("text", EVASIONS)
def test_numbers_in_parens_are_checked_unless_they_are_that_components_sign(text):
    assert r.unsupported(text, ALLOWED, signs=SPEC_SIGNS) == "invented"
    assert r.unsupported(text, ALLOWED) == "invented"  # 신고서·조사서도
    # 괄호 없이 적어도 같다
    assert (
        r.unsupported(
            text.replace("(60)", " 60").replace("(300)", " 300"), ALLOWED, signs=SPEC_SIGNS
        )
        == "invented"
    )


@pytest.mark.parametrize(
    "text",
    [
        "실증 시험에서 오경보가 없었다.",
        "현장 시험 중 오경보는 발생하지 않았다.",
        "현장에 적용한 결과 오경보가 줄었다.",
        "시범 운영 결과 막힘을 모두 찾았다.",
        "현장 시험 결과 막힘을 모두 찾았다.",
        "실증을 통해 효과가 입증되었다.",
    ],
)
def test_experiment_or_field_result_claims_are_dropped(text):
    assert r.unsupported(text, ALLOWED) == "result"
    assert r.unsupported(text, [*ALLOWED, text]) is None  # 허용 글에 같은 서술이 있으면 통과


@pytest.mark.parametrize(
    "text",
    [
        "시험 중에 감지부가 신호를 보낸다.",
        "본 발명을 선로에 적용하여 막힘을 감지한다.",
        "카메라 영상을 분석한 결과에 따라 막힘 정도를 판단한다.",
    ],
)
def test_describing_operation_is_not_a_result_claim(text):
    assert r.result_claims(text, ALLOWED) == []


def test_effect_needs_shared_content_words():
    assert r.unsupported("배수로 점검 시간이 줄어든다.", ALLOWED, effect=True) is None
    assert r.unsupported("운전자의 피로가 줄어든다.", ALLOWED, effect=True) == "effect"


def test_long_text_is_checked_in_windows():
    long = " ".join(["카메라 영상을 분석한다."] * 80) + " 정확도 99% 달성."
    assert len(long) > 600
    assert r.unsupported(long, ALLOWED) == "invented"


# ── 조사서 검증 ───────────────────────────────────────────
def test_build_prior_art_checks_markers_and_sources():
    patents = [patent(1), patent(2)]
    data = {
        "summary": [
            "조사 대상 기술은 선로 배수 막힘 영상 감지이다.",
            "정확도가 37% 오른다.",
            "D1 을 보라 kipris_kr:1",
        ],
        "comparisons": [
            {
                "patent": "D2",
                "common": "센서로 배수 상태를 감지한다.",
                "difference": "과제는 카메라 영상을 분석한다.",
            },
            {"patent": "D1", "difference": "과제는 영상으로 조기에 감지한다."},
            {"patent": "D1", "difference": "다시 한 번."},  # 같은 특허 두 번
            {"patent": "D9", "difference": "검색 집합 밖."},
            {"patent": "D2", "difference": ""},
        ],
    }
    summary, comps, drops = r.build_prior_art(data, BASIS, patents)
    assert summary == ["조사 대상 기술은 선로 배수 막힘 영상 감지이다."]
    assert [c.ref for c in comps] == ["ref1", "ref2"]  # 표 순서
    assert comps[1].common == "센서로 배수 상태를 감지한다."
    assert drops["outside"] == 1 and drops["invented"] == 1
    assert drops["duplicate"] == 2  # D1 두 번째·D2 두 번째
    assert drops["bad_shape"] == 1  # 내부 번호가 섞인 문장


def test_difference_must_be_grounded_in_that_patent():
    data = {
        "comparisons": [{"patent": "D1", "difference": "그 특허는 국토교통부가 개발한 장치다."}]
    }
    _, comps, drops = r.build_prior_art(data, BASIS, [patent(1)])
    assert comps == [] and drops["invented"] == 1
    # 다른 특허(D2)의 글은 D1 대비 분석의 근거가 되지 않는다
    two = [patent(1), patent(2, applicant="가상전자", gist="수위를 초음파 72채널로 잰다.")]
    data = {
        "comparisons": [{"patent": "D1", "difference": "그 특허는 수위를 초음파 72채널로 잰다."}]
    }
    _, comps, drops = r.build_prior_art(data, BASIS, two)
    assert comps == [] and drops["invented"] == 1
    data = {
        "comparisons": [{"patent": "D2", "difference": "그 특허는 수위를 초음파 72채널로 잰다."}]
    }
    _, comps, _ = r.build_prior_art(data, BASIS, two)
    assert [c.ref for c in comps] == ["ref2"]


# ── 신고서 ────────────────────────────────────────────────
def test_disclosure_values_keep_inventors_and_contribution_blank():
    ai = {"invention_title": "선로 배수 막힘 영상 감지", "tech_field": ["영상 감지에 관한 것이다."]}
    values = r.disclosure_values(
        ai, patents=[patent(1, number="10-2099-0000001")], project_title="과제 가"
    )
    assert values["inventors"] == "" and values["contribution"] == ""
    assert values["disclosure_status"] == ""
    assert values["related_project"] == "과제 가"
    assert values["prior_art"] == ["「배수 감지 장치 1」 가상기술 주식회사 · 출원 10-2099-0000001"]
    assert set(values) == {k for k, *_ in r.DISCLOSURE_ITEMS}


def test_build_disclosure_drops_invented_and_ungrounded_effects():
    data = {
        "items": {
            "invention_title": "선로 배수 막힘 영상 감지",
            "problem": ["배수로 막힘을 영상으로 조기에 감지한다."],
            "effects": ["배수로 점검 시간을 줄인다.", "현장 실험 결과 고장이 절반으로 줄었다."],
            "embodiment": [
                "카메라 영상을 분석해 막힘 정도를 판단한다.",
                "처리 속도가 3배 빨라진다.",
            ],
            "inventors": "가상 발명자",
        }
    }
    values, drops = r.build_disclosure(data, BASIS, [patent(1)], [], S)
    assert values["effects"] == ["배수로 점검 시간을 줄인다."]
    assert values["embodiment"] == ["카메라 영상을 분석해 막힘 정도를 판단한다."]
    assert "inventors" not in values
    assert drops["invented"] == 2  # 절반·3배


def test_build_disclosure_without_effect_basis_leaves_effects_empty():
    data = {"items": {"effects": ["카메라 영상을 분석해 막힘을 줄인다."]}}
    values, drops = r.build_disclosure(data, NO_EFFECT_BASIS, [], [], S)
    assert values["effects"] == [] and drops["effect"] == 1


def test_background_may_use_prior_patent_text_but_problem_may_not():
    data = {
        "items": {
            "background": ["센서로 배수 상태를 감지한다."],
            "problem": ["센서로 배수 상태를 감지한다."],
        }
    }
    values, _ = r.build_disclosure(data, BASIS, [patent(1, applicant="가상기술 주식회사")], [], S)
    assert values["background"] == ["센서로 배수 상태를 감지한다."]
    assert values["problem"] == ["센서로 배수 상태를 감지한다."]  # 수치·이름이 없는 문장은 통과
    data = {"items": {"problem": ["가상기술 주식회사의 장치는 비싸다."]}}
    values, drops = r.build_disclosure(data, BASIS, [patent(1)], [], S)
    assert values["problem"] == [] and drops["invented"] == 1


# ── 청구항 ────────────────────────────────────────────────
CLAIM_SIGNS = {"110": "감지부"}


def claim(
    n, kind="independent", refers=None, text="카메라 영상을 분석하는 감지부(110)를 포함하는 장치."
):
    return {"n": n, "kind": kind, "refers": refers, "text": text}


def test_claims_renumber_and_check_refers():
    items = [
        claim(1),
        claim(2, "dependent", 9),  # 없는 청구항 인용 — 버림
        claim(3, "dependent", 1, "제1항에 있어서, 상기 감지부는 카메라 영상을 받는 장치."),
        claim(4, "dependent", 3, "상기 감지부는 막힘 정도를 판단하는 장치."),
    ]
    drops: dict[str, int] = {}
    claims = r.build_claims(items, ALLOWED, S, drops, signs=CLAIM_SIGNS)
    assert [(c.n, c.kind, c.refers) for c in claims] == [
        (1, "independent", None),
        (2, "dependent", 1),
        (3, "dependent", 2),
    ]
    assert claims[1].text.startswith("상기 감지부는")  # "제1항에 있어서" 는 떼고 refers 로만
    assert drops == {"bad_refers": 1}
    assert (
        r.claim_line(claims[1])
        == "【청구항 2】 제1항에 있어서, 상기 감지부는 카메라 영상을 받는 장치."
    )


def test_independent_claims_are_capped_at_three():
    drops: dict[str, int] = {}
    claims = r.build_claims([claim(i) for i in range(1, 6)], ALLOWED, S, drops, signs=CLAIM_SIGNS)
    assert len(claims) == 3 and drops["over_limit"] == 2


def test_no_independent_claim_means_no_claims():
    drops: dict[str, int] = {}
    assert r.build_claims([claim(1, "dependent", 1)], ALLOWED, S, drops) == []


def test_invented_claim_is_dropped():
    drops: dict[str, int] = {}
    claims = r.build_claims(
        [claim(1, text="정확도 99%의 감지부(110)를 포함하는 장치.")],
        ALLOWED,
        S,
        drops,
        signs=CLAIM_SIGNS,
    )
    assert claims == [] and drops["invented"] == 1


def test_build_spec_runs_on_disclosure_values_and_checks_signs():
    values = r.disclosure_values(
        {
            "solution": ["카메라 영상을 분석해 막힘 정도를 판단한다."],
            "effects": ["배수로 점검 시간을 줄인다."],
            "embodiment": ["감지부가 카메라 영상을 받는다."],
        },
        patents=[],
        project_title="과제 가",
    )
    data = {
        "sections": {
            "solution": ["감지부(110)는 카메라 영상을 분석한다."],
            "effects": ["배수로 점검 시간이 줄어든다.", "운전자의 피로가 줄어든다."],
            "embodiment": ["시험 결과 오경보가 줄었음을 확인하였다."],
        },
        "reference_signs": [{"sign": "110", "name": "감지부"}, {"sign": "abc", "name": "x"}],
        "claims": [claim(1)],
    }
    sections, signs, claims, drops = r.build_spec(data, values, BASIS, S)
    assert sections["solution"] == ["감지부(110)는 카메라 영상을 분석한다."]
    assert sections["effects"] == ["배수로 점검 시간이 줄어든다."]
    assert sections["embodiment"] == []
    assert [s.sign for s in signs] == ["110"] and len(claims) == 1
    assert drops["effect"] == 1 and drops["result"] == 1 and drops["bad_sign"] == 1
    assert r.run_check(sections, signs, claims) == []


def test_build_spec_drops_sign_rows_not_in_disclosure_and_the_sentences_using_them():
    values = r.disclosure_values(
        {
            "solution": ["카메라 영상을 분석해 막힘 정도를 판단한다."],
            "embodiment": ["감시 장치는 감지부와 제어부로 이루어진다."],
        },
        patents=[],
        project_title="과제 가",
    )
    data = {
        "sections": {
            "solution": ["감시 장치(100)는 감지부(110)와 제어부(120)를 포함한다."],
            "embodiment": [
                *EVASIONS[:1],
                "감지부(110)는 카메라 영상을 받는다.",
                EVASIONS[2],
                "제어부(120)는 임계값(60)을 넘으면 알린다.",
            ],
        },
        "reference_signs": [
            {"sign": "100", "name": "감시 장치"},
            {"sign": "110", "name": "감지부"},
            {"sign": "120", "name": "제어부"},
            {
                "sign": "60",
                "name": "임계값",
            },  # 신고서·과제 글에 없는 이름 — 수치를 부호로 꾸미는 길
            {"sign": "300", "name": "속도"},
        ],
        "claims": [
            {"n": 1, "kind": "independent", "text": EVASIONS[1]},
            {
                "n": 2,
                "kind": "independent",
                "text": "감지부(110)와 제어부(120)를 포함하는 감시 장치.",
            },
        ],
    }
    sections, signs, claims, drops = r.build_spec(data, values, BASIS, S)
    assert [s.sign for s in signs] == ["100", "110", "120"]
    assert sections["solution"] == ["감시 장치(100)는 감지부(110)와 제어부(120)를 포함한다."]
    assert sections["embodiment"] == ["감지부(110)는 카메라 영상을 받는다."]
    assert [c.text for c in claims] == ["감지부(110)와 제어부(120)를 포함하는 감시 장치."]
    assert drops["bad_sign"] >= 2 + 2  # 부호표 두 줄 + 그 부호를 쓰는 문장·청구항
    assert r.sign_name_grounded("제1 감지부", ["감지부가 있다."])
    assert not r.sign_name_grounded("임계값", ["감지부가 있다."])


# ── 공용 저장 경로 규칙 ───────────────────────────────────
def prior_content() -> dict:
    return PriorArtContent(
        basis=BASIS,
        summary=["요약 하나."],
        patents=[patent(1, marker=""), patent(2, marker="")],
        comparisons=[PriorArtComparison(ref="ref1", difference="다르다.")],
    ).model_dump(mode="json")


def test_guards_refuse_creating_on_shared_paths():
    for guard in (r.guard_prior_art, r.guard_disclosure):
        with pytest.raises(GuardRejected):
            guard(None, {})
    with pytest.raises(GuardRejected):
        r.guard_spec(None, {}, settings=S, now_iso="t")


def test_prior_art_guard_takes_text_only_and_keeps_search_table():
    current = prior_content()
    sent = {
        "summary": ["고친 요약."],
        "comparisons": [{"ref": "ref2", "common": "같다.", "difference": "고친 차이."}],
        "patents": [{"ref": "x", "title": "지어낸 특허"}],
        "search": {"queries": ["바꾼 검색어"]},
    }
    out = r.guard_prior_art(current, sent)
    assert out["summary"] == ["고친 요약."]
    assert out["comparisons"] == [{"ref": "ref2", "common": "같다.", "difference": "고친 차이."}]
    assert [p["title"] for p in out["patents"]] == ["배수 감지 장치 1", "배수 감지 장치 2"]
    assert out["search"] == current["search"] and out["banner"] == REVIEW_BANNER
    with pytest.raises(GuardRejected):  # 표에 없는 특허의 대비 분석
        r.guard_prior_art(current, {"comparisons": [{"ref": "nope", "difference": "x"}]})
    with pytest.raises(GuardRejected):
        r.guard_prior_art(current, {"summary": "가" * 3000})


def test_disclosure_guard_keeps_inventors_blank_and_app_items():
    values = r.disclosure_values(
        {"tech_field": ["기술 분야."]}, patents=[patent(1)], project_title="과제 가"
    )
    current = DisclosureContent(basis=BASIS, values=values).model_dump(mode="json")
    sent = {
        "values": {
            "tech_field": ["고친 기술 분야."],
            "disclosure_status": "2026년 학회에서 발표함",
            "inventors": "가상 발명자 1, 가상 발명자 2",
            "contribution": "50:50",
            "prior_art": ["지어낸 선행기술"],
            "related_project": "바꾼 과제",
        }
    }
    out = r.guard_disclosure(current, sent)["values"]
    assert out["tech_field"] == ["고친 기술 분야."]
    assert out["disclosure_status"] == "2026년 학회에서 발표함"
    assert out["inventors"] == "" and out["contribution"] == ""
    assert out["prior_art"] == values["prior_art"] and out["related_project"] == "과제 가"


def test_spec_guard_rechecks_and_validates_shape():
    current = SpecContent(
        basis=["감지부"],
        sections={"embodiment": ["감지부(110)가 있다."]},
        reference_signs=[{"sign": "110", "name": "감지부"}],
        claims=[{"n": 1, "kind": "independent", "text": "감지부(110)를 포함하는 장치."}],
    ).model_dump(mode="json")
    sent = {
        "sections": {"embodiment": ["감지부(110)가 있고 판단부(110)가 있다."]},
        "reference_signs": [{"sign": "110", "name": "감지부"}, {"sign": "", "name": ""}],
        "claims": [
            {"kind": "independent", "text": "감지부(110)를 포함하는 장치."},
            {"kind": "dependent", "refers": 1, "text": "상기 감지부는 영상을 받는 장치."},
        ],
        "check": [],  # 앱 칸 — 무시하고 다시 점검
    }
    out = r.guard_spec(current, sent, settings=S, now_iso="2026-12-21T00:00:00+00:00")
    assert [i["code"] for i in out["check"]] == ["sign_names"]
    assert out["checked_at"] == "2026-12-21T00:00:00+00:00"
    assert [c["n"] for c in out["claims"]] == [1, 2] and len(out["reference_signs"]) == 1
    with pytest.raises(GuardRejected, match="부호는"):
        r.guard_spec(
            current, {"reference_signs": [{"sign": "십", "name": "x"}]}, settings=S, now_iso="t"
        )
    with pytest.raises(GuardRejected, match="종속항"):
        r.guard_spec(
            current,
            {
                "claims": [
                    {"kind": "independent", "text": "가"},
                    {"kind": "dependent", "refers": 2, "text": "나"},
                ]
            },
            settings=S,
            now_iso="t",
        )
    with pytest.raises(GuardRejected, match="독립항"):
        r.guard_spec(
            current,
            {"claims": [{"kind": "dependent", "refers": 1, "text": "가"}]},
            settings=S,
            now_iso="t",
        )


# ── "변리사 검토용 초안" — 모든 출력 ────────────────────────
def test_every_content_model_carries_the_review_banner():
    for model in (PriorArtContent(), DisclosureContent(), SpecContent()):
        assert model.banner == REVIEW_BANNER
    assert REVIEW_BANNER == "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오"


def test_hwpx_values_fit_the_feature_forms():
    from rra.domain.rules import forms as form_rules

    pc = PriorArtContent.model_validate(prior_content())
    form_rules.normalize(r.PRIOR_ART_FORM, r.prior_art_hwpx(pc))
    rows = r.prior_art_hwpx(pc)["comparisons"]
    assert rows[1]["difference"] == r.NO_COMPARISON  # 대비 분석 없는 특허
    dc = DisclosureContent(values={"inventors": "누군가"})
    assert form_rules.normalize(r.DISCLOSURE_FORM, r.disclosure_hwpx(dc))["inventors"] == ""
    sc = SpecContent(claims=[{"n": 1, "kind": "independent", "text": "장치."}])
    vals = form_rules.normalize(r.SPEC_FORM, r.spec_hwpx(sc))
    assert vals["claims"] == ["【청구항 1】 장치."]
    assert r.spec_notices(sc, None)[0].startswith("도면은 직접 그려 주십시오")
