"""공유 문서 화면의 본문 읽기 (ADR 0127) — 종류마다 읽는 규칙·항목 key·줄임. 자료는 지어낸 것."""

from __future__ import annotations

import pytest

from rra.composition import build_forms
from rra.domain.models.budget import DOC_KIND as BUDGET
from rra.domain.models.form import FormSpec
from rra.domain.models.project import WorkDoc
from rra.domain.models.shares import WHOLE_KEY, ShareItem
from rra.domain.rules import share_items as reading
from rra.domain.rules import shared_view as sv
from rra.domain.rules.shares import is_item_key

FORMS = build_forms()


FORM = FormSpec.model_validate(
    {
        "id": "test_form",
        "number": "시험 서식",
        "name": "시험 문서",
        "sections": [
            {"key": "title", "title": "과제명", "kind": "text", "group": "일반"},
            {"key": "purpose", "title": "목적", "kind": "paragraphs"},
            {
                "key": "plan",
                "title": "일정",
                "kind": "table",
                "columns": [{"key": "step", "title": "단계"}, {"key": "when", "title": "시기"}],
            },
            {
                "key": "type",
                "title": "구분",
                "kind": "choice",
                "options": [{"key": "a", "label": "기본"}, {"key": "b", "label": "수시"}],
            },
            {"key": "sign", "title": "서명", "kind": "blank"},
        ],
    }
)


def doc_of(kind: str, content: dict, *, meta: dict | None = None, form_id=None) -> WorkDoc:
    return WorkDoc(
        id="d-0123456789ab",
        user="staff-aaaaaaaaaaaa",
        project_id="p-0123456789ab",
        kind=kind,
        form_id=form_id,
        title="지어낸 문서",
        content=content,
        meta=meta or {},
    )


def read(kind: str, content: dict, **kw) -> reading.SharedBody:
    """화면과 같은 길 — 허용 목록을 지난 뒤에 읽는다."""
    return reading.read(sv.shared_doc(doc_of(kind, content, **kw), FORMS), FORMS)


def table(body: reading.SharedBody) -> list[tuple[str, str, str, str]]:
    assert (body.items[-1].key, body.items[-1].text) == (WHOLE_KEY, "")
    return [(i.key, i.group, i.title, i.text) for i in body.items[:-1]]


# ── 종류를 빠뜨리지 않는다 ───────────────────────────────────
def test_every_shareable_kind_has_a_reader():
    """새 종류를 공유할 수 있게 하면(`shared_view.RULES`) 본문을 읽는 규칙도 있어야 한다."""
    needs_settings = {BUDGET}  # 비목 설정이 필요해 조립 확장이 넘긴다
    kinds = {str(k) for k in sv.RULES if sv.shareable(k)}
    assert set(map(str, reading.READERS)) == kinds - needs_settings


@pytest.mark.parametrize("kind", sorted(map(str, reading.READERS)))
@pytest.mark.parametrize("broken", [{}, {"values": 3}, {"sections": "글", "slides": [1]}])
def test_broken_content_opens_without_an_error(kind, broken):
    body = read(kind, broken, meta={"promo_stage": "글", "trends_catalog": 3})
    assert body.items[-1].key == WHOLE_KEY
    assert all(is_item_key(i.key) for i in body.items)


def test_a_kind_without_a_reader_shows_nothing():
    body = reading.read(doc_of("not_yet_a_kind", {"text": "숨은 글"}), FORMS)
    assert table(body) == [] and body.notices == ()


# ── 서식 문서 ───────────────────────────────────────────────
def form_texts(values) -> dict[str, str]:
    return {i.key: i.text for i in reading.form_items(FORM, values)}


def test_form_items_skip_blank_items():
    values = {
        "title": "선로 배수 개선",
        "purpose": ["배수를 고친다", "침하를 줄인다"],
        "plan": [{"step": "조사", "when": "1분기"}, {"step": "", "when": ""}],
        "type": ["b"],
        "sign": "적으면 안 되는 칸",
    }
    items = reading.form_items(FORM, values)
    assert [(i.key, i.group) for i in items] == [
        ("title", "일반"),
        ("purpose", ""),
        ("plan", ""),
        ("type", ""),
    ]
    assert form_texts(values) == {
        "title": "선로 배수 개선",
        "purpose": "배수를 고친다\n침하를 줄인다",
        "plan": "단계: 조사 · 시기: 1분기",
        "type": "수시",
    }


