"""채운 값의 글자 모양 (ADR 0120) — 등록 정보 `fill_style`. 가짜 양식의 빈칸에 안내 글 모양(회색
기울임)을 넣고 채운 결과를 본다. 자료는 지어낸 것이다."""

from __future__ import annotations

import io
import re
import zipfile

import defusedxml.ElementTree as DET
import pytest

from rra.adapters.parsing.report_hwpx import SandboxReportReader
from rra.adapters.rendering.form_fill import FormFillRenderer
from rra.adapters.rendering.hwpx_format import HEADER_PATH
from rra.config_loader import forms_config
from rra.domain.rules import forms as form_rules
from rra.settings import Settings
from tests.fakes_reports import REPORT_VALUES, ROOT_CONFIG, report_form, report_spec
from tests.form_helpers import SECTION, section_xml, with_section

ROWS = [{"title": f"지어낸 {n}번째 건"} for n in range(3)]
VALUES = {**REPORT_VALUES, "suggestions": ["지어낸 제안"], "intellectual_property": ROWS}


def local(e) -> str:
    return e.tag.split("}")[-1]


def part(data: bytes, name: str) -> bytes:
    return zipfile.ZipFile(io.BytesIO(data)).read(name)


def styles(data: bytes) -> dict[str, dict]:
    """글자 모양 id → 기울임·색·크기 (스캐너와 다른 길 — defusedxml)."""
    root = DET.fromstring(part(data, HEADER_PATH))
    out = {}
    for e in root.iter():
        if local(e) == "charPr":
            kids = {local(k) for k in e}
            out[e.get("id")] = {
                "italic": "italic" in kids,
                "bold": "bold" in kids,
                "color": e.get("textColor"),
                "height": e.get("height"),
            }
    return out


def runs(data: bytes) -> list[tuple[str, str]]:
    root = DET.fromstring(part(data, SECTION))
    out = []
    for r in root.iter():
        if local(r) == "run":
            text = "".join("".join(t.itertext()) for t in r if local(t) == "t")
            if text.strip():
                out.append((r.get("charPrIDRef"), text))
    return out


@pytest.fixture
def grey_form() -> bytes:
    """가짜 별지 제6호의 모든 글자 모양을 회색 기울임 굵게(9pt)로 — 빈칸 run 은 글 노드가 없는
    꼴(스스로 닫힌 run)도 섞는다."""
    data = report_form()
    header = part(data, HEADER_PATH).decode()
    base = re.search(r'<hh:charPr id="0".*?</hh:charPr>', header, re.S).group(0)
    grey = re.sub(r'id="0"', 'id="900"', base, count=1)
    grey = re.sub(r'textColor="[^"]*"', 'textColor="#7F7F7F"', grey, count=1)
    grey = re.sub(r'height="\d+"', 'height="900"', grey, count=1)
    grey = grey.replace("<hh:italic/>", "").replace("<hh:bold/>", "")
    grey = grey.replace("<hh:underline", "<hh:italic/><hh:bold/><hh:underline", 1)
    assert "<hh:italic/>" in grey
    header = header.replace("</hh:charProperties>", grey + "</hh:charProperties>")
    n = len(re.findall(r"<hh:charPr\b", header))
    header = re.sub(r'(<hh:charProperties itemCnt=")\d+', rf"\g<1>{n}", header)
    xml = section_xml(data).replace('charPrIDRef="7"', 'charPrIDRef="900"')
    blank = '<hp:run charPrIDRef="900"><hp:t/></hp:run>'
    assert xml.count(blank) > 20
    half = xml.count(blank) // 2
    xml = xml.replace(blank, '<hp:run charPrIDRef="900"/>', half)
    xml = xml.replace(blank, '<hp:run charPrIDRef="900"></hp:run>', half // 2)
    out = io.BytesIO()
    src = zipfile.ZipFile(io.BytesIO(with_section(data, xml)))
    with zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            body = header.encode() if info.filename == HEADER_PATH else src.read(info)
            dst.writestr(info, body)
    return out.getvalue()


def render(tmp_path, original: bytes, values, **over) -> bytes:
    spec = report_spec().model_copy(update=over)
    (tmp_path / spec.original).write_bytes(original)
    return FormFillRenderer(tmp_path).render(spec, values)


def filled(data: bytes, original: bytes) -> list[tuple[str, str]]:
    """양식에 없던 글이 든 run — 채운 값(선택 표시 줄은 뺀다)."""
    printed = {t for _, t in runs(original)}
    return [(c, t) for c, t in runs(data) if t not in printed and "■" not in t and "( ○ )" not in t]


async def test_filled_values_are_upright_black_and_keep_size_and_weight(tmp_path, grey_form):
    out = render(tmp_path, grey_form, VALUES)
    shape, got = styles(out), filled(out, grey_form)
    assert len(got) > 25
    labels = {s.anchor.label for s in report_spec().sections if s.anchor and s.anchor.label}
    plain = {"italic": False, "bold": True, "color": "#000000", "height": "900"}
    assert [t for c, t in got if shape[c] != plain and t not in labels] == []
    texts = " ".join(t for _, t in got)
    assert "지어낸 2번째 건" in texts and "점검은 사람이" in texts  # 복제한 행·둘째 문장까지
    # 양식에 인쇄된 글은 모양까지 그대로
    printed = [r for r in runs(grey_form) if "□" not in r[1] and "(    " not in r[1]]
    kept = runs(out)
    assert all(r in kept for r in printed if r[1] in labels)
    # 모양 하나만 더한다, 개수 속성도 맞다
    header = part(out, HEADER_PATH).decode()
    count = re.search(r'<hh:charProperties itemCnt="(\d+)"', header).group(1)
    assert int(count) == len(styles(out)) == len(styles(grey_form)) + 1
    spec = report_spec()
    port = SandboxReportReader(spec, baseline=tmp_path / spec.original)
    assert (await port.read(out)).values == form_rules.normalize(spec, VALUES)


def test_the_default_keeps_the_form_style_and_the_header_untouched(tmp_path, grey_form):
    out = render(tmp_path, grey_form, VALUES, fill_style="form")
    assert part(out, HEADER_PATH) == part(grey_form, HEADER_PATH)
    assert {c for c, t in filled(out, grey_form)} == {"900"}


def test_a_blank_report_is_the_original_itself(tmp_path, grey_form):
    out = render(tmp_path, grey_form, {})
    for name in (HEADER_PATH, SECTION):
        assert part(out, name) == part(grey_form, name)


def test_a_form_whose_cells_are_already_plain_gets_no_new_style(tmp_path):
    out = render(tmp_path, report_form(), VALUES)
    assert part(out, HEADER_PATH) == part(report_form(), HEADER_PATH)


def test_only_the_report_form_asks_for_plain_values():
    specs = forms_config(Settings(_env_file=None, config_dir=ROOT_CONFIG))
    assert [k for k, s in specs.items() if s.fill_style != "form"] == ["bylaw_annex06"]
