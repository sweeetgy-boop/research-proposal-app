"""다듬은 제안서 → 별지 제2호서식 HWPX (ADR 0099) — 기존 제안서 렌더러를 그대로 쓴다.
생성 모드(양식 원본 없음)와 시험용 양식(템플릿 모드). 자료는 지어낸 것이다."""

from __future__ import annotations

import io
import re
import shutil
import zipfile
from pathlib import Path

import pytest

from rra.adapters.rendering.refined_proposal import RefinedProposalRenderer
from rra.application.ports.refined_renderer import RefinedProposalRendererPort
from rra.domain.rules import proposal_values as pv
from rra.domain.rules import refine as R
from tests.fakes_refine import REFINE_LINES

ROOT = Path(__file__).parents[2]
FORM_LIKE = ROOT / "tests" / "fixtures" / "hwpx" / "proposal_form_like.hwpx"


def _renderer(tmp_path, template: bool):
    from rra.composition import build_renderer
    from rra.config_loader import forms_config
    from rra.settings import Settings

    config = tmp_path / "config"
    shutil.copytree(ROOT / "config", config, ignore=shutil.ignore_patterns("proposal_korail.hwpx"))
    if template:
        shutil.copyfile(FORM_LIKE, config / "templates" / "proposal_korail.hwpx")
    settings = Settings(_env_file=None, config_dir=config)
    return RefinedProposalRenderer(build_renderer(settings)), forms_config(settings)[R.FORM_ID]


def _text(data: bytes) -> str:
    z = zipfile.ZipFile(io.BytesIO(data))
    xml = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("Contents/section"))
    return " ".join(re.findall(r"<hp:t>([^<]*)</hp:t>", xml.replace("<hp:lineBreak/>", " ")))


@pytest.mark.parametrize("template", [False, True])
def test_renders_values_and_leaves_personal_cells_blank(tmp_path, template):
    renderer, spec = _renderer(tmp_path, template)
    assert isinstance(renderer, RefinedProposalRendererPort)
    assert renderer.mode == ("template" if template else "generate")
    values, _ = pv.from_lines(R.lenient_spec(spec), REFINE_LINES)
    values = {
        **values,
        "strategy_direction": "시험 전략방향",
        "budget_amount": "약 만오천",  # 숫자가 아니면 글 그대로
        "proposer_name": "넣으면 안 되는 이름",
    }
    final = R.build_final(spec, values, None, {})
    text = _text(renderer.render(final))
    assert "배수로 막힘이 연간 40건 발생함." in text
    assert "시험 전략방향" in text and "약 만오천" in text
    assert "넣으면 안 되는 이름" not in text
    assert "2026" not in text  # 제안일자를 렌더 날짜로 채우지 않는다
    assert "{{" not in text


@pytest.mark.parametrize("template", [False, True])
def test_renderer_never_writes_personal_cells(tmp_path, template):
    """개인정보 빈칸 둘째 겹 — `build_final` 을 거치지 않은 값이 와도 렌더러는 제안자 정보를 받지
    않는다(proposer=None)."""
    renderer, spec = _renderer(tmp_path, template)
    values, _ = pv.from_lines(R.lenient_spec(spec), REFINE_LINES)
    values = {
        **values,
        "proposer_name": "넣으면 안 되는 이름",
        "proposer_rank": "넣으면 안 되는 직급",
        "head_phone": "000-0000-0000",
        "proposed_on": "2026. 12. 1.",
    }
    text = _text(renderer.render(values))
    for leaked in ("넣으면 안 되는 이름", "넣으면 안 되는 직급", "000-0000-0000", "2026"):
        assert leaked not in text
