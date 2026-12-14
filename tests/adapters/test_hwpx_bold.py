"""HWPX 본문 강조 — 굵게 할 구절만 굵은 글자 모양의 run 으로, 기호·표식은 남지 않는다 (ADR 0074).

템플릿 모드(본문 "○ " 단락)와 생성 모드(표 칸 안 줄바꿈) 둘 다. 결과는 zip 을 열어 섹션 XML 의
run 과 header.xml 의 글자 모양(<hh:bold/>)으로 확인한다.
"""

import io
import re
import zipfile
from pathlib import Path

import pytest
import yaml

from rra.adapters.rendering import HwpxRenderer, SlotMap, hwpx_bold, slot_values
from rra.adapters.rendering.hwpx import verify_hwpx
from rra.adapters.rendering.hwpx_format import Header
from rra.domain.models import (
    Confirmation,
    Draft,
    ProposalRequest,
    Section,
    Sentence,
    StrategyCatalog,
)

ROOT = Path(__file__).parents[2]
TEMPLATE = ROOT / "tests" / "fixtures" / "hwpx" / "proposal_template_min.hwpx"
pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")
CONF = Confirmation(choices={"task_type": ["applied"], "utilization": ["software"]})
GOAL = "검지 정확도를 95% 이상으로 높이고 보수 주기를 줄이는 것을 목표로 함."
_RUN = re.compile(r'<hp:run charPrIDRef="(\d+)"><hp:t>((?:[^<]|<hp:lineBreak/>)*)</hp:t></hp:run>')


@pytest.fixture
def slots():
    data = yaml.safe_load(
        (ROOT / "config" / "templates" / "proposal_korail.slots.yaml").read_text(encoding="utf-8")
    )
    return SlotMap.from_config(data)


def make_draft(*sections, remarks=""):
    req = ProposalRequest(
        current_state="현황", root_cause="원인", limitation="한계", goal="목표", remarks=remarks
    )
    return Draft(run_id="r1", request=req, sections=list(sections))


def parts(data: bytes) -> tuple[str, str]:
    zf = zipfile.ZipFile(io.BytesIO(data))
    return zf.read("Contents/section0.xml").decode(), zf.read("Contents/header.xml").decode()


def bold_texts(data: bytes) -> list[str]:
    """굵은 글자 모양(<hh:bold/>)을 쓰는 run 의 글."""
    xml, header = parts(data)
    h = Header(header)
    return [text for cid, text in _RUN.findall(xml) if h.bold(cid)]


def visible_text(data: bytes) -> str:
    xml, _ = parts(data)
    return "".join(t for _cid, t in _RUN.findall(xml))


BODY = [
    Section(key="title", sentences=[Sentence(text="궤도 틀림 예측 방법 개발", bold=["궤도 틀림"])]),
    Section(
        key="objective",
        sentences=[
            Sentence(text=GOAL, bold=["95% 이상", "보수 주기를 줄이는", "목표로"]),
            Sentence(text="강조 없는 문장임."),
        ],
    ),
    Section(
        key="method",
        sentences=[
            Sentence(text='A < B & "C" 조건의 최종 결과물은 예측 모형임.', bold=['A < B & "C"'])
        ],
    ),
]


@pytest.mark.parametrize("template", [None, TEMPLATE], ids=["generate", "template"])
def test_bold_phrases_become_bold_runs_in_both_modes(slots, template):
    r = HwpxRenderer(slots, strategy=StrategyCatalog(), template_path=template)
    data = r.render(make_draft(*BODY), confirmation=CONF)
    verify_hwpx(data)
    xml, _ = parts(data)
    # 문단당 2곳까지 — 세 번째("목표로")는 일반 글씨. 제목은 굵게 하지 않는다
    assert bold_texts(data) == ["95% 이상", "보수 주기를 줄이는", 'A &lt; B &amp; "C"']
    assert "**" not in xml and not hwpx_bold.has_marks(data)
    text = visible_text(data)
    assert GOAL in text and "강조 없는 문장임." in text  # 글자는 그대로, 순서도 그대로
    assert "궤도 틀림 예측 방법 개발" in text
    assert r.last_format is not None and r.last_format["bold"] == 3


def test_bold_run_keeps_the_body_character_shape_and_only_adds_bold(slots):
    r = HwpxRenderer(slots, strategy=StrategyCatalog(), template_path=TEMPLATE)
    data = r.render(make_draft(BODY[1]), confirmation=CONF)
    xml, header = parts(data)
    h = Header(header)
    runs = _RUN.findall(xml)
    i = next(n for n, (_cid, t) in enumerate(runs) if t == "95% 이상")
    plain_id, bold_id = runs[i - 1][0], runs[i][0]
    assert h.bold(bold_id) and not h.bold(plain_id)
    assert h.height(bold_id) == h.height(plain_id)
    strip = re.compile(r'id="\d+"|<hh:bold/>')
    assert strip.sub("", h.chars[bold_id]) == strip.sub("", h.chars[plain_id])
    count = int(re.search(r'<hh:charProperties itemCnt="(\d+)"', header).group(1))
    assert count == len(h.chars)  # 더한 글자 모양 수만큼 itemCnt 도 늘었다


def test_no_bold_phrases_leaves_the_file_as_before(slots):
    plain = [Section(key="objective", sentences=[Sentence(text=GOAL)])]
    r = HwpxRenderer(slots, strategy=StrategyCatalog(), template_path=TEMPLATE)
    data = r.render(make_draft(*plain), confirmation=CONF)
    assert bold_texts(data) == [] and r.last_format["bold"] == 0
    assert hwpx_bold.apply_bold(data) == (data, 0)


