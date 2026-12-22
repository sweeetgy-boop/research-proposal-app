"""올린 보고서 HWPX 읽기 (ADR 0110) — 격리 자식 파서(실제 subprocess)로 시험 안에서 만든 파일을
읽는다. 핵심 보증은 **왕복**이다: 앱의 서식 렌더러가 채워 내려 준 별지 제6호 파일을 다시 읽으면 값이
그대로 돌아온다(가짜 양식은 늘, 실물 양식은 그 파일이 있을 때만). 자료는 모두 지어낸 것이다."""

from __future__ import annotations

from pathlib import Path

import pytest

from rra.adapters.parsing.report_hwpx import SandboxReportReader
from rra.adapters.rendering.form_fill import FormFillRenderer
from rra.application.ports.report_reader import ReportReaderPort, ReportUnreadable
from rra.application.usecases.read_report_hwpx import ReadReportHwpx
from rra.domain.rules import forms as form_rules
from rra.domain.rules import report_phase as phase_rules
from tests.fakes_feasibility import XXE_SECTION, proposal_hwpx, raw_hwpx, zip_bomb, zip_slip
from tests.fakes_reports import (
    GUIDE_DETAIL,
    GUIDE_PERIOD,
    REPORT_VALUES,
    edit_text,
    report_form,
    report_spec,
)


@pytest.fixture(scope="module")
def spec():
    return report_spec()


@pytest.fixture
def originals(tmp_path, spec) -> Path:
    """가짜 양식을 양식 원본 자리에 둔 폴더."""
    (tmp_path / spec.original).write_bytes(report_form(spec))
    return tmp_path


@pytest.fixture
def renderer(originals) -> FormFillRenderer:
    return FormFillRenderer(originals)


@pytest.fixture
def reader(originals, spec):
    port = SandboxReportReader(spec, baseline=originals / spec.original)
    return ReadReportHwpx(port, max_bytes=20 * 1024 * 1024)


def n_cells(spec) -> int:
    return sum(s.kind != "blank" for s in spec.sections)


def test_reader_satisfies_the_port(spec):
    assert isinstance(SandboxReportReader(spec), ReportReaderPort)


# ── 왕복 ───────────────────────────────────────────────────
def test_the_fake_form_has_every_registered_cell(renderer, spec):
    assert renderer.mode(spec) == "original" and renderer.unfilled(spec) == []


async def test_filled_form_reads_back_exactly(renderer, reader, spec):
    got = await reader(renderer.render(spec, REPORT_VALUES))
    want = form_rules.normalize(spec, REPORT_VALUES)
    assert got.values == want
    assert got.layout == "form" and got.recognized
    assert got.read == [s.key for s in spec.sections if not form_rules.is_empty(s, want[s.key])]
    assert got.not_found == [] and got.unclear == {} and got.too_long == []
    assert got.title == REPORT_VALUES["project_title"]
    assert got.values["obstacles"] == ["없음"]  # '없음' 은 값이다


async def test_every_cell_round_trips_with_marker_values(renderer, reader, spec):
    """모든 칸에 서로 다른 표식 값을 넣어 채운 파일 — 읽힌 칸 수 = 전체 칸 수."""

    def marker(s):
        if s.kind == "text":
            return f"[{s.key}] 12"
        if s.kind == "paragraphs":
            return [f"[{s.key}:1]", f"[{s.key}:2]"]
        if s.kind == "table":
            return [{c.key: f"[{s.key}:{n}:{c.key}]" for c in s.columns} for n in range(3)]
        keys = [o.key for o in s.options]
        return keys[::2] if s.multiple else keys[-1:]

    values = {s.key: marker(s) for s in spec.sections}
    got = await reader(renderer.render(spec, values))
    assert got.values == form_rules.normalize(spec, values)
    assert len(got.read) == n_cells(spec) == 32


async def test_outline_made_without_an_original_reads_back_exactly(reader, spec):
    """양식 원본이 없는 서버가 내려 주는 항목 정리본도 같은 값으로 돌아온다."""
    data = FormFillRenderer(None).render(spec, REPORT_VALUES)
    got = await reader(data)
    assert got.layout == "outline" and got.values == form_rules.normalize(spec, REPORT_VALUES)
    assert got.not_found == [] and got.unclear == {}


# ── 한/글에서 고친 파일 ────────────────────────────────────
async def test_edits_made_after_download_are_read(renderer, reader, spec):
    data = renderer.render(spec, REPORT_VALUES)
    data = edit_text(data, "막힘을 영상으로 판독한다.", "막힘을 영상과 소리로 판독한다.")
    data = edit_text(data, "■기술", "□기술")  # 분야 표시를 지움
    data = edit_text(data, "□경영", "■경영")
    got = await reader(data)
    assert got.values["goal"] == ["막힘을 영상과 소리로 판독한다."]
    assert got.values["field"] == ["management"]


