"""지어낸 주장 검사 (ADR 0099) — 갈래마다 재현 문장(버림)과 정상 다듬기 문장(남김).
자료는 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.domain.rules.invented_claims import REASONS, invented

# 사용자 원문 (허용 글) — 흔한 표현 "내부 기준에 따라" 를 넣었다: 문서 어딘가에 근거 낱말이 있다는
# 것으로 지어낸 출처가 통과하면 안 된다
ORIGINAL = [
    "배수로 막힘이 연간 40건 발생함.",
    "점검은 내부 기준에 따라 사람이 함.",
    "2025년 통계에 따르면 연간 40건 발생함.",
    "시험 선로 3단계 구간을 점검함.",
    "15,000",
    "「시험 안전 지침」 개정이 필요함.",
    "철도안전법 준수가 필요함.",
    "KTX 운행 구간에서 점검함.",
    "한 번에 두 구간을 점검함.",
    "연구 결과를 현장에 적용함.",
    "최종 보고서를 작성함.",
    "국토교통부 통계에 따르면 막힘이 늘어남.",
]

DROPPED = [
    # 1. 출처 — 출처 구절이 원문에 없음
    ("국제철도연맹 보고서에 따르면 배수 불량이 탈선 원인의 절반을 차지함.", "source"),
    ("시험연구원이 조사한 결과 막힘이 잦은 것으로 나타남.", "source"),
    ("막힘이 잦음(시험기관 통계, 2024).", "source"),
    ("출처: 시험 연감", "source"),
    ("시험학회가 밝힌 바와 같이 막힘이 잦음.", "source"),
    # 2. 한글 수사·배수
    ("점검 시간이 두 배 빨라짐.", "korean_number"),
    ("점검 효율이 2배 높아짐.", "korean_number"),
    ("배수 점검을 수십 건 수행함.", "korean_number"),
    ("막힘의 절반이 겨울에 생김.", "korean_number"),
    ("점검 기록이 만오천 건 쌓임.", "korean_number"),
    ("점검 시간이 삼 퍼센트 줄어듦.", "korean_number"),
    ("막힘이 사십 건 발생함.", "korean_number"),
    ("점검 시간을 반으로 줄임.", "korean_number"),
    # 3. 수치 — 같은 값·같은 단위만
    ("연간 15,000건의 점검 기록이 쌓임.", "number"),
    ("점검 시간이 3% 줄어듦.", "number"),
    ("배수로 막힘이 연간 55건 발생함.", "number"),
    # 4. 기관·회사
    ("현대로템과 협력해 감지 장치를 개발함.", "org"),
    ("시험교통부 지침에 맞춰 수행함.", "org"),
    ("국제철도연맹 기준을 적용함.", "org"),
    ("UIC 기준을 적용함.", "org"),
    ("시험㈜가 장치를 납품함.", "org"),
    ("(주)시험기술이 장치를 납품함.", "org"),
    ("연방철도국 기준을 따름.", "org"),
    ("현대로템이 개발한 장치를 씀.", "org"),
    ("시험정밀이 납품한 센서를 씀.", "org"),
    # 5. 정책·법령 이름
    ("철도시설 개선방안을 반영함.", "policy_name"),
    ("디지털뉴딜을 추진함.", "policy_name"),
    ("궤도관리법을 따름.", "policy_name"),
    ("시험선로 정비계획에 반영함.", "policy_name"),
    ("궤도보수 법에 따라 수행함.", "policy_name"),
    ("한국판 뉴딜을 추진함.", "policy_name"),
    ("디지털 뉴딜을 추진함.", "policy_name"),
    # 6. 실적형 표현
    ("국내 최초로 적용함.", "superlative"),
    ("세계적 수준의 감지 기술을 확보함.", "superlative"),
    ("유일한 배수 감지 방식임.", "superlative"),
    ("국내 처음으로 적용함.", "superlative"),
    ("유례없는 감지 성능을 보임.", "superlative"),
]

KEPT = [
    *ORIGINAL,  # 원문 그대로의 문장은 늘 남는다
    "배수로 막힘이 연간 40건 발생하고 있음.",
    "2025년 통계에 따르면 막힘이 연간 40건임.",
    "점검은 내부 기준에 따라 사람이 수행함.",
    "철도안전법을 준수함.",
    "KTX 운행 구간을 점검함.",
    "사업 추진 체계를 마련함.",
    "개선 방안 마련이 필요함.",
    "관계 부서와 협력해 점검함.",
    "현장 점검 방법을 개선함.",
    "3단계로 나누어 수행함.",
    "「시험 안전 지침」을 고칠 필요가 있음.",
    "한 번에 두 구간을 살펴봄.",
    # 검토자 재현 — 일반 명사 쓰임·조사만 바꾼 다듬기·기술 약어는 남는다
    "연구 결과는 현장 업무에 적용함.",
    "결과를 정리하여 최종 보고서를 작성함.",
    "통계 분석 기법을 활용함.",
    "성과 발표회를 개최함.",
    "국토교통부의 통계에 따르면 막힘이 늘어남.",
    "AI 기반 분석으로 막힘을 찾음.",
    "CCTV 영상으로 배수로를 살핌.",
    "IoT 센서와 GPS 위치로 구간을 기록함.",
    "현장 직원이 개발한 점검표를 씀.",
    "관련 법에 따라 수행함.",
    "철도안전 법을 준수함.",  # 원문의 "철도안전법" 을 띄어 쓴 것
]


@pytest.mark.parametrize(("sentence", "reason"), DROPPED)
def test_invented_claims_are_dropped(sentence, reason):
    assert reason in REASONS
    assert invented(sentence, ORIGINAL) == reason


@pytest.mark.parametrize("sentence", KEPT)
def test_faithful_polishing_is_kept(sentence):
    assert invented(sentence, ORIGINAL) is None


def test_reviewer_reproduction_with_a_common_basis_phrase():
    """검토자 재현: 원문에 '내부 기준에 따라' 가 있어도 지어낸 출처·통계·회사 이름은 남지 않는다."""
    for sentence in (
        "국제철도연맹 보고서에 따르면 배수 불량이 탈선 원인의 절반을 차지함.",
        "연간 15,000건의 점검 기록이 쌓임.",
        "현대로템과 협력해 감지 장치를 개발함.",
    ):
        assert invented(sentence, ["점검은 내부 기준에 따라 사람이 함.", "15,000"]) is not None


def test_facts_and_terms_widen_what_is_allowed():
    from rra.domain.models.table_fact import TableFact

    sentence = "한국철도공사 자료에 따르면 2023년 1,512대 운행함."
    assert invented(sentence, ORIGINAL) is not None
    fact = TableFact(
        item="운행 차량", value=1512, value_text="1,512", doc_id="t-1", year=2023, unit="대"
    )
    assert invented("2023년 1,512대 운행함.", ORIGINAL, facts=[fact]) is None
    assert invented("2023년 1,512대 운행함.", ORIGINAL, facts=["2023년 1,512대"]) is None
    assert invented("한국철도공사와 협력해 점검함.", ORIGINAL) == "org"
    assert invented("한국철도공사와 협력해 점검함.", ORIGINAL, terms=["한국철도공사"]) is None
    assert invented("SRT 구간을 점검함.", ORIGINAL, terms=["SRT"]) is None


# ── 조사가 붙은 한글 수사 (2026-12-21, B2 검토에서 드러남) ──────────


@pytest.mark.parametrize(
    "text",
    [
        "특허 두 건을 확보한 실적이 있음.",
        "점검 시간이 두 배로 줄어듦.",
        "세 가지씩 점검함.",
        "사십 건을 처리함.",
        "고장이 세 번이나 줄었음.",
        "현장 직원 다섯 명에게 시범 적용함.",
        "세 곳에서도 시범 운영함.",
        "점검 시간이 두 배만큼 줄어듦.",
        "효율이 두 배이상 개선됨.",
        "특허 두 건으로는 부족함.",
        "세 번이라는 시험을 거침.",
        "사십 퍼센트를 줄임.",
    ],
)
def test_korean_counts_with_particles_are_caught(text):
    from rra.domain.rules.invented_claims import invented

    assert invented(text, ["원문에는 이런 수가 없다"]) == "korean_number"


@pytest.mark.parametrize(
    "text",
    [
        "한 해에 걸쳐 시범 운영함.",
        "일 년에 걸쳐 점검함.",
        "새 장치를 개발함.",
        "두 단계로 나눔.",
        "냉난방 열원을 개선함.",
        "열원 장치를 교체함.",
        "세원 확보 방안을 찾음.",
        "두 개발 과제를 비교함.",
        "개선한 곳에서 점검함.",
        "두 번째 단계로 넘어감.",
    ],
)
def test_ordinary_words_are_not_counts(text):
    from rra.domain.rules.invented_claims import korean_numbers

    assert korean_numbers(text) == []


def test_counts_in_the_allowed_text_pass():
    from rra.domain.rules.invented_claims import invented

    assert invented("특허 두 건을 확보함.", ["지난 과제에서 특허 두 건을 확보한 바 있음"]) is None


# ── 사람 이름·라틴 고유명사·주소·실적 주장·"○○원" 기관 (2026-12-21, ADR 0097 — B4 검토) ──
B4_ORIGINAL = [
    "선로 배수로 막힘을 영상으로 감지한다.",
    "연구원 내부 검토를 거쳐 현장에 적용한다.",
    "딥러닝 모델(Transformer)을 쓴다.",
]
B4_DROPPED = [
    ("홍길동 교수의 방법과 다르다.", "person"),
    ("김철수 박사 팀의 결과와 달리 영상을 쓴다.", "person"),
    ("이영희 연구원이 제안한 방식과 다르다.", "person"),
    ("박민수 님이 검토한다.", "person"),
    ("한국과학기술원 방식과 다르다.", "org"),
    ("가상산업기술원과 협력한다.", "org"),
    ("Siemens 연계 감지 장치", "latin_name"),
    ("영상 감지는 Hitachi 방식과 다르다.", "latin_name"),
    ("ChatGPT 로 정리한다.", "latin_name"),
    ("자세한 내용은 https://example.org/a 에 있다.", "url"),
    ("www.example.com 의 방식과 다르다.", "url"),
    ("상용화에 성공한 감지 기술이다.", "superlative"),
    ("특허 등록 완료된 기술을 쓴다.", "superlative"),
    ("논문 게재 확정된 방법이다.", "superlative"),
    ("국제 인증 획득 기술이다.", "superlative"),
]
B4_KEPT = [
    *B4_ORIGINAL,
    "연구원 내부 검토를 거친다.",
    "담당 연구원이 결과를 검토한다.",
    "책임연구원이 결과를 검토한다.",
    "현장 소장이 점검 결과를 확인한다.",
    "Transformer 기반 배수로 막힘 감지 장치",
    "Kalman 필터로 막힘 진행을 추정한다.",
    "IoT 센서와 CCTV 영상을 함께 쓴다.",
    "운영지원 체계를 둔다.",
    "인력 지원 방안을 마련한다.",
    "Deep learning based drain detection",  # 영문 문장 첫 낱말의 대문자
    "상용화를 목표로 한다.",
    "특허 출원을 검토한다.",
]


@pytest.mark.parametrize(("sentence", "reason"), B4_DROPPED)
def test_b4_names_urls_and_claims_are_dropped(sentence, reason):
    assert reason in REASONS
    assert invented(sentence, B4_ORIGINAL) == reason


@pytest.mark.parametrize("sentence", B4_KEPT)
def test_b4_ordinary_words_are_kept(sentence):
    assert invented(sentence, B4_ORIGINAL) is None


def test_b4_names_in_the_allowed_text_pass():
    allowed = [
        "홍길동 교수 팀과 협업한 경험이 있다.",
        "Siemens 장비를 쓰고 있다.",
        "https://example.org/a",
    ]
    assert invented("홍길동 교수의 방법과 다르다.", allowed) is None
    assert invented("siemens 장비와 다르다.", allowed) is None
    assert invented("https://example.org/a 에 있다.", allowed) is None


# ── 어림 수사·연구원 직급 호칭 (2026-12-21, ADR 0106 — C4 검토) ──
C4_ALLOWED = ["선로 배수로 막힘을 영상으로 판독한다.", "시험 구간 12곳에서 견주었다."]


@pytest.mark.parametrize(
    ("sentence", "reason"),
    [
        ("연간 수억 원을 아낄 수 있다.", "korean_number"),
        ("수백만 원이 줄었다.", "korean_number"),
        ("십여 곳에 설치했다.", "korean_number"),
        ("점검이 몇 배 빨라졌다.", "korean_number"),
        ("판독이 수 배 빨라졌다.", "korean_number"),
        ("수십여 건을 점검했다.", "korean_number"),
        ("이십여 년 동안 쌓인 기록이다.", "korean_number"),
        ("연구책임 홍길동 선임연구원이 맡았다.", "person"),
        ("홍길동 책임연구원이 개발을 이끌었다.", "person"),
        ("김철수 수석연구원이 검토했다.", "person"),
        ("이영희 주임연구원이 시험했다.", "person"),
    ],
)
def test_c4_approximate_counts_and_researcher_titles_are_dropped(sentence, reason):
    assert invented(sentence, C4_ALLOWED) == reason


@pytest.mark.parametrize(
    "sentence",
    [
        "수원역 구간에서 시험했다.",
        "막힘을 줄일 수 있다.",
        "몇 가지 방법을 견주었다.",
        "몇몇 구간에서 시험했다.",
        "수배 차량과는 관계없다.",
        "선임연구원이 결과를 검토했다.",
    ],
)
def test_c4_ordinary_words_are_kept(sentence):
    assert invented(sentence, C4_ALLOWED) is None


def test_c4_approximate_counts_in_the_allowed_text_pass():
    allowed = ["연간 수억 원의 보수 비용이 든다.", "십여 곳에서 시험했다."]
    assert invented("수억 원의 보수 비용이 든다.", allowed) is None
    assert invented("십여 곳에서 시험했다.", allowed) is None
