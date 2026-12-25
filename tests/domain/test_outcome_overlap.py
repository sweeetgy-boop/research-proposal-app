"""다른 종류에 겹쳐 나온 같은 성과 (ADR 0122) — 이름 견주기 표와 `settle`. 자료는 지어낸 것이다."""

from __future__ import annotations

from itertools import permutations

import pytest
from pydantic import ValidationError

from rra.config_loader import feature_config
from rra.domain.models.outcome_kinds import KindCandidate
from rra.domain.models.outcomes import AcrossKindsRule, OutcomesSettings
from rra.domain.rules import outcome_kinds as kinds
from rra.domain.rules.outcome_overlap import same_outcome
from rra.settings import Settings


def config() -> OutcomesSettings:
    return feature_config(Settings(), "outcomes", OutcomesSettings)


CFG = config()

# 같은 성과 — 한 종류에만 남아야 한다
SAME = [
    # 배포 뒤 실제로 겹쳐 나온 것(지어낸 주제) 5건
    ("선로전환기 점검 기준 개정안", "선로전환기 점검 기준 개정(안)"),
    (
        "선로전환기 전류·동작시간 상시 측정 장치 시제품",
        "선로전환기 전류·동작시간 상시 측정 장치 시제품",
    ),
    ("선로전환기 동작 이상 조기 감지 분석 프로그램",) * 2,
    (
        "역사 내 유휴 공간 유형별 표준 임대 조건 산정 기준",
        "철도역사 내 유휴 공간 유형별 표준 임대 조건 산정 기준안",
    ),
    (
        "역사 내 유휴 공간 임대 협상 실무 가이드라인",
        "철도역사 내 유휴 공간 임대 협상 실무 가이드라인",
    ),
    # 꼬리
    ("배수로 점검 기준", "배수로 점검 기준 제·개정(안)"),
    ("배수로 점검 기준 제정안", "배수로 점검 기준 개정(안)"),
    ("배수로 점검 기준 초안", "배수로 점검 기준(안)"),
    ("배수로 점검 지침 보완(안)", "배수로 점검 지침"),
    ("배수로 점검 매뉴얼 작성", "배수로 점검 매뉴얼(안)"),
    ("승강장 조명 밝기 조절 장치안", "승강장 조명 밝기 조절 장치"),
    # 띄어쓰기·가운뎃점·조사·이어 주는 말
    ("역사 유휴공간 임대협상 가이드라인", "역사 유휴 공간 임대 협상 가이드라인"),
    ("선로전환기 점검기준 개정안", "선로 전환기 점검 기준"),
    ("역사 유휴공간 임대 협상 가이드라인", "역사 유휴 공간임대 협상 가이드라인"),
    (
        "철도역사 내 유휴공간 임대협상 가이드라인",
        "역사 내 유휴 공간 임대 협상 가이드라인(안)",
    ),
    ("선로전환기 전류ㆍ동작시간 측정 장치", "선로전환기 전류·동작시간 측정 장치"),
    ("선로전환기의 이상 감지 프로그램", "선로전환기 이상 감지 프로그램"),
    ("이상 감지를 위한 분석 프로그램", "이상 감지 분석 프로그램"),
    # 앞말
    ("철도 역사 냉방 운영 기준", "역사 냉방 운영 기준"),
    ("한국철도역사 냉방 운영 기준", "역사 냉방 운영 기준(안)"),
    ("고속 선로 점검 기준", "고속선로 점검 기준(안)"),
]

