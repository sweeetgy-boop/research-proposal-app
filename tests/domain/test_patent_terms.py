"""도면 부호·용어 일치 점검 (ADR 0104, `domain/rules/patent_terms.py`) — 순수 함수, 모든 갈래.

같은 부호 다른 이름·같은 이름 다른 부호·부호의 설명에 없는 부호·쓰이지 않는 부호·청구항 용어 불일치,
부호 꼴 변형("10a"·"100-1"·"(10, 20)"), 이름 잡기(꾸밈 낱말·조사·여는 따옴표·부호의 설명 이름 안내).
글은 모두 지어낸 것이다.
"""

from __future__ import annotations

import pytest

from rra.domain.rules import patent_terms as t

TITLES = {"solution": "과제의 해결 수단", "embodiment": "구체적인 내용"}


def codes(issues) -> list[str]:
    return [i.code for i in issues]


def by(issues, code):
    return [i for i in issues if i.code == code]


# ── 부호 꼴 ─────────────────────────────────────────────
@pytest.mark.parametrize("sign", ["10", "110", "10a", "100-1", "10'", "9999"])
def test_sign_shapes(sign):
    assert t.is_sign(sign)


@pytest.mark.parametrize("text", ["", "12345", "10 mm", "a10", "10ab", "1-2-3", "제1"])
def test_not_signs(text):
    assert not t.is_sign(text)


def test_sign_variants_are_found_and_normalized():
    found = t.mentions("롤러(10A)와 지지대(100-1), 받침(10') 및 제1, 제2 롤러(10, 20)를 둔다.", "x")
    assert [(m.sign, m.name) for m in found] == [
        ("10a", "롤러"),
        ("100-1", "지지대"),
        ("10'", "받침"),
        ("10", ""),  # 괄호에 부호가 여럿 — 쓰였다고만 세고 이름과 묶지 않는다
        ("20", ""),
    ]


def test_full_width_parens_and_commas():
    found = t.mentions("본체（100）와 축(10，20)을 둔다.", "x")
    assert [m.sign for m in found] == ["100", "10", "20"]
    assert found[0].name == "본체"


def test_units_years_and_long_numbers_are_not_signs():
    assert t.mentions("길이(10 mm)·연도(2024년)·번호(12345)·비율(30%)", "x") == []


# ── 이름 잡기 ────────────────────────────────────────────
@pytest.mark.parametrize(
    ("before", "name"),
    [
        ("상기 제1 센서", "제1 센서"),  # 꾸밈 낱말 앞에서 멈춤, "제1" 은 이름
        ("영상을 촬영한 영상 처리부", "영상 처리부"),  # 어미로 끝나는 어절 앞에서 멈춤
        ("본 발명은 「선로 감시 장치", "선로 감시 장치"),  # 여는 따옴표가 이름의 시작
        ("신호를 내고 있고 감지부", "감지부"),
        ("온도 센서", "온도 센서"),  # "도" 로 끝나는 명사도 이름
        ("그리고 회전하는 구동 모터", "구동 모터"),
        ("센서,", ""),  # 문장 부호로 끝나면 이름 없음
    ],
)
def test_name_before(before, name):
    assert t.name_before(before) == name


def test_known_names_from_reference_list_win():
    # 어절 규칙만으로는 "회로" 의 끝 글자 때문에 끊길 수 있는 이름 — 부호의 설명 이름이 있으면
    # 그대로
    assert t.name_before("상기 제어 회로 기판", ["회로 기판"]) == "회로 기판"
    # 어절이 끊기지 않는 곳에서는 맞추지 않는다("광센서" 는 "센서" 가 아니다)
    assert t.name_before("광센서", ["센서"]) == "광센서"


def test_referred_terms():
    text = "상기 영상 처리부는 상기 카메라(10)로부터 영상을 받고, 상기 단계에서 상기 것을 둔다."
    assert t.referred_terms(text) == ["영상 처리부", "카메라"]  # 일반어(단계·것)는 빼고