async def test_typing_into_the_blank_form_by_hand(reader, spec):
    """앱을 거치지 않고 빈 양식에 손으로 적은 파일 — 안내 글이 남아 있어도 값만 읽는다."""
    data = report_form(spec)
    data = edit_text(
        data,
        f".  .  . ~ .  .  . (  개월) {GUIDE_PERIOD}",
        f"2027. 3. ~ 2027. 9. ( 6 개월) {GUIDE_PERIOD}",
    )
    data = edit_text(data, GUIDE_DETAIL[0], "용역 한 건을 맡겼다.")
    data = edit_text(data, "응용연구(    )", "응용연구( ○ )")
    data = edit_text(data, "□수탁", "■수탁")
    got = await reader(data)
    assert got.values["period"] == "2027. 3. ~ 2027. 9. ( 6 개월)"
    assert got.values["conduct_detail"] == ["용역 한 건을 맡겼다."]  # 남은 안내 줄은 버린다
    assert got.values["task_type"] == ["applied"] and got.values["category"] == ["commissioned"]
    assert sorted(got.read) == sorted(["period", "conduct_detail", "task_type", "category"])


async def test_double_mark_empties_only_that_cell(renderer, reader, spec):
    data = edit_text(renderer.render(spec, REPORT_VALUES), "□경영", "■경영")
    got = await reader(data)
    assert got.values["field"] == [] and got.unclear == {"field": "multiple_marks"}
    assert got.values["project_title"] == REPORT_VALUES["project_title"]


async def test_a_cell_over_5000_chars_is_emptied_not_cut(renderer, reader, spec):
    long = {**REPORT_VALUES, "results": ["가" * 3000, "나" * (phase_rules.MAX_FIELD_CHARS - 2999)]}
    got = await reader(renderer.render(spec, long))
    assert got.values["results"] == [] and got.too_long == ["results"]
    assert got.values["goal"] == REPORT_VALUES["goal"]


# ── 빈 양식·다른 서식 ──────────────────────────────────────
async def test_blank_form_is_refused_as_blank(reader, spec):
    with pytest.raises(ReportUnreadable) as err:
        await reader(report_form(spec))
    assert err.value.code == "blank_form"
    empty_outline = FormFillRenderer(None).render(spec, {})
    with pytest.raises(ReportUnreadable) as err:
        await reader(empty_outline)
    assert err.value.code == "blank_form"


async def test_other_forms_are_refused(reader):
    with pytest.raises(ReportUnreadable) as err:
        await reader(proposal_hwpx())  # 별지 제2호 꼴의 지어낸 제안서
    assert err.value.code == "wrong_form"
    from tests.form_helpers import fake_form

    with pytest.raises(ReportUnreadable) as err:
        await reader(fake_form())  # 다른 서식의 가짜 양식
    assert err.value.code == "wrong_form"


async def test_without_the_original_printed_guides_cannot_be_told_apart(spec):
    """서버에 양식 원본이 없을 때의 한계 — 안내 글이 든 파일을 올리면 그 글이 값으로 읽힌다
    (그때 앱이 내려 주는 파일은 정리본이라 안내 글이 없다)."""
    got = await SandboxReportReader(spec).read(report_form(spec))
    assert got.values["conduct_detail"] == list(GUIDE_DETAIL)
    assert got.values["project_title"] == "" and got.values["background"] == []


async def test_unreadable_baseline_does_not_stop_reading(tmp_path, renderer, spec):
    broken = tmp_path / "broken.hwpx"
    broken.write_bytes(b"PK\x03\x04 not a zip".ljust(100, b"x"))
    port = SandboxReportReader(spec, baseline=broken)
    got = await port.read(renderer.render(spec, REPORT_VALUES))
    assert got.values["goal"] == REPORT_VALUES["goal"]
    missing = SandboxReportReader(spec, baseline=tmp_path / "none.hwpx")
    assert (await missing.read(renderer.render(spec, REPORT_VALUES))).recognized


async def test_baseline_is_read_once_and_again_when_the_file_changes(originals, renderer, spec):
    port = SandboxReportReader(spec, baseline=originals / spec.original)
    data = renderer.render(spec, REPORT_VALUES)
    await port.read(data)
    first = port._base
    await port.read(data)
    assert port._base is first  # 같은 파일이면 다시 읽지 않는다
    changed = edit_text(report_form(spec), GUIDE_PERIOD, "지어낸 다른 기간 안내")
    (originals / spec.original).write_bytes(changed)
    await port.read(data)
    assert port._base is not first


