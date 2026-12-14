"""본문 강조(굵은 글씨) 규칙 — `**구절**` 표시 추출·잘라 내기·조각 나누기 (ADR 0074)."""

import pytest

from rra.domain.models import Section, Sentence
from rra.domain.rules import emphasis
from rra.domain.rules.llm_output import clean_sentence, parse_choice_section, parse_sentences

LONG = "검지 정확도를 95% 이상으로 높이고 보수 주기를 20% 줄이는 것을 목표로 함."


def test_extract_moves_marks_out_of_the_text():
    plain, phrases = emphasis.extract("검지 정확도를 **95% 이상**으로 높이는 것을 목표로 함.")
    assert plain == "검지 정확도를 95% 이상으로 높이는 것을 목표로 함."
    assert phrases == ["95% 이상"]


@pytest.mark.parametrize(
    ("raw", "plain", "phrases"),
    [
        ("짝이 **안 맞는 표시임.", "짝이 안 맞는 표시임.", []),
        ("끝에 남은 표시임.**", "끝에 남은 표시임.", []),
        (
            "**앞 구절**과 **뒤 구절** 그리고 **남은 것",
            "앞 구절과 뒤 구절 그리고 남은 것",
            ["앞 구절", "뒤 구절"],
        ),
        ("빈 표시 **** 는 지움.", "빈 표시 는 지움.", []),
        ("별 셋 ***강조*** 도 정리함.", "별 셋 강조 도 정리함.", ["강조"]),
        ("공백 ** 안쪽 구절 ** 정리함.", "공백 안쪽 구절 정리함.", ["안쪽 구절"]),
        ("같은 **구절** 과 **구절** 은 한 번.", "같은 구절 과 구절 은 한 번.", ["구절"]),
        ("표시 없음.", "표시 없음.", []),
        ("", "", []),
    ],
)
def test_extract_never_leaves_marks(raw, plain, phrases):
    got_plain, got_phrases = emphasis.extract(raw)
    assert (got_plain, got_phrases) == (plain, phrases)
    assert "**" not in got_plain and all("*" not in p for p in got_phrases)


def test_clean_sentence_strips_marks_everywhere():
    assert clean_sentence("정확도 **95%** 달성 ** 함.") == "정확도 95% 달성 함."
    assert "*" not in clean_sentence("**전체가 표시된 문장임.**")


def test_one_place_is_one_phrase_not_a_whole_sentence():
    text = "최종 결과물은 예측 모형임."
    assert emphasis.valid_phrases(text, ["최종 결과물은 예측 모형임."]) == []  # 문장 전체
    assert emphasis.valid_phrases(text, ["최종 결과물은 예측 모형임"]) == []  # 마침표만 뺀 것
    assert emphasis.valid_phrases(text, ["최종 결과물은 예측"]) == []  # 60% 초과
    assert emphasis.valid_phrases(text, ["예측 모형"]) == ["예측 모형"]
    assert emphasis.valid_phrases(text, ["형"]) == []  # 너무 짧다
    assert emphasis.valid_phrases(text, ["없는 구절"]) == []  # 글에 없다
    assert emphasis.valid_phrases("가" * 200 + ".", ["가" * 41]) == []  # 40자 초과
    assert emphasis.valid_phrases("수치 (%) 를 봄. 그리고 더 긴 글임.", ["(%)"]) == []  # 글자 없음


def test_at_most_two_places_per_paragraph_and_no_overlap():
    assert emphasis.valid_phrases(LONG, ["95% 이상", "20% 줄이는", "목표로"]) == [
        "95% 이상",
        "20% 줄이는",
    ]
    assert emphasis.valid_phrases(LONG, ["95% 이상", "95%", "보수 주기"]) == [
        "95% 이상",
        "보수 주기",
    ]