def test_strip_structure_removes_figures_ordinals_and_claim_refs():
    text = "제1 센서(110)는 도 2에 보인 청구항 1의 제3항에 따른 3개 부품을 포함한다."
    out = t.strip_structure(text, {"110": "제1 센서"})
    assert "110" not in out and "도 2" not in out and "청구항" not in out and "제3항" not in out
    assert "제1" not in out
    assert "3개" in out  # 사실 수치는 남는다
    assert "정확도 99%" in t.strip_structure(
        "정확도 99%로 동작한다."
    )  # "도 99" 는 도면 번호가 아니다


SIGNS = {"100": "감시 장치", "110": "감지부", "120": "제어부"}


@pytest.mark.parametrize(
    "text",
    [
        "제어부(120)는 레일 온도가 임계값(60) 이상이면 경보한다.",
        "임계값(60) 이상이면 경보하는 제어부(120)를 포함하는 감시 장치.",
        "본 장치는 속도(300)에서도 감시한다.",
        "판단부(120)는 이상을 판단한다.",  # 부호표 이름(제어부)과 다른 이름
        "알림부(140)는 경보를 낸다.",  # 부호표에 없는 부호
    ],
)
def test_strip_structure_keeps_numbers_that_are_not_listed_signs_of_that_name(text):
    out = t.strip_structure(text, SIGNS)
    kept = [n for n in ("60", "300", "120", "140") if f"({n})" in text and n in out]
    unlisted = [n for n in ("60", "300", "140") if f"({n})" in text]
    assert set(unlisted) <= set(kept)
    if "판단부(120)" in text:
        assert "120" in out
    if "제어부(120)" in text:
        assert "제어부(120)" not in out and "제어부" in out  # 맞는 부호 괄호만 지운다


def test_strip_structure_without_signs_keeps_every_paren():
    # 신고서·조사서(부호 없는 글) — 괄호 숫자를 지우지 않는다
    assert "(120)" in t.strip_structure("제어부(120)는 판단한다.")
    assert "(120)" in t.strip_structure("제어부(120)는 판단한다.", {})


def test_strip_structure_multi_and_range_parens_need_all_listed():
    signs = {"10": "제1 롤러", "20": "제2 롤러", "30": "축"}
    assert "10" not in t.strip_structure("제1 및 제2 롤러(10, 20)를 둔다.", signs)
    assert "(10, 25)" in t.strip_structure("제1 및 제2 롤러(10, 25)를 둔다.", signs)


# ── 부호가 아닌 괄호·범위·구절 경계 ───────────────────────
def test_year_parens_are_not_signs_unless_listed():
    assert t.mentions("선행 문헌(2024)에 따르면 장치(100)가 있다.", "x")[0].sign == "100"
    assert [m.sign for m in t.mentions("선행 문헌(2024)에 따르면", "x")] == []
    assert [m.sign for m in t.mentions("받침대(2024)를 둔다.", "x", listed=["2024"])] == ["2024"]
    assert [m.sign for m in t.mentions("받침대(1850)를 둔다.", "x")] == [
        "1850"
    ]  # 연도 범위 밖은 부호


def test_line_head_enumeration_is_not_a_sign():
    assert [m.sign for m in t.mentions("(1) 첫째 장치(100)를 둔다.", "x")] == ["100"]
    assert [m.sign for m in t.mentions("가는 이렇다.\n(2) 둘째로 본체(10)를 둔다.", "x")] == ["10"]


def test_phrase_boundary_before_name():
    found = t.mentions("도 1에 도시된 바와 같이 장치(100)는 감지부(110)를 포함한다.", "x")
    assert [(m.sign, m.name) for m in found] == [("100", "장치"), ("110", "감지부")]
    assert t.mentions("선행 문헌에 따르면 장치(100)가 있다.", "x")[0].name == "장치"


def test_ranges_count_ends_and_listed_signs_between():
    listed = ["10", "20", "30", "40"]
    for text in ("롤러(10 내지 30)를 둔다.", "롤러(10~30)를 둔다."):
        assert sorted(m.sign for m in t.mentions(text, "x", listed=listed)) == ["10", "20", "30"]
    issues = t.check(
        {"embodiment": ["롤러(10~30)와 축(40)을 둔다."]}, [(x, f"부품{x}") for x in listed], []
    )
    assert by(issues, "unused_sign") == [] and by(issues, "undescribed_sign") == []