# ── 보안 B ─────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "empty"),
        (b"plain text, not a zip", "not_hwpx"),
        (b"PK\x03\x04 broken zip".ljust(200, b"x"), "not_hwpx"),
        (raw_hwpx(b"<sec/>", mimetype=b"application/zip"), "not_hwpx"),
        (raw_hwpx(XXE_SECTION), "unreadable"),
        (zip_slip(), "unsafe"),
    ],
)
async def test_bad_files_are_refused_without_details(reader, data, code):
    with pytest.raises(ReportUnreadable) as err:
        await reader(data)
    assert err.value.code == code
    assert str(err.value) == code  # 메시지에 파일 내용·경로가 없다


async def test_zip_bomb_hits_the_limit_before_expanding(reader):
    with pytest.raises(ReportUnreadable) as err:
        await reader(zip_bomb())
    assert err.value.code == "too_large"


async def test_oversized_upload_never_reaches_the_child(spec):
    class Never:
        async def read(self, data):
            raise AssertionError("자식 파서를 부르면 안 된다")

    with pytest.raises(ReportUnreadable) as err:
        await ReadReportHwpx(Never(), max_bytes=10)(b"PK\x03\x04" + b"x" * 20)
    assert err.value.code == "too_large"


async def test_external_entity_is_never_resolved(spec):
    with pytest.raises(ReportUnreadable) as err:
        await SandboxReportReader(spec).read(raw_hwpx(XXE_SECTION))
    assert err.value.code == "unreadable"


async def test_deeply_nested_tables_are_bounded(spec):
    inner = "<hp:p><hp:run><hp:t>끝</hp:t></hp:run></hp:p>"
    for _ in range(40):
        inner = (
            "<hp:p><hp:run><hp:tbl><hp:tr><hp:tc><hp:subList>"
            f"{inner}</hp:subList></hp:tc></hp:tr></hp:tbl></hp:run></hp:p>"
        )
    xml = f'<sec xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">{inner}</sec>'
    got = await SandboxReportReader(spec).read(raw_hwpx(xml.encode()))
    assert not got.recognized and got.read == []


# ── 실물 양식 (파일이 있을 때만 — 양식 원본은 저장소에 없다) ──────────────
def _real_originals() -> Path | None:
    from rra.config_loader import data_location
    from rra.settings import Settings
    from tests.fakes_reports import ROOT_CONFIG

    try:
        root = data_location(Settings(_env_file=None, config_dir=ROOT_CONFIG), "form_originals")
    except (OSError, ValueError):
        return None
    return root if (root / report_spec().original).is_file() else None


async def test_real_original_round_trip(spec):
    """실물 원본이 있으면(로컬): 앱이 원본을 채워 만든 파일을 다시 읽어 모든 칸의 값이 돌아오고,
    빈 원본은 읽은 칸이 0건이다. 원본의 글은 시험에 적지 않는다(값은 표식뿐)."""
    root = _real_originals()
    if root is None:
        pytest.skip("양식 원본(data/templates/bylaw_annex06_original.hwpx)이 없다")
    renderer = FormFillRenderer(root)
    port = SandboxReportReader(spec, baseline=root / spec.original)
    assert renderer.mode(spec) == "original"

    blank = await port.read((root / spec.original).read_bytes())
    assert blank.recognized and blank.read == [] and blank.unclear == {}

    values = {}
    for s in spec.sections:
        if s.kind == "text":
            values[s.key] = f"[{s.key}] 12"
        elif s.kind == "paragraphs":
            values[s.key] = [f"[{s.key}:1]", f"[{s.key}:2]"]
        elif s.kind == "table":
            values[s.key] = [{c.key: f"[{s.key}:{n}:{c.key}]" for c in s.columns} for n in range(3)]
        elif s.kind == "choice":
            keys = [o.key for o in s.options]
            values[s.key] = keys[::2] if s.multiple else keys[-1:]
    got = await port.read(renderer.render(spec, values))
    assert got.values == form_rules.normalize(spec, values)
    assert len(got.read) == n_cells(spec) and got.not_found == [] and got.unclear == {}

    partial = {"project_title": "[제목]", "results": ["[결과]"], "fund_total": "1,000"}
    got = await port.read(renderer.render(spec, partial))
    assert got.read == ["project_title", "fund_total", "results"]  # 안내 글 칸은 읽히지 않는다