def test_shown_caps_a_section_at_its_paragraph_count():
    two_each = [
        Sentence(text=LONG, bold=["95% 이상", "20% 줄이는"]),
        Sentence(
            text="최종 결과물은 구간별 예측 모형과 운영 지침서임.",
            bold=["예측 모형", "운영 지침서"],
        ),
    ]
    assert emphasis.shown("objective", two_each) == [["95% 이상"], ["예측 모형"]]
    one_heavy = [
        Sentence(text=LONG, bold=["95% 이상", "20% 줄이는"]),
        Sentence(text="둘째 문장임."),
    ]
    assert emphasis.shown("objective", one_heavy) == [["95% 이상", "20% 줄이는"], []]
    alone = [Sentence(text=LONG, bold=["95% 이상", "20% 줄이는"])]  # 문단 하나 — 2곳까지
    assert emphasis.shown("objective", alone) == [["95% 이상", "20% 줄이는"]]
    three = [*one_heavy[:1], Sentence(text="최종 결과물은 구간별 예측 모형임.", bold=["예측 모형"])]
    assert emphasis.shown("objective", three) == [["95% 이상"], ["예측 모형"]]


def test_title_choice_sections_and_app_sentences_are_never_bold():
    s = [Sentence(text=LONG, bold=["95% 이상"])]
    assert emphasis.shown("title", s) == [[]]
    assert emphasis.shown("task_type", s) == [[]]
    app = [Sentence(text=LONG, bold=["95% 이상"], origin="app")]
    assert emphasis.shown("overlap_review", app) == [[]]


def test_settle_only_touches_bold():
    sec = Section(
        key="method", sentences=[Sentence(text=LONG, bold=["95% 이상", "x", "목표로", "보수 주기"])]
    )
    out = emphasis.settle_section(sec)
    assert out.sentences[0].text == LONG and out.sentences[0].bold == ["95% 이상", "목표로"]
    assert emphasis.settle_section(out) is out  # 이미 규칙 안이면 그대로
    assert emphasis.clear_section(out).sentences[0].bold == []
    assert emphasis.count([out, Section(key="title", sentences=[Sentence(text="제목")])]) == {
        "method": 2
    }


def test_segments_rejoin_to_the_original_text():
    segs = emphasis.segments(LONG, ["20% 줄이는", "95% 이상", "없는 것"])
    assert "".join(t for t, _ in segs) == LONG
    assert [t for t, b in segs if b] == ["95% 이상", "20% 줄이는"]
    assert emphasis.segments(LONG, []) == [(LONG, False)]
    assert emphasis.segments("", ["x"]) == [("", False)]


def test_carry_keeps_only_phrases_still_in_the_new_text():
    assert emphasis.carry(
        ["95% 이상", "20% 줄이는"], "정확도를 95% 이상으로 높이는 것이 목표임."
    ) == ["95% 이상"]


def test_parse_sentences_stores_plain_text_and_phrases():
    raw = (
        '[{"text": "정확도를 **95% 이상**으로 높이는 것을 **목표로 함.", "evidence": [],'
        ' "bold": ["모델이 직접 넣은 값"]}]'
    )
    result = parse_sentences(raw)
    (s,) = result.sentences
    assert s.text == "정확도를 95% 이상으로 높이는 것을 목표로 함."
    assert s.bold == ["95% 이상"]  # bold 는 표시에서만 만든다 — 모델이 준 값은 쓰지 않는다
    assert len(s.text) == len("정확도를 95% 이상으로 높이는 것을 목표로 함.")  # 글자 수는 기호 없이


def test_parse_choice_section_handles_marks_too():
    raw = (
        '{"choices": ["a"], "sentences": '
        '[{"text": "결과물은 **운영 지침서**로 활용함.", "evidence": []}]}'
    )
    result = parse_choice_section(raw, {"a": "가"})
    assert result.sentences[0].text == "결과물은 운영 지침서로 활용함."
    assert result.sentences[0].bold == ["운영 지침서"]


