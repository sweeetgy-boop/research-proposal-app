"""현황 사진 2단계 규칙 (ADR 0086) — 본문 표시 알림, 위치 이어받기, 버전 비교, 수치 검사가 표시의
번호를
수치로 보지 않는 것, run 기록 허용목록."""

from __future__ import annotations

import pytest

from rra.adapters.logging.file_run_log import check_manifest
from rra.domain.models import Draft, ProposalRequest, Section, Sentence
from rra.domain.models.photo import Photo, PhotoGroup
from rra.domain.rules import photos as rules
from rra.domain.rules.lint import LintRules, lint, photo_problems
from rra.domain.rules.problem_labels import PROBLEM_LABELS

ORDER = ["tech_importance", "objective", "method"]
P = [f"{i:032x}" for i in range(1, 6)]


def group(gid, caption, *, section="tech_importance", after=None, n=1, kind="side"):
    return PhotoGroup(
        id=gid,
        kind=kind,
        caption=caption,
        section=section,
        after=after,
        photos=[Photo(id=P[i + (2 if gid.endswith("2") else 0)]) for i in range(n)],
    )


def sec(key, *texts, origin="proposer_edit"):
    return Section(key=key, sentences=[Sentence(text=t, origin=origin) for t in texts])


def test_ref_alerts_cover_each_code():
    groups = [group("pgaaaa1", "배수로 막힘 3곳"), group("pgaaaa2", "점검", section="method")]
    sections = [
        sec(
            "tech_importance",
            "배수로가 막힘 (사진 1).",
            "[사진 1] 참조.",  # 정식 꼴이 아님
            "사진 1에서 보듯 심함.",  # 문장 성분
            "서울역 인근에서 생김 (사진 1).",  # 설명·입력에 없는 장소
            "없는 그림을 봄 (사진 9).",
        ),
        sec("method", "현장 점검을 함."),
    ]
    alerts = rules.ref_alerts(sections, groups, ORDER)
    codes = [(a.code, a.sentence, a.number) for a in alerts]
    assert ("photo_ref_form", 1, 1) in codes and ("photo_ref_form", 2, 1) in codes
    assert ("photo_claim", 3, 1) in codes and ("photo_ref_unknown", 4, 9) in codes
    assert ("photo_unreferenced", None, 2) in codes
    assert all(a.code in PROBLEM_LABELS for a in alerts)
    problems = photo_problems(sections, groups, ORDER)
    assert {p.code for p in problems} == {
        "photo_ref_form",
        "photo_claim",
        "photo_ref_unknown",
        "photo_unreferenced",
    }
    assert all(p.severity == "warning" for p in problems)  # 저장·마무리를 막지 않는다
    assert photo_problems(sections, [], ORDER) != []  # 사진이 없는데 표시가 있으면 알림


def test_number_lint_ignores_photo_ref_numbers():
    rules_ = LintRules(sections=["method"], required_sections=[], number_checked=["method"])
    req = ProposalRequest(current_state="a", root_cause="b", limitation="c", goal="d")
    draft = Draft(
        run_id="r", request=req, sections=[sec("method", "현장을 점검함 (사진 3).", origin="llm")]
    )
    assert [p.code for p in lint(draft, rules_)] == []
    draft = Draft(
        run_id="r", request=req, sections=[sec("method", "5회 점검함 (사진 3).", origin="llm")]
    )
    assert [p.code for p in lint(draft, rules_)] == ["unsupported_number"]
    # 사진 설명의 수치는 제안자 입력과 같은 허용 글
    with_photo = req.model_copy(update={"photos": [group("pgaaaa1", "점검 5회")]})
    draft = draft.model_copy(update={"request": with_photo})
    assert [p.code for p in lint(draft, rules_)] == []


def test_carry_positions_follow_the_paragraph():
    before = [sec("method", "가 문장.", "나 문장.", "다 문장.")]
    after = [sec("method", "나 문장.", "다 문장.")]  # 첫 문장을 지움
    g = group("pgaaaa1", "x", section="method", after=2)
    (moved,) = rules.carry_positions(before, after, [g])
    assert moved.after == 1
    end = group("pgaaaa1", "x", section="method", after=None)
    assert rules.carry_positions(before, after, [end]) == [end]


def test_photo_diff_reports_added_removed_changed_moved():
    a, b = group("pgaaaa1", "가"), group("pgaaaa2", "나", section="method")
    old = [a, b]
    new = [b, a.model_copy(update={"caption": "가2"}), group("pgnew01", "다", section="objective")]
    rows = rules.photo_diff(old, new, ORDER)
    assert {"number": 1, "change": "changed", "caption": "가2"} in rows
    assert {"number": 2, "change": "added", "caption": "다"} in rows
    assert {"number": 3, "change": "moved", "caption": "나"} in rows
    rows = rules.photo_diff(old, [a], ORDER)
    assert rows == [{"number": 2, "change": "removed", "caption": "나"}]
    assert rules.count_changed(old, [b, a]) == 1  # 순서만 바뀌어도 1


BASE = {
    "run_id": "20261215090000-0a1b2c3d",
    "photos": {"groups": 2, "photos": 5},
    "photo_refs": {"unknown": 1, "unsupported": 0, "dropped": 0, "attached": 1, "unreferenced": 0},
    "photo_placements": [
        {
            "number": 1,
            "kind": "side",
            "photos": 2,
            "placement": "inline",
            "width_mm": 150.0,
            "height_mm": 59.7,
            "scale": 1.0,
            "moved": False,
        }
    ],
}


def test_manifest_allows_photo_summary_only():
    check_manifest(BASE)
    check_manifest({**BASE, "photos": None, "photo_refs": None, "photo_placements": []})
    with pytest.raises(ValueError):
        check_manifest({**BASE, "photos": {"groups": 1, "captions": ["노반 침하"]}})
    with pytest.raises(ValueError):
        check_manifest({**BASE, "photos": {"groups": "많음"}})
    with pytest.raises(ValueError):
        check_manifest({**BASE, "photo_refs": {"dropped_text": 1}})
    with pytest.raises(ValueError):
        check_manifest({**BASE, "photo_placements": [{"number": 1, "caption": "설명"}]})
    with pytest.raises(ValueError):
        check_manifest({**BASE, "photo_placements": [{"number": 1, "kind": "노반 침하 설명"}]})
