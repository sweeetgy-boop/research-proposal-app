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
    edit_rows,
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
    assert got.caution == {} and got.guides_unfiltered is False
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
    assert got.guides_unfiltered is True  # 결과에 남겨 화면이 한 줄로 알린다
    outline = await SandboxReportReader(spec).read(FormFillRenderer(None).render(spec, {}))
    assert outline.guides_unfiltered is False  # 정리본에는 안내 글이 없다


async def test_unreadable_baseline_does_not_stop_reading(tmp_path, renderer, spec):
    broken = tmp_path / "broken.hwpx"
    broken.write_bytes(b"PK\x03\x04 not a zip".ljust(100, b"x"))
    port = SandboxReportReader(spec, baseline=broken)
    got = await port.read(renderer.render(spec, REPORT_VALUES))
    assert got.values["goal"] == REPORT_VALUES["goal"] and got.guides_unfiltered is True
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

    # 일반정보 표에 행이 끼거나 빠져도 주소 칸(자문·용역 내역)은 제 칸에서 읽는다
    filled = renderer.render(spec, values)
    for change in ({"insert": 1}, {"delete": 1}):
        moved = await port.read(edit_rows(filled, rows=8, cols=7, **change))
        assert moved.values["conduct_detail"] == values["conduct_detail"], change
        assert moved.values["conduct_method"] == got_methods(spec, values), change
        blind = await SandboxReportReader(spec).read(edit_rows(filled, rows=8, cols=7, **change))
        assert "conduct_detail" in blind.not_found, change  # 바탕이 없으면 추측하지 않는다


def got_methods(spec, values) -> list[str]:
    return form_rules.normalize(spec, values)["conduct_method"]


# ── 검토 반영 ──────────────────────────────────────────────
@pytest.mark.parametrize("change", [{"insert": 1}, {"insert": 6}, {"delete": 1}, {"delete": 3}])
async def test_rows_added_or_removed_in_the_info_table(renderer, reader, spec, change):
    """일반정보 표에 행 하나가 끼거나 빠진 파일 — 주소로 찾는 칸(자문·용역 내역)이 엉뚱한 칸의
    글로 채워지지 않는다. 빈 양식(바탕)을 알면 제 칸에서 읽고, 모르면 못 찾음으로 알린다."""
    data = edit_rows(renderer.render(spec, REPORT_VALUES), rows=8, cols=4, **change)
    got = await reader(data)
    assert got.values["conduct_detail"] == REPORT_VALUES["conduct_detail"]
    assert got.values["conduct_method"] == REPORT_VALUES["conduct_method"]
    assert "지어낸 끼운 행" not in repr(got.values)
    blind = await SandboxReportReader(spec).read(data)
    assert "conduct_detail" in blind.not_found and blind.values["conduct_detail"] == []
    assert blind.values["conduct_method"] == REPORT_VALUES["conduct_method"]


async def test_cell_finding_runs_in_the_child_under_its_time_limit(spec, monkeypatch):
    """칸 찾기는 격리 자식 안에서 돈다 — 부모에서 규칙(raw_read·finish)을 부르지 않고, 자식이 시간
    상한을 넘기면 '읽지 못함'이다."""
    from rra.adapters.parsing.report_hwpx import default_limits
    from rra.domain.rules import report_upload as rules

    def never(*args, **kwargs):
        raise AssertionError("부모 프로세스에서 칸 찾기를 돌리면 안 된다")

    monkeypatch.setattr(rules, "raw_read", never)
    monkeypatch.setattr(rules, "finish", never)
    monkeypatch.setattr(rules, "layout_from", never)
    data = FormFillRenderer(None).render(spec, REPORT_VALUES)
    got = await SandboxReportReader(spec).read(data)
    assert got.values["goal"] == REPORT_VALUES["goal"]
    hurried = SandboxReportReader(spec, default_limits(timeout_sec=0.01))
    with pytest.raises(ReportUnreadable) as err:
        await hurried.read(data)
    assert err.value.code == "unreadable"