# 다른 성과 — 둘 다 남아야 한다
DIFFERENT = [
    # 배포 뒤 실제로 나온 것 가운데 정상인 것
    ("선로전환기 동작 이상 조기 감지 분석 방법", "선로전환기 동작 이상 조기 감지 분석 프로그램"),
    (
        "선로전환기 전류·동작시간 상시 측정 장치 시제품",
        "선로전환기 측정 장치 요구사양서 및 비침습적 설치 인터페이스 설계서",
    ),
    (
        "역사 내 유휴 공간 임대 협상 실무 가이드라인",
        "철도역사 내 유휴 공간 가치 평가 및 외부 임대 협상 근거 자료",
    ),
    ("역사 내 유휴 공간 가치 비교 절차 매뉴얼", "역사 내 유휴 공간 임대 협상 실무 가이드라인"),
    (
        "역사 내 유휴 공간 가치 비교 절차 매뉴얼",
        "철도역사 내 유휴 공간 가치 평가 및 외부 임대 협상 근거 자료",
    ),
    (
        "역사 내 유휴 공간 유형별 표준 임대 조건 산정 기준",
        "전국 역사 내 유휴 공간 통합 공간 데이터베이스",
    ),
    # 산출물이 다름
    ("배수로 막힘 영상 감지 장치", "배수로 막힘 영상 감지 프로그램"),
    ("배수로 막힘 영상 감지 장치", "배수로 막힘 영상 감지 장치 점검 매뉴얼"),
    ("배수로 점검 기준", "배수로 점검 매뉴얼"),
    ("배수로 점검 기준 개정안", "배수로 점검 기준 검토 자료"),
    ("배수로 점검 기준", "배수로 점검 기준 해설서"),
    ("배수로 점검 방법", "배수로 점검 방안"),
    ("배수로 점검 지침", "배수로 점검 지침 교육 자료"),
    ("승강장 조명", "승강장 조명 개선"),
    ("승강장 조명 제어 장치", "승강장 조명 제어 장치 개선(안)"),
    ("배수로 점검 개선방안", "배수로 점검 개선방법"),
    (
        "역사 내 유휴 공간 임대 조건 산정 기준",
        "역사 내 유휴 공간 임대 조건 산정 기준 해설서",
    ),
    # 산출물은 같지만 대상·내용이 다름
    ("상행 선로 유휴 공간 임대 조건 산정 기준", "하행 선로 유휴 공간 임대 조건 산정 기준"),
    (
        "상행 선로 옆 유휴 공간 유형별 표준 임대 조건 단계별 산정 기준",
        "하행 선로 옆 유휴 공간 유형별 표준 임대 조건 단계별 산정 기준",
    ),
    ("선로전환기 전류 측정 장치 시제품", "선로전환기 전압 측정 장치 시제품"),
    ("선로전환기 점검 기준 개정안", "선로전환기 교체 기준 개정안"),
    ("선로전환기 점검 기준", "선로전환기 점검 주기 기준"),
    ("역사 내 유휴 공간 임대 조건 산정 기준", "역사 외 유휴 공간 임대 조건 산정 기준"),
    ("역사 유휴 공간 임대 협상 자료", "차량기지 유휴 공간 임대 협상 자료"),
    ("비접촉 온도 측정 장치", "접촉 온도 측정 장치"),
    ("온도 측정 장치", "비접촉 온도 측정 장치"),
    ("철도 교량 점검 기준", "도로 교량 점검 기준"),
    ("철도역 냉방 기준", "역 냉방 기준"),
    ("고속철도역사 냉방 기준", "역사 냉방 기준"),
    ("하수도 점검 기준", "수도 점검 기준"),
    (
        "선로전환기 동작 이상 조기 감지 분석 프로그램",
        "선로전환기 동작 이상 조기 감지 분석 프로그램 2종",
    ),
    ("선로전환기 동작 이상 조기 감지 2차 분석 자료", "선로전환기 동작 이상 조기 감지 분석 자료"),
    ("점검 기준", "정비 기준"),
    # 독립 검토에서 잘못 뺀 것 — 긴 이름에 뜻 있는 낱말 하나가 더 붙음
    ("교량 받침 손상 점검 작업 안전 매뉴얼", "교량 받침 손상 점검 작업 매뉴얼"),
    ("차륜 답면 결함 검출 영상 학습 자료집", "차륜 답면 결함 검출 영상 자료집"),
    ("비탈면 붕괴 감지 센서 통신 모듈 시제품", "비탈면 붕괴 감지 센서 모듈 시제품"),
    ("터널 내부 환기 설비 야간 운전 제어 기준", "터널 내부 환기 설비 운전 제어 기준"),
    ("선로 유휴 공간 임대 조건 산정 기준", "상행 선로 유휴 공간 임대 조건 산정 기준"),
    # 같은 낱말, 다른 차례
    ("화물 열차 접근 작업자 경보 장치", "작업자 접근 화물 열차 경보 장치"),
    # 앞말이 기관 이름의 일부
    ("철도공사 안전 점검 기준", "공사 안전 점검 기준"),
    ("철도 공사 안전 점검 기준", "공사 안전 점검 기준"),
    ("한국철도공사 안전 점검 기준", "공사 안전 점검 기준"),
]


def same(a: str, b: str) -> bool:
    words = kinds.RULE_WORDS | frozenset(CFG.rule_words)
    return same_outcome(a, b, CFG.across_kinds, doc_words=words)


@pytest.mark.parametrize(("a", "b"), SAME)
def test_same_outcome_in_another_kind(a, b):
    assert same(a, b) and same(b, a)


@pytest.mark.parametrize(("a", "b"), DIFFERENT)
def test_a_different_outcome_stays(a, b):
    assert not same(a, b) and not same(b, a)