def test_form_items_tolerate_odd_stored_values():
    values = {"title": ["가", "나"], "purpose": "한 줄", "plan": "표가 아님", "type": "zz"}
    assert form_texts(values) == {"title": "가 나", "purpose": "한 줄", "plan": "", "type": ""}


def test_a_report_without_a_form_number_is_read_by_its_kind():
    body = read("report", {"values": {"project_title": "지어낸 배수 연구"}})
    assert ("project_title", "지어낸 배수 연구") in [(i.key, i.text) for i in body.items]


@pytest.mark.parametrize("keyed", [False, True])
def test_rows_of_a_fixed_table_carry_their_names(keyed):
    """어느 평가항목의 점수·의견인지 — 값에는 행 이름이 없다. 빈 행이 있어도 밀리지 않는다."""
    rows = [{"score": "참고 7", "opinion": "가"}, {}, {"score": "", "opinion": "나"}]
    value = dict(zip(["title", "need_1", "need_2"], rows, strict=True)) if keyed else rows
    text = {i.key: i.text for i in read("plan_self_eval", {"values": {"evaluation": value}}).items}
    assert text["evaluation"] == (
        "연구과제명 — 점수: 참고 7 · 검토의견: 가\n연구개발 필요성 (2) — 검토의견: 나"
    )


def test_only_the_final_text_of_a_refined_proposal():
    content = {"final": {"title": "다듬은 과제명"}, "original": {"title": "옛 과제명"}}
    text = {i.key: i.text for i in read("refined_proposal", content).items}
    assert text["title"] == "다듬은 과제명" and "옛 과제명" not in str(text)


# ── 홍보문 ─────────────────────────────────────────────────
PROMO = {
    "stage": "interim",
    "kinds": ["press", "news", "video"],
    "press": {"title": "배수 연구 중간 소식", "subtitle": "현장 조사 마쳐", "body": ["가.", "나."]},
    "news": {"title": "사내 소식", "body": ["다."]},
    "video": {"scenes": [{"scene": "선로", "caption": "배수", "narration": "물이 빠집니다."}]},
}
PROMO_META = {
    "promo_stage": {
        "stage": "interim",
        "basis": "project",
        "sources": [{"kind": "report", "doc_id": "d-비밀", "title": "중간보고서"}],
    }
}


def test_promo_shows_every_kind_and_the_stage_line_first():
    body = read("promo", PROMO, meta=PROMO_META)
    assert table(body) == [
        ("press_title", "보도자료", "제목", "배수 연구 중간 소식"),
        ("press_subtitle", "보도자료", "부제", "현장 조사 마쳐"),
        ("press_body", "보도자료", "본문", "가.\n나."),
        ("news_title", "사내 소식", "제목", "사내 소식"),
        ("news_body", "사내 소식", "본문", "다."),
        (
            "video_scene_1",
            "영상 대본",
            "장면 1",
            "화면: 선로\n자막: 배수\n내레이션: 물이 빠집니다.",
        ),
    ]
    assert body.notices == (
        "홍보 단계: 중간",
        "초안 — 홍보 담당 확인 전 배포하지 마십시오",
        "근거: 보고서 「중간보고서」",
        reading.NOT_CONFIRMED,
    )
    confirmed = read("promo", PROMO, meta={**PROMO_META, "promo_confirm": {"at": "2026-12-29"}})
    assert reading.NOT_CONFIRMED not in confirmed.notices


def test_promo_without_a_kind_has_no_item_for_it():
    body = read("promo", {**PROMO, "kinds": ["news"]})
    assert [i.key for i in body.items] == ["news_title", "news_body", WHOLE_KEY]


# ── 특허 문서 ───────────────────────────────────────────────
SOURCE = {"origin": "plan", "title": "지어낸 배수 연구", "run_id": "비밀번호"}


def test_disclosure_shows_each_item_and_the_attorney_banner():
    values = {
        "invention_title": "배수 장치",
        "problem": ["물이 고인다.", "침하가 생긴다."],
        "inventors": "숨길 이름",
    }
    body = read("invention_disclosure", {"source": SOURCE, "values": values})
    shown = [row for row in table(body) if row[3]]
    assert shown == [
        ("project", "", "바탕 과제", "연구계획서 「지어낸 배수 연구」"),
        ("invention_title", "발명의 내용", "발명의 명칭", "배수 장치"),
        ("problem", "발명의 내용", "해결하려는 과제", "물이 고인다.\n침하가 생긴다."),
    ]
    assert {"inventors", "contribution"}.isdisjoint(i.key for i in body.items)
    assert body.notices[0] == "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오"
    assert "숨길 이름" not in str(body)


