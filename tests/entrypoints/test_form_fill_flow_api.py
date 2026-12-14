"""양식 채움 방식(템플릿 모드)으로 HWPX 를 끝까지 만드는 전체 흐름 — 가짜 모드, 시험용 양식.

운영은 양식 원본을 채우는 방식인데(ADR 0077) 원본 파일은 저장소에 없다. 그래서 CI 는 그동안 앱이
표를 직접 만드는 방식만 끝까지 돌렸다. 여기서는 시험용 양식(tests/fixtures/hwpx/proposal_form_like
.hwpx)을 설정 폴더의 템플릿 자리에 두고 생성 → 최종 검토 → 최종 마무리까지 돈다. 가짜 모드의 run
기록도 실제 기록과 같은 허용목록 검사를 지난다(2026-12-14: 그 검사를 지나지 않아 최종 마무리 500 을
CI 가 잡지 못했다).
"""

from __future__ import annotations

import asyncio
import io
import re
import shutil
import zipfile
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from rra.adapters.rendering.hwpx_format import Header
from rra.settings import Settings
from tests.entrypoints.test_api import AUTH, TOKEN

ROOT = Path(__file__).parents[2]
FORM_LIKE = ROOT / "tests" / "fixtures" / "hwpx" / "proposal_form_like.hwpx"
IDEA = {
    "current_state": "궤도 틀림이 반복 발생함",
    "root_cause": "다짐 효과가 오래 가지 않음",
    "limitation": "주기적 보수로는 진행 속도를 반영하지 못함",
    "goal": "검측 이력 기반 보수 우선순위 산정",
    "acknowledged": True,
}


@pytest.fixture
async def client(tmp_path):
    from rra.composition import build_api

    config = tmp_path / "config"
    shutil.copytree(ROOT / "config", config, ignore=shutil.ignore_patterns("proposal_korail.hwpx"))
    shutil.copyfile(FORM_LIKE, config / "templates" / "proposal_korail.hwpx")  # 시험용 양식
    settings = Settings(
        _env_file=None,
        fake_llm=True,
        api_token=SecretStr(TOKEN),
        config_dir=config,
        runs_dir=tmp_path / "runs",
        db_path=tmp_path / "never.sqlite",
        static_dir=tmp_path / "no-dist",
    )
    app = build_api(settings, sse_poll_sec=0.01)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def _wait(c, rid, want):
    status = None
    for _ in range(3000):
        status = (await c.get(f"/v1/runs/{rid}", headers=AUTH)).json()["status"]
        if status in want:
            return status
        await asyncio.sleep(0.01)
    return status