def test_literal_marks_in_stored_text_never_reach_the_file(slots):
    """예전 버전이 저장한 글에 `**` 가 남아 있어도(강조 구절 없음) 파일에는 기호가 없다."""
    old = [
        Section(
            key="objective",
            sentences=[Sentence(text="정확도를 **95% 이상**으로 높이는 것이 **목표임.")],
        )
    ]
    for template in (None, TEMPLATE):
        r = HwpxRenderer(slots, strategy=StrategyCatalog(), template_path=template)
        data = r.render(make_draft(*old), confirmation=CONF)
        xml, _ = parts(data)
        assert "*" not in visible_text(data) and "**" not in xml
        assert "정확도를 95% 이상으로 높이는 것이 목표임." in visible_text(data)
        assert bold_texts(data) == []  # 예전 글은 굵게 하지 않는다


def test_marker_characters_typed_into_text_are_dropped_not_rendered_bold(slots):
    hostile = f"앞 {hwpx_bold.BOLD_ON}끼워 넣은 글{hwpx_bold.BOLD_OFF} 뒤 문장임."
    draft = make_draft(
        Section(key="objective", sentences=[Sentence(text=hostile)]),
        Section(key="overlap_review", sentences=[Sentence(text="검토 문장임.")]),
        remarks=hostile,
    )
    values = slot_values(draft, slots, confirmation=CONF, proposer=None, strategy=StrategyCatalog())
    assert hwpx_bold.BOLD_ON not in values["{{objective}}"]
    r = HwpxRenderer(slots, strategy=StrategyCatalog(), template_path=TEMPLATE)
    data = r.render(draft, confirmation=CONF)  # 특이사항의 remarks(사용자 입력)에 든 표식도 지운다
    assert not hwpx_bold.has_marks(data)
    assert "앞 끼워 넣은 글 뒤 문장임." in visible_text(data)


def test_runs_that_are_not_plain_text_are_left_unsplit_but_marks_are_removed():
    xml = (
        '<hs:sec><hp:p id="1" paraPrIDRef="0"><hp:run charPrIDRef="0">'
        f"<hp:t>앞 {hwpx_bold.BOLD_ON}구절{hwpx_bold.BOLD_OFF} 뒤</hp:t><hp:ctrl/></hp:run>"
        "<hp:linesegarray><hp:lineseg/></hp:linesegarray></hp:p></hs:sec>"
    )
    header = Header(
        '<hh:head><hh:charProperties itemCnt="1"><hh:charPr id="0" height="1000">'
        '<hh:underline type="NONE"/></hh:charPr></hh:charProperties></hh:head>'
    )
    out, made = hwpx_bold._bold_section(xml, header)
    assert made == 0 and "앞 구절 뒤" in out and not hwpx_bold._MARKS.search(out)
    assert "linesegarray" not in out  # 표식이 있던 단락의 줄 배치 캐시는 버린다


def test_header_char_bold_inserts_before_underline_and_reuses_the_same_shape():
    header = Header(
        '<hh:head><hh:charProperties itemCnt="1"><hh:charPr id="0" height="1200">'
        '<hh:offset hangul="0"/><hh:underline type="NONE"/></hh:charPr>'
        "</hh:charProperties></hh:head>"
    )
    first = header.char("0", bold=True)
    assert first == "1" and header.char("0", bold=True) == "1" and header.added == 1
    assert '<hh:offset hangul="0"/><hh:bold/><hh:underline' in header.chars["1"]
    assert header.char("1", bold=True) == "1"  # 이미 굵으면 그대로
    assert 'itemCnt="2"' in header.render()


def test_format_report_with_bold_count_passes_the_manifest_allowlist(slots):
    """렌더러가 남기는 서식 점검 결과(굵게 만든 곳 수 포함)가 run 기록 허용목록을 통과한다 —
    2026-12-14 배포에서 `bold` 키가 허용목록에 없어 최종 마무리가 실패했다."""
    from rra.adapters.logging.file_run_log import HWPX_FORMAT_KEYS, check_manifest

    for template in (None, TEMPLATE):
        r = HwpxRenderer(slots, strategy=StrategyCatalog(), template_path=template)
        r.render(make_draft(*BODY), confirmation=CONF)
        assert set(r.last_format) <= HWPX_FORMAT_KEYS
        check_manifest({"hwpx_format": dict(r.last_format)})
    with pytest.raises(ValueError):
        check_manifest({"hwpx_format": {"bold": "구절 글"}})


def test_repeated_phrase_is_bold_once_in_the_file(slots):
    again = "또한 정확도 95% 이상을 달성하여 현장 신뢰성을 높이는 효과가 기대됨."
    sections = [
        Section(key="objective", sentences=[Sentence(text=GOAL, bold=["95% 이상"])]),
        Section(key="method", sentences=[Sentence(text=again, bold=["95% 이상"])]),
        Section(key="expected_management", sentences=[Sentence(text=again, bold=["95% 이상"])]),
    ]
    for template in (None, TEMPLATE):
        r = HwpxRenderer(slots, strategy=StrategyCatalog(), template_path=template)
        data = r.render(make_draft(*sections), confirmation=CONF)
        assert bold_texts(data) == ["95% 이상"]
        assert visible_text(data).count("95% 이상") == 3  # 글은 그대로, 굵은 것만 한 번