def patent(ref: str, title: str) -> dict:
    return {"ref": ref, "marker": "D1", "number": "10-2020-0000001", "title": title, "year": 2020}


def test_prior_art_keys_follow_the_patent_not_its_place():
    first, second = patent("aaaabbbbcccc", "배수판"), patent("bbbbaaaabbbb", "집수정")
    rows = [{"ref": "bbbbaaaabbbb", "common": "배수", "difference": "구조"}]
    content = {"source": SOURCE, "patents": [first, second], "comparisons": rows}
    before = {i.title: i for i in read("prior_art", content).items}
    after = {i.title: i for i in read("prior_art", {**content, "patents": [second]}).items}
    assert before["집수정"].key == after["집수정"].key == "patent_bbbbaaaabbbb"
    assert before["집수정"].text == (
        "출원번호: 10-2020-0000001\n자료원: 2020\n공통점: 배수\n차이점: 구조"
    )
    assert before["배수판"].text.endswith("대비 분석 없음")


def test_spec_shows_sections_signs_and_each_claim():
    content = {
        "source": SOURCE,
        "sections": {"solution": ["배수판(10)을 둔다."]},
        "reference_signs": [{"sign": "10", "name": "배수판"}, {"sign": "20", "name": "집수정"}],
        "claims": [
            {"n": 1, "kind": "independent", "text": "배수판을 포함하는 장치."},
            {"n": 2, "kind": "dependent", "refers": 1, "text": "집수정을 더 포함하는 장치."},
        ],
    }
    body = read("patent_spec", content)
    text = {i.key: i.text for i in body.items}
    assert text["solution"] == "배수판(10)을 둔다."
    assert text["reference_signs"] == "10: 배수판\n20: 집수정"
    assert text["claim_1"] == "배수판을 포함하는 장치."
    assert text["claim_2"] == "제1항에 있어서, 집수정을 더 포함하는 장치."
    assert body.notices[0].startswith("변리사 검토용 초안")


# ── 발표자료·동향보고서·자가 점검 ─────────────────────────────
def test_slides_show_bullets_table_and_basis():
    table_ = {
        "title": "추진일정",
        "source": "research_plan",
        "key": "schedule",
        "columns": ["내용", "비율"],
        "rows": [["조사", "30"], ["", ""], ["분석", ""]],
        "truncated": True,
    }
    basis = [{"ref": "goal-1", "source": "research_plan", "key": "goal", "title": "최종 목표"}]
    content = {
        "meeting": "kickoff",
        "title": "지어낸 배수 연구",
        "slides": [
            {
                "key": "method",
                "title": "수행 방법",
                "basis": basis,
                "bullets": [{"text": "조사", "origin": "user"}, {"text": "분석"}],
                "placeholder": "직접 채워 주십시오",
                "table": table_,
            },
            {"key": "cooperation", "title": "협조", "placeholder": "직접 채워 주십시오"},
        ],
    }
    body = read("slides", content)
    assert table(body) == [
        ("cover", "슬라이드 1", "표지", "지어낸 배수 연구\n착수보고회 발표자료"),
        (
            "method",
            "슬라이드 2",
            "수행 방법",
            "- 조사\n- 분석\n[표] 추진일정 — 앞쪽 행만\n내용: 조사 · 비율: 30\n내용: 분석\n"
            "근거: 연구계획서 — 최종 목표 / 표: 추진일정 · 직접 적은 글머리 1개",
        ),
        ("cooperation", "슬라이드 3", "협조", "직접 채워 주십시오\n근거 문서 없음"),
    ]
    assert body.notices[0] == "초안 — 내용을 확인한 뒤 쓰십시오"


