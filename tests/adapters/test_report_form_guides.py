"""값을 적은 자리에 남는 인쇄 예시·안내 글과 채움용 빈 단락 (ADR 0120) — 별지 제6호의 등록 정보
`sample_rows`·`clear_tail`·`take`. 가짜 양식과, 있으면 실물 원본으로 본다. 자료는 지어낸 것이다."""

from __future__ import annotations

from collections import Counter

import pytest
from pydantic import ValidationError

from rra.adapters.parsing.report_hwpx import SandboxReportReader
from rra.adapters.rendering.form_fill import FormFillRenderer
from rra.config_loader import forms_config
from rra.domain.models.form import FormAnchor
from rra.domain.rules import forms as form_rules
from rra.settings import Settings
from tests.adapters.test_report_hwpx_reader import _real_originals
from tests.fakes_reports import GUIDE_PLAN, ROOT_CONFIG, SAMPLE_ROW, report_form, report_spec
from tests.form_helpers import body_paragraphs, section_xml, tables

SAMPLED = ("intellectual_property", "papers")


@pytest.fixture(params=["fake", "real"])
def root(request, tmp_path):
    if request.param == "fake":
        (tmp_path / report_spec().original).write_bytes(report_form())
        return tmp_path
    found = _real_originals()
    if found is None:
        pytest.skip("양식 원본(data/templates/bylaw_annex06_original.hwpx)이 없다")
    return found


def grid(data: bytes, key: str) -> list[list[str]]:
    """그 항목의 표 — 열 이름 줄로 고른다(그 아래 자료 행의 칸 글)."""
    want = ["".join(c.title.split()) for c in report_spec().section(key).columns]
    for table in tables(data):
        for row in table:
            if ["".join(cell.split()) for cell in row] == want:
                return table[table.index(row) + 1 :]
    raise AssertionError(key)


def words(row) -> list[str]:
    return [cell.strip() for cell in row]


def lines(data: bytes) -> Counter:
    """파일의 모든 단락 글(표 안 포함) — 빈 단락은 세지 않는다."""
    import defusedxml.ElementTree as DET

    out: Counter = Counter()
    for p in DET.fromstring(section_xml(data)).iter():
        if p.tag.endswith("}p"):
            text = "".join(
                "".join(t.itertext())
                for run in p
                if run.tag.endswith("}run")
                for t in run
                if t.tag.endswith("}t")
            )
            if text.strip():
                out[text.strip()] += 1
    return out


@pytest.mark.parametrize("key", SAMPLED)
def test_a_row_with_a_value_does_not_keep_the_printed_example(root, key):
    spec, renderer = report_spec(), FormFillRenderer(root)
    n = len(spec.section(key).columns)
    out = renderer.render(spec, {key: [{"title": "지어낸 건"}, {"date": "지어낸 날"}]})
    got = [words(r) for r in grid(out, key)]
    at = [c.key for c in spec.section(key).columns]
    first, second = [""] * n, [""] * n
    first[at.index("title")], second[at.index("date")] = "지어낸 건", "지어낸 날"
    assert got == [first, second]


def test_an_empty_first_row_above_a_value_is_cleared_too(root):
    out = FormFillRenderer(root).render(report_spec(), {"papers": [{}, {"title": "지어낸 건"}]})
    assert [words(r) for r in grid(out, "papers")] == [[""] * 5, ["", "지어낸 건", "", "", ""]]


def test_a_table_without_rows_keeps_its_printed_example(root):
    spec = report_spec()
    blank = (root / spec.original).read_bytes()
    out = FormFillRenderer(root).render(spec, {"goal": ["지어낸 목표"]})
    for key in SAMPLED:
        assert grid(out, key) == grid(blank, key)
    # 지식재산권 첫 칸에 예시가 실제로 인쇄돼 있다 — 이 시험이 빈 표끼리 견주는 것이 아니다
    assert words(grid(blank, "intellectual_property")[0])[0] != ""


def test_the_guide_after_the_plan_label_goes_only_when_there_is_a_plan(root):
    spec, renderer = report_spec(), FormFillRenderer(root)
    label = spec.section("utilization_plan").anchor.label
    blank = lines((root / spec.original).read_bytes())
    guided = [t for t in blank if t.startswith(label)]
    assert len(guided) == 1 and guided[0] != label
    out = lines(renderer.render(spec, {"utilization_plan": ["지어낸 계획"]}))
    assert out == blank - Counter(guided) + Counter([label, "지어낸 계획"])
    assert lines(renderer.render(spec, {"obstacles": ["없음"]}))[guided[0]] == 1


@pytest.mark.parametrize(("key", "spare"), [("utilization_record", 2), ("obstacles", 7)])
def test_spare_blank_paragraphs_become_the_value_and_no_printed_text_is_lost(root, key, spare):
    spec, renderer = report_spec(), FormFillRenderer(root)
    blank = (root / spec.original).read_bytes()
    count = section_xml(blank).count("<hp:p ")
    for n in (1, spare, spare + 2):
        values = [f"지어낸 {i}" for i in range(n)]
        out = renderer.render(spec, {key: values})
        assert lines(out) == lines(blank) + Counter(values)
        assert section_xml(out).count("<hp:p ") == count - spare + n


async def test_everything_still_reads_back_and_nothing_is_the_original(root):
    spec, renderer = report_spec(), FormFillRenderer(root)
    port = SandboxReportReader(spec, baseline=root / spec.original)
    values = {
        "utilization_plan": ["지어낸 계획"],
        "utilization_record": ["지어낸 실적 하나", "지어낸 실적 둘"],
        "obstacles": ["지어낸 장애"],
        "papers": [{"title": "지어낸 논문"}],
        "intellectual_property": [{"owner": "지어낸 소유인"}],
    }
    got = await port.read(renderer.render(spec, values))
    assert got.values == form_rules.normalize(spec, values) and got.unclear == got.caution == {}
    blank = (root / spec.original).read_bytes()
    assert section_xml(renderer.render(spec, {})) == section_xml(blank)
    assert body_paragraphs(renderer.render(spec, {})) == body_paragraphs(blank)


def test_only_the_report_form_uses_these_rules():
    specs = forms_config(Settings(_env_file=None, config_dir=ROOT_CONFIG))
    used = {
        (k, s.key)
        for k, spec in specs.items()
        for s in spec.sections
        if s.anchor and (s.anchor.sample_rows or s.anchor.clear_tail)
    }
    assert used == {("bylaw_annex06", k) for k in (*SAMPLED, "utilization_plan")}
    assert SAMPLE_ROW and GUIDE_PLAN  # 가짜 양식에도 예시·안내 글이 있다


def test_the_registry_refuses_the_rules_where_they_mean_nothing():
    with pytest.raises(ValidationError):
        FormAnchor(label="지어낸 머리", fill="right", clear_tail=True)
    spec = report_spec()
    goal = spec.section("goal")
    bad = goal.model_copy(update={"anchor": goal.anchor.model_copy(update={"sample_rows": True})})
    sections = tuple(bad if s.key == "goal" else s for s in spec.sections)
    problems = form_rules.spec_problems(spec.model_copy(update={"sections": sections}))
    assert any("sample_rows" in p for p in problems)
