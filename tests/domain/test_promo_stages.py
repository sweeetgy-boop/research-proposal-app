"""연구과제 홍보문 단계 규칙 (ADR 0106 덧붙임) — 순수 함수 표. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import itertools

import pytest

from rra.domain.models.promo import PromoContent, PromoSettings, StageMeta, StageSource
from rra.domain.rules import promo as R
from rra.domain.rules import promo_stages as S

# ── 1. 기본 단계 ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("project_stage", "want"),
    [
        ("proposal", "start"),
        ("review", "start"),
        ("plan", "start"),
        ("running", "interim"),
        ("done", "final"),
        ("", "start"),  # 모르면 가장 조심스러운 시작
        ("unknown", "start"),
        (None, "start"),
    ],
)
def test_default_stage_table(project_stage, want):
    assert S.default_stage(project_stage) == want


def test_stage_labels_and_first_line():
    assert [S.stage_line(s) for s in ("start", "interim", "final")] == [
        "홍보 단계: 시작",
        "홍보 단계: 중간",
        "홍보 단계: 종료",
    ]
    assert S.clean_stage("interim") == "interim"
    with pytest.raises(S.StageInputError):
        S.clean_stage("after")


# ── 2. 특허 안내 (8가지 × 단계 → none / caution / filed_notice) ─────────
@pytest.mark.parametrize(
    ("has_docs", "filed", "chose", "want"),
    [
        (False, False, False, "none"),
        (True, False, False, "caution"),  # 특허 문서 있음 + 출원 완료 표시 없음
        (False, False, True, "caution"),  # 예상 성과에서 특허를 고름
        (True, False, True, "caution"),
        (False, True, False, "filed_notice"),  # 표시를 켰다 = 특허가 있다(문서 유무와 무관)
        (True, True, False, "filed_notice"),
        (False, True, True, "filed_notice"),
        (True, True, True, "filed_notice"),
    ],
)
def test_patent_notice_table(has_docs, filed, chose, want):
    for stage in ("start", "interim"):
        assert S.patent_notice(stage, has_docs, filed, chose) == want
        assert S.needs_patent_caution(stage, has_docs, filed, chose) is (want == "caution")
    # 종료: 출원 완료 표시면 안내 한 줄, 아니면 none(출원 전 주의 없음)
    final_want = "filed_notice" if filed else "none"
    assert S.patent_notice("final", has_docs, filed, chose) == final_want


@pytest.mark.parametrize(
    ("stage", "has_docs", "filed", "chose", "want"),
    [
        ("final", False, True, False, "filed_notice"),  # 종료·문서 없음·표시 → 안내
        ("start", False, True, False, "filed_notice"),  # 시작·문서 없음·표시 → 안내
        ("interim", False, True, False, "filed_notice"),
        ("final", True, False, True, "none"),
        ("start", True, False, False, "caution"),
    ],
)
def test_patent_notice_owner_cases(stage, has_docs, filed, chose, want):
    assert S.patent_notice(stage, has_docs, filed, chose) == want
    assert S.FILED_NOTICE == "출원 이후 추가된 개선 내용은 공개 전 확인"


def test_needs_confirm():
    assert S.needs_confirm("start", "project") and S.needs_confirm("interim", "project")
    assert S.needs_confirm("final", "project")  # 과제 문서(사번 주인의 글)로 만든 종료 홍보문
    assert not S.needs_confirm("final", "summary")  # 공시 요약문은 이미 공개된 글


# ── 3. 시작 문장 ─────────────────────────────────────────
START_KEEP = [
    "선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발할 계획이다.",
    "2027년까지 판독 정확도 95% 달성을 목표로 한다.",
    "점검 시간을 줄이고자 한다.",
    "철도연구원은 선로 배수 점검 자동화 연구를 추진한다.",
    "연구는 2027년 1월부터 12월까지 진행할 예정이다.",
    "배수 불량 구간을 빨리 찾아 노반 침하를 줄일 것으로 기대된다.",
    "현장 적용을 위해 시험 구간을 정할 방침이다.",
    "목표 달성을 위해 시험 구간 12곳을 살필 계획입니다.",
    "개발 완료를 목표로 한다.",
    "선로 배수 점검 자동화 연구에 착수한다.",
    "영상 판독 기술 개발에 나선다.",
    "정확도를 높이고자 합니다.",
]
START_DROP = [
    ("선로 배수로 막힘을 영상으로 판독하는 방법을 개발했다.", S.DROP_RESULT),
    ("정확도를 95%까지 높였다.", S.DROP_RESULT),
    ("점검 시간이 절반으로 줄었다.", S.DROP_RESULT),
    ("개발된 기술을 현장에 적용할 계획이다.", S.DROP_RESULT),
    ("연구 성과를 현장에 알릴 계획이다.", S.DROP_RESULT),
    ("시험 구간에서 성공적으로 검증할 계획이다.", S.DROP_RESULT),
    ("판독 시스템 구축을 완료하였다.", S.DROP_RESULT),
    ("현장 시험에서 효과를 입증한 기술이다.", S.DROP_RESULT),
    ("세 배 빨라진 점검을 알릴 계획이다.", S.DROP_RESULT),
    ("판독 정확도가 크게 향상됐다.", S.DROP_RESULT),
    ("선로 배수 점검의 정확도가 높다.", S.DROP_NOT_PLAN),
    ("이 연구는 노반 침하 문제를 다룬다.", S.DROP_NOT_PLAN),
    ("배수로 판독 기술.", S.DROP_NOT_PLAN),
]


@pytest.mark.parametrize("text", START_KEEP)
def test_start_keeps_plan_sentences(text):
    assert S.start_problem(text, short=False) is None


@pytest.mark.parametrize(("text", "reason"), START_DROP)
def test_start_drops_results_and_non_plan_sentences(text, reason):
    assert S.start_problem(text, short=False) == reason


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("선로 배수 점검 자동화 연구 착수", None),  # 짧은 칸은 명사형도 된다
        ("배수로 영상 판독", None),
        ("영상 판독 개발 완료", S.DROP_RESULT),
        ("점검 자동화 개발 성공", S.DROP_RESULT),
        ("세 배 빨라진 점검", S.DROP_RESULT),
        ("연구 성과 소개", S.DROP_RESULT),
    ],
)
def test_start_short_fields_allow_nouns_but_not_results(text, want):
    assert S.start_problem(text, short=True) == want


# ── 4. 중간 "최종 성과" 꼴 ────────────────────────────────
@pytest.mark.parametrize(
    "text",
    [
        "최종 성과를 정리했다.",
        "최종 결과가 나왔다.",
        "판독 시스템 개발을 완료했다.",
        "판독 모델을 완성하였다.",
        "연구를 마무리했다.",
        "시험을 성공적으로 마쳤다.",
        "연구 목표를 모두 달성했다.",
        "목표를 달성했다.",
        "완료된 판독 시스템을 소개한다.",
        "연구를 마쳤다.",
    ],
)
def test_interim_drops_final_claims(text):
    assert S.interim_problem(text) == S.DROP_FINAL


@pytest.mark.parametrize(
    "text",
    [
        "1차 시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다.",
        "최종 목표는 판독 정확도 90%이다.",
        "판독 기준을 마련하는 중이다.",
        "2차년도에는 시험 구간을 넓힐 계획이다.",
    ],
)
def test_interim_keeps_progress_sentences(text):
    assert S.interim_problem(text) is None


def test_interim_final_claim_is_dropped_even_when_the_document_says_it():
    allowed = "[보고서 · 5. 연구개발 결과] 1단계 판독 모델 개발을 완료했다."
    got, drops = R.build_drafts(
        {"news": {"title": "중간 소개", "body": ["1단계 판독 모델 개발을 완료했다."]}},
        ["news"],
        allowed,
        [],
        PromoSettings(),
        stage="interim",
    )
    assert got["news"].body == [] and drops.by_reason == {S.DROP_FINAL: 1}


# ── 5. 특허 출원 전 주의: 방법 칸 낱말 ─────────────────────
def test_method_only_terms():
    method = ["CNN 기반 영상 분할 알고리즘으로 배수로 경계를 판독하는 방법", "LiDAR 점군 정합"]
    other = ["선로 배수로 막힘을 영상으로 판독하는 기술을 만들 계획"]
    terms = S.method_only_terms(method, other)
    assert terms == ["분할", "알고리즘", "경계", "CNN", "점군", "정합", "LiDAR"]
    # 다른 칸에도 있는 말(배수로·영상·판독)·흔한 말(기반·방법)은 빼고, 상한을 지킨다
    assert not {"배수로", "영상", "판독", "기반", "방법"} & set(terms)
    assert S.method_only_terms(method, other, limit=2) == ["분할", "알고리즘"]
    assert S.method_only_terms([], other) == []
    assert S.method_terms_in("점군 정합으로 경계를 찾는다", terms) == ["경계", "점군", "정합"]
    assert S.method_warning(["점군", "정합"]) == "기술 세부로 보이는 낱말: 점군, 정합"
    assert S.method_warning([]) is None


def test_caution_drops_sentences_with_method_terms_only_when_given():
    allowed = "[연구계획서 · 최종목표] 선로 배수로 막힘을 영상으로 판독할 계획이다."
    body = [
        "점군 정합으로 배수로를 판독할 계획이다.",
        "선로 배수로 막힘을 영상으로 판독할 계획이다.",
    ]
    data = {"press": {"title": "착수", "subtitle": "", "body": body}}
    on, drops = R.build_drafts(
        data, ["press"], allowed, [], PromoSettings(), stage="start", method_terms=["점군", "정합"]
    )
    assert on["press"].body == [body[1]] and drops.by_reason == {S.DROP_METHOD: 1}


# ── 6. 자료 칸 ────────────────────────────────────────────
@pytest.fixture(scope="module")
def specs():
    from pathlib import Path

    import yaml  # 시험에서만 — 서식 등록 정보를 그대로 읽는다

    from rra.domain.models.form import FormSpec

    root = Path(__file__).parents[2] / "config" / "forms"
    return {
        fid: FormSpec.model_validate(yaml.safe_load((root / f"{fid}.yaml").read_text("utf-8")))
        for fid in ("bylaw_annex02", "bylaw_annex03", "bylaw_annex06")
    }


def test_field_tables_point_at_registered_form_keys(specs):
    for kind, fields in S.SOURCE_FIELDS.items():
        spec = specs[S.SOURCE_FORMS[kind]]
        for ref in fields:
            section = spec.section(ref.key)
            assert section is not None, (kind, ref.key)
            if ref.column:
                assert ref.column in {c.key for c in section.columns}, (kind, ref.key)
    # 사람 이름이 드는 칸은 표에 없다
    keys = {(k, r.key) for k, f in S.SOURCE_FIELDS.items() for r in f}
    for bad in [("research_plan", "staff"), ("proposal", "proposer_name"), ("report", "lead")]:
        assert bad not in keys
    for bad in [("report", "members"), ("proposal", "head_name")]:
        assert bad not in keys


def test_material_items_and_text_without_method_when_caution(specs):
    from tests.fakes_promo import PLAN_VALUES

    items = S.material_items("research_plan", specs["bylaw_annex03"], PLAN_VALUES)
    roles = {i.title: i.role for i in items}
    assert roles["최종목표"] == "goal" and roles["연구기간"] == "period"
    assert any(i.role == "method" for i in items)
    text = S.material_text(items, caution=False, chars=4000)
    assert "LiDAR" in text and "[연구계획서 · 최종목표]" in text
    cautious = S.material_text(items, caution=True, chars=4000)
    assert "LiDAR" not in cautious and "CNN" not in cautious and "최종목표" in cautious
    assert "홍길동" not in text  # 참여연구원 표는 읽지 않는다
    terms = S.method_terms_of(items, limit=60)
    assert "LiDAR" in terms and "CNN" in terms and "배수로" not in terms


def test_slides_items_only_from_interim_meetings():
    content = {
        "meeting": "interim",
        "slides": [
            {"key": "purpose", "title": "연구 목적", "bullets": [{"text": "배수로 판독"}]},
            {"key": "progress", "title": "추진 경과", "bullets": [{"text": "점군 정합"}]},
            {"key": "results", "title": "중간 결과", "bullets": [], "placeholder": "직접 채워"},
            {"key": "budget", "title": "참고", "bullets": [{"text": "예산"}]},
        ],
    }
    items = S.slides_items(content)
    assert [(i.title, i.role) for i in items] == [("연구 목적", "goal"), ("추진 경과", "method")]
    assert S.slides_items({**content, "meeting": "kickoff"}) == []
    assert S.slides_items(None) == []


@pytest.mark.parametrize(
    ("title", "want"),
    [
        ("2027 중간보고서", "interim"),
        ("연구 중간 보고", "interim"),
        ("연구완료보고서", "final"),
        ("최종 보고서", "final"),
        ("연구완료 (중간) 보고서", None),  # 서식 이름 그대로 — 가를 수 없다
        ("보고서", None),
        ("", None),
    ],
)
def test_report_phase_by_title(title, want):
    assert S.report_phase(title) == want


# ── 7. 기존 문서 = 종료 ───────────────────────────────────
def test_legacy_content_without_stage_reads_as_final():
    legacy = {"kinds": ["press"], "press": {"title": "t", "subtitle": "", "body": ["b."]}}
    got = R.read_content(legacy)
    assert got.stage == "final" and got.press.title == "t"
    assert R.stage_meta({"promo_source": {"doc_id": "alio:x"}}) == StageMeta()
    assert R.stage_meta(None).basis == "summary"
    # 저장할 때만 새 꼴 — 다시 덤프하면 stage 가 생긴다
    assert PromoContent.model_validate(legacy).model_dump()["stage"] == "final"


def test_confirm_meta_round_trip_and_common_save_keeps_stage():
    meta = R.with_confirm({"promo_source": {}}, "2026-12-21T00:00:00+00:00")
    assert R.confirmed_at(meta) == "2026-12-21T00:00:00+00:00"
    assert R.confirmed_at(R.with_confirm(meta, None)) is None
    assert R.confirmed_at({"promo_confirm": "yes"}) is None
    current = PromoContent(stage="start", kinds=["news"])
    current = R.read_content(current.model_dump())
    out = R.apply_full_content(
        current, {"stage": "final", "news": {"title": "고침", "body": []}, "confirmed": True}
    )
    assert out.stage == "start" and out.news.title == "고침"


def test_project_source_line():
    meta = StageMeta(
        stage="start",
        basis="project",
        sources=[StageSource(kind="research_plan", doc_id="d-1", title="지어낸 계획서")],
    )
    assert R.source_line(R.PromoSource(), meta) == "근거: 연구계획서 「지어낸 계획서」"
    assert R.doc_title("지어낸 과제", "interim") == "연구과제 홍보문(중간) — 지어낸 과제"


def test_every_stage_drop_reason_has_a_label():
    for reason in S.STAGE_DROP_REASONS:
        assert R.dropped_notice(R.DropCounts(by_reason={reason: 1}), "project").endswith(")")


def test_patent_notice_final_is_never_caution():
    for combo in itertools.product([False, True], repeat=3):
        assert S.patent_notice("final", *combo) != "caution"
        assert S.patent_notice("start", *combo) in S.PATENT_NOTICES


# ── 검토 반영: 끝난 일 꼴·짧은 칸 결과 명사형·중간 최종 성과 꼴 ─────────────
@pytest.mark.parametrize(
    ("text", "short"),
    [
        ("이미 시범 적용을 마친 판독 기술을 현장에 넓힐 계획이다.", False),
        ("개발이 끝난 판독 기술을 현장에 쓸 계획이다.", False),
        ("시험을 마치고 현장에 적용할 계획이다.", False),
        ("이미 확보한 자료로 연구를 추진한다.", False),
        ("판독 시스템 구축함", True),
        ("시험 운영으로 효과를 확인함", True),
        ("판독 모델 개발 완료됨", True),
        ("마무리된 시험 결과", True),
    ],
)
def test_start_drops_finished_forms_even_in_short_fields(text, short):
    assert S.start_problem(text, short=short) == S.DROP_RESULT
    # 원문에 있어도 버린다(원문 칸 한정 완화는 계획 서술만)
    src = S.StartSource(all=S.source_sentences([text]), goal=S.source_sentences([text]))
    assert S.start_problem(text, short=short, source=src) == S.DROP_RESULT


@pytest.mark.parametrize("text", ["정확도 향상을 목표로 함", "기대효과 포함", "배수로 영상 판독"])
def test_short_field_nouns_that_are_not_results(text):
    assert S.start_problem(text, short=True) is None


@pytest.mark.parametrize(
    "text",
    [
        "최종 목표 달성",
        "최종 목표를 달성하였다.",
        "판독 기술 개발을 마쳤다.",
        "1단계 과제를 마치었다.",
        "목표를 모두 이뤘다.",
        "1차년도 목표를 100% 달성하였다.",
        "연차 목표를 계획대로 달성함",
    ],
)
def test_interim_drops_more_final_claims(text):
    assert S.interim_problem(text) == S.DROP_FINAL
    allowed = f"[보고서 · 5. 연구개발 결과] {text}"  # 자료에 있어도 버린다
    got, drops = R.build_drafts(
        {"news": {"title": "", "body": [text]}},
        ["news"],
        allowed,
        [],
        PromoSettings(),
        stage="interim",
    )
    assert got["news"].body == []


def test_stage_warning_for_human_edits():
    start = R.read_content(
        {
            "stage": "start",
            "kinds": ["press", "video"],
            "press": {
                "title": "판독 시스템 구축함",
                "subtitle": "",
                "body": ["판독 기술을 개발했다.", "판독 기술을 만들 계획이다."],
            },
            "video": {"scenes": [{"scene": "", "caption": "배수로 영상 판독", "narration": ""}]},
        }
    )
    warn = R.stage_warning(start)
    assert warn.startswith(R.START_WARNING) and "판독 시스템 구축함" in warn and "개발했다" in warn
    assert "만들 계획" not in warn
    interim = R.read_content(
        {
            "stage": "interim",
            "kinds": ["news"],
            "news": {"title": "중간 소개", "body": ["최종 성과를 정리했다."]},
        }
    )
    assert R.stage_warning(interim).startswith(R.INTERIM_WARNING)
    final = R.read_content(
        {"kinds": ["news"], "news": {"title": "t", "body": ["개발을 완료했다."]}}
    )
    assert R.stage_warning(final) is None  # 종료는 단계 경고 없음
    ok = R.read_content(
        {
            "stage": "start",
            "kinds": ["news"],
            "news": {"title": "착수", "body": ["추진할 계획이다."]},
        }
    )
    assert R.stage_warning(ok) is None


# ── 재검토 반영 ───────────────────────────────────────────
@pytest.mark.parametrize(
    ("text", "short", "want"),
    [
        (
            "영상 이미지를 판독하는 기술을 개발할 계획이다.",
            False,
            None,
        ),  # "이미지"는 "이미"가 아니다
        ("이미지 판독 연구 착수", True, None),
        ("이미 확보한 자료로 연구를 추진한다.", False, S.DROP_RESULT),
        ("과제가 끝나면 현장에 적용할 계획이다.", False, None),  # 조건절은 앞으로의 일
        ("시험을 마치면 현장에 적용할 계획이다.", False, None),
        ("연구를 끝내면 결과를 공유할 계획이다.", False, None),
        ("개발이 끝난 판독 기술을 현장에 쓸 계획이다.", False, S.DROP_RESULT),
        ("레일 결함", True, None),  # 명사·의존 꼴 "~함"은 결과가 아니다
        ("철도 안전 강화를 위함", True, None),
        ("기대효과 포함", True, None),
        ("판독 시스템 구축함", True, S.DROP_RESULT),
        ("판독 모델 개발됨", True, S.DROP_RESULT),
        ("현장 적용 완료함", True, S.DROP_RESULT),
    ],
)
def test_rereview_start_cases(text, short, want):
    assert S.start_problem(text, short=short) == want


def test_interim_test_runs_are_progress_but_finishing_the_work_is_not():
    assert S.interim_problem("1차 현장 시험을 마쳤다.") is None  # 중간 진행 사항
    for text in ("판독 기술 개발을 마쳤다.", "연구를 마쳤다.", "1단계 과제를 마치었다."):
        assert S.interim_problem(text) == S.DROP_FINAL


def test_report_content_keys_table_matches_the_server():
    import json
    from pathlib import Path

    table = json.loads(
        (Path(__file__).parents[1] / "fixtures" / "promo" / "report_content_fields.json").read_text(
            "utf-8"
        )
    )["keys"]
    keys: list[str] = []
    for ref in S.REPORT_FIELDS:
        if ref.key not in keys:
            keys.append(ref.key)
    assert table == keys