def test_has_term_uses_word_boundaries():
    assert not t.has_term("센서", "센서부는 신호를 낸다.")
    assert t.has_term("센서", "센서는 신호를 낸다.")
    assert t.has_term("센서", "센서들의 신호")
    assert t.has_term("영상 처리부", "영상처리부의 출력")
    assert not t.has_term("처리부", "영상처리부의 출력")


def test_claim_term_is_not_matched_inside_a_longer_word():
    issues = t.check(
        {"embodiment": ["센서부(10)가 있다."]}, [("10", "센서부")], ["상기 센서는 신호를 낸다."]
    )
    assert [i.name for i in by(issues, "claim_term")] == ["센서"]


def test_claim_component_missing_from_disclosure_and_project_text_is_a_warning():
    claims = ["카메라(110)와 레이저 거리 측정기(130)를 포함하는 장치."]
    sections = {"embodiment": ["카메라(110)와 레이저 거리 측정기(130)를 둔다."]}
    signs = [("110", "카메라"), ("130", "레이저 거리 측정기")]
    basis = ["카메라로 배수로를 촬영한다."]
    issues = t.check(sections, signs, claims, basis=basis)
    [i] = by(issues, "claim_unsupported")
    assert i.name == "레이저 거리 측정기" and "발명자 확인 필요" in i.message
    assert (
        by(t.check(sections, signs, claims), "claim_unsupported") == []
    )  # basis 가 없으면 보지 않는다
    assert (
        by(
            t.check(sections, signs, claims, basis=[*basis, "레이저 거리 측정기"]),
            "claim_unsupported",
        )
        == []
    )


# ── 갈래 ────────────────────────────────────────────────
GOOD_SECTIONS = {
    "solution": ["본 발명의 감시 장치(100)는 감지부(110)와 제어부(120)를 포함한다."],
    "embodiment": ["감지부(110)는 상태를 감지하고, 제어부(120)는 이상을 판단한다."],
}
GOOD_SIGNS = [("100", "감시 장치"), ("110", "감지부"), ("120", "제어부")]
GOOD_CLAIMS = [
    "상태를 감지하는 감지부(110); 및 상기 감지부의 신호로 이상을 판단하는 제어부(120)를 포함하는 "
    "감시 장치.",
    "상기 제어부는 판단 결과를 저장하는 감시 장치.",
]


def test_consistent_spec_has_no_issues():
    assert t.check(GOOD_SECTIONS, GOOD_SIGNS, GOOD_CLAIMS, titles=TITLES) == []


def test_same_sign_with_different_names():
    sections = {
        **GOOD_SECTIONS,
        "embodiment": ["판단부(120)는 감지부(110)의 신호로 이상을 판단한다."],
    }
    issues = t.check(sections, GOOD_SIGNS, GOOD_CLAIMS, titles=TITLES)
    [i] = by(issues, "sign_names")
    assert i.sign == "120" and i.values == ["제어부", "판단부"]
    assert "구체적인 내용" in i.where and "부호의 설명" in i.where
    assert "이름이 여러 개" in i.message


def test_reference_list_name_differs_from_body():
    issues = t.check(
        GOOD_SECTIONS, [("100", "감시 장치"), ("110", "센서부"), ("120", "제어부")], []
    )
    [i] = by(issues, "sign_names")
    assert i.sign == "110" and set(i.values) == {"감지부", "센서부"}


def test_same_name_with_different_signs():
    sections = {**GOOD_SECTIONS, "embodiment": ["감지부(130)는 두 번째 위치에 있다."]}
    issues = t.check(sections, [*GOOD_SIGNS, ("130", "감지부")], GOOD_CLAIMS, titles=TITLES)
    [i] = by(issues, "name_signs")
    assert i.name == "감지부" and i.values == ["110", "130"]