def test_trend_sentences_carry_their_source_numbers():
    entry = {
        "ref": "aaaabbbbcccc",
        "title": "배수 논문",
        "by": "지어낸 연구소",
        "year": 2024,
        "source_label": "OpenAlex",
        "url": "https://example.com/1",
        "category": "foreign",
    }
    sentences = [{"text": "배수가 중요하다.", "sources": [1]}, {"text": "근거 없음", "sources": []}]
    content = {
        "topic": "배수",
        "keywords": ["침하", "집수"],
        "sections": [{"key": "foreign", "sentences": sentences}],
        "sources": [{**entry, "n": 1}],
    }
    rows = {r[0]: r for r in table(read("trend_report", content, meta={"trends_catalog": [entry]}))}
    assert rows["topic"][3] == "배수" and rows["keywords"][3] == "침하, 집수"
    assert rows["foreign"][1:] == ("2. 국내외 연구 동향", "국외 연구", "배수가 중요하다. [1]")
    assert rows["sources"][3] == (
        "[1] 배수 논문 · 지어낸 연구소 · 2024 · OpenAlex\nhttps://example.com/1"
    )
    # 빈 구획은 빈칸이 아니라 까닭을 적는다(기능 화면·한글 파일과 같은 말)
    assert rows["domestic"][3] == "근거가 확인된 내용이 없습니다"


def test_self_check_shows_verdicts_and_opinions():
    check = {
        "criteria": [
            {
                "key": "scope",
                "label": "제안범위의 적정성",
                "verdict": "partly",
                "verdict_label": "일부 충족",
                "reason": "범위가 넓다.",
                "basis_titles": ["연구목적", "연구방법"],
            }
        ],
        "required": [
            {"key": "budget", "label": "소요예산", "status": "missing", "status_label": "누락"}
        ],
        "advice": [{"text": "범위를 좁힌다."}, {"text": "예산을 적는다."}],
        "overlap": [{"title": "다른 과제"}],
    }
    body = read("self_check", {"check": check})
    assert [r for r in table(body) if r[3]] == [
        (
            "criterion_scope",
            "평가 기준",
            "1. 제안범위의 적정성",
            "참고 판단: 일부 충족\n범위가 넓다.\n근거 항목: 연구목적, 연구방법",
        ),
        ("required_budget", "필수 기재사항", "소요예산", "누락"),
        ("advice", "AI 의견", "보완 권고", "- 범위를 좁힌다.\n- 예산을 적는다."),
    ]
    assert "다른 과제" not in str(body)


# ── 길면 자르되 조용히 자르지 않는다 ───────────────────────────
def one(text: str) -> str:
    return reading.finish([ShareItem(key="a", title="항목", text=text)])[0].text


def test_long_text_is_cut_between_lines_and_says_how_much():
    line = "1. 센서 · 금액 1,234,567천원"
    text = "\n".join([line] * 2000)
    *kept, note = one(text).split("\n")
    assert set(kept) == {line} and len("\n".join(kept)) > reading.MAX_ITEM_TEXT - 100
    left = len(text) - len("\n".join(kept))
    assert note == f"이하 줄임 — {left:,}자가 더 있습니다"
    assert len(one(text)) <= reading.MAX_ITEM_TEXT
    fits = "가" * reading.MAX_ITEM_TEXT
    assert one(fits) == fits  # 꼭 상한이면 그대로


def test_a_single_long_line_keeps_its_head_and_never_half_a_number():
    words = one("첫 줄\n" + "배수 " * 9000)
    head, note = words.rsplit("\n", 1)
    assert len(head) > 19_000 and head.endswith("배수") and note.startswith("이하 줄임 — ")
    room = reading.MAX_ITEM_TEXT - 40
    solid = one("가" * (room - 3) + "1,234,567천원" + "나" * 100)  # 띄어쓰기가 없는 줄
    assert solid.split("\n")[0] == "가" * (room - 3)


def test_too_many_items_are_gathered_in_the_last_one():
    items = [ShareItem(key=f"k{i}", title=f"제목{i}", text=f"글{i}") for i in range(300)]
    out = reading.finish(items)
    assert len(out) == reading.MAX_ITEMS and out[-1].key == WHOLE_KEY
    rest = out[-2]
    assert rest.key == reading.REST_KEY and rest.title == "나머지 항목 102개"
    assert "제목198\n글198" in rest.text and rest.text.endswith("제목299\n글299")
    full = items[: reading.MAX_ITEMS - 1]
    assert [i.key for i in reading.finish(full)] == [*(i.key for i in full), WHOLE_KEY]


def test_odd_and_repeated_keys_keep_their_text():
    keys = ["goal", "goal", "Bad Key", WHOLE_KEY]
    out = reading.finish(ShareItem(key=k, title="t", text=f"글{n}") for n, k in enumerate(keys))
    assert [(i.key, i.text) for i in out] == [
        ("goal", "글0"),
        ("item_2", "글1"),
        ("item_3", "글2"),
        (WHOLE_KEY, ""),
    ]