def test_old_sentences_without_the_field_load_unchanged():
    s = Sentence.model_validate({"text": "예전 문장임.", "evidence": [], "origin": "llm"})
    assert s.bold == []


def test_pipeline_switch_is_on_by_default_and_in_the_shipped_config():
    from pathlib import Path

    import yaml

    from rra.domain.models import PipelineConfig

    assert PipelineConfig().emphasis is True
    shipped = yaml.safe_load(
        (Path(__file__).parents[2] / "config" / "pipeline.yaml").read_text(encoding="utf-8")
    )
    assert shipped["emphasis"] is True
    assert PipelineConfig(**shipped).emphasis is True
    assert PipelineConfig(emphasis=False).emphasis is False


def test_evidence_validation_keeps_bold_phrases():
    from rra.domain.rules.trust import enforce_section_evidence

    sec = Section(
        key="method",
        sentences=[Sentence(text=LONG, evidence=["a:1#0", "x:9"], bold=["95% 이상"])],
    )
    out, dropped = enforce_section_evidence(sec, {"a:1#0"}, evidence_required=True)
    assert not dropped and out.sentences[0].bold == ["95% 이상"]
    assert out.sentences[0].evidence == ["a:1#0"]


def test_a_phrase_repeated_across_the_document_is_bold_only_the_first_time():
    """같은 목표 수치가 항목마다 굵게 되풀이되지 않는다 — 문서 순서로 처음 한 번만 (2026-12-14)."""
    again = "또한 정확도 95% 이상을 달성하여 현장 신뢰성을 높이는 효과가 기대됨."
    sections = [
        Section(key="objective", sentences=[Sentence(text=LONG, bold=["95% 이상", "20% 줄이는"])]),
        Section(
            key="method",
            sentences=[
                Sentence(text=again, bold=["정확도 95% 이상"]),  # 앞 구절을 품는다 → 같은 구절
                Sentence(text="최종 결과물은 구간별 예측 모형임.", bold=["예측 모형"]),
            ],
        ),
        Section(
            key="expected_management",
            sentences=[
                Sentence(text=again, bold=["95%  이상"]),  # 공백만 다르다 — 글에 없어 어차피 빠진다
                Sentence(text="보수 주기를 20% 줄이는 효과로 비용이 절감됨.", bold=["20% 줄이는"]),
                Sentence(text="예측 모형을 현장에 보급함.", bold=["예측 모형", "현장에 보급"]),
            ],
        ),
    ]
    per = emphasis.shown_all(sections)
    assert per["objective"] == [["95% 이상", "20% 줄이는"]]
    assert per["method"] == [[], ["예측 모형"]]
    assert per["expected_management"] == [[], [], ["현장에 보급"]]
    settled = emphasis.settle(sections)
    assert [s.bold for s in settled[2].sentences] == [[], [], ["현장에 보급"]]
    assert emphasis.count(sections) == {"objective": 2, "method": 1, "expected_management": 1}
    # 섹션 하나만 볼 때(다시 쓰기 후보)는 그 섹션 안의 규칙만 건다
    assert emphasis.shown("method", sections[1].sentences) == [["정확도 95% 이상"], ["예측 모형"]]


def test_short_phrases_count_as_repeats_only_when_identical():
    sections = [
        Section(
            key="objective",
            sentences=[Sentence(text="정확도를 5% 높이는 것을 목표로 함.", bold=["5%"])],
        ),
        Section(
            key="method",
            sentences=[Sentence(text="비용은 15% 줄이는 방법을 검토하여 적용함.", bold=["15%"])],
        ),
        Section(
            key="utilization",
            sentences=[Sentence(text="정확도 5% 향상 결과를 현장에 반영함.", bold=["5%"])],
        ),
    ]
    per = emphasis.shown_all(sections)
    assert per["method"] == [["15%"]]  # "5%" 를 품지만 짧은 구절은 글이 같을 때만 같은 구절
    assert per["utilization"] == [[]]