def _stored_hwpx(xml: str) -> bytes:
    """압축하지 않고 담은 HWPX — 되풀이되는 글도 압축비 상한에 걸리지 않고 파서까지 간다."""
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        zf.writestr("mimetype", b"application/hwp+zip")
        zf.writestr("Contents/section0.xml", xml.encode())
    return buf.getvalue()


async def test_a_line_repeating_an_option_label_forty_thousand_times_is_quick(reader):
    """선택지 글자가 표시 없이 4만 번 되풀이되는 단락 — 줄 길이에 비례해 끝난다(예전에는 36초)."""
    import time

    text = "자. 기타 " * 40_000
    xml = (
        '<sec xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">'
        f"<hp:p><hp:run><hp:t>{text}</hp:t></hp:run></hp:p></sec>"
    )
    began = time.perf_counter()
    with pytest.raises(ReportUnreadable) as err:
        await reader(_stored_hwpx(xml))
    assert err.value.code == "wrong_form"
    assert time.perf_counter() - began < 5.0  # 자식 프로세스를 띄우는 시간 포함


def _worker_layout(xml: str) -> dict:
    from rra.adapters.parsing import _report_worker as worker
    from rra.adapters.parsing.report_hwpx import default_limits

    limits = __import__("json").loads(default_limits().to_json())
    return worker.layout(raw_hwpx(xml.encode()), limits)


NS = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"'


def test_inline_marks_do_not_put_spaces_into_the_text():
    """글 안의 형광펜 같은 표식은 건너뛰고, 탭·고정폭 빈칸만 빈칸, 줄 나눔은 줄바꿈으로 읽는다."""
    xml = (
        f'<sec {NS}><hp:p><hp:run><hp:t>12<hp:markpenBegin color="#FFFF00"/>0,0'
        "<hp:markpenEnd/>00</hp:t></hp:run></hp:p>"
        "<hp:p><hp:run><hp:t>가.<hp:fwSpace/>나<hp:tab/>다<hp:nbSpace/>라<hp:lineBreak/>마"
        "</hp:t></hp:run></hp:p></sec>"
    )
    paras = _worker_layout(xml)["paras"]
    assert [p["t"] for p in paras] == ["120,000", "가. 나 다 라\n마"]


def test_nested_tables_stop_at_the_depth_limit():
    from rra.adapters.parsing import _report_worker as worker

    inner = "<hp:p><hp:run><hp:t>끝</hp:t></hp:run></hp:p>"
    for _ in range(40):
        inner = (
            "<hp:p><hp:run><hp:tbl><hp:tr><hp:tc><hp:subList>"
            f"{inner}</hp:subList></hp:tc></hp:tr></hp:tbl></hp:run></hp:p>"
        )
    out = _worker_layout(f"<sec {NS}>{inner}</sec>")
    depth, para = 0, out["paras"][0]
    while para.get("b"):
        depth, para = depth + 1, para["b"][0]["c"][0]["p"][0]
    assert depth == worker.MAX_DEPTH and out["truncated"] is True
    assert "끝" not in repr(out)


async def test_dtd_with_internal_entities_is_refused(spec):
    """DTD 가 든 파일은 엔티티가 파일 안에서 끝나도 열지 않는다(defusedxml — 표준 라이브러리
    파서는 이런 엔티티를 펼친다)."""
    xml = (
        '<?xml version="1.0"?>\n<!DOCTYPE sec [<!ENTITY a "연구과제명"><!ENTITY b "&a;&a;&a;">]>\n'
        f"<sec {NS}><hp:p><hp:run><hp:t>&b;</hp:t></hp:run></hp:p></sec>"
    )
    with pytest.raises(ReportUnreadable) as err:
        await SandboxReportReader(spec).read(raw_hwpx(xml.encode()))
    assert err.value.code == "unreadable"