def test_spacing_does_not_make_a_different_name():
    sections = {"embodiment": ["영상 처리부(10)가 있고 영상처리부(10)는 영상을 받는다."]}
    assert by(t.check(sections, [("10", "영상 처리부")], []), "sign_names") == []


def test_sign_missing_from_reference_list():
    issues = t.check(
        GOOD_SECTIONS,
        GOOD_SIGNS,
        [*GOOD_CLAIMS, "상기 제어부(120)의 결과를 알리는 알림부(140)를 더 포함한다."],
    )
    [i] = by(issues, "undescribed_sign")
    assert i.sign == "140" and i.name == "알림부" and i.where == ["청구항 3"]


def test_listed_sign_never_used():
    issues = t.check(GOOD_SECTIONS, [*GOOD_SIGNS, ("130", "표시부")], GOOD_CLAIMS)
    [i] = by(issues, "unused_sign")
    assert i.sign == "130" and i.name == "표시부" and "쓰이지 않습니다" in i.message


def test_multi_sign_parens_count_as_used_without_names():
    sections = {"embodiment": ["제1 및 제2 롤러(10, 20)는 축(30)에 걸린다."]}
    issues = t.check(sections, [("10", "제1 롤러"), ("20", "제2 롤러"), ("30", "축")], [])
    assert issues == []  # 10·20 은 쓰였다(이름은 묶지 않아 이름 갈래에도 걸리지 않는다)


def test_variant_signs_are_distinct_from_their_base():
    sections = {"embodiment": ["롤러(10a)와 롤러(10b)는 축(10)에 걸린다."]}
    issues = t.check(sections, [("10", "축"), ("10a", "롤러"), ("10b", "롤러")], [])
    [i] = by(issues, "name_signs")  # 같은 이름 "롤러" 에 10a·10b — 알린다
    assert i.values == ["10a", "10b"]
    assert by(issues, "undescribed_sign") == []


def test_dash_sign_variant_in_list_and_body():
    sections = {"embodiment": ["보조 지지대(100-1)가 본체(100)를 받친다."]}
    assert t.check(sections, [("100", "본체"), ("100-1", "보조 지지대")], []) == []
    issues = t.check(sections, [("100", "본체")], [])
    assert [i.sign for i in by(issues, "undescribed_sign")] == ["100-1"]


def test_claim_component_missing_from_description():
    claims = [*GOOD_CLAIMS, "상기 표시부는 경보를 보여 주는 감시 장치."]
    issues = t.check(GOOD_SECTIONS, GOOD_SIGNS, claims, titles=TITLES)
    [i] = by(issues, "claim_term")
    assert i.name == "표시부" and i.where == ["청구항 3"] and "발명의 설명에 없습니다" in i.message


def test_claim_component_with_sign_missing_from_description():
    claims = ["측정 모듈(110)을 포함하는 장치."]  # 본문은 "감지부(110)" — 이름도 다르고 설명에 없다
    issues = t.check(GOOD_SECTIONS, GOOD_SIGNS, claims)
    assert "claim_term" in codes(issues) and "sign_names" in codes(issues)


def test_claim_term_found_in_description_regardless_of_spacing():
    sections = {"embodiment": ["영상처리부는 영상을 받는다."]}
    assert by(t.check(sections, [], ["상기 영상 처리부는 영상을 받는 장치."]), "claim_term") == []


def test_issue_order_follows_codes():
    sections = {"embodiment": ["판단부(120)와 감지부(130)가 있다.", "감지부(110)는 신호를 낸다."]}
    issues = t.check(
        sections,
        [("110", "감지부"), ("120", "제어부"), ("150", "덮개")],
        ["상기 알림부를 포함하는 장치."],
        basis=["감지부와 제어부"],
    )
    order = [t.CODES.index(c) for c in codes(issues)]
    assert order == sorted(order)
    assert set(codes(issues)) == set(t.CODES)


def test_counts():
    issues = t.check(GOOD_SECTIONS, [*GOOD_SIGNS, ("130", "표시부")], GOOD_CLAIMS)
    assert t.counts(issues)["unused_sign"] == 1
    assert set(t.counts([])) == set(t.CODES)
