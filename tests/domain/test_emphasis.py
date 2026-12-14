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