# 알고 두는 한계 — 규칙이 이렇게 답한다는 기록이지 바라는 답이 아니다
@pytest.mark.parametrize(
    ("a", "b", "answer"),
    [
        # 끝말을 다른 말로 쓰면 같은 성과여도 둘 다 남는다
        ("배수로 점검 매뉴얼", "배수로 점검 지침서", False),
        ("배수로 막힘 감지 장치", "배수로 막힘 감지 장치 시제품", False),
        # 없어도 되는 낱말 하나를 더 적었거나 차례만 바꾼 같은 성과도 둘 다 남는다
        (
            "역사 내 유휴 공간 유형별 임대 조건 산정 기준",
            "역사 내 유휴 공간 유형별 표준 임대 조건 산정 기준",
            False,
        ),
        ("배수로 영상 점검 기준", "영상 배수로 점검 기준", False),
    ],
)
def test_known_limits(a, b, answer):
    assert same(a, b) is same(b, a) is answer


def test_empty_or_tail_only_names():
    assert not same("", "배수로 점검 기준") and not same("", "")
    assert same("개정안", "개정안") and not same("개정안", "배수로 점검 기준 개정안")


def test_the_prefixes_come_from_the_config():
    c, d = "철도역사 냉방 기준", "역사 냉방 기준"
    assert same_outcome(c, d, AcrossKindsRule())
    assert not same_outcome(c, d, AcrossKindsRule(loose_prefixes=()))
    for bad in ({"word_overlap": 0.9}, {"loose_prefixes": ["역"]}, {"loose_prefixes": ["철 도"]}):
        with pytest.raises(ValidationError):
            AcrossKindsRule(**bad)


# ── 답을 모은 뒤 ───────────────────────────────────────────
def cand(kind: str, title: str) -> KindCandidate:
    return KindCandidate(id="", kind=kind, kind_label=kind, title=title)


PROJECTS = [
    (
        {
            "software": ["선로전환기 동작 이상 조기 감지 분석 프로그램"],
            "regulation": ["선로전환기 점검 기준 개정안"],
            "prototype": ["선로전환기 전류·동작시간 상시 측정 장치 시제품"],
            "facility": ["선로전환기 동작 이상 조기 감지 분석 방법"],
            "other": ["선로전환기 측정 장치 요구사양서 및 비침습적 설치 인터페이스 설계서"],
        },
        [
            ("facility", "선로전환기 점검 기준 개정(안)"),
            ("other", "선로전환기 전류·동작시간 상시 측정 장치 시제품"),
            ("other", "선로전환기 동작 이상 조기 감지 분석 프로그램"),
        ],
    ),
    (
        {
            "manual": [
                "역사 내 유휴 공간 임대 협상 실무 가이드라인",
                "역사 내 유휴 공간 가치 비교 절차 매뉴얼",
            ],
            "regulation": ["역사 내 유휴 공간 유형별 표준 임대 조건 산정 기준"],
            "decision": ["철도역사 내 유휴 공간 가치 평가 및 외부 임대 협상 근거 자료"],
            "other": ["전국 역사 내 유휴 공간 통합 공간 데이터베이스"],
        },
        [
            ("other", "철도역사 내 유휴 공간 유형별 표준 임대 조건 산정 기준안"),
            ("other", "철도역사 내 유휴 공간 임대 협상 실무 가이드라인"),
        ],
    ),
]


@pytest.mark.parametrize(("good", "extra"), PROJECTS)
def test_the_two_projects_seen_in_production(good, extra):
    """겹친 것만 빠지고, 종류의 답이 어떤 순서로 모여도 결과가 같다."""
    rows = [cand(k, t) for k, t in extra] + [cand(k, t) for k, ts in good.items() for t in ts]
    wanted = [(k, t) for k, ts in good.items() for t in ts]
    by_kind = [[r for r in rows if r.kind == k] for k in good]
    for order in permutations(by_kind):
        kept, drops = kinds.settle([r for group in order for r in group], CFG)
        assert [(c.kind, c.title) for c in kept] == wanted
        assert drops == {"duplicate": len(extra)}
    assert [c.id for c in kept if c.kind == "other"] == ["other-1"]


def test_other_gives_way_even_when_written_first():
    cfg = CFG.model_copy(update={"kinds": tuple(sorted(CFG.kinds, key=lambda k: k.key != "other"))})
    assert cfg.other_kinds()[0].key == "other"
    rows = [cand("other", "배수로 점검 기준안"), cand("regulation", "배수로 점검 기준")]
    kept, _ = kinds.settle(rows, cfg)
    assert [c.kind for c in kept] == ["regulation"]
    assert CFG.other_kinds()[-1].key == "other"  # 지금 설정의 순서로도 맨 뒤


@pytest.mark.parametrize("backwards", [False, True])
def test_a_right_and_a_product_with_the_same_name_both_stay(backwards):
    cfg = CFG
    if backwards:
        cfg = CFG.model_copy(update={"kinds": tuple(reversed(CFG.kinds))})
    name = "배수로 막힘 감지 덮개"
    rows = [cand(k, name) for k in ("prototype", "facility", "utility_design", "other")]
    kept, drops = kinds.settle(rows, cfg)
    product = "facility" if backwards else "prototype"  # 일반 종류끼리는 앞의 것만
    assert {c.kind for c in kept} == {product, "utility_design"}
    assert drops == {"duplicate": 2}
    # 권리 종류와 기타만 있으면 기타가 빠진다
    kept, drops = kinds.settle([cand("other", f"{name}(안)"), cand("utility_design", name)], cfg)
    assert [c.kind for c in kept] == ["utility_design"] and drops == {"duplicate": 1}


