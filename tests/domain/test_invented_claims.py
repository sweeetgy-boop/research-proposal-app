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
]

DROPPED = [
    # 1. 출처 — 출처 구절이 원문에 없음
    ("국제철도연맹 보고서에 따르면 배수 불량이 탈선 원인의 절반을 차지함.", "source"),
    ("시험연구 조사 결과 막힘이 잦은 것으로 나타남.", "source"),
    ("발표 자료에 막힘 원인이 정리되어 있음.", "source"),
    # 2. 한글 수사·배수
    ("점검 시간이 두 배 빨라짐.", "korean_number"),
    ("점검 효율이 2배 높아짐.", "korean_number"),
    ("배수 점검을 수십 건 수행함.", "korean_number"),
    ("막힘의 절반이 겨울에 생김.", "korean_number"),
    # 3. 수치 — 같은 값·같은 단위만
    ("연간 15,000건의 점검 기록이 쌓임.", "number"),
    ("점검 시간이 3% 줄어듦.", "number"),
    ("배수로 막힘이 연간 55건 발생함.", "number"),
    # 4. 기관·회사
    ("현대로템과 협력해 감지 장치를 개발함.", "org"),
    ("국토교통부 지침에 맞춰 수행함.", "org"),
    ("국제철도연맹 기준을 적용함.", "org"),
    ("UIC 기준을 적용함.", "org"),
    ("시험㈜가 장치를 납품함.", "org"),
    ("(주)시험기술이 장치를 납품함.", "org"),
    # 5. 정책·법령 이름
    ("철도시설 개선방안을 반영함.", "policy_name"),
    ("디지털뉴딜을 추진함.", "policy_name"),
    ("궤도관리법을 따름.", "policy_name"),
    ("시험선로 정비계획에 반영함.", "policy_name"),
    # 6. 실적형 표현
    ("국내 최초로 적용함.", "superlative"),
    ("세계적 수준의 감지 기술을 확보함.", "superlative"),
    ("유일한 배수 감지 방식임.", "superlative"),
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
