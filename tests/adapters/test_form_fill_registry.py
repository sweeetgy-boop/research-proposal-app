"""등록된 서식의 칸 위치가 실제로 쓰이는 모양에서 맞물리는지 (ADR 0090).

저장소의 `config/forms/standard_annex02.yaml`(타당성 검토서)을 그대로 읽고, 그 서식과 **같은
짜임**의 가짜 양식(머리글은 등록 정보의 칸 이름, 예시 글자는 지어낸 것)을 시험 안에서 만들어 채운다.
실제 양식·규정 문구는 쓰지 않는다 — 실물 원본과의 대조는 원본이 준비된 뒤 `rra forms list` 가 한다.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from rra.adapters.rendering.form_fill import FormFillRenderer
from rra.adapters.rendering.hwpx import verify_hwpx
from rra.config_loader import forms_config
from rra.domain.rules import forms as form_rules
from rra.settings import Settings
from tests.form_helpers import body_paragraphs, tables

ROOT_CONFIG = Path(__file__).parents[2] / "config"


@pytest.fixture(scope="module")
def spec():
    return forms_config(Settings(_env_file=None, config_dir=ROOT_CONFIG))["standard_annex02"]


def _cell(table, row: int, col: int, lines: list[str]) -> None:
    table.set_cell_text(row, col, lines[0])
    for line in lines[1:]:
        table.cell(row, col).add_paragraph(line)


def _review_form() -> bytes:
    """타당성 검토 서식과 같은 짜임 — 머리 표(머리글과 값이 한 칸), 묶음 제목 단락 + 상자 표."""
    from hwpx.document import HwpxDocument

    doc = HwpxDocument.new()
    doc.add_paragraph("[가짜 서식]")
    head = doc.add_table(2, 3)
    head.merge_cells(0, 0, 0, 2)
    head.set_cell_text(0, 0, "과제명: 예시 과제 000")
    head.set_cell_text(1, 0, "검토자: 예시 부서 000")
    head.set_cell_text(1, 1, "검토일: 예시 날짜")
    head.set_cell_text(1, 2, "연락처: 000-000")
    doc.add_paragraph("□ 과제개요")
    box = doc.add_table(2, 1)
    _cell(box, 0, 0, ["○ 검토배경", "- 00"])
    _cell(box, 1, 0, ["○ 연구목적", "- 00"])
    doc.add_paragraph("□ 제안내용")
    box = doc.add_table(2, 1)
    _cell(box, 0, 0, ["○ 제안부서", "- 예시 00처"])
    _cell(box, 1, 0, ["○ 제안사유", "- 00", "- 00", "- 00"])
    doc.add_paragraph("□ 연구타당성 검토")
    box = doc.add_table(2, 1)
    _cell(box, 0, 0, ["○ 선행연구(중복성검토)", "- 00"])
    _cell(box, 1, 0, ["○ 연구필요성", "- 00", "- 00"])
    doc.add_paragraph("□ 연구개발비 소요 검토")
    box = doc.add_table(1, 1)
    _cell(box, 0, 0, ["○ 00", "* 00", "○ 연구 기간 및 연구비(예상) : 예시 기간", "00천원"])
    doc.add_paragraph("□ 검토결과 : ( A / B / C )")
    box = doc.add_table(1, 1)
    _cell(box, 0, 0, ["○ 사유 :", "○ 기타의견 :", "※ 범례", "1. 예시 범례 줄"])
    return doc.to_bytes()


@pytest.fixture
def renderer(tmp_path, spec) -> FormFillRenderer:
    (tmp_path / spec.original).write_bytes(_review_form())
    return FormFillRenderer(tmp_path)


def test_every_registered_cell_is_found(renderer, spec):
    assert renderer.has_original(spec)
    assert renderer.unfilled(spec) == []


def test_review_form_is_filled_cell_by_cell(renderer, spec):
    values = form_rules.carry_over(
        spec,
        {
            "proposal": {
                "title": "시험 과제",
                "department": "시험부서",
                "objective": ["목적 문장."],
                "policy_importance": ["정책 문장."],
                "tech_importance": ["기술 문장 하나.", "기술 문장 둘."],
                "overlap_review": ["확인된 유사 과제 없음."],
            }
        },
    )
    values.update(
        review_background=["배경 문장."],
        necessity=["필요성 문장."],
        rd_cost=["비용 문장 하나.", "비용 문장 둘."],
        result_reason=["사유 문장."],
        grade="A",  # 확정 등급은 값이 와도 채우지 않는다
    )
    assert form_rules.missing_required(spec, values) == []
    out = renderer.render(spec, values)
    verify_hwpx(out)
    head, summary, proposal, validity, cost, result = tables(out)
    assert head == [
        ["과제명: 시험 과제"],
        ["검토자:", "검토일:", "연락처:"],
    ]  # 빈 값은 예시를 지운 빈칸
    assert summary == [["○ 검토배경\n  - 배경 문장."], ["○ 연구목적\n  - 목적 문장."]]
    assert proposal == [
        ["○ 제안부서\n  - 시험부서"],
        ["○ 제안사유\n  - 정책 문장.\n  - 기술 문장 하나.\n  - 기술 문장 둘."],
    ]
    assert validity == [
        ["○ 선행연구(중복성검토)\n  - 확인된 유사 과제 없음."],
        ["○ 연구필요성\n  - 필요성 문장."],
    ]
    assert cost == [[" ○ 비용 문장 하나.\n ○ 비용 문장 둘."]]
    assert result == [["○ 사유 :\n  - 사유 문장.\n○ 기타의견 :\n※ 범례\n1. 예시 범례 줄"]]
    body = body_paragraphs(out)
    assert "□ 검토결과 : ( A / B / C )" in body  # 등급 칸은 그대로
    assert [p for p in body if p.startswith("□")] == [
        "□ 과제개요",
        "□ 제안내용",
        "□ 연구타당성 검토",
        "□ 연구개발비 소요 검토",
        "□ 검토결과 : ( A / B / C )",
    ]


def test_unknown_values_stay_blank_and_examples_do_not_leak(renderer, spec):
    out = renderer.render(spec, {})
    text = "\n".join(cell for table in tables(out) for row in table for cell in row)
    assert "예시" not in text.replace("1. 예시 범례 줄", "")  # 예시 글자가 값처럼 남지 않는다
    assert "- 00" not in text and "000" not in text
    assert "○ 검토배경" in text and "※ 범례" in text  # 양식의 머리글·범례는 그대로
