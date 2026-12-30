"""FinalReportRendererPort 의 계약 — 진짜와 가짜가 같은 시험을 지난다 (ADR 0138)."""

import io
import zipfile

import defusedxml.ElementTree as DET
import pytest

from rra.adapters.rendering.final_report_hwpx import FinalReportHwpxRenderer
from rra.application.ports.final_report_renderer import FinalReportRendererPort
from rra.application.ports.renderer import RenderRejected
from rra.domain.models.final_report import FinalReport, Paragraph, TableBlock
from rra.domain.rules.report_layout import number
from tests.fakes_final_report import FakeFinalReportRenderer
from tests.final_report_sample import layout, sample


def _hwpx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.startswith("Contents/section")]
        return "\n".join("".join(DET.fromstring(z.read(n)).itertext()) for n in names)


CASES = {
    "hwpx": (FinalReportHwpxRenderer, _hwpx_text),
    "fake": (FakeFinalReportRenderer, lambda data: data.decode()),
}


@pytest.fixture(params=CASES)
def case(request):
    make, read = CASES[request.param]
    return make(), read


@pytest.fixture(scope="module")
def cfg():
    return layout()


def test_is_the_port_and_carries_every_heading_and_caption(case, cfg):
    renderer, read = case
    assert isinstance(renderer, FinalReportRendererPort)
    report, images = sample(2)
    numbered = number(report, cfg)
    out = renderer.render(report, cfg, numbered, images)
    text = read(out.data)
    for wanted in [*(x.text for x in numbered.toc), *numbered.captions.values()]:
        assert wanted in text
    assert "표 1.1" in text and "{{" not in text


def test_same_input_same_bytes_and_input_untouched(case, cfg):
    renderer, _ = case
    report, images = sample(1)
    before = report.model_dump_json()
    first = renderer.render(report, cfg, number(report, cfg), images)
    assert renderer.render(report, cfg, number(report, cfg), dict(images)) == first
    assert report.model_dump_json() == before


def test_empty_report_is_rendered(case, cfg):
    renderer, _ = case
    report = FinalReport()
    out = renderer.render(report, cfg, number(report, cfg), {})
    assert out.data and all(n.message and "{" not in n.message for n in out.notices)


def test_missing_image_unpicked_number_and_broken_pointer_are_told(case, cfg):
    renderer, read = case
    report, _ = sample(1)
    blocks = report.chapters[0].sections[0].blocks
    blocks += [
        Paragraph(id="n1", needs=["number:x1"]),
        Paragraph(id="n2", text="{{표:gone}} 참고"),
    ]
    out = renderer.render(report, cfg, number(report, cfg), {})
    told = {n.code: n for n in out.notices}
    assert told["needs_check"].count == 1
    assert told["broken_pointer"].count == 1
    assert told["figure_missing"].count == 5 and "그림 1.1" in told["figure_missing"].message
    assert "(없어진 표) 참고" in read(out.data)


def test_numbers_of_another_report_are_rejected_without_its_text(case, cfg):
    renderer, _ = case
    report, images = sample(2)
    other, _ = sample(1)
    for given, wrong in ((report, other), (other, report)):
        with pytest.raises(RenderRejected) as failed:
            renderer.render(given, cfg, number(wrong, cfg), images)
        assert "가상역" not in str(failed.value)


def test_repeated_ids_are_rejected(case, cfg):
    renderer, _ = case
    report, images = sample(1)
    report.chapters[0].sections[1].blocks.append(TableBlock(id="c1s1t", title="둘째"))
    with pytest.raises(RenderRejected):
        renderer.render(report, cfg, number(report, cfg), images)


def test_parts_left_out_of_the_contents_are_still_written(case, cfg):
    renderer, read = case
    report, images = sample(1)
    parts = tuple(c.model_copy(update={"in_toc": False}) for c in cfg.components)
    changed = cfg.model_copy(update={"components": parts})
    numbered = number(report, changed)
    assert numbered.toc == ()
    text = read(renderer.render(report, changed, numbered, images).data)
    for heading in numbered.headings.values():
        assert heading in text


def test_content_notices_come_from_the_rules(case, cfg):
    renderer, _ = case
    report, images = sample(1)
    report.chapters[0].status = "failed"
    report.front.bibliographic["old"] = "남은 값"
    report.front.researchers[0].name = ""
    codes = {n.code for n in renderer.render(report, cfg, number(report, cfg), images).notices}
    assert {"chapter_failed", "unknown_fields", "people_nameless"} <= codes
