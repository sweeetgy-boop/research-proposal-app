"""공유받은 사람에게 나가는 것의 허용 목록 (ADR 0125) — 순수 규칙. 문서 종류를 새로 만들면
`RULES`(또는 `NOT_SHARED`)와 `tests/shared_samples.SAMPLES` 에 적기 전에는 이 시험이 실패한다."""

from __future__ import annotations

import json

import pytest

from rra.composition import build_forms
from rra.domain.models.project import DOC_KIND_LABEL, DocKind, WorkDoc
from rra.domain.rules import shared_view as sv
from tests.shared_samples import SAMPLES, form_template, mark, marked
from tests.shared_stored import STORED, gaps

FORMS = build_forms()
KINDS = sorted(sv.RULES)


def doc_of(kind: str, *, extra: bool = False):
    m = marked(kind, FORMS, extra=extra)
    doc = WorkDoc(
        id="d-0123456789ab",
        user="staff:aaaaaaaaaaaa",
        project_id="p-0123456789ab",
        kind=kind,
        form_id=SAMPLES[kind].form_id,
        title="지어낸 문서",
        content=m.content,
        meta=m.meta,
        created_at="2026-12-20T00:00:00Z",
        updated_at="2026-12-20T00:00:00Z",
    )
    return m, doc


def dumped(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def test_every_kind_is_listed_once_and_has_a_sample():
    kinds = {str(k) for k in DocKind}
    assert kinds == set(DOC_KIND_LABEL)
    ruled, closed = set(map(str, sv.RULES)), set(map(str, sv.NOT_SHARED))
    assert ruled | closed == kinds, "새 문서 종류는 shared_view.RULES 나 NOT_SHARED 에 적습니다."
    assert not ruled & closed
    assert set(SAMPLES) == kinds, "새 문서 종류는 tests/shared_samples.SAMPLES 에 적습니다."
    assert closed == {"proposal"}


def test_every_stored_model_field_is_in_the_samples():
    """저장 모델에 칸을 더하면 시험 자료에도 더해야 한다 — 그래야 그 칸이 새는지 본다."""
    assert set(STORED) == set(SAMPLES), "새 문서 종류의 저장 모델을 tests/shared_stored.STORED 에."
    missing = {}
    for kind in STORED:
        m = marked(kind, FORMS)
        if found := gaps(kind, m.content, m.meta):
            missing[kind] = found
    assert missing == {}, "tests/shared_samples.SAMPLES 에 이 칸을 표식(S·N·F·U)으로 더합니다."


@pytest.mark.parametrize("extra", [False, True])
@pytest.mark.parametrize("kind", KINDS)
def test_only_listed_fields_survive(kind, extra):
    m, doc = doc_of(kind, extra=extra)
    before = doc.model_dump()
    out = sv.shared_doc(doc, FORMS)
    assert doc.model_dump() == before  # 저장된 문서는 건드리지 않는다
    text = dumped(out.content)
    assert [p for t, p in m.hidden.items() if t in text] == []
    assert "zz_extra" not in text + dumped(out.meta)
    everything = text + dumped(out.meta)
    if not (
        extra and kind in (DocKind.EXPECTED_OUTCOMES, DocKind.FINAL_REPORT)
    ):  # 그 문서는 모르는 칸이 있으면 통째로 닫힌다
        assert [p for t, p in m.visible.items() if t not in everything] == []
    # meta 는 응답에 싣지 않는다 — 그래도 서버가 셈에 쓰는 칸 하나 말고는 남기지 않는다
    left = {p for t, p in m.hidden.items() if t in dumped(out.meta)}
    assert left <= {"meta.promo_stage.project_id"}
    assert out.project_id is None
    assert sv.shared_doc(out, FORMS).content == out.content  # 다시 걸러도 같다


@pytest.mark.parametrize("kind", ["proposal", "아직_없는_종류"])
def test_a_kind_without_a_rule_is_closed(kind):
    _, doc = doc_of("report")
    out = sv.shared_doc(doc.model_copy(update={"kind": kind}), FORMS)
    assert (out.content, out.meta, out.project_id) == ({}, {}, None)
    assert not sv.shareable(kind)


def test_salary_base_and_rate_stay_visible():
    """대표호봉·참여율은 공유받은 사람에게 보인다(소유자 결정)."""
    _, budget = doc_of("budget_estimate")
    out = sv.shared_doc(budget, FORMS).content["budget"]
    assert (out["internal"][0]["base"], out["internal"][0]["rate"]) == ("5123", "37")
    assert (out["external"][0]["base"], out["external"][0]["rate"]) == ("4321", "41")
    assert "name" not in out["internal"][0]
    _, plan = doc_of("research_plan")
    row = sv.shared_doc(plan, FORMS).content["values"]["cost_labor_internal"][0]
    assert row["base"] == plan.content["values"]["cost_labor_internal"][0]["base"] != ""
    assert row["rate"] == plan.content["values"]["cost_labor_internal"][0]["rate"] != ""


def test_values_of_the_wrong_shape_are_dropped():
    shape = {"a": sv.TEXT, "b": sv.TEXTS, "c": [{"d": sv.TEXT}], "e": {"f": sv.TEXT}}
    secret = {"text": "비밀"}
    got = sv.pick({"a": secret, "b": [secret, "글"], "c": secret, "e": [secret], "z": 1}, shape)
    assert got == {"b": ["글"]}
    assert sv.pick({"a": "글", "c": [{"d": 1, "x": 2}, "글"], "e": None}, shape) == {
        "a": "글",
        "c": [{"d": 1}],
        "e": None,
    }


def test_hidden_rows_of_the_screen_do_not_leave():
    """'해당 없음' 비목에 남은 줄·만들지 않은 갈래의 글·표에 없는 특허의 대비 분석."""
    _, budget = doc_of("budget_estimate")
    budget.content["budget"]["none"] = ["equipment"]
    out = sv.shared_doc(budget, FORMS).content["budget"]
    assert "equipment" not in out and out["none"] == ["equipment"]
    _, promo = doc_of("promo")
    promo.content["kinds"] = ["press"]
    assert set(sv.shared_doc(promo, FORMS).content) == {"stage", "kinds", "press"}
    _, art = doc_of("prior_art")
    art.content["comparisons"][0]["ref"] = "ffffffffffff"
    assert sv.shared_doc(art, FORMS).content["comparisons"] == []


def test_unknown_choices_and_a_report_without_a_form_are_filtered():
    m, doc = doc_of("report")
    form = FORMS["bylaw_annex06"]
    choice = next(s for s in form.sections if s.kind == "choice")
    doc.content["values"][choice.key] = [choice.options[0].key, "비밀 선택지"]
    out = sv.shared_doc(doc.model_copy(update={"form_id": None}), FORMS)
    assert out.content["values"][choice.key] == [choice.options[0].key]
    assert "비밀 선택지" not in dumped(out.content) and next(iter(m.visible)) in dumped(out.content)


@pytest.mark.parametrize("name", sorted(sv.RESPONSES))
def test_a_new_response_field_does_not_leave(name):
    assert sv.shared_response(name, {"몰래 더한 칸": 1, "title": "제목"}) == {"title": "제목"}


def test_fixed_rows_are_masked_the_same_way_in_both_stored_shapes():
    """자가 점검의 평가 표 — 행 이름마다 적힌 꼴과 줄 목록(운영의 꼴)이 같은 칸만 나간다."""
    form = FORMS["standard_annex04"]
    listed = form_template(form, listed=True)
    named = form_template(form)
    table = next(s for s in form.sections if s.key == "evaluation")
    assert isinstance(listed["evaluation"], list) and isinstance(named["evaluation"], dict)
    _, doc = doc_of("plan_self_eval")
    seen = []
    for template in (listed, named):
        content = {**doc.content, "values": mark(template, "v", {}, extra=True)}
        out = sv.shared_doc(doc.model_copy(update={"content": content}), FORMS).content["values"]
        rows = out["evaluation"]
        rows = rows if isinstance(rows, list) else [rows[r.key] for r in table.rows]
        seen.append([sorted(row) for row in rows])
        assert "zz_extra" not in dumped(out)
    assert seen[0] == seen[1] == [sorted(c.key for c in table.columns)] * len(table.rows)
