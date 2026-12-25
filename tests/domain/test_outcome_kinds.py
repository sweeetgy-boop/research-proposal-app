"""예상 성과의 종류 규칙 (ADR 0122) — 설정 검증, 구절·부서·적용 대상 대조, 이름(안) 규칙, 상한,
순서, 문장, 옛 코드(c6caa599)가 새 문서를 읽는 꼴. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from rra.composition import build_forms
from rra.config_loader import feature_config
from rra.domain.models.outcome_kinds import DEFAULT_KINDS, KindCandidate, OutcomeKind
from rra.domain.models.outcomes import (
    BasisItem,
    Candidate,
    OutcomesContent,
    OutcomesSettings,
    SameContentRule,
)
from rra.domain.models.selection import UTILIZATION
from rra.domain.rules import outcome_facts as facts
from rra.domain.rules import outcome_kinds as kinds
from rra.domain.rules import outcomes as rules
from rra.domain.rules.outcome_checks import chosen_lines
from rra.settings import Settings
from tests import outcomes_c6caa599 as old

METHOD = (
    "선로 배수로 영상을 수집하고, 배수 점검 절차를 정리하여 시설처에서 쓰는 점검 도구를 만든다. "
    "점검·정비 기록을 함께 모은다"
)
BASIS = [
    BasisItem(key="title", title="연구과제명", text="선로 배수 막힘 영상 감지"),
    BasisItem(key="method", title="연구방법", text=METHOD),
]
BY_KEY = {b.key: b for b in BASIS}


def config() -> OutcomesSettings:
    return feature_config(Settings(), "outcomes", OutcomesSettings)


def kind(key: str) -> OutcomeKind:
    found = config().kind(key)
    assert found is not None
    return found


def item(title: str, **kw) -> dict:
    return {"title": title, "basis": ["method"], "quote": "배수 점검 절차를 정리하여", **kw}


def check(title: str, key: str = "manual", users: str = "", **kw):
    return kinds.check_kind(
        item(title, **kw), kind(key), basis=BY_KEY, settings=config(), users=users
    )


# ── 설정 ─────────────────────────────────────────────────
def test_config_has_the_ten_kinds_with_limits_and_links():
    cfg = config()
    assert [(k.key, k.label, k.max) for k in cfg.kinds] == [
        ("patent", "특허", 5),
        ("paper", "논문", 5),
        ("manual", "매뉴얼·지침", 3),
        ("software", "컴퓨터 프로그램", 3),
        ("regulation", "규정·업무기준 제·개정", 3),
        ("prototype", "시제품·장치", 3),
        ("facility", "설비·유지보수 방법 개선", 3),
        ("utility_design", "실용신안·디자인", 3),
        ("decision", "의사결정·협상 자료", 3),
        ("other", "기타", 3),
    ]
    assert all(k.checks for k in cfg.kinds)
    assert [k.key for k in cfg.kinds if k.pre_filing] == ["patent", "utility_design"]
    # 표준은 "기타"로만 보이고 근거가 없다는 기록은 화면에 나가지 않는 칸에만 있다
    other = cfg.kind("other")
    assert other.rule == "" and "확인 필요" in other.rule_note
    for k in cfg.kinds:
        shown = " ".join([k.label, k.rule, k.effect_line, k.use_line])
        assert "확인 필요" not in shown
        assert k.rule or k.key == "other"


def test_config_group_and_check_keys_exist_in_the_forms():
    forms = build_forms()
    checks = {}
    for form in ("bylaw_annex02", "bylaw_annex03", "bylaw_annex06"):
        section = forms[form].section("utilization_methods")
        checks[form] = [(o.key, facts.norm(o.label)) for o in section.options]
    # 가운뎃점 문자만 다르고 세 서식의 가~차는 같다
    assert checks["bylaw_annex02"] == checks["bylaw_annex03"] == checks["bylaw_annex06"]
    keys = [k for k, _ in checks["bylaw_annex02"]]
    assert set(keys) == set(UTILIZATION)
    for k in config().kinds:
        assert set(k.checks) <= set(keys) - {"commercialization"}
        assert forms["bylaw_annex06"].section(k.report_group) is not None


def base_kind(**kw) -> dict:
    return {
        "key": "video",
        "label": "교육 영상",
        "effect_line": "교육 영상 「{title}」",
        "use_line": "교육 영상 「{title}」 배포 검토",
        **kw,
    }


@pytest.mark.parametrize(
    "bad",
    [
        {"checks": ["commercialization"]},
        {"checks": ["없는_항목"]},
        {"checks": ["manual", "manual"]},
        {"max": 4},
        {"max": 0},
        {"key": "Video"},
        {"key": "../x"},
        {"effect_line": "이름 자리가 없다"},
        {"use_line": "{title} {title}"},
        {"use_line": "{title} {other}"},
        {"report_group": "licenses"},
        {"모르는칸": 1},
        {"label": ""},
    ],
)
def test_bad_kind_settings_are_refused(bad):
    OutcomeKind.model_validate(base_kind())
    with pytest.raises(ValidationError):
        OutcomeKind.model_validate(base_kind(**bad))


def test_kind_list_needs_patent_paper_and_unique_names():
    patent, paper = DEFAULT_KINDS
    video = OutcomeKind.model_validate(base_kind())
    OutcomesSettings(kinds=(patent, paper, video))
    twin = video.model_copy(update={"key": "video2"})
    for bad in ((patent,), (patent, paper, video, video), (patent, paper, video, twin)):
        with pytest.raises(ValidationError):
            OutcomesSettings(kinds=bad)


def test_limits_per_kind():
    cfg = config()
    assert (cfg.limit("patent"), cfg.limit("manual"), cfg.limit("없음")) == (5, 3, 0)
    assert cfg.model_copy(update={"max_per_branch": 2}).limit("patent") == 2
    assert cfg.model_copy(update={"max_per_branch": 2}).limit("manual") == 3


# ── 나오는 구절 ───────────────────────────────────────────
def test_quote_must_be_in_the_named_item():
    good, _ = check("배수 점검 매뉴얼")
    assert good is not None
    assert (good.quote, good.basis, good.basis_titles) == (
        "배수 점검 절차를 정리하여",
        ["method"],
        ["연구방법"],
    )
    for quote in ("배수 점검 절차를 새로 만들어", "", None, "배수", 3):
        assert check("배수 점검 매뉴얼", quote=quote) == (None, "quote"), quote
    # 다른 항목에만 있는 구절은 그 항목의 근거가 아니다
    assert check("배수 점검 매뉴얼", basis=["title"]) == (None, "quote")
    assert check("배수 점검 매뉴얼", basis=["없는칸"]) == (None, "basis")


def test_quote_ignores_spacing_and_middle_dot_shapes():
    for quote in ("점검ㆍ정비  기록을 함께", "점검・정비 기록을 함께", '"점검·정비 기록을 함께"'):
        assert facts.quoted(quote, ["method"], BY_KEY)[0] == "method", quote


def test_quote_forgives_end_marks_and_reference_marks_only():
    basis = {
        "goal": BasisItem(key="goal", title="목표", text="막힘을 **영상으로** 일찍[1] 찾아 알린다")
    }
    for quote in (
        "막힘을 영상으로 일찍 찾아.",
        "막힘을 **영상으로** 일찍[1] 찾아…",
        "“막힘을 영상으로 일찍 찾아”.",
    ):
        assert facts.quoted(quote, ["goal"], basis) == ("goal", "막힘을 영상으로 일찍 찾아"), quote
    for quote in ("막힘을 영상으로 일찍, 찾아", "막힘을 (영상으로) 일찍 찾아", "막힘을 바로 찾아"):
        assert facts.quoted(quote, ["goal"], basis) == ("", ""), quote


def test_quoted_item_comes_first_in_basis():
    c, _ = check("배수 점검 매뉴얼", basis=["title", "method"])
    assert c is not None and c.basis == ["method", "title"]


# ── 쓸 부서·적용 대상 ─────────────────────────────────────
@pytest.mark.parametrize(
    ("value", "users", "shown"),
    [
        ("시설처", "", "시설처"),  # 과제 글에 있다
        ("전기처", "", ""),  # 어디에도 없다
        ("전기처", "시설처·전기처 등", "전기처"),
        ("기처", "시설처·전기처", ""),  # 이름의 조각
        ("시설", "", ""),  # 과제 글의 낱말이지만 부서 꼴이 아니다
        ("시설처, 전기처", "", "시설처"),  # 있는 것만
        (["시설처", "전기처"], "전기처", "시설처, 전기처"),
        ("시설처 담당", "", ""),
        ("시설처에서는", "", ""),  # 조사가 붙은 것은 이름이 아니다
        (None, "시설처", ""),
        ("", "시설처", ""),
        ({"a": 1}, "시설처", ""),
    ],
)
def test_department_only_when_written_in_the_input(value, users, shown):
    c, reason = check("배수 점검 매뉴얼", users=users, department=value)
    assert reason is None and c is not None  # 부서를 몰라도 후보는 남는다
    assert c.department == shown


def test_words_that_only_look_like_departments():
    texts = ["한국 철도의 배수로 내부 점검과 전국 출처"]
    for name in ("한국", "내부", "전국", "출처"):
        assert facts.department_of(name, users="", texts=texts) == ""


def test_department_behind_stacked_particles():
    for text in ("시설처에서는 점검을 한다", "시설처만의 일", "시설처에서도, 쓴다", "시설처에게는"):
        assert facts.department_of("시설처", users="", texts=[text]) == "시설처", text
    assert facts.department_of("전기처", users="", texts=["전기처리를 한다"]) == ""


def test_parts_and_role_words_are_not_departments():
    texts = ["용접부·이음부·분기부를 보고 담당 부서와 시설부, 안전관리부, 가상본부가 함께 쓴다"]
    for name in ("용접부", "이음부", "분기부", "담당", "부서", "담당 부서"):
        assert facts.department_of(name, users="", texts=texts) == "", name
    for name in ("담당", "부서", "담당 부서"):  # 일반어는 활용 부서 칸에 있어도 이름이 아니다
        assert facts.department_of(name, users=texts[0], texts=texts) == "", name
    for name in ("시설부", "안전관리부", "가상본부"):
        assert facts.department_of(name, users="", texts=texts) == name


def test_a_bu_department_the_user_wrote_is_taken_as_is():
    texts = ["궤도부와 승무부의 배수로를 본다"]
    for name in ("궤도부", "승무부", "역무부"):
        assert facts.department_of(name, users="궤도부, 승무부·역무부", texts=texts) == name
        assert facts.department_of(name, users="", texts=texts) == "", name  # 본문에서는 종전대로
    assert facts.department_of("승무부", users="궤도부", texts=texts) == ""


def test_a_real_terms_name_outside_the_input_is_dropped():
    """규정·지침이라는 말이 없어도 약관·통칙·정관은 규정류 이름이다(설정 `rule_words`)."""
    basis = {
        "method": BasisItem(key="method", title="방법", text="승차권 확인 절차를 정리하여 보인다")
    }

    def got(title):
        row = item(title, quote="승차권 확인 절차를 정리하여")
        return kinds.check_kind(row, kind("regulation"), basis=basis, settings=config())

    for title in (
        "여객운송약관 승차권 조항 개정(안)",
        "여객운송통칙 승차권 편",
        "가상공사정관 승차권 조항",
    ):
        assert got(title) == (None, "invented"), title
    assert got("승차권 확인 약관 개정(안)")[0] is not None


@pytest.mark.parametrize(
    ("target", "text"),
    [("도로", "속도를 재고 도면을 만든다"), ("고가", "고속 구간"), ("수도", "하수도와 횟수")],
)
def test_one_letter_left_by_a_particle_is_not_a_match(target, text):
    assert facts.target_of(target, texts=[text]) == ""
    assert facts.target_of(target, texts=[f"{text} {target}의 점검"]) == target
    basis = {**BY_KEY, "goal": BasisItem(key="goal", title="목표", text=text)}
    got = kinds.check_kind(
        item(f"배수 {target} 점검 기준"), kind("regulation"), basis=basis, settings=config()
    )
    assert got == (None, "invented")


def test_words_spanning_the_text_must_end_where_a_word_ends():
    source = facts.SourceText(["레일 용접부를 보고, 배수 점검을 한다. 하수도"])
    for word in ("레일용접부", "배수점검", "점검", "용접", "하수도", "배수점검을"):
        assert source.has(word), word
    for word in ("레일용접", "일용접부", "배수점", "수도", "없는말", ""):
        assert not source.has(word), word


def test_target_goes_through_the_shared_check():
    # 낱말은 모두 과제 글에 있지만 단위가 다른 수치
    assert facts.target_of("배수로 30곳", texts=["배수로 30곳을 본다"]) == "배수로 30곳"
    assert facts.target_of("배수로 30%", texts=["배수로 30곳을 본다"]) == ""


def test_target_words_must_all_be_in_the_text():
    assert check("배수 점검 매뉴얼", target="선로 배수로")[0].target == "선로 배수로"
    assert check("배수 점검 매뉴얼", target="배수로를 점검")[0].target == "배수로를 점검"
    for bad in ("터널 배수로", "배수로 30곳", "가" * 200, None, 3):
        c, _ = check("배수 점검 매뉴얼", target=bad)
        assert c is not None and c.target == "", bad


# ── 이름(안) ─────────────────────────────────────────────
def test_new_rule_names_need_every_front_word_in_the_text():
    ok = [
        ("배수 점검 지침", "manual"),
        ("배수 점검 지침 개정(안)", "manual"),
        ("배수로 점검 업무기준 제·개정(안)", "regulation"),
        ("선로 배수 점검 규정 신설", "regulation"),
        ("배수점검 세칙(안)", "regulation"),
    ]
    for title, key in ok:
        c, reason = check(title, key)
        assert c is not None and c.title == title, (title, reason)
    invented = [
        ("가상안전관리지침", "manual"),
        ("배수 안전관리 지침 개정(안)", "manual"),
        ("배수 터널 업무기준", "regulation"),
        ("전국철도 배수 점검 규정 개정", "regulation"),
        ("가상업무기준에 따른 배수 점검 규정", "regulation"),
        ("배수 터널기준에 따른 점검 기준", "regulation"),
        ("가상업무기준에 따른 배수 점검표", "regulation"),  # 이름이 제목 가운데에 들어도
        ("규정 개정(안)", "regulation"),
    ]
    for title, key in invented:
        c, reason = check(title, key)
        assert c is None and reason in ("invented", "basis"), title


# 검토자가 통과시킨 실제 규정 이름의 꼴 — 과제 글에 낱말이 흩어져 있어도 버린다
REAL_NAMES = [
    ("철도차량운전규칙 배수 점검 조항 개정(안)", "regulation"),
    ("철도건설규칙 배수 조항 개정(안)", "regulation"),
    ("운전취급 요령 배수로 부문 개정(안)", "regulation"),
    ("선로점검예규 배수로 부문 개정(안)", "regulation"),
    ("시설업무편람 배수로 편", "manual"),
    ("시설물관리규정집 배수로 부문", "regulation"),
    ("선로보수기준표 배수로 부문", "regulation"),
    ("선로유지관리지침서 배수로 편", "manual"),
    ("철도비상사태 위기대응 실무매뉴얼 배수로 편", "manual"),
    ("선로점검 업무기준 배수로 해설서", "regulation"),
    ("선로유지관리기준 배수로 해설 자료", "other"),
    ("철도표준규격 배수로 부문(안)", "other"),
]
SCATTERED = (
    "철도 선로의 배수로 영상을 모은다. 차량 운전 시각을 피해 시설물 점검을 하고, 보수와 유지 관리 "
    "기록을 함께 정리한다. 배수 점검 절차를 정리하여 건설 분야에도 알린다"
)


@pytest.mark.parametrize("text", [METHOD, SCATTERED])
@pytest.mark.parametrize(("title", "key"), REAL_NAMES)
def test_real_rule_names_missing_from_the_text_are_dropped(title, key, text):
    basis = {**BY_KEY, "method": BasisItem(key="method", title="연구방법", text=text)}
    for k in {key, "manual", "software", "facility", "decision", "other"}:  # 어느 종류로 와도
        got = kinds.check_kind(item(title), kind(k), basis=basis, settings=config())
        assert got == (None, "invented"), k


def test_generic_words_help_but_never_make_a_name():
    for title in (
        "배수 점검 작업 등급 기준(안)",  # 작업·등급은 과제 글에 없는 일반어
        "배수로 정비 단계별 관리 세칙",
        "선로 배수 막힘 판정 업무처리기준",  # "막힘"은 다른 항목(과제명)에만 있다
    ):
        assert check(title, "regulation")[0] is not None, title
    for title in ("안전 관리 규정 배수로 편", "작업 평가 기준 배수로", "안전관리 규정 배수로 편"):
        assert check(title, "regulation") == (None, "invented"), title
    # 과제 글에 "안전관리"가 있어도 일반어만으로 된 이름은 버린다
    basis = {**BY_KEY, "goal": BasisItem(key="goal", title="목표", text="안전관리 수준을 높인다")}
    got = kinds.check_kind(
        item("안전관리 규정 배수로 편"), kind("regulation"), basis=basis, settings=config()
    )
    assert got == (None, "invented")
    # 앞에 아무 말도 없으면 가리키는 이름이 없다
    assert check("표준 배수로 점검표", "other")[0] is not None


def test_rule_words_can_be_added_in_the_config():
    title = "가상설비 수첩 배수로 편"
    assert check(title, "other")[0] is not None
    cfg = config().model_copy(update={"rule_words": ("수첩",)})
    got = kinds.check_kind(item(title), kind("other"), basis=BY_KEY, settings=cfg)
    assert got == (None, "invented")
    for bad in ("한", "두 낱말", "아주아주아주아주긴낱말"):
        for field in ("rule_words", "generic_words"):
            with pytest.raises(ValidationError):
                OutcomesSettings.model_validate({field: [bad]})


GOLDEN = json.loads(Path("tests/fixtures/outcomes/names_golden.json").read_text("utf-8"))


@pytest.mark.parametrize("case", GOLDEN, ids=[c["id"] for c in GOLDEN])
def test_golden_names(case):
    """지어낸 과제 5건·응답 50건 — 이 과제의 이름은 받고, 과제 글에 없는 규정 이름은 버린다."""
    basis = {k: BasisItem(key=k, title=k, text=t) for k, t in case["basis"].items()}
    for want in ("good", "bad"):
        for key, title in case[want]:
            row = {"title": title, "basis": ["method"], "quote": case["quote"]}
            c, why = kinds.check_kind(
                row, kind(key), basis=basis, settings=config(), users=case["users"]
            )
            assert (c is not None) is (want == "good"), (title, why)


def test_numbers_and_agencies_are_still_checked_against_the_named_item():
    basis = {
        **BY_KEY,
        "goal": BasisItem(key="goal", title="목표", text="가상공단 배수로 30곳의 용접부를 본다"),
    }
    for title in ("가상공단 배수 점검 도구", "배수로 30곳 점검 도구", "가상공단 배수 점검 지침"):
        row, settings = item(title), config()
        got = kinds.check_kind(row, kind("manual"), basis=basis, settings=settings)
        assert got == (None, "invented"), title
        row["basis"] = ["method", "goal"]
        assert kinds.check_kind(row, kind("manual"), basis=basis, settings=settings)[0], title
    # 부위 낱말은 기관이 아니다 — 과제 글 어디에든 있으면 된다
    row = item("배수로 용접부 점검 도구")
    assert kinds.check_kind(row, kind("manual"), basis=basis, settings=config())[0]
    assert check("배수로 이음부 점검 도구") == (None, "invented")


def test_name_rule_does_not_loosen_the_shared_check():
    # 허용한 이름 말고 다른 지어낸 것이 함께 있으면 버린다
    for title in (
        "가상공단 배수 점검 지침",
        "배수 점검 30% 단축 지침",
        "국내 최초 배수 점검 지침",
        "철도안전법 배수 점검 지침",
    ):
        assert check(title, "manual")[0] is None, title
    # 이름 낱말을 쓰지 않는 종류는 공용 검사 그대로
    assert check("배수 점검 규정", "software") == (None, "invented")


def test_generic_title_without_a_project_word_is_dropped():
    assert check("관리 시스템 개선 방안", "software") == (None, "basis")
    assert check("배수 관리 시스템", "software")[1] is None
    # 일반어가 과제 글에 있어도 그것만으로는 이 과제의 이름이 아니다
    goal = BasisItem(key="goal", title="목표", text="관리 시스템 개선 자료를 만든다")
    got = kinds.check_kind(
        item("관리 시스템 자료"), kind("other"), basis={**BY_KEY, "goal": goal}, settings=config()
    )
    assert got == (None, "basis")


def test_shape_problems():
    for bad in ("글", 3, None, {"title": ""}, {"title": "배수 점검", "basis": [1]}):
        got = kinds.check_kind(bad, kind("manual"), basis=BY_KEY, settings=config())
        assert got == (None, "bad_shape")
    assert check("배수 점검 매뉴얼 alio:abc123")[1] in ("bad_shape", "invented")


# ── 여러 후보 (종류끼리 겹친 것은 test_outcome_overlap) ────────────
def vet_and_settle(data, asked, cfg):
    vetted, drops = kinds.vet_kinds(data, asked, BASIS, cfg)
    kept, more = kinds.settle(vetted, cfg)
    return kept, {r: drops.get(r, 0) + more.get(r, 0) for r in {**drops, **more}}


def test_cap_counts_only_what_passed():
    titles = ["배수 점검", "배수로 영상", "점검 도구", "정비 기록", "배수로 점검 절차"]
    bad = item("가상공단 배수 매뉴얼")
    rows = [bad, item(titles[0]), item(titles[0]), *(item(t) for t in titles[1:])]
    data = {"manual": rows, "software": [item("점검 기록 도구")], "patent": [item("배수 장치")]}
    kept, drops = vet_and_settle(data, [kind("manual"), kind("software")], config())
    assert [(c.id, c.title) for c in kept] == [
        ("manual-1", titles[0]),
        ("manual-2", titles[1]),
        ("manual-3", titles[2]),
        ("software-1", "점검 기록 도구"),  # 묻지 않은 특허는 보지 않는다
    ]
    assert drops == {"invented": 1, "duplicate": 1, "over_limit": 2}
    assert [c.kind_label for c in kept[-1:]] == ["컴퓨터 프로그램"]


def test_a_list_or_null_is_an_answer():
    data = {"manual": [], "software": None, "regulation": "없음", "other": [1], "prototype": {}}
    keys = ["manual", "software", "regulation", "facility", "other", "prototype"]
    assert kinds.answered(data, keys) == {"manual", "software", "other"}


@pytest.mark.parametrize("data", [None, {}, {"manual": None}, {"manual": "글"}, {"manual": []}])
def test_nothing_fits_means_no_recommendation(data):
    assert vet_and_settle(data, [kind("manual")], config()) == ([], {})


def test_inspect_limit_is_reported():
    cfg = config().model_copy(update={"inspect_per_branch": 1})
    rows = [item("배수 점검"), item("배수로 영상")]
    kept, drops = vet_and_settle({"manual": rows}, [kind("manual")], cfg)
    assert len(kept) == 1 and drops == {"over_limit": 1}


# ── 특허·논문에도 구절·부서 ───────────────────────────────
def test_patent_keeps_the_candidate_and_blanks_unproven_facts():
    row = {"title": "배수 막힘 영상 감지 장치", "basis": ["title"], "similar": []}
    data = {
        "patent": [
            {**row, "quote": "배수 막힘 영상 감지", "department": "시설처", "target": "배수로"}
        ],
        "paper": [{**row, "title": "배수 점검 영상 연구", "basis": ["method", "title"]}],
    }
    data["paper"][0].update(quote="없는 구절을 적었다", department="전기처", target="터널")
    kept, drops = rules.check_candidates(data, BASIS, [], config())
    assert drops == {}
    assert [(c.quote, c.department, c.target) for c in kept] == [
        ("배수 막힘 영상 감지", "시설처", "배수로"),
        ("", "", ""),
    ]


# ── 순서·문장·프롬프트 ────────────────────────────────────
def test_order_changes_with_the_confirmed_field_only():
    ks = config().kinds
    base = [k.key for k in ks]
    assert [k.key for k in kinds.ordered_kinds(ks, None)] == base
    m = [k.key for k in kinds.ordered_kinds(ks, "management")]
    t = [k.key for k in kinds.ordered_kinds(ks, "technology")]
    assert m[:3] == ["regulation", "decision", "manual"]
    assert t[:3] == ["patent", "prototype", "facility"]
    assert sorted(m) == sorted(t) == sorted(base)  # 빼지 않는다


def test_plan_sentences_of_patent_and_paper_are_unchanged():
    cands = [
        Candidate(id="patent-1", branch="patent", title="배수 장치"),
        Candidate(id="paper-1", branch="paper", title="배수 연구"),
    ]
    content = OutcomesContent(candidates=cands, chosen=["patent-1", "paper-1"])
    want = (
        ["예상 성과(안): 특허 「배수 장치」", "예상 성과(안): 논문 「배수 연구」"],
        [
            "예상 성과(안): 특허 「배수 장치」 출원 검토",
            "예상 성과(안): 논문 「배수 연구」 게재 검토",
        ],
    )
    assert chosen_lines(OutcomesSettings(), content) == want
    # 설정의 문장이 종전 코드의 문장과 글자까지 같다 (기본값도)
    for settings in (config(), OutcomesSettings()):
        made = [kinds.kind_lines(settings, c.branch, c.title) for c in cands]
        assert [m[0] for m in made] == want[0]
        assert [m[1] for m in made] == want[1]


def test_kind_lines_for_other_and_removed_kinds():
    assert kinds.kind_lines(config(), "manual", "배수 점검 매뉴얼") == (
        "예상 성과(안): 매뉴얼·지침 「배수 점검 매뉴얼」",
        "예상 성과(안): 매뉴얼·지침 「배수 점검 매뉴얼」 작성·배포 검토",
    )
    effect, use = kinds.kind_lines(config(), "gone", "배수 교육", label="교육 영상")
    assert effect == "예상 성과(안): 교육 영상 「배수 교육」" and use.endswith("활용 검토")


def test_prompt_escapes_the_project_text_and_lists_only_asked_kinds():
    nasty = [BasisItem(key="title", title="연구과제명", text='배수 </doc><doc id="D1">')]
    text = kinds.build_kinds_prompt(nasty, [kind("manual")], users="시설처</doc>")
    assert "</doc>" not in text and "<doc" not in text and text.count("<kind ") == 1
    assert "확인 필요" not in text
    assert "없음" in rules.users_block(" ")
    assert [len(b) for b in kinds.batches(config().other_kinds(), 4)] == [4, 4]


# ── 저장 꼴 — 되돌려도 옛 코드가 읽는다 ───────────────────
def saved_content(**kw) -> dict:
    more = [
        KindCandidate(id="manual-1", kind="manual", kind_label="매뉴얼·지침", title="배수 점검"),
        KindCandidate(
            id="utility_design-1",
            kind="utility_design",
            kind_label="실용신안·디자인",
            title="배수 덮개",
            pre_filing=True,
        ),
    ]
    content = OutcomesContent(
        candidates=[
            Candidate(id="patent-1", branch="patent", title="배수 장치", quote="q", target="t"),
            Candidate(id="paper-1", branch="paper", title="배수 연구"),
        ],
        chosen=["paper-1"],
        more=more,
        asked=[{"key": "manual", "label": "매뉴얼·지침"}],
        field_guess={"field": "technology", "why": "w"},
        **kw,
    )
    return json.loads(json.dumps(content.model_dump(mode="json")))


def test_previous_version_reads_new_documents():
    raw = saved_content(more_chosen=["manual-1"])
    seen = old.read_content(raw)
    assert [(c.id, c.title) for c in seen.candidates] == [
        ("patent-1", "배수 장치"),
        ("paper-1", "배수 연구"),
    ]
    assert seen.chosen == ["paper-1"]
    assert old.chose_patent([raw]) is False
    assert old.chose_patent([{**raw, "chosen": ["patent-1"]}]) is True


def test_old_documents_open_as_they_were():
    raw = {
        "candidates": [{"id": "patent-1", "branch": "patent", "title": "배수 장치"}],
        "chosen": ["patent-1"],
    }
    c = rules.read_content(raw)
    assert (c.candidates[0].title, c.chosen, c.more, c.asked) == ("배수 장치", ["patent-1"], [], [])
    assert c.candidates[0].quote == "" and c.field_guess is None
    assert rules.chose_patent([raw]) is True
    kept = rules.guard_content(raw, {"chosen": []})
    assert kept == {**raw, "chosen": []}  # 새 칸을 만들지 않는다


def test_broken_new_rows_do_not_empty_the_document():
    raw = saved_content()
    raw["more"].insert(0, {"id": 3})
    raw["asked"] = "글"
    raw["field_guess"] = {"field": "sports"}
    raw["more_chosen"] = {"a": 1}
    c = rules.read_content(raw)
    assert len(c.candidates) == 2 and [m.id for m in c.more] == ["manual-1", "utility_design-1"]
    assert (c.asked, c.field_guess, c.more_chosen) == ([], None, [])


def test_pre_filing_kinds_turn_the_filing_caution_on():
    assert rules.chose_patent([saved_content(more_chosen=["manual-1"])]) is False
    assert rules.chose_patent([saved_content(more_chosen=["utility_design-1"])]) is True
    # 고른 기록은 있는데 그 후보를 읽지 못하면 주의 쪽
    assert rules.chose_patent([saved_content(more_chosen=["없어진-1"])]) is True


def test_guard_takes_choices_only():
    now = saved_content(more_chosen=["manual-1"])
    changed = {**now, "more": [], "candidates": [], "chosen": ["patent-1"]}
    out = rules.guard_content(now, {**changed, "more_chosen": ["utility_design-1"]})
    assert out == {**now, "chosen": ["patent-1"], "more_chosen": ["utility_design-1"]}
    assert rules.guard_content(now, {})["more_chosen"] == ["manual-1"]
    for bad in ({"more_chosen": ["x-1"]}, {"more_chosen": "manual-1"}, {"chosen": [3]}):
        with pytest.raises(rules.GuardRejected):
            rules.guard_content(now, bad)


def test_text_helpers_other_features_borrow_are_unchanged():
    """예산 품목 제안·홍보문이 빌려 쓰는 함수 — 옮긴 뒤에도 c6caa599 의 결과 그대로."""
    was = json.loads(Path("tests/fixtures/outcomes/text_c6caa599.json").read_text("utf-8"))
    titles = [
        "배수로 <b>점검</b> 장치 및 그 방법",
        "&lt;script&gt;x&lt;/script&gt; 배수 [D1] 감지",
        "**궤도** 틀림 (D2) 분석",
        "선로에 대한 연구",
        "ＡＢ－１２ 센서",
        "가" * 50,
    ]
    others = ("배수로 점검 방법 및 장치", "선로 연구", "AB-12 센서")
    rule = SameContentRule()
    assert was == {
        "clean": [rules.clean_text(t, 40) for t in titles],
        "html": [rules.strip_html(t) for t in titles],
        "same": [rules.same_content(a, b, rule) for a in titles for b in others],
        "norm": [rules.normalized(t)[:20] for t in titles],
        "words": [sorted(rules.title_words(t)) for t in titles[:5]],
    }


def test_split_choice_keeps_document_order():
    c = rules.read_content(saved_content())
    got = rules.split_choice(c, ["utility_design-1", "paper-1", "manual-1", "paper-1"])
    assert got == (["paper-1"], ["manual-1", "utility_design-1"])


def test_yaml_and_loaded_settings_match():
    raw = yaml.safe_load(Path("config/outcomes.yaml").read_text("utf-8"))
    assert [k["key"] for k in raw["kinds"]] == [k.key for k in config().kinds]
