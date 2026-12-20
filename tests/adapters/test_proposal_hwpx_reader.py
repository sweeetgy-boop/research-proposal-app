"""올린 제안서 HWPX 읽기 (ADR 0094) — 격리 자식 파서(실제 subprocess)로 시험 안에서 만든 가짜 파일을
읽는다. 항목 제목 일부 누락·순서 바뀜·깨진 zip·zip 폭탄·XML 외부 엔티티."""

from __future__ import annotations

from pathlib import Path

import pytest

from rra.adapters.parsing.proposal_hwpx import SandboxProposalReader
from rra.application.ports.proposal_reader import ProposalReaderPort, ProposalUnreadable
from rra.application.usecases.read_proposal_hwpx import ReadProposalHwpx
from rra.config_loader import forms_config
from rra.settings import Settings
from tests.fakes_feasibility import (
    PROPOSAL_LINES,
    XXE_SECTION,
    proposal_hwpx,
    raw_hwpx,
    zip_bomb,
    zip_slip,
)

ROOT_CONFIG = Path(__file__).parents[2] / "config"


@pytest.fixture(scope="module")
def spec():
    return forms_config(Settings(_env_file=None, config_dir=ROOT_CONFIG))["bylaw_annex02"]


@pytest.fixture
def reader(spec):
    return ReadProposalHwpx(SandboxProposalReader(spec), max_bytes=20 * 1024 * 1024)


def test_reader_satisfies_the_port(spec):
    assert isinstance(SandboxProposalReader(spec), ProposalReaderPort)


async def test_fake_proposal_is_read_item_by_item(reader):
    data = proposal_hwpx(table_rows=[("제안부서", "시험연구처"), ("성명", "지어낸이름")])
    got = await reader(data)
    v = got.values
    assert got.origin == "upload" and got.title == "시험 배수 개선 연구"
    assert v["budget_amount"] == "12,000" and v["task_type"] == ["applied"]
    assert v["tech_importance"] == ["배수로가 자주 막혀 노반이 젖는다."]
    assert v["method"] == ["현장 조사 뒤 시험 구간에 센서를 둔다."]
    assert v["utilization_methods"] == ["manual"]
    assert v["utilization"] == ["시설 점검 계획에 넣는다."]
    assert v["department"] == "시험연구처"
    assert "지어낸이름" not in repr(v)  # 성명 칸은 읽지 않는다
    assert "strategy_alignment" in got.not_found  # 제목이 없는 항목은 '찾지 못함'
    assert "title" not in got.not_found and got.line_count > 10


async def test_missing_and_reordered_titles(reader):
    lines = [ln for ln in PROPOSAL_LINES if "기술적 중요도" not in ln and "연구목적" not in ln]
    moved = lines[12:] + lines[:12]
    got = await reader(proposal_hwpx(moved))
    assert {"tech_importance", "objective"} <= set(got.not_found)
    assert got.values["title"] == "시험 배수 개선 연구"
    assert got.values["expected_standing"] == ["안전 관리 사례가 된다."]


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"PK\x03\x04 broken zip".ljust(200, b"x"), "not_hwpx"),
        (raw_hwpx(b"<sec/>", mimetype=b"application/zip"), "not_hwpx"),
        (raw_hwpx(XXE_SECTION), "unreadable"),
        (zip_slip(), "unsafe"),
    ],
)
async def test_bad_files_are_refused_without_details(reader, data, code):
    with pytest.raises(ProposalUnreadable) as err:
        await reader(data)
    assert err.value.code == code
    assert str(err.value) == code  # 메시지에 파일 내용·경로가 없다


async def test_zip_bomb_hits_the_limit_before_expanding(reader):
    with pytest.raises(ProposalUnreadable) as err:
        await reader(zip_bomb())
    assert err.value.code == "too_large"


async def test_external_entity_is_never_resolved(spec):
    """외부 엔티티가 든 파일은 파싱 자체가 거절된다(값에 /etc/hosts 내용이 들어갈 길이 없다)."""
    with pytest.raises(ProposalUnreadable):
        await SandboxProposalReader(spec).read(raw_hwpx(XXE_SECTION))


async def test_blank_form_reads_as_empty(reader, spec):
    from rra.domain.rules import proposal_values as pv
    from tests.domain.test_proposal_values_rules import BLANK_FORM

    got = await reader(proposal_hwpx(BLANK_FORM))
    assert not pv.has_body(spec, got.values)


async def test_double_mark_in_file_is_unclear_not_a_failure(reader):
    lines = [
        ln.replace("기초연구(   )", "기초연구( ○ )") if ln.startswith("다. 과제유형") else ln
        for ln in PROPOSAL_LINES
    ]
    got = await reader(proposal_hwpx(lines))
    assert got.values["task_type"] == [] and got.unclear == {"task_type": "multiple_marks"}
    assert got.values["method"] == ["현장 조사 뒤 시험 구간에 센서를 둔다."]
