"""본문 강조(굵은 글씨, ADR 0074) — 가짜 모드 전체 흐름: 생성 → 초안·버전 응답 → 직접 수정 → HWPX.

가짜 작성 모델(adapters/fake/llm.py)은 네 항목에 `**구절**` 표시를, 기술혁신 항목에 짝이 안 맞는
표시 하나를 낸다. 응답에는 기호가 없고(`text` 는 기호 없는 글) 굵게 보일 구절은 `bold` 로 온다.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import zipfile

import httpx
import pytest
from pydantic import SecretStr

from rra.adapters.rendering.hwpx_format import Header
from rra.settings import Settings
from tests.entrypoints.test_api import AUTH, TOKEN

IDEA = {
    "current_state": "궤도 틀림이 반복 발생함",
    "root_cause": "다짐 효과가 오래 가지 않음",
    "limitation": "주기적 보수로는 진행 속도를 반영하지 못함",
    "goal": "검측 이력 기반 보수 우선순위 산정",
    "acknowledged": True,
}
EXPECTED = {
    "tech_importance": ["다짐 효과 지속 기간"],
    "objective": ["보수 우선순위를 산정"],
    "method": ["구간별 진행 속도"],
    "expected_management": ["유지보수 비용을 절감"],
}
_RUN = re.compile(r'<hp:run charPrIDRef="(\d+)"><hp:t>((?:[^<]|<hp:lineBreak/>)*)</hp:t></hp:run>')


@pytest.fixture
async def client(tmp_path):
    from rra.composition import build_api

    settings = Settings(
        _env_file=None,
        fake_llm=True,
        api_token=SecretStr(TOKEN),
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


async def _drafted(c) -> str:
    r = await c.post("/v1/runs", json=IDEA, headers=AUTH)
    assert r.status_code == 202, r.text
    rid = r.json()["run_id"]
    assert await _wait(c, rid, ("drafted",)) == "drafted"
    return rid


def _bold_by_section(body) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for sec in body["sections"]:
        phrases = [p for s in sec["sentences"] for p in s["bold"]]
        if phrases:
            out[sec["key"]] = phrases
    return out


async def test_draft_and_version_carry_bold_phrases_and_never_the_marks(client):
    rid = await _drafted(client)
    draft = (await client.get(f"/v1/runs/{rid}/draft", headers=AUTH)).json()
    assert _bold_by_section(draft) == EXPECTED
    assert "**" not in json.dumps(draft, ensure_ascii=False)
    by_key = {sec["key"]: sec for sec in draft["sections"]}
    # 짝이 안 맞는 표시(기술혁신 측면)는 지워지고 일반 글씨
    tech = by_key["expected_technology"]["sentences"][0]
    assert tech["text"] == "이력 기반 열화 예측 기술을 확보함." and tech["bold"] == []
    # 글자 수·중복 확인이 보는 글은 기호 없는 글이다
    assert by_key["objective"]["sentences"][0]["text"] == (
        "궤도 틀림 진행 속도를 추정해 보수 우선순위를 산정함."
    )
    versions = (await client.get(f"/v1/runs/{rid}/versions", headers=AUTH)).json()["versions"]
    latest = max(v["version"] for v in versions)
    r = await client.get(f"/v1/runs/{rid}/draft", params={"version": latest}, headers=AUTH)
    assert _bold_by_section(r.json()) == EXPECTED and "**" not in r.text


async def test_manual_edit_keeps_a_phrase_only_while_it_is_still_in_the_text(client):
    rid = await _drafted(client)
    state = (await client.get(f"/v1/runs/{rid}", headers=AUTH)).json()
    base = state.get("draft_version") or state.get("version")
    edits = {
        "base_version": base,
        "sentences": [
            {
                "sentence_id": "s:objective:0",
                "action": "manual",
                "text": "진행 속도를 추정해 **보수 우선순위를 산정**하고 계획에 반영함.",
            },
            {
                "sentence_id": "s:expected_management:0",
                "action": "manual",
                "text": "보수 횟수를 줄임.",
            },
        ],
    }
    r = await client.post(f"/v1/runs/{rid}/edits", json=edits, headers=AUTH)
    assert r.status_code == 200, r.text
    body = r.json()
    by_key = {sec["key"]: sec for sec in body["sections"]}
    kept = by_key["objective"]["sentences"][0]
    # 제안자가 친 `**` 는 지워지고, 원래 굵던 구절은 글에 남아 있으면 그대로 굵다
    assert kept["text"] == "진행 속도를 추정해 보수 우선순위를 산정하고 계획에 반영함."
    assert kept["bold"] == ["보수 우선순위를 산정"]
    gone = by_key["expected_management"]["sentences"][0]
    assert gone["text"] == "보수 횟수를 줄임." and gone["bold"] == []
    assert "**" not in r.text


async def test_finalized_hwpx_has_bold_runs_and_no_marks(client):
    rid = await _drafted(client)
    for _ in range(3000):  # 그림 준비가 끝나야 최종 검토로 넘어간다
        r = await client.post(f"/v1/runs/{rid}/final-review", json={}, headers=AUTH)
        if r.status_code != 409:
            break
        await asyncio.sleep(0.01)
    assert r.status_code == 202, r.text
    assert await _wait(client, rid, ("final_reviewed",)) == "final_reviewed"
    r = await client.post(
        f"/v1/runs/{rid}/finalize",
        json={"task_type": "applied", "utilization": ["software"]},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    xml = zf.read("Contents/section0.xml").decode("utf-8")
    header = Header(zf.read("Contents/header.xml").decode("utf-8"))
    runs = _RUN.findall(xml)
    expected = [p for phrases in EXPECTED.values() for p in phrases]
    # 양식 파일이 있는 환경(템플릿 모드)에서는 양식 자체의 굵은 제목도 있다 — 본문 구절만 본다
    bold = [text for cid, text in runs if header.bold(cid) and text in expected]
    assert bold == expected
    text = "".join(t for _cid, t in runs)
    assert "**" not in xml and "" not in xml and "" not in xml
    # 그림이 든 항목(기술적 중요도·연구목적·경영혁신)의 본문도 파일에 그대로 있다
    assert "궤도 틀림 진행 속도를 추정해 보수 우선순위를 산정함." in text
    assert "보수 횟수를 줄여 유지보수 비용을 절감함." in text
    assert "이력 기반 열화 예측 기술을 확보함." in text