def test_what_counts_as_a_right_comes_from_the_config():
    flipped = [
        k.model_copy(update={"pre_filing": k.key == "facility"}) if k.key != "patent" else k
        for k in CFG.kinds
    ]
    cfg = CFG.model_copy(update={"kinds": tuple(flipped)})
    rows = [cand(k, "배수로 덮개") for k in ("prototype", "facility", "utility_design")]
    kept, _ = kinds.settle(rows, cfg)
    assert [c.kind for c in kept] == ["prototype", "facility"]


def test_the_cap_counts_only_what_is_left():
    rows = [cand("regulation", "배수로 점검 기준"), cand("other", "배수로 점검 기준안")]
    others = ["배수로 자료집", "배수로 시험 기록", "배수로 도면 묶음", "배수로 사진 묶음"]
    kept, drops = kinds.settle([*rows, *(cand("other", t) for t in others)], CFG)
    assert [c.title for c in kept if c.kind == "other"] == others[:3]
    assert drops == {"duplicate": 1, "over_limit": 1}


def test_a_name_cut_by_the_cap_does_not_push_out_a_later_one():
    names = ["배수로 자료집", "배수로 교재", "배수로 편람", "배수로 요령"]
    kept, drops = kinds.settle([*(cand("manual", t) for t in names), cand("other", names[3])], CFG)
    assert [(c.kind, c.title) for c in kept][-1] == ("other", names[3])
    assert drops == {"over_limit": 1}


def test_a_dropped_name_does_not_take_a_similar_one_with_it():
    """기타 [A, B] 에서 A 가 앞 종류와 겹쳐 빠져도 A 와 비슷한 B 는 남는다."""
    a = "배수로 막힘 감지 영상 분석 자료 묶음"
    b = "배수로 막힘 감지 영상 분석 자료 목록"
    kept, drops = kinds.settle([cand("other", a), cand("other", b)], CFG)
    assert [c.title for c in kept] == [a] and drops == {"duplicate": 1}  # 둘만 있으면 하나
    kept, drops = kinds.settle([cand("other", a), cand("other", b), cand("decision", a)], CFG)
    assert [(c.kind, c.title) for c in kept] == [("decision", a), ("other", b)]
    assert drops == {"duplicate": 1}


def test_document_words_from_the_config_are_used():
    rows = [cand("regulation", "역사 임대 협정문"), cand("other", "역사 임대 협정문 보완(안)")]
    assert len(kinds.settle(rows, CFG)[0]) == 2
    cfg = CFG.model_copy(update={"rule_words": (*CFG.rule_words, "협정문")})
    assert [c.kind for c in kinds.settle(rows, cfg)[0]] == ["regulation"]


def test_the_result_follows_the_written_order():
    cfg = CFG.model_copy(update={"kinds": tuple(sorted(CFG.kinds, key=lambda k: k.key != "other"))})
    rows = [cand("manual", "배수로 교재"), cand("other", "배수로 자료집")]
    assert [c.kind for c in kinds.settle(rows, cfg)[0]] == ["other", "manual"]
    assert [k.key for k in kinds.asking_order(cfg)][-1] == "other"


def test_the_prompt_names_only_the_kinds_asked_before():
    """앞선 종류만 알린다 — 두 호출이 같은 성과를 서로 미루어 양쪽에서 빠지지 않게."""
    every = kinds.asking_order(CFG)
    last = kinds.batches(every, CFG.kinds_per_call)[-1]
    text = kinds.build_kinds_prompt([], last, every=every)
    told = text.split("[다른 곳에서 따로 묻는 종류")[1].split("[출력]")[0]
    for k in every:
        assert (k.label in told) is (k not in last)
    assert text.count('right="yes"') == 1 and 'key="utility_design"' in text
    first = kinds.build_kinds_prompt([], kinds.batches(every, CFG.kinds_per_call)[0], every=every)
    assert "따로 묻는 종류" not in first
    # 권리 종류는 앞서 묻더라도 "내지 말라"는 이름에 넣지 않는다
    decision = next(k for k in every if k.key == "decision")
    alone = kinds.build_kinds_prompt([], [decision], every=every)
    assert "시제품·장치" in alone and "실용신안" not in alone and "기타" not in alone
    assert "특허" not in told and "논문" not in told
    assert "따로 묻는 종류" not in kinds.build_kinds_prompt([], every, every=every)