async def test_form_fill_mode_runs_to_a_finished_hwpx(client):
    r = await client.post("/v1/runs", json=IDEA, headers=AUTH)
    assert r.status_code == 202, r.text
    rid = r.json()["run_id"]
    assert await _wait(client, rid, ("drafted",)) == "drafted"
    for _ in range(3000):  # 그림 준비가 끝나야 최종 검토로 넘어간다
        r = await client.post(f"/v1/runs/{rid}/final-review", json={}, headers=AUTH)
        if r.status_code != 409:
            break
        await asyncio.sleep(0.01)
    assert r.status_code == 202, r.text
    assert await _wait(client, rid, ("final_reviewed",)) == "final_reviewed"
    draft = (await client.get(f"/v1/runs/{rid}/draft", headers=AUTH)).json()
    r = await client.post(
        f"/v1/runs/{rid}/finalize",
        json={"task_type": "applied", "utilization": ["software"]},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text  # run 기록 허용목록 검사까지 지나야 200 이다
    assert (await client.get(f"/v1/runs/{rid}", headers=AUTH)).json()["status"] == "finalized"

    zf = zipfile.ZipFile(io.BytesIO(r.content))
    xml = zf.read("Contents/section0.xml").decode("utf-8")
    header = Header(zf.read("Contents/header.xml").decode("utf-8"))
    assert "{{" not in xml and "**" not in xml and "" not in xml
    text = "\n".join(re.findall(r"<hp:t>([^<]*)</hp:t>", xml))
    # 양식의 문구는 그대로 (앞 공백 포함), 값이 든 줄은 채워졌다
    for line in (
        "1. 연구개요",
        "2. 연구배경 및 목적(제안사유)",
        " 가. 연구배경 및 필요성",
        "  (1) 정책적 중요도",
        "  ※ 제안과제의 연구결과가 우리 공사의 경영혁신 등에 기여할 수 있는 기대효과 기술",
        "실용화 계획 : 구체적으로 작성(필요시 별지 추가)",
    ):
        assert line in text.split("\n"), line
    assert " 가. 연구과제명 : 궤도 검측 이력 기반 보수 우선순위 산정 방법 개발" in text
    assert (
        "20    .        .        ." in text
    )  # 제안일자를 적지 않았다 — 내려받은 날짜를 넣지 않는다
    # 본문 문장이 모두 들어갔다 (그림이 든 항목 포함)
    body = "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", xml)).replace("&amp;", "&")
    for sec in draft["sections"]:
        if sec["key"] in ("title", "task_type"):
            continue
        for s in sec["sentences"]:
            assert s["text"] in body, (sec["key"], s["text"][:30])
    # 굵은 구절·그림이 제자리에
    runs = re.findall(r'<hp:run charPrIDRef="(\d+)"><hp:t>([^<]*)</hp:t></hp:run>', xml)
    bold = [t for cid, t in runs if header.bold(cid)]
    for phrase in ("다짐 효과 지속 기간", "보수 우선순위를 산정", "구간별 진행 속도"):
        assert phrase in bold
    assert len([n for n in zf.namelist() if n.startswith("BinData/")]) >= 1
    assert xml.index("<hp:pic") > xml.index("  (2) 기술적 중요도")
    # 쪽 채우기(ADR 0079): 그림은 본문 폭 한도 안, 가로세로 비율 그대로, 그림 설명과 한 쪽에
    sizes = [
        (int(w), int(h)) for w, h in re.findall(r'<hp:curSz width="(\d+)" height="(\d+)"', xml)
    ]
    org = [(int(w), int(h)) for w, h in re.findall(r'<hp:orgSz width="(\d+)" height="(\d+)"', xml)]
    assert sizes and len(sizes) == len(org)
    for (w, h), (ow, oh) in zip(sizes, org, strict=True):
        assert 0 < w <= 45356 and h / w == pytest.approx(oh / ow, rel=0.02)
    keep = set(
        re.findall(
            r'<hh:paraPr id="(\d+)"(?:(?!</hh:paraPr>).)*?keepWithNext="1"',
            zf.read("Contents/header.xml").decode("utf-8"),
            re.S,
        )
    )
    pics = re.findall(r'<hp:p\s[^>]*paraPrIDRef="(\d+)"[^>]*>(?:(?!<hp:p\s).)*?<hp:pic', xml, re.S)
    assert pics and all(p in keep for p in pics)

    # 이미 마무리한 제안서를 다시 내려받아도 같은 계산을 거친다 (저장해 둔 파일을 주지 않는다)
    again = await client.post(
        f"/v1/runs/{rid}/finalize",
        json={"task_type": "applied", "utilization": ["software"]},
        headers=AUTH,
    )
    assert again.status_code == 200, again.text
    xml2 = zipfile.ZipFile(io.BytesIO(again.content)).read("Contents/section0.xml").decode("utf-8")
    assert [
        (int(w), int(h)) for w, h in re.findall(r'<hp:curSz width="(\d+)" height="(\d+)"', xml2)
    ] == sizes
    figs = (await client.get(f"/v1/runs/{rid}", headers=AUTH)).json().get("figures") or []
    assert all("page" not in (f.get("figure_fit") or {}) for f in figs)  # 기록에 새 키 없음
