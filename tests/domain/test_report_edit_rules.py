"""보고서 선택 칸·표 값의 규칙 (ADR 0114) — 순수 함수.

- 화면이 만드는 값은 서버 서식 규칙(`forms.normalize_value`)을 지나도 그대로다(시험 표
  `tests/fixtures/reports/edit_cases.json` — 웹 시험 `web/src/features/reports/editor.test.tsx` 가
  같은 표를 읽는다). 화면이 빈칸 + 안내로 보이는 값은 서버도 받지 않는다. 화면의 상한은 서버 값.
- `report_content` 의 보고서 규칙 둘: 표 칸 하나 5,000자, 서식 없이 붙인 보고서의 값도 서식의 모양.
  둘 다 새로 넣거나 바꾼 값만 본다.

자료는 모두 지어낸 것이다."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rra.domain.models.form import FormColumn, FormOption, FormRow, FormSection, FormSpec
from rra.domain.rules import forms as form_rules
from rra.domain.rules import promo_stages
from rra.domain.rules import report_phase as R

TABLE = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "reports" / "edit_cases.json").read_text(
        encoding="utf-8"
    )
)


def section(raw: dict[str, Any]) -> FormSection:
    """`GET /v1/forms` 응답의 항목 꼴 → 등록 정보의 항목."""
    return FormSection(
        key=raw["key"],
        title=raw["title"],
        kind=raw["kind"],
        group=raw["group"],
        multiple=raw["multiple"],
        options=tuple(FormOption(key=o["key"], label=o["title"]) for o in raw["options"]),
        columns=tuple(FormColumn(key=c["key"], title=c["title"]) for c in raw["columns"]),
        rows=tuple(FormRow(key=r["key"], title=r["title"]) for r in raw["rows"]),
    )


SECTIONS = {raw["key"]: section(raw) for raw in TABLE["sections"]}
SPEC = FormSpec(
    id="made_up_report",
    number="지어낸 서식 번호",
    name="지어낸 보고서 서식",
    original="made_up_original.hwpx",
    sections=tuple(SECTIONS.values()),
)
BAD = "지어낸 보고서 서식 — '{}' 항목의 값을 확인해 주십시오."


def test_the_screen_limits_are_the_server_values():
    assert TABLE["limits"] == {
        "max_table_rows": form_rules.MAX_TABLE_ROWS,
        "max_cell_chars": R.MAX_FIELD_CHARS,
    }
    assert form_rules.spec_problems(SPEC) == []  # 시험 표의 서식이 등록 규칙에 맞는다
    kinds = {s.kind for s in SECTIONS.values()}
    assert kinds == {"choice", "table", "text", "paragraphs"}
    assert any(s.multiple for s in SECTIONS.values()) and any(s.rows for s in SECTIONS.values())


@pytest.mark.parametrize("case", TABLE["cases"], ids=lambda c: c["name"])
def test_what_the_screen_sends_is_already_in_the_server_shape(case):
    s = SECTIONS[case["key"]]
    assert form_rules.normalize_value(s, case["want"]) == case["want"]


@pytest.mark.parametrize("case", TABLE["rejected"], ids=lambda c: c["name"])
def test_what_the_screen_shows_as_blank_the_server_refuses(case):
    s = SECTIONS[case["key"]]
    with pytest.raises(form_rules.FormValueError):
        form_rules.normalize_value(s, case["stored"])
    # 서식 없이 붙인 보고서에 새로 넣으면 거절 — 문구에 항목 제목만(항목 key 없음)
    with pytest.raises(R.ReportPhaseError) as caught:
        R.report_content("report", {"values": {s.key: case["stored"]}}, spec=SPEC)
    assert str(caught.value) == BAD.format(s.title)
    assert s.key not in str(caught.value)


def test_too_many_rows_is_refused_at_the_server_limit():
    grid = SECTIONS["grid"]
    full = [{"name": f"지어낸 줄 {n}"} for n in range(form_rules.MAX_TABLE_ROWS)]
    assert form_rules.normalize_value(grid, full) == full
    R.report_content("report", {"values": {"grid": full}}, spec=SPEC)
    over = [*full, {"name": "하나 더"}]
    with pytest.raises(form_rules.FormValueError):
        form_rules.normalize_value(grid, over)
    with pytest.raises(R.ReportPhaseError):
        R.report_content("report", {"values": {"grid": over}}, spec=SPEC)


# ── 서식 없이 붙인 보고서 (spec 을 줄 때) ─────────────────────
def test_shape_check_passes_good_values_and_does_not_rewrite_them():
    values = {
        "pick_one": "beta",  # 서버 규칙이 받는 꼴(하나짜리 글) — 고쳐 쓰지 않고 그대로 둔다
        "pick_many": ["gamma", "alpha"],
        "grid": [{"name": " 지어낸 이름 "}, None],
        "fixed": {"second": {"memo": "지어낸 비고"}},
        "line": 12,
        "paras": "지어낸 한 문단",
        "elsewhere": {"free": ["서식에 없는 칸은 보지 않는다"]},
    }
    out = R.report_content("report", {"values": values, "report_phase": "final"}, spec=SPEC)
    assert out == {"values": values, "report_phase": "final"}


def test_shape_check_only_looks_at_new_or_changed_values():
    stored = {"values": {"pick_one": ["nope"], "grid": "지어낸 옛 글", "line": "그대로"}}
    # 이미 저장된 값을 그대로 보내면(중간·완료만 바꾸기) 막지 않는다
    same = {"values": dict(stored["values"]), "report_phase": "interim"}
    assert R.report_content("report", same, stored, spec=SPEC) == same
    # 다른 칸을 고쳐도 그 칸들은 그대로 지나간다
    other = {"values": {**stored["values"], "line": "고쳤다"}}
    assert R.report_content("report", other, stored, spec=SPEC) == other
    # 맞지 않는 값을 다른 맞지 않는 값으로 바꾸면 거절
    with pytest.raises(R.ReportPhaseError) as caught:
        R.report_content(
            "report", {"values": {**stored["values"], "grid": "새 글"}}, stored, spec=SPEC
        )
    assert str(caught.value) == BAD.format("지어낸 늘어나는 표")
    # 고쳐서 맞는 값으로 바꾸는 것은 된다
    fixed = {"values": {**stored["values"], "pick_one": ["alpha"], "grid": []}}
    assert R.report_content("report", fixed, stored, spec=SPEC) == fixed


def test_values_must_be_a_mapping_when_a_spec_is_given():
    with pytest.raises(R.ReportPhaseError) as caught:
        R.report_content("report", {"values": ["지어낸 글"]}, spec=SPEC)
    assert str(caught.value) == R.BAD_VALUES
    assert R.report_content("report", {"values": None}, spec=SPEC) == {"values": None}
    assert R.report_content("report", {}, spec=SPEC) == {}
    # 이미 그렇게 저장된 문서는 그대로 지나간다
    kept = {"values": ["지어낸 글"]}
    assert R.report_content("report", dict(kept), kept, spec=SPEC) == kept


def test_without_a_spec_and_for_other_kinds_shapes_are_not_checked():
    bad = {"values": {"pick_one": ["nope"]}}
    assert R.report_content("report", dict(bad)) == bad  # 서식이 붙은 보고서 — 공용 경로가 맞춘다
    assert R.report_content("research_plan", dict(bad), spec=SPEC) == bad  # 보고서만


# ── 표 칸 5,000자 ─────────────────────────────────────────
def test_longest_cell():
    assert R.longest_cell([{"a": "가" * 3}, {"b": "나" * 7, "c": 5}, None, "글"]) == 7
    assert R.longest_cell("가" * 9000) == 0  # 글 칸은 `check_field_lengths` 가 본다
    assert R.longest_cell([["가" * 9000]]) == 0
    assert R.longest_cell(None) == 0


def test_a_table_cell_is_capped_like_a_text_cell():
    at = {"values": {"grid": [{"name": "가" * R.MAX_FIELD_CHARS}]}}
    assert R.report_content("report", dict(at)) == at
    over = {"values": {"grid": [{}, {"memo": "가" * (R.MAX_FIELD_CHARS + 1)}]}}
    for spec in (None, SPEC):  # 서식이 붙었든 아니든 보고서면 건다
        with pytest.raises(R.ReportPhaseError) as caught:
            R.report_content("report", dict(over), spec=spec)
        assert str(caught.value) == R.LONG_FIELD
    assert R.report_content("research_plan", dict(over)) == over  # 보고서만


def test_a_long_cell_already_stored_passes_until_that_table_is_changed():
    long = [{"name": "가" * (R.MAX_FIELD_CHARS + 1)}]
    stored = {"values": {"grid": long, "line": "그대로"}}
    same = {"values": {"grid": long, "line": "고쳤다"}, "report_phase": "final"}
    assert R.report_content("report", dict(same), stored) == same  # 그 표는 손대지 않았다
    with pytest.raises(R.ReportPhaseError):
        R.report_content("report", {"values": {"grid": [*long, {"name": "한 줄 더"}]}}, stored)
    with pytest.raises(R.ReportPhaseError):  # 처음 넣는 값은 지금 값이 없어도 본다
        R.report_content("report", {"values": {"grid": long}}, {"report_phase": "final"})


def test_text_cells_keep_their_own_cap_regardless_of_what_is_stored():
    stored = {"values": {"line": "가" * 6000}}
    with pytest.raises(R.ReportPhaseError):  # 글 칸 상한은 종전 그대로(저장돼 있어도 넘으면 거절)
        R.report_content("report", {"values": {"line": "가" * 6000}}, stored)


# ── 이어지는 기능 — 홍보문·발표자료가 쓰는 칸 목록은 그대로 ──
def test_choice_and_table_cells_are_not_promo_content():
    """선택 칸·표를 고쳐도 '내용 있음' 판정은 글 칸만 본다 — 칸 목록은 시험 표로 고정."""
    fields = json.loads(
        (Path(__file__).parents[1] / "fixtures" / "promo" / "report_content_fields.json").read_text(
            encoding="utf-8"
        )
    )["keys"]
    assert [ref.key for ref in promo_stages.REPORT_FIELDS] == fields
    from tests.fakes_reports import report_spec

    spec = report_spec()
    assert spec.id == R.REPORT_FORM
    kinds = {spec.section(key).kind for key in fields}
    assert kinds <= {"text", "paragraphs"}  # 선택 칸·표는 그 목록에 없다
    only_marks = {
        "field": ["technology"],
        "conduct_method": ["self"],
        "papers": [{"title": "지어낸 논문"}],
        "prototype": [{"name": "지어낸 시제품"}],
    }
    assert promo_stages.material_items("report", spec, form_rules.normalize(spec, only_marks)) == []