async def test_marked_text_and_soft_breaks_in_a_real_cell(renderer, reader, spec):
    """채운 파일의 금액 칸 글자 사이에 형광펜 표식이 끼어도 값이 갈라지지 않고, 문단 안의 줄 나눔은
    같은 문단으로 읽힌다."""
    from tests.form_helpers import section_xml, with_section

    data = renderer.render(spec, REPORT_VALUES)
    xml = section_xml(data)
    assert "<hp:t>120,000</hp:t>" in xml and "<hp:t>막힘을 영상으로 판독한다.</hp:t>" in xml
    xml = xml.replace(
        "<hp:t>120,000</hp:t>",
        '<hp:t>12<hp:markpenBegin color="#FFFF00"/>0,0<hp:markpenEnd/>00</hp:t>',
    ).replace(
        "<hp:t>막힘을 영상으로 판독한다.</hp:t>",
        "<hp:t>막힘을 영상으로<hp:lineBreak/>판독한다.</hp:t>",
    )
    got = await reader(with_section(data, xml))
    assert got.values["fund_korail"] == "120,000" and got.values["fund_total"] == "120,000"
    assert got.values["goal"] == ["막힘을 영상으로 판독한다."]


async def test_headings_rewritten_by_hand_are_flagged_not_silently_mixed(renderer, reader, spec):
    """'(2) 연구결과물 …' 머리글을 고쳐 쓴 파일 — 앞 항목(성과확산 방안)이 그 글까지 읽는다. 값은
    두고 '확인할 칸'으로 알린다."""
    label = spec.section("utilization_record").anchor.label
    data = edit_text(renderer.render(spec, REPORT_VALUES), label, "둘째. 지어낸 다른 머리글")
    got = await reader(data)
    assert "utilization_record" in got.not_found
    assert got.caution == {"dissemination": "mixed_text"}
    assert got.values["dissemination"][0] == REPORT_VALUES["dissemination"][0]
    assert REPORT_VALUES["utilization_record"][0] in got.values["dissemination"]


async def test_option_words_elsewhere_in_the_file_are_not_marks(renderer, reader, spec):
    """본문 칸에 선택지와 같은 글이 표시와 함께 있어도 실용화 해당사항으로 읽지 않는다."""
    option = spec.section("utilization_methods").option("software")
    values = {**REPORT_VALUES, "results": [f"{option.label}( ○ ) 라고 적어 둔 결과 글."]}
    got = await reader(renderer.render(spec, values))
    assert got.values["utilization_methods"] == REPORT_VALUES["utilization_methods"]
    other = spec.section("utilization_methods").option("other")
    data = edit_text(
        renderer.render(spec, REPORT_VALUES), f"{other.label}(       )", f"{other.label}( 설명회 )"
    )
    got = await reader(data)  # 글만 있는 선택지만 표시 안 됨 — 다른 표시는 값으로 남고 알린다
    assert got.values["utilization_methods"] == REPORT_VALUES["utilization_methods"]
    assert got.unclear == {} and got.caution == {"utilization_methods": "text_in_mark"}


# ── 재검토 반영 ────────────────────────────────────────────
async def test_a_padded_label_line_does_not_hold_the_child(reader):
    """'실용화 계획 : 가' + 공백 10만 개 + '나' 단락 — 자식이 시간 상한까지 돌지 않는다."""
    import time

    text = "실용화 계획 : 가" + " " * 100_000 + "나"
    xml = f"<sec {NS}><hp:p><hp:run><hp:t>{text}</hp:t></hp:run></hp:p></sec>"
    began = time.perf_counter()
    with pytest.raises(ReportUnreadable) as err:
        await reader(_stored_hwpx(xml))
    assert err.value.code == "wrong_form"
    assert time.perf_counter() - began < 5.0


