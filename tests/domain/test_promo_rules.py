"""연구과제 홍보문 규칙 (ADR 0106) — 순수 함수. 자료는 모두 지어낸 것이다.
단계 규칙(시작·중간·종료)은 `test_promo_stages.py`."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from rra.domain.models import Document
from rra.domain.models.promo import AiOutcome, DropCounts, PromoContent, PromoSettings
from rra.domain.rules import promo as R

FIXTURES = Path(__file__).parents[1] / "fixtures"

TODAY = date(2026, 12, 19)
BODY = (
    "[공개 요약] 기본과제 · 연구책임자 홍길동 · 연구기간 2023.01~2024.06 · 부서 기술연구처\n"
    "■ 연구목표\n선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.\n"
    "■ 연구내용\n시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다. "
    "판독 정확도 92%를 확인하였다.\n"
    "책임연구원: 기술연구처 김영희 (전화 02-1234-5678, kim@example.com)"
)


def summary(**kw) -> Document:
    base = dict(
        doc_id="alio:own-aaaa",
        source="alio",
        doc_type="internal_report",
        title="선로 배수 영상 판독 연구",
        body=BODY,
        department="기술연구처",
        project_period=(date(2023, 1, 1), date(2024, 6, 30)),
        text_basis="summary",
        visibility="public",
        raw={
            "origin": "own_docs",
            "disclosed": True,
            "pi": "기술연구처",
            "disclosure": {"status": "공개", "reason": None},
        },
    )
    raw = {**base["raw"], **kw.pop("raw", {})}
    return Document(**{**base, **kw, "raw": raw})


@pytest.fixture(scope="module")
def allowed():
    doc = summary()
    _, text, names = R.prepare(doc, chars=4000)
    return text, names


# ── 1. 고를 수 있는 자료 ─────────────────────────────────
def test_only_completed_public_disclosure_summaries_are_eligible():
    assert R.ineligible(summary(), TODAY) is None
    assert R.ineligible(None, TODAY) == "missing"
    assert R.ineligible(summary(raw={"origin": None}), TODAY) == "not_summary"  # 알리오 카탈로그 등
    assert R.ineligible(summary(raw={"disclosed": False}), TODAY) == "general_summary"
    assert R.ineligible(summary(visibility="internal"), TODAY) == "internal"
    assert R.ineligible(summary(valid_until=date(2026, 12, 18)), TODAY) == "expired"
    assert R.ineligible(summary(valid_until=TODAY), TODAY) is None  # 그날까지는 유효
    assert R.ineligible(summary(raw={"status": "ongoing"}), TODAY) == "not_completed"
    assert R.ineligible(summary(raw={"status": "completed"}), TODAY) is None
    period = (date(2026, 1, 1), date(2026, 12, 20))
    assert R.ineligible(summary(project_period=period), TODAY) == "not_completed"  # 끝이 내일
    period = (date(2026, 1, 1), TODAY)
    assert R.ineligible(summary(project_period=period), TODAY) is None  # 오늘 끝남
    # 원문공개 칸이 없는 요약문(라벨 해석이 안 된 파일)은 빼고 건수만 보인다
    assert R.ineligible(summary(raw={"disclosure": None}), TODAY) == "unknown_disclosure"
    unknown = summary(raw={"disclosure": {"status": None, "reason": None}})
    assert R.ineligible(unknown, TODAY) == "unknown_disclosure"
    assert (
        R.ineligible(summary(raw={"disclosure": {"status": "  "}}), TODAY) == "unknown_disclosure"
    )
    # 다른 이유가 먼저다(원문공개 칸이 없어도 진행 중이면 not_completed — 건수에 세지 않는다)
    period = (date(2026, 1, 1), date(2027, 1, 1))
    assert R.ineligible(summary(project_period=period, raw={"disclosure": None}), TODAY) == (
        "not_completed"
    )
    assert R.unknown_notice(0) is None
    assert R.unknown_notice(3) == "원문공개 여부를 알 수 없어 뺀 요약문 3건"


def test_source_row_shows_title_year_department_and_pi_as_stored():
    row = R.source_row(summary(raw={"pi": "기술연구처 홍길동"}))
    assert row["title"] == "선로 배수 영상 판독 연구"
    assert row["year"] == 2024 and row["department"] == "기술연구처"
    assert row["pi"] == "기술연구처 홍길동"  # 목록에는 요약문에 적힌 그대로(ADR 0071)
    assert R.year_of(summary(project_period=None, pub_date=date(2022, 3, 1))) == 2022


def test_title_rank_puts_title_matches_first():
    assert R.title_rank("선로 배수 영상 판독 연구", "배수 판독") == 2
    assert R.title_rank("궤도 연구", "배수") == 0
    assert R.query_text("  선로   배수  ", max_chars=4) == "선로 배"


# ── 2. 허용 글 ──────────────────────────────────────────
def test_allowed_text_has_no_person_names_or_contacts(allowed):
    text, names = allowed
    assert set(names) == {"홍길동", "김영희"}
    for gone in ("홍길동", "김영희", "02-1234-5678", "kim@example.com"):
        assert gone not in text
    assert "판독 정확도 92%" in text and "12곳" in text


def test_name_terms_do_not_take_common_words():
    assert R.name_terms(["철도연구원 선로 개량 연구", "연구책임자의 역할", "작성자 미정"]) == []
    assert R.name_terms(["연구책임자 : 경영연구처 홍길동"]) == ["홍길동"]


# ── 3. 문장 검증 ─────────────────────────────────────────
@pytest.mark.parametrize(
    ("sentence", "reason"),
    [
        ("선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.", None),
        ("판독 정확도 92%를 확인하였다.", None),
        ("판독 정확도 95%를 확인하였다.", "number"),  # 요약문에 없는 수치
        ("판독 시간이 세 배 빨라졌다.", "korean_number"),
        ("한국가상기술원과 협력해 개발했다.", "org"),
        ("이번 연구로 특허를 출원했다.", "achievement"),  # 요약문에 없는 성과
        ("유지보수 비용이 절감될 전망이다.", "achievement"),
        ("국내 최초로 개발한 방법이다.", "superlative"),
        ("홍길동 책임연구원이 개발을 이끌었다.", "person"),
        ("김영희 팀이 판독 결과를 견주었다.", "person"),  # 요약문에서 찾은 이름
        ('연구진은 "현장 적용을 넓히겠다"고 밝혔다.', "quote"),
        ("현장 적용을 넓히겠다고 말했다.", "quote"),
        ("자세한 내용은 기술연구처로 문의하면 된다.", "contact"),
        ("담당 번호는 02-1234-5678 이다.", "contact"),
        ("자세한 내용은 https://example.com 에 있다.", "url"),
        ("「alio:own-aaaa」 자료를 보라.", "shape"),  # 내부 번호
        ("", "shape"),
    ],
)
def test_drop_reason(allowed, sentence, reason):
    text, names = allowed
    assert R.drop_reason(sentence, text, names) == reason


def test_drop_reason_long_sentence_is_shape(allowed):
    text, names = allowed
    assert R.drop_reason("가" * 301, text, names) == "shape"


SETTINGS = PromoSettings(press_sentences=3, news_sentences=1, video_scenes=2)


def test_build_drafts_keeps_only_checked_sentences_and_counts_drops(allowed):
    text, names = allowed
    data = {
        "press": {
            "title": "선로 배수 영상 판독 연구 결과",
            "subtitle": "판독 정확도 99% 달성",  # 수치 → 빈칸
            "body": [
                "선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다. "
                "판독 정확도 92%를 확인하였다.",
                "<b>시험 구간 12곳</b>에서 판독 결과를 사람의 점검 결과와 견주었다.",
                '홍길동 연구책임자는 "보람 있다"고 말했다.',
                "선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.",  # 같은 문장
                "판독 정확도 92%를 확인하였다.",
            ],
            "contact": "기술연구처 02-1234-5678",  # 받지 않는다 — 늘 빈칸
        },
        "news": {
            "title": "판독 연구 마무리",
            "body": ["판독 정확도 92%를 확인하였다.", "특허를 냈다."],
        },
        "video": {
            "scenes": [
                {
                    "scene": "현장",
                    "caption": "배수로 판독",
                    "narration": "판독 정확도 92%를 확인하였다.",
                },
                {
                    "scene": "마무리",
                    "caption": "세 배 빨라진 점검",
                    "narration": "점검이 세 배 빨라졌다.",
                },
                {
                    "scene": "연구",
                    "caption": "12곳 시험",
                    "narration": "시험 구간 12곳에서 견주었다.",
                },
                {"scene": "끝", "caption": "끝", "narration": "선로 배수로 막힘을 판독하였다."},
            ]
        },
    }
    drafts, drops = R.build_drafts(data, ["press", "news", "video"], text, names, SETTINGS)
    press = drafts["press"]
    assert press.title == "선로 배수 영상 판독 연구 결과"
    assert press.subtitle == "" and press.contact == ""
    assert press.body == [
        "선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.",
        "판독 정확도 92%를 확인하였다.",
        "시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다.",
    ]  # 상한 3, HTML 은 지운다
    assert drafts["news"].body == ["판독 정확도 92%를 확인하였다."]
    scenes = drafts["video"].scenes
    assert [s.scene for s in scenes] == [
        "현장",
        "연구",
    ]  # 자막·내레이션이 모두 빠진 장면은 뺀다, 상한 2
    assert drops.by_reason == {"number": 1, "quote": 1, "achievement": 1, "korean_number": 2}
    assert R.has_text(drafts)


def test_build_drafts_on_nonsense_is_empty(allowed):
    text, names = allowed
    drafts, drops = R.build_drafts({"press": "x"}, ["press"], text, names, SETTINGS)
    assert drafts["press"].body == [] and not R.has_text(drafts) and drops.total == 0
    drafts, _ = R.build_drafts(None, ["video"], text, names, SETTINGS)
    assert drafts == {"video": drafts["video"]} and drafts["video"].scenes == []


def test_clean_kinds():
    assert R.clean_kinds(["video", "press", "press"]) == ["press", "video"]
    with pytest.raises(R.PromoInputError):
        R.clean_kinds([])
    with pytest.raises(R.PromoInputError):
        R.clean_kinds(["poster"])


def test_prompt_wraps_summary_as_untrusted_and_has_no_names(allowed):
    doc = summary()
    _, text, _ = R.prepare(doc, chars=4000)
    prompt = R.build_prompt(text, ["press", "video"], SETTINGS)
    assert '<doc basis="summary">' in prompt and "보도자료, 영상 대본" in prompt
    assert "사내 소식" not in prompt and "홍길동" not in prompt and "김영희" not in prompt


# ── 5. 사람 편집 ─────────────────────────────────────────
def content() -> PromoContent:
    drafts, drops = R.build_drafts(
        {
            "press": {"title": "판독 연구", "body": ["판독 정확도 92%를 확인하였다."]},
            "video": {"scenes": [{"scene": "현장", "caption": "판독", "narration": "판독하였다."}]},
        },
        ["press", "video"],
        "판독 정확도 92%를 확인하였다. 판독하였다. 판독 연구 현장",
        [],
        SETTINGS,
    )
    return R.new_content(["press", "video"], drafts, drops, AiOutcome())


def test_edit_changes_text_only_and_rejects_new_numbers():
    allowed = "판독 정확도 92%를 확인하였다. 시험 구간 12곳."
    current = content()
    same = R.apply_edit(current, {"press": current.press.model_dump()}, allowed=allowed)
    assert same is current and not same.edited  # 같은 글 — 편집 표시 없음
    edited = R.apply_edit(
        current,
        {
            "press": {
                "title": "고친 제목",
                "subtitle": "",
                "body": ["시험 구간 12곳에서 견주었다.", ""],
            }
        },
        allowed=allowed,
    )
    assert edited.edited and edited.press.body == ["시험 구간 12곳에서 견주었다."]
    assert edited.video == current.video and edited.kinds == ["press", "video"]
    for bad in ("정확도가 99%다.", "점검이 두 배 빨라졌다.", "시험 구간 12개소."):
        with pytest.raises(R.PromoInputError, match="요약문에 없는 수치"):
            R.apply_edit(current, {"press": {"body": [bad]}}, allowed=allowed)
    with pytest.raises(R.PromoInputError, match="만들지 않은 갈래"):
        R.apply_edit(current, {"news": {"title": "x", "body": []}}, allowed=allowed)
    with pytest.raises(R.PromoInputError, match="문의처"):
        R.apply_edit(current, {"press": {"contact": "02-000-0000"}}, allowed=allowed)
    with pytest.raises(R.PromoInputError):
        R.apply_edit(current, {"press": {"body": "한 줄"}}, allowed=allowed)


def test_full_content_keeps_app_fields():
    current = content().model_copy(update={"dropped": DropCounts(by_reason={"number": 2})})
    submitted = {
        **current.model_dump(mode="json"),
        "kinds": ["press", "news", "video"],
        "ai": {"ok": False},
        "dropped": {"by_reason": {}},
        "news": {"title": "몰래 더한 갈래", "body": []},
        "press": {"title": "고친 제목", "body": ["판독 정확도 92%를 확인하였다."]},
    }
    out = R.apply_full_content(current, submitted)
    assert out.kinds == ["press", "video"] and out.news is None
    assert out.ai.ok and out.dropped.total == 2 and out.press.title == "고친 제목"


def test_read_content_survives_broken_shapes():
    assert R.read_content({"kinds": "press"}).kinds == []
    got = R.read_content({"kinds": ["video", "press"]})
    assert got.kinds == ["press", "video"] and got.press is not None and got.news is None


# ── 6. 한글 파일 값 ──────────────────────────────────────
def test_file_first_line_is_the_stage_and_contact_is_blank():
    source, _, _ = R.prepare(summary(), chars=4000)
    c = content()
    f = R.promo_file(c, source)
    # 첫 줄 "홍보 단계: 종료"(stage 가 없는 기존 문서도 종료), 다음 줄 초안 안내
    assert f.lines[0] == "홍보 단계: 종료" and f.lines[1] == R.DRAFT_NOTICE
    assert f.lines[-1] == "근거: 「선로 배수 영상 판독 연구」 공시 요약문 (2024, 기술연구처)"
    press = next(b for b in f.blocks if b.title == "보도자료")
    assert ("문의처", [""]) in press.fields
    video = next(b for b in f.blocks if b.title == "영상 대본")
    assert video.columns == ["번호", "화면", "자막", "내레이션"]
    assert video.rows == [["1", "현장", "판독", "판독하였다."]]
    assert all(b.title != "사내 소식" for b in f.blocks)
    started = R.promo_file(c.model_copy(update={"stage": "start"}), source, notice="caution")
    assert started.lines[0] == "홍보 단계: 시작"
    assert any("출원 전 기술 세부 내용 공개 주의" in ln for ln in started.lines)
    filed = R.promo_file(c.model_copy(update={"stage": "start"}), source, notice="filed_notice")
    # 출원 완료 안내 한 줄은 화면에만 — 한글 파일에는 넣지 않는다
    assert not any("출원 이후" in ln or "출원 전 기술" in ln for ln in filed.lines)


def test_notices():
    assert R.dropped_notice(DropCounts()) is None
    assert R.dropped_notice(
        DropCounts(by_reason={"number": 2, "korean_number": 1, "quote": 1})
    ) == ("요약문에서 확인되지 않아 뺀 문장·칸 4개 (수치·인용문)")
    assert R.ai_notice(AiOutcome(called=False), has_drafts=False) is None
    assert "만들지 못했습니다 (응답 없음)" in R.ai_notice(
        AiOutcome(ok=False, reason="error"), has_drafts=False, reason_label="응답 없음"
    )
    assert "모두 요약문에서 확인되지 않아" in R.ai_notice(AiOutcome(), has_drafts=False)
    assert R.ai_notice(AiOutcome(), has_drafts=True) is None


# ── C4 검토 반영 ─────────────────────────────────────────
def test_closed_original_is_not_eligible_even_from_the_real_format_fixture():
    """원문 보고서가 비공개인 과제(요약문만 공시)도 고를 수 없다 — 저장소 fixture(지어낸 이름)로."""
    from rra.adapters.sources.own.docs import normalize_own_summary

    lines = (FIXTURES / "alio/summary/korail_2026_asset.txt").read_text("utf-8").splitlines()
    doc = normalize_own_summary({"lines": lines, "sha256": "x", "disclosed": True})
    assert doc.visibility == "public" and doc.raw["origin"] == "own_docs"
    assert R.ineligible(doc, TODAY) == "closed_original"
    assert R.ineligible(summary(raw={"disclosure": {"status": "비공개"}}), TODAY) == (
        "closed_original"
    )
    assert R.ineligible(summary(raw={"disclosure": {"status": "공개"}}), TODAY) is None
    # 이름은 허용 글·AI 자료에 없다
    _, text, _ = R.prepare(doc, chars=4000)
    assert "홍길동" not in text and "홍길동" not in R.build_prompt(text, ["press"], SETTINGS)
    # 라벨 해석이 안 되는 파일(원문 줄 그대로 적재되는 경로)도 저자 줄·연구책임자 조각을 뺀다
    raw_body = "\n".join(lines)
    _, text, names = R.prepare(summary(body=raw_body), chars=4000)
    assert "홍길동" in names and "홍길동" not in text and "3개소" in text


PLAIN_BODIES = [
    "과제유형 / 연구책임자 : 기본연구과제 / 기술연구처 홍길동\n■ 연구목표\n선로 배수를 판독한다.",
    "연구진: 홍길동, 김철수\n■ 연구목표\n선로 배수를 판독한다.",
    "연구책임자 : 철도연구원 기술연구처 홍길동\n선로 배수를 판독한다.",
    "* 저자\n홍길동\n* 내용\n선로 배수를 판독한다.",
    "책임자 홍길동\n선로 배수를 판독한다.",
    "연구책임 홍길동 선임연구원\n선로 배수를 판독한다.",
    "[공개 요약] 기본과제 · 연구책임자 홍길동 · 연구기간 2023.01~2024.06\n선로 배수를 판독한다.",
]


@pytest.mark.parametrize("body", PLAIN_BODIES)
def test_person_lines_are_removed_and_their_names_are_blocked(body):
    doc = summary(body=body, raw={"pi": None})
    _, text, names = R.prepare(doc, chars=4000)
    assert "홍길동" in names
    assert "홍길동" not in text and "김철수" not in text
    assert "선로 배수를 판독한다." in text
    prompt = R.build_prompt(text, ["press"], SETTINGS)
    assert "홍길동" not in prompt
    for out in ("홍길동 연구팀, 선로 배수를 판독한다.", "김철수와 홍길동이 함께 개발했다."):
        assert R.drop_reason(out, text, names) == "person"


def test_all_names_on_a_participant_line_are_blocked():
    _, text, names = R.prepare(summary(body="참여연구원 가람 나래 다솜\n본문이다."), chars=4000)
    assert {"가람", "나래", "다솜"} <= set(names) and "나래" not in text
    assert (
        "연구기간 2023.01~2024.06"
        in R.prepare(
            summary(body="[공개 요약] 기본과제 · 연구책임자 홍길동 · 연구기간 2023.01~2024.06"),
            chars=4000,
        )[1]
    )  # 머리 줄은 사람 조각만 뺀다


def test_body_sentences_with_person_words_are_kept():
    body = "■ 연구내용\n연구자는 현장 자료를 모아 판독 방법을 견주었다. 책임자가 결과를 확인한다."
    _, text, names = R.prepare(summary(body=body), chars=4000)
    assert "연구자는 현장 자료를" in text and names == []


GOAL_ONLY = (
    "■ 연구목표\n선로 배수로 막힘을 영상으로 판독한다.\n■ 연구내용\n시험 구간 12곳에서 견주었다."
)


@pytest.mark.parametrize(
    "sentence",
    [
        "연구책임자는 현장 적용을 넓히겠다고 했다.",
        "연구원 관계자는 현장 적용을 넓히겠다며 의지를 보였다.",
        "현장 적용을 넓히겠다는 계획이다.",
        "판독을 더 넓히겠다고 밝혔다.",
        "판독이 쉬워졌다며 반겼다.",
    ],
)
def test_unquoted_invented_speech_is_dropped(sentence):
    assert R.drop_reason(sentence, GOAL_ONLY) == "quote"


@pytest.mark.parametrize(
    "sentence",
    [
        "전국 선로에 적용됐다.",
        "점검 시간이 크게 줄었다.",
        "판독 정확도를 크게 높였다.",
        "현장에서 효과가 확인됐다.",
        "학회에서 발표됐다.",
        "상을 받았다.",
        "국내에서 처음으로 개발했다.",
        "세계 수준의 기술이다.",
        "연간 수억 원을 아낄 수 있다.",
        "점검이 수 배 빨라졌다.",
        "십여 곳에 도입했다.",
    ],
)
def test_achievements_not_in_the_summary_are_dropped(sentence):
    assert R.drop_reason(sentence, GOAL_ONLY) is not None


def test_achievement_stems_in_the_summary_pass():
    allowed = GOAL_ONLY + "\n시험 구간에 적용됐다. 점검 시간이 크게 줄었다."
    assert R.drop_reason("시험 구간에 적용됐다.", allowed) is None
    assert R.drop_reason("점검 시간이 크게 줄었다.", allowed) is None


def test_invented_numbers_in_press_title_and_scene_text_are_blanked():
    data = {
        "press": {
            "title": "판독 정확도 99% 달성 연구",
            "subtitle": "배수로 판독 연구",
            "body": ["선로 배수로 막힘을 영상으로 판독한다."],
        },
        "video": {
            "scenes": [
                {
                    "scene": "점검 차량 30대 전경",
                    "caption": "배수로 판독",
                    "narration": "판독한다.",
                },
                {"scene": "시험 구간 12곳 전경", "caption": "시험", "narration": "견주었다."},
            ]
        },
    }
    drafts, drops = R.build_drafts(data, ["press", "video"], GOAL_ONLY, [], SETTINGS)
    assert drafts["press"].title == "" and drafts["press"].subtitle == "배수로 판독 연구"
    scenes = drafts["video"].scenes
    assert [s.scene for s in scenes] == ["", "시험 구간 12곳 전경"]
    assert drops.by_reason.get("number") == 2


def test_source_meta_keeps_only_the_minimum():
    source, text, names = R.prepare(summary(), chars=4000)
    meta = R.source_meta(source)
    assert set(meta[R.META_KEY]) == {"doc_id", "title", "year", "department"}
    assert "홍길동" not in str(meta) and text not in str(meta)
    assert R.read_source(meta) == source


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ("문의: 기술연구처", "연락처"),
        ("자세한 내용은 kim@example.com 으로.", "연락처"),
        ("전화 02-1234-5678 로 묻는다.", "연락처"),
        ("김영희 팀이 견주었다.", "사람 이름"),  # 요약문에서 찾은 이름
        ("가나다 책임연구원이 이끌었다.", "사람 이름"),  # 호칭 앞 이름
        ('연구진은 "보람 있다"고 말했다.', "인용"),
        ("현장 적용을 넓히겠다고 했다.", "인용"),
        ("연간 수억 원을 아꼈다.", "요약문에 없는 수치"),
        ("정확도가 99%다.", "요약문에 없는 수치"),
    ],
)
def test_edit_rejects_contacts_names_quotes_and_numbers(allowed, bad, message):
    text, names = allowed
    with pytest.raises(R.PromoInputError, match=message):
        R.apply_edit(content(), {"press": {"body": [bad]}}, allowed=text, names=names)


def test_edit_does_not_check_achievement_words(allowed):
    text, names = allowed
    out = R.apply_edit(
        content(), {"press": {"body": ["현장에 널리 적용됐다."]}}, allowed=text, names=names
    )
    assert out.press.body == ["현장에 널리 적용됐다."]  # 사람 책임 — 화면 맨 위 안내


def test_common_path_allows_only_numbers_already_in_the_draft():
    current = content()
    ok = R.apply_full_content(current, {"press": {"body": ["판독 정확도 92%를 확인하였다."]}})
    assert ok.press.body == ["판독 정확도 92%를 확인하였다."]
    with pytest.raises(R.PromoInputError, match="수치"):
        R.apply_full_content(current, {"press": {"body": ["시험 구간 13곳."]}})


# ── 원문공개 칸 없는 요약문의 관리자 공개 확인 (2026-12-21 소유자 결정) ─────
def test_disclosure_ok_only_releases_unknown_disclosure():
    unknown = summary(doc_id="alio:own-unknown", raw={"disclosure": None})
    ok = {"alio:own-unknown"}
    assert R.ineligible(unknown, TODAY) == "unknown_disclosure"
    assert R.ineligible(unknown, TODAY, ok) is None  # 켜면 고를 수 있다
    assert R.ineligible(unknown, TODAY, {"alio:other"}) == "unknown_disclosure"
    # 켜도 비공개 표시·internal·미완료·만료는 그대로 빠진다
    closed = summary(doc_id="alio:own-unknown", raw={"disclosure": {"status": "비공개"}})
    assert R.ineligible(closed, TODAY, ok) == "closed_original"
    internal = summary(doc_id="alio:own-unknown", visibility="internal", raw={"disclosure": None})
    assert R.ineligible(internal, TODAY, ok) == "internal"
    period = (date(2026, 1, 1), date(2027, 1, 1))
    ongoing = summary(doc_id="alio:own-unknown", project_period=period, raw={"disclosure": None})
    assert R.ineligible(ongoing, TODAY, ok) == "not_completed"
    expired = summary(
        doc_id="alio:own-unknown", valid_until=date(2026, 1, 1), raw={"disclosure": None}
    )
    assert R.ineligible(expired, TODAY, ok) == "expired"