async def test_the_adapter_rechecks_whatever_the_child_returns(spec, monkeypatch):
    """자식의 출력을 바꿔치기해도 어댑터는 부모 재확인(`rules.checked`)을 지난 값만 내놓는다."""
    from rra.adapters.parsing import report_hwpx as adapter

    forged = {
        "read": {
            "values": {
                "project_title": "지어낸\x00 과제\x1b",
                "goal": ["가" * 5001],
                "results": ["지어낸 결과."],
                "없는 칸": "x",
                "field": ["management", "technology"],
            },
            "read": ["없는 칸"],
            "unclear": {"category": "모르는 코드"},
            "caution": {"results": "모르는 코드"},
            "recognized": True,
        }
    }

    async def fake(fd, fmt, limits):
        return forged

    monkeypatch.setattr(adapter, "run_parser", fake)
    got = await SandboxReportReader(spec).read(b"PK\x03\x04")
    assert got.values["project_title"] == "지어낸 과제" and got.title == "지어낸 과제"
    assert got.values["goal"] == [] and got.too_long == ["goal"]
    assert got.values["field"] == [] and got.unclear == {"field": "multiple_marks"}
    assert got.read == ["project_title", "results"] and got.caution == {}
    assert "없는 칸" not in got.values and got.recognized is True

    async def junk(fd, fmt, limits):
        return {"read": "쓰레기"}

    monkeypatch.setattr(adapter, "run_parser", junk)
    with pytest.raises(ReportUnreadable) as err:
        await SandboxReportReader(spec).read(b"PK\x03\x04")
    assert err.value.code == "unreadable"


async def test_only_two_children_run_at_once_and_waiting_too_long_is_busy(spec, monkeypatch):
    """격리 자식 동시 실행 상한 — 셋이 한꺼번에 와도 둘만 함께 돌고 나머지는 차례를 기다린다.
    기다리는 시간 상한을 넘으면 `busy`."""
    import asyncio

    from rra.adapters.parsing import report_hwpx as adapter

    running = peak = 0

    async def slow(fd, fmt, limits):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.15)
        running -= 1
        return {"read": {"values": {"project_title": "지어낸 과제"}, "recognized": True}}

    monkeypatch.setattr(adapter, "run_parser", slow)
    port = SandboxReportReader(spec, max_parallel=2, queue_wait_sec=5)
    got = await asyncio.gather(*[port.read(b"PK\x03\x04") for _ in range(3)])
    assert peak == 2 and [g.title for g in got] == ["지어낸 과제"] * 3

    hurried = SandboxReportReader(spec, max_parallel=1, queue_wait_sec=0.05)
    results = await asyncio.gather(
        hurried.read(b"PK\x03\x04"), hurried.read(b"PK\x03\x04"), return_exceptions=True
    )
    codes = sorted(r.code if isinstance(r, ReportUnreadable) else "ok" for r in results)
    assert codes == ["busy", "ok"]
    assert (await hurried.read(b"PK\x03\x04")).title == "지어낸 과제"  # 차례가 비면 다시 받는다


async def test_oversized_baseline_is_dropped_with_a_log_line(
    tmp_path, renderer, spec, monkeypatch, caplog
):
    """바탕이 인자 크기 상한을 넘으면 버리고 로그 한 줄 — 읽기는 계속된다(안내 글은 거르지
    못한다)."""
    import logging

    from rra.adapters.parsing import report_hwpx as adapter

    monkeypatch.setattr(adapter, "MAX_BASELINE_JSON", 10)
    port = SandboxReportReader(spec, baseline=tmp_path / spec.original)
    with caplog.at_level(logging.WARNING, logger="rra.reports"):
        got = await port.read(renderer.render(spec, REPORT_VALUES))
    assert got.guides_unfiltered is True and got.values["goal"] == REPORT_VALUES["goal"]
    assert [r for r in caplog.records if "reports.baseline_too_large" in r.getMessage()]
